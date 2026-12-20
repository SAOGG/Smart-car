"""Real PD and real serial/SysTick/speed controller integration with mock hardware."""
from pathlib import Path
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'agent/pb10_key_20261007/host'
OUT.mkdir(parents=True, exist_ok=True)
GCC = shutil.which('gcc')
assert GCC

def run(name, code, sources, flags=()):
    path = OUT / (name + '.c'); exe = OUT / (name + '.exe')
    path.write_text(code, encoding='ascii')
    subprocess.run([GCC, '-std=c99', '-O2', '-Wall', '-Wextra', '-Werror', *flags,
                    '-I', str(OUT), '-I', str(ROOT / 'Code'),
                    '-I', str(ROOT / 'Lib/system/Include'), str(path),
                    *[str(ROOT / 'Code' / s) for s in sources], '-lm', '-o', str(exe)], check=True)
    result = subprocess.run([str(exe)], capture_output=True, text=True, encoding='gbk', errors='replace')
    assert result.returncode == 0, result.stdout + result.stderr
    (OUT / (name + '.log')).write_text(result.stdout, encoding='utf-8')
    print(result.stdout.strip())

run('pd_core', r'''
#include "line_follow.h"
#include "line_follow_params.h"
#include <assert.h>
#include <math.h>
#include <stdio.h>
static void near(float a,float b) { assert(fabsf(a-b)<0.002f); }
int main(void) {
    line_follow_config cfg;line_follow_controller c;line_follow_output o;
    LineFollow_DefaultConfig(&cfg);
    near(cfg.base_rpm,LINE_FOLLOW_BASE_RPM);near(cfg.kp,LINE_FOLLOW_KP);
    near(cfg.max_diff_rpm,LINE_FOLLOW_MAX_DIFF_RPM);near(cfg.max_wheel_rpm,LINE_FOLLOW_MAX_WHEEL_RPM);
    cfg.base_rpm=200;cfg.max_diff_rpm=300;cfg.max_wheel_rpm=400;cfg.turn_sign=1;
    cfg.kp=0.04f;cfg.kd=0.001f;cfg.d_filter_s=0;
    assert(LineFollow_Init(&c,&cfg));assert(LineFollow_Step(&c,2400,.04f,&o));
    near(o.derivative,0);near(o.differential_rpm,96);near(o.left_rpm,248);near(o.right_rpm,152);
    assert(LineFollow_Step(&c,2800,.04f,&o));near(o.derivative,10000);near(o.differential_rpm,122);
    assert(LineFollow_Step(&c,3000,.02f,&o));near(o.derivative,10000);near(o.differential_rpm,130);
    LineFollow_Reset(&c);assert(LineFollow_Step(&c,-2400,.033f,&o));
    near(o.derivative,0);near(o.left_rpm,152);near(o.right_rpm,248);
    assert(LineFollow_Step(&c,-9600,.033f,&o));assert(o.limited);
    near(o.differential_rpm,-300);near(o.left_rpm,50);near(o.right_rpm,350);
    assert(LineFollow_SetBase(&c,20));LineFollow_Reset(&c);assert(LineFollow_Step(&c,9000,.03f,&o));
    near(o.left_rpm,40);near(o.right_rpm,0);near((o.left_rpm+o.right_rpm)/2,20);
    assert(LineFollow_SetBase(&c,390));assert(LineFollow_Step(&c,9000,.03f,&o));
    near(o.left_rpm,400);near(o.right_rpm,380);
    assert(LineFollow_SetBase(&c,0));assert(LineFollow_Step(&c,9000,.03f,&o));near(o.left_rpm,0);near(o.right_rpm,0);
    assert(!LineFollow_SetBase(&c,401) && !LineFollow_SetBase(&c,NAN));
    assert(!LineFollow_Step(&c,NAN,.03f,&o));assert(o.left_rpm==0 && o.right_rpm==0);
    assert(!LineFollow_Step(&c,0,0,&o));
    cfg.turn_sign=-1;cfg.d_filter_s=.05f;assert(LineFollow_Init(&c,&cfg));
    assert(LineFollow_Step(&c,0,.05f,&o));assert(LineFollow_Step(&c,1000,.05f,&o));
    near(o.derivative,10000);near(o.differential_rpm,-50);
    cfg.kp=NAN;assert(!LineFollow_Init(&c,&cfg));
    puts("PASS PD: full-sum scale, signed turn, real frame dt, first/reset D=0, D filter, differential mixing, headroom limits, zero base, invalid inputs");
    return 0;
}
''', ['line_follow.c'])

headers = {
    'stm32f4xx.h': r'''
#ifndef MOCK_STM32
#define MOCK_STM32
#include <stdint.h>
typedef struct {uint32_t CYCCNT;} DWT_Type;
extern DWT_Type mock_dwt;
#define DWT (&mock_dwt)
extern uint32_t SystemCoreClock;
static inline uint32_t __get_PRIMASK(void){return 0;}
static inline void __disable_irq(void){}
static inline void __set_PRIMASK(uint32_t key){(void)key;}
static inline void __DMB(void){}
#endif
''',
    'motor.h': r'''
#ifndef MOCK_MOTOR
#define MOCK_MOTOR
typedef enum {MOTOR_1,MOTOR_2} motor_id_enum;
void Motor_Init(void);void Motor_Brake(motor_id_enum id);
void Motor_SetDuty(motor_id_enum id,int duty);int Motor_GetDuty(motor_id_enum id);
#endif
''',
    'encoder.h': r'''
#ifndef MOCK_ENCODER
#define MOCK_ENCODER
typedef enum {ENC_LEFT,ENC_RIGHT} encoder_id_enum;
void Encoder_Init(void);void Encoder_Reset(encoder_id_enum id);
int Encoder_GetSpeed(encoder_id_enum id);int Encoder_GetDelta(encoder_id_enum id);
void Encoder_UpdateSpeedMs(unsigned ms);
#endif
'''
}
for name, content in headers.items():
    (OUT / name).write_text(content, encoding='ascii')

run('pd_integration', r'''
#include "motor_test.c"
#include <assert.h>
#include <math.h>
uint32_t SystemCoreClock=168000000U;DWT_Type mock_dwt;
static int duties[2];static unsigned inits,updates;
static uint32_t errors;static int blocked;
static char output[100000];static unsigned output_len;
void Motor_Init(void){++inits;}
void Motor_Brake(motor_id_enum id){duties[id]=0;}
void Motor_SetDuty(motor_id_enum id,int duty){assert(duty>=-1000 && duty<=1000);duties[id]=duty;}
int Motor_GetDuty(motor_id_enum id){return duties[id];}
void Encoder_Init(void){}
void Encoder_Reset(encoder_id_enum id){(void)id;}
int Encoder_GetSpeed(encoder_id_enum id){(void)id;return 0;}
int Encoder_GetDelta(encoder_id_enum id){(void)id;return 0;}
void Encoder_UpdateSpeedMs(unsigned ms){assert(ms==5 || ms==20);++updates;}
uint32_t DebugUart_RxErrors(void){return errors;}
int DebugUart_Write(const char *text,uint32_t size) {
    if (blocked) { return 0; }
    assert(output_len+size<sizeof(output));memcpy(output+output_len,text,size);
    output_len+=size;output[output_len]=0;return 1;
}
static void drain(void){unsigned i;for(i=0;i<100;i++)MotorTest_Poll();}
static void send(const char *s){while(*s){assert(MotorTest_FeedByte((uint8_t)*s++));MotorTest_Poll();}}
static void ticks(unsigned n){unsigned i;for(i=0;i<n;i++){mock_dwt.CYCCNT+=168000U;MotorTest_Tick1ms();drain();}}
static void targets(float left,float right) {
    speed_ctrl_status a,b;assert(SpeedCtrl_GetStatus(SPEED_LEFT,&a) && SpeedCtrl_GetStatus(SPEED_RIGHT,&b));
    assert(a.enabled && b.enabled && fabsf(a.target_rpm-left)<.01f && fabsf(b.target_rpm-right)<.01f);
}
static void targets_error(float base,float error) {
    float limit=fminf(LINE_FOLLOW_MAX_DIFF_RPM,fminf(2*base,2*(LINE_FOLLOW_MAX_WHEEL_RPM-base)));
    float diff=fmaxf(-limit,fminf(limit,LINE_FOLLOW_TURN_SIGN*LINE_FOLLOW_KP*error));
    targets(base+diff/2,base-diff/2);
}
int main(void) {
    unsigned before,i;
    /* Default boot: no console input, delayed camera, blocked serial TX. */
    MotorTest_Init();MotorTest_SetRunAllowed(0);blocked=1;
    MotorTest_TrackFrame(4800,0);drain();ticks(20);assert(!MotorTest_IsBusy() && !inits);
    MotorTest_TrackFrame(4800,1);drain();ticks(300);assert(!MotorTest_IsBusy() && !inits);
    MotorTest_SetRunAllowed(1);drain();assert(!MotorTest_IsBusy()); /* old frame rejected */
    MotorTest_TrackFrame(4800,1);drain();assert(MotorTest_NeedsCamera() && inits==1);
    ticks(6);targets_error(LINE_FOLLOW_BASE_RPM,2400);
    for(i=0;i<100;i++) {
        MotorTest_TrackFrame(4800,1);++errors;
        ticks(30); /* sustained no-TX run; UART errors do not stop following */
    }
    targets_error(LINE_FOLLOW_BASE_RPM,2400);assert(MotorTest_NeedsCamera() && head==tail && samples==0);
    ticks(251);drain();
    if (LINE_FOLLOW_FRAME_STOP_ENABLE) {
        assert(!MotorTest_IsBusy() && !duties[0] && !duties[1]);
        MotorTest_TrackFrame(0,1);drain();assert(!MotorTest_IsBusy()); /* one launch per boot */
    } else {
        assert(MotorTest_NeedsCamera());targets_error(LINE_FOLLOW_BASE_RPM,2400);
        MotorTest_TrackFrame(0,0);ticks(20);targets_error(LINE_FOLLOW_BASE_RPM,2400); /* invalid frame holds last targets */
        MotorTest_TrackFrame(4800,1);ticks(5);targets_error(LINE_FOLLOW_BASE_RPM,2400); /* valid image recovers */
        send("stop\n");drain();assert(!MotorTest_IsBusy());
    }
    blocked=0;inits=0;
    MotorTest_Init();send("stop\n");MotorTest_TrackFrame(0,1);drain();
    assert(!MotorTest_IsBusy() && !inits); /* optional stop cancels pending auto launch */
    MotorTest_Init();drain();assert(!inits && !MotorTest_IsBusy());
    send("follow\nrun\n");assert(!MotorTest_IsBusy() && !inits && strstr(output,"follow_frame_missing"));
    MotorTest_TrackFrame(4800,1);send("run\n");assert(MotorTest_IsBusy() && MotorTest_NeedsCamera());
    ticks(6);targets_error(LINE_FOLLOW_BASE_RPM,2400);before=updates;ticks(5);targets_error(LINE_FOLLOW_BASE_RPM,2400);assert(updates==before+1);
    send("follow=100\n");MotorTest_TrackFrame(4800,1);ticks(5);targets_error(100,2400);
    send("speed=80\n");assert(follow_mode);ticks(5);targets_error(100,2400);
    send("stop\n");drain();assert(!MotorTest_IsBusy() && !duties[0] && !duties[1]);
    MotorTest_TrackFrame(200,1);send("follow=200\nrun\n");ticks(6);targets_error(200,100); /* reset D */
    MotorTest_TrackFrame(-120,1);ticks(5);assert(MotorTest_NeedsCamera()); /* fallback stays usable */
    ticks(251);drain();
    if (LINE_FOLLOW_FRAME_STOP_ENABLE) { assert(!MotorTest_IsBusy() && !duties[0] && !duties[1]); }
    else { assert(MotorTest_NeedsCamera());send("stop\n");drain(); }
    MotorTest_TrackFrame(0,1);send("run\n");ticks(6);MotorTest_TrackFrame(0,0);ticks(1);drain();
    if (LINE_FOLLOW_FRAME_STOP_ENABLE) { assert(!MotorTest_IsBusy() && !duties[0] && !duties[1]); }
    else { assert(MotorTest_NeedsCamera());targets(200,200);send("stop\n");drain(); }
    MotorTest_TrackFrame(4800,1);send("run\n");ticks(6);targets_error(200,2400);
    mock_dwt.CYCCNT+=168000U*100U;ticks(5); /* large scheduling delay */
    if (LINE_FOLLOW_TIMING_STOP_ENABLE) { assert(!MotorTest_IsBusy() && !duties[0] && !duties[1]); }
    else { assert(MotorTest_NeedsCamera());targets_error(200,2400);send("stop\n");drain(); }
    clock_ms=0xfffffff0U;MotorTest_TrackFrame(0,1);send("run\n");ticks(30);
    MotorTest_TrackFrame(0,1);ticks(30);assert(MotorTest_NeedsCamera()); /* timestamp wrap */
    send("stop\nspeed=80\nrun\n");ticks(6);targets(80,80);assert(!MotorTest_NeedsCamera());
    MotorTest_TrackFrame(10000,1);ticks(20);targets(80,80); /* bench unaffected */
    send("stop\n");drain();send("voltage 1 1\npre 0\ntime 20\nrun\n");ticks(1);
    assert(duties[0]==-79 && duties[1]==79);ticks(40);drain();assert(!MotorTest_IsBusy());
    send("follow=nan\n");
    { char invalid[40];snprintf(invalid,sizeof(invalid),"follow=%.0f\n",LINE_FOLLOW_MAX_WHEEL_RPM+1);send(invalid); }assert(strstr(output,"ERR follow"));
    puts("PASS real boot/command/tick/speed C: auto follow, no UART dependency, missing/invalid frames hold targets, valid frame recovery, timing stop switches, optional stop, PD targets, bench/voltage regression");
    return 0;
}
''', ['line_follow.c', 'speed_ctrl.c', 'ladrc.c'], ['-DLINE_FOLLOW_AUTO_START=1'])

integration = (OUT / 'pd_integration.c').read_text(encoding='ascii')
run('pd_protection_on', integration, ['line_follow.c', 'speed_ctrl.c', 'ladrc.c'],
    ['-DLINE_FOLLOW_AUTO_START=1', '-DLINE_FOLLOW_FRAME_STOP_ENABLE=1', '-DLINE_FOLLOW_TIMING_STOP_ENABLE=1'])


# Same real motor/controller code and mocks, now production boot-off + physical key.
key_test = integration.split('int main(void) {', 1)[0] + r"""
static void key_hold(unsigned n,int pressed) {
    while(n--) { MotorTest_KeyTick1ms(pressed);ticks(1); }
}
static void press(void) { key_hold(20,0);key_hold(20,1); }
int main(void) {
    assert(LINE_FOLLOW_AUTO_START==0);
    MotorTest_Init();MotorTest_SetRunAllowed(0);blocked=1;
    MotorTest_TrackFrame(4800,1);ticks(300);
    assert(!MotorTest_IsRunning() && !MotorTest_IsBusy() && !inits);
    key_hold(19,1);key_hold(20,0); /* short pulse rejected */
    assert(!auto_start_pending && !inits);
    key_hold(20,1); /* request waits for camera-ready AND a fresh frame */
    assert(auto_start_pending && !MotorTest_IsRunning());
    MotorTest_TrackFrame(4800,1);key_hold(100,1);
    assert(auto_start_pending && !inits); /* held key does not toggle */
    MotorTest_SetRunAllowed(1);MotorTest_TrackFrame(4800,1);drain();ticks(6);
    assert(MotorTest_IsRunning() && MotorTest_NeedsCamera() && inits==1);
    targets_error(LINE_FOLLOW_BASE_RPM,2400);
    for(unsigned i=0;i<20;i++) { /* running acquisition/PD, no UART dependency */
        MotorTest_TrackFrame(4800,1);key_hold(30,1);++errors;
    }
    assert(MotorTest_IsRunning());
    key_hold(19,0);key_hold(30,1); /* release bounce does not re-arm */
    assert(MotorTest_IsRunning());
    key_hold(20,0);key_hold(19,1);assert(MotorTest_IsRunning());
    key_hold(1,1);assert(!MotorTest_IsRunning() && !MotorTest_IsBusy());
    assert(!duties[0] && !duties[1]); /* stop does not wait for blocked TX */
    key_hold(200,1);assert(!auto_start_pending && !MotorTest_IsBusy());
    MotorTest_TrackFrame(0,1);press();ticks(6);targets(LINE_FOLLOW_BASE_RPM,LINE_FOLLOW_BASE_RPM);
    assert(MotorTest_IsRunning() && inits==1); /* restart resets PD and reuses HW */
    blocked=0;send("stop\n");drain();assert(!MotorTest_IsRunning());
    MotorTest_TrackFrame(4800,1);press();ticks(6);targets_error(LINE_FOLLOW_BASE_RPM,2400);
    press();assert(!MotorTest_IsRunning()); /* serial stop + physical restart */
    MotorTest_SetRunAllowed(0);press();assert(auto_start_pending);
    press();assert(!auto_start_pending && !MotorTest_IsBusy());
    MotorTest_SetRunAllowed(1);MotorTest_TrackFrame(0,1);drain();assert(!MotorTest_IsRunning());
    clock_ms=UINT32_MAX-10U;MotorTest_TrackFrame(0,1);press();ticks(6);
    assert(MotorTest_IsRunning()); /* 1ms counter wrap */
    /* A queued event survives a foreground stall; the ISR never initializes HW. */
    key_hold(20,0);
    unsigned count=key_presses;
    for(unsigned i=0;i<20;i++)MotorTest_KeyTick1ms(1);
    assert(key_presses==count+1 && MotorTest_IsRunning());
    drain();assert(!MotorTest_IsRunning() && !duties[0] && !duties[1]);
    key_handled=key_presses=UINT32_MAX;
    key_hold(20,0);MotorTest_TrackFrame(0,1);key_hold(20,1);ticks(6);
    assert(key_presses==0 && key_handled==0 && MotorTest_IsRunning()); /* event wrap */
    puts("PASS production PB10: boot off, 20ms debounce, hold/release, camera wait/cancel, no UART, stop/restart, PD keeps running, foreground event handling, wraps");
    return 0;
}
"""
run('pb10_key',key_test,['line_follow.c','speed_ctrl.c','ladrc.c'])
