"""Capture four paired OV5640 raw RGB565 / Gray8 frames with UART command U.

The firmware must support U. This script does not flash firmware or alter camera
registers. Swapped/shifted decodes are hypotheses, not recovered camera images.
"""

from __future__ import annotations

import argparse
import json
import struct
import time
import zlib
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

import numpy as np
import serial
from PIL import Image, ImageDraw


MAGIC = b"CAM1"
HEADER = struct.Struct("<4sBBHHIII")
WIDTH, HEIGHT = 160, 120
PIXELS = WIDTH * HEIGHT
FRAME_COUNT = 4
MAX_SECONDS = 80.0


class ProtocolError(ValueError):
    """The reply cannot be safely assigned to a frame pair."""


@dataclass(frozen=True)
class Packet:
    kind: str
    seq: int
    dropped: int
    payload: bytes


class PacketParser:
    def __init__(self):
        self.buffer = bytearray()
        self.headers = 0
        self.noise_bytes = 0
        self.crc_errors = 0
        self.header_errors = 0

    def feed(self, chunk: bytes):
        """Yield validated packets. Refuse malformed packets instead of guessing."""
        self.buffer.extend(chunk)
        while True:
            start = self.buffer.find(MAGIC)
            if start < 0:
                trim = max(0, len(self.buffer) - len(MAGIC) + 1)
                self.noise_bytes += trim
                del self.buffer[:trim]
                return
            self.noise_bytes += start
            del self.buffer[:start]
            if len(self.buffer) < HEADER.size:
                return
            _, kind, seq, width, height, size, dropped, crc = HEADER.unpack_from(self.buffer)
            sizes = {ord("B"): PIXELS * 2, ord("F"): PIXELS, ord("E"): 0}
            if (kind not in sizes or not 1 <= seq <= FRAME_COUNT
                    or (width, height) != (WIDTH, HEIGHT) or size != sizes[kind]):
                self.header_errors += 1
                raise ProtocolError(
                    f"Invalid header: kind={kind}, seq={seq}, "
                    f"dimensions={width}x{height}, bytes={size}")
            end = HEADER.size + size
            if len(self.buffer) < end:
                return
            payload = bytes(self.buffer[HEADER.size:end])
            if zlib.crc32(payload) != crc:
                self.crc_errors += 1
                raise ProtocolError(f"Payload CRC failed for {chr(kind)} seq={seq}")
            self.headers += 1
            del self.buffer[:end]
            yield Packet(chr(kind), seq, dropped, payload)


def rgb565_gray(raw: bytes, *, swapped: bool = False, shift: int = 0) -> bytes:
    """Match ov5640_convert_gray exactly; an odd trailing byte is never wrapped."""
    if shift not in (0, 1):
        raise ValueError("Only offsets zero and one are supported")
    source = memoryview(raw)[shift:]
    source = source[:len(source) - len(source) % 2]
    dtype = ">u2" if swapped else "<u2"
    pixels = np.frombuffer(source, dtype=dtype).astype(np.uint32)
    r, g, b = (pixels >> 11) & 31, (pixels >> 5) & 63, pixels & 31
    r, g, b = (r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2)
    return ((77 * r + 150 * g + 29 * b + 128) >> 8).astype(np.uint8).tobytes()


def save_gray(path: Path, payload: bytes) -> None:
    if len(payload) != PIXELS:
        raise ValueError("Gray image must contain exactly 160x120 pixels")
    Image.frombytes("L", (WIDTH, HEIGHT), payload).save(path)


class PairCollector:
    def __init__(self, outdir: Path):
        self.outdir = outdir
        self.next_seq = 1
        self.pending: Packet | None = None
        self.frames: dict[str, dict] = {}
        self.packet_count = 0

    @property
    def complete(self) -> bool:
        return self.next_seq == FRAME_COUNT + 1 and self.pending is None

    def accept(self, packet: Packet) -> None:
        if packet.seq != self.next_seq:
            raise ProtocolError(f"Expected seq={self.next_seq}, received {packet.kind} seq={packet.seq}")
        key = f"{packet.seq:02d}"
        if packet.kind == "B":
            if self.pending is not None:
                raise ProtocolError(f"Duplicate raw packet for seq={packet.seq}")
            self.pending = packet
            (self.outdir / f"raw_{key}.rgb565").write_bytes(packet.payload)
            save_gray(self.outdir / f"raw_le_gray_{key}.png", rgb565_gray(packet.payload))
            save_gray(self.outdir / f"raw_swapped_gray_{key}.png", rgb565_gray(packet.payload, swapped=True))
            shifted = rgb565_gray(packet.payload, shift=1)
            save_gray(self.outdir / f"raw_shift1_gray_{key}.png", shifted + b"\0")
            self.frames[key] = {
                "status": "raw_received_waiting_for_gray",
                "raw_bytes": len(packet.payload),
                "raw_dropped_counter": packet.dropped,
                "shift1_valid_pixels": PIXELS - 1,
                "shift1_invalid_pixels": [PIXELS - 1],
                "shift1_padding": "Last pixel is black padding, excluded from valid image data and statistics",
            }
        elif packet.kind == "F":
            if self.pending is None:
                raise ProtocolError(f"Gray packet has no preceding raw packet for seq={packet.seq}")
            save_gray(self.outdir / f"gray_{key}.png", packet.payload)
            expected = np.frombuffer(rgb565_gray(self.pending.payload), dtype=np.uint8).astype(np.int16)
            actual = np.frombuffer(packet.payload, dtype=np.uint8).astype(np.int16)
            delta = np.abs(actual - expected)
            delta180 = np.abs(actual - expected[::-1])
            self.frames[key].update({
                "status": "paired",
                "gray_dropped_counter": packet.dropped,
                "gray_vs_raw_le_rotated_180": {
                    "compared_pixels": PIXELS,
                    "mismatch_pixels": int(np.count_nonzero(delta180)),
                    "max_absolute_error": int(delta180.max()),
                    "mean_absolute_error": float(delta180.mean()),
                },
                "gray_vs_raw_le": {
                    "compared_pixels": PIXELS,
                    "mismatch_pixels": int(np.count_nonzero(delta)),
                    "max_absolute_error": int(delta.max()),
                    "mean_absolute_error": float(delta.mean()),
                },
            })
            self.pending = None
            self.next_seq += 1
        elif packet.kind == "E":
            if self.pending is not None:
                raise ProtocolError(f"Error packet after raw packet for seq={packet.seq}; incomplete pair")
            self.frames[key] = {"status": "board_capture_failed", "dropped_counter": packet.dropped}
            self.next_seq += 1
        else:
            raise ProtocolError(f"Unexpected packet kind {packet.kind}")
        self.packet_count += 1


def save_overview(outdir: Path, frames: dict[str, dict]) -> None:
    columns = [
        ("gray", "Board Gray8 (captured)"),
        ("raw_le_gray", "Raw LE conversion"),
        ("raw_swapped_gray", "HYPOTHESIS: byte swap"),
        ("raw_shift1_gray", "HYPOTHESIS: offset +1"),
    ]
    keys = [key for key, frame in frames.items() if frame["status"] != "board_capture_failed"]
    if not keys:
        return
    tile_width, tile_height = WIDTH * 2, HEIGHT * 2 + 30
    sheet = Image.new("RGB", (tile_width * len(columns), tile_height * len(keys)), "#202020")
    draw = ImageDraw.Draw(sheet)
    for row, key in enumerate(keys):
        for col, (prefix, title) in enumerate(columns):
            x, y = col * tile_width, row * tile_height
            draw.text((x + 5, y + 6), f"{key}: {title}", fill="white")
            path = outdir / f"{prefix}_{key}.png"
            if path.exists():
                with Image.open(path) as frame:
                    sheet.paste(frame.resize((WIDTH * 2, HEIGHT * 2), Image.Resampling.NEAREST).convert("RGB"), (x, y + 30))
    sheet.save(outdir / "overview.png")


def capture(port: str, outdir: Path, timeout: float = MAX_SECONDS, *,
            serial_factory=None, clock=None, data_origin: str = "hardware_uart") -> int:
    """Send U once; preserve received bytes and report even on incomplete reads."""
    if not 0 < timeout <= MAX_SECONDS:
        raise ValueError("Timeout must be greater than zero and at most 80 seconds")
    if outdir.exists() and any(outdir.iterdir()):
        raise ValueError(f"Output directory must be empty: {outdir}")
    outdir.mkdir(parents=True, exist_ok=True)
    serial_factory = serial.Serial if serial_factory is None else serial_factory
    clock = time.monotonic if clock is None else clock
    parser = PacketParser()
    collector = PairCollector(outdir)
    started = clock()
    deadline = started + timeout
    result = {
        "data_origin": data_origin, "port": port, "baud": 115200, "command": "U",
        "started_at": datetime.now().astimezone().isoformat(),
        "expected_sequences": list(range(1, FRAME_COUNT + 1)),
        "width": WIDTH, "height": HEIGHT, "raw_format": "RGB565, low byte first",
        "interpretation": {
            "gray": "Actual Gray8 payload from the board, CRC checked",
            "raw_le_gray": "Host conversion of raw payload, matching driver arithmetic",
            "raw_swapped_gray": "Hypothesis only: reverse the two bytes of each raw pixel",
            "raw_shift1_gray": "Hypothesis only: start at raw byte 1; final pixel black padding, invalid",
        },
        "errors": [], "requests_sent": 0, "received_bytes": 0,
    }
    try:
        with (outdir / "received_uart.bin").open("wb") as received:
            with serial_factory(port, 115200, timeout=0.2, write_timeout=1) as conn:
                conn.reset_input_buffer()
                if conn.write(b"U") != 1:
                    raise ProtocolError("Could not send the U command completely")
                result["requests_sent"] = 1
                print(f"Sent U once to {port}; waiting for four raw/gray pairs.", flush=True)
                while clock() < deadline and not collector.complete:
                    chunk = conn.read(4096)
                    if not chunk:
                        continue
                    received.write(chunk)
                    received.flush()
                    result["received_bytes"] += len(chunk)
                    for packet in parser.feed(chunk):
                        collector.accept(packet)
                        print(f"Received {packet.kind} seq={packet.seq}, payload CRC OK.", flush=True)
                if not collector.complete:
                    raise TimeoutError(f"Total timeout ({timeout:g}s): expected seq={collector.next_seq}" +
                                       (" Gray8 partner" if collector.pending else " raw/error packet"))
                if parser.buffer:
                    raise ProtocolError("Unexpected trailing bytes after the fourth result")
    except (serial.SerialException, OSError, ValueError, TimeoutError) as exc:
        result["errors"].append(f"{type(exc).__name__}: {exc}")
        print(result["errors"][-1], flush=True)
    finally:
        # The full RX file includes any CRC-rejected or truncated packet.
        (outdir / "pending_packet.bin").write_bytes(parser.buffer)
        result["frames"] = collector.frames
        result["protocol_complete"] = collector.complete and not result["errors"]
        result["missing_sequences"] = [seq for seq in range(1, FRAME_COUNT + 1)
                                       if collector.frames.get(f"{seq:02d}", {}).get("status")
                                       not in ("paired", "board_capture_failed")]
        result["board_error_sequences"] = [int(key) for key, frame in collector.frames.items()
                                            if frame["status"] == "board_capture_failed"]
        result["conversion_mismatch_sequences"] = [int(key) for key, frame in collector.frames.items()
            if frame.get("gray_vs_raw_le", {}).get("mismatch_pixels", 0) != 0]
        result["capture_complete"] = result["protocol_complete"] and not result["board_error_sequences"]
        result["packets_received"] = collector.packet_count
        result["parser"] = {"valid_packets": parser.headers, "crc_errors": parser.crc_errors,
                            "header_errors": parser.header_errors, "noise_bytes": parser.noise_bytes,
                            "pending_bytes": len(parser.buffer)}
        result["elapsed_seconds"] = round(clock() - started, 3)
        result["finished_at"] = datetime.now().astimezone().isoformat()
        # Write evidence report before the optional contact sheet.
        (outdir / "report.json").write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        save_overview(outdir, collector.frames)
        print(f"Saved capture and report to {outdir}", flush=True)
    return 0 if result["capture_complete"] else 1


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True, help="Explicit USB serial port, e.g. COM12")
    parser.add_argument("--out", required=True, type=Path, help="New or empty output directory")
    parser.add_argument("--timeout", type=float, default=MAX_SECONDS, help="Total timeout in seconds (maximum 80)")
    args = parser.parse_args()
    try:
        return capture(args.port, args.out, args.timeout)
    except ValueError as exc:
        parser.error(str(exc))
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
