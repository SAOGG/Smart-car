"""Exercise the actual startup guard C code and UART status parser on the host.

Optional --recordings checks the 24 known good and 40 known bad saved frames.
No host test establishes electrical stability or the board's actual frame rate.
"""

from pathlib import Path
import argparse
import json
import shutil
import subprocess
import tempfile
import zlib

from read_camera_status import HEADER, PAYLOAD, extract_status

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'agent' / 'camera_boot_guard_20260924' / 'host_tests'


def build_guard() -> Path:
    source = (ROOT / 'MY/main.c').read_bytes().decode('gbk')
    guard = source.split('#define CAM_BOOT_WARMUP_FRAMES', 1)[1].split('static void Main_UartInit', 1)[0]
    c = r'''
#include <assert.h>
#include <stdint.h>
#include <stdio.h>
#include <string.h>
typedef uint8_t uint8;
typedef uint16_t uint16;
typedef uint32_t uint32;
#define STATUS_OK 0
#define CAM_BUFFER_SIZE 19200U
#define CAM_FRAME_TIMEOUT_MS 1000U
static uint8 camera_frame_buffer[CAM_BUFFER_SIZE];
static unsigned calls, fail_at, bad_checks;
static unsigned console_polls;
static void Main_StartupConsolePoll(void) { console_polls++; }
static int CAM_CaptureFrame(uint8 *buffer, uint32 bytes, uint32 timeout);
''' + '#define CAM_BOOT_WARMUP_FRAMES' + guard + r'''
static int CAM_CaptureFrame(uint8 *buffer, uint32 bytes, uint32 timeout)
{
    unsigned i;
    assert(bytes == CAM_BUFFER_SIZE && timeout == CAM_FRAME_TIMEOUT_MS);
    ++calls;
    if (calls == fail_at) return 1;
    for (i=0; i<bytes; i++) {
        int bad = calls <= CAM_BOOT_WARMUP_FRAMES
            || calls <= CAM_BOOT_WARMUP_FRAMES + bad_checks;
        buffer[i] = bad ? ((i % 4 < 2) ? 20 : 148) : 100;
    }
    return STATUS_OK;
}
static void reset(unsigned bad, unsigned fail)
{
    calls=0; console_polls=0; bad_checks=bad; fail_at=fail;
}
int main(int argc, char **argv)
{
    main_boot_metrics m;
    unsigned i, attempts;
    if (argc > 1) {
        for (int j=1; j<argc; j++) {
            FILE *f=fopen(argv[j], "rb"); assert(f);
            assert(fread(camera_frame_buffer,1,CAM_BUFFER_SIZE,f)==CAM_BUFFER_SIZE);
            assert(fgetc(f)==EOF); fclose(f);
            unsigned bad=Main_HasPeriodicCorruption(camera_frame_buffer,160,120,&m);
            printf("[%u,%u,%u,%u,%u,%u]\n",bad,m.samples,m.diff2,m.diff4,m.bit2,m.bit4);
        }
        return 0;
    }
    memset(camera_frame_buffer,0,sizeof(camera_frame_buffer));
    assert(!Main_HasPeriodicCorruption(camera_frame_buffer,160,120,&m));
    memset(camera_frame_buffer,255,sizeof(camera_frame_buffer));
    assert(!Main_HasPeriodicCorruption(camera_frame_buffer,160,120,&m));
    for(i=0;i<CAM_BUFFER_SIZE;i++) camera_frame_buffer[i]=(uint8)(i%160);
    assert(!Main_HasPeriodicCorruption(camera_frame_buffer,160,120,&m));
    assert(!Main_HasPeriodicCorruption(0,160,120,&m) && m.samples==0);
    assert(!Main_HasPeriodicCorruption(camera_frame_buffer,4,120,&m));
    reset(4,0);
    assert(Main_CheckCameraStartup(160,120)==CAM_BOOT_BAD_SIGNATURE);
    assert(calls==14 && main_boot_bad_votes==4 && console_polls==14);
    reset(3,0);
    assert(Main_CheckCameraStartup(160,120)==CAM_BOOT_NO_SIGNATURE);
    reset(0,0);  /* Corrupt warmup frames alone must not trigger a restart. */
    assert(Main_CheckCameraStartup(160,120)==CAM_BOOT_NO_SIGNATURE);
    reset(4,7);
    assert(Main_CheckCameraStartup(160,120)==CAM_BOOT_READ_ERROR && calls==7);
    assert(main_boot_last_metrics.samples==0);
    reset(4,13);
    assert(Main_CheckCameraStartup(160,120)==CAM_BOOT_READ_ERROR && calls==13);
    assert(main_boot_bad_votes==2);
    for(main_boot_state=1;main_boot_state<=3;main_boot_state++) {
        main_boot_restarts=0;attempts=0;
        do { attempts++; }
        while(Main_StartupNeedsRestart(main_boot_state,main_boot_restarts++));
        assert(attempts==(main_boot_state==CAM_BOOT_NO_SIGNATURE?1:4));
    }
    puts("PASS actual C: flat/ramp images, warmup, 4-frame vote, capture errors, bounded retry budget");
    return 0;
}
'''
    OUT.mkdir(parents=True, exist_ok=True)
    generated = OUT / 'boot_guard_host.c'
    binary = OUT / 'boot_guard_host.exe'
    generated.write_text(c, encoding='utf-8')
    gcc = shutil.which('gcc') or r'C:\mingw64\bin\gcc.exe'
    subprocess.run([gcc, '-std=c99', '-O2', '-Wall', '-Wextra', '-Werror',
                    str(generated), '-o', str(binary)], check=True)
    subprocess.run([str(binary)], check=True)
    return binary


def check_recordings(binary: Path) -> None:
    from PIL import Image
    sets = {
        'camera_drive_20260923/capture_30fps_drive1_bright': 0,
        'camera_regread_20260924/boot_02_good_capture': 0,
        'camera_pclk_edge_20260924/falling_clear_01_capture': 0,
        'camera_regread_20260924/boot_01_capture': 1,
        'camera_pclk_edge_20260924/falling_bad_01_capture': 1,
        'camera_powercycle_20260924/bad_boot_01': 1,
        'camera_powercycle_20260924/bad_boot_02': 1,
        'camera_powercycle_20260924/bad_boot_03': 1,
    }
    reports = []
    with tempfile.TemporaryDirectory(dir=OUT) as tmp:
        paths, expected, originals = [], [], []
        for folder, label in sets.items():
            inputs = sorted((ROOT / 'agent' / folder).glob('frame_*.pgm'))
            if len(inputs) != 8:
                raise RuntimeError(f'Expected 8 saved frames: {folder}; got {len(inputs)}')
            for inp in inputs:
                with Image.open(inp) as im:
                    assert im.mode == 'L' and im.size == (160, 120)
                    raw = Path(tmp) / f'{len(paths):02d}.gray'
                    raw.write_bytes(im.tobytes())
                paths.append(str(raw)); expected.append(label); originals.append(inp)
        result = subprocess.run([str(binary), *paths], capture_output=True, text=True, check=True)
        metrics = [json.loads(line) for line in result.stdout.splitlines()]
        assert len(metrics) == len(expected)
        for original, label, row in zip(originals, expected, metrics):
            assert row[0] == label, (original, row)
            reports.append({'path': str(original.relative_to(ROOT)), 'expected': label, 'result': row})
    (OUT / 'recordings.json').write_text(json.dumps(reports, indent=2), encoding='utf-8')
    print('PASS actual C: 24 clear frames unflagged; all 40 recorded corrupt frames flagged')


def check_protocol() -> None:
    values = (1, 1, 2, 0, 4680, 25000, 45000, 90, 160,
              100, 101, 0, 5600000, 168000000, 0, 0x4001)
    data = PAYLOAD.pack(*values)
    packet = HEADER.pack(b'CAM1', ord('S'), 0, 0, 0, len(data), 5, zlib.crc32(data)) + data
    for cut in range(len(packet)):
        buf = bytearray(b'garbage' + packet[:cut])
        assert extract_status(buf) is None
        buf.extend(packet[cut:])
        parsed = extract_status(buf)
        assert parsed and parsed['capture_fps'] == 30.0 and parsed['boot_restarts'] == 2
        assert parsed['pclk_edge'] == 'falling' and not parsed['trace_pins_enabled']
    corrupt = bytearray(packet); corrupt[-1] ^= 1
    assert extract_status(bytearray(corrupt)) is None
    assert extract_status(bytearray(corrupt + packet)) is not None
    stopped = list(values); stopped[15] = 0
    data = PAYLOAD.pack(*stopped)
    packet = HEADER.pack(b'CAM1',ord('S'),0,0,0,len(data),0,zlib.crc32(data)) + data
    parsed = extract_status(bytearray(packet))
    assert parsed['capture_fps'] is None and parsed['last_interval_fps'] == 30.0
    assert not parsed['capture_active']
    values = list(values); values[12] = 0; values[14] = values[15] = 0x20
    data = PAYLOAD.pack(*values)
    packet = HEADER.pack(b'CAM1',ord('S'),0,0,0,len(data),0,zlib.crc32(data)) + data
    parsed = extract_status(bytearray(packet))
    assert parsed['capture_fps'] is None and parsed['trace_pins_enabled'] and parsed['pclk_edge'] == 'rising'
    print('PASS UART S: every packet split, CRC rejection/resync, frame timing and polarity decoding')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--recordings', action='store_true')
    args = parser.parse_args()
    exe = build_guard()
    check_protocol()
    if args.recordings:
        check_recordings(exe)
