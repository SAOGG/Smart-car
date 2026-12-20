"""Read coherent camera/processed frames over SWD without flashing or resetting.

Requires pyocd and intelhex. Flash must match the supplied HEX before MAP symbols
are used. A hardware breakpoint stops at the Gray8 overlay entry, after both
image processing and overlay preparation. The core is resumed in finally.
"""
from pathlib import Path
import argparse
import hashlib
import json
import re
import time

from intelhex import IntelHex
from pyocd.core.helpers import ConnectHelper
from pyocd.core.target import Target

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--probe', required=True)
    parser.add_argument('--map', type=Path, default=ROOT/'Project/Listings/STM32F407.map')
    parser.add_argument('--hex', type=Path, default=ROOT/'Project/Objects/STM32F407.hex')
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument('--count', type=int, default=4)
    args = parser.parse_args()
    if not 1 <= args.count <= 16:
        parser.error('--count must be 1..16')
    args.out.mkdir(parents=True, exist_ok=False)
    symbols = {}
    for line in args.map.read_text(encoding='gbk').splitlines():
        m = re.match(r'\s+(\w+)\s+(0x[0-9a-fA-F]+)\s+(Data|Thumb Code)\s+(\d+)', line)
        if m:
            symbols[m[1]] = (int(m[2],16), int(m[4]))
    breakpoint = symbols['LCD_DisplayGray8Lines'][0] & ~1
    expected = IntelHex(str(args.hex))
    metadata = {'probe':args.probe, 'hex':str(args.hex.resolve()),
                'hex_sha256':hashlib.sha256(args.hex.read_bytes()).hexdigest(),
                'symbols':symbols, 'frames':[], 'reset':False, 'flashed':False}
    options = {'connect_mode':'attach', 'auto_unlock':False,
               'cache.enable_memory':False, 'cache.enable_register':False,
               'cache.read_code_from_elf':False, 'resume_on_disconnect':False}
    with ConnectHelper.session_with_chosen_probe(unique_id=args.probe, blocking=False,
            target_override='cortex_m', frequency=1000000, options=options) as session:
        target = session.target
        if target.get_state() != Target.State.RUNNING:
            raise RuntimeError('Target is already halted; preserving its state')
        metadata['device_id'] = hex(target.read32(0xE0042000))
        for start,end in expected.segments():
            if not 0x08000000 <= start < end <= 0x08080000:
                raise RuntimeError('HEX contains non-Flash segment')
            actual = bytes(target.read_memory_block8(start,end-start))
            want = bytes(expected.tobinarray(start=start,end=end-1))
            if actual != want:
                raise RuntimeError('Flash differs from HEX; refusing mismatched MAP addresses')
        metadata['flash_verified'] = True
        print('Flash verified byte-for-byte; reading frames at LCD entry',flush=True)
        armed = False
        try:
            for index in range(args.count):
                # pyOCD realizes queued breakpoints on PRE_RUN/resume.
                target.halt()
                if not target.set_breakpoint(breakpoint, Target.BreakpointType.HW):
                    raise RuntimeError('Unable to set hardware breakpoint')
                armed = True
                target.resume()
                deadline = time.monotonic()+5.0
                while target.get_state() != Target.State.HALTED:
                    if time.monotonic()>deadline:
                        raise TimeoutError('No processed frame reached display within 5s')
                    time.sleep(0.005)
                pc = target.read_core_register('pc') & ~1
                if pc != breakpoint:
                    raise RuntimeError(f'Unexpected halt at {pc:#x}')
                target.remove_breakpoint(breakpoint)
                armed = False
                frame_dir = args.out/f'frame_{index+1:02d}'
                frame_dir.mkdir()
                values = {}
                for name in ['camera_frame_id','camera_capture_errors','camera_capture_status',
                             'img_width','img_height','img_threshold','last_processed',
                             'last_source','cam_dcmi_buffer','cam_exposure_time_us',
                             'l_rt_flag','r_rt_flag','left_y','right_y','img_error',
                             'lcd_dma_fallback','lcd_dma_errors','lcd_dma_fifo_events',
                             'lcd_dma_last_status']:
                    address,size = symbols[name]
                    data = bytes(target.read_memory_block8(address,size))
                    values[name] = int.from_bytes(data,'little',signed=name=='img_error')
                width,height = values['img_width'], values['img_height']
                if (width,height)!=(160,120):
                    raise RuntimeError(f'Unexpected image dimensions {width}x{height}')
                source = symbols['camera_frame_buffer'][0]
                processed = values['last_processed']
                if processed not in (source,0x10000000):
                    raise RuntimeError(f'Unexpected processed pointer {processed:#x}')
                buffers = [symbols['cam_capture_buffer'][0],symbols['cam_capture_buffer_ahead'][0]]
                active = values['cam_dcmi_buffer']
                if active not in buffers:
                    raise RuntimeError('Active DMA buffer is not a known capture buffer')
                completed = buffers[1] if active==buffers[0] else buffers[0]
                blocks = {'gray':(source,width*height),'processed':(processed,width*height),
                          'raw':(completed,width*height*2),
                          'find_line':symbols['find_line'],
                          'display_left':symbols['display_left'],
                          'display_right':symbols['display_right'],
                          'display_middle':symbols['display_middle'],
                          'gray_high_lut':symbols['ov5640_gray_high'],
                          'gray_low_lut':symbols['ov5640_gray_low']}
                for name,(address,size) in blocks.items():
                    (frame_dir/f'{name}.bin').write_bytes(bytes(target.read_memory_block8(address,size)))
                (frame_dir/'metadata.json').write_text(json.dumps(values,indent=2)+'\n',encoding='utf-8')
                metadata['frames'].append(values)
                target.resume()
                print(f'Frame {index+1}: id={values["camera_frame_id"]}, raw+gray+processed saved; core resumed',flush=True)
                time.sleep(0.35)
        finally:
            if armed:
                target.remove_breakpoint(breakpoint)
            target.resume()
            metadata['final_state'] = str(target.get_state())
            (args.out/'session.json').write_text(json.dumps(metadata,indent=2)+'\n',encoding='utf-8')
    print(args.out,flush=True)


if __name__ == '__main__':
    main()
