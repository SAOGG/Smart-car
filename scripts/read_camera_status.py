"""Read startup recovery results and DCMI frame timing (USART1 command S)."""

from __future__ import annotations

import argparse
import json
import struct
import time
import zlib
from datetime import datetime
from pathlib import Path

import serial

HEADER = struct.Struct('<4sBBHHIII')
PAYLOAD = struct.Struct('<16I')
FIELDS = (
    'version', 'boot_state', 'boot_restarts', 'bad_votes', 'samples',
    'diff2_sum', 'diff4_sum', 'bit2_flips', 'bit4_flips', 'frames',
    'vsyncs', 'capture_errors', 'frame_cycles', 'core_clock_hz',
    'dbgmcu_cr', 'dcmi_cr',
)
STATES = {
    0: '尚未检查',
    1: '启动检查未检出已知周期花纹（不保证所有图像质量）',
    2: '启动重试后仍检出周期花纹',
    3: '启动取帧或停止采集失败',
}


def extract_status(buffer: bytearray) -> dict | None:
    while True:
        start = buffer.find(b'CAM1')
        if start < 0:
            del buffer[:max(0, len(buffer) - 3)]
            return None
        if start:
            del buffer[:start]
        if len(buffer) < HEADER.size:
            return None
        _, kind, sequence, width, height, size, dropped, crc = HEADER.unpack_from(buffer)
        if (kind != ord('S') or sequence or width or height or size != PAYLOAD.size):
            del buffer[0]
            continue
        end = HEADER.size + size
        if len(buffer) < end:
            return None
        payload = bytes(buffer[HEADER.size:end])
        del buffer[:end]
        if zlib.crc32(payload) != crc:
            continue
        values = PAYLOAD.unpack(payload)
        if values[0] != 1:
            raise ValueError(f'不支持的状态版本：{values[0]}')
        result = dict(zip(FIELDS, values))
        result['boot_description'] = STATES.get(result['boot_state'], '未知状态')
        result['dropped_frames'] = dropped
        cycles = result['frame_cycles']
        result['capture_active'] = (result['dcmi_cr'] & 0x4001) == 0x4001
        result['last_interval_fps'] = round(result['core_clock_hz'] / cycles, 3) if cycles else None
        result['capture_fps'] = result['last_interval_fps'] if result['capture_active'] else None
        result['fps_note'] = '最近两个完整采集帧的间隔估算；不是 LCD 刷新率，不单独证明当前仍在出帧'
        result['trace_pins_enabled'] = bool(result['dbgmcu_cr'] & 0x20)
        result['pclk_edge'] = 'rising' if result['dcmi_cr'] & 0x20 else 'falling'
        n = result['samples']
        result['startup_last_frame_metrics'] = {
            'mad_x2': result['diff2_sum'] / n if n else None,
            'mad_x4': result['diff4_sum'] / n if n else None,
            'msb_flip_x2': result['bit2_flips'] / n if n else None,
            'msb_flip_x4': result['bit4_flips'] / n if n else None,
        }
        return result


def read_status(port: str, timeout: float = 12.0) -> dict:
    deadline = time.monotonic() + timeout
    buffer = bytearray()
    last_request = 0.0
    with serial.Serial(port, 115200, timeout=0.2) as connection:
        connection.reset_input_buffer()
        while time.monotonic() < deadline:
            now = time.monotonic()
            if now - last_request >= 0.5:
                connection.write(b'S')
                last_request = now
            buffer.extend(connection.read(connection.in_waiting or 1))
            result = extract_status(buffer)
            if result is not None:
                result['port'] = port
                result['captured_at'] = datetime.now().astimezone().isoformat()
                return result
    raise TimeoutError(f'{port} 未返回 CAM1/S 状态包；请确认已烧录启动恢复版本')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--timeout', type=float, default=12.0)
    args = parser.parse_args()
    try:
        result = read_status(args.port, args.timeout)
    except (serial.SerialException, TimeoutError, ValueError) as exc:
        parser.exit(2, f'{exc}\n')
    stamp = datetime.now()
    out = args.out or (Path(__file__).resolve().parents[1] / 'agent'
        / f'camera_boot_guard_{stamp:%Y%m%d}' / f'status_{stamp:%H%M%S}.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f'已保存：{out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
