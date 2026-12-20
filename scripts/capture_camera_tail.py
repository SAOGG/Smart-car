"""Read raw OV5640 buffers rejected at a frame tail (opt-in CAM1/T command).

The resulting images are diagnostic samples. They have not passed the firmware's
normal frame-integrity check and must not be used as displayed camera frames.
"""
from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime
import json
from pathlib import Path
import struct
import time
import zlib

import serial

from capture_camera_raw import rgb565_gray, save_gray


HEADER = struct.Struct("<4sBBHHIII")
DETAIL = struct.Struct("<8I")
WIDTH, HEIGHT = 160, 120
RAW_BYTES = WIDTH * HEIGHT * 2
PACKET_SIZES = {ord("D"): DETAIL.size, ord("T"): RAW_BYTES, ord("E"): 0}


class ProtocolError(ValueError):
    pass


@dataclass(frozen=True)
class Packet:
    kind: str
    seq: int
    payload: bytes


class PacketParser:
    def __init__(self):
        self.buffer = bytearray()
        self.valid_packets = 0

    def feed(self, data: bytes):
        self.buffer.extend(data)
        while True:
            start = self.buffer.find(b"CAM1")
            if start < 0:
                del self.buffer[:max(0, len(self.buffer) - 3)]
                return
            del self.buffer[:start]
            if len(self.buffer) < HEADER.size:
                return
            magic, kind, seq, width, height, size, _dropped, crc = HEADER.unpack_from(self.buffer)
            if (magic != b"CAM1" or kind not in PACKET_SIZES
                    or not 1 <= seq <= 4 or (width, height) != (WIDTH, HEIGHT)
                    or size != PACKET_SIZES[kind]):
                raise ProtocolError("Unexpected CAM1/T header")
            end = HEADER.size + size
            if len(self.buffer) < end:
                return
            payload = bytes(self.buffer[HEADER.size:end])
            del self.buffer[:end]
            if zlib.crc32(payload) != crc:
                raise ProtocolError(f"CRC error in {chr(kind)} sample {seq}")
            self.valid_packets += 1
            yield Packet(chr(kind), seq, payload)


def decode_detail(payload: bytes) -> dict:
    keys = ("version", "reason", "dma_ndtr", "dcmi_sr", "dcmi_risr",
            "dma_lisr", "capture_cycles", "attempts")
    values = DETAIL.unpack(payload)
    return dict(zip(keys, values))


def capture(port: str, out: Path, timeout: float) -> dict:
    out.mkdir(parents=True, exist_ok=False)
    parser = PacketParser()
    samples: dict[str, dict] = {}
    pending: tuple[int, dict] | None = None
    expected_seq = 1
    sent_at = time.monotonic()
    result = {"port": port, "command": "T", "status": "incomplete", "samples": samples}
    try:
        with serial.Serial(port, 115200, timeout=0.2, write_timeout=1) as connection:
            connection.reset_input_buffer()
            if connection.write(b"T") != 1:
                raise serial.SerialException("T request was not fully written")
            while time.monotonic() - sent_at < timeout:
                chunk = connection.read(connection.in_waiting or 1)
                for packet in parser.feed(chunk):
                    if packet.seq != expected_seq:
                        raise ProtocolError(f"Expected sample {expected_seq}, got {packet.seq}")
                    key = f"{packet.seq:02d}"
                    if packet.kind == "E":
                        if pending is not None:
                            raise ProtocolError("E arrived after a D packet")
                        result["status"] = "board_no_tail_sample"
                        result["ended_at_sequence"] = packet.seq
                        return result
                    if packet.kind == "D":
                        if pending is not None:
                            raise ProtocolError("Duplicate D packet")
                        detail = decode_detail(packet.payload)
                        if detail["version"] != 1 or detail["reason"] != 8 or detail["dma_ndtr"] != 0:
                            raise ProtocolError(f"Board did not report a full-buffer tail: {detail}")
                        pending = (packet.seq, detail)
                    elif packet.kind == "T":
                        if pending is None or pending[0] != packet.seq:
                            raise ProtocolError("Raw tail has no matching D packet")
                        (out / f"tail_raw_{key}.rgb565").write_bytes(packet.payload)
                        save_gray(out / f"tail_gray_{key}.png", rgb565_gray(packet.payload))
                        samples[key] = pending[1]
                        pending = None
                        expected_seq += 1
                        print(f"Tail {key}: CRC OK, NDTR=0, {RAW_BYTES} raw bytes", flush=True)
                        if expected_seq == 5:
                            result["status"] = "complete"
                            return result
        result["status"] = "timeout"
        return result
    finally:
        result["valid_packets"] = parser.valid_packets
        result["elapsed_seconds"] = round(time.monotonic() - sent_at, 3)
        (out / "report.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def main() -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--port", default="COM12")
    cli.add_argument("--out", type=Path)
    cli.add_argument("--timeout", type=float, default=60.0)
    args = cli.parse_args()
    if args.timeout <= 0:
        cli.error("timeout must be positive")
    out = args.out or (Path(__file__).resolve().parents[1] / "agent" /
                       "ov5640_tail_diag_20260929" /
                       f"board_{datetime.now():%H%M%S_%f}")
    result = capture(args.port, out, args.timeout)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f"Saved: {out}")
    return 0 if result["status"] == "complete" else 2


if __name__ == "__main__":
    raise SystemExit(main())
