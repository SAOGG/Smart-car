"""Run actual OV7670 code through the shared host fixture, including 50 FPS timing.

Usage: python -X utf8 scripts/test_camera_fps50.py [project-root]
The selected project's real C functions/header are extracted every time.  This
checks register programming, error paths and stream/snapshot regressions.  It
does not prove 50 FPS, image quality, clock accuracy or hardware DMA timing.
"""
from pathlib import Path
import re
import subprocess
import sys

root = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else Path(__file__).resolve().parent.parent
out = root / 'agent/camera_fps50_20260915/rows_config'
out.mkdir(parents=True, exist_ok=True)
fixture = root / 'agent/camera_fps_20260915/test_camera_fps.py'


def remap_drive_paths(text):
    """Drive/ 已按外设分层（cam / system / lcd / motor ...）。

    2026-09-15 那批 host fixture 里写死的是老布局 Drive/Source|Include/<文件> 路径，
    这里按文件名映射到 Lib/<层次>/ 下的新位置；映射不到就原样返回，让它自然报错而不是悄悄跳过。
    """
    index = {p.name: p.relative_to(root).as_posix()
             for p in (root / 'Lib').rglob('*') if p.is_file()}

    def sub(match):
        return index.get(match.group(1), match.group(0))

    return re.sub(r'Drive/(?:Source|Include)/([\w.\-]+)', sub, text)


# Reuse the SCCB/DCMI fixture and all previous stream/full-view/snapshot tests.
# Execute only its C-construction section, before file writes or compilation.
shared = [remap_drive_paths(s) for s in
          fixture.read_text(encoding='utf-8').split("generated=here/'camera_fps_host.c'", 1)]
assert len(shared) == 2, 'Shared fixture construction boundary changed'
namespace = {'__file__': str(fixture)}
saved_argv = sys.argv
try:
    sys.argv = [str(fixture), str(root)]
    exec(compile(shared[0], str(fixture), 'exec'), namespace)
finally:
    sys.argv = saved_argv
c = namespace['c']
function = namespace['function']

# Enforce the active-clock reset sequence, including warm reinitialization.
c = c.replace('static unsigned now_ms, xclk_at, reset_at;',
              'static unsigned now_ms, xclk_at, reset_at, wake_at;')
c = c.replace('assert(xclk && now_ms - xclk_at >= 10); rst = 1;',
              'assert(xclk && !pwdn && now_ms - xclk_at >= CAM_XCLK_SETTLE_MS);\n'
              '    assert(now_ms - wake_at >= CAM_POWER_UP_MS); rst = 1;')
c = c.replace('static void pwdn_low(void) { assert(xclk && rst); pwdn = 0; }',
              'static void pwdn_low(void) {\n'
              '    assert(xclk && !rst && now_ms - xclk_at >= CAM_XCLK_SETTLE_MS);\n'
              '    pwdn = 0; wake_at = now_ms;\n}')
c = c.replace('static status_enum clock_xclk_init(void) {',
              'static void clock_xclk_stop(void) {\n'
              '    assert(!mock_stream_active && !rst && pwdn); xclk = 0;\n}\n'
              'static status_enum clock_xclk_init(void) {')

# Add deterministic failures at each SCCB boundary, without copying the mocks.
c = c.replace('static int scenario,',
              'static int sccb_reads, sccb_write_attempts, fail_read_at=-1, fail_write_at=-1;\n'
              'static int mock_format_resets_timing;\nstatic int scenario,', 1)
c = c.replace('static status_enum SCCB_ReadReg(uint8 addr, uint8 reg, uint8 *value) {',
              'static status_enum SCCB_ReadReg(uint8 addr, uint8 reg, uint8 *value) {\n'
              '    if (++sccb_reads == fail_read_at) return STATUS_ERROR;', 1)
c = c.replace('static status_enum SCCB_WriteReg(uint8 addr, uint8 reg, uint8 value) {\n    assert(!mock_stream_active);',
              'static status_enum SCCB_WriteReg(uint8 addr, uint8 reg, uint8 value) {\n'
              '    assert(!mock_stream_active);\n'
              '    if (++sccb_write_attempts == fail_write_at) return STATUS_ERROR;', 1)
c = c.replace('static void setup(int s) {',
              'static void setup(int s) {\n'
              '    sccb_reads=sccb_write_attempts=0; fail_read_at=fail_write_at=-1;\n'
              '    mock_format_resets_timing=1;', 1)
c = c.replace('        registers[reg] = value;',
              '        registers[reg] = value;\n'
              '        if(reg==0x12 && mock_format_resets_timing) {\n'
              '            registers[0x11]=registers[0x92]=registers[0x93]=0;\n'
              '            registers[0x2d]=registers[0x2e]=0;\n'
              '        }', 1)

new_init = r'''
static void assert_profile(uint8 profile);
static uint16 exposure_rows(void);
#if !CAM_AUTO_EXPOSURE
static void assert_default_exposure(uint8 profile);
#endif
static void assert_5000_exposure(uint8 profile);
static void test_init_and_setters(void) {
    int cases[]={1,2,3,4};
    cam_error_enum errors[]={CAM_ERR_NO_ACK,CAM_ERR_ID_READ,CAM_ERR_ID_READ,CAM_ERR_ID_MISMATCH};
    unsigned i; uint8 before[256];
    for(i=0;i<4;i++) {
        setup(cases[i]); assert(CAM_Init()==STATUS_ERROR);
        assert(cam_error==errors[i] && !cam_init_flag);
        assert(writes==0 && resets==0 && dcmi_accesses==0);
        printf("PASS init scenario %d -> ERR%d without config writes\n",cases[i],errors[i]);
    }
    setup(0);assert(CAM_Init()==STATUS_OK);
    assert(cam_sensor_id==0x7673 && cam_error==0 && cam_init_flag);
    assert(writes>30 && resets==1 && !reset_pending && !dcmi_accesses);
    assert(cam_width==160 && cam_height==120 && CAM_SENSOR_WIDTH==160 && CAM_SENSOR_HEIGHT==120);
    assert(CAM_WIDTH==CAM_SENSOR_WIDTH && CAM_HEIGHT==CAM_SENSOR_HEIGHT);
    assert_qqvga_table(ov7670_init_reg);assert_qqvga_table(ov7670_size_reg);assert_qqvga_registers();
    assert(ov7670_init_reg[0][0]==OV7670_REG_CLKRC);
    assert(ov7670_init_reg[0][1]==(OV7670_FPS_DEF==20?OV7670_CLKRC_DIV_3:OV7670_CLKRC_DIV_2));
    assert(registers[0x3d]==0xc0 && registers[0x41]==0x38);
#if CAM_AUTO_EXPOSURE
    assert((registers[0x13]&0xdf)==0xc7);
#else
    assert((registers[0x13]&0xdf)==0xc2);
    assert_default_exposure(CAM_DEFAULT_FRAMERATE);
    assert(registers[0x00]==CAM_MANUAL_GAIN && (registers[0x03]&0xc0)==0);
    puts("PASS configured exposure survives init: AEC/AGC disabled, complete AEC rows and configured gain applied");
#endif
    assert(registers[0x55]==0 && registers[0x56]==0x40 && registers[0x42]==0);
    assert_profile(CAM_DEFAULT_FRAMERATE);
    assert(CAM_CAPTURE_BPP==2 && DCMI_BYTES_PER_PIXEL==2 && CAM_CAPTURE_BUFFER_SIZE==38400);
    assert(OV7670_FORMAT_YUV==0 && OV7670_FORMAT_RGB==1);
#if CAM_OUTPUT_FORMAT == CAM_FORMAT_GRAY8
    assert(OV7670_FORMAT_DEF==OV7670_FORMAT_YUV);
    assert(CAM_BPP==1 && CAM_BUFFER_SIZE==19200 && CAM_Y_BYTE_OFFSET==0);
    assert(registers[0x12]==0 && registers[0x40]==0xc0 && registers[0x3a]==4);
    assert(registers[0x4f]==0x80 && registers[0x50]==0x80 && registers[0x54]==0x80);
#else
    assert(OV7670_FORMAT_DEF==OV7670_FORMAT_RGB);
    assert(CAM_BPP==2 && CAM_BUFFER_SIZE==38400);
    assert(registers[0x12]==4 && registers[0x40]==0xd0 && registers[0x3a]==0x0c);
    assert(registers[0x4f]==0xb3 && registers[0x50]==0xb3 && registers[0x54]==0xe4);
#endif
    puts("PASS real default profile survives final size setup; full-view format, matrix and buffers preserved");
    memcpy(before,registers,sizeof(before));
    assert(CAM_SetImageParameter(OV7670_BRIGHTNESS,4)==STATUS_OK && registers[0x55]==0x40);
    for(i=0;i<256;i++) if(i!=0x55) assert(registers[i]==before[i]);
    registers[0x12]=0x10;registers[0x3e]=0x19;registers[0x72]=0x11;registers[0x73]=0xf1;
    assert(CAM_SetImageSize(100,100)==STATUS_OK && !dcmi_accesses);
    assert_qqvga_registers();assert(cam_width==100 && cam_height==100);
    assert(CAM_SetImageSize(101,100)==STATUS_PARAM);
    assert(CAM_SetImageSize(0,100)==STATUS_PARAM);
    assert(CAM_SetImageSize(100,0)==STATUS_PARAM);
    assert(CAM_SetImageSize(162,100)==STATUS_PARAM);
    puts("PASS brightness isolation and deferred ROI/invalid-size regression");
}
'''
c = c.replace(function('test_init_and_setters', c), new_init, 1)
old_live_clock = 'registers[OV7670_REG_CLKRC]==1 && registers[OV7670_REG_DBLV]==0x8a'
assert old_live_clock in c
c = c.replace(old_live_clock,
              'registers[OV7670_REG_CLKRC]==(CAM_DEFAULT_FRAMERATE==CAM_FPS_EXPERIMENT_50?0:CAM_DEFAULT_FRAMERATE==CAM_FPS_MID?3:CAM_DEFAULT_FRAMERATE==CAM_FPS_20?2:1) && registers[OV7670_REG_DBLV]==0x8a')

new_tests = r'''
static uint16 exposure_rows(void) {
    return (uint16)(((uint16)(registers[0x07]&0x3f)<<10) |
                    ((uint16)registers[0x10]<<2) | (registers[0x04]&3));
}
#if !CAM_AUTO_EXPOSURE
static void assert_default_exposure(uint8 profile) {
#if defined(CAM_AEC_CEILING)
    static const uint32 usec[]={9931,19861,39723,4965,14896};
    assert(CAM_AEC_CEILING==0x26);
    assert(exposure_rows()==152 && ov7670_get_exposure_time()==usec[profile]);
#elif defined(OV7670_EXP_TIME_DEF) && OV7670_EXP_TIME_DEF==2500U
    static const uint16 rows[]={38,19,10,77,26};
    static const uint32 usec[]={2483,2483,2613,2515,2548};
    assert(exposure_rows()==rows[profile] && ov7670_get_exposure_time()==usec[profile]);
#elif defined(OV7670_EXP_TIME_DEF)
    assert(OV7670_EXP_TIME_DEF==5000U);
    assert_5000_exposure(profile);
#else
    static const uint32 clocks[]={24,12,6,48,16};
    uint16 limit=profile==CAM_FPS_EXPERIMENT_50?610:508;
    uint16 expected=OV7670_EXP_LINES_DEF>limit?limit:OV7670_EXP_LINES_DEF;
    assert(exposure_rows()==expected && ov7670_get_exposure_lines()==expected);
    assert(ov7670_get_exposure_time()==((uint32)expected*1568U+clocks[profile]/2U)/clocks[profile]);
#endif
}
#endif
static void assert_5000_exposure(uint8 profile) {
    static const uint16 rows[]={77,38,19,153,51};
    static const uint32 usec[]={5031,4965,4965,4998,4998};
    assert(exposure_rows()==rows[profile]);
    assert(ov7670_get_exposure_time()==usec[profile]);
}
static void test_manual_exposure_preserved(void) {
#if !CAM_AUTO_EXPOSURE
    static const uint8 modes[]={CAM_FPS_EXPERIMENT_50,CAM_FPS_HIGH,CAM_FPS_EXPERIMENT_50};
    unsigned i;
    setup(0);assert(CAM_Init()==STATUS_OK);
    for(i=0;i<sizeof(modes);i++) {
        assert(CAM_SetFrameRate(modes[i])==STATUS_OK);
        assert(CAM_SetImageSize(100,100)==STATUS_OK);
        assert((registers[0x13]&5)==0);
        assert_default_exposure(modes[i]);
        assert(registers[0x00]==CAM_MANUAL_GAIN && (registers[0x03]&0xc0)==0);
    }
    puts("PASS 50/30/50 and resize preserve configured exposure semantics without enabling AEC/AGC");
#endif
}
static void assert_profile(uint8 profile) {
    static const uint8 div[]={1,3,7,0,2};
    static const uint8 bd50[]={153,77,38,0,102};
    static const uint8 bd60[]={127,64,32,0,85};
    assert(profile<=CAM_FPS_20);
    assert(cam_frame_rate==profile);
    assert(registers[0x6b]==0x8a && (registers[0x11]&0x7f)==div[profile]);
    assert((registers[0x3b]&0xe0)==0);
    assert(registers[0x93]==0 && registers[0x92]==(profile==CAM_FPS_EXPERIMENT_50?102:0));
    assert(registers[0x2e]==0 && registers[0x2d]==0);
    if(profile==CAM_FPS_EXPERIMENT_50) assert((registers[0x13]&0x20)==0);
    else {
        assert((registers[0x13]&0x20)!=0);
        assert(registers[0x9d]==bd50[profile] && registers[0x9e]==bd60[profile]);
    }
}
static int timing_register(unsigned reg) {
    return reg==0x11 || reg==0x3b || reg==0x13 || reg==0x93 || reg==0x92 ||
           reg==0x2e || reg==0x2d || reg==0x9d || reg==0x9e ||
           reg==0x07 || reg==0x10 || reg==0x04;
}
static void test_fps50_profiles(void) {
    static const uint8 sequence[]={CAM_FPS_EXPERIMENT_50,CAM_FPS_HIGH,CAM_FPS_20,CAM_FPS_MID,CAM_FPS_LOW,CAM_FPS_EXPERIMENT_50,CAM_FPS_HIGH};
    uint8 before[256];unsigned i,j;int before_writes,before_reads;
    assert(CAM_FPS_HIGH==0 && CAM_FPS_MID==1 && CAM_FPS_LOW==2 && CAM_FPS_EXPERIMENT_50==3 && CAM_FPS_20==4);
    setup(0);assert(CAM_Init()==STATUS_OK);
    for(i=0;i<sizeof(sequence);i++) {
        registers[0x11]=0xff;registers[0x3b]=0xff;registers[0x13]=(uint8)(i&1?0x5a:0xa5);
        registers[0x92]=registers[0x93]=registers[0x2d]=registers[0x2e]=0xff;
        registers[0x9d]=registers[0x9e]=0xff;
        memcpy(before,registers,sizeof(before));
        assert(CAM_SetFrameRate(sequence[i])==STATUS_OK);assert_profile(sequence[i]);
        assert((registers[0x11]&0x80)==0x80 && registers[0x3b]==0x1f);
        assert((registers[0x13]&0xdf)==(before[0x13]&0xdf));
        assert((registers[0x07]&0xc0)==(before[0x07]&0xc0));
        assert((registers[0x04]&0xfc)==(before[0x04]&0xfc));
        for(j=0;j<256;j++) if(!timing_register(j)) assert(registers[j]==before[j]);
    }
    puts("PASS 50/30/15/7.5 profiles clear stale DM/ADV, night/bypass and restore standard banding values");
    puts("PASS repeated 50-to-30 rollback preserves unrelated COM8/COM11/CLKRC bits and all other registers");
    memcpy(before,registers,sizeof(before));before_writes=writes;before_reads=sccb_reads;
    assert(CAM_SetFrameRate(5)==STATUS_PARAM && CAM_SetFrameRate(255)==STATUS_PARAM);
    assert(writes==before_writes && sccb_reads==before_reads && !memcmp(before,registers,sizeof(before)));
    puts("PASS invalid profile 5/255 rejected before SCCB IO");
}
static void test_fps50_sccb_failures(void) {
    uint8 profiles[]={CAM_FPS_EXPERIMENT_50,CAM_FPS_HIGH,CAM_FPS_20,CAM_FPS_MID,CAM_FPS_LOW};
    unsigned p;int n,reads_per_call,writes_per_call;uint8 before[256],previous_profile;
    for(p=0;p<sizeof(profiles);p++) {
        setup(0);assert(CAM_Init()==STATUS_OK);sccb_reads=sccb_write_attempts=0;
        assert(CAM_SetFrameRate(profiles[p])==STATUS_OK);
        reads_per_call=sccb_reads;writes_per_call=sccb_write_attempts;
        assert(reads_per_call>0 && writes_per_call>=9);
        for(n=1;n<=reads_per_call;n++) {
            setup(0);assert(CAM_Init()==STATUS_OK);memcpy(before,registers,sizeof(before));
            previous_profile=cam_frame_rate;
            sccb_reads=sccb_write_attempts=0;fail_read_at=n;
            assert(CAM_SetFrameRate(profiles[p])==STATUS_ERROR);
            assert(sccb_reads==n);
            if(n<=3) assert(sccb_write_attempts==0 && !memcmp(before,registers,sizeof(before)));
            else assert(sccb_write_attempts==9);
            assert(cam_frame_rate==previous_profile);
            assert(cam_init_flag==(n<=3));
            if(n>3) assert(cam_error==CAM_ERR_EXPOSURE && ov7670_get_exposure_time()==0);
        }
        for(n=1;n<=writes_per_call;n++) {
            setup(0);assert(CAM_Init()==STATUS_OK);sccb_reads=sccb_write_attempts=0;fail_write_at=n;
            previous_profile=cam_frame_rate;
            assert(CAM_SetFrameRate(profiles[p])==STATUS_ERROR);
            assert(sccb_write_attempts==n);
            assert(cam_frame_rate==previous_profile);
            assert(!cam_init_flag && ov7670_get_exposure_time()==0);
            assert(cam_error==(n<=9?CAM_ERR_FRAMERATE:CAM_ERR_EXPOSURE));
        }
        printf("PASS profile %u: all %d read and %d write failure boundaries return errors\n",profiles[p],reads_per_call,writes_per_call);
    }
    /* Locate final timing writes dynamically; verify initialization rejects every failure. */
    setup(0);assert(CAM_Init()==STATUS_OK);
    {
        int total_writes=sccb_write_attempts;
        int exposure_writes=CAM_AUTO_EXPOSURE?0:3;
        for(n=total_writes-exposure_writes-8;n<=total_writes;n++) {
            setup(0);fail_write_at=n;
            assert(CAM_Init()==STATUS_ERROR && !cam_init_flag);
            assert(cam_error==(n<=total_writes-exposure_writes?CAM_ERR_FRAMERATE:CAM_ERR_EXPOSURE));
            assert(sccb_write_attempts==n);
        }
    }
    puts("PASS every final timing/exposure write failure rejects init with its correct error code");
}
static void test_fps50_resize_reapplies_profile(void) {
    unsigned i;int resize_writes;uint8 profiles[]={CAM_FPS_EXPERIMENT_50,CAM_FPS_HIGH,CAM_FPS_20};
    for(i=0;i<sizeof(profiles);i++) {
        setup(0);assert(CAM_Init()==STATUS_OK);
        assert(CAM_SetFrameRate(profiles[i])==STATUS_OK);
        assert(mock_format_resets_timing);
        sccb_write_attempts=0;
        assert(CAM_SetImageSize(100,100)==STATUS_OK);assert_profile(profiles[i]);
        resize_writes=sccb_write_attempts;
        assert(cam_width==100 && cam_height==100 && cam_offset_x==30 && cam_offset_y==10);
        assert(CAM_SetImageSize(160,120)==STATUS_OK);assert_profile(profiles[i]);
        sccb_write_attempts=0;fail_write_at=resize_writes;
        assert(CAM_SetImageSize(100,100)==STATUS_ERROR);
        assert(cam_width==160 && cam_height==120 && cam_offset_x==0 && cam_offset_y==0);
        assert(cam_frame_rate==profiles[i]);
    }
    puts("PASS simulated COM7 timing reset: resize restores 50/30 profile before committing crop dimensions");
    puts("PASS failed timing restore during resize keeps previous dimensions and successful profile selection");
}
static void manual_50(void) {
    setup(0);assert(ov7670_init()==0);
    assert(CAM_SetAutoExposure(0)==STATUS_OK);
    assert(ov7670_set_fps(50)==0);
}
static void test_seekfree_configuration_api(void) {
    static const uint16 fps[]={50,30,20,15,50};
    static const uint8 profiles[]={CAM_FPS_EXPERIMENT_50,CAM_FPS_HIGH,CAM_FPS_20,CAM_FPS_MID,CAM_FPS_EXPERIMENT_50};
    uint8 before[256];unsigned i,j;int before_writes,before_reads;
    setup(0);memcpy(before,registers,sizeof(before));
    assert(ov7670_get_exposure_time()==0 && ov7670_get_exposure_lines()==0);
    assert(ov7670_set_exposure_time(5000)==1 && ov7670_set_exposure_lines(153)==1 && ov7670_set_fps(50)==1);
    assert(!writes && !sccb_reads && !memcmp(before,registers,sizeof(before)));
    setup(1);assert(ov7670_init()==1 && !cam_init_flag);
    puts("PASS lowercase API returns 0/1 and rejects setters/getter before successful init");
    manual_50();
    registers[0x07]=0xc0;registers[0x04]=0xfc;
    memcpy(before,registers,sizeof(before));
    assert(ov7670_set_exposure_time(5000)==0);assert_5000_exposure(CAM_FPS_EXPERIMENT_50);
    assert(registers[0x10]==0x26 && (registers[0x04]&3)==1);
    assert((registers[0x07]&0xc0)==0xc0 && (registers[0x04]&0xfc)==0xfc);
    for(j=0;j<256;j++) if(j!=0x07 && j!=0x10 && j!=0x04) assert(registers[j]==before[j]);
    puts("PASS 5000us uses all AEC fields: 153 rows/4998us; unrelated register bits remain intact");
    for(i=0;i<sizeof(fps)/sizeof(fps[0]);i++) {
        assert(ov7670_set_fps(fps[i])==0);assert_profile(profiles[i]);
        assert_5000_exposure(profiles[i]);
    }
    puts("PASS nominal FPS API selects 50/30/15/50 and retains requested microseconds across row-time changes");
    memcpy(before,registers,sizeof(before));before_writes=writes;before_reads=sccb_reads;
    assert(ov7670_set_exposure_time(0)==1);
    assert(ov7670_set_fps(0)==1 && ov7670_set_fps(7)==1 && ov7670_set_fps(40)==1 && ov7670_set_fps(65535)==1);
    assert(writes==before_writes && sccb_reads==before_reads && !memcmp(before,registers,sizeof(before)));
    assert(ov7670_get_exposure_time()==4998);
    puts("PASS zero exposure and unsupported nominal FPS reject without touching sensor/configuration");
    assert(ov7670_set_exposure_time(1)==0);
    assert(exposure_rows()==1 && ov7670_get_exposure_time()==33);
    assert(ov7670_set_exposure_time(0xffffffffU)==0);
    assert(exposure_rows()==610 && ov7670_get_exposure_time()==19927);
    assert(ov7670_set_exposure_time(40000)==0);
    assert(exposure_rows()==610 && ov7670_get_exposure_time()==19927);
    assert(ov7670_set_fps(30)==0);
    assert(exposure_rows()==508 && ov7670_get_exposure_time()==33189);
    assert(ov7670_set_fps(15)==0);
    assert(exposure_rows()==306 && ov7670_get_exposure_time()==39984);
    assert(ov7670_set_fps(50)==0);
    assert(exposure_rows()==610 && ov7670_get_exposure_time()==19927);
    puts("PASS 1us rounds to one row, UINT32_MAX cannot overflow, frame-minus-two clamp retains original request");
    assert(CAM_SetAutoExposure(1)==STATUS_OK && ov7670_get_exposure_time()==0);
    memcpy(before,registers,sizeof(before));before_writes=writes;
    assert(ov7670_set_exposure_time(5000)==1);
    assert(writes==before_writes && !memcmp(before,registers,sizeof(before)));
    assert(ov7670_set_fps(30)==0);assert_profile(CAM_FPS_HIGH);
    assert((registers[0x13]&5)==5 && ov7670_get_exposure_time()==0);
    puts("PASS automatic AEC rejects manual us writes, reports unknown exposure, and still allows FPS changes");
    assert(CAM_SetAutoExposure(0)==STATUS_OK);
    assert(ov7670_set_exposure_time(5000)==0);
    assert(CAM_SetExposure(0x27)==STATUS_OK && exposure_rows()==156);
    assert(CAM_SetFrameRate(CAM_FPS_EXPERIMENT_50)==STATUS_OK && exposure_rows()==156);
    puts("PASS legacy AECH byte setter keeps raw row semantics when changing legacy frame-rate profiles");
}
static void test_exposure_rows_api(void) {
    static const uint16 fps[]={50,30,20,15,50};
    static const uint32 us[]={9800,19600,29400,39200,9800};
    uint8 before[256];unsigned i,j;int before_writes,before_reads;
    manual_50();
    registers[0x07]=0xff;registers[0x04]=0xfc;
    memcpy(before,registers,sizeof(before));
    assert(ov7670_set_exposure_lines(607)==0);
    assert(exposure_rows()==607 && ov7670_get_exposure_lines()==607);
    assert(registers[0x07]==0xc0 && registers[0x10]==0x97 && registers[0x04]==0xff);
    for(j=0;j<256;j++) if(j!=0x07 && j!=0x10 && j!=0x04) assert(registers[j]==before[j]);
    puts("PASS row API writes complete AEC fields while preserving unrelated register bits");
    memcpy(before,registers,sizeof(before));before_writes=writes;before_reads=sccb_reads;
    assert(ov7670_set_exposure_lines(0)==1);
    assert(writes==before_writes && sccb_reads==before_reads && !memcmp(before,registers,sizeof(before)));
    assert(ov7670_get_exposure_lines()==607);
    assert(ov7670_set_exposure_lines(1)==0);
    assert(exposure_rows()==1 && ov7670_get_exposure_lines()==1 && ov7670_get_exposure_time()==33);
    assert(ov7670_set_exposure_lines(65535)==0);
    assert(exposure_rows()==610 && ov7670_get_exposure_lines()==610 && ov7670_get_exposure_time()==19927);
    assert(ov7670_set_fps(30)==0);
    assert(exposure_rows()==508 && ov7670_get_exposure_lines()==508 && ov7670_get_exposure_time()==33189);
    assert(ov7670_set_fps(15)==0);
    assert(exposure_rows()==508 && ov7670_get_exposure_lines()==508 && ov7670_get_exposure_time()==66379);
    assert(CAM_SetImageSize(100,100)==STATUS_OK && exposure_rows()==508);
    assert(ov7670_set_fps(50)==0);
    assert(exposure_rows()==610 && ov7670_get_exposure_lines()==610);
    assert(CAM_SetImageSize(160,120)==STATUS_OK && exposure_rows()==610);
    puts("PASS row 0/1/65535 boundaries and 610/508/610 frame-limit recovery survive FPS changes and resize");
    assert(ov7670_set_exposure_lines(300)==0);
    for(i=0;i<sizeof(fps)/sizeof(fps[0]);i++) {
        assert(ov7670_set_fps(fps[i])==0);
        assert(exposure_rows()==300 && ov7670_get_exposure_lines()==300 && ov7670_get_exposure_time()==us[i]);
    }
    puts("PASS row mode retains 300 rows while nominal 50/30/15/50 changes physical exposure duration");
    assert(ov7670_set_exposure_time(5000)==0 && ov7670_get_exposure_lines()==153);
    assert(ov7670_set_fps(30)==0 && ov7670_get_exposure_lines()==77);
    assert(ov7670_set_exposure_lines(300)==0);
    assert(ov7670_set_fps(50)==0 && ov7670_get_exposure_lines()==300);
    assert(CAM_SetExposure(0x27)==STATUS_OK && ov7670_get_exposure_lines()==156);
    assert(ov7670_set_fps(30)==0 && exposure_rows()==156);
    assert(ov7670_set_fps(50)==0 && exposure_rows()==156);
    puts("PASS row/us setters replace previous mode and legacy AECH setter clears both pending requests");
    assert(ov7670_set_exposure_lines(300)==0);
    assert(CAM_SetAutoExposure(1)==STATUS_OK);
    assert(ov7670_get_exposure_lines()==0 && ov7670_get_exposure_time()==0);
    memcpy(before,registers,sizeof(before));before_writes=writes;
    assert(ov7670_set_exposure_lines(153)==1);
    assert(writes==before_writes && !memcmp(before,registers,sizeof(before)));
    assert(ov7670_set_fps(30)==0 && ov7670_get_exposure_lines()==0);
    assert(CAM_SetAutoExposure(0)==STATUS_OK);
    assert(ov7670_set_fps(50)==0 && ov7670_get_exposure_lines()==0);
    assert(ov7670_set_exposure_lines(153)==0 && ov7670_get_exposure_lines()==153);
    puts("PASS automatic mode rejects manual rows and discards old requests until explicit manual configuration");
}
static void test_exposure_rows_sccb_failures(void) {
    int n,kind,reads_per_call,writes_per_call;uint8 before[256];uint32 before_us;
    manual_50();assert(ov7670_set_exposure_time(5000)==0);
    sccb_reads=sccb_write_attempts=0;
    assert(ov7670_set_exposure_lines(300)==0);
    reads_per_call=sccb_reads;writes_per_call=sccb_write_attempts;
    assert(reads_per_call>=3 && writes_per_call==3);
    for(kind=0;kind<2;kind++) for(n=1;n<=(kind? writes_per_call:reads_per_call);n++) {
        manual_50();assert(ov7670_set_exposure_time(5000)==0);
        memcpy(before,registers,sizeof(before));before_us=ov7670_get_exposure_time();
        sccb_reads=sccb_write_attempts=0;
        if(kind) fail_write_at=n; else fail_read_at=n;
        assert(ov7670_set_exposure_lines(300)==1);
        if(kind) assert(sccb_write_attempts==n);
        else assert(sccb_reads==n && sccb_write_attempts==0 && !memcmp(before,registers,sizeof(before)));
        assert(ov7670_get_exposure_time()==before_us && ov7670_get_exposure_lines()==153);
        fail_read_at=fail_write_at=-1;
        assert(ov7670_set_fps(30)==0 && exposure_rows()==77);
    }
    puts("PASS row setter SCCB failures keep last successful metadata and previous microsecond request mode");
    for(kind=0;kind<2;kind++) for(n=1;n<=(kind? writes_per_call:reads_per_call);n++) {
        manual_50();assert(ov7670_set_exposure_lines(300)==0);
        sccb_reads=sccb_write_attempts=0;
        if(kind) fail_write_at=n; else fail_read_at=n;
        assert(ov7670_set_exposure_time(5000)==1);
        assert(ov7670_get_exposure_lines()==300 && ov7670_get_exposure_time()==9800);
        fail_read_at=fail_write_at=-1;
        assert(ov7670_set_fps(30)==0 && exposure_rows()==300);
    }
    puts("PASS failed microsecond setter preserves preceding row request across the next FPS change");
}
static void test_exposure_api_sccb_failures(void) {
    int n,reads_per_call,writes_per_call;uint8 before[256];uint32 before_us;
    manual_50();assert(ov7670_set_exposure_time(5000)==0);
    sccb_reads=sccb_write_attempts=0;
    assert(ov7670_set_exposure_time(10000)==0);
    reads_per_call=sccb_reads;writes_per_call=sccb_write_attempts;
    assert(reads_per_call>=3 && writes_per_call==3);
    for(n=1;n<=reads_per_call;n++) {
        manual_50();assert(ov7670_set_exposure_time(5000)==0);
        memcpy(before,registers,sizeof(before));before_us=ov7670_get_exposure_time();
        sccb_reads=sccb_write_attempts=0;fail_read_at=n;
        assert(ov7670_set_exposure_time(10000)==1);
        assert(sccb_reads==n && sccb_write_attempts==0 && !memcmp(before,registers,sizeof(before)));
        assert(ov7670_get_exposure_time()==before_us);
    }
    for(n=1;n<=writes_per_call;n++) {
        manual_50();assert(ov7670_set_exposure_time(5000)==0);before_us=ov7670_get_exposure_time();
        sccb_reads=sccb_write_attempts=0;fail_write_at=n;
        assert(ov7670_set_exposure_time(10000)==1 && sccb_write_attempts==n);
        assert(ov7670_get_exposure_time()==before_us);
    }
    puts("PASS every exposure SCCB failure stops immediately and leaves last successful exposure metadata unchanged");
}
static void test_partial_fps_failure_requires_init(void) {
    uint8 untouched[256], buffer[CAM_BUFFER_SIZE];
    int n,kind,mode,before_writes,before_reads;unsigned before_starts;
    for(mode=0;mode<2;mode++) for(kind=0;kind<2;kind++) for(n=1;n<=3;n++) {
        manual_50();
        if(mode) assert(ov7670_set_exposure_lines(300)==0);
        else assert(ov7670_set_exposure_time(5000)==0);
        sccb_reads=sccb_write_attempts=0;
        if(kind==0) fail_read_at=3+n;
        else fail_write_at=9+n;
        assert(ov7670_set_fps(30)==1);
        assert(registers[0x11]==1 && cam_frame_rate==CAM_FPS_EXPERIMENT_50);
        assert(!cam_init_flag && cam_error==CAM_ERR_EXPOSURE && ov7670_get_exposure_time()==0 && ov7670_get_exposure_lines()==0);
        memcpy(untouched,registers,sizeof(untouched));
        before_writes=writes;before_reads=sccb_reads;before_starts=starts;
        assert(ov7670_set_exposure_time(10000)==1 && ov7670_set_exposure_lines(300)==1 && ov7670_set_fps(50)==1);
        assert(writes==before_writes && sccb_reads==before_reads);
        assert(!memcmp(untouched,registers,sizeof(untouched)));
        memset(buffer,0xa5,sizeof(buffer));
        assert(CAM_CaptureFrame(buffer,sizeof(buffer),500)==STATUS_ERROR);
        assert_fill(buffer,sizeof(buffer),0xa5);
        assert(starts==before_starts && !mock_stream_active && !dma_inits && !captures);
        fail_read_at=fail_write_at=-1;
        assert(CAM_SetFrameRate(CAM_FPS_HIGH)==STATUS_OK);
        assert(!cam_init_flag && ov7670_get_exposure_time()==0 && ov7670_get_exposure_lines()==0);
        assert(ov7670_set_exposure_time(10000)==1 && ov7670_set_exposure_lines(300)==1 && ov7670_set_fps(50)==1);
        assert(ov7670_init()==0 && cam_init_flag);
        assert(ov7670_set_fps(50)==0);
#if CAM_ENABLE_STREAM
        good(1,0,0);
#endif
        assert(CAM_CaptureFrame(buffer,sizeof(buffer),500)==STATUS_OK);
        assert(CAM_SetFrameRate(CAM_FPS_HIGH)==STATUS_OK);
    }
    puts("PASS all 50-to-30 row/us exposure failures invalidate metadata, reject setters/capture, and require full init recovery");
}
static void test_partial_resize_failure_requires_init(void) {
    uint8 untouched[256], buffer[CAM_BUFFER_SIZE];
    int kind,mode,before_writes,before_reads;unsigned before_starts;
    for(mode=0;mode<2;mode++) for(kind=0;kind<2;kind++) {
        manual_50();
        if(mode) assert(ov7670_set_exposure_lines(300)==0);
        else assert(ov7670_set_exposure_time(5000)==0);
        assert(ov7670_set_fps(30)==0 && registers[0x11]==1);
        assert(mock_format_resets_timing);
        sccb_reads=sccb_write_attempts=0;
        if(kind==0) fail_write_at=2; /* COM7 succeeds and resets timing before next table write fails. */
        else fail_read_at=1; /* Whole size table succeeds, then timing restoration cannot read CLKRC. */
        assert(CAM_SetImageSize(100,100)==STATUS_ERROR);
        assert(registers[0x11]==0 && cam_frame_rate==CAM_FPS_HIGH);
        assert(!cam_init_flag && cam_error==CAM_ERR_SET_SIZE && ov7670_get_exposure_time()==0 && ov7670_get_exposure_lines()==0);
        assert(cam_width==160 && cam_height==120 && cam_offset_x==0 && cam_offset_y==0);
        if(kind==0) assert(sccb_write_attempts==2 && !sccb_reads);
        else assert(sccb_write_attempts>10 && sccb_reads==1);
        memcpy(untouched,registers,sizeof(untouched));
        before_writes=writes;before_reads=sccb_reads;before_starts=starts;
        assert(ov7670_set_exposure_time(10000)==1 && ov7670_set_exposure_lines(300)==1 && ov7670_set_fps(50)==1);
        assert(writes==before_writes && sccb_reads==before_reads);
        assert(!memcmp(untouched,registers,sizeof(untouched)));
        memset(buffer,0xa5,sizeof(buffer));
        assert(CAM_CaptureFrame(buffer,sizeof(buffer),500)==STATUS_ERROR);
        assert_fill(buffer,sizeof(buffer),0xa5);
        assert(starts==before_starts && !mock_stream_active && !dma_inits && !captures);
        fail_read_at=fail_write_at=-1;
        assert(ov7670_init()==0 && cam_init_flag);
#if CAM_ENABLE_STREAM
        good(1,0,0);
#endif
        assert(CAM_CaptureFrame(buffer,sizeof(buffer),500)==STATUS_OK);
        assert(CAM_SetFrameRate(CAM_FPS_HIGH)==STATUS_OK);
    }
    puts("PASS resize failure after COM7 timing reset invalidates stale metadata and blocks setters/capture until init");
}
#if CAM_ENABLE_STREAM
static void test_exposure_api_live_ownership(void) {
    uint8 before[256];int before_writes;unsigned before_stops;
    manual_50();first_frame();
    before_stops=stops;before_writes=writes;memcpy(before,registers,sizeof(before));
    assert(ov7670_set_exposure_time(0)==1);
    assert(stops==before_stops && writes==before_writes && !memcmp(before,registers,sizeof(before)));
    stop_status=STATUS_TIMEOUT;
    assert(ov7670_set_exposure_time(10000)==1);
    assert(writes==before_writes && !memcmp(before,registers,sizeof(before)));
    assert(stops==before_stops+1 && cam_stream_started && mock_stream_active);
    stop_status=STATUS_OK;
    assert(ov7670_set_exposure_time(10000)==0);
    assert(!cam_stream_started && !mock_stream_active && exposure_rows()==306);
    good(1,0,1);assert(CAM_CaptureFrame(output,CAM_BUFFER_SIZE,500)==STATUS_OK);
    assert(starts==2);assert_stream_frame(output,1);
    puts("PASS live exposure rejects invalid input, keeps DMA ownership on stop failure, and restarts after successful update");
    before_stops=stops;before_writes=writes;memcpy(before,registers,sizeof(before));
    assert(ov7670_set_exposure_lines(0)==1);
    assert(stops==before_stops && writes==before_writes && !memcmp(before,registers,sizeof(before)));
    stop_status=STATUS_TIMEOUT;
    assert(ov7670_set_exposure_lines(300)==1);
    assert(writes==before_writes && !memcmp(before,registers,sizeof(before)));
    assert(stops==before_stops+1 && cam_stream_started && mock_stream_active);
    assert(ov7670_get_exposure_lines()==306);
    stop_status=STATUS_OK;
    assert(ov7670_set_exposure_lines(300)==0);
    assert(!cam_stream_started && !mock_stream_active && exposure_rows()==300);
    good(1,0,0);assert(CAM_CaptureFrame(output,CAM_BUFFER_SIZE,500)==STATUS_OK);
    assert(starts==3);assert_stream_frame(output,1);
    puts("PASS live row API keeps DMA ownership and previous metadata on stop failure, then restarts after success");
}
static void test_fps50_live_switch(void) {
    uint8 before[256];int before_writes,before_reads;unsigned before_stops;
    fresh();first_frame();
    assert(CAM_SetFrameRate(CAM_FPS_EXPERIMENT_50)==STATUS_OK);assert_profile(CAM_FPS_EXPERIMENT_50);
    assert(stops==1 && !cam_stream_started && !mock_stream_active);
    good(1,0,1);assert(CAM_CaptureFrame(output,CAM_BUFFER_SIZE,500)==STATUS_OK);
    assert(starts==2);assert_stream_frame(output,1);
    assert(CAM_SetFrameRate(CAM_FPS_HIGH)==STATUS_OK);assert_profile(CAM_FPS_HIGH);
    assert(stops==2 && !cam_stream_started && !mock_stream_active);
    good(1,0,0);assert(CAM_CaptureFrame(output,CAM_BUFFER_SIZE,500)==STATUS_OK);
    assert(starts==3);assert_stream_frame(output,1);
    puts("PASS live 50/30 changes stop before SCCB writes; next full-view Gray8 capture restarts");
    memcpy(before,registers,sizeof(before));before_writes=writes;before_reads=sccb_reads;before_stops=stops;
    assert(CAM_SetFrameRate(5)==STATUS_PARAM);
    assert(stops==before_stops && writes==before_writes && sccb_reads==before_reads);
    assert(cam_stream_started && mock_stream_active && !memcmp(before,registers,sizeof(before)));
    stop_status=STATUS_TIMEOUT;
    assert(CAM_SetFrameRate(CAM_FPS_EXPERIMENT_50)==STATUS_TIMEOUT);
    assert(stops==before_stops+1 && writes==before_writes && sccb_reads==before_reads);
    assert(cam_stream_started && mock_stream_active && stream_bytes==38400);
    assert(!memcmp(before,registers,sizeof(before)));
    puts("PASS invalid live profile and failed stream stop preserve registers and DMA ownership");
}
#endif
'''
marker = 'int main(void) {'
assert c.count(marker) == 1
c = c.replace(marker, new_tests + '\n' + marker, 1)
c = c.replace('    test_init_and_setters();',
              '    test_init_and_setters();test_manual_exposure_preserved();test_fps50_profiles();test_fps50_sccb_failures();test_fps50_resize_reapplies_profile();\n'
              '    test_seekfree_configuration_api();test_exposure_rows_api();test_exposure_rows_sccb_failures();test_exposure_api_sccb_failures();test_partial_fps_failure_requires_init();test_partial_resize_failure_requires_init();\n'
              '#if CAM_ENABLE_STREAM\n    test_fps50_live_switch();test_exposure_api_live_ownership();\n#endif', 1)
generated = out / 'camera_fps50_host.c'
generated.write_text(c, encoding='utf-8')
configs = [
    ('gray8_stream_30_default', []),
    ('gray8_stream_50_fps_def', ['-DOV7670_FPS_DEF=50']),
    ('gray8_stream_20_fps_def', ['-DOV7670_FPS_DEF=20']),
    ('gray8_stream_50_auto_override', ['-DOV7670_AUTO_EXP_DEF=1']),
    ('gray8_stream_30_fps_def', ['-DOV7670_FPS_DEF=30']),
    ('gray8_stream_15_fps_def', ['-DOV7670_FPS_DEF=15']),
    ('gray8_stream_custom_exp_gain', ['-DOV7670_EXP_TIME_DEF=2500', '-DOV7670_GAIN_DEF=0x10']),
    ('gray8_stream_legacy_us_default', ['-DOV7670_EXP_TIME_DEF=5000']),
    ('gray8_stream_rows_min', ['-DOV7670_EXP_LINES_DEF=1']),
    ('gray8_stream_rows_max', ['-DOV7670_EXP_LINES_DEF=65535']),
    ('gray8_stream_legacy_aech', ['-DCAM_AEC_CEILING=0x26', '-DOV7670_EXP_TIME_DEF=2500', '-DOV7670_EXP_LINES_DEF=1']),
    ('gray8_stream_30_override', ['-DCAM_DEFAULT_FRAMERATE=CAM_FPS_HIGH']),
    ('gray8_snapshot_50_default', ['-DCAM_ENABLE_STREAM=0']),
    ('rgb565_snapshot_50_default', ['-DCAM_OUTPUT_FORMAT=1']),
    ('gray8_stream_yuv_format_def', ['-DOV7670_FORMAT_DEF=OV7670_FORMAT_YUV']),
    ('rgb565_snapshot_rgb_format_def', ['-DOV7670_FORMAT_DEF=OV7670_FORMAT_RGB']),
    ('rgb565_snapshot_format_compatible', ['-DOV7670_FORMAT_DEF=OV7670_FORMAT_RGB', '-DCAM_OUTPUT_FORMAT=CAM_FORMAT_RGB565']),
]
for label, flags in configs:
    binary = out / f'{label}.exe'
    print(f'=== {label}: real conditional header and source functions ===', flush=True)
    subprocess.run([r'C:\mingw64\bin\gcc.exe', '-std=c99', '-Wall', '-Wextra', '-Werror',
                    *flags, str(generated), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
invalid_configs = [
    (['-DOV7670_FPS_DEF=40'], 'OV7670_FPS_DEF supports only 15, 20, 30 or 50 FPS'),
    (['-DOV7670_EXP_TIME_DEF=0'], 'OV7670_EXP_TIME_DEF must be a positive 32-bit microsecond value'),
    (['-DOV7670_AUTO_EXP_DEF=2'], 'OV7670_AUTO_EXP_DEF must be 0 or 1'),
    (['-DOV7670_GAIN_DEF=256'], 'OV7670_GAIN_DEF must be a GAIN register code from 0 to 255'),
    (['-DOV7670_EXP_LINES_DEF=0'], 'OV7670_EXP_LINES_DEF'),
    (['-DOV7670_EXP_LINES_DEF=65536'], 'OV7670_EXP_LINES_DEF'),
    (['-DOV7670_EXP_LINES_DEF=-1'], 'OV7670_EXP_LINES_DEF'),
    (['-DOV7670_FORMAT_DEF=2'], 'OV7670_FORMAT_DEF'),
    (['-DCAM_OUTPUT_FORMAT=2'], 'format'),
    (['-DOV7670_FORMAT_DEF=OV7670_FORMAT_RGB', '-DCAM_OUTPUT_FORMAT=CAM_FORMAT_GRAY8'], 'CAM_OUTPUT_FORMAT conflicts with OV7670_FORMAT_DEF'),
    (['-DOV7670_FORMAT_DEF=OV7670_FORMAT_YUV', '-DCAM_OUTPUT_FORMAT=CAM_FORMAT_RGB565'], 'CAM_OUTPUT_FORMAT conflicts with OV7670_FORMAT_DEF'),
]
for flags, expected_error in invalid_configs:
    result = subprocess.run([r'C:\mingw64\bin\gcc.exe', '-std=c99', '-fsyntax-only',
                             *flags, str(generated)], capture_output=True, text=True,
                            encoding='utf-8', errors='replace')
    assert result.returncode != 0 and expected_error in result.stderr, result.stderr
    print(f'PASS invalid configuration {" ".join(flags)} rejected with its specific compile-time diagnostic', flush=True)
print('Sources:', root / 'Lib/cam/Source/ov7670.c')
print('Scope: host register/error/ownership/full-view regression only; 50 FPS performance requires board measurement.')
