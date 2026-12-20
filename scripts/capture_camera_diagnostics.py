"""Capture Gray8 images, sensor registers and DCMI status from the same board.

Uses existing firmware commands R, S and C at 115200 baud; no flashing needed.
Example: python -X utf8 scripts/capture_camera_diagnostics.py --port COM23
"""
from __future__ import annotations

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import serial
from serial.tools import list_ports

from capture_camera_uart import capture
from read_camera_regs import SENSORS, read_snapshot
from read_camera_status import read_status


def choose_port(explicit: str | None, wait_seconds: float) -> str:
    """Auto-select only a single USB serial port; never probe Bluetooth ports."""
    if explicit:
        return explicit
    deadline = time.monotonic() + wait_seconds
    while True:
        ports = [p for p in list_ports.comports() if p.vid is not None]
        if len(ports) == 1:
            return ports[0].device
        if len(ports) > 1:
            names = ", ".join(f"{p.device}: {p.description}" for p in ports)
            raise ValueError(f"检测到多个USB串口，请用 --port 指定：{names}")
        if time.monotonic() >= deadline:
            raise TimeoutError("没有检测到USB串口；请连接PA9(TX)、PA10(RX)和GND后重试")
        time.sleep(min(0.5, max(0.0, deadline - time.monotonic())))


def write_json(path: Path, value: dict) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def capture_bundle(port: str, outdir: Path, sensor: str, timeout: float) -> int:
    if outdir.exists() and any(outdir.iterdir()):
        raise ValueError(f"输出目录已有内容，请使用新目录以免混入旧图像：{outdir}")
    outdir.mkdir(parents=True, exist_ok=True)
    summary = {"port": port, "baud": 115200, "sensor_requested": sensor,
               "started_at": datetime.now().astimezone().isoformat(),
               "format": "Gray8", "width": 160, "height": 120,
               "diagnostic_errors": [], "capture_exit_code": None}

    def record(name, operation):
        try:
            result = operation()
            write_json(outdir / f"{name}.json", result)
            print(f"已保存 {name}", flush=True)
        except (serial.SerialException, TimeoutError, ValueError) as exc:
            # Images can still be available on older firmware without R/S.
            summary["diagnostic_errors"].append({"stage": name, "error": str(exc)})
            print(f"{name}: {exc}", flush=True)

    try:
        settings = SENSORS[sensor]
        record("registers", lambda: read_snapshot(port, timeout, settings["registers"], settings["entry_size"]))
        record("status_before", lambda: read_status(port, timeout))
        summary["capture_exit_code"] = capture(port, outdir)
        record("status_after", lambda: read_status(port, timeout))
        return summary["capture_exit_code"]
    except (serial.SerialException, TimeoutError, ValueError) as exc:
        summary["capture_exit_code"] = 2
        summary["diagnostic_errors"].append({"stage": "capture", "error": str(exc)})
        raise
    finally:
        summary["finished_at"] = datetime.now().astimezone().isoformat()
        write_json(outdir / "session.json", summary)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="例如COM23；省略时只允许唯一USB串口")
    parser.add_argument("--sensor", choices=sorted(SENSORS), default="ov5640")
    parser.add_argument("--out", type=Path, help="必须为空目录，防止混入旧帧")
    parser.add_argument("--wait-port", type=float, default=0, help="等待USB串口出现的秒数")
    parser.add_argument("--timeout", type=float, default=5, help="每项寄存器/状态请求的超时秒数")
    args = parser.parse_args()
    if args.wait_port < 0 or args.timeout <= 0:
        parser.error("--wait-port须非负，--timeout须大于0")
    stamp = datetime.now()
    out = args.out or (Path(__file__).resolve().parents[1] / "agent"
                      / f"camera_uart_{stamp:%Y%m%d}" / f"capture_{stamp:%H%M%S_%f}")
    try:
        port = choose_port(args.port, args.wait_port)
        print(f"使用 {port}，输出目录 {out}", flush=True)
        return capture_bundle(port, out, args.sensor, args.timeout)
    except (serial.SerialException, TimeoutError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
