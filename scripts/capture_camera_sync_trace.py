"""Capture half a second of PB7 VSYNC transitions over UART; no analog claims."""
from pathlib import Path
from datetime import datetime
import argparse,csv,json,struct,time,zlib
import serial
HEADER=struct.Struct('<4sBBHHIII')
FIELDS=('version','status','elapsed_cycles','core_clock_hz','initial_level','total_edges','stored_edges','overflow_edges','max_poll_gap_cycles','gpio_moder','gpio_pupdr','gpio_afrl')

def decode(data):
    if len(data)<48 or len(data)>2096 or len(data)%4:raise ValueError('Invalid trace size')
    words=struct.unpack('<'+str(len(data)//4)+'I',data);r=dict(zip(FIELDS,words[:12]))
    if r['version']!=1 or r['status'] or not r['core_clock_hz'] or not r['elapsed_cycles']:raise ValueError('Trace refused/unsupported')
    n=r['stored_edges']
    if n>256 or len(words)!=12+n*2 or r['total_edges']!=n+r['overflow_edges']:raise ValueError('Inconsistent trace counts')
    previous=r['initial_level'];last=0;events=[]
    if previous not in (0,1):raise ValueError('Invalid initial level')
    for i in range(n):
        cycle,level=words[12+2*i:14+2*i]
        if cycle<=last or cycle>r['elapsed_cycles'] or level not in (0,1) or level==previous:raise ValueError('Invalid edge sequence')
        events.append({'cycle':cycle,'time_us':cycle*1e6/r['core_clock_hz'],'level':level})
        previous,last=level,cycle
    r['events']=events;r['seconds']=r['elapsed_cycles']/r['core_clock_hz']
    r['pb7']={'mode':(r['gpio_moder']>>14)&3,'pull':(r['gpio_pupdr']>>14)&3,'alternate_function':(r['gpio_afrl']>>28)&15}
    r['max_poll_gap_us']=r['max_poll_gap_cycles']*1e6/r['core_clock_hz']
    # First/last partial levels are excluded; report raw widths, never debounce frames.
    r['completed_high_us']=[b['time_us']-a['time_us'] for a,b in zip(events,events[1:]) if a['level']==1]
    r['completed_low_us']=[b['time_us']-a['time_us'] for a,b in zip(events,events[1:]) if a['level']==0]
    return r

def capture(port):
    with serial.Serial(port,115200,timeout=0.2,write_timeout=1) as conn:
        conn.reset_input_buffer()
        if conn.write(b'W')!=1:raise IOError('Incomplete W request')
        deadline=time.monotonic()+5;buf=bytearray()
        while time.monotonic()<deadline:
            buf.extend(conn.read(conn.in_waiting or 1));start=buf.find(b'CAM1')
            if start<0:del buf[:max(0,len(buf)-3)];continue
            del buf[:start]
            if len(buf)<HEADER.size:continue
            _,kind,seq,w,h,n,_,crc=HEADER.unpack_from(buf)
            if (kind,seq,w,h)!=(ord('W'),0,0,0) or n<48 or n>2096 or n%4:raise ValueError('Unexpected W header')
            if len(buf)<HEADER.size+n:continue
            payload=bytes(buf[HEADER.size:HEADER.size+n])
            if zlib.crc32(payload)!=crc:raise ValueError('Trace CRC mismatch')
            return decode(payload),bytes(buf[:HEADER.size+n])
    raise TimeoutError('No SYNC TRACE response')

def main():
    cli=argparse.ArgumentParser(description=__doc__);cli.add_argument('--port',default='COM12');args=cli.parse_args()
    result,raw=capture(args.port)
    folder=Path(__file__).resolve().parents[1]/'agent'/f'ov5640_sync_trace_{datetime.now():%Y%m%d}'/f'board_{datetime.now():%H%M%S_%f}';folder.mkdir(parents=True)
    (folder/'trace_uart.bin').write_bytes(raw);(folder/'trace.json').write_text(json.dumps(result,indent=2)+'\n',encoding='utf-8')
    with (folder/'edges.csv').open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,fieldnames=['cycle','time_us','level']);w.writeheader();w.writerows(result['events'])
    print({k:result[k] for k in ['seconds','total_edges','stored_edges','overflow_edges','max_poll_gap_us','pb7']})
    for key in ['completed_high_us','completed_low_us']:
        print(key, 'none' if not result[key] else {'min':min(result[key]),'max':max(result[key]),'count':len(result[key])})
    print('Saved:',folder)
if __name__=='__main__':main()
