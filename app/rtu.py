"""Modbus RTU master that runs through a WAGO 750-652 serial interface module.

Two layers:

* ``RtuMaster`` - builds/parses Modbus RTU frames (CRC16, exceptions, length
  prediction). It talks to any object with ``transact(frame, expected_len_fn,
  timeout) -> bytes``.
* ``Wago652Transport`` - moves raw bytes through the 750-652's process image
  using the module's serial-mode handshake.

750-652 process image, serial mode (48 byte setting; the 24 byte setting is the same with
D0..D21, so messages are sent and received in smaller chunks; the 8 byte setting is not supported):

    output (PO):  byte 0 = C0, byte 1 = C1, bytes 2..47 = D0..D45
    input  (PI):  byte 0 = S0, byte 1 = S1, bytes 2..47 = D0..D45

    C0: bit0 TR  transmit request (toggle to send)
        bit1 RA  receive acknowledge (toggle after reading)
        bit2 IR  initialization request
        bit3 SC  send continuous (1 = send buffer now)
        bit4-6 OL0..OL2 output length (low 3 bits)
    C1: bit0-2 OL3..OL5 output length (high 3 bits)
    S0: bit0 TA  transmit acknowledge (== TR when done)
        bit1 RR  receive request (!= RA when data available)
        bit2 IA  initialization acknowledge
        bit3-5 IL0..IL2 input length (low 3 bits)
        bit6 BUF_F input buffer (nearly) full
    S1: bit0-2 IL3..IL5 input length (high 3 bits)
        bit3 BUF_E transmit buffer empty, bit4 CTS,
        bit5 EPR parity error, bit6 EFR framing error, bit7 EOV overrun

The process-image bytes are packed two per Modbus register. WAGO couplers use
Intel byte order (byte 0 in the low byte of the first register); this is
configurable with ``byte_order`` in case your setup differs.

Serial line settings (baud rate, parity, RS-485 mode) are stored in the module
and set with WAGO-I/O-CHECK; they are not changed here.
"""
from __future__ import annotations

import struct
import time
from typing import Callable, Optional

from .modbus_tcp import ModbusTcpClient


class RtuError(Exception):
    pass


class RtuTimeout(RtuError):
    pass


class Rtu652Timeout(RtuTimeout):
    """The 750-652 itself did not follow the handshake (not a silent slave)."""


class RtuExceptionResponse(RtuError):
    def __init__(self, slave, function, code):
        self.slave, self.function, self.code = slave, function, code
        super().__init__(f"slave {slave} returned exception {code} for FC{function}")


def crc16(data: bytes) -> int:
    crc = 0xFFFF
    for b in data:
        crc ^= b
        for _ in range(8):
            crc = (crc >> 1) ^ 0xA001 if crc & 1 else crc >> 1
    return crc


def add_crc(frame: bytes) -> bytes:
    return frame + struct.pack("<H", crc16(frame))


def check_crc(frame: bytes) -> bool:
    return len(frame) >= 4 and crc16(frame[:-2]) == struct.unpack("<H", frame[-2:])[0]


def expected_response_length(request: bytes) -> Callable[[bytes], Optional[int]]:
    """Return fn(buffer) -> full response length, or None if not yet known."""
    fc = request[1]

    def fn(buf: bytes) -> Optional[int]:
        if len(buf) < 2:
            return None
        if buf[1] & 0x80:
            return 5
        if fc in (1, 2, 3, 4):
            return 5 + buf[2] if len(buf) >= 3 else None
        if fc in (5, 6, 15, 16):
            return 8
        return None
    return fn


class Wago652Transport:
    DATA_BYTES_OFFSET = 2

    def __init__(self, client: ModbusTcpClient, in_word: int, out_word: int, size_bytes: int = 48,
                 byte_order: str = "low_first", poll_interval: float = 0.005):
        self.client = client
        self.in_word, self.out_word = in_word, out_word
        self.size = size_bytes
        self.words = size_bytes // 2
        self.max_chunk = size_bytes - 2
        self.byte_order = byte_order
        self.poll = poll_interval
        self.out = bytearray(size_bytes)
        self.initialized = False
        self.log: list[str] = []

    # -- process image access ----------------------------------------------
    def _words_to_bytes(self, words) -> bytearray:
        b = bytearray()
        for w in words:
            if self.byte_order == "low_first":
                b += bytes((w & 0xFF, w >> 8))
            else:
                b += bytes((w >> 8, w & 0xFF))
        return b

    def _bytes_to_words(self, b: bytes) -> list[int]:
        words = []
        for i in range(0, len(b), 2):
            lo, hi = (b[i], b[i + 1]) if self.byte_order == "low_first" else (b[i + 1], b[i])
            words.append(lo | hi << 8)
        return words

    def read_input(self, full: bool = True) -> bytearray:
        n = self.words if full else 1
        return self._words_to_bytes(self.client.read_input_registers(self.in_word, n))

    def read_output_back(self) -> bytearray:
        from .wago import OUTPUT_READBACK_OFFSET
        return self._words_to_bytes(
            self.client.read_holding_registers(OUTPUT_READBACK_OFFSET + self.out_word, self.words))

    def _write_control(self):
        self.client.write_single_register(self.out_word, self._bytes_to_words(self.out[:2])[0])

    def _write_all(self):
        self.client.write_multiple_registers(self.out_word, self._bytes_to_words(self.out))

    @staticmethod
    def decode_status(s0: int, s1: int) -> dict:
        return {"TA": s0 & 1, "RR": s0 >> 1 & 1, "IA": s0 >> 2 & 1,
                "IL": (s0 >> 3 & 7) | (s1 & 7) << 3, "BUF_F": s0 >> 6 & 1,
                "BUF_E": s1 >> 3 & 1, "CTS": s1 >> 4 & 1, "EPR": s1 >> 5 & 1,
                "EFR": s1 >> 6 & 1, "EOV": s1 >> 7 & 1}

    def status(self) -> dict:
        b = self.read_input(full=False)
        d = self.decode_status(b[0], b[1])
        d["C0"], d["C1"], d["S0"], d["S1"] = self.out[0], self.out[1], b[0], b[1]
        return d

    # -- handshake ----------------------------------------------------------
    def _wait(self, cond, timeout: float, what: str) -> bytearray:
        end = time.monotonic() + timeout
        while True:
            b = self.read_input(full=False)
            if cond(b[0], b[1]):
                return b
            if time.monotonic() > end:
                raise Rtu652Timeout(f"750-652: timeout waiting for {what} "
                                    f"(S0=0x{b[0]:02X} S1=0x{b[1]:02X} C0=0x{self.out[0]:02X} "
                                    f"C1=0x{self.out[1]:02X}, {self.size} byte PI)")
            time.sleep(self.poll)

    def initialize(self, timeout: float = 2.0):
        with self.client.lock:
            self.out = bytearray(self.size)
            self.out[0] = 0x04  # IR
            self._write_all()
            self._wait(lambda s0, s1: s0 & 0x04, timeout, "IA after IR")
            self.out[0] = 0x00
            self._write_control()
            b = self._wait(lambda s0, s1: not s0 & 0x04, timeout, "IA cleared")
            # Align our toggle bits with the module's acknowledge bits.
            s0 = b[0]
            self.out[0] = (s0 & 0x01) | (s0 & 0x02)  # TR = TA, RA = RR
            self._write_control()
            self.initialized = True

    def flush_input(self, max_blocks: int = 32):
        for _ in range(max_blocks):
            b = self.read_input(full=False)
            if (b[0] >> 1 & 1) == (self.out[0] >> 1 & 1):
                return
            self.out[0] ^= 0x02  # acknowledge (discard)
            self._write_control()

    def send(self, data: bytes, timeout: float = 1.0):
        pos = 0
        while pos < len(data):
            chunk = data[pos:pos + self.max_chunk]
            pos += len(chunk)
            last = pos >= len(data)
            tr = self.out[0] & 0x01
            self._wait(lambda s0, s1: (s0 & 1) == tr, timeout, "TA == TR before send")
            n = len(chunk)
            self.out[2:2 + n] = chunk
            ra = self.out[0] & 0x02
            c0 = (tr ^ 1) | ra | ((n & 7) << 4) | (0x08 if last else 0)
            self.out[0], self.out[1] = c0, (n >> 3) & 7
            self._write_all()
            self._wait(lambda s0, s1, t=tr ^ 1: (s0 & 1) == t, timeout, "TA after TR toggle")

    def receive(self, expected_len: Callable[[bytes], Optional[int]], timeout: float = 1.0,
                gap: float = 0.15) -> bytes:
        buf = b""
        end = time.monotonic() + timeout
        last_rx = None
        while True:
            b = self.read_input(full=True)
            s0, s1 = b[0], b[1]
            if (s0 >> 1 & 1) != (self.out[0] >> 1 & 1):  # RR != RA -> data available
                n = (s0 >> 3 & 7) | (s1 & 7) << 3
                buf += bytes(b[2:2 + n])
                self.out[0] ^= 0x02
                self._write_control()
                last_rx = time.monotonic()
                need = expected_len(buf)
                if need is not None and len(buf) >= need:
                    return buf[:need]
                continue
            now = time.monotonic()
            if last_rx and now - last_rx > gap and expected_len(buf) is None:
                return buf
            if now > end:
                if buf:
                    raise RtuError(f"incomplete response ({len(buf)} bytes): {buf.hex(' ')}")
                raise RtuTimeout("no response from slave")
            time.sleep(self.poll)

    def transact(self, frame: bytes, expected_len, timeout: float = 1.0) -> bytes:
        with self.client.lock:
            if not self.initialized:
                self.initialize()
            try:
                self.flush_input()
                self.send(frame, timeout)
                return self.receive(expected_len, timeout)
            except Rtu652Timeout:
                # The handshake is out of step: start over with IR next time instead of
                # failing every following request at "TA == TR before send".
                self.initialized = False
                raise
            except RtuTimeout:
                raise
            except Exception:
                self.initialized = False
                raise


class RtuMaster:
    def __init__(self, transport, timeout: float = 1.0, retries: int = 1):
        self.transport = transport
        self.timeout = timeout
        self.retries = retries
        self.last_tx = b""
        self.last_rx = b""

    def execute(self, slave: int, pdu: bytes) -> bytes:
        frame = add_crc(bytes([slave]) + pdu)
        err: Exception | None = None
        for _ in range(self.retries + 1):
            self.last_tx, self.last_rx = frame, b""
            try:
                rx = self.transport.transact(frame, expected_response_length(frame), self.timeout)
            except RtuTimeout as e:
                err = e
                continue
            self.last_rx = rx
            if not check_crc(rx):
                err = RtuError(f"CRC error in response {rx.hex(' ')}")
                continue
            if rx[0] != slave:
                err = RtuError(f"response from wrong slave {rx[0]}")
                continue
            if rx[1] & 0x80:
                raise RtuExceptionResponse(slave, rx[1] & 0x7F, rx[2])
            return rx[1:-2]
        raise err  # type: ignore[misc]

    def read_holding_registers(self, slave, address, count) -> list[int]:
        r = self.execute(slave, struct.pack(">BHH", 3, address, count))
        return list(struct.unpack(f">{count}H", r[2:2 + 2 * count]))

    def read_input_registers(self, slave, address, count) -> list[int]:
        r = self.execute(slave, struct.pack(">BHH", 4, address, count))
        return list(struct.unpack(f">{count}H", r[2:2 + 2 * count]))

    def write_single_register(self, slave, address, value):
        self.execute(slave, struct.pack(">BHH", 6, address, value & 0xFFFF))

    def write_multiple_registers(self, slave, address, values):
        self.execute(slave, struct.pack(f">BHHB{len(values)}H", 16, address, len(values),
                                        2 * len(values), *[v & 0xFFFF for v in values]))

    def read_coils(self, slave, address, count) -> list[bool]:
        r = self.execute(slave, struct.pack(">BHH", 1, address, count))
        return [bool(r[2 + i // 8] >> (i % 8) & 1) for i in range(count)]

    def write_single_coil(self, slave, address, value: bool):
        self.execute(slave, struct.pack(">BHH", 5, address, 0xFF00 if value else 0))


def transport_for(client: ModbusTcpClient, module, byte_order: str = "low_first") -> Wago652Transport:
    """Build a transport for a scanned 750-652 Module, cached on the client."""
    cache = client.__dict__.setdefault("_rtu_transports", {})
    key = (module.position, module.in_word_offset, module.out_word_offset, module.in_words, byte_order)
    t = cache.get(key)
    if t is None:
        if module.in_words * 2 < 24:
            raise RtuError(f"750-652 #{module.position} uses an {module.in_words * 2} byte process image; "
                           "RS-485 through the tester needs the 24 or 48 byte setting (WAGO-I/O-CHECK)")
        t = Wago652Transport(client, module.in_word_offset, module.out_word_offset,
                             module.in_words * 2, byte_order)
        cache[key] = t
    return t
