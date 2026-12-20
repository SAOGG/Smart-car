"""Exercise split-phase camera publication and the main-loop consumer."""
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'agent/camera_capture_crop_20261029/host'


def read(name):
    return (ROOT / name).read_text(encoding='gbk')


def extract_function(source, name):
    match = re.search(r'(?m)^(?:void|status_enum)\s+' + re.escape(name) +
                      r'\s*\([^;]*?\)\s*\{', source)
    if not match:
        raise AssertionError('cannot find production function ' + name)
    start = match.start()
    brace = source.find('{', match.start(), match.end())
    depth = 0
    for index in range(brace, len(source)):
        if source[index] == '{':
            depth += 1
        elif source[index] == '}':
            depth -= 1
            if depth == 0:
                return source[start:index + 1]
    raise AssertionError('unclosed production function ' + name)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    app_source = read('Code/camera_app.c')
    capture_poll = extract_function(app_source, 'Camera_PollCapture')
    sensor_stop = extract_function(app_source, 'Camera_StopCaptureForSensorUpdate')
    app_poll = extract_function(app_source, 'CameraApp_Poll')

    fixture = r'''
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <assert.h>
typedef uint8_t uint8; typedef uint16_t uint16; typedef uint32_t uint32;
typedef enum {STATUS_OK,STATUS_ERROR,STATUS_PARAM,STATUS_TIMEOUT,STATUS_BUSY} status_enum;
typedef struct { uint32 CYCCNT; } DwtMock;
static DwtMock dwt_mock;
#define DWT (&dwt_mock)
static uint32 SystemCoreClock=168000000U;
#define __align(n)
#define CAM_SENSOR_OV5640 1
#define CAM_SENSOR 1
#define CAM_FORMAT_GRAY8 0
#define CAM_OUTPUT_FORMAT 0
#define CAM_ENABLE_STREAM 0
#define CAM_BUFFER_SIZE 19200U
#define CAM_FRAME_TIMEOUT_MS 1000U
static uint8 camera_frame_buffer[CAM_BUFFER_SIZE];
static volatile uint8 camera_finish_flag;
static uint32 camera_frame_id,camera_capture_errors;
static status_enum camera_capture_status=STATUS_OK;
static uint8 camera_capture_active;
static uint32 camera_capture_started;
static uint16 camera_app_width=160,camera_app_height=120;
static unsigned begin_calls,end_calls,stop_calls,processed,displayed,ready_events;
static unsigned exposure_up_events,exposure_down_events;
static uint32 last_timeout;
static uint8 mock_busy,frame_ready,next_pixel,gradient_frame;
static status_enum next_end_result=STATUS_TIMEOUT,stop_result=STATUS_OK;
typedef enum {BUTTON_NONE,BUTTON_UP,BUTTON_DOWN,BUTTON_LEFT,BUTTON_RIGHT,BUTTON_CENTER} ButtonKey;
static ButtonKey mock_button_event;
static ButtonKey Button_PollEvent(void) {
 ButtonKey event=mock_button_event;mock_button_event=BUTTON_NONE;return event;
}
static void Camera_AdjustExposure(uint8 increase) {
 if(increase)exposure_up_events++;else exposure_down_events++;
}
static void Camera_ShowReady(void) { ready_events++; }
static void Camera_ShowCaptureDiagnostics(void) { }
static void Image_ProcessFrame(const uint8 *image,uint16 width,uint16 height) {
 assert(image==camera_frame_buffer&&width==160&&height==120&&!camera_finish_flag);
 processed++;
}
static void Image_DisplayProcessedFrame(const uint8 *image,uint16 width,uint16 height) {
 assert(processed==displayed+1&&width==160&&height==120);
 assert(image==camera_frame_buffer);displayed++;
}
static uint8 Camera_DcmiGetBusy(void) { return mock_busy; }
static status_enum Camera_DcmiStop(void) {
 stop_calls++;if(stop_result==STATUS_OK)mock_busy=0;return stop_result;
}
static status_enum CAM_BeginGrayFrame(void) {
 begin_calls++;if(mock_busy)return STATUS_BUSY;mock_busy=1;return STATUS_OK;
}
static status_enum CAM_EndGrayFrameAhead(uint8 *gray,uint32 size,uint32 timeout,uint32 *cycles) {
 end_calls++;last_timeout=timeout;if(cycles)*cycles=0;
 if(frame_ready) {
  if(gradient_frame) {
   uint32 y,x;for(y=0;y<120;y++)for(x=0;x<160;x++)gray[y*160+x]=(uint8)(x+y);
  } else { memset(gray,next_pixel,size); }
  frame_ready=0;mock_busy=1;return STATUS_OK;
 }
 if(next_end_result==STATUS_TIMEOUT) {
  if(timeout) { mock_busy=0; }
  return STATUS_TIMEOUT;
 }
 mock_busy=0;return next_end_result;
}
'''
    c = fixture + capture_poll + '\n' + sensor_stop + '\n' + app_poll + r'''
int main(void) {
 unsigned old_ends,old_stops;
 Camera_PollCapture();
 assert(begin_calls==1&&end_calls==1&&last_timeout==0&&mock_busy);
 assert(!camera_finish_flag&&camera_frame_id==0&&camera_capture_errors==0);
 Camera_PollCapture();
 assert(begin_calls==1&&end_calls==2&&last_timeout==0&&mock_busy);

 frame_ready=1;gradient_frame=1;Camera_PollCapture();
 assert(end_calls==3&&camera_finish_flag&&camera_frame_id==1);
 assert(camera_capture_status==STATUS_OK&&camera_capture_errors==0&&mock_busy);
 assert(camera_frame_buffer[0]==0&&camera_frame_buffer[19199]==22);
 old_ends=end_calls;Camera_PollCapture();assert(end_calls==old_ends);
 CameraApp_Poll();assert(!camera_finish_flag&&processed==1&&displayed==1&&ready_events==1);

 frame_ready=1;gradient_frame=0;next_pixel=0x22;mock_button_event=BUTTON_UP;
 CameraApp_Poll();
 assert(camera_frame_id==2&&camera_finish_flag==0&&processed==2&&displayed==2);
 assert(camera_frame_buffer[0]==0x22&&camera_frame_buffer[19199]==0x22);
 assert(exposure_up_events==1&&ready_events==2&&mock_busy);

 next_end_result=STATUS_ERROR;old_ends=end_calls;Camera_PollCapture();
 assert(end_calls==old_ends+1&&!camera_finish_flag&&camera_frame_id==2);
 assert(camera_capture_errors==1&&camera_capture_status==STATUS_ERROR&&!mock_busy);
 next_end_result=STATUS_TIMEOUT;Camera_PollCapture();
 assert(mock_busy&&last_timeout==0&&camera_capture_errors==1);
 dwt_mock.CYCCNT=(SystemCoreClock/1000U)*CAM_FRAME_TIMEOUT_MS;
 Camera_PollCapture();
 assert(!mock_busy&&last_timeout==1&&camera_capture_errors==2);

 frame_ready=1;next_end_result=STATUS_TIMEOUT;next_pixel=0x33;gradient_frame=0;
 CameraApp_Poll();
 assert(camera_frame_id==3&&processed==3&&displayed==3&&camera_frame_buffer[0]==0x33);
 assert(camera_capture_errors==2&&mock_busy);

 camera_finish_flag=1U;old_stops=stop_calls;
 assert(Camera_StopCaptureForSensorUpdate()==STATUS_BUSY&&stop_calls==old_stops);
 camera_finish_flag=0U;stop_result=STATUS_TIMEOUT;
 assert(Camera_StopCaptureForSensorUpdate()==STATUS_TIMEOUT&&stop_calls==old_stops+1);
 stop_result=STATUS_OK;
 assert(Camera_StopCaptureForSensorUpdate()==STATUS_OK&&!mock_busy);
 puts("PASS split-phase polling: pending frames, ahead rearm, finish ownership, timeout recovery and sensor-stop guard");
}
'''
    # Keep generated copies out of C/C++ workspace symbol indexing.
    # GCC still compiles the unchanged production functions as C via -x c.
    generated = OUT / 'finish_flag.c.txt'
    binary = OUT / 'finish_flag.exe'
    generated.write_text(c, encoding='utf-8')
    subprocess.run([shutil.which('gcc') or 'gcc', '-std=c99', '-O2', '-Wall',
                    '-Wextra', '-Werror', '-x', 'c', str(generated), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
