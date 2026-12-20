"""Run actual trace C with GPIO/time mocks; test bounded buffers and wire parsing."""
from pathlib import Path
import shutil,subprocess,struct
from test_ov5640_gray_capture import function
from capture_camera_sync_trace import decode
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'agent/ov5640_sync_trace_20260929/host';OUT.mkdir(parents=True,exist_ok=True)
s=(ROOT/'MY/main.c').read_text(encoding='gbk')
c=r'''
#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
typedef uint32_t uint32;typedef uint8_t uint8;
#define STATUS_ERROR 1
#define MAIN_SYNC_TRACE_EDGES 256U
static struct{uint32 MODER,PUPDR,AFR[2];} gpio={2U<<14,1U<<14,{13U<<28,0}};
#define DCMI_VSYNC_PORT (&gpio)
#define DCMI_VSYNC_PIN 128
static struct{uint32 CYCCNT;} dwt;
#define DWT (&dwt)
static uint32 SystemCoreClock=1000,busy,ticks,flat,fast,words[524],size;
static uint32 main_sync_trace[524];
static uint8 Camera_DcmiGetBusy(void){return busy;}
static uint8 GPIO_ReadInputDataBit(void*p,unsigned pin){assert(p==&gpio&&pin==128);ticks+=10;dwt.CYCCNT+=10;return flat?0:fast?(ticks/10)&1:(ticks%100>=50);}
static unsigned Main_UartSendPacket(char k,unsigned seq,unsigned w,unsigned h,const uint8 *p,uint32 n){assert(k=='W'&&!seq&&!w&&!h&&n<=sizeof words);memcpy(words,p,n);size=n;return 1;}
'''+function(s,'Main_UartTraceVsync')+r'''
int main(void){
 Main_UartTraceVsync();assert(words[2]==500&&words[5]==10&&words[6]==10&&!words[7]&&size==128);
 assert(words[9]==gpio.MODER&&words[10]==gpio.PUPDR&&words[11]==gpio.AFR[0]);
 for(unsigned i=1;i<10;i++)assert(words[12+2*i]-words[10+2*i]==50&&words[13+2*i]!=words[11+2*i]);
 dwt.CYCCNT=UINT32_MAX-100;Main_UartTraceVsync();assert(words[2]==500&&words[6]==10);
 flat=1;Main_UartTraceVsync();assert(!words[5]&&size==48);
 busy=1;unsigned before=ticks;Main_UartTraceVsync();assert(words[1]&&ticks==before&&size==48);busy=0;
 flat=0;fast=1;SystemCoreClock=100000;Main_UartTraceVsync();assert(words[5]==5000&&words[6]==256&&words[7]==4744&&size==2096);
 puts("PASS actual trace: timing, wrap, no signal, GPIO readback, busy refusal, buffer overflow bounded");
}
'''
p=OUT/'trace.c';exe=OUT/'trace.exe';p.write_text(c,encoding='utf-8');subprocess.run([shutil.which('gcc'),'-std=c99','-Wall','-Wextra','-Werror',str(p),'-o',str(exe)],check=True);subprocess.run([str(exe)],check=True)
words=[1,0,500,1000,0,3,3,0,10,2<<14,0,13<<28,40,1,90,0,140,1]
r=decode(struct.pack('<18I',*words));assert r['pb7']=={'mode':2,'pull':0,'alternate_function':13};assert r['completed_high_us']==[50000] and r['completed_low_us']==[50000]
for index,value in [(0,2),(1,1),(6,257),(7,1),(14,30),(15,1),(17,2)]:
    bad=words.copy();bad[index]=value
    try:decode(struct.pack('<18I',*bad))
    except ValueError:pass
    else:raise AssertionError((index,value))
print('PASS host trace schema, widths, GPIO decode and malformed edge rejection')
