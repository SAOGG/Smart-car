"""Exercise actual split-phase driver and preview scheduler, including ownership failures."""
from pathlib import Path
import shutil
import subprocess
from test_ov5640_gray_capture import function
ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'agent/ov5640_capture60_20260929/host'
OUT.mkdir(parents=True,exist_ok=True)
driver=(ROOT/'Lib/cam/Source/ov5640.c').read_text(encoding='gbk')
app=(ROOT/'MY/main.c').read_text(encoding='gbk')
layout=(ROOT/'Code/camera_app.h').read_text(encoding='gbk')
layout_defines='\n'.join(line for line in layout.splitlines() if line.startswith(('#define CAMERA_IMAGE_', '#define CAMERA_DISPLAY_IMAGE')))

c=layout_defines+r'''
#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <stdio.h>
typedef uint8_t uint8;typedef uint16_t uint16;typedef uint32_t uint32;
typedef int status_enum;
enum {STATUS_OK,STATUS_ERROR,STATUS_PARAM,STATUS_TIMEOUT,STATUS_BUSY};
#define CAM_CAPTURE_BPP 2U
#define CAM_SENSOR_WIDTH 160U
#define CAM_SENSOR_HEIGHT 120U
#define CAM_BUFFER_SIZE (160U*120U)
#define CAM_FRAME_TIMEOUT_MS 1000U
#define MAIN_PREVIEW_FPS 30U
#define LCD_IMAGE_X 0
#define LCD_IMAGE_Y 0
static uint8 cam_init_flag=1,cam_dcmi_flag;
static uint16 cam_width=160,cam_height=120,cam_offset_x,cam_offset_y;
static uint8 cam_capture_buffer[38400],cam_capture_buffer_ahead[38400],camera_frame_buffer[CAM_BUFFER_SIZE];
static uint8 *dma_target;
static uint8 *cam_dcmi_buffer;
static uint32 cam_dcmi_bytes;
static struct {uint32 CYCCNT;} dwt;
#define DWT (&dwt)
static uint32 SystemCoreClock=168000000;
static unsigned busy,conversions,starts,displays,edges,full,roi;
static status_enum init_result,crop_result,start_result,wait_result,rebind_result;
static unsigned leave_busy;static uint32 last_wait_timeout;
static uint8 Camera_DcmiGetBusy(void){return busy;}
static status_enum Camera_DcmiInit(void *p,uint32 n){assert(p==cam_capture_buffer&&n<=sizeof cam_capture_buffer);if(init_result==STATUS_OK)dma_target=p;return init_result;}
static status_enum Camera_DcmiCropDisable(void){assert(!busy);full++;return crop_result;}
static status_enum Camera_DcmiSetCrop(uint16 x,uint16 y,uint16 w,uint16 h){assert(!busy&&x==cam_offset_x&&y==cam_offset_y&&w==cam_width&&h==cam_height);roi++;return crop_result;}
static status_enum Camera_DcmiSnapshotSetBuffer(void *p,uint32 n){assert(!busy&&n==cam_dcmi_bytes);if(rebind_result==STATUS_OK)dma_target=p;return rebind_result;}
static status_enum Camera_DcmiStart(void){assert(!busy);starts++;if(start_result==STATUS_OK)busy=1;return start_result;}
static status_enum Camera_DcmiWaitFrame(uint32 timeout){last_wait_timeout=timeout;assert(busy);if(!(timeout==0&&wait_result==STATUS_TIMEOUT)&&!leave_busy)busy=0;return wait_result;}
static void ov5640_convert_gray(uint8 *out,const uint8 *raw,uint32 pixels){assert((raw==cam_capture_buffer||raw==cam_capture_buffer_ahead)&&(!busy||raw!=dma_target));conversions++;memset(out,0x77,pixels);dwt.CYCCNT+=200000;}
'''+function(driver,'CAM_BeginGrayFrame')+function(driver,'CAM_EndGrayFrame')+function(driver,'CAM_EndGrayFrameAhead')+r'''
static uint32 main_last_processing_cycles,main_captured_frames,main_displayed_frames;
static uint32 main_preview_tick,main_last_display_cycles,main_max_display_cycles;
static uint32 main_capture_started,main_rate_started,main_rate_captured,main_rate_displayed;
typedef struct {uint32 capture_fps_x10,display_fps_x10,processing_us,display_us;} CameraPerformance;
static CameraPerformance latest;static unsigned reports;
static void Camera_ReportPerformance(const CameraPerformance *p) { latest=*p;reports++; }
static uint8 main_preview_enabled=1,main_edge_trial_active;
static unsigned callbacks;
static int motors_running;
static int MotorTest_IsRunning(void){return motors_running;}
static void Camera_ProcessFrame(const uint8 *image,uint16 width,uint16 height){
 assert(image==camera_frame_buffer&&width==160&&height==120);
 assert(image[0]==0x77&&image[CAM_BUFFER_SIZE-1]==0x77);
 callbacks++;dwt.CYCCNT+=168000;
}
static void Main_EdgeTrialPoll(void){edges++;}
static void LCD_DisplayGray8(uint16 x,uint16 y,uint16 w,uint16 h,const uint8 *p){
 assert(!x&&!y&&w==160&&h==120&&p==camera_frame_buffer);
 assert(busy); /* the next DMA must already be armed */
 displays++;dwt.CYCCNT+=2459000;
}
static void Camera_DisplayProcessedFrame(const uint8 *p,uint16 w,uint16 h){
 assert(callbacks==main_captured_frames); /* overlay must follow the same frame's processing */
 CAMERA_DISPLAY_IMAGE(w,h,p);
}
'''+function(app,'Main_CapturePreviewStep')+r'''
int main(void){
 uint32 elapsed=99;
 cam_init_flag=0;assert(CAM_BeginGrayFrame()==STATUS_ERROR);cam_init_flag=1;
 init_result=STATUS_ERROR;assert(CAM_BeginGrayFrame()==STATUS_ERROR&&!cam_dcmi_flag);init_result=STATUS_OK;
 assert(CAM_BeginGrayFrame()==STATUS_OK&&busy&&starts==1);
 assert(CAM_BeginGrayFrame()==STATUS_BUSY&&starts==1);
 memset(camera_frame_buffer,0x55,sizeof camera_frame_buffer);
 assert(CAM_EndGrayFrame(NULL,CAM_BUFFER_SIZE,1,&elapsed)==STATUS_PARAM&&busy);
 assert(CAM_EndGrayFrame(camera_frame_buffer,1,1,&elapsed)==STATUS_PARAM&&busy);
 wait_result=STATUS_TIMEOUT;assert(CAM_EndGrayFrame(camera_frame_buffer,CAM_BUFFER_SIZE,0,&elapsed)==STATUS_TIMEOUT&&busy&&!conversions);
 assert(CAM_EndGrayFrame(camera_frame_buffer,CAM_BUFFER_SIZE,10,&elapsed)==STATUS_TIMEOUT&&!busy&&!conversions);
 assert(camera_frame_buffer[0]==0x55&&elapsed==0);
 assert(CAM_BeginGrayFrame()==STATUS_OK);wait_result=STATUS_ERROR;
 assert(CAM_EndGrayFrame(camera_frame_buffer,CAM_BUFFER_SIZE,10,&elapsed)==STATUS_ERROR&&!conversions);
 assert(CAM_BeginGrayFrame()==STATUS_OK);wait_result=STATUS_OK;leave_busy=1;
 assert(CAM_EndGrayFrame(camera_frame_buffer,CAM_BUFFER_SIZE,10,&elapsed)==STATUS_ERROR&&!conversions&&busy);
 leave_busy=0;
 assert(CAM_EndGrayFrame(camera_frame_buffer,CAM_BUFFER_SIZE,10,&elapsed)==STATUS_OK&&!busy&&conversions==1&&elapsed==200000);
 assert(camera_frame_buffer[0]==0x77&&camera_frame_buffer[CAM_BUFFER_SIZE-1]==0x77);
 assert(CAM_EndGrayFrame(camera_frame_buffer,CAM_BUFFER_SIZE,10,0)==STATUS_ERROR);
 cam_width=80;assert(CAM_BeginGrayFrame()==STATUS_OK&&roi==1);busy=0;cam_width=160;
 crop_result=STATUS_ERROR;assert(CAM_BeginGrayFrame()==STATUS_ERROR&&!busy);crop_result=STATUS_OK;
 start_result=STATUS_ERROR;assert(CAM_BeginGrayFrame()==STATUS_ERROR&&!busy);start_result=STATUS_OK;
 assert(CAM_BeginGrayFrame()==STATUS_OK);
 unsigned converted_before=conversions;
 assert(CAM_EndGrayFrameAhead(camera_frame_buffer,CAM_BUFFER_SIZE,10,&elapsed)==STATUS_OK&&busy);
 assert(cam_dcmi_buffer==cam_capture_buffer_ahead&&dma_target==cam_capture_buffer_ahead&&conversions==converted_before+1);
 assert(CAM_EndGrayFrameAhead(camera_frame_buffer,CAM_BUFFER_SIZE,10,&elapsed)==STATUS_OK&&busy);
 assert(cam_dcmi_buffer==cam_capture_buffer&&dma_target==cam_capture_buffer);
 rebind_result=STATUS_ERROR;converted_before=conversions;
 assert(CAM_EndGrayFrameAhead(camera_frame_buffer,CAM_BUFFER_SIZE,10,&elapsed)==STATUS_ERROR&&!busy&&conversions==converted_before);
 rebind_result=STATUS_OK;assert(CAM_BeginGrayFrame()==STATUS_OK);
 start_result=STATUS_ERROR;
 assert(CAM_EndGrayFrameAhead(camera_frame_buffer,CAM_BUFFER_SIZE,10,&elapsed)==STATUS_ERROR&&!busy&&conversions==converted_before);
 start_result=STATUS_OK;
 /* Simulate one complete sensor frame per 16.67ms. LCD costs 14.64ms inside that period. */
 dwt.CYCCNT=0;
 for(unsigned i=0;i<60;i++){dwt.CYCCNT=i*2800000U;Main_CapturePreviewStep(160,120);}
 assert(main_captured_frames==60&&main_displayed_frames==30&&displays==30&&busy);
 assert(edges==60&&callbacks==60);
 unsigned prev=conversions;wait_result=STATUS_ERROR;Main_CapturePreviewStep(160,120);
 assert(main_captured_frames==60&&conversions==prev&&main_displayed_frames==30&&busy&&callbacks==60);
 wait_result=STATUS_OK;main_preview_tick=UINT32_MAX-1000000U;dwt.CYCCNT=12000000;
 Main_CapturePreviewStep(160,120);assert(main_displayed_frames==31);
 main_preview_enabled=0;dwt.CYCCNT+=SystemCoreClock;
 unsigned cap=main_captured_frames,lcd=main_displayed_frames;
 Main_CapturePreviewStep(160,120);assert(main_captured_frames==cap+1&&main_displayed_frames==lcd&&callbacks==main_captured_frames);
 /* Pending polls keep raw DMA ownership, preserve last timings and never publish a frame. */
 wait_result=STATUS_TIMEOUT;main_capture_started=dwt.CYCCNT;
 unsigned old_callbacks=callbacks,old_cap=main_captured_frames,old_starts=starts;
 uint32 old_proc=main_last_processing_cycles;
 for(unsigned i=0;i<100;i++){dwt.CYCCNT+=168000;Main_CapturePreviewStep(160,120);}
 assert(last_wait_timeout==0&&busy&&callbacks==old_callbacks&&main_captured_frames==old_cap);
 assert(starts==old_starts&&main_last_processing_cycles==old_proc);
 dwt.CYCCNT=main_capture_started+SystemCoreClock+1;
 Main_CapturePreviewStep(160,120);assert(last_wait_timeout==1&&busy&&callbacks==old_callbacks&&starts==old_starts+1);
 assert(main_last_processing_cycles==old_proc);
 wait_result=STATUS_OK;dwt.CYCCNT+=SystemCoreClock;Main_CapturePreviewStep(160,120);
 assert(callbacks==old_callbacks+1&&main_captured_frames==old_cap+1);
 assert(main_last_processing_cycles==200000+168000 && reports);
 assert(latest.processing_us==(200000+168000)/(SystemCoreClock/1000000));
 /* Motor running freezes LCD only; every valid frame is still processed. */
 main_preview_enabled=1;motors_running=1;lcd=main_displayed_frames;cap=main_captured_frames;
 for(unsigned i=0;i<60;i++){dwt.CYCCNT+=2800000U;Main_CapturePreviewStep(160,120);}
 assert(main_captured_frames==cap+60&&callbacks==main_captured_frames&&busy);
 assert(main_displayed_frames==lcd&&displays==lcd);
 motors_running=0;dwt.CYCCNT+=SystemCoreClock;Main_CapturePreviewStep(160,120);
 assert(main_displayed_frames==lcd+1&&main_captured_frames==cap+61);
 puts("PASS motor-run LCD pause/resume with continuous acquisition/processing");
 puts("PASS split-phase buffer ownership, timeout poll, failure rejection, ROI, rearm-before-LCD, independent 60/30 counters, timer wrap, foreground polls, overall timeout, total processing timing");
}
'''
p=OUT/'capture60.c';exe=OUT/'capture60.exe';p.write_text(c,encoding='utf-8')
subprocess.run([shutil.which('gcc') or 'gcc','-std=c99','-Wall','-Wextra','-Werror',str(p),'-o',str(exe)],check=True)
subprocess.run([str(exe)],check=True)
