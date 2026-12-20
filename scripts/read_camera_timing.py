"""Read OV5640 snapshot failure evidence and timing (CAM1/Q, USART1 115200).

Q is supported by the 30FPS test firmware. The sensor target in this reply is a
configuration value; use S frame-counter deltas to measure actual delivery FPS.
"""
from __future__ import annotations

import argparse
from datetime import datetime
import json
from pathlib import Path
import struct
import time
import zlib

import serial

HEADER = struct.Struct('<4sBBHHIII')
PAYLOAD = struct.Struct('<21I')
PAYLOAD_V2 = struct.Struct('<22I')
PAYLOAD_V3 = struct.Struct('<23I')
FIELDS = (
    'version', 'attempts', 'timeouts', 'hardware_errors', 'stop_errors',
    'last_reason', 'last_dcmi_cr', 'last_dcmi_sr', 'last_dcmi_risr',
    'last_dma_lisr', 'last_dma_ndtr', 'last_dma_cr', 'last_dma_fcr',
    'last_capture_cycles', 'max_capture_cycles', 'last_display_cycles',
    'max_display_cycles', 'displayed_frames', 'core_clock_hz',
    'sensor_target_fps', 'last_processing_cycles',
)


def extract_timing(buffer: bytearray) -> dict | None:
    while True:
        start = buffer.find(b'CAM1')
        if start < 0:
            del buffer[:max(0, len(buffer) - 3)]
            return None
        del buffer[:start]
        if len(buffer) < HEADER.size:
            return None
        _, kind, seq, width, height, size, dropped, crc = HEADER.unpack_from(buffer)
        if ((kind, seq, width, height) != (ord('Q'), 0, 0, 0)
                or size not in (PAYLOAD.size, PAYLOAD_V2.size, PAYLOAD_V3.size)):
            del buffer[0]
            continue
        end = HEADER.size + size
        if len(buffer) < end:
            return None
        payload = bytes(buffer[HEADER.size:end])
        del buffer[:end]
        if zlib.crc32(payload) != crc:
            continue
        values = {PAYLOAD.size: PAYLOAD, PAYLOAD_V2.size: PAYLOAD_V2, PAYLOAD_V3.size: PAYLOAD_V3}[size].unpack(payload)
        if (values[0], size) not in ((1, PAYLOAD.size), (2, PAYLOAD_V2.size), (3, PAYLOAD_V3.size)):
            raise ValueError(f'Unsupported Q schema/length {values[0]}/{size}')
        result = dict(zip(FIELDS, values[:21]))
        result['frame_errors'] = values[21] if values[0] >= 2 else None
        result['captured_frames'] = values[22] if values[0] >= 3 else None
        result['dropped_frames'] = dropped
        result['last_failure_reasons'] = [label for bit, label in (
            (1, 'capture_timeout'), (2, 'hardware_error'), (4, 'stop_failure'),
            (8, 'frame_tail_error'), (16, 'short_frame'))
            if result['last_reason'] & bit]
        core = result['core_clock_hz']
        for name in ('last_capture', 'max_capture', 'last_display', 'max_display', 'last_processing'):
            result[name + '_ms'] = result[name + '_cycles'] * 1000 / core if core else None
        # Register meanings are STM32F407 raw register bits, not SPL flag constants.
        result['failure_conditions'] = None if not result['last_reason'] else {
            'dcmi_frame_flag': bool(result['last_dcmi_risr'] & 1),
            'dcmi_overrun': bool(result['last_dcmi_risr'] & 2),
            'dcmi_sync_error': bool(result['last_dcmi_risr'] & 4),
            'dcmi_fifo_not_empty': bool(result['last_dcmi_sr'] & 4),
            'dcmi_capture_enabled': bool(result['last_dcmi_cr'] & 1),
            'dma_tc': bool(result['last_dma_lisr'] & (1 << 11)),
            'dma_te': bool(result['last_dma_lisr'] & (1 << 9)),
            'dma_dme': bool(result['last_dma_lisr'] & (1 << 8)),
            'dma_fe': bool(result['last_dma_lisr'] & (1 << 6)),
            'remaining_words': result['last_dma_ndtr'],
        }
        result['note'] = 'Latest failure registers survive successful captures. Timing fields describe recent operations, not necessarily that failure. Sensor target is not measured FPS.'
        return result


def read_timing(port: str, timeout: float = 5.0) -> dict:
    if timeout <= 0:
        raise ValueError('Timeout must be positive')
    deadline = time.monotonic() + timeout
    buffer = bytearray()
    with serial.Serial(port, 115200, timeout=0.2, write_timeout=1) as connection:
        connection.reset_input_buffer()
        if connection.write(b'Q') != 1:
            raise serial.SerialException('Q request was not fully written')
        while time.monotonic() < deadline:
            buffer.extend(connection.read(connection.in_waiting or 1))
            result = extract_timing(buffer)
            if result is not None:
                result['port'] = port
                result['captured_at'] = datetime.now().astimezone().isoformat()
                return result
    raise TimeoutError(f'{port}: no valid CAM1/Q packet; flash the 30FPS test firmware first')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--port', required=True)
    parser.add_argument('--out', type=Path)
    parser.add_argument('--timeout', type=float, default=5.0)
    args = parser.parse_args()
    try:
        result = read_timing(args.port, args.timeout)
    except (serial.SerialException, TimeoutError, ValueError) as exc:
        parser.exit(2, f'{exc}\n')
    now = datetime.now()
    out = args.out or (Path(__file__).resolve().parents[1] / 'agent' /
        f'camera_uart_{now:%Y%m%d}' / f'timing_{now:%H%M%S_%f}.json')
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open('x', encoding='utf-8') as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write('\n')
    print(json.dumps(result, ensure_ascii=False, indent=2))
    print(f'Saved: {out}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
