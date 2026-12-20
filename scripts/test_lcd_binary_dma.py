"""Run the actual LCD row-DMA code with simulated hardware completion/errors."""
from pathlib import Path
import shutil
import subprocess

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'agent/lcd_dma_rows_fix_20261007/host'
OUT.mkdir(parents=True,exist_ok=True)
lcd=(ROOT/'Lib/lcd/Source/lcd_spi_154.c').read_text(encoding='gbk')

def extract(signature):
    start=lcd.index(signature);end=lcd.index('{',start)+1;depth=1
    while depth:
        depth+=(lcd[end]=='{')-(lcd[end]=='}');end+=1
    return lcd[start:end]

support=lcd[lcd.index('#define LCD_DMA_FLAGS'):lcd.index('void LCD_DisplayBinary8Lines(')]
support=support.replace('DMA1_Stream5->M0AR=(uint32_t)pixels;','DMA1_Stream5->M0AR=(uintptr_t)pixels;')
support=support.replace('DMA1_Stream5->PAR=(uint32_t)&LCD_SPI->DR;','DMA1_Stream5->PAR=(uintptr_t)&LCD_SPI->DR;')
lut_start=lcd.index('static const uint16_t LCD_Gray565Lut[256]')
lut_end=lcd.index('\n};',lut_start)+3
gray_lut=lcd[lut_start:lut_end]
fixture=r'''
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
#include <string.h>
#define LCD_Width 8
#define LCD_Height 6
#define SPI_I2S_FLAG_BSY 2
#define SPI_I2S_FLAG_TXE 1
#define SPI_CR1_SPE 4
#define SPI_CR1_DFF 8
#define SPI_CR2_TXDMAEN 2
#define RESET 0
#define ENABLE 1
#define RCC_AHB1Periph_DMA1 1
#define DMA_SxCR_EN 1
#define DMA_SxCR_DIR_0 0x40
#define DMA_SxCR_MINC 0x400
#define DMA_SxCR_PSIZE_0 0x800
#define DMA_SxCR_MSIZE_0 0x2000
#define DMA_SxCR_PL_0 0x10000
#define DMA_SxFCR_DMDIS 4
#define DMA_SxFCR_FTH_0 1
#define DMA_HIFCR_CTCIF5 0x800
#define DMA_HIFCR_CHTIF5 0x400
#define DMA_HIFCR_CTEIF5 0x200
#define DMA_HIFCR_CDMEIF5 0x100
#define DMA_HIFCR_CFEIF5 0x40
#define DMA_HISR_TCIF5 0x800
#define DMA_HISR_TEIF5 0x200
#define DMA_HISR_DMEIF5 0x100
#define DMA_HISR_FEIF5 0x40
#define CoreDebug_DEMCR_TRCENA_Msk 1
#define DWT_CTRL_CYCCNTENA_Msk 1
static struct { unsigned SR,CR1,CR2,DR; } spi={1,4,0,0};
#define LCD_SPI (&spi)
static struct { uintptr_t CR,M0AR,NDTR,FCR,PAR; } stream;
static struct { unsigned HISR,HIFCR; } dma;
static struct { unsigned DEMCR; } debug;
typedef struct { unsigned CYCCNT,CTRL; } Counter;
static Counter counter;
#define CoreDebug (&debug)
#define DMA1 (&dma)
#define DMA1_Stream5 (&stream)
static unsigned SystemCoreClock=168000000;
static uint16_t output[100];
static unsigned count,starts,inject_error,inject_timeout,cs,windows,cpu_writes;
static unsigned inject_fifo_before_tc,inject_fifo_with_tc,inject_stopped_fifo,inject_incomplete_tc;
static unsigned injected_fifo,fail_after_rows;
static uintptr_t last_buffer;
#define LCD_CS_L (cs=1)
#define LCD_CS_H (cs=0)
static void host_barrier(void) { assert(!(spi.CR2&SPI_CR2_TXDMAEN)); }
#define __DMB() host_barrier()
static void RCC_AHB1PeriphClockCmd(unsigned p,unsigned enabled) { assert(p==1 && enabled==1); }
static void LCD_SetAddress(unsigned x,unsigned y,unsigned x2,unsigned y2)
{ assert(x<=x2&&x2<8&&y<=y2&&y2<6);count=0;windows++; }
static void host_cpu_write(uint16_t pixel) {
    assert(cs && (spi.CR1&SPI_CR1_DFF) && !(spi.CR2&SPI_CR2_TXDMAEN) && !(stream.CR&DMA_SxCR_EN));
    assert(count<100);output[count++]=pixel;cpu_writes++;
}
static Counter *host_clock(void) {
    if (dma.HIFCR) { dma.HISR&=~dma.HIFCR;dma.HIFCR=0; }
    if (stream.CR & DMA_SxCR_EN) {
        if (inject_error && starts==fail_after_rows) { dma.HISR=DMA_HISR_TEIF5;stream.CR&=~DMA_SxCR_EN; }
        else if (inject_stopped_fifo && starts==fail_after_rows) { dma.HISR=DMA_HISR_FEIF5;stream.CR&=~DMA_SxCR_EN; }
        else if (inject_incomplete_tc && starts==fail_after_rows) { dma.HISR=DMA_HISR_TCIF5;stream.CR&=~DMA_SxCR_EN; }
        else if (inject_fifo_before_tc && !injected_fifo) { dma.HISR=DMA_HISR_FEIF5;injected_fifo=1; }
        else if (!(inject_timeout && starts==fail_after_rows)) {
            const uint16_t *source=(const uint16_t *)(uintptr_t)stream.M0AR;
            unsigned i;
            assert(cs && (spi.CR2&SPI_CR2_TXDMAEN) && (spi.CR1&SPI_CR1_DFF));
            assert(stream.PAR==(uintptr_t)&spi.DR && stream.FCR==(DMA_SxFCR_DMDIS|DMA_SxFCR_FTH_0));
            assert(stream.CR==(DMA_SxCR_EN|DMA_SxCR_DIR_0|DMA_SxCR_MINC|DMA_SxCR_PSIZE_0|DMA_SxCR_MSIZE_0|DMA_SxCR_PL_0));
            if (starts) assert((uintptr_t)source!=last_buffer);
            last_buffer=(uintptr_t)source;starts++;
            for(i=0;i<stream.NDTR;i++) { assert(count<100);output[count++]=source[i]; }
            stream.NDTR=0;stream.CR&=~DMA_SxCR_EN;dma.HISR=DMA_HISR_TCIF5;
            if (inject_fifo_with_tc) { dma.HISR|=DMA_HISR_FEIF5; }
            injected_fifo=0;
        }
    }
    counter.CYCCNT+=168000;
    return &counter;
}
#define DWT host_clock()
static void reset_log(void) { count=starts=windows=cpu_writes=0;last_buffer=0; }
'''
checks=r'''
int main(void) {
    uint8_t image[24],saved[24];
    int16_t left[4]={1,2,-1,2},right[4]={4,4,-1,4},middle[4]={3,3,3,3};
    unsigned i,n,seed=12345,threshold;
    for(n=0;n<1000;n++) {
        threshold=n%256;
        for(i=0;i<24;i++) { seed=seed*1664525U+1013904223U;image[i]=(uint8_t)(seed>>24); }
        memcpy(saved,image,24);reset_log();
        LCD_DisplayBinary8Lines(0,0,6,4,image,NULL,NULL,NULL,1,2,3,0,threshold);
        assert(count==24&&starts==4);
        for(i=0;i<24;i++) assert(output[i]==(image[i]>threshold?0xFFFF:0));
        assert(!memcmp(saved,image,24));
        reset_log();LCD_DisplayBinary8Lines(6,4,6,4,image,NULL,NULL,NULL,1,2,3,0,threshold);
        assert(count==4&&starts==2);
        assert(output[0]==(image[0]>threshold?0xFFFF:0));
        assert(output[2]==(image[6]>threshold?0xFFFF:0));
        assert(!cs&&spi.CR1==SPI_CR1_SPE&&!(spi.CR2&SPI_CR2_TXDMAEN)&&!(stream.CR&DMA_SxCR_EN));
    }
    reset_log();LCD_DisplayBinary8Lines(0,0,6,4,image,left,right,middle,0xF800,0x07E0,0xFFE0,0,100);
    assert(count==24&&output[1]==0xF800&&output[4]==0x07E0);
    for(i=0;i<4;i++)assert(output[i*6+3]==0xFFE0);
    reset_log();LCD_DisplayBinary8Lines(0,0,6,4,NULL,left,right,middle,1,2,3,0,100);assert(count==0);
    inject_fifo_with_tc=1;reset_log();LCD_DisplayBinary8Lines(0,0,6,4,image,NULL,NULL,NULL,1,2,3,0,100);
    assert(count==24&&starts==4&&LCD_GetDmaErrors()==0&&!LCD_IsDmaFallback()&&lcd_dma_fifo_events==4);
    inject_fifo_with_tc=0;inject_fifo_before_tc=1;reset_log();
    LCD_DisplayBinary8Lines(0,0,6,4,image,NULL,NULL,NULL,1,2,3,0,100);
    assert(count==24&&starts==4&&LCD_GetDmaErrors()==0&&!LCD_IsDmaFallback()&&lcd_dma_fifo_events==8);
    inject_fifo_before_tc=0;
    /* Fail before row 0, in the middle, or during the LAST wait. Each must
     * redraw the entire same image, keep all overlays, then stay on CPU. */
    for(unsigned kind=0;kind<4;kind++)for(unsigned row=0;row<4;row++) {
        lcd_dma_fallback=0;lcd_dma_errors=0;
        inject_error=(kind==0);inject_timeout=(kind==1);
        inject_stopped_fifo=(kind==2);inject_incomplete_tc=(kind==3);fail_after_rows=row;
        reset_log();LCD_DisplayBinary8Lines(0,0,6,4,image,left,right,middle,0xF800,0x07E0,0xFFE0,0,100);
        assert(LCD_GetDmaErrors()==1&&LCD_IsDmaFallback()&&LCD_GetDmaLastStatus());
        assert(count==24&&cpu_writes==24&&windows==2&&starts==row);
        assert(!cs&&spi.CR1==SPI_CR1_SPE&&!(spi.CR2&SPI_CR2_TXDMAEN)&&!(stream.CR&DMA_SxCR_EN));
        assert(output[1]==0xF800&&output[4]==0x07E0);
        for(i=0;i<4;i++)assert(output[6*i+3]==0xFFE0);
        reset_log();LCD_DisplayBinary8Lines(6,4,6,4,image,NULL,NULL,NULL,1,2,3,0,100);
        assert(count==4&&cpu_writes==4&&windows==1&&starts==0&&LCD_GetDmaErrors()==1);
        assert(output[0]==(image[0]>100?0xFFFF:0));
        assert(output[2]==(image[6]>100?0xFFFF:0));
    }
    lcd_dma_fallback=0;lcd_dma_errors=0;
    inject_error=inject_timeout=inject_stopped_fifo=inject_incomplete_tc=0;
    reset_log();
    for(i=0;i<24;i++)image[i]=(uint8_t)(i*10U);
    memcpy(saved,image,24);
    LCD_DisplayGray8Lines(0,0,6,4,image,NULL,NULL,NULL,0,0,0,0);
    assert(count==24&&starts==4&&LCD_GetDmaErrors()==0&&!LCD_IsDmaFallback());
    for(i=0;i<24;i++)assert(output[i]==LCD_Gray565Lut[image[i]]);
    assert(!memcmp(saved,image,24));
    reset_log();
    LCD_DisplayGray8Lines(0,0,6,4,image,left,right,middle,0xFFE0,0x07E0,0xF800,0);
    assert(count==24&&starts==4&&output[1]==0xFFE0&&output[4]==0x07E0);
    for(i=0;i<4;i++)assert(output[6*i+3]==0xF800);
    assert(!memcmp(saved,image,24));
    inject_error=1;fail_after_rows=2;reset_log();
    LCD_DisplayGray8Lines(0,0,6,4,image,NULL,NULL,NULL,0,0,0,0);
    assert(count==24&&starts==2&&cpu_writes==24&&windows==2);
    assert(LCD_GetDmaErrors()==1&&LCD_IsDmaFallback());
    for(i=0;i<24;i++)assert(output[i]==LCD_Gray565Lut[image[i]]);
    reset_log();
    LCD_DisplayGray8Lines(0,0,6,4,image,left,right,middle,0xFFE0,0x07E0,0xF800,0);
    assert(count==24&&starts==0&&cpu_writes==24&&output[1]==0xFFE0&&output[4]==0x07E0);
    for(i=0;i<4;i++)assert(output[6*i+3]==0xF800);
    assert(!memcmp(saved,image,24));
    puts("PASS actual LCD: 1000 frames, row DMA order/FIFO, transient FEIF before/with TC, fatal/timeout/short-TC in first/middle/last row, WHOLE-frame CPU fallback and latched recovery, raw/overlay/clipping/SPI restore");
    return 0;
}
'''
path=OUT/'lcd_dma_host.c'
gray_lines=extract('static void LCD_GrayLinesRow(')
fixture=fixture.replace('static struct { unsigned CR,M0AR,NDTR,FCR,PAR; } stream;','static struct { uintptr_t CR,M0AR,NDTR,FCR,PAR; } stream;')
binary_api=extract('void LCD_DisplayBinary8Lines(').replace('LCD_SPI->DR=pixels[col];','host_cpu_write(pixels[col]);')
gray_api=extract('void LCD_DisplayGray8Lines(').replace('LCD_SPI->DR=pixels[col];','host_cpu_write(pixels[col]);')
binary_api=binary_api.replace('DMA1_Stream5->M0AR=(uint32_t)pixels;','DMA1_Stream5->M0AR=(uintptr_t)pixels;').replace('DMA1_Stream5->PAR=(uint32_t)&LCD_SPI->DR;','DMA1_Stream5->PAR=(uintptr_t)&LCD_SPI->DR;')
gray_api=gray_api.replace('DMA1_Stream5->M0AR=(uint32_t)pixels;','DMA1_Stream5->M0AR=(uintptr_t)pixels;').replace('DMA1_Stream5->PAR=(uint32_t)&LCD_SPI->DR;','DMA1_Stream5->PAR=(uintptr_t)&LCD_SPI->DR;')
path.write_text(fixture+gray_lut+'\n'+extract('static void LCD_EdgeSpan(')+'\n'+support+binary_api+'\n'+gray_lines+'\n'+gray_api+'\n'+checks,encoding='utf-8')
exe=OUT/'lcd_dma_host.exe'
gcc=shutil.which('gcc');assert gcc
subprocess.run([gcc,'-std=c99','-O2','-Wall','-Wextra','-Werror',str(path),'-o',str(exe)],check=True)
result=subprocess.run([str(exe)],check=True,capture_output=True,text=True)
(OUT/'lcd_dma_host.log').write_text(result.stdout,encoding='utf-8')
print(result.stdout.strip())
