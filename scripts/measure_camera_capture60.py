"""Measure CAP60 firmware Gray8 delivery and LCD preview independently over a quiet interval."""
from datetime import datetime
from pathlib import Path
import argparse
import json
import time
from read_camera_timing import read_timing

def main():
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--port',default='COM12')
    cli.add_argument('--seconds',type=float,default=30)
    args=cli.parse_args()
    if not 1<=args.seconds<=60: cli.error('--seconds must be within 1..60')
    a=read_timing(args.port)
    if a.get('captured_frames') is None: cli.error('Board must run CAP60 firmware (Q schema 3)')
    start=time.monotonic()
    time.sleep(args.seconds)
    b=read_timing(args.port)
    seconds=time.monotonic()-start
    if b.get('captured_frames') is None: raise RuntimeError('Firmware changed during measurement')
    # Reject reset or intervals implausible for this 60 FPS test (wrap remains supported).
    keys=('captured_frames','displayed_frames','attempts','frame_errors','timeouts','hardware_errors','stop_errors')
    delta={k:(b[k]-a[k])&0xffffffff for k in keys}
    if any(value>1000*seconds for value in delta.values()):
        raise RuntimeError('Counter discontinuity/reset; repeat without resetting the board')
    result=dict(before=a,after=b,seconds=seconds,delta=delta,
                capture_fps=delta['captured_frames']/seconds,display_fps=delta['displayed_frames']/seconds)
    folder=Path(__file__).resolve().parents[1]/'agent'/f'ov5640_capture60_{datetime.now():%Y%m%d}'
    folder.mkdir(parents=True,exist_ok=True)
    path=folder/f'board_{datetime.now():%H%M%S_%f}.json'
    path.write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(f"CAP {result['capture_fps']:.3f} FPS / LCD {result['display_fps']:.3f} FPS")
    print(delta)
    print('Saved:',path)

if __name__=='__main__':main()
