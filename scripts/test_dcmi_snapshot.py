"""Run the complete production DCMI driver with host peripheral mocks.

Checks OV5640 snapshot frame/length/FIFO acceptance and error ownership, plus
snapshot failure evidence/capture timing, unchanged OV7670 TC acceptance, and
continuous-stream delivery. This does not
model electrical waveforms or prove camera image quality.
Usage: python -X utf8 scripts/test_dcmi_snapshot.py
"""
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "agent/ov5640_snapshot_20260928/dcmi_snapshot"

def clean(text):
    text = re.sub(r'/\*.*?\*/|//[^\n]*', '', text, flags=re.S)
    return re.sub(r'^\s*#include[^\n]*', '', text, flags=re.M)

source = clean((ROOT / 'Lib/cam/Source/dcmi.c').read_text(encoding='gbk'))
header = clean((ROOT / 'Lib/cam/Include/dcmi.h').read_text(encoding='gbk'))
prefix = r'''
#include <stdint.h>
#include <stddef.h>
#include <stdio.h>
#include <string.h>
#include <stdlib.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
typedef enum { STATUS_OK, STATUS_ERROR, STATUS_PARAM, STATUS_TIMEOUT, STATUS_BUSY } status_enum;
enum { DISABLE=0, ENABLE=1, RESET=0, SET=1 };
typedef struct { uint32 CR,NDTR,M0AR,M1AR,FCR; } DMA_Stream_TypeDef;
typedef struct { uint32 LISR; } DMA_TypeDef;
typedef struct { uint32 CR,CWSTRTR,CWSIZER,DR,RISR,SR; } DCMI_TypeDef;
typedef struct { uint32 CTRL,CYCCNT; } DWT_TypeDef;
typedef struct { uint32 DEMCR; } CoreDebug_TypeDef;
typedef struct { uint32 dummy; } GPIO_TypeDef;
static DMA_Stream_TypeDef mock_dma;
static DMA_TypeDef mock_dma_controller;
static DCMI_TypeDef mock_dcmi;
static DWT_TypeDef mock_dwt;
static CoreDebug_TypeDef mock_debug;
static GPIO_TypeDef mock_gpio;
#define DMA2_Stream1 (&mock_dma)
#define DMA2 (&mock_dma_controller)
#define dma_flags (mock_dma_controller.LISR)
#define dcmi_flags (mock_dcmi.RISR)
#define DCMI (&mock_dcmi)
#define DWT (&mock_dwt)
#define CoreDebug (&mock_debug)
#define GPIOA (&mock_gpio)
#define GPIOB (&mock_gpio)
#define GPIOC (&mock_gpio)
#define GPIOD (&mock_gpio)
#define GPIOE (&mock_gpio)
#define DCMI_CR_CAPTURE 1U
#define DCMI_CR_CM 2U
#define DCMI_CR_ENABLE 0x4000U
#define DCMI_CR_PCKPOL 0x20U
#define DMA_SxCR_EN 1U
#define DMA_SxCR_CIRC 0x100U
#define DMA_SxCR_DBM 0x40000U
#define DMA_SxCR_CT 0x80000U
#define DMA_FLAG_TEIF1 1U
#define DMA_FLAG_DMEIF1 2U
#define DMA_FLAG_FEIF1 4U
#define DMA_FLAG_HTIF1 8U
#define DMA_FLAG_TCIF1 16U
#define DCMI_FLAG_OVFRI 1U
#define DCMI_FLAG_ERRRI 2U
#define DCMI_FLAG_FRAMERI 4U
#define DCMI_FLAG_VSYNCRI 8U
#define DCMI_FLAG_LINERI 16U
#define DCMI_FLAG_FNE 0x2004U
#define DMA_GetCurrDataCounter(d) ((d)->NDTR)
#define DMA_IT_TC 1U
#define DMA_IT_TE 2U
#define DMA_IT_DME 4U
#define DMA_IT_FE 8U
#define DCMI_IT_VSYNC 8U
#define DCMI_IT_OVF 1U
#define DCMI_IT_ERR 2U
#define DWT_CTRL_CYCCNTENA_Msk 1U
#define CoreDebug_DEMCR_TRCENA_Msk 1U
#define DMA_Memory_0 0U
#define DMA_Memory_1 1U
#define DMA2_Stream1_IRQn 1
#define DCMI_IRQn 2
static uint32 SystemCoreClock=168000000U;
static uint32 primask, resets, dma_irq_mask, dcmi_irq_mask;
static uint32 nvic_enabled[3],nvic_pending[3],nvic_priority[3];
static uint32 stop_stuck, race_on_ct_read, ct_reads, delay_calls;
static void __DMB(void) { }
static uint32 __get_PRIMASK(void) { return primask; }
static void __disable_irq(void) { primask=1; }
static void __set_PRIMASK(uint32 p) { primask=p; }
static void (*tick_hook)(void);
static void DelayUs(uint32 us) { DWT->CYCCNT += us*(SystemCoreClock/1000000U); delay_calls++; if(tick_hook) tick_hook(); }
static void DMA_Cmd(DMA_Stream_TypeDef *d,int en) { if(en)d->CR|=DMA_SxCR_EN;else if(!stop_stuck)d->CR&=~DMA_SxCR_EN; }
static int DMA_GetCmdStatus(DMA_Stream_TypeDef *d) { return (d->CR&DMA_SxCR_EN)?ENABLE:DISABLE; }
static void DMA_ClearFlag(DMA_Stream_TypeDef *d,uint32 f) { (void)d;dma_flags&=~f; }
static int DMA_GetFlagStatus(DMA_Stream_TypeDef *d,uint32 f) { (void)d;return (dma_flags&f)?SET:RESET; }
static uint32 DMA_GetCurrentMemoryTarget(DMA_Stream_TypeDef *d) {
    ct_reads++;
    if(race_on_ct_read && ct_reads==race_on_ct_read) {d->CR^=DMA_SxCR_CT;dma_flags|=DMA_FLAG_TCIF1;}
    return (d->CR&DMA_SxCR_CT)?1U:0U;
}
static void DMA_SetCurrDataCounter(DMA_Stream_TypeDef *d,uint16 n) { d->NDTR=n; }
static void DMA_MemoryTargetConfig(DMA_Stream_TypeDef *d,uint32 a,uint32 t) { if(t)d->M1AR=a;else d->M0AR=a; }
static void DMA_DoubleBufferModeConfig(DMA_Stream_TypeDef*d,uint32 a,uint32 t) { d->M1AR=a;d->CR=(d->CR&~DMA_SxCR_CT)|(t?DMA_SxCR_CT:0); }
static void DMA_DoubleBufferModeCmd(DMA_Stream_TypeDef*d,int en) { if(en)d->CR|=DMA_SxCR_DBM;else d->CR&=~DMA_SxCR_DBM; }
static void DMA_ITConfig(DMA_Stream_TypeDef*d,uint32 f,int en) { (void)d;if(en)dma_irq_mask|=f;else dma_irq_mask&=~f; }
static void DCMI_ITConfig(uint32 f,int en) { if(en)dcmi_irq_mask|=f;else dcmi_irq_mask&=~f; }
static void DCMI_ClearFlag(uint32 f) { dcmi_flags&=~f; }
static int DCMI_GetFlagStatus(uint32 f) { return (f == DCMI_FLAG_FNE ? mock_dcmi.SR & 4U : dcmi_flags & f) ? SET : RESET; }
static void DCMI_Cmd(int en) { if(en)DCMI->CR|=DCMI_CR_ENABLE;else DCMI->CR&=~DCMI_CR_ENABLE; }
static void DCMI_CaptureCmd(int en) { if(en)DCMI->CR|=DCMI_CR_CAPTURE;else DCMI->CR&=~DCMI_CR_CAPTURE; }
static void DCMI_CROPCmd(int en) { if(en)DCMI->CR|=0x04U;else DCMI->CR&=~0x04U; }
static void DCMI_DeInit(void) { memset(DCMI,0,sizeof(*DCMI));dcmi_flags=0;resets++; }
static void DMA_DeInit(DMA_Stream_TypeDef*d) { memset(d,0,sizeof(*d));dma_flags=0; }
static void RCC_AHB2PeriphResetCmd(uint32 p,int en) { (void)p;if(en)DCMI_DeInit(); }
static void NVIC_DisableIRQ(uint32 n) { nvic_enabled[n]=0; }
static void NVIC_ClearPendingIRQ(uint32 n) { nvic_pending[n]=0; }
typedef struct { uint32 NVIC_IRQChannel,NVIC_IRQChannelPreemptionPriority,NVIC_IRQChannelSubPriority,NVIC_IRQChannelCmd; } NVIC_InitTypeDef;
static void NVIC_Init(NVIC_InitTypeDef*n) { nvic_enabled[n->NVIC_IRQChannel]=n->NVIC_IRQChannelCmd;nvic_priority[n->NVIC_IRQChannel]=n->NVIC_IRQChannelPreemptionPriority; }
typedef struct { uint32 GPIO_Pin,GPIO_Mode,GPIO_OType,GPIO_Speed,GPIO_PuPd; } GPIO_InitTypeDef;
static void GPIO_Init(GPIO_TypeDef*p,GPIO_InitTypeDef*c) { (void)p;(void)c; }
static void GPIO_PinAFConfig(GPIO_TypeDef*p,uint16 n,uint32 a) { (void)p;(void)n;(void)a; }
static void RCC_AHB1PeriphClockCmd(uint32 c,int e) { (void)c;(void)e; }
static void RCC_AHB2PeriphClockCmd(uint32 c,int e) { (void)c;(void)e; }
typedef struct { uint32 DMA_Channel,DMA_PeripheralBaseAddr,DMA_Memory0BaseAddr,DMA_DIR,DMA_BufferSize,DMA_PeripheralInc,DMA_MemoryInc,DMA_PeripheralDataSize,DMA_MemoryDataSize,DMA_Mode,DMA_Priority,DMA_FIFOMode,DMA_FIFOThreshold,DMA_MemoryBurst,DMA_PeripheralBurst; } DMA_InitTypeDef;
static void DMA_Init(DMA_Stream_TypeDef*d,DMA_InitTypeDef*c) { d->M0AR=c->DMA_Memory0BaseAddr;d->NDTR=c->DMA_BufferSize; }
typedef struct { uint32 DCMI_CaptureMode,DCMI_SynchroMode,DCMI_PCKPolarity,DCMI_VSPolarity,DCMI_HSPolarity,DCMI_CaptureRate,DCMI_ExtendedDataMode; } DCMI_InitTypeDef;
static void DCMI_Init(DCMI_InitTypeDef*c) { (void)c;DCMI->CR=DCMI_CR_CM; }
typedef struct { uint32 DCMI_VerticalStartLine,DCMI_HorizontalOffsetCount,DCMI_VerticalLineCount,DCMI_CaptureCount; } DCMI_CROPInitTypeDef;
static void DCMI_CROPConfig(DCMI_CROPInitTypeDef*c) { DCMI->CWSTRTR=c->DCMI_HorizontalOffsetCount|(c->DCMI_VerticalStartLine<<16);DCMI->CWSIZER=c->DCMI_CaptureCount|(c->DCMI_VerticalLineCount<<16); }
'''
# Peripheral configuration constants are irrelevant to the race model, but all
# actual driver statements execute. Real ARMCC compilation verifies their types.
zeros = '''RCC_AHB1Periph_DMA2 RCC_AHB2Periph_DCMI GPIO_AF_DCMI GPIO_Mode_AF GPIO_OType_PP GPIO_Speed_100MHz GPIO_PuPd_NOPULL DMA_Channel_1 DMA_DIR_PeripheralToMemory DMA_PeripheralInc_Disable DMA_MemoryInc_Enable DMA_PeripheralDataSize_Word DMA_MemoryDataSize_Word DMA_Mode_Normal DMA_Priority_VeryHigh DMA_FIFOMode_Enable DMA_FIFOThreshold_HalfFull DMA_FIFOMode_Disable DMA_FIFOThreshold_1QuarterFull DMA_MemoryBurst_Single DMA_PeripheralBurst_Single DCMI_CaptureMode_SnapShot DCMI_SynchroMode_Hardware DCMI_PCKPolarity_Rising DCMI_PCKPolarity_Falling DCMI_VSPolarity_Low DCMI_VSPolarity_High DCMI_HSPolarity_Low DCMI_CaptureRate_All_Frame DCMI_ExtendedDataMode_8b'''.split()
zeros += [f'RCC_AHB1Periph_GPIO{x}' for x in 'ABCDE']
zeros += [f'GPIO_Pin_{i}' for i in range(16)]
zeros += [f'GPIO_PinSource{i}' for i in range(16)]
prefix += '\n'.join(f'#define {name} 0U' for name in zeros) + '\n'


tests = r'''
static unsigned checks;
#define CHECK(x) do { checks++;if(!(x)){fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#x);exit(1);} } while(0)
static void *b0=(void*)(uintptr_t)0x20000000U;
static void *b1=(void*)(uintptr_t)0x20010000U;
static void setup(void) {
    stop_stuck=0;tick_hook=NULL;
    CHECK(Camera_DcmiInit(b0,38400)==STATUS_OK);
    CHECK(Camera_DcmiStart()==STATUS_OK);
    delay_calls=0;
}
static void complete_dma(void) { dma_flags|=DMA_FLAG_TCIF1;mock_dma.NDTR=0; }
static void complete_frame(void) { dcmi_flags|=DCMI_FLAG_FRAMERI;mock_dcmi.CR&=~DCMI_CR_CAPTURE; }
static void delayed_dma(void) { if(delay_calls==2) { complete_dma();mock_dcmi.SR=0; } }
static void delayed_frame(void) { if(delay_calls==2) complete_frame(); }
static void delayed_fifo(void) { if(delay_calls==2) mock_dcmi.SR=0; }

#if (CAM_SENSOR == CAM_SENSOR_OV5640)
static void slow_wait_hook(uint32 us) {
    CHECK(us==5U);
    DWT->CYCCNT+=504000U;  // 3ms of real callback work must count against timeout.
}
static void check_snapshot_diagnostics(void) {
    dcmi_snapshot_diagnostics d, saved, zero={0};
    uint32 pre_cr, pre_dma_cr;
    Camera_DcmiSnapshotGetDiagnostics(NULL);
    CHECK(sizeof(d)==15U*sizeof(uint32));
    CHECK(offsetof(dcmi_snapshot_diagnostics,last_reason)==4U*sizeof(uint32));
    CHECK(offsetof(dcmi_snapshot_diagnostics,max_capture_cycles)==13U*sizeof(uint32));
    CHECK(offsetof(dcmi_snapshot_diagnostics,frame_errors)==14U*sizeof(uint32));
    CHECK(Camera_DcmiInit(b0,38400)==STATUS_OK);
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(!memcmp(&d,&zero,sizeof(d)));
    CHECK(Camera_DcmiCaptureFrame(0xffffffffU)==STATUS_PARAM && !Camera_DcmiGetBusy());
    SystemCoreClock=0;
    CHECK(Camera_DcmiCaptureFrame(2)==STATUS_PARAM && !Camera_DcmiGetBusy());
    SystemCoreClock=168000000U;
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.attempts==0);
    setup();Camera_DcmiSetWaitHook(slow_wait_hook);
    CHECK(Camera_DcmiWaitFrame(2)==STATUS_TIMEOUT && delay_calls==1);
    Camera_DcmiSetWaitHook(NULL);
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.last_capture_cycles==504840U);
    DWT->CYCCNT=0xffff0000U;setup();
    CHECK(Camera_DcmiWaitFrame(2)==STATUS_TIMEOUT && delay_calls==400);
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.last_capture_cycles==336000U);
    CHECK(Camera_DcmiInit(b0,38400)==STATUS_OK);
    CHECK(Camera_DcmiStart()==STATUS_OK);
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.attempts==1);
    CHECK(Camera_DcmiStart()==STATUS_BUSY);
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.attempts==1 && !d.timeouts && !d.last_capture_cycles);
    complete_dma();complete_frame();DWT->CYCCNT+=123;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_OK);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.last_capture_cycles==123 && d.max_capture_cycles==123 && !d.last_reason);

    // Unsigned elapsed timing is valid when DWT wraps between Start and finish.
    DWT->CYCCNT=0xffffffcdU;
    CHECK(Camera_DcmiStart()==STATUS_OK);
    DWT->CYCCNT=100;
    complete_dma();complete_frame();CHECK(Camera_DcmiWaitFrame(0)==STATUS_OK);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.attempts==2 && d.last_capture_cycles==151 && d.max_capture_cycles==151);

    // A rejected Init or a Start whose DMA reload fails does not reset/increment.
    CHECK(Camera_DcmiInit(NULL,38400)==STATUS_PARAM);
    mock_dma.CR|=DMA_SxCR_EN;stop_stuck=1;
    CHECK(Camera_DcmiStart()==STATUS_TIMEOUT);
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.attempts==2 && !d.stop_errors);
    stop_stuck=0;CHECK(Camera_DcmiStop()==STATUS_OK);

    // Capture all seven raw registers before Stop clears flags and DCMI FIFO.
    setup();complete_frame();mock_dcmi.SR=6;mock_dcmi.CR|=0x80000000U;
    mock_dma.NDTR=17;mock_dma.FCR=0x81;mock_dma.CR|=0x2000;
    dma_flags=0x80000000U|DMA_FLAG_HTIF1;
    pre_cr=mock_dcmi.CR;pre_dma_cr=mock_dma.CR;
    CHECK(Camera_DcmiWaitFrame(2)==STATUS_TIMEOUT);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.attempts==1 && d.timeouts==1 && !d.hardware_errors && !d.stop_errors);
    CHECK(d.last_reason==DCMI_SNAPSHOT_REASON_TIMEOUT);
    CHECK(d.last_dcmi_cr==pre_cr && d.last_dcmi_sr==6 && d.last_dcmi_risr==DCMI_FLAG_FRAMERI);
    CHECK(d.last_dma_lisr==(0x80000000U|DMA_FLAG_HTIF1));
    CHECK(d.last_dma_ndtr==17 && d.last_dma_cr==pre_dma_cr && d.last_dma_fcr==0x81);
    CHECK(d.last_capture_cycles==336000 && d.max_capture_cycles==336000);
    CHECK(!dcmi_flags && mock_dcmi.SR==0 && !(dma_flags&DMA_FLAG_HTIF1));
    saved=d;
    CHECK(Camera_DcmiStart()==STATUS_OK);
    complete_dma();complete_frame();DWT->CYCCNT+=19;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_OK);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.attempts==2 && d.timeouts==1 && d.last_capture_cycles==19 && d.max_capture_cycles==336000);
    CHECK(d.last_reason==saved.last_reason && d.last_dcmi_cr==saved.last_dcmi_cr);
    CHECK(d.last_dcmi_sr==saved.last_dcmi_sr && d.last_dcmi_risr==saved.last_dcmi_risr);
    CHECK(d.last_dma_lisr==saved.last_dma_lisr && d.last_dma_ndtr==saved.last_dma_ndtr);
    CHECK(d.last_dma_cr==saved.last_dma_cr && d.last_dma_fcr==saved.last_dma_fcr);

    // All hardware failures have reason 2; completion still cannot publish them.
    for(unsigned i=0;i<5;i++) {
        setup();complete_dma();complete_frame();
        if(i<3) dma_flags|=1U<<i;
        else dcmi_flags|=(i==3?DCMI_FLAG_OVFRI:DCMI_FLAG_ERRRI);
        CHECK(Camera_DcmiWaitFrame(2)==STATUS_ERROR);
        Camera_DcmiSnapshotGetDiagnostics(&d);
        CHECK(d.attempts==1 && d.hardware_errors==1 && !d.timeouts && !d.stop_errors);
        CHECK(d.last_reason==DCMI_SNAPSHOT_REASON_HW_ERROR);
        CHECK(i<3 ? !!(d.last_dma_lisr&(1U<<i)) : !!(d.last_dcmi_risr&(i==3?DCMI_FLAG_OVFRI:DCMI_FLAG_ERRRI)));
    }

    // Stop failure is separate from a capture timeout and retains the pre-Stop CR.
    setup();complete_dma();complete_frame();DWT->CYCCNT+=133;
    mock_dma.FCR=0x29;pre_cr=mock_dcmi.CR;pre_dma_cr=mock_dma.CR;stop_stuck=1;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.stop_errors==1 && !d.timeouts && !d.hardware_errors && d.last_reason==4);
    CHECK(d.last_dcmi_cr==pre_cr && (d.last_dcmi_cr&DCMI_CR_ENABLE));
    CHECK(d.last_dma_cr==pre_dma_cr && d.last_dma_fcr==0x29 && d.last_dma_ndtr==0);
    CHECK(d.last_capture_cycles==133 && d.max_capture_cycles==133);
    saved=d;
    // Repeated fault retries may measure later finish calls, but cannot re-count
    // or replace the original failure evidence with post-Stop registers.
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.stop_errors==1 && !d.timeouts && !d.hardware_errors && d.attempts==1);
    CHECK(d.last_reason==4 && d.last_dcmi_cr==saved.last_dcmi_cr && d.last_dma_lisr==saved.last_dma_lisr);
    CHECK(d.last_capture_cycles>133 && d.max_capture_cycles==d.last_capture_cycles);
    stop_stuck=0;CHECK(Camera_DcmiWaitFrame(0)==STATUS_ERROR);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.stop_errors==1 && !d.hardware_errors && d.last_reason==4);
    CHECK(Camera_DcmiStart()==STATUS_OK);complete_dma();complete_frame();
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_OK);
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.attempts==2 && d.stop_errors==1 && d.last_reason==4);

    setup();mock_dma.NDTR=77;stop_stuck=1;
    CHECK(Camera_DcmiWaitFrame(2)==STATUS_TIMEOUT);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.timeouts==1 && d.stop_errors==1 && !d.hardware_errors && d.last_reason==5);
    CHECK(d.last_dma_ndtr==77 && d.last_capture_cycles==336000);
    stop_stuck=0;CHECK(Camera_DcmiStop()==STATUS_OK);
    setup();dma_flags|=DMA_FLAG_TEIF1;stop_stuck=1;
    CHECK(Camera_DcmiWaitFrame(2)==STATUS_TIMEOUT);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.hardware_errors==1 && d.stop_errors==1 && !d.timeouts && d.last_reason==6);
    stop_stuck=0;CHECK(Camera_DcmiStop()==STATUS_OK);

    primask=0;Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(primask==0);
    primask=1;Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(primask==1);primask=0;
    CHECK(Camera_DcmiInit(b0,38400)==STATUS_OK);
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(!memcmp(&d,&zero,sizeof(d)));
}

static void terminal_frame(void) {
    complete_dma();complete_frame();
    mock_dma.CR&=~DMA_SxCR_EN;
    mock_dcmi.SR=4U;
}
static void interrupt_tail_condition(void) {
    if(delay_calls==1)mock_dma.CR|=DMA_SxCR_EN;
    else if(delay_calls==2)mock_dma.CR&=~DMA_SxCR_EN;
}
static void tail_hardware_error(void) {
    if(delay_calls==2)dma_flags|=DMA_FLAG_TEIF1;
}
static void check_terminal_frame_recovery(void) {
    dcmi_snapshot_diagnostics d;
    dcmi_stream_stats stats;
    setup();terminal_frame();
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_ERROR && delay_calls==20);
    CHECK(!Camera_DcmiGetBusy() && mock_dcmi.SR==0);
    Camera_DcmiSnapshotGetStats(&stats);
    CHECK(stats.frames==0 && stats.errors==1);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.frame_errors==1 && d.last_reason==DCMI_SNAPSHOT_REASON_FRAME_ERROR);
    CHECK(!d.timeouts && !d.hardware_errors && !d.stop_errors);
    CHECK(d.last_dcmi_sr==4 && !(d.last_dcmi_cr&DCMI_CR_CAPTURE));
    CHECK(d.last_dcmi_risr==DCMI_FLAG_FRAMERI && d.last_dma_ndtr==0);
    CHECK((d.last_dma_lisr&DMA_FLAG_TCIF1) && !(d.last_dma_cr&DMA_SxCR_EN));
    CHECK(d.last_capture_cycles==16800U);
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_ERROR);
    CHECK(Camera_DcmiStart()==STATUS_OK);
    complete_dma();complete_frame();
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_OK);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==1 && stats.errors==1);
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.frame_errors==1 && d.last_reason==8 && d.last_dcmi_sr==4);

    // A transient FNE that clears during the grace period is still a valid frame.
    setup();terminal_frame();tick_hook=delayed_fifo;
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_OK && delay_calls==2);
    tick_hook=NULL;Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(!d.frame_errors && !d.timeouts && !d.last_reason);

    // Every terminal predicate is necessary; unknown/incomplete frames keep timeout behavior.
    for(unsigned missing=0;missing<5;missing++) {
        setup();terminal_frame();
        if(missing==0)dcmi_flags&=~DCMI_FLAG_FRAMERI;
        if(missing==1)mock_dcmi.CR|=DCMI_CR_CAPTURE;
        if(missing==2)dma_flags&=~DMA_FLAG_TCIF1;
        if(missing==3)mock_dma.NDTR=1;
        if(missing==4)mock_dma.CR|=DMA_SxCR_EN;
        CHECK(Camera_DcmiWaitFrame(1)==STATUS_TIMEOUT && delay_calls==200);
        Camera_DcmiSnapshotGetDiagnostics(&d);
        CHECK(d.timeouts==1 && !d.frame_errors && d.last_reason==1);
    }

    // The full condition must persist; a reappearing candidate gets a new 100us window.
    setup();terminal_frame();tick_hook=interrupt_tail_condition;
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_ERROR && delay_calls==22);
    tick_hook=NULL;Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.frame_errors==1);

    // Poll-only calls never wait, but remember a candidate across calls and DWT wrap.
    DWT->CYCCNT=0xfffff000U;setup();terminal_frame();
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT && delay_calls==0 && Camera_DcmiGetBusy());
    DWT->CYCCNT+=16799U;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT && delay_calls==0 && Camera_DcmiGetBusy());
    DWT->CYCCNT++;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_ERROR && delay_calls==0 && !Camera_DcmiGetBusy());
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.last_capture_cycles==16800U && d.frame_errors==1);

    // A candidate from a stopped capture must not shorten the next one's grace period.
    setup();terminal_frame();CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT);
    CHECK(Camera_DcmiStop()==STATUS_OK);DWT->CYCCNT+=168000U;
    CHECK(Camera_DcmiStart()==STATUS_OK);terminal_frame();
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT && Camera_DcmiGetBusy());
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_ERROR && delay_calls==20);

    // A real hardware error takes precedence over classifying a length/tail failure.
    setup();terminal_frame();tick_hook=tail_hardware_error;
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_ERROR && delay_calls==2);
    tick_hook=NULL;Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.hardware_errors==1 && !d.frame_errors && !d.timeouts && d.last_reason==2);
}

static void short_progress(void) {
    if(delay_calls<=2)mock_dma.NDTR--;
}
static void short_unfinished(void) {
    mock_dma.NDTR--;
}
static void short_interrupt(void) {
    if(delay_calls==1)mock_dcmi.SR=4U;
    if(delay_calls==2)mock_dcmi.SR=0U;
}
static void check_short_frame_recovery(void) {
    dcmi_snapshot_diagnostics d;
    dcmi_stream_stats stats;
    setup();complete_frame();mock_dma.NDTR=7617;mock_dma.FCR=13;
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_ERROR && delay_calls==20);
    CHECK(!Camera_DcmiGetBusy());
    Camera_DcmiSnapshotGetDiagnostics(&d);
    CHECK(d.last_reason==DCMI_SNAPSHOT_REASON_SHORT_FRAME && d.frame_errors==1);
    CHECK(!d.timeouts&&!d.hardware_errors&&!d.stop_errors);
    CHECK(d.last_dma_ndtr==7617 && d.last_dma_fcr==13 && (d.last_dma_cr&DMA_SxCR_EN));
    CHECK(!(d.last_dcmi_sr&4) && !(d.last_dcmi_cr&DCMI_CR_CAPTURE));
    Camera_DcmiSnapshotGetStats(&stats);CHECK(!stats.frames&&stats.errors==1);
    CHECK(Camera_DcmiStart()==STATUS_OK);complete_dma();complete_frame();
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_OK);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==1&&stats.errors==1);

    // A queued DMA tail may still complete successfully during the grace period.
    setup();complete_frame();tick_hook=delayed_dma;
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_OK && delay_calls==2);tick_hook=NULL;
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(!d.frame_errors);

    // Progress restarts the grace period; continuously moving DMA uses normal timeout.
    setup();complete_frame();tick_hook=short_progress;
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_ERROR && delay_calls==22);tick_hook=NULL;
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.last_dma_ndtr==9598 && d.last_reason==16);
    setup();complete_frame();tick_hook=short_unfinished;
    CHECK(Camera_DcmiWaitFrame(1)==STATUS_TIMEOUT && delay_calls==200);tick_hook=NULL;
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(!d.frame_errors&&d.timeouts==1);
    setup();complete_frame();tick_hook=short_interrupt;
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_ERROR && delay_calls==22);tick_hook=NULL;

    // Missing frame-end, active capture, or nonempty DCMI FIFO cannot be called a short frame.
    for(unsigned missing=0;missing<3;missing++){
        setup();complete_frame();
        if(missing==0)dcmi_flags&=~DCMI_FLAG_FRAMERI;
        if(missing==1)mock_dcmi.CR|=DCMI_CR_CAPTURE;
        if(missing==2)mock_dcmi.SR=4;
        CHECK(Camera_DcmiWaitFrame(1)==STATUS_TIMEOUT && delay_calls==200);
        Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(!d.frame_errors&&d.timeouts==1);
    }
    DWT->CYCCNT=0xfffff000U;setup();complete_frame();
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT && Camera_DcmiGetBusy());
    DWT->CYCCNT+=16800U;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_ERROR && !Camera_DcmiGetBusy());
    setup();complete_frame();tick_hook=tail_hardware_error;
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_ERROR && delay_calls==2);tick_hook=NULL;
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.last_reason==2&&!d.frame_errors);
    setup();complete_frame();stop_stuck=1;
    CHECK(Camera_DcmiWaitFrame(1000)==STATUS_TIMEOUT && Camera_DcmiGetBusy());
    Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(d.last_reason==20&&d.frame_errors==1&&d.stop_errors==1);
    stop_stuck=0;CHECK(Camera_DcmiStop()==STATUS_OK);
}
#endif
int main(void) {
    dcmi_stream_stats stats;dcmi_frame_view view;uint32 cycles;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_ERROR);
    Camera_DcmiSnapshotGetStats(NULL);
    setup();
    CHECK(Camera_DcmiStop()==STATUS_OK);
    CHECK(Camera_DcmiSetPixelClockEdge(1)==STATUS_OK && (DCMI->CR&DCMI_CR_PCKPOL));
    CHECK(Camera_DcmiSetPixelClockEdge(0)==STATUS_OK && !(DCMI->CR&DCMI_CR_PCKPOL));
    CHECK(Camera_DcmiSetPixelClockEdge(2)==STATUS_PARAM);
    CHECK(Camera_DcmiStart()==STATUS_OK);
    CHECK(Camera_DcmiSetPixelClockEdge(1)==STATUS_BUSY && !(DCMI->CR&DCMI_CR_PCKPOL));
    CHECK(Camera_DcmiStop()==STATUS_OK);
    stop_stuck=1;mock_dma.CR|=DMA_SxCR_EN;
    CHECK(Camera_DcmiSetPixelClockEdge(1)==STATUS_TIMEOUT && !(DCMI->CR&DCMI_CR_PCKPOL));
    stop_stuck=0;CHECK(Camera_DcmiStop()==STATUS_OK);
    dcmi_stream_owned=1;
    CHECK(Camera_DcmiSetPixelClockEdge(1)==STATUS_BUSY);
    dcmi_stream_owned=0;
    setup();
#if (CAM_SENSOR == CAM_SENSOR_OV5640)
    // No stale completion from the preceding acquisition may release this one.
    CHECK(Camera_DcmiStop()==STATUS_OK);
    dma_flags=DMA_FLAG_TCIF1;dcmi_flags=DCMI_FLAG_FRAMERI|DCMI_FLAG_VSYNCRI;
    CHECK(Camera_DcmiStart()==STATUS_OK);
    CHECK(!(dma_flags&DMA_FLAG_TCIF1) && !dcmi_flags);
    CHECK(mock_dma.NDTR==9600);
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT && dcmi_busy_flag);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.errors==0 && stats.frames==0);

    // TC before FRAME must remain owned, even though the byte count is complete.
    complete_dma();
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT && dcmi_busy_flag);
    delay_calls=0;tick_hook=delayed_frame;
    CHECK(Camera_DcmiWaitFrame(4)==STATUS_OK && delay_calls==2);
    tick_hook=NULL;
    CHECK(!dcmi_busy_flag && !(mock_dma.CR&DMA_SxCR_EN));
    CHECK(!(mock_dcmi.CR&(DCMI_CR_ENABLE|DCMI_CR_CAPTURE)) && mock_dcmi.SR==0);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==1 && stats.errors==0 && stats.frame_cycles==0);
    cycles=DWT->CYCCNT;

    // Stats survive stop/start and frame_cycles includes time spent outside capture.
    DWT->CYCCNT+=1234;
    CHECK(Camera_DcmiStart()==STATUS_OK);
    complete_frame();mock_dcmi.SR=4U;
    dcmi_flags|=DCMI_FLAG_VSYNCRI;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT && dcmi_busy_flag);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.vsyncs==1 && stats.errors==0);
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.vsyncs==1);
    delay_calls=0;tick_hook=delayed_dma;
    CHECK(Camera_DcmiWaitFrame(4)==STATUS_OK && delay_calls==2);
    tick_hook=NULL;
    Camera_DcmiSnapshotGetStats(&stats);
    CHECK(stats.frames==2 && stats.errors==0 && stats.frame_cycles==DWT->CYCCNT-cycles);

    // Both completions still require an empty DCMI FIFO; allow trailing state to settle.
    setup();complete_dma();complete_frame();mock_dcmi.SR=4U;
    tick_hook=delayed_fifo;
    CHECK(Camera_DcmiWaitFrame(4)==STATUS_OK && delay_calls==2);
    tick_hook=NULL;
    setup();complete_dma();complete_frame();mock_dcmi.SR=4U;
    CHECK(Camera_DcmiWaitFrame(2)==STATUS_TIMEOUT && !dcmi_busy_flag);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==0 && stats.errors==1);

    // Short/empty frame, missing FRAME, or a premature DMA flush TC cannot succeed.
    setup();complete_frame();
    CHECK(Camera_DcmiWaitFrame(2)==STATUS_ERROR && delay_calls==20);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==0 && stats.errors==1);
    setup();complete_dma();
    CHECK(Camera_DcmiWaitFrame(2)==STATUS_TIMEOUT);
    setup();complete_frame();dma_flags|=DMA_FLAG_TCIF1;mock_dma.NDTR=3;
    CHECK(Camera_DcmiWaitFrame(2)==STATUS_ERROR);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==0 && stats.errors==1);

    // All peripheral/DMA errors take precedence over otherwise-complete buffers.
    for(unsigned i=0;i<5;i++) {
        setup();complete_dma();complete_frame();
        if(i<3) dma_flags|=1U<<i;
        else dcmi_flags|=(i==3?DCMI_FLAG_OVFRI:DCMI_FLAG_ERRRI);
        CHECK(Camera_DcmiWaitFrame(4)==STATUS_ERROR && !dcmi_busy_flag);
        Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==0 && stats.errors==1);
    }
    // Stop timeout must not publish, release, or later reinterpret the same frame as success.
    setup();complete_dma();complete_frame();stop_stuck=1;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_TIMEOUT && dcmi_busy_flag);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==0 && stats.errors==1);
    CHECK(Camera_DcmiStart()==STATUS_BUSY);
    stop_stuck=0;
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_ERROR && !dcmi_busy_flag);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==0 && stats.errors==1);
    CHECK(Camera_DcmiStart()==STATUS_OK);
    complete_dma();complete_frame();CHECK(Camera_DcmiWaitFrame(0)==STATUS_OK);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==1 && stats.errors==1);

    CHECK(Camera_DcmiInit(b0,38400)==STATUS_OK);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.frames==0 && stats.errors==0 && stats.vsyncs==0 && stats.frame_cycles==0);
    CHECK(Camera_DcmiCaptureFrame(0)==STATUS_TIMEOUT && !dcmi_busy_flag);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(stats.errors==1 && stats.frames==0);
    primask=1;Camera_DcmiSnapshotGetStats(&stats);CHECK(primask==1);primask=0;
#else
    // OV7670 retains its existing TC-only acceptance; new stats intentionally report zero.
    complete_dma();CHECK(Camera_DcmiWaitFrame(0)==STATUS_OK && !dcmi_busy_flag);
    Camera_DcmiSnapshotGetStats(&stats);CHECK(!stats.frames && !stats.errors && !stats.vsyncs && !stats.frame_cycles);
    (void)cycles;(void)delayed_dma;(void)delayed_frame;(void)delayed_fifo;
#endif
#if (CAM_SENSOR == CAM_SENSOR_OV5640)
    check_snapshot_diagnostics();
    check_terminal_frame_recovery();
    check_short_frame_recovery();
#else
    {
        dcmi_snapshot_diagnostics d,zero={0};
        memset(&d,0xff,sizeof(d));
        Camera_DcmiSnapshotGetDiagnostics(NULL);
        primask=1;Camera_DcmiSnapshotGetDiagnostics(&d);CHECK(primask==1);primask=0;
        CHECK(!memcmp(&d,&zero,sizeof(d)));
    }
#endif
    // Continuous stream still publishes on DMA TC without a FRAME flag.
    CHECK(Camera_DcmiStreamStartFullFrame(b0,b1,38400,160,120)==STATUS_OK);
    CHECK(Camera_DcmiWaitFrame(0)==STATUS_BUSY);
    mock_dma.CR^=DMA_SxCR_CT;dma_flags|=DMA_FLAG_TCIF1;DMA2_Stream1_IRQHandler();
    CHECK(Camera_DcmiStreamAcquire(0,&view,0)==STATUS_OK);
    CHECK(view.data==b0 && view.sequence==1);
    Camera_DcmiStreamGetStats(&stats);CHECK(stats.frames==1 && stats.errors==0);
    CHECK(Camera_DcmiStop()==STATUS_OK);
    printf("PASS: sensor %u, %u complete-driver snapshot/stream checks\n",CAM_SENSOR,checks);
    return 0;
}
'''

OUT.mkdir(parents=True, exist_ok=True)
gcc = shutil.which('gcc') or r'C:\mingw64\bin\gcc.exe'
for sensor in (5640, 7670):
    path = OUT / f'dcmi_snapshot_{sensor}.c'
    exe = path.with_suffix('.exe')
    config = f'#define CAM_SENSOR {sensor}\n#define CAM_SENSOR_OV5640 5640\n'
    path.write_text(config + prefix + '\n' + header + '\n' + source + '\n' + tests, encoding='utf-8')
    subprocess.run([gcc, '-std=c99', '-Wall', '-Wextra', '-Werror',
                    '-Wno-pointer-to-int-cast', '-O2', str(path), '-o', str(exe)], check=True)
    subprocess.run([str(exe)], check=True, timeout=10)
