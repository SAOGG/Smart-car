"""Check real binary row filtering and real LCD SPI pixels, including clipping."""
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'agent/track_otsu_20261007/host'
OUT.mkdir(parents=True, exist_ok=True)
GCC = shutil.which('gcc')
assert GCC
lcd = (ROOT / 'Lib/lcd/Source/lcd_spi_154.c').read_text(encoding='gbk')

def extract(signature):
    start = lcd.index(signature)
    end = lcd.index('{', start) + 1
    depth = 1
    while depth:
        depth += (lcd[end] == '{') - (lcd[end] == '}')
        end += 1
    return lcd[start:end]

fixture = r'''
#include <assert.h>
#include <stdio.h>
#define LCD_Width 8
#define LCD_Height 6
#define SPI_I2S_FLAG_BSY 2
#define SPI_I2S_FLAG_TXE 1
#define SPI_CR1_SPE 4
#define SPI_CR1_DFF 8
#define RESET 0
#define LCD_CS_L ((void)0)
#define LCD_CS_H ((void)0)
static struct { unsigned SR,CR1,DR; } spi={1,4,0};
#define LCD_SPI (&spi)
static uint16_t output[100];
static unsigned count;
static void LCD_SetAddress(unsigned x,unsigned y,unsigned x2,unsigned y2)
{ assert(x<=x2 && x2<LCD_Width && y<=y2 && y2<LCD_Height); }
'''
checks = r'''
int main(void) {
    uint8_t image[24],saved[24],row[8],filtered[10];
    unsigned i,mask,threshold,seed=12345,n;
    int16_t left[4]={1,2,-1,2},right[4]={4,4,-1,4};
    for(mask=0;mask<256;mask++) {
        for(i=0;i<8;i++) row[i]=(mask & (1U<<i)) ? 200:100;
        memset(filtered,222,sizeof(filtered));
        threshold_row(row,8,100,filtered+1);
        assert(filtered[0]==222 && filtered[9]==222);
        for(i=0;i<8;i++) {
            unsigned expected;
#if TRACK_BINARY_FILTER_PIXELS == 3
            expected=(row[i ? i-1:0]>100)+(row[i]>100)+(row[i<7 ? i+1:7]>100)>=2;
#else
            expected=row[i]>100;
#endif
            assert(filtered[i+1]==expected);
        }
    }
    for(n=0;n<1000;n++) {
        threshold=n%256;
        for(i=0;i<24;i++) { seed=seed*1664525U+1013904223U;image[i]=(uint8_t)(seed>>24); }
        memcpy(saved,image,sizeof(image));count=0;
        LCD_DisplayBinary8Edges(0,0,6,4,image,NULL,NULL,0xF800,0x07E0,0,
                                threshold,TRACK_BINARY_FILTER_PIXELS);
        assert(count==24);
        for(i=0;i<4;i++) {
            unsigned x;threshold_row(image+6*i,6,threshold,filtered);
            for(x=0;x<6;x++) assert(output[6*i+x]==(filtered[x] ? 0xFFFF:0));
        }
        assert(!memcmp(saved,image,sizeof(image)));
        count=0;
        LCD_DisplayBinary8Edges(6,4,6,4,image,NULL,NULL,1,2,0,
                                threshold,TRACK_BINARY_FILTER_PIXELS);
        assert(count==4);
        for(i=0;i<2;i++) {
            unsigned x;threshold_row(image+6*i,6,threshold,filtered);
            for(x=0;x<2;x++) assert(output[2*i+x]==(filtered[x] ? 0xFFFF:0));
        }
    }
    /* Explicit equality threshold and clipped neighbor outside the LCD window. */
    for(i=0;i<24;i++)image[i]=100;
    count=0;LCD_DisplayBinary8Edges(0,0,6,4,image,NULL,NULL,1,2,0,100,TRACK_BINARY_FILTER_PIXELS);
    for(i=0;i<24;i++)assert(output[i]==0);
    image[0]=0;image[1]=200;image[2]=200;
    count=0;LCD_DisplayBinary8Edges(6,4,6,1,image,NULL,NULL,1,2,0,100,TRACK_BINARY_FILTER_PIXELS);
    assert(count==2 && output[0]==0 && output[1]==0xFFFF);
    count=0;LCD_DisplayBinary8Edges(0,0,6,4,image,left,right,0xF800,0x07E0,0,100,TRACK_BINARY_FILTER_PIXELS);
    assert(count==24 && output[1]==0xF800 && output[4]==0x07E0);
    assert(output[20]==0xF800 && output[22]==0x07E0);
    count=0;LCD_DisplayBinary8Edges(0,0,6,4,NULL,left,right,1,2,1,100,TRACK_BINARY_FILTER_PIXELS);
    assert(count==0 && spi.CR1==SPI_CR1_SPE);
    puts("Binary filter/LCD: 256 patterns, 1000 frames, same threshold/filter, strict >, clipping stride, overlays, immutable gray PASS");
    return 0;
}
'''
source = (ROOT / 'Code/track_edges.c').read_text(encoding='gbk')
display = extract('void LCD_DisplayBinary8Edges(').replace('LCD_SPI->DR = pixel;', 'output[count++]=pixel;')
path = OUT / 'binary_filter_lcd_host.c'
path.write_text(source + '\n' + fixture + extract('static void LCD_EdgeSpan(') + '\n' + display + '\n' + checks, encoding='utf-8')
for pixels in (1, 3):
    exe = OUT / f'binary_filter_lcd_{pixels}.exe'
    subprocess.run([GCC,'-std=c99','-O2','-Wall','-Wextra','-Werror',f'-DTRACK_BINARY_FILTER_PIXELS={pixels}',
                    '-I',str(ROOT/'Code'),str(path),'-o',str(exe)],check=True)
    result = subprocess.run([str(exe)],check=True,capture_output=True,text=True)
    (OUT / f'binary_filter_lcd_{pixels}.log').write_text(result.stdout,encoding='utf-8')
    print(f'filter={pixels}: {result.stdout.strip()}')
