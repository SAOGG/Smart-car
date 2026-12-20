"""Synthetic-only tests for capture_camera_raw; never access a serial port."""

import contextlib
import io
import json
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

import serial
from PIL import Image

from capture_camera_raw import (FRAME_COUNT, HEADER, HEIGHT, MAGIC, PIXELS, WIDTH,
                                Packet, PacketParser, PairCollector, ProtocolError,
                                capture, rgb565_gray)


def wire(kind, seq, payload=b"", dropped=0):
    return HEADER.pack(MAGIC, ord(kind), seq, WIDTH, HEIGHT, len(payload), dropped,
                       zlib.crc32(payload)) + payload


def pair(seq, raw=None):
    raw = raw if raw is not None else struct.pack("<HHHH", 0x0000, 0xFFFF, 0xF800, 0x07E0) * (PIXELS // 4)
    return wire("B", seq, raw) + wire("F", seq, rgb565_gray(raw))


class FakeSerial:
    def __init__(self, chunks, disconnect=False):
        self.chunks = iter(chunks)
        self.writes = []
        self.disconnect = disconnect

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def reset_input_buffer(self):
        pass

    def write(self, value):
        self.writes.append(value)
        return len(value)

    def read(self, size):
        try:
            return next(self.chunks)
        except StopIteration:
            if self.disconnect:
                raise serial.SerialException("synthetic disconnection")
            return b""


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        self.now += 0.1
        return self.now


class RawCaptureTests(unittest.TestCase):
    def test_gray_arithmetic_matches_known_colors(self):
        raw = struct.pack("<HHHHH", 0x0000, 0xFFFF, 0xF800, 0x07E0, 0x001F)
        self.assertEqual(rgb565_gray(raw), bytes([0, 255, 77, 149, 29]))
        swapped = b"".join(raw[i:i + 2][::-1] for i in range(0, len(raw), 2))
        self.assertEqual(rgb565_gray(swapped, swapped=True), rgb565_gray(raw))

    def test_shift_never_wraps_the_last_byte(self):
        raw = b"\x00\xff\xff\x00\x00\xff"
        self.assertEqual(rgb565_gray(raw, shift=1), rgb565_gray(raw[1:5]))
        self.assertEqual(len(rgb565_gray(raw, shift=1)), 2)
        self.assertEqual(rgb565_gray(b"\xff", shift=1), b"")

    def test_fragmented_packet_and_leading_noise(self):
        parser = PacketParser()
        stream = b"Boot OK\r\n" + wire("E", 1)
        found = []
        for value in stream:
            found.extend(parser.feed(bytes([value])))
        self.assertEqual(found, [Packet("E", 1, 0, b"")])
        self.assertEqual(parser.noise_bytes, len(b"Boot OK\r\n"))

    def test_bad_crc_is_rejected_and_bytes_remain(self):
        parser = PacketParser()
        stream = bytearray(wire("B", 1, bytes(PIXELS * 2)))
        stream[-1] ^= 1
        with self.assertRaisesRegex(ProtocolError, "CRC"):
            list(parser.feed(stream))
        self.assertEqual(parser.crc_errors, 1)
        self.assertEqual(bytes(parser.buffer), bytes(stream))

    def test_invalid_header_and_sequence(self):
        for stream in (wire("E", 0), wire("E", 5), wire("Q", 1), wire("B", 1, b"short")):
            with self.subTest(stream=stream[:10]), self.assertRaises(ProtocolError):
                list(PacketParser().feed(stream))

    def test_pair_order_and_duplicate_checks(self):
        with tempfile.TemporaryDirectory(prefix="synthetic_camera_raw_") as folder:
            collector = PairCollector(Path(folder))
            with self.assertRaises(ProtocolError):
                collector.accept(Packet("F", 1, 0, bytes(PIXELS)))
            with self.assertRaises(ProtocolError):
                collector.accept(Packet("E", 2, 0, b""))
            raw = Packet("B", 1, 0, bytes(PIXELS * 2))
            collector.accept(raw)
            with self.assertRaises(ProtocolError):
                collector.accept(raw)
            with self.assertRaises(ProtocolError):
                collector.accept(Packet("E", 1, 0, b""))
            collector.accept(Packet("F", 1, 0, b"\x01" + bytes(PIXELS - 1)))
            self.assertEqual(collector.frames["01"]["gray_vs_raw_le"]["mismatch_pixels"], 1)
            with Image.open(Path(folder) / "raw_shift1_gray_01.png") as image:
                self.assertEqual(image.tobytes()[-1], 0)
            self.assertEqual(collector.frames["01"]["shift1_valid_pixels"], PIXELS - 1)

    def run_capture(self, chunks, *, disconnect=False):
        tmp = tempfile.TemporaryDirectory(prefix="synthetic_camera_raw_")
        self.addCleanup(tmp.cleanup)
        out = Path(tmp.name)
        conn = FakeSerial(chunks, disconnect=disconnect)
        def factory(*args, **kwargs):
            return conn
        with contextlib.redirect_stdout(io.StringIO()):
            status = capture("SYNTHETIC_ONLY", out, timeout=3,
                             serial_factory=factory, clock=FakeClock(),
                             data_origin="synthetic_test")
        report = json.loads((out / "report.json").read_text(encoding="utf-8"))
        self.assertEqual(report["data_origin"], "synthetic_test")
        self.assertEqual(conn.writes, [b"U"])
        return status, out, report

    def test_four_pairs_complete_and_saved(self):
        status, out, report = self.run_capture([pair(seq) for seq in range(1, FRAME_COUNT + 1)])
        self.assertEqual(status, 0)
        self.assertTrue(report["capture_complete"])
        self.assertEqual(report["missing_sequences"], [])
        self.assertEqual(report["packets_received"], 8)
        self.assertEqual(report["conversion_mismatch_sequences"], [])
        self.assertEqual(len(list(out.glob("raw_*.rgb565"))), 4)
        self.assertTrue((out / "overview.png").exists())

    def test_error_result_counts_as_sequence_but_not_successful_capture(self):
        status, _, report = self.run_capture([pair(1), wire("E", 2), pair(3), pair(4)])
        self.assertEqual(status, 1)
        self.assertTrue(report["protocol_complete"])
        self.assertFalse(report["capture_complete"])
        self.assertEqual(report["board_error_sequences"], [2])
        self.assertEqual(report["missing_sequences"], [])

    def test_partial_timeout_preserves_previous_pair_and_partial_bytes(self):
        partial = pair(2)[:100]
        status, out, report = self.run_capture([pair(1), partial])
        self.assertEqual(status, 1)
        self.assertEqual(report["missing_sequences"], [2, 3, 4])
        self.assertTrue((out / "gray_01.png").exists())
        self.assertEqual((out / "pending_packet.bin").read_bytes(), partial)
        self.assertIn("TimeoutError", report["errors"][0])

    def test_raw_without_partner_is_missing(self):
        status, out, report = self.run_capture([wire("B", 1, bytes(PIXELS * 2))])
        self.assertEqual(status, 1)
        self.assertEqual(report["frames"]["01"]["status"], "raw_received_waiting_for_gray")
        self.assertEqual(report["missing_sequences"], [1, 2, 3, 4])
        self.assertTrue((out / "raw_01.rgb565").exists())

    def test_disconnection_preserves_evidence(self):
        status, out, report = self.run_capture([pair(1)], disconnect=True)
        self.assertEqual(status, 1)
        self.assertEqual((out / "received_uart.bin").read_bytes(), pair(1))
        self.assertIn("synthetic disconnection", report["errors"][0])

    def test_extra_sequence_and_out_of_order_rejected(self):
        for stream in (pair(2), pair(1) + pair(1), b"".join(pair(i) for i in range(1, 5)) + wire("E", 4)):
            with self.subTest(length=len(stream)):
                status, _, report = self.run_capture([stream])
                self.assertEqual(status, 1)
                self.assertFalse(report["protocol_complete"])
                self.assertIn("ProtocolError", report["errors"][0])

    def test_nonempty_directory_rejected_before_open(self):
        with tempfile.TemporaryDirectory(prefix="synthetic_camera_raw_") as folder:
            out = Path(folder)
            (out / "keep.txt").write_text("old evidence")
            with self.assertRaisesRegex(ValueError, "empty"):
                capture("SYNTHETIC_ONLY", out, serial_factory=lambda *a, **kw: self.fail("Port must not open"))
            self.assertEqual((out / "keep.txt").read_text(), "old evidence")


if __name__ == "__main__":
    unittest.main()
