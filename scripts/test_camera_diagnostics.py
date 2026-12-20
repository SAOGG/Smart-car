"""Check diagnostic capture orchestration without accessing serial hardware.

Run: python -X utf8 scripts/test_camera_diagnostics.py
"""

import io
import json
import tempfile
import unittest
from contextlib import ExitStack, redirect_stdout
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import capture_camera_diagnostics as diagnostics


def port(device, vid=None, description="serial device"):
    return SimpleNamespace(device=device, vid=vid, description=description)


class PortSelectionTests(unittest.TestCase):
    def test_explicit_port_does_not_enumerate_or_probe(self):
        with patch.object(diagnostics.list_ports, "comports") as enumerate_ports:
            self.assertEqual(diagnostics.choose_port("COM23", 30), "COM23")
        enumerate_ports.assert_not_called()

    def test_unique_usb_selected_despite_bluetooth_ports(self):
        found = [port("COM6", description="Bluetooth Serial"),
                 port("COM23", 0x1A86, "USB-SERIAL CH340"),
                 port("COM7", description="Bluetooth Serial")]
        with patch.object(diagnostics.list_ports, "comports", return_value=found):
            self.assertEqual(diagnostics.choose_port(None, 0), "COM23")

    def test_bluetooth_only_is_never_selected(self):
        with patch.object(diagnostics.list_ports, "comports", return_value=[
                port("COM6", description="Bluetooth Serial")]):
            with self.assertRaises(TimeoutError):
                diagnostics.choose_port(None, 0)

    def test_multiple_usb_ports_require_explicit_selection(self):
        found = [port("COM23", 0x1A86, "CH340"),
                 port("COM24", 0x10C4, "CP2102")]
        with patch.object(diagnostics.list_ports, "comports", return_value=found):
            with self.assertRaises(ValueError) as raised:
                diagnostics.choose_port(None, 30)
        self.assertIn("COM23", str(raised.exception))
        self.assertIn("COM24", str(raised.exception))

    def test_wait_accepts_usb_port_when_it_appears(self):
        with patch.object(diagnostics.list_ports, "comports", side_effect=[
                [], [port("COM23", 0x1A86)]]), \
                patch.object(diagnostics.time, "monotonic", return_value=100), \
                patch.object(diagnostics.time, "sleep") as sleep:
            self.assertEqual(diagnostics.choose_port(None, 5), "COM23")
        sleep.assert_called_once_with(0.5)

    def test_wait_expires_without_real_sleep(self):
        with patch.object(diagnostics.list_ports, "comports", return_value=[]) as scan, \
                patch.object(diagnostics.time, "monotonic", side_effect=[100, 100, 100, 105]), \
                patch.object(diagnostics.time, "sleep") as sleep:
            with self.assertRaises(TimeoutError):
                diagnostics.choose_port(None, 5)
        self.assertEqual(scan.call_count, 2)
        sleep.assert_called_once_with(0.5)


class CaptureBundleTests(unittest.TestCase):
    def setUp(self):
        self.context = ExitStack()
        self.addCleanup(self.context.close)
        root = self.context.enter_context(tempfile.TemporaryDirectory())
        self.outdir = Path(root) / "capture"
        self.context.enter_context(redirect_stdout(io.StringIO()))
        self.context.enter_context(patch.object(
            diagnostics.serial, "Serial", side_effect=AssertionError("real serial access")))
        self.registers = {"registers": [{"address": "0x300A", "value": "0x56"}]}
        self.before = {"frames": 100, "capture_errors": 0}
        self.after = {"frames": 108, "capture_errors": 0}
        self.read_registers = self.context.enter_context(patch.object(
            diagnostics, "read_snapshot", return_value=self.registers))
        self.read_status = self.context.enter_context(patch.object(
            diagnostics, "read_status", side_effect=[self.before, self.after]))
        self.capture = self.context.enter_context(patch.object(
            diagnostics, "capture", return_value=0))
        self.operations = Mock()
        self.operations.attach_mock(self.read_registers, "registers")
        self.operations.attach_mock(self.read_status, "status")
        self.operations.attach_mock(self.capture, "capture")

    def run_bundle(self, sensor="ov5640"):
        return diagnostics.capture_bundle("COM23", self.outdir, sensor, 2.5)

    def read_json(self, name):
        return json.loads((self.outdir / f"{name}.json").read_text(encoding="utf-8"))

    def assert_finished_session(self, code):
        session = self.read_json("session")
        self.assertEqual(session["port"], "COM23")
        self.assertEqual(session["baud"], 115200)
        self.assertEqual(session["format"], "Gray8")
        self.assertEqual((session["width"], session["height"]), (160, 120))
        self.assertEqual(session["capture_exit_code"], code)
        start = datetime.fromisoformat(session["started_at"])
        finish = datetime.fromisoformat(session["finished_at"])
        self.assertIsNotNone(start.tzinfo)
        self.assertIsNotNone(finish.tzinfo)
        self.assertGreaterEqual(finish, start)
        return session

    def test_success_saves_registers_before_after_and_session_in_order(self):
        self.assertEqual(self.run_bundle(), 0)
        self.assertEqual(self.read_json("registers"), self.registers)
        self.assertEqual(self.read_json("status_before"), self.before)
        self.assertEqual(self.read_json("status_after"), self.after)
        session = self.assert_finished_session(0)
        self.assertEqual(session["sensor_requested"], "ov5640")
        self.assertEqual(session["diagnostic_errors"], [])
        self.assertEqual(self.operations.mock_calls, [
            call.registers("COM23", 2.5, diagnostics.SENSORS["ov5640"]["registers"], 4),
            call.status("COM23", 2.5),
            call.capture("COM23", self.outdir),
            call.status("COM23", 2.5),
        ])

    def test_ov7670_selects_three_byte_register_entries(self):
        self.assertEqual(self.run_bundle("ov7670"), 0)
        self.read_registers.assert_called_once_with(
            "COM23", 2.5, diagnostics.SENSORS["ov7670"]["registers"], 3)
        self.assertEqual(self.read_json("session")["sensor_requested"], "ov7670")

    def test_register_and_status_timeouts_still_attempt_capture(self):
        self.read_registers.side_effect = TimeoutError("R unavailable")
        self.read_status.side_effect = [TimeoutError("S unavailable"), self.after]
        self.assertEqual(self.run_bundle(), 0)
        self.capture.assert_called_once_with("COM23", self.outdir)
        self.assertFalse((self.outdir / "registers.json").exists())
        self.assertFalse((self.outdir / "status_before.json").exists())
        self.assertEqual(self.read_json("status_after"), self.after)
        self.assertEqual(self.assert_finished_session(0)["diagnostic_errors"], [
            {"stage": "registers", "error": "R unavailable"},
            {"stage": "status_before", "error": "S unavailable"},
        ])

    def test_serial_exception_during_capture_preserves_session(self):
        self.capture.side_effect = diagnostics.serial.SerialException("USB disconnected")
        with self.assertRaisesRegex(diagnostics.serial.SerialException, "USB disconnected"):
            self.run_bundle()
        self.assertEqual(self.read_json("registers"), self.registers)
        self.assertEqual(self.read_json("status_before"), self.before)
        self.assertFalse((self.outdir / "status_after.json").exists())
        self.read_status.assert_called_once_with("COM23", 2.5)
        self.assertEqual(self.assert_finished_session(2)["diagnostic_errors"], [
            {"stage": "capture", "error": "USB disconnected"},
        ])

    def test_serial_error_reading_registers_does_not_block_capture(self):
        self.read_registers.side_effect = diagnostics.serial.SerialException("R failed")
        self.assertEqual(self.run_bundle(), 0)
        self.capture.assert_called_once_with("COM23", self.outdir)
        self.assertEqual(self.assert_finished_session(0)["diagnostic_errors"], [
            {"stage": "registers", "error": "R failed"},
        ])

    def test_capture_failure_exit_code_is_returned_and_recorded(self):
        self.capture.return_value = 3
        self.assertEqual(self.run_bundle(), 3)
        self.assertEqual(self.read_json("status_after"), self.after)
        self.assert_finished_session(3)

    def test_post_capture_status_timeout_preserves_capture_exit_code(self):
        self.capture.return_value = 3
        self.read_status.side_effect = [self.before, TimeoutError("post capture status timed out")]
        self.assertEqual(self.run_bundle(), 3)
        self.assertEqual(self.assert_finished_session(3)["diagnostic_errors"], [
            {"stage": "status_after", "error": "post capture status timed out"},
        ])

    def test_nonempty_output_rejected_before_serial_operations(self):
        self.outdir.mkdir()
        existing = self.outdir / "old_frame.pgm"
        existing.write_bytes(b"existing frame must survive")
        with self.assertRaises(ValueError):
            self.run_bundle()
        self.assertEqual(existing.read_bytes(), b"existing frame must survive")
        self.assertEqual(list(self.outdir.iterdir()), [existing])
        self.assertEqual(self.operations.mock_calls, [])

    def test_existing_empty_output_is_accepted(self):
        self.outdir.mkdir()
        self.assertEqual(self.run_bundle(), 0)
        self.assert_finished_session(0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
