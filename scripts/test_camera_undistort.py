"""Real C remap/integration and synthetic PC calibration checks; no hardware validation."""
from pathlib import Path
import json
import shutil
import struct
import subprocess
from types import SimpleNamespace
from unittest.mock import patch
import zlib

import cv2
import numpy as np
import calibrate_camera as cal

ROOT=Path(__file__).resolve().parent.parent
OUT=ROOT/'agent/camera_undistort_20261006/host'; OUT.mkdir(parents=True,exist_ok=True)
gcc=shutil.which('gcc'); assert gcc,'gcc required'

bridge=r'''
#include "gray_remap.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#include <io.h>
static uint8_t src[19200],dst[19200]; static uint16_t indices[19200];
int main(void) {
    GrayRemap map={160,120,19200,indices}; unsigned i;
    uint8_t small[8]={1,2,3,4,5,6,7,8},output[4]={99,99,99,99};
    uint16_t lut[4]={3,0,65535,65534}; GrayRemap tiny={2,2,4,lut};
    assert(GrayRemap_Apply(small,output,2,2,&tiny));
    assert(output[0]==4 && output[1]==1 && output[2]==0 && output[3]==0);
    assert(!GrayRemap_Apply(small,small+1,2,2,&tiny));
    assert(!GrayRemap_Apply(small+1,small,2,2,&tiny));
    assert(!GrayRemap_Apply(NULL,output,2,2,&tiny));
    assert(!GrayRemap_Apply(small,output,3,2,&tiny));
    tiny.count=3; assert(!GrayRemap_Apply(small,output,2,2,&tiny));
    tiny.count=4; tiny.indices=NULL; assert(!GrayRemap_Apply(small,output,2,2,&tiny));
    _setmode(0,_O_BINARY); _setmode(1,_O_BINARY);
    assert(fread(src,1,sizeof(src),stdin)==sizeof(src));
    assert(fread(indices,2,19200,stdin)==19200);
    assert(GrayRemap_Apply(src,dst,160,120,&map));
    for(i=0;i<19200;i++) assert(dst[i]==(indices[i]<19200 ? src[indices[i]]:0));
    assert(fwrite(dst,1,sizeof(dst),stdout)==sizeof(dst));
    return 0;
}
'''
source=OUT/'remap_host.c'; source.write_text(bridge,encoding='utf-8'); exe=OUT/'remap_host.exe'
subprocess.run([gcc,'-std=c99','-O2','-Wall','-Wextra','-Werror','-I',str(ROOT/'Code'),
    str(source),str(ROOT/'Code/gray_remap.c'),str(ROOT/'Code/track_center.c'),'-o',str(exe)],check=True)
gray=np.arange(19200,dtype=np.uint16).astype(np.uint8).reshape(120,160)
K=np.array([[140.,0,79.5],[0,138.,59.5],[0,0,1]])
D=np.array([-.22,.05,.001,-.002,0.])
indices,newK,roi,mx,my=cal.make_map(K,D,(160,120),'pinhole',.7)
actual=subprocess.run([str(exe)],input=gray.tobytes()+indices.astype('<u2').tobytes(),capture_output=True,check=True).stdout
expected=cv2.remap(gray,mx,my,cv2.INTER_NEAREST,borderMode=cv2.BORDER_CONSTANT)
assert actual==expected.tobytes(),'C LUT must match OpenCV nearest remap exactly'
assert np.array_equal(cal.remap_lut(gray,indices),expected)
generated=OUT/'generated'; cal.export_code(generated,indices,180,'pinhole')
subprocess.run([gcc,'-std=c99','-Wall','-Wextra','-Werror','-I',str(ROOT/'Code'),
    '-c',str(generated/'camera_calibration_map.c'),'-o',str(OUT/'generated_map.o')],check=True)
print('PASS real C full-frame LUT, bounds, black fill, overlap rejection, OpenCV equivalence, exported C')

# Compile the actual application body with only hardware and tracker calls mocked.
app=(ROOT/'Code/track_app.c').read_text(encoding='gbk')
app='\n'.join(line for line in app.splitlines() if not line.startswith('#include'))
preamble=r'''
#include "track_edges.h"
#include "track_center_display.h"
#include "undistort_params.h"
#include "gray_remap.h"
#include <assert.h>
#include <string.h>
#include <stdio.h>
typedef uint8_t uint8; typedef uint16_t uint16;typedef uint32_t uint32;
#include <stdio.h>
#define LCD_Width 240
#define LCD_Height 240
static const int ASCII_Font20=20;
static uint8 LCD_IsDmaFallback(void) { return 0; }
static unsigned SystemCoreClock=168000000;
static uint32 test_time;
uint32 Camera_GetTimeCycles(void) { return test_time; }
typedef struct { uint32 capture_fps_x10,display_fps_x10,processing_us,display_us; } CameraPerformance;
static void LCD_SetColor(unsigned c) { (void)c; }
static void LCD_SetBackColor(unsigned c) { (void)c; }
static void LCD_SetAsciiFont(const int *f) { assert(f==&ASCII_Font20); }
static void LCD_DisplayString(unsigned x,unsigned y,const char *s) { assert(!x&&y<240&&strlen(s)==18); }
#define CAM_SENSOR_OV5640 1
#define CAM_SENSOR 1
#define CAM_WIDTH 160
#define CAM_HEIGHT 120
#define OV5640_GRAY_ROTATE_180 1
#define CAMERA_CALIBRATION_SENSOR 1
#ifndef CAMERA_CALIBRATION_ROTATE_180
#define CAMERA_CALIBRATION_ROTATE_180 1
#endif
#define CAMERA_IMAGE_X 0
#define CAMERA_IMAGE_Y 0
#define RCC_AHB1Periph_CCMDATARAMEN 1
#define ENABLE 1
static unsigned clocks; static const uint8 *tracker_image,*lcd_image;
static const TrackCenter *display_center;static unsigned status_calls,draw_calls;
static uint8 original[12]={1,2,3,4,5,6,7,8,9,10,11,12};
static const uint16_t reverse[12]={11,10,9,8,7,6,5,4,3,2,1,0};
#ifdef NO_MAP
const GrayRemap camera_calibration_map={4,3,0,NULL};
#else
const GrayRemap camera_calibration_map={4,3,12,reverse};
#endif
static void RCC_AHB1PeriphClockCmd(unsigned flag,unsigned enabled) { assert(flag==1&&enabled==1); clocks++; }
static int32_t published_error;static int published_valid;
void MotorTest_TrackFrame(int32_t error_x2,int valid) { published_error=error_x2;published_valid=valid; }
void TrackCenter_DrawStatus(const TrackCenter *c,uint16_t y,uint16_t h) { assert(!y && h); display_center=c;++status_calls; }
void TrackEdges_Process(TrackEdges *s,const uint8_t *p,uint16_t w,uint16_t h) { unsigned y;tracker_image=p;s->width=w;s->height=h;s->threshold=77;for(y=0;y<h;y++){s->left[y]=0;s->right[y]=w-1;} }
uint8_t TrackEdges_OtsuThreshold(const uint8_t *p,uint16_t w,uint16_t h) { (void)p;(void)w;(void)h;return 99; }
static void LCD_DisplayBinary8Lines(unsigned x,unsigned y,unsigned w,unsigned h,const uint8 *p,
    const int16_t *left,const int16_t *right,const int16_t *middle,unsigned lc,unsigned rc,unsigned mc,unsigned radius,unsigned threshold) {
    assert(mc==0xFFE0 && threshold==(left ? 77:99));++draw_calls;
    if (middle) { assert(left&&right);assert(middle[0]==(int)(w/2)); }
    assert(!x&&!y&&w&&h&&lc==0xF800&&rc==0x07E0&&radius==1); (void)left;(void)right;lcd_image=p;
}
'''
checks=r'''
int main(void) {
    uint8 saved[12]; memcpy(saved,original,12);
    Camera_ProcessFrame(original,4,3);
    Camera_DisplayProcessedFrame(original,4,3);
    { unsigned previous=status_calls;
      Camera_DisplayProcessedFrame(original,4,3);
      assert(draw_calls==2 && status_calls==previous); /* image refresh, text throttled */ }
    assert(tracker_image==lcd_image);
    assert(published_valid && published_error==-3);
    assert(display_center && display_center->middle_x2[0]==3 && display_center->error_estimated);
#if defined(NO_MAP) || CAMERA_CALIBRATION_ROTATE_180!=OV5640_GRAY_ROTATE_180
    assert(!Camera_IsUndistorted() && tracker_image==original && !clocks);
#else
    assert(Camera_IsUndistorted() && tracker_image!=original && clocks==1);
    assert(lcd_image[0]==12 && lcd_image[11]==1);
#endif
    assert(!memcmp(saved,original,12));
    Camera_ProcessFrame(original,3,4); /* same count but wrong map dimensions */
    assert(!Camera_IsUndistorted() && tracker_image==original);
    puts("PASS application uses same corrected image for tracker/LCD; preserves raw; safe fallback");
    return 0;
}
'''
for flags in [[],['-DNO_MAP'],['-DCAMERA_CALIBRATION_ROTATE_180=0']]:
    # Avoid an unused test array in NO_MAP mode under -Werror.
    content=preamble.replace('static const uint16_t reverse[12]', 'const uint16_t reverse[12]')+app+checks
    source=OUT/'app_host.c'; source.write_text(content,encoding='utf-8'); exe=OUT/'app_host.exe'
    subprocess.run([gcc,'-std=c99','-Wall','-Wextra','-Werror','-DCAMERA_UNDISTORT_MODE=2',*flags,'-I',str(ROOT/'Code'),
        str(source),str(ROOT/'Code/gray_remap.c'),str(ROOT/'Code/track_center.c'),'-o',str(exe)],check=True)
    subprocess.run([str(exe)],check=True)

grid=cal.object_grid(7,5,25.)
reports=[]
for model,dist in [('pinhole',D),('fisheye',np.array([-.04,.01,0.,0.]))]:
    objects=[]; corners=[]
    for i in range(15):
        rv=np.array([-.25+.035*i,.2*np.sin(i),.12*np.cos(i)])
        tv=np.array([-80.+20*np.sin(i),-50.+15*np.cos(i),360.+8*i])
        if model=='pinhole': points,_=cv2.projectPoints(grid,rv,tv,K,dist)
        else: points,_=cv2.fisheye.projectPoints(grid.reshape(-1,1,3),rv,tv,K,dist)
        objects.append(grid.copy()); corners.append(points)
    rms,estimatedK,estimatedD,errors=cal.solve_views(objects,corners,(160,120),model)
    assert rms<.001 and max(errors)<.001,(model,rms,errors)
    reports.append({'model':model,'synthetic_rms':rms,'max_view_error':max(errors)})
    print('PASS synthetic',model,'calibration, RMS=',rms)
board=np.full((120,160),255,np.uint8)
for y in range(6):
    for x in range(8):
        if (x+y)%2==0: board[24+y*12:24+(y+1)*12,32+x*12:32+(x+1)*12]=0
assert cal.detect(board,7,5) is not None
cal.save_png(OUT/'棋盘格检测.png',board)
assert cv2.imdecode(np.fromfile(OUT/'棋盘格检测.png',np.uint8),cv2.IMREAD_GRAYSCALE) is not None
print('PASS 7x5 inner-corner detection and Unicode output paths')

# Actual collector/parser, mocked serial transport only: one request per pose,
# CRC-verified raw payloads and the selection of one pose from eight frames.
import capture_camera_uart as capture
pattern=np.tile(np.repeat(np.array([0,85,170,255],np.uint8),40),(120,1)).tobytes()
def packet(kind,seq,payload):
    return capture.HEADER.pack(b'CAM1',ord(kind),seq,160,120,len(payload),0,zlib.crc32(payload))+payload
stream=packet('P',0,pattern)+b''.join(packet('F',i,board.tobytes()) for i in range(1,9))
class FakeSerial:
    writes=[]
    def __init__(self,*args,**kwargs): self.data=stream
    def __enter__(self): return self
    def __exit__(self,*args): pass
    def reset_input_buffer(self): pass
    def write(self,data): self.writes.append(data); return len(data)
    def read(self,n): result=self.data[:n]; self.data=self.data[n:]; return result
capture_out=OUT/'mock_collection'
if capture_out.exists():
    # Preserve earlier runs; no deletion required.
    capture_out=OUT/('mock_collection_'+str(__import__('time').time_ns()))
args=SimpleNamespace(out=capture_out,port='MOCK',views=1,cols=7,rows=5,input_rotation=180)
with patch('serial.Serial',FakeSerial),patch('builtins.input',lambda message:''):
    cal.collect(args)
assert FakeSerial.writes==[b'C']
assert (capture_out/'pose_01.png').exists()
report=json.loads((capture_out/'collection.json').read_text(encoding='utf-8'))
assert report['views'][0]['crc_checked'] and len(report['views'])==1
print('PASS real serial collector with mocked transport: single C, CRC pattern, raw frames, corner selection')
(OUT/'results.json').write_text(json.dumps(reports,indent=2),encoding='utf-8')
