"""Verify actual idle snapshot rebinding preserves existing binding on errors."""
from pathlib import Path
import shutil,subprocess
from test_ov5640_gray_capture import function
ROOT=Path(__file__).resolve().parents[1];OUT=ROOT/'agent/ov5640_ahead60_20260929/host';OUT.mkdir(parents=True,exist_ok=True)
s=(ROOT/'Lib/cam/Source/dcmi.c').read_text(encoding='gbk')
c='''#include <stdint.h>
#include <stddef.h>
#include <assert.h>
#include <stdio.h>
typedef uintptr_t uint32;typedef uint8_t uint8;typedef int status_enum;
enum {STATUS_OK,STATUS_ERROR,STATUS_PARAM,STATUS_BUSY};
static unsigned dcmi_busy_flag,dcmi_stream_owned,barriers;
static uint8 *dcmi_buffer_ptr;
static uint32 dcmi_buffer_size=38400;
#define __DMB() (++barriers)
'''+function(s,'Camera_DcmiSnapshotSetBuffer')+'''
int main(void){
 uint8 *a=(uint8 *)(uintptr_t)0x20001000,*b=(uint8 *)(uintptr_t)0x20010000;
 assert(Camera_DcmiSnapshotSetBuffer(b,38400)==STATUS_ERROR);
 dcmi_buffer_ptr=a;dcmi_busy_flag=1;assert(Camera_DcmiSnapshotSetBuffer(b,38400)==STATUS_BUSY&&dcmi_buffer_ptr==a);
 dcmi_busy_flag=0;dcmi_stream_owned=1;assert(Camera_DcmiSnapshotSetBuffer(b,38400)==STATUS_BUSY&&dcmi_buffer_ptr==a);dcmi_stream_owned=0;
 assert(Camera_DcmiSnapshotSetBuffer(NULL,38400)==STATUS_PARAM);
 assert(Camera_DcmiSnapshotSetBuffer(b+1,38400)==STATUS_PARAM);
 assert(Camera_DcmiSnapshotSetBuffer(b,19200)==STATUS_PARAM&&dcmi_buffer_ptr==a&&!barriers);
 assert(Camera_DcmiSnapshotSetBuffer(b,38400)==STATUS_OK&&dcmi_buffer_ptr==b&&barriers==1);
 assert(Camera_DcmiSnapshotSetBuffer(a,38400)==STATUS_OK&&dcmi_buffer_ptr==a&&barriers==2);
 puts("PASS actual idle snapshot rebind: busy/stream/uninitialized/size/alignment checks and alternating bindings");
}
'''
p=OUT/'rebind.c';exe=OUT/'rebind.exe';p.write_text(c,encoding='utf-8');subprocess.run([shutil.which('gcc'),'-std=c99','-Wall','-Wextra','-Werror',str(p),'-o',str(exe)],check=True);subprocess.run([str(exe)],check=True)
