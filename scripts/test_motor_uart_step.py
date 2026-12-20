"""Host tests for real command/sampling C and USART ring helpers; no hardware."""
from pathlib import Path
import os
import shutil
import subprocess

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "agent/motor_uart_step_20261003/host"
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "stm32f4xx.h").write_text(r'''
#ifndef MOCK_STM32
#define MOCK_STM32
#include <stdint.h>
typedef struct { uint32_t CYCCNT; } DWT_Type;
extern DWT_Type mock_dwt;
#define DWT (&mock_dwt)
extern uint32_t SystemCoreClock;
static inline uint32_t __get_PRIMASK(void){return 0;}
static inline void __disable_irq(void){}
static inline void __set_PRIMASK(uint32_t key){(void)key;}
static inline void __DMB(void){}
#endif
''', encoding="ascii")
(OUT / "motor.h").write_text(r'''
#ifndef MOCK_MOTOR
#define MOCK_MOTOR
typedef enum { MOTOR_1, MOTOR_2 } motor_id_enum;
void Motor_Init(void);void Motor_Brake(motor_id_enum id);
void Motor_SetDuty(motor_id_enum id,int duty);int Motor_GetDuty(motor_id_enum id);
#endif
''', encoding="ascii")
(OUT / "encoder.h").write_text(r'''
#ifndef MOCK_ENCODER
#define MOCK_ENCODER
typedef enum { ENC_LEFT, ENC_RIGHT } encoder_id_enum;
void Encoder_Init(void);void Encoder_Reset(encoder_id_enum id);
int Encoder_GetSpeed(encoder_id_enum id);int Encoder_GetDelta(encoder_id_enum id);
void Encoder_UpdateSpeedMs(unsigned ms);
#endif
''', encoding="ascii")
test = r'''
#include "motor_test.h"
#include "motor.h"
#include "encoder.h"
#include "motor_test_params.h"
#include "stm32f4xx.h"
#include <assert.h>
#include <stdio.h>
#include <string.h>
uint32_t SystemCoreClock=168000000U;DWT_Type mock_dwt;
static int duties[2],deltas[2];static unsigned counter_updates, motor_inits, encoder_inits;
static uint32_t errors;static int blocked;
static char output[100000];static unsigned output_length;
void Motor_Init(void){motor_inits++;duties[0]=duties[1]=0;}
void Motor_Brake(motor_id_enum id){duties[id]=0;}
void Motor_SetDuty(motor_id_enum id,int duty){assert(duty>=-200&&duty<=200);duties[id]=duty;}
int Motor_GetDuty(motor_id_enum id){return duties[id];}
void Encoder_Init(void){encoder_inits++;counter_updates=0;}
void Encoder_Reset(encoder_id_enum id){deltas[id]=0;}
int Encoder_GetSpeed(encoder_id_enum id){return deltas[id]*6000000/(20*280);}
int Encoder_GetDelta(encoder_id_enum id){return deltas[id];}
void Encoder_UpdateSpeedMs(unsigned ms){assert(ms==20);counter_updates++;deltas[0]=1;deltas[1]=-1;}
uint32_t DebugUart_RxErrors(void){return errors;}
int DebugUart_Write(const char *text,uint32_t size){
 if(blocked)return 0;
 assert(output_length+size<sizeof output);memcpy(output+output_length,text,size);
 output_length+=size;output[output_length]=0;return 1;
}
static void send(const char *text){while(*text){assert(MotorTest_FeedByte((uint8_t)*text++));MotorTest_Poll();}}
static void ticks(unsigned count,int pump){for(unsigned i=0;i<count;i++){mock_dwt.CYCCNT+=168000U;MotorTest_Tick1ms();if(pump)MotorTest_Poll();}}
static void drain(void){for(unsigned i=0;i<200;i++)MotorTest_Poll();}
static void clear_output(void){output_length=0;output[0]=0;}
int main(void){
 MotorTest_Init();drain();assert(!MotorTest_IsBusy()&&!duties[0]&&!duties[1]);
 assert(!motor_inits&&!encoder_inits); /* camera startup does not touch timers */
 MotorTest_SetRunAllowed(0);send("help\nstatus\nvoltage 1 1\nrun\nstop\n");
 assert(strstr(output,"camera_starting")&&!MotorTest_IsBusy());
 assert(!motor_inits&&!encoder_inits);MotorTest_SetRunAllowed(1);
 MotorTest_Init();drain(); /* reset configuration for the remaining scenarios */
 assert(strstr(output,"bus_mv=12600"));assert(!MotorTest_FeedByte('C'));
 clear_output();send("run\r\n");assert(strstr(output,"set voltage")&&!MotorTest_IsBusy());
 send("voltage 2.6 2.0\n");assert(strstr(output,"ERR voltage"));
 send("voltage nan 1\n");send("voltage 1 2 extra\n");
 clear_output();send("voltage 2.0 -2.0\r\n");assert(strstr(output,"left_mv=2000 right_mv=-2000"));
 assert(!duties[0]&&!duties[1]); /* setting never starts a motor */
 send("base 1.0 -1.0\npre 40\ntime 100\nrun\n");assert(MotorTest_IsBusy());
 assert(motor_inits==1&&encoder_inits==1);
 ticks(1,1);assert(duties[0]==MOTOR_TEST_LEFT_MOTOR_SIGN*79&&duties[1]==-79);
 ticks(20,1);assert(duties[0]==MOTOR_TEST_LEFT_MOTOR_SIGN*79&&counter_updates==1);
 ticks(20,1);assert(duties[0]==MOTOR_TEST_LEFT_MOTOR_SIGN*158&&duties[1]==-158);
 send("voltage 0 0\n");assert(strstr(output,"ERR busy"));
 assert(MotorTest_FeedByte('C')); /* no camera action during run */
 ticks(100,1);drain();assert(!MotorTest_IsBusy()&&!duties[0]&&!duties[1]);
 assert(strstr(output,"20,base,1.000,-1.000,0.995,-0.995,79,-79,10.71,-10.71,1,-1,20000"));
 assert(strstr(output,"40,step,2.000,-2.000,1.990,-1.990,158,-158"));
 assert(strstr(output,"#done reason=time samples=7"));
 clear_output();send("pre 0\ntime 100\nrun\n");ticks(1,1);assert(duties[0]==MOTOR_TEST_LEFT_MOTOR_SIGN*158);
 ticks(20,1);send("stop\n");assert(!duties[0]&&!duties[1]);drain();
 assert(strstr(output,"#done reason=stop samples=1"));
 /* Hardware clock wrap, repeated runs and baseline reset. */
 clear_output();mock_dwt.CYCCNT=0xffff0000U;send("run\n");ticks(101,1);drain();
 assert(strstr(output,"#done reason=time samples=5"));
 /* Main-loop/TX backlog must stop PWM rather than silently drop samples. */
 clear_output();send("time 5000\nrun\n");blocked=1;ticks(1301,0);
 assert(!duties[0]&&!duties[1]&&MotorTest_IsBusy());blocked=0;drain();
 assert(strstr(output,"#done reason=sample_backlog samples=63"));
 /* A missed tick is detected using actual hardware-cycle elapsed time. */
 clear_output();send("run\n");ticks(1,1);mock_dwt.CYCCNT+=168000U*100U;
 ticks(20,1);drain();assert(strstr(output,"#done reason=tick_timing")&&!duties[0]);
 clear_output();send("run\n");ticks(1,1);errors++;ticks(20,1);drain();
 assert(strstr(output,"#done reason=uart_error"));
 clear_output();send("pre 19\ntime -20\nbus 0\nvoltage 1.2345 1\n");
 assert(strstr(output,"ERR time")&&strstr(output,"ERR bus")&&strstr(output,"ERR voltage"));
 char longline[160];memset(longline,'a',sizeof longline);longline[158]='\n';longline[159]=0;
 send(longline);assert(strstr(output,"line_too_long"));
 puts("PASS actual motor test: strict console, 12.6V quantization, CRLF, baseline/step timing, signed CSV, fixed sample, repeat/wrap, stop, timeout, backlog and timing/UART errors");
}
'''
gcc = shutil.which("gcc") or "gcc"
env = {"PATH": str(Path(gcc).parent)} if shutil.which("gcc") else os.environ.copy()
source = OUT / "motor_test_host.c"
source.write_text(test, encoding="ascii")
exe = OUT / "motor_test_host.exe"
subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-O2", "-static",
                "-I", str(OUT), "-I", str(ROOT / "Code"),
                "-I", str(ROOT / "Lib/system/Include"), str(source),
                str(ROOT / "Code/motor_test.c"), "-o", str(exe)], check=True)
result = subprocess.run([str(exe)], env=env, capture_output=True, text=True, check=True)
print(result.stdout.strip())
(OUT.parent / "host_tests.log").write_text(result.stdout, encoding="utf-8")


# Exercise actual RX/TX ring functions with only the USART registers mocked.
import re
uart = (ROOT / "Lib/system/Source/debug_uart.c").read_text(encoding="gbk")
def uart_function(name):
    match = re.search(r"(?:int|void|uint32_t)\s+" + name + r"\([^)]*\)\s*\{", uart)
    start = match.start()
    brace = uart.index("{", start)
    depth, end = 1, brace + 1
    while depth:
        depth += (uart[end] == "{") - (uart[end] == "}")
        end += 1
    return uart[start:end]

prefix = uart[uart.index("#define RX_SIZE"):uart.index("void DebugUart_Init")]
code = r"""
#include <stdint.h>
#include <assert.h>
#include <stdio.h>
static void __DMB(void){}
#define USART_SR_RXNE 1U
#define USART_SR_ORE 2U
#define USART_SR_FE 4U
#define USART_SR_NE 8U
#define USART_SR_PE 16U
#define USART_SR_TXE 32U
#define USART_CR1_TXEIE 1U
#define USART_IT_TXE 1U
#define ENABLE 1
#define DISABLE 0
static struct{uint32_t SR,DR,CR1;} port;
#define USART1 (&port)
static void USART_ITConfig(void *p,unsigned it,unsigned enable){(void)p;(void)it;if(enable)port.CR1|=1;else port.CR1&=~1U;}
""" + prefix + "\n".join(uart_function(x) for x in ["DebugUart_Read", "DebugUart_Write", "DebugUart_WriteByteBlocking", "DebugUart_DiscardRx", "DebugUart_RxErrors", "USART1_IRQHandler"]) + r"""
int main(void){
 uint8_t byte;assert(!DebugUart_Read(&byte));
 assert(DebugUart_Write("abc",3)&&port.CR1==1);
 port.SR=USART_SR_TXE;
 USART1_IRQHandler();assert(port.DR=='a');USART1_IRQHandler();assert(port.DR=='b');USART1_IRQHandler();assert(port.DR=='c');
 USART1_IRQHandler();assert(!port.CR1);
 char data[2047];for(unsigned i=0;i<sizeof data;i++)data[i]=(char)(i&255);
 assert(DebugUart_Write(data,sizeof data));assert(!DebugUart_Write("x",1));
 assert(!DebugUart_WriteByteBlocking('x'));
 for(unsigned i=0;i<sizeof data;i++){USART1_IRQHandler();assert(port.DR==(unsigned char)data[i]);}
 USART1_IRQHandler();assert(!port.CR1);
 for(unsigned i=0;i<255;i++){port.SR=USART_SR_RXNE;port.DR=i;USART1_IRQHandler();}
 port.DR=99;USART1_IRQHandler();assert(DebugUart_RxErrors()==1);
 for(unsigned i=0;i<255;i++){assert(DebugUart_Read(&byte)&&byte==i);}
 assert(!DebugUart_Read(&byte));
 port.SR=USART_SR_RXNE|USART_SR_ORE;port.DR=123;USART1_IRQHandler();assert(DebugUart_RxErrors()==2);
 DebugUart_DiscardRx();assert(!DebugUart_Read(&byte));
 puts("PASS actual USART rings: ordered binary/text TX, all-or-nothing full ring, blocking timeout, RX overflow/error and discard");
}
"""
source = OUT / "uart_ring_host.c"
source.write_text(code, encoding="ascii")
exe = OUT / "uart_ring_host.exe"
subprocess.run([gcc, "-std=c99", "-Wall", "-Wextra", "-Werror", "-O2", "-static", str(source), "-o", str(exe)], check=True)
result2 = subprocess.run([str(exe)], env=env, capture_output=True, text=True, check=True)
print(result2.stdout.strip())
(OUT.parent / "host_tests.log").write_text(result.stdout + result2.stdout, encoding="utf-8")
