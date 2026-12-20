"""Exercise actual firmware edge lease/ack code; board signals are not simulated."""
from pathlib import Path
import shutil
import subprocess
from test_ov5640_driver import function

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'agent/ov5640_edge_trial_20260929/host'
OUT.mkdir(parents=True, exist_ok=True)
source = (ROOT / 'MY/main.c').read_text(encoding='gbk')
c = r'''
#include <stdint.h>
#include <assert.h>
#include <string.h>
#include <stdio.h>
typedef uint8_t uint8; typedef uint16_t uint16; typedef uint32_t uint32;
typedef int status_enum;
enum {STATUS_OK,STATUS_ERROR,STATUS_PARAM,STATUS_TIMEOUT,STATUS_BUSY};
static struct {uint32 CYCCNT;} dwt;
static struct {uint32 CR;} dcmi;
#define DWT (&dwt)
#define DCMI (&dcmi)
#define DCMI_CR_PCKPOL 0x20U
#define MAIN_EDGE_TRIAL_MS 8000U
static uint32 SystemCoreClock=168000000U;
static uint8 main_edge_trial_active,busy;
static uint32 main_edge_trial_started,ack[6],calls;
static int setter_result,read_result;
static uint8 Camera_DcmiGetBusy(void){return busy;}
static int Camera_DcmiSetPixelClockEdge(uint8 rising){
 calls++; if(setter_result)return setter_result;
 dcmi.CR=rising?DCMI_CR_PCKPOL:0;return STATUS_OK;
}
static int CAM_ReadReg(uint16 a,uint8 *v){assert(a==0x302c);*v=2;return read_result;}
static uint8 Main_UartSendPacket(uint8 k,uint8 s,uint16 w,uint16 h,const uint8*p,uint32 n){
 assert(k=='A'&&!s&&!w&&!h&&n==sizeof ack);memcpy(ack,p,n);return 1;
}
'''
c += function(source, 'Main_EdgeTrialPoll') + '\n'
c += function(source, 'Main_UartEdgeControl') + '\n'
c += r'''
int main(void){
 Main_UartEdgeControl('L');assert(main_edge_trial_active && !ack[2] && ack[3] && ack[4]==2);
 dwt.CYCCNT=SystemCoreClock*7U;Main_EdgeTrialPoll();assert(main_edge_trial_active);
 dwt.CYCCNT=SystemCoreClock*8U;busy=1;Main_EdgeTrialPoll();assert(main_edge_trial_active);
 busy=0;setter_result=STATUS_TIMEOUT;Main_EdgeTrialPoll();assert(main_edge_trial_active);
 setter_result=0;Main_EdgeTrialPoll();assert(!main_edge_trial_active && dcmi.CR);
 dwt.CYCCNT=UINT32_MAX-100U;Main_UartEdgeControl('L');
 dwt.CYCCNT+=SystemCoreClock*8U;Main_EdgeTrialPoll();assert(!main_edge_trial_active && dcmi.CR);
 setter_result=STATUS_BUSY;Main_UartEdgeControl('L');assert(!main_edge_trial_active && ack[1]==STATUS_BUSY);
 setter_result=0;Main_UartEdgeControl('L');Main_UartEdgeControl('H');assert(!main_edge_trial_active && ack[2]);
 uint32 saved=calls;read_result=STATUS_ERROR;Main_UartEdgeControl('A');assert(calls==saved&&ack[4]==UINT32_MAX);
 puts("PASS actual edge trial: bounded lease, wraparound, busy/stop failures, restore and ack");
}
'''
path, exe = OUT/'edge_trial.c', OUT/'edge_trial.exe'
path.write_text(c,encoding='utf-8')
subprocess.run([shutil.which('gcc') or 'gcc','-std=c99','-Wall','-Wextra','-Werror',str(path),'-o',str(exe)],check=True)
subprocess.run([str(exe)],check=True)

from unittest.mock import patch
import camera_edge_trial as host
initial = dict(pad_control=2, rising=True, active=False)
falling = dict(pad_control=2, rising=False, active=True)
with patch.object(host, 'control', side_effect=[initial, initial, falling, falling, initial]) as ctl:
    with patch.object(host, 'window', return_value={'fixture': True}):
        report = host.compare('FAKE')
    assert [x.args[1] for x in ctl.call_args_list] == ['A','H','L','A','H']
    assert report['restored']['rising']
with patch.object(host, 'control', side_effect=[initial, initial, falling, initial]) as ctl:
    with patch.object(host, 'window', side_effect=[{}, TimeoutError('lost reply')]):
        try:
            host.compare('FAKE')
            raise AssertionError('Expected timeout')
        except TimeoutError:
            pass
    assert ctl.call_args_list[-1].args[1] == 'H'
print('PASS host restores rising after completed comparison and failed measurement')
