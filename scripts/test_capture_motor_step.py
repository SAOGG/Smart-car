"""Check host CSV capture/partial data preservation with a fake serial device."""
import csv
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import serial
from capture_motor_step import capture, FIELDS


class FakeSerial:
    def __init__(self, mode="complete"):
        self.mode = mode
        self.input = bytearray()
        self.commands = []

    def __enter__(self):
        return self

    def __exit__(self, *args):
        pass

    def write(self, data):
        command = data.decode("ascii").strip()
        self.commands.append(command)
        name = command.split()[0]
        if name == "run":
            lines = ["#run bus_mv=12600 sample_ms=20 step_at_ms=0", ",".join(FIELDS)]
            count = 4 if self.mode == "missing" else 5
            for i in range(1, count + 1):
                lines.append(f"{i*20},step,2.000,2.000,1.990,1.990,158,158,10.71,10.71,1,1,20000")
            reason = "sample_backlog" if self.mode == "backlog" else "time"
            lines.append(f"#done reason={reason} samples=5; motors_braked")
        else:
            lines = ["#OK " + name]
        self.input.extend(("\r\n".join(lines) + "\r\n").encode("ascii"))
        return len(data)

    def read_until(self, separator):
        # Force partial lines across read timeouts; do not join them in the fake.
        size = min(11, len(self.input))
        result = bytes(self.input[:size])
        del self.input[:size]
        return result


class CaptureTests(unittest.TestCase):
    def test_complete_fragmented_stream_and_final_stop(self):
        fake = FakeSerial()
        with tempfile.TemporaryDirectory() as temp, patch.object(serial, "Serial", return_value=fake):
            self.assertEqual(capture("NO_HARDWARE", temp, "2.0", "2.0", pre=0, duration=100), 5)
            with (Path(temp) / "step.csv").open(newline="", encoding="utf-8") as source:
                rows = list(csv.DictReader(source))
            self.assertEqual(len(rows), 5)
            self.assertEqual(rows[-1]["t_ms"], "100")
            self.assertIn("#done reason=time", (Path(temp) / "serial.log").read_text())
            self.assertEqual(fake.commands[-1], "stop")
            self.assertEqual(fake.commands[0], "stop")

    def test_missing_row_is_incomplete_and_preserves_partial_csv(self):
        fake = FakeSerial("missing")
        with tempfile.TemporaryDirectory() as temp, patch.object(serial, "Serial", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "incomplete"):
                capture("NO_HARDWARE", temp, "2.0", "2.0", pre=0, duration=100)
            with (Path(temp) / "step.csv").open(newline="", encoding="utf-8") as source:
                self.assertEqual(len(list(csv.DictReader(source))), 4)
            self.assertEqual(fake.commands[-1], "stop")

    def test_firmware_backlog_cannot_be_reported_as_success(self):
        fake = FakeSerial("backlog")
        with tempfile.TemporaryDirectory() as temp, patch.object(serial, "Serial", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "sample_backlog"):
                capture("NO_HARDWARE", temp, "2.0", "2.0", pre=0, duration=100)
            self.assertEqual(fake.commands[-1], "stop")


if __name__ == "__main__":
    unittest.main()
