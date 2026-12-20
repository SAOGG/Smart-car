"""Host regression of actual OV5640 window, exposure and DVP configuration.

Uses GCC and mocked SCCB/DCMI. Electrical timing and image quality need a board.
Generated sources and executables stay under agent/ov5640_fix_20260928/.
"""
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'agent/ov5640_fix_20260928'


def function(source, name):
    match = re.search(r'^(?:static )?\w+\s+' + name + r'\s*\([^;]*?\)\s*\{', source, re.M)
    assert match, name
    start = source.index('{', match.start())
    depth = 1
    end = start + 1
    while depth:
        depth += (source[end] == '{') - (source[end] == '}')
        end += 1
    return source[match.start():end]


def main():
    source = (ROOT / 'Lib/cam/Source/ov5640.c').read_text(encoding='gbk')
    header = (ROOT / 'Lib/cam/Include/ov5640.h').read_text(encoding='gbk')
    OUT.mkdir(parents=True, exist_ok=True)
    defines = '\n'.join(line.split('//')[0] for line in header.splitlines()
                        if re.match(r'#define (?:OV5640_(?:REG_|TEST_PATTERN|DEV_ADDR|AEC_MANUAL|AGC_MANUAL|SYSTEM_)|CAM_SENSOR_(?:WIDTH|HEIGHT|SCLK|PCLK|PLL|ROOT_|EXPOSURE_|VFIFO|ISP_)|CAM_(?:WIDTH|HEIGHT|FPS_))', line))
    table = re.search(r'static const uint16 ov5640_framerate_tbl\[\]\[4\].*?\n};', source, re.S).group()
    for name in ('ov5640_init_reg', 'ov5640_yuv422_reg', 'ov5640_rgb565_reg'):
        table += '\n' + re.search(r'static const uint16 ' + name + r'\[\]\[2\].*?\n};', source, re.S).group()
    c = r'''
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
typedef uint8_t uint8; typedef uint16_t uint16;
typedef uint32_t uint32; typedef uint64_t uint64;
typedef int status_enum;
enum { STATUS_OK, STATUS_ERROR, STATUS_PARAM, STATUS_TIMEOUT };
#define CAM_ENABLE_STREAM 1
#define CAM_ERR_SET_SIZE 11
#define CAM_ERR_APPLY_CONFIG 10
#define CAM_ERR_DCMI_INIT 1
#define CAM_ERR_FRAMERATE 2
#define CAM_ERR_EXPOSURE 3
static uint8 regs[65536], cam_init_flag=1, cam_error;
static unsigned attempts, stops, fail_at, reads, fail_read_at, settles;
static uint16 write_addresses[128];
static uint8 write_values[128];
static int stop_fail;
static uint16 cam_width=160, cam_height=120, cam_offset_x, cam_offset_y;
static uint8 cam_frame_rate;
static uint32 cam_exposure_time_us;
static uint16 cam_requested_exposure_lines;
static uint16 cam_exposure_lines;
static void ov5640_config_delay(void) { settles++; }
static status_enum ov5640_stop_stream(void) {
    ++stops; return stop_fail ? STATUS_TIMEOUT : STATUS_OK;
}
static status_enum ov5640_write_reg(uint16 address, uint8 value) {
    if (++attempts == fail_at) return STATUS_ERROR;
    if(attempts<=128) {write_addresses[attempts-1]=address;write_values[attempts-1]=value;}
    regs[address]=value; return STATUS_OK;
}
static unsigned pair(unsigned address) { return regs[address]*256U+regs[address+1]; }
static status_enum SCCB_ReadReg16(uint8 device, uint16 address, uint8 *value) {
    (void)device;
    if(++reads==fail_read_at) return STATUS_ERROR;
    *value=regs[address]; return STATUS_OK;
}
''' + defines + '\n' + table + '\n'
    for name in ('ov5640_write_reg_table', 'ov5640_exposure_time_to_lines', 'ov5640_exposure_lines_to_time',
                 'ov5640_write_exposure_lines', 'ov5640_apply_exposure_lines', 'ov5640_apply_exposure_time',
                 'CAM_SetFrameRate', 'ov5640_set_fps', 'CAM_SetColorBar', 'CAM_SetImageSize'):
        c += function(source, name) + '\n'
    c += r'''
int main(void) {
    assert(ov5640_write_reg_table(ov5640_init_reg)==STATUS_OK);
    assert(regs[0x302c]==0x02);
    assert(ov5640_write_reg_table(ov5640_yuv422_reg)==STATUS_OK);
    assert(regs[0x4300]==0x30 && regs[0x501f]==0);
    assert(regs[0x460c]==0x20 && regs[0x3824]==4);
    assert((regs[0x5001]&0x20) && !(regs[0x3821]&0x20));
    assert(ov5640_write_reg_table(ov5640_rgb565_reg)==STATUS_OK);
    assert(regs[0x4300]==0x6f && regs[0x501f]==1);
    assert(regs[0x460c]==0x20 && regs[0x3824]==4);
    /* Runtime clock tree is coherent across all six sensor-rate profiles. */
    assert(CAM_SetFrameRate(CAM_FPS_HIGH)==STATUS_OK);
    assert(regs[0x3034]==0x18 && regs[0x3035]==0x11 && regs[0x3036]==0x7c);
    assert(regs[0x3037]==0x13 && regs[0x3108]==1);
    assert(pair(0x380c)==1528 && pair(0x380e)==1803 && regs[0x3503]==0);
    const unsigned expected_vts[]={1803,3607,7214,1082,2705,902};
    const double rates[]={30,15,7.5,50,20,60};
    for(unsigned profile=0;profile<=CAM_FPS_MAX;profile++) {
        attempts=reads=0; regs[0x3a00]=0x7c; regs[0x350c]=1; regs[0x350d]=5;
        regs[0x3500]=0x0f; regs[0x3501]=0xff; regs[0x3502]=0xf0;
        assert(CAM_SetFrameRate(profile)==STATUS_OK);
        unsigned limit=expected_vts[profile]-4;
        assert(pair(0x380e)==expected_vts[profile]);
        assert(pair(0x3a02)==limit && pair(0x3a14)==limit);
        assert(pair(0x3a08)==541 && pair(0x3a0a)==450);
        assert(regs[0x3a0d]==limit/450 && regs[0x3a0e]==limit/541);
        assert(regs[0x3a00]==0x78 && pair(0x350c)==0);
        assert((regs[0x3500]*65536U+regs[0x3501]*256U+regs[0x3502])==limit*16U);
        assert(regs[0x3503]==0 && regs[0x3008]==2 && cam_frame_rate==profile);
        assert(write_addresses[0]==0x3008 && write_values[0]==0x42);
        assert(write_addresses[1]==0x3503 && write_values[1]==3);
        assert(write_addresses[attempts-2]==0x3503 && write_addresses[attempts-1]==0x3008);
        double calculated=(16000000.0/3*124/2/2/2)/(1528.0*expected_vts[profile]);
        assert(calculated>rates[profile]*0.9995 && calculated<rates[profile]*1.0005);
    }
    assert(ov5640_set_fps(60)==0 && cam_frame_rate==CAM_FPS_60);
    assert(ov5640_set_fps(31)!=0);
    unsigned written=attempts, stopped=stops;
    assert(CAM_SetFrameRate(CAM_FPS_MAX+1)==STATUS_PARAM);
    assert(attempts==written && stops==stopped);
    /* A smaller request must still fit inside one physical sensor frame. */
    assert(CAM_SetImageSize(80,60)==STATUS_OK);
    assert(cam_width==80 && cam_height==60);
    assert(cam_offset_x+cam_width<=pair(0x3808));
    assert(cam_offset_y+cam_height<=pair(0x380a));
    assert(pair(0x3808)==160 && pair(0x380a)==120);
    assert(pair(0x3810)==4 && pair(0x3812)==0);
    assert(CAM_SetImageSize(160,120)==STATUS_OK);
    assert(cam_offset_x==0 && cam_offset_y==0);
    unsigned before=attempts, before_stops=stops;
    assert(CAM_SetImageSize(159,120)==STATUS_PARAM);
    assert(CAM_SetImageSize(162,120)==STATUS_PARAM);
    assert(attempts==before && stops==before_stops);
    stop_fail=1;
    assert(CAM_SetImageSize(80,60)==STATUS_TIMEOUT && attempts==before);
    stop_fail=0;
    for (unsigned fail=1; fail<=11; ++fail) {
        attempts=0; fail_at=fail; cam_init_flag=1;
        assert(CAM_SetImageSize(80,60)==STATUS_ERROR);
        assert(!cam_init_flag && cam_error==CAM_ERR_SET_SIZE);
        assert(cam_width==160 && cam_height==120);
    }
    /* Use independent double arithmetic to check Hz/us units and rounding. */
    fail_at=0;
    unsigned rounded=(unsigned)(10000.0*82666667.0/(1528.0*1000000.0)+0.5);
    assert(ov5640_exposure_time_to_lines(10000,CAM_FPS_60)==rounded);
    assert(ov5640_exposure_lines_to_time(rounded,CAM_FPS_60)==
           (unsigned)(rounded*1528.0*1000000.0/82666667.0+0.5));
    assert(ov5640_exposure_time_to_lines(1,0)==1);
    assert(ov5640_exposure_time_to_lines(1000000,CAM_FPS_60)==898);
    for(unsigned p=0;p<=CAM_FPS_MAX;p++) {
        unsigned limit=ov5640_framerate_tbl[p][3]-4U;
        unsigned us=ov5640_exposure_lines_to_time(limit,p);
        assert(ov5640_exposure_time_to_lines(us,p)==limit);
    }
    attempts=0; fail_at=0;
    assert(CAM_SetColorBar(1)==STATUS_OK && regs[0x503d]==0x80);
    fail_at=attempts+1; cam_init_flag=1;
    assert(CAM_SetColorBar(0)==STATUS_ERROR && !cam_init_flag);
    assert(cam_error==CAM_ERR_APPLY_CONFIG);
    fail_at=0;
    assert(CAM_SetColorBar(0)==STATUS_OK && regs[0x503d]==0);
    assert(CAM_SetColorBar(1)==STATUS_OK && regs[0x503d]==0x80);
    stop_fail=1; cam_init_flag=1;
    assert(CAM_SetColorBar(0)==STATUS_TIMEOUT && !cam_init_flag);
    assert(cam_error==CAM_ERR_DCMI_INIT && regs[0x503d]==0x80);
    stop_fail=0;
    /* Manual rows/us preserve intent and clamp at VTS-4; AE and AGC restore exactly. */
    for(unsigned manual=0;manual<4;manual++) {
        attempts=reads=0; regs[0x3503]=(uint8)manual; cam_requested_exposure_lines=1000;
        cam_exposure_time_us=0; fail_at=0;
        assert(CAM_SetFrameRate(CAM_FPS_60)==STATUS_OK && regs[0x3503]==manual);
        if(manual&1) assert(cam_exposure_lines==898);
    }
    regs[0x3503]=3; cam_requested_exposure_lines=0; cam_exposure_time_us=10000;
    assert(CAM_SetFrameRate(CAM_FPS_60)==STATUS_OK && cam_exposure_lines==rounded);
    cam_exposure_time_us=0;
    /* Fail each SCCB write, including exposure clamp and restoration. */
    attempts=reads=0; regs[0x3503]=0; regs[0x3501]=0xff; regs[0x3502]=0xf0;
    assert(CAM_SetFrameRate(CAM_FPS_60)==STATUS_OK);
    unsigned total_writes=attempts, total_reads=reads;
    for (unsigned fail=1; fail<=total_writes; ++fail) {
        attempts=0; fail_at=fail; cam_init_flag=1;
        regs[0x3503]=0; regs[0x3501]=0xff; regs[0x3502]=0xf0;
        unsigned old_profile=cam_frame_rate, old_settles=settles;
        assert(CAM_SetFrameRate(CAM_FPS_60)==STATUS_ERROR);
        assert(!cam_init_flag && (cam_error==CAM_ERR_FRAMERATE || cam_error==CAM_ERR_EXPOSURE));
        assert(cam_frame_rate==old_profile && settles==old_settles);
    }
    fail_at=0;
    for(unsigned fail=1;fail<=total_reads;fail++) {
        reads=0; fail_read_at=fail; cam_init_flag=1;
        regs[0x3503]=0; regs[0x3501]=0xff; regs[0x3502]=0xf0;
        assert(CAM_SetFrameRate(CAM_FPS_60)==STATUS_ERROR && !cam_init_flag);
    }
    fail_read_at=0; stop_fail=1; cam_init_flag=1; unsigned old_attempts=attempts;
    assert(CAM_SetFrameRate(CAM_FPS_60)==STATUS_TIMEOUT && !cam_init_flag);
    assert(cam_error==CAM_ERR_DCMI_INIT && attempts==old_attempts);
    puts("PASS: six sensor rates, clock/AEC/banding transaction, exposure units and limits, every failed SCCB access, crop and color-bar failure ownership");
}
'''
    generated = OUT / 'driver_host.c'
    generated.write_text(c, encoding='utf-8')
    executable = OUT / 'driver_host.exe'
    subprocess.run(['gcc', '-std=c99', '-Wall', '-Wextra', '-Werror', str(generated), '-o', str(executable)], check=True)
    subprocess.run([str(executable)], check=True)


if __name__ == '__main__':
    main()
