"""Read a live camera register snapshot over F407 USART1 (ASCII command R).

支持两只传感器（与 main.c 的 CAM1/R 快照协议一致）：
- ov7670：每条 3 字节 (地址8, read_ok, 值)
- ov5640：每条 4 字节 (地址16低, 地址16高, read_ok, 值)
"""

from __future__ import annotations

import argparse
import json
import struct
import time
import zlib
from datetime import datetime
from pathlib import Path

import serial


MAGIC = b"CAM1"
HEADER = struct.Struct("<4sBBHHIII")
# Bound incomplete packets without tying the wire protocol to display labels.
MAX_REGISTER_ENTRIES = 256
OV7670_REGISTERS = {
    0x09: "COM2/output drive",
    0x0C: "COM3/downsample",
    0x11: "CLKRC/frame clock",
    0x12: "COM7/output format",
    0x15: "COM10/PCLK polarity",
    0x17: "HSTART",
    0x18: "HSTOP",
    0x19: "VSTART",
    0x1A: "VSTOP",
    0x3A: "TSLB/byte order",
    0x3D: "COM13",
    0x3E: "COM14/PCLK divider",
    0x40: "COM15/output range",
    0x41: "COM16",
    0x42: "COM17",
    0x6B: "DBLV/PLL",
    0x73: "SCALING_PCLK_DIV",
    0xA2: "SCALING_PCLK_DELAY",
}
OV5640_REGISTERS = {
    0x3008: "SYSTEM_CTRL/soft reset",
    0x300A: "CHIP_ID_H",
    0x300B: "CHIP_ID_L",
    0x302C: "PAD_CONTROL/output drive",
    0x3035: "PLL_CTRL1/sys divider",
    0x3036: "PLL_CTRL2/multiplier",
    0x3034: "PLL_CTRL0/bit divider",
    0x3037: "PLL_CTRL3/predivider and root divider",
    0x3108: "ROOT_DIVIDER",
    0x3500: "AEC_EXPO_H",
    0x3501: "AEC_EXPO_M",
    0x3502: "AEC_EXPO_L",
    0x3503: "AEC_MANUAL",
    0x350A: "AEC_GAIN_H",
    0x350B: "AEC_GAIN_L",
    0x350C: "AEC_EXTRA_VTS_H",
    0x350D: "AEC_EXTRA_VTS_L",
    0x3A00: "AEC_CTRL00/night mode",
    0x3A02: "AEC_MAX_60_H",
    0x3A03: "AEC_MAX_60_L",
    0x3A08: "BANDING_50_STEP_H",
    0x3A09: "BANDING_50_STEP_L",
    0x3A0A: "BANDING_60_STEP_H",
    0x3A0B: "BANDING_60_STEP_L",
    0x3A0D: "BANDING_60_MAX",
    0x3A0E: "BANDING_50_MAX",
    0x3A14: "AEC_MAX_50_H",
    0x3A15: "AEC_MAX_50_L",
    0x3808: "TIMING_DVPHO_H/output width",
    0x3809: "TIMING_DVPHO_L/output width",
    0x380A: "TIMING_DVPVO_H/output height",
    0x380B: "TIMING_DVPVO_L/output height",
    0x380C: "TIMING_HTS_H",
    0x380D: "TIMING_HTS_L",
    0x380E: "TIMING_VTS_H",
    0x380F: "TIMING_VTS_L",
    0x3820: "TIMING_TC20/vflip",
    0x3821: "TIMING_TC21/mirror",
    0x3824: "PCLK_DIVIDER",
    0x4300: "FORMAT/DVP output",
    0x460C: "VFIFO_CTRL/PCLK manual mode",
    0x4740: "POLARITY_CTRL",
    0x4745: "DVP_DATA_ORDER",
    0x5003: "ISP_CTRL03",
    0x501F: "ISP_FORMAT",
    0x503D: "ISP_TEST/color bars",
}
SENSORS = {
    "ov7670": {"registers": OV7670_REGISTERS, "entry_size": 3},
    "ov5640": {"registers": OV5640_REGISTERS, "entry_size": 4},
}


def extract_snapshot(buffer: bytearray, registers: dict, entry_size: int) -> dict | None:
    """Find one valid R packet; leave incomplete input in the buffer."""
    if entry_size not in (3, 4):
        raise ValueError("Camera register entries must contain 3 or 4 bytes")
    while True:
        start = buffer.find(MAGIC)
        if start < 0:
            del buffer[: max(0, len(buffer) - 3)]
            return None
        if start:
            del buffer[:start]
        if len(buffer) < HEADER.size:
            return None
        magic, kind, sequence, width, height, size, dropped, crc = HEADER.unpack_from(buffer)
        if (magic != MAGIC or kind != ord("R") or sequence != 0
                or width != 0 or height != 0
                or size == 0 or size > entry_size * MAX_REGISTER_ENTRIES
                or size % entry_size != 0):
            del buffer[0]
            continue
        end = HEADER.size + size
        if len(buffer) < end:
            return None
        payload = bytes(buffer[HEADER.size:end])
        if zlib.crc32(payload) != crc:
            # A damaged size field may include the next packet. Rescan rather
            # than discarding that packet together with the corrupt payload.
            del buffer[0]
            continue
        del buffer[:end]
        entries = []
        for pos in range(0, len(payload), entry_size):
            if entry_size == 4:
                address = payload[pos] | (payload[pos + 1] << 8)
                read_ok, value = payload[pos + 2], payload[pos + 3]
            else:
                address, read_ok, value = payload[pos:pos + 3]
            entries.append({
                "address": f"0x{address:04X}",
                "name": registers.get(address, "unknown"),
                "read_ok": bool(read_ok),
                "value": f"0x{value:02X}" if read_ok else None,
            })
        return {"dropped_frames_counter": dropped, "registers": entries}


def read_snapshot(port: str, timeout: float, registers: dict, entry_size: int) -> dict:
    deadline = time.monotonic() + timeout
    buffer = bytearray()
    last_request = 0.0
    with serial.Serial(port, 115200, timeout=0.2) as connection:
        connection.reset_input_buffer()
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now - last_request >= 0.5:
                connection.write(b"R")
                last_request = now
            buffer.extend(connection.read(connection.in_waiting or 1))
            snapshot = extract_snapshot(buffer, registers, entry_size)
            if snapshot is not None:
                snapshot["port"] = port
                snapshot["captured_at"] = datetime.now().astimezone().isoformat()
                return snapshot
    raise TimeoutError(f"{port} 在 {timeout:g} 秒内没有返回有效的 CAM1/R 寄存器包")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="例如 COM31")
    parser.add_argument("--sensor", choices=sorted(SENSORS), default="ov7670",
                        help="板上装配的传感器（对应 main.c 的 cam_select.h 选择）")
    parser.add_argument("--out", type=Path, help="JSON 输出路径；省略则保存到 agent 目录")
    parser.add_argument("--timeout", type=float, default=10.0)
    args = parser.parse_args()
    sensor = SENSORS[args.sensor]
    snapshot = read_snapshot(args.port, args.timeout,
                            sensor["registers"], sensor["entry_size"])
    root = Path(__file__).resolve().parents[1]
    date = datetime.now().strftime("%Y%m%d")
    stamp = datetime.now().strftime("%H%M%S")
    out = args.out or root / "agent" / f"camera_regread_{date}" / f"regs_{stamp}.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"已保存：{out}")
    for entry in snapshot["registers"]:
        print(f"{entry['address']} {entry['name']}: {entry['value'] if entry['read_ok'] else 'READ ERROR'}")
    return 0 if all(entry["read_ok"] for entry in snapshot["registers"]) else 2


if __name__ == "__main__":
    raise SystemExit(main())
