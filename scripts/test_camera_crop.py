"""Verify in-place center crop and enlargement used by the image pipeline."""
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'agent/camera_capture_crop_20261029/host'


def main():
    source = (ROOT / 'Code/image.c').read_text(encoding='gbk')
    match = re.search(
        r'static void Image_CropAndScaleGray8\(.*?^}', source, re.M | re.S)
    if match is None:
        raise SystemExit('production crop function not found')

    OUT.mkdir(parents=True, exist_ok=True)
    c_source = r'''
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
''' + match.group(0) + r'''
int main(void) {
    uint8 frame[160U * 120U];
    uint8 small[8U * 8U];
    uint32 x,y;
    for(y=0;y<120U;y++)for(x=0;x<160U;x++)frame[y*160U+x]=(uint8)(x+y);
    Image_CropAndScaleGray8(frame,160U,120U);
    assert(frame[0]==35U);
    assert(frame[60U*160U+80U]==140U);
    assert(frame[119U*160U+159U]==243U);
    for(y=0;y<8U;y++)for(x=0;x<8U;x++)small[y*8U+x]=(uint8)(x+10U*y);
    Image_CropAndScaleGray8(small,8U,8U);
    assert(small[0]==11U);
    assert(small[4U*8U+4U]==44U);
    assert(small[7U*8U+7U]==66U);
    puts("PASS center 3/4 crop, in-place 4/3 enlargement and edge mapping");
}
'''
    generated = OUT / 'camera_crop.c'
    binary = OUT / 'camera_crop.exe'
    generated.write_text(c_source, encoding='utf-8')
    subprocess.run([shutil.which('gcc') or 'gcc', '-std=c99', '-O2', '-Wall',
                    '-Wextra', '-Werror', str(generated), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
