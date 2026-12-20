"""Exercise CAM1/R parsing without opening a serial port.

Run: python -X utf8 scripts/test_camera_regs.py
"""

import unittest
import zlib

from read_camera_regs import (
    HEADER,
    MAGIC,
    MAX_REGISTER_ENTRIES,
    OV5640_REGISTERS,
    OV7670_REGISTERS,
    extract_snapshot,
)


OLD_OV7670 = (
    0x09, 0x0C, 0x11, 0x12, 0x15, 0x17, 0x18, 0x19, 0x1A,
    0x3A, 0x3D, 0x3E, 0x40, 0x41, 0x42, 0x6B, 0x73, 0xA2,
)
OLD_OV5640 = (
    0x3008, 0x300A, 0x300B, 0x3035, 0x3036, 0x3108,
    0x3500, 0x3501, 0x3502, 0x3503, 0x350A, 0x350B,
    0x380C, 0x380D, 0x380E, 0x380F, 0x3820, 0x3821, 0x4300, 0x501F,
)
NEW_OV5640 = OLD_OV5640 + (
    0x4740, 0x3824, 0x460C, 0x3808, 0x3809, 0x380A, 0x380B,
    0x503D, 0x4745, 0x5003,
)


def make_packet(addresses=NEW_OV5640, entry_size=4, **overrides):
    payload = b"".join(
        address.to_bytes(entry_size - 2, "little") + bytes((1, pos % 256))
        for pos, address in enumerate(addresses)
    )
    fields = dict(magic=MAGIC, kind=ord("R"), sequence=0, width=0,
                  height=0, size=len(payload), dropped=7,
                  crc=zlib.crc32(payload))
    fields.update(overrides)
    return HEADER.pack(*fields.values()) + payload


class CameraRegisterPacketTests(unittest.TestCase):
    def parse(self, buffer, entry_size=4, registers=None):
        if registers is None:
            registers = OV5640_REGISTERS if entry_size == 4 else OV7670_REGISTERS
        return extract_snapshot(buffer, registers, entry_size)

    def test_old_and_new_register_lists(self):
        for addresses, entry_size in ((OLD_OV7670, 3), (OLD_OV5640, 4),
                                       (NEW_OV5640, 4)):
            with self.subTest(entry_size=entry_size, count=len(addresses)):
                buffer = bytearray(make_packet(addresses, entry_size))
                snapshot = self.parse(buffer, entry_size)
                self.assertEqual(snapshot["dropped_frames_counter"], 7)
                self.assertEqual(len(snapshot["registers"]), len(addresses))
                for pos, (entry, address) in enumerate(zip(snapshot["registers"], addresses)):
                    self.assertEqual(entry["address"], f"0x{address:04X}")
                    self.assertEqual(entry["value"], f"0x{pos:02X}")
                    self.assertTrue(entry["read_ok"])
                    self.assertNotEqual(entry["name"], "unknown")
                self.assertEqual(buffer, b"")

    def test_unknown_registers_and_label_count_do_not_control_protocol(self):
        buffer = bytearray(make_packet((0x300A, 0xFFFF)))
        snapshot = self.parse(buffer, registers={})
        self.assertEqual([entry["name"] for entry in snapshot["registers"]],
                         ["unknown", "unknown"])
        self.assertEqual(snapshot["registers"][1]["address"], "0xFFFF")

    def test_all_two_chunk_boundaries(self):
        for addresses, entry_size in ((OLD_OV7670, 3), (NEW_OV5640, 4)):
            packet = make_packet(addresses, entry_size)
            for split in range(len(packet)):
                with self.subTest(entry_size=entry_size, split=split):
                    buffer = bytearray(packet[:split])
                    self.assertIsNone(self.parse(buffer, entry_size))
                    self.assertEqual(buffer, packet[:split])
                    buffer.extend(packet[split:])
                    self.assertIsNotNone(self.parse(buffer, entry_size))
                    self.assertEqual(buffer, b"")

    def test_byte_at_a_time_after_noise_prefix(self):
        packet = make_packet()
        buffer = bytearray(b"startup log\r\nCAMxC")
        self.assertIsNone(self.parse(buffer))
        for pos, byte in enumerate(packet):
            buffer.append(byte)
            result = self.parse(buffer)
            if pos == len(packet) - 1:
                self.assertIsNotNone(result)
            else:
                self.assertIsNone(result)
        self.assertEqual(buffer, b"")

    def test_partial_magic_after_noise(self):
        buffer = bytearray(b"noiseCAM")
        self.assertIsNone(self.parse(buffer))
        self.assertEqual(buffer, b"CAM")
        buffer.extend(make_packet()[3:])
        self.assertIsNotNone(self.parse(buffer))

    def test_incomplete_payload_preserved(self):
        packet = make_packet()
        buffer = bytearray(packet[:-1])
        for _ in range(3):
            self.assertIsNone(self.parse(buffer))
            self.assertEqual(buffer, packet[:-1])
        buffer.extend(packet[-1:])
        self.assertIsNotNone(self.parse(buffer))

    def test_bad_crc_skipped(self):
        bad_packet = bytearray(make_packet())
        bad_packet[-1] ^= 0x80
        buffer = bad_packet + make_packet((0x300A,))
        snapshot = self.parse(buffer)
        self.assertEqual(len(snapshot["registers"]), 1)
        self.assertEqual(buffer, b"")

    def test_bad_size_and_crc_cannot_swallow_following_packet(self):
        good_packet = make_packet((0x300A,))
        # A corrupt but bounded payload length covers the next packet too.
        payload = b"xx" + good_packet
        self.assertEqual(len(payload) % 4, 0)
        buffer = bytearray(HEADER.pack(MAGIC, ord("R"), 0, 0, 0,
                                       len(payload), 0, 0) + payload)
        snapshot = self.parse(buffer)
        self.assertEqual(snapshot["registers"][0]["address"], "0x300A")
        self.assertEqual(buffer, b"")

    def test_invalid_payload_sizes_resynchronize(self):
        for entry_size in (3, 4):
            for size in (0, 1, entry_size - 1, entry_size + 1,
                         entry_size * (MAX_REGISTER_ENTRIES + 1), 0xFFFFFFFF):
                with self.subTest(entry_size=entry_size, size=size):
                    bad_header = HEADER.pack(MAGIC, ord("R"), 0, 0, 0, size, 0, 0)
                    buffer = bytearray(bad_header + make_packet((0x09,), entry_size))
                    self.assertIsNotNone(self.parse(buffer, entry_size))
                    self.assertEqual(buffer, b"")

    def test_maximum_allowed_packet(self):
        for entry_size in (3, 4):
            buffer = bytearray(make_packet(range(MAX_REGISTER_ENTRIES), entry_size))
            self.assertEqual(len(self.parse(buffer, entry_size)["registers"]),
                             MAX_REGISTER_ENTRIES)
            self.assertEqual(buffer, b"")

    def test_invalid_header_fields_resynchronize(self):
        for override in ({"kind": ord("F")}, {"sequence": 1},
                         {"width": 160}, {"height": 120}):
            with self.subTest(override=override):
                buffer = bytearray(make_packet(**override) + make_packet((0x300B,)))
                self.assertEqual(self.parse(buffer)["registers"][0]["address"], "0x300B")
                self.assertEqual(buffer, b"")

    def test_consecutive_packets_are_returned_separately(self):
        second = make_packet((0x300B,))
        buffer = bytearray(make_packet((0x300A,)) + second)
        self.assertEqual(self.parse(buffer)["registers"][0]["address"], "0x300A")
        self.assertEqual(buffer, second)
        self.assertEqual(self.parse(buffer)["registers"][0]["address"], "0x300B")
        self.assertEqual(buffer, b"")

    def test_failed_register_read_has_no_value(self):
        payload = bytes((0x0A, 0x30, 0, 0xFF))
        buffer = bytearray(HEADER.pack(MAGIC, ord("R"), 0, 0, 0,
                                       len(payload), 0, zlib.crc32(payload)) + payload)
        entry = self.parse(buffer)["registers"][0]
        self.assertFalse(entry["read_ok"])
        self.assertIsNone(entry["value"])

    def test_invalid_entry_sizes_rejected(self):
        for entry_size in (0, 1, 2, 5):
            with self.subTest(entry_size=entry_size):
                buffer = bytearray(make_packet())
                original = buffer[:]
                with self.assertRaises(ValueError):
                    self.parse(buffer, entry_size)
                self.assertEqual(buffer, original)


if __name__ == "__main__":
    unittest.main(verbosity=2)
