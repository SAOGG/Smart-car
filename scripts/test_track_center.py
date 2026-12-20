"""Exercise real center calculation and LCD overlay C with recorded LCD calls."""
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / 'agent/track_center_sum_20261006/host'
OUT.mkdir(parents=True, exist_ok=True)
gcc = shutil.which('gcc')
assert gcc, 'gcc required'

def run(name, code):
    path = OUT / (name + '.c')
    exe = OUT / (name + '.exe')
    path.write_text(code, encoding='utf-8')
    subprocess.run([gcc, '-std=c99', '-O2', '-Wall', '-Wextra', '-Werror',
                    '-I', str(ROOT / 'Code'), str(path),
                    str(ROOT / 'Code/track_center.c'), '-o', str(exe)], check=True)
    print(subprocess.run([str(exe)], check=True, capture_output=True, text=True).stdout.strip())

run('center_core', r'''
#include "track_center.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
static TrackEdges e, saved;
static TrackCenter c;
static char lines[2][TRACK_CENTER_TEXT_CHARS+1];
static void setup(int l,int r) {
    int y; memset(&e,0,sizeof(e));e.width=160;e.height=120;
    for(y=0;y<120;y++) { e.left[y]=l;e.right[y]=r;e.left_found[y]=e.right_found[y]=1; }
}
static void check(int mid,int err,int est,const char *a,const char *b) {
    saved=e;TrackCenter_Process(&c,&e);assert(!memcmp(&saved,&e,sizeof(e)));
    assert(c.error_valid && c.actual_x2==mid && c.error_x2==err && c.error_estimated==est);
    assert(c.expected_x2==160 && c.samples==120);
    TrackCenter_Format(&c,lines);
    assert(strlen(lines[0])==18 && strlen(lines[1])==18);
    assert(!strncmp(lines[0],a,strlen(a)) && !strncmp(lines[1],b,strlen(b)));
    assert(lines[0][17]==' ');
}
int main(void) {
    int y;
    setup(35,125);check(160,0,0,"MID=80.0px","ERR=+0.0px");
    setup(15,105);check(120,-4800,0,"MID=60.0px","ERR=-2400.0px");
    setup(55,145);check(200,4800,0,"MID=100.0px","ERR=+2400.0px");
    setup(35,124);check(159,-120,0,"MID=79.5px","ERR=-60.0px");
    setup(0,159);memset(e.left_found,0,120);memset(e.right_found,0,120);
    check(159,-120,1,"MID=79.5px EST","ERR=-60.0px EST");
    for(y=0;y<120;y++) assert(c.middle_x2[y]==159);
    setup(0,125);e.left_found[90]=0;check(125,-4200,1,"MID=62.5px EST","ERR=-2100.0px EST");
    setup(35,125);e.left_found[20]=0;check(160,0,1,"MID=80.0px EST","ERR=+0.0px EST");
    setup(35,125);e.left[0]+=2;
    check(160,2,0,"MID=80.0px","ERR=+1.0px"); /* first row must contribute */
    e.left[119]-=4;check(160,-2,0,"MID=80.0px","ERR=-1.0px"); /* last row too */
    setup(35,125);for(y=0;y<120;y++) e.left[y]+=(y%2?20:-20);
    check(160,0,0,"MID=80.0px","ERR=+0.0px"); /* signed cancellation */
    setup(35,125);e.left[0]+=1;
    check(160,1,0,"MID=80.0px","ERR=+0.5px"); /* sum before any rounding */
    setup(35,125);for(y=88;y<=92;y++) e.left[y]+=2*(y-88);
    check(160,20,0,"MID=80.0px","ERR=+10.0px");
    e.left[90]=-1;TrackCenter_Process(&c,&e);assert(c.samples==119 && c.middle_x2[90]==-1 && c.error_x2==16);
    for(y=0;y<120;y++) e.left[y]=-1;
    TrackCenter_Process(&c,&e);assert(!c.error_valid && !c.samples);
    TrackCenter_Format(&c,lines);assert(!strcmp(lines[0],"MID=--            "));
    assert(!strcmp(lines[1],"ERR=--            "));
    setup(0,159);e.height=1;TrackCenter_Process(&c,&e);assert(c.samples==1 && c.error_x2==-1);
    setup(0,0);memset(e.left_found,0,120);
    check(0,-19200,1,"MID=0.0px EST","ERR=-9600.0px EST");
    setup(159,159);memset(e.right_found,0,120);
    check(318,18960,1,"MID=159.0px EST","ERR=+9480.0px EST");
    setup(0,159);e.width=161;TrackCenter_Process(&c,&e);assert(!c.width && !c.error_valid);
    e.width=160;e.height=121;TrackCenter_Process(&c,&e);assert(!c.height);
    TrackCenter_Process(&c,NULL);assert(!c.error_valid && c.middle_x2[0]==-1);
    TrackCenter_Process(NULL,&e);TrackCenter_Format(NULL,lines);
    puts("PASS real center C: all-row signed sum, first/last rows, cancellation, half pixels, fallback EST, extremes, invalid rows, immutable edges");
    return 0;
}
''')

display = '\n'.join(line for line in (ROOT / 'Code/track_center_display.c').read_text(encoding='gbk').splitlines()
                    if not line.startswith('#include'))
run('center_lcd', r'''
#include "track_center_display.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define LCD_Width 240
#define LCD_Height 240
static const int ASCII_Font20=20;
static unsigned color,back,points,segments,texts;
static char shown[2][19];
static void LCD_SetColor(unsigned v) {color=v;}
static void LCD_SetBackColor(unsigned v) {back=v;}
static void LCD_SetAsciiFont(const int *p) {assert(p==&ASCII_Font20);}
static void LCD_DrawPoint(unsigned x,unsigned y,unsigned v) {
    assert(color==0xFFFF00 && v==color && x<160 && y<120);++points;
}
static void LCD_DrawLine(unsigned x,unsigned y,unsigned x1,unsigned y1) {
    assert(color==0xFFFF00 && x<160 && x1<160 && y<120 && y1==y+1);++segments;
}
static void LCD_DisplayString(unsigned x,unsigned y,const char *s) {
    assert(x==0 && y==128+24*(texts%2) && back==0 && strlen(s)==18);
    assert(color==(texts%2?0xFFFFFF:0xFFFF00));strcpy(shown[texts%2],s);++texts;
}
''' + display + r'''
int main(void) {
    TrackEdges e;TrackCenter c;int y;
    memset(&e,0,sizeof(e));e.width=160;e.height=120;
    for(y=0;y<120;y++) { e.left[y]=0;e.right[y]=159; }
    TrackCenter_Process(&c,&e);TrackCenter_Draw(&c,0,0,120);
    assert(points==1 && segments==119 && texts==2);
    assert(!strncmp(shown[0],"MID=79.5px EST",13));
    assert(!strncmp(shown[1],"ERR=-60.0px EST",14));
    c.middle_x2[60]=-1;points=segments=0;TrackCenter_Draw(&c,0,0,120);
    assert(points==2 && segments==117); /* no bridge over invalid coordinates */
    TrackCenter_Draw(NULL,0,0,120);assert(!strcmp(shown[0],"MID=--            "));
    assert(!strcmp(shown[1],"ERR=--            "));
    TrackCenter_Draw(&c,239,239,120);assert(texts==6); /* out-of-screen rejected */
    puts("PASS real LCD C: yellow fallback joins, no expected line, bounds, EST labels, fixed-width stale text clearing");
    return 0;
}
''')
