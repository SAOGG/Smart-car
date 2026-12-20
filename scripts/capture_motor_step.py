"""Set open-loop voltages, run a step test and save MCU CSV + complete serial log.

This script drives real motors ONLY when explicitly executed with --port.
Example:
 python scripts/capture_motor_step.py --port COM8 --left 2.0 --right 2.0
"""
import argparse
import csv
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
import time

FIELDS = "t_ms,stage,left_set_v,right_set_v,left_est_v,right_est_v,left_duty,right_duty,left_rpm,right_rpm,left_delta,right_delta,dt_us".split(",")
ROOT = Path(__file__).resolve().parents[1]


def capture(port, out, left, right, bus="12.6", base_left="0", base_right="0", pre=1000, duration=5000):
    import serial
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    rows = 0
    last_time = -1
    run_sent = False
    completed = False
    reason = "missing_done"
    with (out / "serial.log").open("w", encoding="utf-8") as log, (out / "step.csv").open("w", newline="", encoding="utf-8") as data:
        writer = csv.DictWriter(data, fieldnames=FIELDS)
        writer.writeheader()
        with serial.Serial(port, 115200, timeout=0.1, write_timeout=1) as conn:
            def send(command):
                log.write("#host_send " + command + "\n")
                conn.write((command + "\n").encode("ascii"))

            def read_line():
                # Serial.readline may return a partial line on timeout: retain it.
                nonlocal pending
                chunk = conn.read_until(b"\n")
                pending += chunk
                if b"\n" not in pending:
                    if len(pending) > 4096:
                        raise RuntimeError("serial line exceeded 4096 bytes")
                    return None
                raw, pending = pending.split(b"\n", 1)
                text = raw.rstrip(b"\r").decode("ascii", errors="replace")
                log.write(text + "\n")
                log.flush()
                return text

            def configure(command, timeout=5):
                send(command)
                prefix = "#OK " + command.split()[0]
                deadline = time.monotonic() + timeout
                while time.monotonic() < deadline:
                    text = read_line()
                    if text is None:
                        continue
                    if text.startswith("#ERR"):
                        raise RuntimeError(text)
                    if text.startswith(prefix):
                        return
                raise TimeoutError("no acknowledgment: " + command)

            pending = b""
            try:
                configure("stop", timeout=15)
                # Set existing voltages to zero before changing bus conversion.
                configure("voltage 0 0")
                configure("base 0 0")
                configure("bus " + bus)
                configure("voltage " + left + " " + right)
                configure("base " + base_left + " " + base_right)
                configure("pre " + str(pre))
                configure("time " + str(duration))
                run_sent = True
                send("run")
                header_seen = False
                sample_ms = 20
                deadline = time.monotonic() + (pre + duration) / 1000 + 10
                while time.monotonic() < deadline:
                    text = read_line()
                    if text is None:
                        continue
                    if text.startswith("#ERR"):
                        raise RuntimeError(text)
                    if text.startswith("#done"):
                        reason = text.split("reason=", 1)[1].split()[0]
                        reported = int(text.split("samples=", 1)[1].split(";", 1)[0])
                        expected = (pre + duration) // sample_ms
                        completed = reason == "time" and rows == reported == expected and header_seen
                        break
                    if text.startswith("#run "):
                        for field in text.split():
                            if field.startswith("sample_ms="):
                                sample_ms = int(field.split("=", 1)[1])
                                if sample_ms <= 0:
                                    raise RuntimeError("invalid sample period")
                        continue
                    if text.split(",") == FIELDS:
                        header_seen = True
                        continue
                    if not text or text.startswith("#"):
                        continue
                    if not header_seen:
                        raise RuntimeError("unexpected data before CSV header: " + text)
                    values = text.split(",")
                    if len(values) != len(FIELDS):
                        raise RuntimeError("malformed CSV row: " + text)
                    row = dict(zip(FIELDS, values))
                    timestamp = int(row["t_ms"])
                    if timestamp <= last_time or row["stage"] not in ("base", "step"):
                        raise RuntimeError("invalid timestamp/stage: " + text)
                    int(row["dt_us"])
                    for field in ("left_set_v", "right_set_v", "left_est_v", "right_est_v", "left_rpm", "right_rpm"):
                        if not Decimal(row[field]).is_finite():
                            raise RuntimeError("nonfinite measurement: " + text)
                    for field in ("left_duty", "right_duty", "left_delta", "right_delta"):
                        int(row[field])
                    writer.writerow(row)
                    data.flush()
                    last_time = timestamp
                    rows += 1
                if not completed:
                    raise RuntimeError("incomplete run: " + reason + "; partial CSV preserved")
            finally:
                if run_sent:
                    # Best effort on disconnect; firmware independently auto-stops.
                    try:
                        send("stop")
                    except (serial.SerialException, OSError):
                        pass
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--left", required=True, help="left step voltage, V")
    parser.add_argument("--right", required=True, help="right step voltage, V")
    parser.add_argument("--bus", default="12.6")
    parser.add_argument("--base-left", default="0")
    parser.add_argument("--base-right", default="0")
    parser.add_argument("--pre", type=int, default=1000)
    parser.add_argument("--time", type=int, default=5000)
    parser.add_argument("--out", type=Path, default=ROOT / "agent" / ("motor_step_" + datetime.now().strftime("%Y%m%d_%H%M%S")))
    args = parser.parse_args()
    try:
        bus = Decimal(args.bus)
        if not bus.is_finite() or not Decimal(1) <= bus <= Decimal(60):
            raise ValueError("bus must be 1..60 V")
        for name in ("left", "right", "base_left", "base_right"):
            value = Decimal(getattr(args, name))
            if not value.is_finite() or abs(value) > bus:
                raise ValueError(name + " exceeds configured bus voltage")
            if value.as_tuple().exponent < -3:
                raise ValueError(name + " accepts at most 3 decimal places")
            setattr(args, name, format(value, "f"))
        if "e" in args.bus.lower() or Decimal(args.bus).as_tuple().exponent < -3:
            raise ValueError("bus accepts ordinary decimal with <=3 places")
        if not 0 <= args.pre <= 60000 or not 1 <= args.time <= 60000:
            raise ValueError("pre/time must be integer milliseconds, maximum 60000; firmware checks sample alignment")
    except (InvalidOperation, ValueError) as exc:
        parser.error(str(exc))
    try:
        rows = capture(args.port, args.out, args.left, args.right, args.bus,
                       args.base_left, args.base_right, args.pre, args.time)
    except Exception as exc:
        print("ERROR:", exc)
        print("Saved available data:", args.out)
        return 1
    print("Complete:", rows, "samples; CSV:", args.out / "step.csv")
    print("Serial log:", args.out / "serial.log")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
