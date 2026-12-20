"""Host-only CAM1 parser/capture regressions using synthetic frames and MockSerial.

No hardware port is opened. All generated fixture images live in a temporary
directory and are not evidence of a real camera capture.
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import patch

import serial

import capture_camera_uart as uart


def packet(kind: str, sequence: int, payload: bytes) -> bytes:
    return uart.HEADER.pack(
        uart.MAGIC, ord(kind), sequence, uart.WIDTH, uart.HEIGHT,
        len(payload), 0, zlib.crc32(payload)
    ) + payload


def pattern_packet() -> bytes:
    row = b"".join(bytes([level]) * (uart.WIDTH // 4)
                   for level in (0, 85, 170, 255))
    return packet("P", 0, row * uart.HEIGHT)


def frame_packet(sequence: int) -> bytes:
    return packet("F", sequence, bytes([sequence]) * uart.FRAME_BYTES)


class HostClock:
    def __init__(self):
        self.now = 0.0

    def monotonic(self):
        self.now += 0.01
        return self.now


class MockSerial:
    """Consume synthetic bytes only; empty reads advance the host-test clock."""

    def __init__(self, data: bytes, clock: HostClock, disconnect=False):
        self.buffer = bytearray(data)
        self.clock = clock
        self.disconnect = disconnect
        self.commands = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return False

    def reset_input_buffer(self):
        pass

    def write(self, data):
        self.commands.append(data)
        return len(data)

    def read(self, size):
        if self.buffer:
            chunk = bytes(self.buffer[:size])
            del self.buffer[:size]
            return chunk
        if self.disconnect:
            raise serial.SerialException("HOST TEST: synthetic USB disconnect")
        self.clock.now += 1.0
        return b""


class ParserTests(unittest.TestCase):
    def test_crc_valid_invalid_sequences_are_rejected(self):
        for kind, sequence in (("F", 0), ("P", 1), ("P", 8), ("E", 0)):
            with self.subTest(kind=kind, sequence=sequence):
                payload = b"" if kind == "E" else bytes(uart.FRAME_BYTES)
                counters = {"header_errors": 0, "crc_errors": 0}
                buffer = bytearray(packet(kind, sequence, payload))
                self.assertEqual(list(uart.packets_from_buffer(buffer, counters)), [])
                self.assertEqual(counters["header_errors"], 1)
                self.assertEqual(counters["crc_errors"], 0)

    def test_parser_resynchronizes_after_invalid_sequence(self):
        counters = {"header_errors": 0, "crc_errors": 0}
        buffer = bytearray(frame_packet(0) + frame_packet(1))
        received = list(uart.packets_from_buffer(buffer, counters))
        self.assertEqual([(kind, seq) for kind, seq, _, _ in received], [("F", 1)])
        self.assertEqual(counters["header_errors"], 1)


class CaptureTests(unittest.TestCase):
    def run_capture(self, data, outdir, disconnect=False):
        clock = HostClock()
        connection = MockSerial(data, clock, disconnect)
        with patch.object(uart.serial, "Serial", return_value=connection) as factory:
            with patch.object(uart.time, "monotonic", side_effect=clock.monotonic):
                with contextlib.redirect_stdout(io.StringIO()):
                    result = uart.capture("HOST_TEST_NO_HARDWARE", outdir)
        factory.assert_called_once_with(
            "HOST_TEST_NO_HARDWARE", 115200, timeout=0.2, write_timeout=1)
        self.assertTrue(connection.commands)
        self.assertEqual(set(connection.commands), {b"C"})
        return result

    @staticmethod
    def diagnosis(outdir):
        return json.loads((outdir / "diagnosis.json").read_text(encoding="utf-8"))

    def test_full_pattern_and_eight_frames_succeed(self):
        data = pattern_packet() + b"".join(frame_packet(i) for i in range(1, 9))
        with tempfile.TemporaryDirectory(prefix="host_test_cam1_") as directory:
            outdir = Path(directory)
            self.assertEqual(self.run_capture(data, outdir), 0)
            result = self.diagnosis(outdir)
            self.assertTrue(result["complete"])
            self.assertEqual(result["missing_frame_sequences"], [])
            self.assertEqual(result["packets_received"], 9)
            self.assertEqual(result["frames"]["pattern"]["pattern_mismatch_pixels"], 0)
            self.assertEqual(len(list(outdir.glob("frame_*.png"))), 8)
            self.assertTrue((outdir / "overview.png").is_file())

    def test_missing_eighth_frame_cannot_be_replaced_with_frame_zero(self):
        data = pattern_packet() + b"".join(frame_packet(i) for i in range(0, 8))
        with tempfile.TemporaryDirectory(prefix="host_test_cam1_") as directory:
            outdir = Path(directory)
            self.assertNotEqual(self.run_capture(data, outdir), 0)
            result = self.diagnosis(outdir)
            self.assertFalse(result["complete"])
            self.assertEqual(result["missing_frame_sequences"], [8])
            self.assertEqual(result["serial_errors"]["header_errors"], 1)
            self.assertFalse((outdir / "frame_00.png").exists())

    def test_error_packet_does_not_count_as_a_valid_image(self):
        data = pattern_packet() + b"".join(frame_packet(i) for i in range(1, 8))
        data += packet("E", 8, b"")
        with tempfile.TemporaryDirectory(prefix="host_test_cam1_") as directory:
            outdir = Path(directory)
            self.assertNotEqual(self.run_capture(data, outdir), 0)
            result = self.diagnosis(outdir)
            self.assertFalse(result["complete"])
            self.assertEqual(result["missing_frame_sequences"], [8])
            self.assertTrue(result["errors"])

    def test_disconnect_preserves_partial_capture_and_summary(self):
        data = pattern_packet() + frame_packet(1)
        with tempfile.TemporaryDirectory(prefix="host_test_cam1_") as directory:
            outdir = Path(directory)
            with self.assertRaisesRegex(serial.SerialException, "HOST TEST"):
                self.run_capture(data, outdir, disconnect=True)
            result = self.diagnosis(outdir)
            self.assertFalse(result["complete"])
            self.assertEqual(result["missing_frame_sequences"], list(range(2, 9)))
            self.assertTrue(result["errors"])
            for name in ("pattern.png", "frame_01.png", "frame_01.pgm",
                         "overview.png", "row_means.csv"):
                self.assertTrue((outdir / name).is_file(), name)
            self.assertFalse((outdir / "frame_02.png").exists())


if __name__ == "__main__":
    unittest.main(verbosity=2)
