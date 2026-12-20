"""Host-test the current production manual camera_undistort.c path."""
from pathlib import Path
import re
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'agent/ov5640_finish_flag_20261029/host'


def function(source, name):
    match = re.search(r'^(?:static )?[\w\s\*]+\b' + name
                      + r'\s*\([^;]*?\)\s*\{', source, re.M)
    assert match, name
    start = source.index('{', match.start())
    depth, end = 1, start + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    source = (ROOT / 'Lib/cam/Source/camera_undistort.c').read_text(encoding='gbk')
    params = (ROOT / 'Lib/cam/Include/camera_undistort_params.h').read_text(encoding='gbk')
    defines = '\n'.join(line for line in params.splitlines()
                        if line.startswith(('#define CAMERA_UNDISTORT_', '#define UNDISTORT_')))
    c = r'''
#include <assert.h>
#include <float.h>
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
#define CAMERA_UNDISTORT_MAX_WIDTH 160U
#define CAMERA_UNDISTORT_MAX_HEIGHT 120U
#define CAMERA_UNDISTORT_OUTSIDE 65535U
#define UD_MANUAL_PIXELS (CAMERA_UNDISTORT_MAX_WIDTH * CAMERA_UNDISTORT_MAX_HEIGHT)
#define CAMERA_SENSOR_OV5640 1
#define CAM_SENSOR CAMERA_SENSOR_OV5640
#define OV5640_GRAY_ROTATE_180 1
#define RCC_AHB1Periph_CCMDATARAMEN 1U
#define ENABLE 1
typedef struct {uint16_t width,height;uint32_t count;const uint16_t *indices;} GrayRemap;
typedef struct {float k1,k2,zoom,center_x_offset,center_y_offset;} RadialRemapParams;
static uint8_t ud_frame[160U*120U];
static uint16_t ud_manual_indices[160U*120U];
static GrayRemap ud_manual_map;
static uint16_t ud_map_width,ud_map_height;
static unsigned ud_map_attempted;
static uint8_t ud_active;
static unsigned clocks;
static void RCC_AHB1PeriphClockCmd(uint32_t clk,unsigned enable) {assert(clk==1U&&enable==1U);clocks++;}
''' + defines + '\n'
    for name in ('UdFinite', 'CameraUndistort_BuildRadialMap', 'UdManualGetMap',
                 'CameraUndistort_GetMap', 'UdRemap', 'CameraUndistort_Frame',
                 'CameraUndistort_IsActive'):
        c += function(source, name) + '\n'
    c += r'''
int main(void) {
 uint8_t src[160U*120U],saved[160U*120U];
 const GrayRemap *map;
 const uint8_t *result;
 unsigned i,different=0;
 for(i=0;i<sizeof src;i++)src[i]=(uint8_t)((i*29U+i/160U*7U)&255U);
 memcpy(saved,src,sizeof src);
 assert(CAMERA_UNDISTORT_MODE==CAMERA_UNDISTORT_MANUAL);
 map=CameraUndistort_GetMap(160,120);
 assert(map&&map->width==160&&map->height==120&&map->count==19200&&map->indices);
 assert(CameraUndistort_GetMap(160,120)==map);
 result=CameraUndistort_Frame(src,160,120);
 assert(result==ud_frame&&CameraUndistort_IsActive()&&clocks==1);
 assert(!memcmp(src,saved,sizeof src));
 for(i=0;i<19200;i++) {
  uint16_t index=map->indices[i];
  uint8_t expected=index<19200?saved[index]:0U;
  assert(result[i]==expected);
  different+=(result[i]!=saved[i]);
 }
 assert(different>1000);
 assert(CameraUndistort_IsActive());
 assert(CameraUndistort_Frame(src,161,120)==src&&!CameraUndistort_IsActive());
 assert(CameraUndistort_Frame(NULL,160,120)==NULL&&!CameraUndistort_IsActive());
 assert(CameraUndistort_Frame(src,160,120)==ud_frame&&CameraUndistort_IsActive());
 printf("PASS manual remap: map=%lu changed_pixels=%u source_preserved; unsupported input safely falls back\n",
        (unsigned long)map->count,different);
}
'''
    generated, binary = OUT / 'undistort_runtime.c', OUT / 'undistort_runtime.exe'
    generated.write_text(c, encoding='utf-8')
    subprocess.run([shutil.which('gcc') or 'gcc', '-std=c99', '-O2', '-Wall', '-Wextra',
                    '-Werror', str(generated), '-lm', '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)


if __name__ == '__main__':
    main()
