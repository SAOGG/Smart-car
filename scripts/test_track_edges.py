"""Real Otsu/binary white-run detector and real gray/binary LCD pixel loops.

Synthetic/OpenCV comparisons verify software, not board images or FPS.
"""
import ctypes as C
import json
from pathlib import Path
import random
import re
import shutil
import struct
import subprocess
import cv2
import numpy as np

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'agent/track_otsu_20261007/host'
OUT.mkdir(parents=True, exist_ok=True)
W,H=160,120
class State(C.Structure):
    _fields_=[('left',C.c_int16*H),('right',C.c_int16*H),
              ('left_found',C.c_uint8*H),('right_found',C.c_uint8*H),
              ('width',C.c_uint16),('height',C.c_uint16),('left_rows',C.c_uint16),
              ('right_rows',C.c_uint16),('pair_rows',C.c_uint16),('threshold',C.c_uint16),
              ('gradient_evaluations',C.c_uint32)]
gcc=shutil.which('gcc');assert gcc
bridge=OUT/'otsu_bridge.c'
bridge.write_text(r'''
#include "track_edges.h"
#include <stdio.h>
#include <string.h>
#include <fcntl.h>
#include <io.h>
int main(int argc,char **argv) {
    TrackEdges s;uint16_t w,h;uint32_t n;uint8_t image[19200],threshold;
    _setmode(0,_O_BINARY);_setmode(1,_O_BINARY);
    if(fread(&s,sizeof(s),1,stdin)!=1 || fread(&w,2,1,stdin)!=1 || fread(&h,2,1,stdin)!=1 ||
       fread(&n,4,1,stdin)!=1 || n>sizeof(image))return 2;
    if(n && fread(image,1,n,stdin)!=n)return 3;
    if(argc>1 && !strcmp(argv[1],"threshold")) {
        threshold=TrackEdges_OtsuThreshold(n?image:NULL,w,h);
        if(fwrite(&threshold,1,1,stdout)!=1)return 4;
    } else {
        TrackEdges_Process(&s,n?image:NULL,w,h);
        if(fwrite(&s,sizeof(s),1,stdout)!=1)return 4;
    }
    if(n && fwrite(image,1,n,stdout)!=n)return 5;
    return 0;
}
''',encoding='ascii')
exe=OUT/'otsu_bridge.exe'
subprocess.run([gcc,'-std=c99','-O2','-Wall','-Wextra','-Werror','-I',str(ROOT/'Code'),
                str(ROOT/'Code/track_edges.c'),str(bridge),'-o',str(exe)],check=True)
def invoke(data,state=None,w=W,h=H,threshold=False):
    state=state or State();data=bytes(data)
    packet=bytes(state)+struct.pack('<HHI',w,h,len(data))+data
    raw=subprocess.run([str(exe),*(['threshold'] if threshold else [])],
                       input=packet,capture_output=True,check=True).stdout
    size=1 if threshold else C.sizeof(State)
    assert raw[size:]==data,'source mutated'
    return raw[0] if threshold else State.from_buffer_copy(raw[:size])

reports=[]
def frame(l,r,bg=45,road=195,noise=0):
    rng=random.Random(42);data=bytearray(W*H)
    for y in range(H):
        for x in range(W):
            v=road if l(y)<=x<r(y) else bg
            data[y*W+x]=max(0,min(255,v+rng.randint(-noise,noise)))
    return data
def check(name,data,l=None,r=None,pairs=None,state=None):
    s=invoke(data,state)
    assert (s.width,s.height)==(W,H) and s.gradient_evaluations==0
    assert s.left_rows==sum(s.left_found) and s.right_rows==sum(s.right_found)
    assert s.pair_rows==sum(a and b for a,b in zip(s.left_found,s.right_found))
    for y in range(H):
        assert 0<=s.left[y]<W and 0<=s.right[y]<W
        if not s.left_found[y]:assert s.left[y]==0
        if not s.right_found[y]:assert s.right[y]==159
        if l is not None:assert s.left[y]==l(y),(name,y,s.left[y],l(y))
        if r is not None:assert s.right[y]==r(y)-1,(name,y,s.right[y],r(y)-1)
    if pairs is not None:assert s.pair_rows==pairs,(name,s.pair_rows,pairs)
    reports.append({'name':name,'threshold':s.threshold,'pairs':s.pair_rows})
    return s

# Compare actual C threshold with OpenCV Otsu for deterministic histograms.
rng=np.random.default_rng(7)
images=[np.full((H,W),v,dtype=np.uint8) for v in [0,45,200,255]]
images += [np.tile(np.arange(160,dtype=np.uint8),(H,1)),
           np.where(np.indices((H,W))[1]<80,45,195).astype(np.uint8)]
images += [rng.integers(0,256,(H,W),dtype=np.uint8) for _ in range(50)]
images += [np.clip(rng.normal(100,30,(H,W)),0,255).astype(np.uint8) for _ in range(50)]
for im in images:
    expected,_=cv2.threshold(im,0,255,cv2.THRESH_BINARY|cv2.THRESH_OTSU)
    actual=invoke(im.tobytes(),threshold=True)
    assert actual==int(expected),(actual,expected)
reports.append({'name':'106-histograms-OpenCV-exact','pass':True})
straight=frame(lambda y:35,lambda y:125)
s=check('straight',straight,lambda y:35,lambda y:125,120)
assert s.threshold==45
curve_l=lambda y:30+(H-y)*(H-y)//500
curve_r=lambda y:125+(H-y)*(H-y)//600
curve=frame(curve_l,curve_r)
check('curve',curve,curve_l,curve_r,120)
check('perspective',frame(lambda y:70-y//3,lambda y:90+y//3),
      lambda y:70-y//3,lambda y:90+y//3,120)
check('noise',frame(lambda y:35,lambda y:125,noise=10),lambda y:35,lambda y:125,120)
check('dark-exposure',frame(lambda y:35,lambda y:125,bg=20,road=80),lambda y:35,lambda y:125,120)
check('bright-exposure',frame(lambda y:35,lambda y:125,bg=100,road=230),lambda y:35,lambda y:125,120)
check('minimum-run',frame(lambda y:76,lambda y:84),lambda y:76,lambda y:84,120)
for v in [0,45,200,255]:
    s=check('uniform-'+str(v),bytes([v])*(W*H),pairs=0)
    assert s.left_rows==s.right_rows==0
s=check('left-clipped',frame(lambda y:-10,lambda y:110),r=lambda y:110,pairs=0)
assert s.right_rows==120 and s.left_rows==0
s=check('right-clipped',frame(lambda y:40,lambda y:200),l=lambda y:40,pairs=0)
assert s.left_rows==120 and s.right_rows==0
broken=bytearray(straight)
for y in range(65,71):broken[y*W:(y+1)*W]=bytes([255])*W
s=check('white-gap',broken,pairs=114)
assert all(not s.left_found[y] and not s.right_found[y] for y in range(65,71))
assert s.left_found[0] and s.left_found[119] and s.left_found[64] and s.left_found[71]
speckle=bytearray(straight)
for y in range(H):speckle[y*W+15]=255;speckle[y*W+80]=0
s=check('no-filter-single-black-splits-road',speckle,lambda y:81,lambda y:125,120)
# Raw binarization intentionally preserves isolated pixels after the user's request.
assert s.left_found[0] and s.left[0]==81
extra=bytearray(straight)
for y in range(H):extra[y*W+5:y*W+20]=bytes([195])*15
check('other-white-run',extra,lambda y:35,lambda y:125,120)
check('large-frame-motion',frame(lambda y:100,lambda y:140),lambda y:100,lambda y:140,120,state=s)
for w,h,data in [(W+1,H,straight),(W,H+1,straight),(0,H,b''),(W,0,b''),(W,H,b'')]:
    z=invoke(data,w=w,h=h)
    assert z.width==z.height==0 and all(v==-1 for v in z.left) and all(v==-1 for v in z.right)
small=invoke(bytes([45,45,195,195,195,195,195,45]),w=8,h=1)
assert small.width==8 and small.height==1
reports.append({'name':'invalid-and-small-dimensions','pass':True})

# Extract real display code and replace only the SPI data sink with a pixel log.
lcd = (ROOT/'Lib/lcd/Source/lcd_spi_154.c').read_text(encoding='gbk')
def extract(signature):
    start=lcd.index(signature); body=lcd.index('{',start); end=body+1; depth=1
    while depth:
        depth+=(lcd[end]=='{')-(lcd[end]=='}'); end+=1
    return lcd[start:end]
helper = extract('static void LCD_EdgeSpan(')
display = extract('void LCD_DisplayGray8Edges(')
display = display.replace('LCD_SPI->DR = pixel;', 'output[count++]=pixel;')
fixture = r'''
#include <stdint.h>
#include <stddef.h>
#include <assert.h>
#include <stdio.h>
#define LCD_Width 8
#define LCD_Height 6
#define SPI_I2S_FLAG_BSY 2
#define SPI_I2S_FLAG_TXE 1
#define SPI_CR1_SPE 4
#define SPI_CR1_DFF 8
#define RESET 0
#define LCD_CS_L ((void)0)
#define LCD_CS_H ((void)0)
static struct { unsigned SR,CR1,DR; } spi={1,4,0};
#define LCD_SPI (&spi)
static uint16_t LCD_Gray565Lut[256], output[100];
static unsigned count;
static void LCD_SetAddress(unsigned x,unsigned y,unsigned x2,unsigned y2)
{ assert(x<=x2 && x2<LCD_Width && y<=y2 && y2<LCD_Height); }
'''
checks = r'''
int main(void) {
    uint8_t image[24]; int16_t left[4]={1,2,-1,2},right[4]={4,4,-1,4}; unsigned i;
    for(i=0;i<256;i++) LCD_Gray565Lut[i]=(uint16_t)i;
    for(i=0;i<24;i++) image[i]=(uint8_t)(i+1);
    LCD_DisplayGray8Edges(0,0,6,4,image,left,right,0xF800,0x07E0,0);
    assert(count==24 && output[1]==0xF800 && output[4]==0x07E0);
    for(i=12;i<18;i++) assert(output[i]==image[i]); /* missing row: original gray */
    assert(output[20]==0xF800 && output[22]==0x07E0);
    count=0;
    LCD_DisplayGray8Edges(6,4,6,4,image,NULL,NULL,0xF800,0x07E0,1);
    assert(count==4 && output[0]==1 && output[1]==2 && output[2]==7 && output[3]==8);
    count=0; left[0]=-1; right[0]=99;
    LCD_DisplayGray8Edges(0,0,6,1,image,left,right,0xF800,0x07E0,1);
    assert(count==6); for(i=0;i<6;i++) assert(output[i]==image[i]);
    count=0; LCD_DisplayGray8Edges(0,0,6,4,NULL,left,right,1,2,1); assert(count==0);
    assert(spi.CR1==SPI_CR1_SPE);
    puts("LCD overlay: colors, missing-row gaps, clipping/stride, invalid edges, SPI restore PASS");
    return 0;
}
'''
source=OUT/'lcd_overlay_host.c'; source.write_text(fixture+helper+'\n'+display+'\n'+checks,encoding='utf-8')
exe=OUT/'lcd_overlay_host.exe'
subprocess.run([gcc,'-std=c99','-Wall','-Wextra','-Werror',str(source),'-o',str(exe)],check=True)
subprocess.run([str(exe)],check=True)
reports.append({'name':'LCD-overlay-stream','pass':True})
(OUT/'test_results.json').write_text(json.dumps(reports,indent=2),encoding='utf-8')
print(json.dumps(reports,indent=2))

