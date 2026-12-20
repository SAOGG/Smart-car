"""Request and record eight OV7670/OV5640 Gray8 frames over F407 USART1."""

from __future__ import annotations

import argparse
import csv
import json
import struct
import time
import zlib
from datetime import datetime
from pathlib import Path

import numpy as np
import serial
from PIL import Image, ImageDraw
from serial.tools import list_ports


MAGIC = b"CAM1"
HEADER = struct.Struct("<4sBBHHIII")
WIDTH = 160
HEIGHT = 120
FRAME_BYTES = WIDTH * HEIGHT
LIVE_FRAMES = 8
KINDS = {ord("P"), ord("F"), ord("E")}


def packets_from_buffer(buffer: bytearray, counters: dict[str, int]):
    """Yield complete packets, discarding noise and resyncing after CRC errors."""
    while True:
        start = buffer.find(MAGIC)
        if start < 0:
            del buffer[: max(0, len(buffer) - 3)]
            return
        if start:
            del buffer[:start]
        if len(buffer) < HEADER.size:
            return
        magic, kind, seq, width, height, size, dropped, crc = HEADER.unpack_from(buffer)
        if (magic != MAGIC or kind not in KINDS or width != WIDTH
                or height != HEIGHT or size != (0 if kind == ord("E") else FRAME_BYTES)
                or (seq != 0 if kind == ord("P") else not 1 <= seq <= LIVE_FRAMES)):
            counters["header_errors"] += 1
            del buffer[0]
            continue
        end = HEADER.size + size
        if len(buffer) < end:
            return
        payload = bytes(buffer[HEADER.size:end])
        if zlib.crc32(payload) != crc:
            counters["crc_errors"] += 1
            del buffer[0]
            continue
        del buffer[:end]
        yield chr(kind), seq, dropped, payload


def save_frame(outdir: Path, name: str, payload: bytes) -> np.ndarray:
    image = Image.frombytes("L", (WIDTH, HEIGHT), payload)
    image.save(outdir / f"{name}.png")
    (outdir / f"{name}.pgm").write_bytes(
        f"P5\n{WIDTH} {HEIGHT}\n255\n".encode("ascii") + payload
    )
    return np.frombuffer(payload, dtype=np.uint8).reshape(HEIGHT, WIDTH)


def frame_stats(frame: np.ndarray) -> dict:
    row_means = frame.mean(axis=1)
    jumps = np.abs(np.diff(row_means))
    order = np.argsort(jumps)[::-1][:10]
    return {
        "mean": round(float(frame.mean()), 2),
        "std": round(float(frame.std()), 2),
        "min": int(frame.min()),
        "max": int(frame.max()),
        "bright_pixels_ge_245_pct": round(float(np.mean(frame >= 245) * 100), 2),
        "strongest_row_boundaries": [
            {"between_rows": [int(i), int(i + 1)], "mean_jump": round(float(jumps[i]), 2)}
            for i in order
        ],
        "row_means": [round(float(value), 2) for value in row_means],
    }


def save_overview(outdir: Path, names: list[str]) -> None:
    if not names:
        return
    scale = 2
    tile_width, tile_height = WIDTH * scale, HEIGHT * scale + 24
    sheet = Image.new("RGB", (3 * tile_width, 3 * tile_height), "#202020")
    draw = ImageDraw.Draw(sheet)
    for index, name in enumerate(names[:9]):
        x = (index % 3) * tile_width
        y = (index // 3) * tile_height
        image = Image.open(outdir / f"{name}.png").resize(
            (WIDTH * scale, HEIGHT * scale), Image.Resampling.NEAREST
        )
        sheet.paste(image.convert("RGB"), (x, y + 24))
        draw.text((x + 6, y + 5), name, fill="white")
    sheet.save(outdir / "overview.png")


def capture(port: str, outdir: Path) -> int:
    outdir.mkdir(parents=True, exist_ok=True)
    counters = {"header_errors": 0, "crc_errors": 0}
    buffer = bytearray()
    result: dict = {"port": port, "baud": 115200, "frames": {}, "errors": [],
                    "started_at": datetime.now().astimezone().isoformat()}
    names: list[str] = []
    accepted: set[tuple[str, int]] = set()
    started = False
    next_request = 0.0
    start_time = time.monotonic()
    deadline = start_time + 25.0

    print(f"打开 {port}，等待板端响应；先烧录诊断 HEX 并让板子运行。")
    try:
        with serial.Serial(port, 115200, timeout=0.2, write_timeout=1) as conn:
            conn.reset_input_buffer()
            while time.monotonic() < deadline and len(accepted) < 1 + LIVE_FRAMES:
                now = time.monotonic()
                if not started and now >= next_request:
                    conn.write(b"C")
                    next_request = now + 1.0
                chunk = conn.read(4096)
                if not chunk:
                    continue
                buffer.extend(chunk)
                for kind, seq, dropped, payload in packets_from_buffer(buffer, counters):
                    started = True
                    deadline = time.monotonic() + 35.0
                    key = (kind, seq)
                    if key in accepted:
                        continue
                    accepted.add(key)
                    if kind == "E":
                        message = f"第 {seq} 帧采集失败，板端未发送图像"
                        print(message)
                        result["errors"].append(message)
                        continue
                    name = "pattern" if kind == "P" else f"frame_{seq:02d}"
                    frame = save_frame(outdir, name, payload)
                    names.append(name)
                    stats = frame_stats(frame)
                    stats["dropped_frames_counter"] = dropped
                    if kind == "P":
                        expected = np.repeat(np.array([0, 85, 170, 255], dtype=np.uint8), WIDTH // 4)
                        stats["pattern_mismatch_pixels"] = int(np.count_nonzero(frame != expected))
                        print(f"已收灰度条：CRC 正确，错像素 {stats['pattern_mismatch_pixels']}")
                    else:
                        print(f"已收实时图像 {seq}/{LIVE_FRAMES}：CRC 正确，均值 {stats['mean']}")
                    result["frames"][name] = stats

    except serial.SerialException as exc:
        result["errors"].append(f"串口中断：{exc}")
        raise
    finally:
        expected_names = {"pattern"} | {f"frame_{seq:02d}" for seq in range(1, LIVE_FRAMES + 1)}
        result["missing_frame_sequences"] = [seq for seq in range(1, LIVE_FRAMES + 1)
                                             if f"frame_{seq:02d}" not in result["frames"]]
        result["complete"] = (set(result["frames"]) == expected_names and not result["errors"]
                              and result["frames"]["pattern"]["pattern_mismatch_pixels"] == 0)
        result["finished_at"] = datetime.now().astimezone().isoformat()
        result["serial_errors"] = counters
        result["packets_received"] = len(accepted)
        save_overview(outdir, names)
        with (outdir / "row_means.csv").open("w", newline="", encoding="utf-8-sig") as handle:
            writer = csv.writer(handle)
            writer.writerow(["row"] + names)
            for row in range(HEIGHT):
                writer.writerow([row] + [result["frames"][name]["row_means"][row] for name in names])
        (outdir / "diagnosis.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"输出目录：{outdir}")
        print(f"收到 {len(accepted)}/9 包；CRC 错误 {counters['crc_errors']}，包头错误 {counters['header_errors']}")
    return 0 if result["complete"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="USB 转 TTL 的串口，例如 COM23")
    parser.add_argument("--out", type=Path, help="保存 PNG、PGM 和统计的目录")
    parser.add_argument("--list-ports", action="store_true", help="只列出当前串口")
    args = parser.parse_args()
    if args.list_ports:
        for port in list_ports.comports():
            print(f"{port.device}: {port.description}")
        return 0
    if not args.port:
        parser.error("必须提供 --port，或使用 --list-ports")
    outdir = args.out or (Path(__file__).resolve().parents[1] / "agent"
                          / f"camera_uart_{datetime.now():%Y%m%d}"
                          / f"capture_{datetime.now():%Y%m%d_%H%M%S}")
    try:
        return capture(args.port, outdir)
    except serial.SerialException as exc:
        parser.exit(2, f"串口错误：{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
