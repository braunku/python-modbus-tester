"""Simulator for WAGO 750-362 nodes with a 750-652 and three Modbus RTU fans.

Starts N simulated nodes on consecutive TCP ports (default 5020...). Each node
answers the 750-362 Modbus register map and emulates the 750-652 serial-mode
handshake with RTU fan drives behind it. A few nodes get injected faults so the
punch list has something to show.

    python -m simulator.sim --nodes 5 --base-port 5020
"""
from __future__ import annotations

import argparse
import asyncio
import math
import random
import struct
import threading
import time

from app.catalog import build_process_image, decode_module
from app.rtu import add_crc, check_crc

REBOOT_S = 4.0                       # simulated restart time after a software reset


# Same layout as config/default_profile.yaml
LAYOUT = [
    0x8801,  # DI8   (e.g. 750-430)
    0x8801,  # DI8
    0x8802,  # DO8   (e.g. 750-530)
    461,     # 2AI Pt100
    461,     # 2AI Pt100
    455,     # 4AI 4-20 mA
    559,     # 4AO 0-10 V
    652,     # serial interface
]

FAULTS = {
    # node index (0-based) -> faults
    1: {"fan_max_rpm": {3: 2100}},                 # fan 3 too slow
    2: {"fan_dead": {2}},                          # fan 2 not answering
    3: {"open_rtd": (5, 1), "open_420": (6, 2), "leak": True},  # PT3 open, return-pressure wire broken, leak
    4: {"layout_swap": True},                      # two modules swapped
    5: {"kbus_error": (4, 6)},                     # I/O LED blink code 4-6: K-bus broken after module 6
}


class Fan:
    """ebm-papst style EC fan: speed set by 0-10 V (from an AO), monitored over RTU."""
    MAX_RPM = 3000

    def __init__(self, slave, limit_rpm=None):
        self.slave = slave
        self.limit = limit_rpm           # fault injection: cannot exceed this speed
        self.hr = {0xD119: self.MAX_RPM, 0xD100: slave, 0xD101: 0, 0xD106: 0}
        self.command = 0.0               # 0..1 from the analog output
        self.rpm = 0.0

    def tick(self, dt):
        target = self.command * self.MAX_RPM
        if self.command < 0.05:
            target = 0.0
        if self.limit:
            target = min(target, self.limit)
        self.rpm += (target - self.rpm) * min(1.0, dt / 2.0)

    def input_register(self, a):
        rpm = max(0.0, self.rpm + (random.uniform(-6, 6) if self.rpm > 20 else 0))
        limited = bool(self.limit and self.command * self.MAX_RPM > self.limit)
        return {
            0xD000: 0x0013,
            0xD010: min(0xFFFF, int(rpm / self.MAX_RPM * 64000)),
            0xD011: 0,
            0xD012: 0x0004 if limited else 0,          # P_Limit when it cannot reach speed
            0xD013: 0, 0xD014: 0,
            0xD015: 38, 0xD016: 44, 0xD017: 41,
            0xD018: 1,
            0xD019: int(min(1.0, self.command) * 65535),
            0xD01A: int(self.command * 64000),
            0xD01C: 1,
            0xD027: int((rpm / self.MAX_RPM) ** 3 * 480),
            0xD028: 0,
            0xD02D: int(rpm),
        }.get(a)


class SerialModule:
    """750-652 in serial mode, 48 byte process image."""

    def __init__(self, fans: dict[int, Fan], size=48):
        self.size = size
        self.fans = fans
        self.pi = bytearray(size)   # S0, S1, D0..
        self.tx = bytearray()
        self.rx = bytearray()
        self.pending: list[tuple[float, bytes]] = []
        self.last_ctrl = 0

    def update(self, po: bytes):
        c0, c1 = po[0], po[1]
        s0 = self.pi[0]
        if c0 & 0x04:                       # IR
            self.tx.clear(); self.rx.clear(); self.pending.clear()
            self.pi[0] = 0x04               # IA, TA=0, RR=0
            self.pi[1] = 0x08               # BUF_E
            return
        if s0 & 0x04:
            self.pi[0] &= ~0x04 & 0xFF
            s0 = self.pi[0]
        tr, ta = c0 & 1, s0 & 1
        if tr != ta:
            n = (c0 >> 4 & 7) | (c1 & 7) << 3
            self.tx += po[2:2 + n]
            self.pi[0] = (self.pi[0] & ~1) | tr
            if c0 & 0x08:                   # SC: send buffer
                frame, self.tx = bytes(self.tx), bytearray()
                self.pending.append((time.monotonic() + 0.015, frame))

    def tick(self, po: bytes):
        now = time.monotonic()
        for item in list(self.pending):
            if item[0] <= now:
                self.pending.remove(item)
                resp = self.handle_rtu(item[1])
                if resp:
                    self.rx += resp
        ra, rr = po[0] >> 1 & 1, self.pi[0] >> 1 & 1
        if ra == rr and self.rx:
            n = min(len(self.rx), self.size - 2)
            self.pi[2:2 + n] = self.rx[:n]
            del self.rx[:n]
            s0 = self.pi[0] & ~(0x38 | 0x02) & 0xFF
            self.pi[0] = s0 | ((n & 7) << 3) | ((rr ^ 1) << 1)
            self.pi[1] = (self.pi[1] & ~7 & 0xFF) | (n >> 3 & 7)

    def handle_rtu(self, frame: bytes):
        if len(frame) < 4 or not check_crc(frame):
            return None
        fan = self.fans.get(frame[0])
        if fan is None:
            return None
        fc = frame[1]
        try:
            if fc in (3, 4):
                addr, cnt = struct.unpack(">HH", frame[2:6])
                regs = [fan.hr.get(a) if fc == 3 else fan.input_register(a) for a in range(addr, addr + cnt)]
                if None in regs or not 1 <= cnt <= 37:
                    return add_crc(bytes([fan.slave, fc | 0x80, 2]))
                return add_crc(bytes([fan.slave, fc, 2 * cnt]) + struct.pack(f">{cnt}H", *regs))
            if fc == 6:
                addr, val = struct.unpack(">HH", frame[2:6])
                fan.hr[addr] = val
                return add_crc(frame[:6])
        except (IndexError, struct.error):
            return add_crc(bytes([fan.slave, fc | 0x80, 3]))
        return add_crc(bytes([fan.slave, fc | 0x80, 1]))


RTD_OPEN = {"rtd": 8500, "rtd_150": 1500}   # raw value of an open RTD channel (850.0 / 150.0 degC)

DEFAULT_FAN_AO = {1: (7, 2), 2: (7, 3), 3: (7, 4)}   # fan slave -> (AO module position, channel)


def key_to_code(key: str) -> int:
    """'DI8' / 'DO4' / 'DIO2' / '750-461' -> module ID word as the coupler reports it."""
    k = key.strip().upper()
    for prefix, bits in (("DIO", 3), ("DI", 1), ("DO", 2)):
        if k.startswith(prefix) and k[len(prefix):].isdigit():
            n = int(k[len(prefix):])
            if not 1 <= n <= 32:
                raise ValueError(f"{key}: channel count must be 1..32")
            return 0x8000 | n << 8 | bits
    if k.startswith("750-") and k[4:].isdigit():
        return int(k[4:])
    raise ValueError(f"unknown module '{key}' (use DI8, DO8, 750-461, ...)")


class Node:
    def __init__(self, index: int, layout=None, fan_ao=None, serial_bytes: int = 48):
        self.index = index
        self.faults = FAULTS.get(index, {})
        layout = list(layout or LAYOUT)
        if self.faults.get("layout_swap") and len(layout) >= 6:
            layout[3], layout[5] = layout[5], layout[3]
        self.codes = layout
        ov = {} if serial_bytes == 48 else {"750-652": {"in_words": serial_bytes // 2, "out_words": serial_bytes // 2}}
        self.modules = [decode_module(i + 1, c, ov) for i, c in enumerate(layout)]
        self.img = build_process_image(self.modules)
        self.inp = [0] * max(1, self.img["total_in_words"])
        self.out = [0] * max(1, self.img["total_out_words"])
        self.reboot_until = 0.0          # software reset (0x2040): offline until then
        self.fan_ao = dict(fan_ao or DEFAULT_FAN_AO)
        fans = {}
        for s in sorted({1, 2, 3} | set(self.fan_ao)):
            n = s - 10 if 11 <= s <= 19 else s          # fault scenarios name fan n: slave n or 10+n
            if n in self.faults.get("fan_dead", set()):
                continue
            fans[s] = Fan(s, self.faults.get("fan_max_rpm", {}).get(n))
        self.fans = fans
        self.serial = {m.position: SerialModule(fans, m.in_words * 2) for m in self.modules if m.code == 652}
        self.t0 = time.monotonic()
        self.last = self.t0
        self.cooling = 0.0      # degC pulled down by the fans (first-order lag)
        self.pump = 0.0         # 0..1 pressure build-up while the pump output is on

    # -- helpers for the image ---------------------------------------------
    def _set_bit(self, base, idx, val):
        w, b = base + idx // 16, idx % 16
        self.inp[w] = (self.inp[w] | (1 << b)) if val else (self.inp[w] & ~(1 << b))

    def _do(self, idx):
        w = self.img["analog_out_words"] + idx // 16
        return bool(self.out[w] >> (idx % 16) & 1)

    @staticmethod
    def _pi_bytes(words):
        b = bytearray()
        for w in words:
            b += bytes((w & 0xFF, w >> 8))
        return bytes(b)

    def _module(self, pos):
        return self.modules[pos - 1] if 1 <= pos <= len(self.modules) else None

    def tick(self):
        now = time.monotonic()
        dt, self.last = now - self.last, now
        t = now - self.t0
        for slave, f in self.fans.items():
            pos, ch = self.fan_ao.get(slave, (0, 0))
            ao = self._module(pos)
            if ao is not None and ao.out_words and 1 <= ch <= ao.out_words:
                f.command = max(0, min(32767, self.out[ao.out_word_offset + ch - 1])) / 32767
            f.tick(dt)
        a_in = self.img["analog_in_words"]
        # simple plant model: fans cool the water/air, the pump (first DO module ch2) builds pressure
        fan_frac = (sum(f.rpm for f in self.fans.values()) / (len(self.fans) * Fan.MAX_RPM)) if self.fans else 0.0
        self.cooling += (4.0 * fan_frac - self.cooling) * min(1.0, dt / 4.0)
        dom = next((m for m in self.modules if m.out_bits >= 2), None)
        pump_on = self._do(dom.do_offset + 1) if dom else False
        self.pump += ((1.0 if pump_on else 0.0) - self.pump) * min(1.0, dt / 1.5)
        temp_n = 0
        for m in self.modules:
            if m.kind == "AI":
                temperature = m.diag in RTD_OPEN or m.scaling.get("scale") == 0.1
                for ch in range(m.in_words):
                    fault = (m.position, ch + 1)
                    if temperature:
                        temp_n += 1
                        temp = 21.5 + temp_n * 2.0 + 0.3 * math.sin(t / 7 + temp_n) - self.cooling
                        raw = int(temp * 10) & 0xFFFF
                        if self.faults.get("open_rtd") == fault and m.diag in RTD_OPEN:
                            raw = RTD_OPEN[m.diag]  # WAGO RTD: open sensor -> value held at the range top
                    else:
                        frac = 0.20 + 0.15 * self.pump - 0.04 * ch + 0.005 * math.sin(t / 3 + ch)
                        raw = int(frac * 32767)
                        if m.diag == "lowbits_4_20":
                            raw &= ~0x7           # lower 3 bits carry status on WAGO 4-20 mA modules
                            if self.faults.get("open_420") == fault:
                                raw = 0x0003      # below 4 mA / wire break: B0 + B1 set
                    self.inp[m.in_word_offset + ch] = raw
            elif m.code == 652:
                po = self._pi_bytes(self.out[m.out_word_offset:m.out_word_offset + m.out_words])
                sm = self.serial[m.position]
                sm.update(po)
                sm.tick(po)
                for i in range(m.in_words):
                    self.inp[m.in_word_offset + i] = sm.pi[2 * i] | sm.pi[2 * i + 1] << 8
        # Digital inputs: first DI module = status inputs (leak, breaker OK, door closed);
        # second DI module ch1 = feedback of the first DO module ch2
        di = [m for m in self.modules if m.in_bits]
        if di:
            m1 = di[0]
            states = [bool(self.faults.get("leak")), True, True]
            for i, v in enumerate(states[:m1.in_bits]):
                self._set_bit(a_in, m1.di_offset + i, v)
        if len(di) > 1:
            dom = next((m for m in self.modules if m.out_bits >= 2), None)
            if dom:
                self._set_bit(a_in, di[1].di_offset, self._do(dom.do_offset + 1))

    # -- Modbus -------------------------------------------------------------
    def holding(self, addr, cnt):
        if 0x2030 <= addr <= 0x2033:   # multi-word module description registers
            block = [362] + self.codes if addr == 0x2030 else []
            if addr == 0x2030:
                block = block[:65]
            return (block + [0] * cnt)[:cnt]
        regs = []
        for a in range(addr, addr + cnt):
            if a < 0x100:
                regs.append(self.inp[a] if a < len(self.inp) else 0)
            elif 0x200 <= a < 0x300:
                i = a - 0x200
                regs.append(self.out[i] if i < len(self.out) else 0)
            elif a == 0x1000:
                regs.append(0)
            elif a in (0x1020, 0x1021):
                err = self.faults.get("kbus_error", (0, 0))
                regs.append(err[0] if a == 0x1020 else err[1])
            elif a == 0x1022:
                regs.append(self.img["analog_out_words"] * 16)
            elif a == 0x1023:
                regs.append(self.img["analog_in_words"] * 16)
            elif a == 0x1024:
                regs.append(self.img["digital_out_bits"])
            elif a == 0x1025:
                regs.append(self.img["digital_in_bits"])
            elif 0x2010 <= a <= 0x2014:
                regs.append({0x2010: 2, 0x2011: 750, 0x2012: 362, 0x2013: 1, 0x2014: 4}[a])
            else:
                regs.append(0)
        return regs

    def handle(self, pdu: bytes) -> bytes:
        fc = pdu[0]
        try:
            if fc in (1, 2):
                addr, cnt = struct.unpack(">HH", pdu[1:5])
                bits = []
                for a in range(addr, addr + cnt):
                    if fc == 1 and a >= 0x200:
                        bits.append(self._do(a - 0x200))
                    else:
                        idx = a if a < 0x200 else a - 0x200
                        w = self.img["analog_in_words"] + idx // 16
                        bits.append(bool(self.inp[w] >> (idx % 16) & 1) if w < len(self.inp) else False)
                data = bytearray((cnt + 7) // 8)
                for i, v in enumerate(bits):
                    if v:
                        data[i // 8] |= 1 << (i % 8)
                return bytes([fc, len(data)]) + data
            if fc == 3:
                addr, cnt = struct.unpack(">HH", pdu[1:5])
                regs = self.holding(addr, cnt)
                return bytes([fc, 2 * cnt]) + struct.pack(f">{cnt}H", *regs)
            if fc == 4:
                addr, cnt = struct.unpack(">HH", pdu[1:5])
                regs = [self.inp[a] if a < len(self.inp) else 0 for a in range(addr, addr + cnt)]
                return bytes([fc, 2 * cnt]) + struct.pack(f">{cnt}H", *regs)
            if fc == 5:
                addr, val = struct.unpack(">HH", pdu[1:5])
                self._write_coil(addr, val == 0xFF00)
                return pdu[:5]
            if fc == 15:
                addr, cnt, _bc = struct.unpack(">HHB", pdu[1:6])
                data = pdu[6:]
                for i in range(cnt):
                    self._write_coil(addr + i, bool(data[i // 8] >> (i % 8) & 1))
                return pdu[:5]
            if fc == 6:
                addr, val = struct.unpack(">HH", pdu[1:5])
                self._write_reg(addr, val)
                self.tick()
                return pdu[:5]
            if fc == 16:
                addr, cnt, _bc = struct.unpack(">HHB", pdu[1:6])
                vals = struct.unpack(f">{cnt}H", pdu[6:6 + 2 * cnt])
                for i, v in enumerate(vals):
                    self._write_reg(addr + i, v)
                self.tick()
                return pdu[:5]
        except struct.error:
            return bytes([fc | 0x80, 3])
        return bytes([fc | 0x80, 1])

    def _write_coil(self, addr, val):
        if addr >= 0x200:
            addr -= 0x200
        w = self.img["analog_out_words"] + addr // 16
        if w < len(self.out):
            self.out[w] = (self.out[w] | (1 << (addr % 16))) if val else (self.out[w] & ~(1 << (addr % 16)))

    def _write_reg(self, addr, val):
        if addr == 0x2040 and val in (0x55AA, 0xAA55):     # software reset
            self.out[:] = [0] * len(self.out)
            self.reboot_until = time.time() + REBOOT_S
            return
        if 0x200 <= addr < 0x300:
            addr -= 0x200
        if addr < len(self.out):
            self.out[addr] = val


def _handler(node: Node):
    async def client(reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            while True:
                if time.time() < node.reboot_until:       # restarting: refuse the connection
                    return
                hdr = await reader.readexactly(7)
                tid, pid, length, unit = struct.unpack(">HHHB", hdr)
                pdu = await reader.readexactly(length - 1)
                resp = node.handle(pdu)
                if time.time() < node.reboot_until:       # reset: drops the link without an answer
                    return
                writer.write(struct.pack(">HHHB", tid, pid, len(resp) + 1, unit) + resp)
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            pass
        finally:
            writer.close()
    return client


async def serve_node(node: Node, port: int):
    server = await asyncio.start_server(_handler(node), "0.0.0.0", port)
    async with server:
        await server.serve_forever()


async def ticker(nodes):
    while True:
        for n in nodes:
            n.tick()
        await asyncio.sleep(0.01)


async def main_async(count, base_port):
    nodes = [Node(i) for i in range(count)]
    for i in range(count):
        extra = f"  faults: {FAULTS[i]}" if i in FAULTS else ""
        print(f"Simulated 750-362 node {i + 1:02d} on port {base_port + i}{extra}", flush=True)
    await asyncio.gather(ticker(nodes), *(serve_node(n, base_port + i) for i, n in enumerate(nodes)))


# ---- embedded mode: the web app starts simulated nodes on demand --------------
_emb_lock = threading.Lock()
_emb = {"loop": None, "nodes": [], "ports": {}, "servers": [], "config": lambda: (None, None)}


def configure_embedded(provider):
    """provider() -> (layout codes or None, fan_ao dict or None); read each time a node starts."""
    _emb["config"] = provider


def reset_embedded():
    """Stop all embedded simulated nodes; they restart (with the current layout) on next use."""
    with _emb_lock:
        loop = _emb["loop"]
        for srv in _emb["servers"]:
            if loop:
                loop.call_soon_threadsafe(srv.close)
        _emb["servers"].clear()
        _emb["nodes"].clear()
        _emb["ports"].clear()


def embedded_port(index: int) -> int:
    """Start (once) simulated node `index` inside this process; return its localhost port.

    index 0 is a healthy node; 1-4 have the faults listed in FAULTS.
    """
    with _emb_lock:
        if index in _emb["ports"]:
            return _emb["ports"][index]
        if _emb["loop"] is None:
            loop = asyncio.new_event_loop()
            threading.Thread(target=loop.run_forever, daemon=True, name="sim-nodes").start()
            asyncio.run_coroutine_threadsafe(ticker(_emb["nodes"]), loop)
            _emb["loop"] = loop
        layout, fan_ao = _emb["config"]()
        node = Node(index, layout, fan_ao)

        async def start():
            server = await asyncio.start_server(_handler(node), "127.0.0.1", 0)
            _emb["servers"].append(server)
            return server.sockets[0].getsockname()[1]

        port = asyncio.run_coroutine_threadsafe(start(), _emb["loop"]).result(5)
        _emb["nodes"].append(node)
        _emb["ports"][index] = port
        return port


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--nodes", type=int, default=5)
    ap.add_argument("--base-port", type=int, default=5020)
    a = ap.parse_args()
    asyncio.run(main_async(a.nodes, a.base_port))


if __name__ == "__main__":
    main()
