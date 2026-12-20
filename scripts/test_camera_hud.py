"""DEPRECATED: targeted the pre-rewrite main.c (Main_ShowStats / Main_DrawStatsRow / Main_PadStatsLine).

MY/main.c was rewritten as a clean example on 2026-09-15 (two-line 1 Hz HUD, rotated
display), so this script no longer matches the source and is kept only for reference.
Use scripts/test_hud_stats.py for the current statistics HUD, and
agent/camera_fps_20260915/test_lcd_rotate.py for the rotated display.

Check actual main.c HUD scheduling and counters with a host LCD/DCMI fixture.
Run: python -X utf8 scripts/test_camera_hud.py
This verifies software logic; it does not measure LCD wire timing or camera FPS.
"""
from pathlib import Path
import subprocess
root=Path(__file__).resolve().parent.parent
out=root / 'agent/camera_fps50_20260915'
out.mkdir(exist_ok=True)
source=(root/'MY/main.c').read_text(encoding='gbk')
def extract_function(name):
    start=source.index('static ',source.index(name)-20)
    body=source.index('{',start)
    depth=1; end=body+1
    while depth:
        depth += (source[end]=='{')-(source[end]=='}'); end+=1
    return source[start:end]
globals=source[source.index('static uint32 frame_count'):source.index('static void Main_ShowInitResult')]
preamble=r"""
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
typedef uint8_t uint8; typedef uint16_t uint16; typedef uint32_t uint32; typedef uint64_t uint64;
#define CAM_ENABLE_STREAM 1
#define LCD_FPS_Y 186U
#define LCD_Width 240U
#define LCD_Height 240U
#define LCD_BLACK 0
#define LCD_WHITE 1
#define LCD_CYAN 2
#define LCD_YELLOW 3
static unsigned ASCII_Font16, ASCII_Font12;
static unsigned font_width,font_height;
static uint32 SystemCoreClock=168000000;
static struct {uint32 CYCCNT;} cycles;
#define DWT (&cycles)
typedef struct {uint32 frames,vsyncs,errors,frame_cycles;} dcmi_stream_stats;
static dcmi_stream_stats mock_stats;
static char rows[3][41]; static unsigned row_count;
static void Camera_DcmiStreamGetStats(dcmi_stream_stats *s){*s=mock_stats;}
static uint32 CAM_GetDroppedFrames(void){return 2;}
static void LCD_SetColor(unsigned x){(void)x;}
static void LCD_SetBackColor(unsigned x){assert(x==LCD_BLACK);}
static void LCD_SetAsciiFont(void *p){font_width=p==&ASCII_Font16?8:6; font_height=p==&ASCII_Font16?16:12;}
static void LCD_DisplayString(unsigned x,unsigned y,const char *s){
 const unsigned ys[]={186,204,218};
 assert(x==0&&row_count<3&&y==ys[row_count]);
 assert(strlen(s)*font_width==240&&y+font_height<=240);
 strcpy(rows[row_count++],s);
}
"""
tests=r"""
static void setup(uint32 start){frame_tick_cycles=start;frame_count=50;last_sensor_frames=last_captured_frames=100;mock_stats.frames=mock_stats.vsyncs=150;capture_us_sum=50*5000;display_us_sum=50*14600;capture_calls=50;row_count=0;reg_clkrc=0;reg_dblv=0x8a;reg_read_ok=1;reg_dm_lnl=102;reg_dm_lnh=0;application_errors=0;stats_next_row=3;}
static void drain(void){unsigned before;while(stats_next_row<3){before=row_count;Main_ShowStats();assert(row_count==before+1);}}
static void equals_padded(unsigned row,const char *expected){size_t n=strlen(expected),i;assert(!strncmp(rows[row],expected,n));for(i=n;i<strlen(rows[row]);i++)assert(rows[row][i]==' ');}
int main(void){
 assert(Main_Rate10(50,168000000)==500);assert(Main_Rate10(30,168000000)==300);assert(Main_Rate10(0,168000000)==0);assert(Main_Rate10(30,0)==0);
 puts("PASS 1 rate arithmetic retains real 50/30/0 FPS");
 setup(0);cycles.CYCCNT=168000000;Main_ShowStats();assert(row_count==1);equals_padded(0,"S50.0 C50.0 D50.0");assert(frame_count==0&&frame_tick_cycles==cycles.CYCCNT);drain();equals_padded(1,"wait5.0 lcd14.6ms");equals_padded(2,"R00/8A V102 skip2 err0");Main_ShowStats();assert(row_count==3);
 puts("PASS 2 snapshot rendered as one bounded full-width row per call; no extra idle draw");
 setup(UINT32_MAX-84000000U);cycles.CYCCNT=frame_tick_cycles+168000000U;Main_ShowStats();equals_padded(0,"S50.0 C50.0 D50.0");
 puts("PASS 3 DWT wrap handled before time conversion");
 setup(0);cycles.CYCCNT=168000000;frame_count=0;display_us_sum=0;capture_calls=0;mock_stats.frames=mock_stats.vsyncs=100;Main_ShowStats();equals_padded(0,"S0.0 C0.0 D0.0");drain();
 puts("PASS 4 zero samples safe; shorter text overwrites trailing old digits");
 setup(0);cycles.CYCCNT=168000000;mock_stats.frames=mock_stats.vsyncs=1;stats_next_row=1;Main_ShowStats();assert(row_count==0&&frame_count==0&&last_sensor_frames==1&&last_captured_frames==1&&stats_next_row==3);
 puts("PASS 5 stream restart discards pending stale telemetry and resets window");
 setup(0);cycles.CYCCNT=1000;Main_ShowStats();assert(row_count==0);
 puts("PASS 6 no telemetry draw before first measurement interval");
 setup(0);cycles.CYCCNT=168000000;frame_count=40;mock_stats.frames=149;mock_stats.vsyncs=150;Main_ShowStats();equals_padded(0,"S50.0 C49.0 D40.0");
 puts("PASS 7 independent sensor/capture/display counters remain truthful");
 setup(0);cycles.CYCCNT=168000000;reg_read_ok=0;reg_dm_lnh=1;reg_dm_lnl=2;Main_ShowStats();drain();equals_padded(2,"R00/8A V258? skip2 err0");
 puts("PASS 8 93/92 combined in correct order; read failure remains visible");
 setup(0);frame_count=0;cycles.CYCCNT=0;
 {unsigned i;for(i=1;i<=6;i++){
  if(i==4)row_count=0;
  cycles.CYCCNT+=SystemCoreClock;application_errors=i;capture_calls=1;capture_us_sum=1000000;display_us_sum=0;
  Main_ShowStats();assert(row_count==((i-1)%3)+1);
  if(i==3)equals_padded(2,"R00/8A V102 skip2 err3");
  if(i==6)equals_padded(2,"R00/8A V102 skip2 err6");
 }}
 puts("PASS 9 consecutive one-second capture timeouts rotate all three rows and expose errors");
 return 0;}
"""
c=out/'main_hud_host_test.c'
c.write_text(preamble+globals+'\n'.join(extract_function(n) for n in ['Main_Rate10','Main_PadStatsLine','Main_DrawStatsRow','Main_ShowStats'])+tests,encoding='utf-8')
exe=out/'main_hud_host_test.exe'
subprocess.run([r'C:\mingw64\bin\gcc.exe','-std=c99','-Wall','-Wextra','-Werror',str(c),'-o',str(exe)],check=True)
result=subprocess.run([str(exe)],text=True,capture_output=True,check=True)
(out/'main_hud_host_test.log').write_text(result.stdout,encoding='utf-8')
print(result.stdout)
raw=(root/'MY/main.c').read_bytes()
assert raw.decode('gbk').encode('gbk')==raw and raw.count(b'\n')==raw.count(b'\r\n')
assert 'LCD_FillRect' not in extract_function('Main_ShowStats')
print('PASS main.c GBK + CRLF; stats contains no full-area clear')
