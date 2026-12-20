"""Exercise production corner repair and same-frame LCD overlays with host stubs."""
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'agent/right_angle_lines_20261030/host'


def main():
    source = (ROOT / 'Code/image.c').read_text(encoding='gbk')
    source = '\n'.join(line for line in source.splitlines()
                       if not line.startswith('#include '))
    fixture = r'''
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#include "image.h"
#define CAM_WIDTH 160
#define CAM_HEIGHT 120
#define CAMERA_IMAGE_X 40
#define CAMERA_IMAGE_Y 0
static unsigned gray_calls, line_calls, vision_calls;
static int16_t lcd_left[120], lcd_right[120], lcd_middle[120];
static const uint8_t *lcd_image;
static const uint8_t *CameraUndistort_Frame(const uint8_t *p, uint16_t w, uint16_t h)
{ (void)w; (void)h; return p; }
static void MotorCtrl_UpdateVision(int16_t error, uint8_t valid)
{ (void)error; (void)valid; vision_calls++; }
static void LCD_DisplayGray8(uint16_t x, uint16_t y, uint16_t w, uint16_t h,
                            const uint8_t *p)
{ assert(x==40 && y==0 && w==160 && h==120); gray_calls++; lcd_image=p; }
static void LCD_DisplayGray8Lines(uint16_t x, uint16_t y, uint16_t w, uint16_t h,
    const uint8_t *p, const int16_t *l, const int16_t *r, const int16_t *m,
    uint16_t lc, uint16_t rc, uint16_t mc, uint16_t radius)
{
    assert(x==40 && y==0 && w==160 && h==120);
    assert(lc==0xFFE0 && rc==0x07E0 && mc==0xF800 && radius==1);
    assert(l && r && m);
    memcpy(lcd_left,l,sizeof(lcd_left));
    memcpy(lcd_right,r,sizeof(lcd_right));
    memcpy(lcd_middle,m,sizeof(lcd_middle));
    line_calls++; lcd_image=p;
}
'''
    checks = r'''
static uint8_t frame[160*120], other_frame[160*120];

static void setup_rows(void)
{
    unsigned i;
    img_width=160; img_height=120;
    for(i=0;i<120;i++) find_line.midline[i]=80;
}

static void check_connection(void)
{
    int y, previous, feature, right;
    setup_rows(); ConnectLine(80,119,0,40);
    assert(find_line.midline[119]==80 && find_line.midline[40]==0);
    assert(find_line.midline[39]==80);
    assert(find_line.midline[80]>0 && find_line.midline[80]<80);
    previous=0;
    for(y=40;y<120;y++) {
        assert(find_line.midline[y]>=previous && find_line.midline[y]<=80);
        previous=find_line.midline[y];
    }
    setup_rows(); ConnectLine(80,119,159,65);
    assert(find_line.midline[119]==80 && find_line.midline[65]==159);
    assert(find_line.midline[64]==80);
    assert(find_line.midline[90]>80 && find_line.midline[90]<159);
    previous=159;
    for(y=65;y<120;y++) {
        assert(find_line.midline[y]<=previous && find_line.midline[y]>=80);
        previous=find_line.midline[y];
    }
    ConnectLine(9,7,9,7); assert(find_line.midline[7]==9);
    ConnectLine(160,7,160,7); assert(find_line.midline[7]==9);
    ConnectLine(10,120,10,120); assert(find_line.midline[7]==9);
    /* A near corner makes DDA visit rows repeatedly; anchors must stay exact. */
    for(feature=21;feature<=90;feature++) for(right=0;right<2;right++) {
        setup_rows(); ConnectLine(80,119,right?159:0,feature);
        assert(find_line.midline[119]==80);
        assert(find_line.midline[feature]==(right?159:0));
        for(y=feature;y<119;y++) {
            assert(find_line.midline[y]<160);
            if(right) assert(find_line.midline[y]>=find_line.midline[y+1]);
            else assert(find_line.midline[y]<=find_line.midline[y+1]);
        }
    }
}

static void corner_frame(int right)
{
    int y,x;
    memset(frame,0,sizeof(frame));
    for(y=31;y<120;y++) {
        int lo=60,hi=100;
        if(y<=65) { lo=right?78:0; hi=right?159:82; }
        for(x=lo;x<=hi;x++) frame[y*160+x]=255;
    }
}

static void check_corner(int right)
{
    int y;
    corner_frame(right);
    Image_ProcessFrame(frame,160,120);
    assert(Image_GetRightAngle()==(right?2:1));
    /* Center crop maps the raw white start at y=31 to processed y=22. */
    assert((right?right_y:left_y)==21);
    assert(find_line.midline[119]==80);
    assert(find_line.midline[21]==(right?159:0));
    assert(right ? Image_GetError()>0 : Image_GetError()<0);
    Image_DisplayProcessedFrame(frame,160,120);
    assert(lcd_image==last_processed);
    assert(lcd_middle[119]==80 && lcd_middle[21]==(right?159:0));
    for(y=0;y<120;y++) {
        assert(lcd_middle[y]>=-1 && lcd_middle[y]<160);
        assert(lcd_left[y]>=-1 && lcd_left[y]<160);
        assert(lcd_right[y]>=-1 && lcd_right[y]<160);
        if(y<5 || y>100) assert(lcd_left[y]==-1 && lcd_right[y]==-1);
    }
    assert(lcd_left[20]==-1 && lcd_right[20]==-1);
}

int main(void)
{
    int x,y;
    unsigned before;
    check_connection();
    check_corner(0);
    check_corner(1);
    /* A new ordinary frame must clear the last corner and bottom extension. */
    memset(frame,0,sizeof(frame));
    for(y=0;y<120;y++) for(x=61;x<100;x++) frame[y*160+x]=255;
    Image_ProcessFrame(frame,160,120);
    assert(Image_GetRightAngle()==0 && Image_GetErrorValid());
    Image_DisplayProcessedFrame(frame,160,120);
    assert(lcd_left[100]==find_line.leftline[100]);
    assert(lcd_right[100]==find_line.rightline[100]);
    assert(lcd_middle[100]==find_line.midline[100]);
    assert(lcd_left[4]==-1 && lcd_right[4]==-1 && lcd_middle[4]==-1);
    for(y=101;y<120;y++) assert(lcd_middle[y]==-1);
    /* Missing boundaries are omitted rather than drawn at 0/159. */
    memset(frame,0,sizeof(frame));
    Image_ProcessFrame(frame,160,120);
    Image_DisplayProcessedFrame(frame,160,120);
    for(y=5;y<=100;y++) {
        assert(lcd_left[y]==-1 && lcd_right[y]==-1);
        assert(lcd_middle[y]==80);
    }
    /* Foreign/invalid frames never receive stale line overlays. */
    before=line_calls;
    Image_DisplayProcessedFrame(other_frame,160,120);
    assert(line_calls==before && gray_calls==1 && lcd_image==other_frame);
    Image_ProcessFrame(NULL,160,120);
    assert(!Image_GetErrorValid());
    Image_DisplayProcessedFrame(frame,160,120);
    assert(line_calls==before && gray_calls==2);
    Image_DisplayProcessedFrame(frame,161,120);
    assert(gray_calls==2 && vision_calls==5);
    puts("PASS production image: bounded left/right corner lines, error signs, grayscale overlay colors/coordinates, lost edges omitted, no stale overlays");
    return 0;
}
'''
    OUT.mkdir(parents=True, exist_ok=True)
    generated = OUT / 'image_right_angle.c'
    generated.write_text(fixture + source + checks, encoding='utf-8')
    binary = OUT / 'image_right_angle.exe'
    subprocess.run([shutil.which('gcc') or 'gcc', '-std=c99', '-O2', '-Wall',
                    '-Wextra', '-Werror', '-I', str(ROOT / 'Code'), str(generated),
                    '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
