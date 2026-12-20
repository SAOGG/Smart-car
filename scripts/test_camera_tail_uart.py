"""Host checks for opt-in failed-frame UART packets and saved diagnostic images."""
from pathlib import Path
import struct
import tempfile
import zlib

import capture_camera_tail as tail


def packet(kind: str, seq: int, payload: bytes) -> bytes:
    return (tail.HEADER.pack(b"CAM1", ord(kind), seq, tail.WIDTH, tail.HEIGHT,
                             len(payload), 0, zlib.crc32(payload)) + payload)


class FakeSerial:
    def __init__(self, wire: bytes):
        self.wire = bytearray(wire)
        self.commands = []

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def reset_input_buffer(self):
        pass

    @property
    def in_waiting(self):
        return min(37, len(self.wire))

    def write(self, data: bytes):
        self.commands.append(data)
        return len(data)

    def read(self, count: int):
        chunk = self.wire[:count]
        del self.wire[:count]
        return bytes(chunk)


def main():
    from unittest.mock import patch

    one_raw = bytes((0x00, 0xF8)) * (tail.WIDTH * tail.HEIGHT)
    wire = bytearray()
    for seq in range(1, 5):
        detail = tail.DETAIL.pack(1, 8, 0, 5, 17, 3072, 2800000, seq)
        wire.extend(packet("D", seq, detail))
        wire.extend(packet("T", seq, one_raw))
    fake = FakeSerial(bytes(wire))
    artifact_root = Path(__file__).resolve().parents[1] / "agent" / "ov5640_tail_diag_20260929"
    artifact_root.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=artifact_root) as temporary:
        out = Path(temporary) / "capture"
        with patch.object(tail.serial, "Serial", return_value=fake):
            report = tail.capture("FAKE", out, 5)
        assert fake.commands == [b"T"]
        assert report["status"] == "complete" and report["valid_packets"] == 8
        assert len(report["samples"]) == 4
        assert all((out / f"tail_raw_{seq:02d}.rgb565").read_bytes() == one_raw
                   for seq in range(1, 5))
        assert all((out / f"tail_gray_{seq:02d}.png").is_file()
                   for seq in range(1, 5))
        assert (out / "report.json").is_file()

    malformed = packet("T", 1, one_raw)
    with tempfile.TemporaryDirectory(dir=artifact_root) as temporary:
        out = Path(temporary) / "rejected"
        with patch.object(tail.serial, "Serial", return_value=FakeSerial(malformed)):
            try:
                tail.capture("FAKE", out, 5)
                raise AssertionError("A T packet without D was accepted")
            except tail.ProtocolError:
                pass
        assert (out / "report.json").is_file()
    bad = bytearray(packet("D", 1, tail.DETAIL.pack(1, 8, 0, 5, 17, 3072, 1, 1)))
    bad[-1] ^= 1
    try:
        list(tail.PacketParser().feed(bad))
        raise AssertionError("Corrupt CRC accepted")
    except tail.ProtocolError:
        pass
    assert tail.decode_detail(tail.DETAIL.pack(1, 8, 0, 5, 17, 3072, 1, 2))["attempts"] == 2
    assert struct.calcsize("<8I") == 32
    print("PASS: fragmented CAM1 D/T packets, four saved failed-frame images, CRC rejection")


if __name__ == "__main__":
    main()
