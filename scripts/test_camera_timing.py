"""Check Q packet parsing and the production C packet field mapping on the host."""
from pathlib import Path
import re
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
import zlib

import read_camera_timing as timing

ROOT = Path(__file__).resolve().parents[1]


def packet(values=None, **changes):
    values = list(values if values is not None else [1] + [0] * 20)
    payload = {21: timing.PAYLOAD, 22: timing.PAYLOAD_V2, 23: timing.PAYLOAD_V3}[len(values)].pack(*values)
    fields = dict(magic=b'CAM1', kind=ord('Q'), seq=0, width=0, height=0,
                  size=len(payload), dropped=0, crc=zlib.crc32(payload))
    fields.update(changes)
    return timing.HEADER.pack(*fields.values()) + payload


class TimingTests(unittest.TestCase):
    def test_fragmentation_and_noise(self):
        data = packet()
        for split in range(len(data)):
            buf = bytearray(b'noise' + data[:split])
            self.assertIsNone(timing.extract_timing(buf))
            buf.extend(data[split:])
            result = timing.extract_timing(buf)
            self.assertEqual(result['version'], 1)
            self.assertIsNone(result['failure_conditions'])
            self.assertIsNone(result['last_capture_ms'])
            self.assertEqual(buf, b'')

    def test_errors_flags_and_durations(self):
        values = [1] + [0] * 20
        values[5:13] = [7, 1, 4, 7, (1 << 11) | (1 << 9) | (1 << 8) | (1 << 6), 123, 1, 0]
        values[13:21] = [168000, 16800000, 1680000, 3360000, 300, 168000000, 60, 84000]
        result = timing.extract_timing(bytearray(packet(values)))
        self.assertEqual(result['last_failure_reasons'], ['capture_timeout', 'hardware_error', 'stop_failure'])
        self.assertTrue(all(v for k, v in result['failure_conditions'].items() if k != 'remaining_words'))
        self.assertEqual(result['failure_conditions']['remaining_words'], 123)
        self.assertEqual(result['last_capture_ms'], 1)
        self.assertEqual(result['last_display_ms'], 10)
        self.assertEqual(result['last_processing_ms'], 0.5)
        self.assertEqual(result['sensor_target_fps'], 60)
        self.assertNotIn('measured_fps', result)

    def test_bad_header_crc_and_unknown_schema(self):
        bad = bytearray(packet()); bad[-1] ^= 1
        for data in (packet(kind=ord('S')), packet(seq=2), packet(size=85), bytes(bad)):
            result = timing.extract_timing(bytearray(data + packet()))
            self.assertEqual(result['version'], 1)
        with self.assertRaises(ValueError):
            timing.extract_timing(bytearray(packet([2] + [0] * 20)))

    def test_serial_request_once(self):
        class Connection:
            in_waiting = 106
            def __init__(self, *args, **kwargs): self.writes = []
            def __enter__(self): return self
            def __exit__(self, *args): pass
            def reset_input_buffer(self): pass
            def write(self, data): self.writes.append(data); return len(data)
            def read(self, size): return packet()
        connection = Connection()
        with patch.object(timing.serial, 'Serial', return_value=connection):
            result = timing.read_timing('MOCK', 1)
        self.assertEqual(connection.writes, [b'Q'])
        self.assertEqual(result['port'], 'MOCK')

    def test_v2_tail_fault_and_fragmentation(self):
        values = [2] + [0] * 21
        values[5:13] = [8, 0x4022, 5, 17, 3072, 0, 33772544, 37]
        values[21] = 14
        data = packet(values)
        for split in range(len(data)):
            buf = bytearray(b'noise' + data[:split])
            self.assertIsNone(timing.extract_timing(buf))
            buf.extend(data[split:])
            result = timing.extract_timing(buf)
            self.assertEqual(result['frame_errors'], 14)
            self.assertEqual(result['last_failure_reasons'], ['frame_tail_error'])
            self.assertFalse(result['failure_conditions']['dcmi_capture_enabled'])
            self.assertTrue(result['failure_conditions']['dma_tc'])
        self.assertIsNone(timing.extract_timing(bytearray(packet()))['frame_errors'])

    def test_v3_capture_rate_is_separate(self):
        values = [3] + [0] * 22
        values[17], values[22] = 15, 60
        data = packet(values)
        for split in range(len(data)):
            buf = bytearray(data[:split])
            self.assertIsNone(timing.extract_timing(buf))
            buf.extend(data[split:])
            result = timing.extract_timing(buf)
            self.assertEqual(result['displayed_frames'], 15)
            self.assertEqual(result['captured_frames'], 60)

    def test_short_frame_scene(self):
        values = [2] + [0] * 21
        values[5:13] = [16, 16418, 1, 17, 0, 7617, 33772545, 13]
        values[21] = 5
        result = timing.extract_timing(bytearray(packet(values)))
        self.assertEqual(result['last_failure_reasons'], ['short_frame'])
        self.assertFalse(result['failure_conditions']['dcmi_capture_enabled'])
        self.assertFalse(result['failure_conditions']['dcmi_fifo_not_empty'])
        self.assertFalse(result['failure_conditions']['dma_tc'])
        self.assertEqual(result['failure_conditions']['remaining_words'], 7617)

    def test_production_main_payload_mapping(self):
        source = (ROOT / 'MY/main.c').read_text(encoding='gbk')
        fn = re.search(r'static void Main_UartSendTiming\(void\)\s*\{.*?\n\}', source, re.S).group()
        header = (ROOT / 'Lib/cam/Include/dcmi.h').read_text(encoding='gbk')
        struct_text = re.search(r'typedef struct\s*\{[^}]*\}\s*dcmi_snapshot_diagnostics;', header, re.S).group()
        names = timing.FIELDS[1:15]
        setup = '\n'.join(f'    out->{name} = {number}U;' for number, name in enumerate(names, 1))
        setup += '\n    out->frame_errors = 21U;'
        c = '''#include <stdint.h>
#include <assert.h>
#include <stdio.h>
typedef uint32_t uint32; typedef uint8_t uint8;
''' + struct_text + '''
static const uint32 main_last_display_cycles=15,main_max_display_cycles=16;
static const uint32 main_displayed_frames=17,SystemCoreClock=168000000;
static const uint32 main_last_processing_cycles=20,main_captured_frames=22;
#define OV5640_FPS_DEF 60
static void Camera_DcmiSnapshotGetDiagnostics(dcmi_snapshot_diagnostics *out) {
''' + setup + '''
}
static int Main_UartSendPacket(char kind, unsigned seq, unsigned w, unsigned h, const uint8 *p, uint32 n) {
    assert(kind=='Q' && seq==0 && w==0 && h==0 && n==92);
    const uint32 *words=(const uint32 *)p;
    for(unsigned i=0;i<23;i++) printf("%u\\n",words[i]);
    return 1;
}
''' + fn + '\nint main(void) { Main_UartSendTiming(); return 0; }\n'
        compiler = shutil.which('gcc')
        self.assertIsNotNone(compiler, 'GCC required')
        with tempfile.TemporaryDirectory(prefix='camera_timing_') as tmp:
            path = Path(tmp) / 'q.c'; exe = Path(tmp) / 'q.exe'
            path.write_text(c, encoding='utf-8')
            subprocess.run([compiler, '-std=c99', '-Wall', '-Wextra', '-Werror', str(path), '-o', str(exe)], check=True)
            result = subprocess.run([str(exe)], check=True, capture_output=True, text=True)
        words = [int(s) for s in result.stdout.split()]
        self.assertEqual(words, [3] + list(range(1, 18)) + [168000000, 60, 20, 21, 22])
        self.assertEqual(timing.extract_timing(bytearray(packet(words)))['last_dma_ndtr'], 10)


if __name__ == '__main__':
    unittest.main()
