"""Small, dependency-free Modbus TCP client (thread safe, auto-reconnect)."""
from __future__ import annotations

import socket
import struct
import threading
import time


class ModbusError(Exception):
    pass


class ModbusExceptionResponse(ModbusError):
    NAMES = {1: "illegal function", 2: "illegal data address", 3: "illegal data value",
             4: "slave device failure", 6: "slave device busy"}

    def __init__(self, function: int, code: int):
        self.function, self.code = function, code
        super().__init__(f"Modbus exception {code} ({self.NAMES.get(code, 'unknown')}) on FC{function}")


import re

# "simulate", "simulate2", "simulate:2", "simulate-2" - but NOT a host name such as "simulator:5020"
SIM_ADDRESS = re.compile(r"^simulate(?:[-:]?\d+)?$", re.IGNORECASE)


def is_simulated(address: str) -> bool:
    return bool(SIM_ADDRESS.match(address.strip()))


def simulated_index(address: str) -> int:
    """'simulate' -> 0 (healthy node); 'simulate2'/'simulate:2'/'simulate-2' -> scenario 2 (index 1)."""
    digits = "".join(ch for ch in address if ch.isdigit())
    return max(0, int(digits) - 1) if digits else 0


def parse_address(address: str, default_port: int = 502) -> tuple[str, int]:
    address = address.strip()
    if is_simulated(address):
        from simulator.sim import embedded_port   # lazy: only needed in simulation mode
        return "127.0.0.1", embedded_port(simulated_index(address))
    if address.count(":") == 1:
        host, port = address.split(":")
        return host, int(port)
    return address, default_port


class ModbusTcpClient:
    def __init__(self, host: str, port: int = 502, unit: int = 1, timeout: float = 2.0):
        self.host, self.port, self.unit, self.timeout = host, port, unit, timeout
        self._sock: socket.socket | None = None
        self._tid = 0
        self.lock = threading.RLock()     # also used by callers for multi-step transactions
        self.last_used = time.time()

    # -- connection -------------------------------------------------------
    def connect(self):
        if self._sock is None:
            s = socket.create_connection((self.host, self.port), timeout=self.timeout)
            s.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            s.settimeout(self.timeout)
            self._sock = s

    def close(self):
        with self.lock:
            if self._sock is not None:
                try:
                    self._sock.close()
                finally:
                    self._sock = None

    def _recv_exact(self, n: int) -> bytes:
        buf = b""
        while len(buf) < n:
            chunk = self._sock.recv(n - len(buf))
            if not chunk:
                raise ConnectionError("connection closed by peer")
            buf += chunk
        return buf

    def request(self, pdu: bytes) -> bytes:
        with self.lock:
            self.last_used = time.time()
            for attempt in (1, 2):
                try:
                    self.connect()
                    self._tid = (self._tid + 1) & 0xFFFF
                    mbap = struct.pack(">HHHB", self._tid, 0, len(pdu) + 1, self.unit)
                    self._sock.sendall(mbap + pdu)
                    while True:
                        hdr = self._recv_exact(7)
                        tid, _pid, length, _unit = struct.unpack(">HHHB", hdr)
                        body = self._recv_exact(length - 1)
                        if tid == self._tid:
                            break  # skip stale replies from a timed-out request
                    break
                except (OSError, ConnectionError) as e:
                    self.close()
                    if attempt == 2:
                        raise ModbusError(f"{self.host}:{self.port} - {e}") from e
            if body[0] & 0x80:
                raise ModbusExceptionResponse(body[0] & 0x7F, body[1])
            if body[0] != pdu[0]:
                raise ModbusError("function code mismatch in response")
            return body

    # -- functions --------------------------------------------------------
    def _read_bits(self, fc: int, address: int, count: int) -> list[bool]:
        out: list[bool] = []
        while count > 0:
            n = min(count, 2000)
            body = self.request(struct.pack(">BHH", fc, address, n))
            data = body[2:2 + body[1]]
            out += [bool(data[i // 8] >> (i % 8) & 1) for i in range(n)]
            address += n
            count -= n
        return out

    def _read_regs(self, fc: int, address: int, count: int) -> list[int]:
        out: list[int] = []
        while count > 0:
            n = min(count, 125)
            body = self.request(struct.pack(">BHH", fc, address, n))
            out += list(struct.unpack(f">{n}H", body[2:2 + 2 * n]))
            address += n
            count -= n
        return out

    def read_coils(self, address, count):
        return self._read_bits(1, address, count)

    def read_discrete_inputs(self, address, count):
        return self._read_bits(2, address, count)

    def read_holding_registers(self, address, count):
        return self._read_regs(3, address, count)

    def read_input_registers(self, address, count):
        return self._read_regs(4, address, count)

    def write_single_coil(self, address, value: bool):
        self.request(struct.pack(">BHH", 5, address, 0xFF00 if value else 0))

    def write_single_register(self, address, value: int):
        self.request(struct.pack(">BHH", 6, address, value & 0xFFFF))

    def write_multiple_registers(self, address, values: list[int]):
        while values:
            chunk, values = values[:123], values[123:]
            self.request(struct.pack(f">BHHB{len(chunk)}H", 16, address, len(chunk),
                                     2 * len(chunk), *[v & 0xFFFF for v in chunk]))
            address += len(chunk)

    def write_multiple_coils(self, address, values: list[bool]):
        n = len(values)
        data = bytearray((n + 7) // 8)
        for i, v in enumerate(values):
            if v:
                data[i // 8] |= 1 << (i % 8)
        self.request(struct.pack(">BHHB", 15, address, n, len(data)) + bytes(data))


class ConnectionPool:
    """One persistent TCP connection per node; the coupler only allows a few."""

    def __init__(self, timeout: float = 2.0):
        self.timeout = timeout
        self._clients: dict[str, ModbusTcpClient] = {}
        self._lock = threading.Lock()

    def get(self, address: str) -> ModbusTcpClient:
        host, port = parse_address(address)
        key = f"{host}:{port}"
        with self._lock:
            c = self._clients.get(key)
            if c is None:
                c = ModbusTcpClient(host, port, timeout=self.timeout)
                self._clients[key] = c
            return c

    def close_idle(self, max_idle: float = 120.0):
        now = time.time()
        with self._lock:
            for key, c in list(self._clients.items()):
                if now - c.last_used > max_idle:
                    c.close()
                    del self._clients[key]
