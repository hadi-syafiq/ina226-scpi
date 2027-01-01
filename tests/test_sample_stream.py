import pathlib
import sys
import unittest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "firmware"))

from sample_stream import SampleBatchBuffer, decode_sample_packet


class SampleBatchBufferTests(unittest.TestCase):
    def test_packets_batch_samples_and_keep_pending_packet_until_sent(self):
        samples = SampleBatchBuffer()
        samples.push(12.5, 250.0)
        samples.push(12.6, 260.0)
        packet = samples.packet()

        decoded, flags = decode_sample_packet(packet)
        self.assertEqual(flags, 0)
        self.assertEqual([sample[0] for sample in decoded], [0, 1])
        self.assertAlmostEqual(decoded[0][1], 12.5)
        self.assertAlmostEqual(decoded[1][2], 260.0)
        self.assertEqual(samples.packet(), packet)

        samples.sent()
        self.assertIsNone(samples.packet())

    def test_overflow_drops_oldest_and_marks_packet(self):
        samples = SampleBatchBuffer(capacity=2)
        samples.push(1.0, 10.0)
        samples.push(2.0, 20.0)
        samples.push(3.0, 30.0)

        decoded, flags = decode_sample_packet(samples.packet())
        self.assertEqual(flags, 1)
        self.assertEqual([sample[0] for sample in decoded], [1, 2])
        samples.sent()

        samples.push(4.0, 40.0)
        decoded, flags = decode_sample_packet(samples.packet())
        self.assertEqual(flags, 0)
        self.assertEqual(decoded[0][0], 3)

    def test_skipped_samples_advance_sequence_without_marking_ble_overflow(self):
        samples = SampleBatchBuffer()
        samples.push(0.0, 0.0)
        samples.skip(3)
        samples.push(1.0, 10.0)

        decoded, flags = decode_sample_packet(samples.packet())
        self.assertEqual(flags, 0)
        self.assertEqual([sample[0] for sample in decoded], [0, 4])

    def test_rejects_malformed_packets(self):
        for packet in (b"", b"\x00\x00\x00\x00", b"\x00\x00\x01\x00"):
            with self.subTest(packet=packet):
                with self.assertRaises(ValueError):
                    decode_sample_packet(packet)


if __name__ == "__main__":
    unittest.main()
