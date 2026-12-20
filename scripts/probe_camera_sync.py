"""Query physical VSYNC and compare CAP60 capture with/without image preview."""
from datetime import datetime
from pathlib import Path
import argparse,json,struct,time,zlib
import serial
from read_camera_timing import read_timing
HEADER=struct.Struct('<4sBBHHIII')

def command(port,request):
    kind,size=(ord('V'),40) if request=='V' else (ord('P'),8)
    if request not in ('V','N','P'):raise ValueError('Expected V/N/P')
    with serial.Serial(port,115200,timeout=0.2,write_timeout=1) as conn:
        conn.reset_input_buffer()
        if conn.write(request.encode())!=1:raise IOError('Incomplete command')
        deadline=time.monotonic()+5;buf=bytearray()
        while time.monotonic()<deadline:
            buf.extend(conn.read(conn.in_waiting or 1));start=buf.find(b'CAM1')
            if start<0:
                del buf[:max(0,len(buf)-3)];continue
            del buf[:start]
            if len(buf)<HEADER.size:continue
            _,got,seq,w,h,n,_,crc=HEADER.unpack_from(buf)
            if (got,seq,w,h,n)!=(kind,0,0,0,size):raise ValueError('Unexpected probe reply')
            if len(buf)<HEADER.size+n:continue
            data=bytes(buf[HEADER.size:HEADER.size+n])
            if zlib.crc32(data)!=crc:raise ValueError('Probe CRC mismatch')
            values=struct.unpack('<'+str(size//4)+'I',data)
            if values[0]!=1:raise ValueError('Unsupported probe version')
            if request!='V':
                if values[1]!=(request=='P'):raise ValueError('Preview setting mismatch')
                return {'preview_enabled':bool(values[1])}
            if values[1] or not values[4] or not values[5]:raise ValueError('VSYNC probe refused')
            names=('version','status','rising_edges','falling_edges','elapsed_cycles','core_clock_hz','min_period_cycles','max_period_cycles','max_poll_gap_cycles','samples')
            result=dict(zip(names,values));result['seconds']=values[4]/values[5]
            result['rising_hz']=values[2]/result['seconds'];result['falling_hz']=values[3]/result['seconds']
            for key in ('min_period','max_period','max_poll_gap'):result[key+'_ms']=result[key+'_cycles']*1000/values[5]
            return result
    raise TimeoutError('No SYNC PROBE reply; confirm firmware')

def window(port,seconds):
    a=read_timing(port)
    if a.get('captured_frames') is None:raise ValueError('Requires Q schema 3')
    start=time.monotonic();time.sleep(seconds);b=read_timing(port);elapsed=time.monotonic()-start
    fields=('captured_frames','displayed_frames','attempts','frame_errors','timeouts','hardware_errors','stop_errors')
    delta={k:(b[k]-a[k])&0xffffffff for k in fields}
    if any(n>1000*elapsed for n in delta.values()):raise ValueError('Counter reset/discontinuity')
    return dict(before=a,after=b,seconds=elapsed,delta=delta,capture_fps=delta['captured_frames']/elapsed,display_fps=delta['displayed_frames']/elapsed)

def compare(port,seconds=15):
    result={'vsync':command(port,'V')}
    try:
        result['preview_off_ack']=command(port,'N');result['preview_off']=window(port,seconds)
        result['preview_on_ack']=command(port,'P');result['preview_on']=window(port,seconds)
    finally:result['restored']=command(port,'P')
    return result

def main():
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('--port',default='COM12');cli.add_argument('--command',choices=['V','N','P']);args=cli.parse_args()
    result=command(args.port,args.command) if args.command else compare(args.port)
    folder=Path(__file__).resolve().parents[1]/'agent'/f'ov5640_sync_probe_{datetime.now():%Y%m%d}';folder.mkdir(parents=True,exist_ok=True)
    path=folder/f'board_{datetime.now():%H%M%S_%f}.json';path.write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(result,indent=2));print('Saved:',path)
if __name__=='__main__':main()
