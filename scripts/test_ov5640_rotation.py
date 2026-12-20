"""Check actual Gray8 conversion at both orientations and both bus formats."""
from pathlib import Path
import shutil
import subprocess
from test_ov5640_gray_capture import function, lookup_table
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'agent/ov5640_rotate180_20260929/tests'
C=r"""
#include <stdint.h>
#include <assert.h>
#include <string.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
#define CAM_CAPTURE_BPP 2U
#define CAM_Y_BYTE_OFFSET 0U
"""
CHECK=r"""
static uint8 src[38402], saved[38402], dst[19202];
int main(void) {
    const unsigned lengths[]={0,1,2,3,4,5,7,8,9,35,19200};
    for(unsigned i=0;i<sizeof(src);i++) src[i]=(uint8)(i*37U+i/11U);
    memcpy(saved,src,sizeof src);
    for(unsigned n=0;n<sizeof(lengths)/sizeof(lengths[0]);n++) {
        unsigned count=lengths[n];
        memset(dst,0xA5,sizeof dst);
        ov5640_convert_gray(dst+1,src+1,count);
        for(unsigned y=0;y<count;y++) {
            unsigned input=OV5640_GRAY_ROTATE_180 ? count-1-y : y;
#if CAM_SENSOR_RGB565
            unsigned p=src[1+2*input] | ((unsigned)src[2+2*input]<<8);
            unsigned r=(p>>11)&31, g=(p>>5)&63, b=p&31;
            r=(r<<3)|(r>>2); g=(g<<2)|(g>>4); b=(b<<3)|(b>>2);
            uint8 want=(uint8)((77*r+150*g+29*b+128)>>8);
#else
            uint8 want=src[1+2*input];
#endif
            assert(dst[1+y]==want);
        }
        assert(dst[0]==0xA5);
        for(unsigned i=count+1;i<sizeof(dst);i++) assert(dst[i]==0xA5);
        assert(memcmp(src,saved,sizeof src)==0);
    }
    return 0;
}
"""
def main():
    OUT.mkdir(parents=True,exist_ok=True)
    source=(ROOT/'Lib/cam/Source/ov5640.c').read_text(encoding='gbk')
    for rgb in (0,1):
        for rotate in (0,1):
            tables=''.join(lookup_table(source,n) for n in ('ov5640_gray_high','ov5640_gray_low')) if rgb else ''
            path=OUT/f'rgb{rgb}_rot{rotate}.c'
            path.write_text(C+tables+function(source,'ov5640_convert_gray')+CHECK,encoding='utf-8')
            exe=path.with_suffix('.exe')
            subprocess.run([shutil.which('gcc'),'-std=c99','-Wall','-Wextra','-Werror',f'-DCAM_SENSOR_RGB565={rgb}',f'-DOV5640_GRAY_ROTATE_180={rotate}',str(path),'-o',str(exe)],check=True)
            subprocess.run([str(exe)],check=True)
    print('PASS: 0/180 rotation, RGB565/YUYV, full frame, odd ROI, all loop tails, guards, source unchanged')
if __name__=='__main__': main()
