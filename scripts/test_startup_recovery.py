"""Run the actual main startup/loop with peripheral stubs; no board validation."""
from pathlib import Path
import shutil
import subprocess

root = Path(__file__).resolve().parents[1]
out = root / 'agent/startup_repair_20261003/host'
out.mkdir(parents=True, exist_ok=True)
source = (root / 'MY/main.c').read_bytes().decode('gbk').replace('\r\n', '\n')
helpers = source.split('static void Main_UartInit(void)', 1)[1].split('#if (CAM_SENSOR', 1)[0]
entry = source.split('int main(void)', 1)[1]
code = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include <setjmp.h>
typedef uint8_t uint8; typedef uint16_t uint16; typedef uint32_t uint32;
#define CAM_SENSOR 2
#define CAM_SENSOR_OV5640 2
#define CAM_ENABLE_STREAM 0
#define CAM_OUTPUT_FORMAT 1
#define CAM_FORMAT_GRAY8 1
#define CAM_SENSOR_RGB565 1
#define CAM_WIDTH 160
#define CAM_HEIGHT 120
#define CAMERA_LCD_DIRECTION 1
#define SENSOR_FPS_DEF 60
#define CAM_AUTO_EXPOSURE 1
#define CAM_DIAG_EXPOSURE_US 1000
#define CAM_INIT_RETRY_MS 500
#define CAM_BOOT_READ_ERROR 3
#define STATUS_OK 0
#define LCD_BLACK 0
struct {uint32 CYCCNT;} timer;
#define DWT (&timer)
static uint32 SystemCoreClock=1000000, main_boot_state, main_boot_restarts;
static unsigned scenario, sensor_calls, polls, preview_calls, lcd_inits, console_inits;
static int allowed;
static jmp_buf finished;
static void Delay_Init(void){}
static void Delay_us_Init(void){}
static void Main_KeyInit(void){}
static void Delay_ms(uint32 ms){timer.CYCCNT+=ms*1000U;}
static void DebugUart_Init(void){}
static void DebugUart_WriteStartup(const char *text){assert(strstr(text,"uart_ok")&&!lcd_inits);}
static int DebugUart_Write(const char *text,uint32 length){assert(strlen(text)==length);return 1;}
static int DebugUart_Read(uint8 *byte){(void)byte;return 0;}
static void MotorTest_Init(void){assert(!lcd_inits);console_inits++;}
static void MotorTest_SetRunAllowed(int flag){allowed=flag;}
static void MotorTest_Poll(void){assert(console_inits);polls++;timer.CYCCNT+=100000U;if(polls>10000)longjmp(finished,2);}
static int MotorTest_FeedByte(uint8 byte){(void)byte;return 1;}
static int MotorTest_IsBusy(void){return 0;}
static int MotorTest_NeedsCamera(void){return 0;}
static void SPI_LCD_Init(void){assert(console_inits&&!allowed);lcd_inits++;}
static void LCD_SetDirection(unsigned direction){(void)direction;}
static void LCD_SetBackColor(unsigned color){(void)color;}
static void LCD_Clear(void){}
static int SENSOR_INIT(void){assert(console_inits&&!allowed);sensor_calls++;return (scenario==1&&sensor_calls<5)||scenario==3;}
static int SENSOR_SET_FPS(unsigned fps){(void)fps;return 0;}
static int SENSOR_SET_EXPOSURE_US(unsigned us){(void)us;return 0;}
static void CAM_GetImageSize(uint16 *w,uint16 *h){*w=160;*h=120;}
static uint32 Main_CheckCameraStartup(uint16 w,uint16 h){(void)w;(void)h;return CAM_BOOT_READ_ERROR;}
static int Main_StartupNeedsRestart(uint32 state,uint32 restarts){return state==CAM_BOOT_READ_ERROR&&restarts<3;}
static int CAM_DeInit(void){return scenario==2&&sensor_calls==1?1:0;}
static void Main_ShowInitError(uint32 tries){(void)tries;}
static void Main_EdgeTrialPoll(void){}
static int Camera_DcmiGetBusy(void){return 0;}
static int Camera_DcmiStop(void){return 0;}
#define CAMERA_STUB(name) static void name(uint16 w,uint16 h){(void)w;(void)h;}
CAMERA_STUB(Main_UartSendCaptureSet)
CAMERA_STUB(Main_UartSendRawPairs)
CAMERA_STUB(Main_UartSendTailSamples)
static void Main_UartSendRegisters(void){}
static void Main_UartEdgeControl(uint8 command){(void)command;}
static void Main_UartSendTiming(void){}
static void Main_UartMeasureVsync(void){}
static void Main_UartTraceVsync(void){}
static void Main_UartPreviewControl(uint8 command){(void)command;}
static void Main_UartSendStatus(void){}
static void Main_CapturePreviewStep(uint16 w,uint16 h){assert(w==160&&h==120&&allowed);preview_calls++;longjmp(finished,1);}
'''
code += 'static void Main_UartInit(void)' + helpers
code += 'static void firmware_main(void)' + entry
code += r'''
int main(void){
 for(scenario=0;scenario<4;scenario++){
  sensor_calls=polls=preview_calls=lcd_inits=console_inits=0;
  main_boot_restarts=main_boot_state=timer.CYCCNT=0;allowed=1;
  int result=setjmp(finished);
  if(!result)firmware_main();
  printf("scenario=%u result=%d sensor=%u polls=%u preview=%u\n",scenario,result,sensor_calls,polls,preview_calls);fflush(stdout);
  if(scenario==3){assert(result==2&&!preview_calls&&polls>10000);}
  else {assert(result==1&&preview_calls==1);}
  if(scenario==0)assert(sensor_calls==4); /* startup read error must still preview */
  if(scenario==1)assert(sensor_calls==5); /* missing sensor retries in foreground */
  if(scenario==2)assert(sensor_calls==2); /* teardown failure also recovers */
 }
 puts("PASS actual main: early console, transient frame error, sensor retry, teardown failure, absent camera remains responsive");
}
'''
generated = out / 'startup_host.c'
generated.write_text(code, encoding='utf-8')
binary = out / 'startup_host.exe'
gcc = shutil.which('gcc') or r'C:\MinGW\bin\gcc.exe'
subprocess.run([gcc, '-std=c99', '-O2', '-Wall', '-Wextra', '-Werror', str(generated), '-o', str(binary)], check=True)
result = subprocess.run([str(binary)], capture_output=True, text=True)
if result.returncode:
    print(result.stdout, result.stderr)
    raise SystemExit(result.returncode)
print(result.stdout.strip())
(out.parent / 'startup_host.log').write_text(result.stdout, encoding='utf-8')
