import struct


_SAMPLE_FORMAT = "<Hff"
_SAMPLE_SIZE = struct.calcsize(_SAMPLE_FORMAT)
_SEQUENCE_MASK = 0x7FFF
_FLAG_OVERFLOW = 0x8000


class SampleBatchBuffer:
    def __init__(self, capacity=64):
        if capacity < 1:
            raise ValueError("Sample buffer capacity must be positive")
        self._capacity = capacity
        self._samples = []
        self._next_sequence = 0
        self._pending = None
        self._overflow_generation = 0
        self._reported_overflow_generation = 0

    def __len__(self):
        pending_count = self._pending[1] if self._pending is not None else 0
        return len(self._samples) + pending_count

    def clear(self):
        self._samples.clear()
        self._pending = None
        self._reported_overflow_generation = self._overflow_generation

    def push(self, voltage, current):
        sequence = self._next_sequence
        self._next_sequence = (sequence + 1) & _SEQUENCE_MASK
        if len(self) >= self._capacity:
            if not self._samples:
                self._overflow_generation += 1
                return
            self._samples.pop(0)
            self._overflow_generation += 1
        self._samples.append((sequence, voltage, current))

    def skip(self, count):
        if count <= 0:
            return
        self._next_sequence = (self._next_sequence + count) & _SEQUENCE_MASK

    def packet(self, max_payload=20):
        if self._pending is not None:
            return self._pending[0]
        max_count = max_payload // _SAMPLE_SIZE
        if not self._samples or max_count < 1:
            return None

        count = min(max_count, len(self._samples))
        samples = self._samples[:count]
        del self._samples[:count]
        overflow = self._overflow_generation > self._reported_overflow_generation
        payload = bytearray()
        for index, (sequence, voltage, current) in enumerate(samples):
            if index == 0 and overflow:
                sequence |= _FLAG_OVERFLOW
            payload.extend(struct.pack(_SAMPLE_FORMAT, sequence, voltage, current))
        self._pending = (
            bytes(payload), count, self._overflow_generation if overflow else None
        )
        return self._pending[0]

    def sent(self):
        if self._pending is None:
            return
        _, _, overflow_generation = self._pending
        self._pending = None
        if overflow_generation is not None:
            self._reported_overflow_generation = overflow_generation


def decode_sample_packet(packet):
    if not packet or len(packet) % _SAMPLE_SIZE:
        raise ValueError("Sample packet has an invalid length")
    samples = []
    flags = 0
    for offset in range(0, len(packet), _SAMPLE_SIZE):
        sequence, voltage, current = struct.unpack(
            _SAMPLE_FORMAT, packet[offset:offset + _SAMPLE_SIZE]
        )
        if offset == 0 and sequence & _FLAG_OVERFLOW:
            flags |= 1
        samples.append((sequence & _SEQUENCE_MASK, voltage, current))
    return samples, flags
