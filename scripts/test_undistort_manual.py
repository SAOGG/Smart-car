"""Real C manual lens map and application checks; no camera/board claims."""
from pathlib import Path
import shutil
import subprocess
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'agent/undistort_manual_20261006/host'
OUT.mkdir(parents=True, exist_ok=True)
GCC = shutil.which('gcc')
assert GCC, 'gcc required'

def compile_run(name, content, flags=(), data=None):
    source = OUT / (name + '.c')
    exe = OUT / (name + '.exe')
    source.write_text(content, encoding='utf-8')
    subprocess.run([GCC, '-std=c99', '-O2', '-Wall', '-Wextra', '-Werror', *flags,
                    '-I', str(ROOT / 'Code'), str(source),
                    str(ROOT / 'Code/undistort_manual.c'),
                    str(ROOT / 'Code/gray_remap.c'),str(ROOT / 'Code/track_center.c'), '-o', str(exe)], check=True)
    return subprocess.run([str(exe)], input=data, capture_output=True, check=True).stdout

bridge = r'''
#include "undistort_manual.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include <math.h>
#include <fcntl.h>
#include <io.h>
static uint16_t lut[19202];
int main(void) {
    RadialRemapParams p={0,0,1,0,0}; unsigned i;
    const GrayRemap *cached;
    uint16_t centered[25]; uint8_t src[25],dst[25];
    GrayRemap map={5,5,25,centered};
    lut[19200]=123; lut[19201]=456;
    assert(GrayRemap_BuildRadial(lut,19200,160,120,&p));
    for (i=0;i<19200;i++) assert(lut[i]==i);
    p.k1=-0.15f;
    assert(GrayRemap_BuildRadial(lut,19200,160,120,&p));
    assert(lut[0]>0 && lut[19199]<19199);
    assert(lut[19200]==123 && lut[19201]==456);
    _setmode(1,_O_BINARY); assert(fwrite(lut,2,19200,stdout)==19200);
    p.k1=0.15f;
    assert(GrayRemap_BuildRadial(lut,19200,160,120,&p));
    assert(lut[0]==65535 && lut[19199]==65535);
    p.k1=0.5f;
    assert(GrayRemap_BuildRadial(centered,25,5,5,&p) && centered[12]==12);
    for(i=0;i<25;i++) src[i]=(uint8_t)(i+1);
    assert(GrayRemap_Apply(src,dst,5,5,&map) && dst[0]==0 && dst[12]==13);
    for(i=0;i<25;i++) assert(src[i]==i+1);
    p.k1=0; p.zoom=2;
    assert(GrayRemap_BuildRadial(centered,25,5,5,&p));
    assert(centered[0]==6 && centered[24]==18 && centered[12]==12);
    p.zoom=1; p.center_x_offset=1; p.center_y_offset=-1;
    assert(GrayRemap_BuildRadial(centered,25,5,5,&p));
    for(i=0;i<25;i++) assert(centered[i]==i);
    assert(!GrayRemap_BuildRadial(lut,19199,160,120,&p));
    assert(!GrayRemap_BuildRadial(lut,19200,1,120,&p));
    assert(!GrayRemap_BuildRadial(NULL,19200,160,120,&p));
    p.zoom=0; assert(!GrayRemap_BuildRadial(lut,19200,160,120,&p));
    p.zoom=1; p.k1=-1; assert(!GrayRemap_BuildRadial(lut,19200,160,120,&p));
    p.k1=NAN; assert(!GrayRemap_BuildRadial(lut,19200,160,120,&p));
    p.k1=0; p.k2=INFINITY; assert(!GrayRemap_BuildRadial(lut,19200,160,120,&p));
    cached=UndistortManual_GetMap(160,120);
    assert(cached && cached->count==19200 && cached->indices[0]>0);
    assert(UndistortManual_GetMap(160,120)==cached);
    assert(!UndistortManual_GetMap(161,120));
    assert(!UndistortManual_GetMap(1,1));
    assert(UndistortManual_GetMap(160,120));
    return 0;
}
'''
actual = np.frombuffer(compile_run('radial_host', bridge), dtype='<u2').reshape(120, 160)
y, x = np.mgrid[:120, :160].astype(np.float32)
dx, dy = x - np.float32(79.5), y - np.float32(59.5)
r2 = (dx * dx + dy * dy) / np.float32(79.5**2 + 59.5**2)
scale = np.float32(1) + np.float32(-.15) * r2
sx, sy = np.float32(79.5) + dx * scale, np.float32(59.5) + dy * scale
expected = (np.floor(sy + .5) * 160 + np.floor(sx + .5)).astype(np.uint16)
assert np.array_equal(actual, expected)
print('PASS real radial C: full map reference, identity, sign, center, zoom, bounds, invalid/folding params, cache')

# Actual application callbacks with hardware/tracker/LCD mocked.
app = (ROOT / 'Code/track_app.c').read_text(encoding='gbk')
app = '\n'.join(line for line in app.splitlines() if not line.startswith('#include'))
preamble = r'''
#include "track_edges.h"
#include "track_center_display.h"
#include "undistort_manual.h"
#include "undistort_params.h"
#include <assert.h>
#include <string.h>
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
#define CAMERA_IMAGE_X 0
#define CAMERA_IMAGE_Y 0
#define RCC_AHB1Periph_CCMDATARAMEN 1
#define ENABLE 1
static unsigned clocks; static const uint8 *tracker_image,*lcd_image;
static const TrackCenter *display_center;static unsigned status_calls,draw_calls;
static uint8 original[19200], saved[19200];
void RCC_AHB1PeriphClockCmd(unsigned flag,unsigned enabled) { assert(flag==1&&enabled==1); clocks++; }
static int32_t published_error;static int published_valid;
void MotorTest_TrackFrame(int32_t error_x2,int valid) { published_error=error_x2;published_valid=valid; }
void TrackCenter_DrawStatus(const TrackCenter *c,uint16_t y,uint16_t h) { assert(!y && h); display_center=c;++status_calls; }
void TrackEdges_Process(TrackEdges *s,const uint8_t *p,uint16_t w,uint16_t h) { unsigned y;tracker_image=p;s->width=w;s->height=h;s->threshold=77;for(y=0;y<h;y++){s->left[y]=0;s->right[y]=w-1;} }
uint8_t TrackEdges_OtsuThreshold(const uint8_t *p,uint16_t w,uint16_t h) { (void)p;(void)w;(void)h;return 99; }
static void LCD_DisplayBinary8Lines(unsigned x,unsigned y,unsigned w,unsigned h,const uint8 *p,
    const int16_t *left,const int16_t *right,const int16_t *middle,unsigned lc,unsigned rc,unsigned mc,unsigned radius,unsigned threshold) {
    assert(mc==0xFFE0 && threshold==(left ? 77:99));++draw_calls;
    if (middle) { assert(left&&right);assert(middle[0]==(int)(w/2)); }
    assert(!x&&!y&&w&&h&&lc==0xF800&&rc==0x07E0&&radius==1);(void)left;(void)right;lcd_image=p;
}
'''
checks = r'''
int main(void) {
    unsigned i; for(i=0;i<19200;i++) original[i]=(uint8)(i%251);
    memcpy(saved,original,19200);
    Camera_ProcessFrame(original,160,120);
    Camera_DisplayProcessedFrame(original,160,120);
    { unsigned previous=status_calls;
      Camera_DisplayProcessedFrame(original,160,120);
      assert(draw_calls==2 && status_calls==previous); /* image refresh, text throttled */ }
    assert(tracker_image==lcd_image && !memcmp(saved,original,19200));
    assert(published_valid && published_error==-120);
    assert(display_center && display_center->middle_x2[90]==159 && display_center->error_x2==-120 && display_center->error_estimated);
#if CAMERA_UNDISTORT_MODE == CAMERA_UNDISTORT_MANUAL
    assert(Camera_IsUndistorted() && tracker_image!=original && clocks==1);
    for(i=0;i<19200;i++) {
        uint16_t index=UndistortManual_GetMap(160,120)->indices[i];
        assert(lcd_image[i]==(index<19200 ? original[index]:0));
    }
    Camera_ProcessFrame(original,160,120); assert(Camera_IsUndistorted());
#else
    assert(!Camera_IsUndistorted() && tracker_image==original && !clocks);
#endif
    test_time+=SystemCoreClock;Camera_DisplayProcessedFrame(saved,160,120); assert(lcd_image==saved && !display_center);
    return 0;
}
'''
for mode in [1, 0]:
    compile_run('app_mode_' + str(mode), preamble + app + checks,
                ['-DCAMERA_UNDISTORT_MODE=' + str(mode)])
print('PASS real app manual/off modes: corrected same-frame tracker/LCD, raw preserved, stale display fallback')
