"""Test actual VSYNC probe using GPIO/time mocks and host preview restoration."""
from pathlib import Path
import shutil,subprocess
from unittest.mock import patch
from test_ov5640_gray_capture import function
import probe_camera_sync as host
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'agent/ov5640_sync_probe_20260929/host';OUT.mkdir(parents=True,exist_ok=True)
source=(ROOT/'MY/main.c').read_text(encoding='gbk')
c=r'''
#include <assert.h>
#include <stdint.h>
#include <string.h>
#include <stdio.h>
typedef uint32_t uint32;typedef uint8_t uint8;
#define STATUS_ERROR 1
#define DCMI_VSYNC_PORT 2
#define DCMI_VSYNC_PIN 128
static uint32 SystemCoreClock=1000,busy,ticks,flat,words[10],length;
static uint8 main_preview_enabled;
static struct {uint32 CYCCNT;} dwt;
#define DWT (&dwt)
static uint8 Camera_DcmiGetBusy(void){return busy;}
static uint8 GPIO_ReadInputDataBit(unsigned port,unsigned pin){assert(port==2&&pin==128);ticks+=10;dwt.CYCCNT+=10;return flat?0:(ticks%100>=50);}
static unsigned Main_UartSendPacket(char kind,unsigned seq,unsigned w,unsigned h,const uint8 *data,uint32 n){assert((kind=='V'&&n==40)||(kind=='P'&&n==8));assert(!seq&&!w&&!h);length=n;memcpy(words,data,n);return 1;}
'''+function(source,'Main_UartMeasureVsync')+function(source,'Main_UartPreviewControl')+r'''
int main(void){
 Main_UartMeasureVsync();assert(length==40&&words[0]==1&&!words[1]);
 assert(words[2]==20&&words[3]==20&&words[4]==2000&&words[5]==1000);
 assert(words[6]==100&&words[7]==100&&words[8]==10&&words[9]==200);
 dwt.CYCCNT=UINT32_MAX-100;Main_UartMeasureVsync();assert(words[2]==20&&words[4]==2000&&words[6]==100);
 flat=1;Main_UartMeasureVsync();assert(!words[2]&&!words[3]&&!words[6]&&!words[7]&&words[4]==2000);
 busy=1;unsigned before=ticks;Main_UartMeasureVsync();assert(words[1]==STATUS_ERROR&&ticks==before);
 busy=0;SystemCoreClock=0;Main_UartMeasureVsync();assert(words[1]==STATUS_ERROR&&ticks==before);
 Main_UartPreviewControl(0);assert(!main_preview_enabled&&length==8&&!words[1]);
 Main_UartPreviewControl(1);assert(main_preview_enabled&&words[1]==1);
 puts("PASS actual GPIO probe frequency, period, missing signal, busy refusal, wrap and preview ACK");
}
'''
p=OUT/'probe.c';exe=OUT/'probe.exe';p.write_text(c,encoding='utf-8');subprocess.run([shutil.which('gcc'),'-std=c99','-Wall','-Wextra','-Werror',str(p),'-o',str(exe)],check=True);subprocess.run([str(exe)],check=True)
with patch.object(host,'command',return_value={}) as cmd,patch.object(host,'window',side_effect=TimeoutError):
    try:host.compare('MOCK',1)
    except TimeoutError:pass
    else:raise AssertionError('Expected measurement failure')
    assert [x.args[1] for x in cmd.call_args_list]==['V','N','P']
print('PASS host restores preview after measurement failure')
