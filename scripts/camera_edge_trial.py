"""Read or run a leased OV5640 sampling-edge trial (EDGE TEST firmware only)."""
from pathlib import Path
from datetime import datetime
import argparse
import json
import struct
import time
import zlib
import serial
from read_camera_timing import read_timing

HEADER = struct.Struct('<4sBBHHIII')


def control(port, command):
    if command not in ('A', 'H', 'L'):
        raise ValueError('Unsupported edge command')
    with serial.Serial(port, 115200, timeout=0.2, write_timeout=1) as connection:
        connection.reset_input_buffer()
        if connection.write(command.encode('ascii')) != 1:
            raise IOError('Incomplete request')
        deadline = time.monotonic() + 3
        buf = bytearray()
        while time.monotonic() < deadline:
            buf.extend(connection.read(connection.in_waiting or 1))
            start = buf.find(b'CAM1')
            if start < 0:
                del buf[:max(0, len(buf)-3)]
                continue
            del buf[:start]
            if len(buf) < HEADER.size:
                continue
            magic, kind, seq, w, h, size, dropped, crc = HEADER.unpack_from(buf)
            if (kind, seq, w, h, size) != (ord('A'), 0, 0, 0, 24):
                raise ValueError('Unexpected edge ACK header')
            if len(buf) < HEADER.size + size:
                continue
            payload = bytes(buf[HEADER.size:HEADER.size+size])
            if zlib.crc32(payload) != crc:
                raise ValueError('Edge ACK CRC mismatch')
            version, status, rising, active, pad, lease = struct.unpack('<6I', payload)
            if version != 1 or status != 0 or rising > 1 or active > 1 or pad == 0xFFFFFFFF:
                raise ValueError(f'Edge control failed: {version,status,rising,active,pad,lease}')
            return dict(command=command, rising=bool(rising), active=bool(active),
                        pad_control=pad, lease_ms=lease)
    raise TimeoutError('No EDGE TEST ACK; confirm firmware and COM port')


def window(port):
    a = read_timing(port)
    started = time.monotonic()
    time.sleep(5)
    b = read_timing(port)
    seconds = time.monotonic() - started
    fields = ('attempts','displayed_frames','frame_errors','timeouts','hardware_errors','stop_errors')
    delta = {k: (b[k]-a[k]) & 0xffffffff for k in fields}
    return dict(before=a, after=b, seconds=seconds, delta=delta,
                display_fps=delta['displayed_frames']/seconds)


def compare(port):
    report = {'initial': control(port, 'A')}
    if report['initial']['pad_control'] != 2:
        raise ValueError('Expected restored 1x pad drive 0x02')
    try:
        report['baseline_ack'] = control(port, 'H')
        report['baseline'] = window(port)
        report['falling_ack'] = control(port, 'L')
        if report['falling_ack']['rising'] or not report['falling_ack']['active']:
            raise ValueError('Falling edge was not applied')
        report['falling'] = window(port)
        report['falling_end_ack'] = control(port, 'A')
        if report['falling_end_ack']['rising'] or not report['falling_end_ack']['active']:
            raise ValueError('Lease expired during measurement')
    finally:
        report['restored'] = control(port, 'H')
    return report


def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--port',default='COM12')
    cli.add_argument('--command',choices=['A','H','L'])
    args=cli.parse_args()
    result=control(args.port,args.command) if args.command else compare(args.port)
    root=Path(__file__).resolve().parents[1]/'agent/ov5640_edge_trial_20260929'
    root.mkdir(parents=True,exist_ok=True)
    out=root/f'board_{datetime.now():%H%M%S_%f}.json'
    out.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    if args.command: print(json.dumps(result))
    else:
        for key in ('baseline','falling'):
            print(key,result[key]['delta'],round(result[key]['display_fps'],3),'FPS')
        print('restored:',result['restored'])
    print('Saved:',out)


if __name__=='__main__': main()
