"""Group page: fleet-wide fan speed overview and one master fan speed for every node.

* Status: for every node in the fleet, whether it answers, the read-back of channel 1 of its
  0-10 V output module, and the actual speed of each fan in the profile (read with the
  speed-only ebm-papst model through the node's 750-652).
* Master: writes one 0-10 V value to channel 1 of the 0-10 V output module on every node.
"""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Callable, Optional

from . import wago
from .catalog import KIND_AO, Module
from .fans import FanReader
from .modbus_tcp import ModbusError
from .rtu import RtuError, RtuMaster, transport_for

SIMPLE_MODEL = "ebmpapst-simple"
MASTER_CHANNEL = 0          # channel 1 of the module (0-based)
MAX_WORKERS = 25


DEFAULT_FAN_AO = [{"module": 6, "channel": 1}, {"module": 6, "channel": 2}, {"module": 6, "channel": 3}]


def _is_0_10v(m: Module) -> bool:
    s = m.scaling or {}
    return (m.kind == KIND_AO and m.unit == "V" and not s.get("signed") and not s.get("eng_zero")
            and s.get("eng_full") == 10.0)


def master_ao_module(sc: wago.NodeScan) -> Optional[Module]:
    """First 0-10 V analog output module on the node (e.g. 750-559, 750-550)."""
    for m in sc.modules:
        if _is_0_10v(m) and m.out_words > MASTER_CHANNEL:
            return m
    return None


def fan_output(sc: wago.NodeScan, pt: dict) -> tuple[Module, int]:
    """The 0-10 V output (module, 0-based channel) of one fan. ValueError with a readable reason."""
    mod, ch = pt["module"], pt["channel"]
    m = next((x for x in sc.modules if x.position == mod), None)
    if m is None:
        raise ValueError(f"no module {mod} on this node")
    if not _is_0_10v(m):
        raise ValueError(f"module {mod} ({m.key}) is not a 0-10 V output")
    if ch > m.out_words:
        raise ValueError(f"module {mod} ({m.key}) has no channel {ch}")
    return m, ch - 1


def _full(m: Module) -> int:
    return int((m.scaling or {}).get("raw_full") or 0x7FFF)


def raw_to_volts(raw: int, m: Module) -> float:
    return round(max(0, min(raw, _full(m))) / _full(m) * 10.0, 2)


def volts_to_raw(volts: float, m: Module) -> int:
    return int(round(max(0.0, min(10.0, volts)) / 10.0 * _full(m)))


# Last good fan readings, kept across polls: a slow or missed RS-485 answer shows the last value
# (with its age) instead of "no answer" until the fan has been failing for longer than fan_hold_s.
_last: dict[tuple, dict] = {}       # (address, slave) -> {"rpm", "max_rpm", "t"}
_max_rpm: dict[tuple, float] = {}   # (address, slave) -> max. speed (read once; it does not change)
_fail_since: dict[tuple, float] = {}  # (address, slave) -> first failed read after the last good one
_stats: dict[tuple, dict] = {}      # (address, slave) -> {"ok": n, "fail": n} Modbus reads


def reset_counters():
    _stats.clear()


def forget_fans(address: str):
    """Node went offline: read the max. speed again when it is back (it may be other fans)."""
    for k in [k for k in _max_rpm if k[0] == address]:
        _max_rpm.pop(k, None)


def _read_fan(reader: FanReader, model: dict, key: tuple, slave: int) -> tuple:
    """(rpm, max_rpm, error). Reads only the speed register once the max. speed is known."""
    sp_key = model["speed_point"]
    sp = model["points"][sp_key]
    mx = _max_rpm.get(key)
    if mx is None:
        r = reader.read(slave, ([sp["ref"]] if sp.get("ref") else []) + [sp_key])
        ref = r.get(sp["ref"], {}) if sp.get("ref") else {}
        if ref.get("value"):
            _max_rpm[key] = ref["value"]
        return r[sp_key].get("value"), ref.get("value"), r[sp_key].get("error")
    raw, errors = reader._read_raw(slave, [sp_key])
    addr = (sp.get("type", "input"), int(sp["register"]))
    if addr not in raw:
        return None, mx, errors.get(addr, "not read")
    v = raw[addr]
    if sp.get("kind") == "relative":
        return round(v / float(sp.get("full_scale", 64000)) * mx, 1), mx, None
    return float(v) * float(sp.get("scale", 1)), mx, None


def _fan_speeds(client, sc: wago.NodeScan, profile, model: dict, fan_ids: list[int],
                address: str = "", hold_s: float = 300, delay_s: float = 0) -> list[dict]:
    """Read the fans one after another (one RS-485 line, one request at a time), with a pause of
    delay_s between them. t_read = time of the value shown (epoch s), for the "seconds since" counter."""
    fans = profile.fans
    out = [{"name": f"Fan {i + 1}", "slave": sid, "rpm": None, "max_rpm": None, "error": None,
            "stale": False, "age": None, "t_read": None, "ok": 0, "fail": 0} for i, sid in enumerate(fan_ids)]
    if not out:
        return out

    def finish(f, rpm, mx, err, attempted=True):
        key, now = (address, f["slave"]), time.time()
        st = _stats.setdefault(key, {"ok": 0, "fail": 0})
        if attempted:
            st["ok" if rpm is not None else "fail"] += 1
        f.update(ok=st["ok"], fail=st["fail"])
        if rpm is not None:
            f.update(rpm=rpm, max_rpm=mx, error=None, age=0, t_read=now)
            _last[key] = {"rpm": rpm, "max_rpm": mx, "t": now}
            _fail_since.pop(key, None)
            return
        f["error"] = err
        failing_for = now - _fail_since.setdefault(key, now)
        last = _last.get(key)
        if last and failing_for <= hold_s:              # keep showing the last good value
            f.update(rpm=last["rpm"], max_rpm=last["max_rpm"], stale=True, age=round(now - last["t"], 1),
                     t_read=last["t"])

    serial = sc.serial_modules()
    if len(serial) < fans.serial_module:
        for f in out:
            finish(f, None, None, "no 750-652 in this node")
        return out
    try:
        t = transport_for(client, serial[fans.serial_module - 1], fans.byte_order)
    except RtuError as e:
        for f in out:
            finish(f, None, None, str(e))
        return out
    reader = FanReader(RtuMaster(t, timeout=profile.fans.rtu_timeout_s, retries=0), model)
    module_error = None
    for i, f in enumerate(out):
        if module_error:                       # the 652 itself is not answering: don't wait per fan
            finish(f, None, None, module_error, attempted=False)
            continue
        if i and delay_s > 0:
            time.sleep(delay_s)                # give the RS-485 line / fans a pause between reads
        try:
            rpm, mx, err = _read_fan(reader, model, (address, f["slave"]), f["slave"])
        except (RtuError, ModbusError, OSError) as e:
            rpm, mx, err = None, None, str(e)
        finish(f, rpm, mx, err if rpm is None else None)
        if rpm is None and err and "750-652" in err:
            module_error = err
    return out


def _temps(client, sc: wago.NodeScan, temps: list[dict]) -> list[dict]:
    """Inlet / outlet temperature per fan from the node's analog input modules."""
    try:
        inp, out = wago.read_images(client, sc)
        mods = {m["position"]: m for m in wago.decode_io(sc, inp, out)}
        err = None
    except (ModbusError, OSError) as e:
        mods, err = {}, str(e)
    parts = {m.position: m.key for m in sc.modules}

    def point(pt):
        mod, ch = pt["module"], pt["channel"]
        r = {"module": mod, "channel": ch, "value": None, "unit": "", "diag": None, "error": None}
        if not mod:
            return None
        if err:
            r["error"] = err
        elif mod not in mods:
            r["error"] = f"no module {mod} on this node"
        elif "ai" not in mods[mod]:
            r["error"] = f"module {mod} ({parts.get(mod, '?')}) is not an analog input"
        elif ch > len(mods[mod]["ai"]):
            r["error"] = f"module {mod} ({parts.get(mod, '?')}) has no channel {ch}"
        else:
            a = mods[mod]["ai"][ch - 1]
            r.update(value=a["eng"], unit=mods[mod].get("unit") or "", diag=(a["diag"] or {}).get("text"))
        return r

    return [{"in": point(t["in"]), "out": point(t["out"])} for t in temps]


def status(nodes: list[dict], profile, model: dict, get_scan: Callable, forget: Callable,
           pool, busy: set, fan_ids: list[int], hold_s: float = 300, delay_s: float = 0,
           temps: Optional[list[dict]] = None, fan_ao: Optional[list[dict]] = None) -> list[dict]:
    fan_ao = fan_ao or DEFAULT_FAN_AO

    def one(n):
        res = {"id": n["id"], "name": n["name"], "address": n["address"], "online": False,
               "busy": n["id"] in busy, "error": None, "master": None, "outputs": [], "fans": [], "temps": []}
        try:
            sc = get_scan(n["address"])
            client = pool.get(n["address"])
            for pt in fan_ao:                    # read back each fan's 0-10 V output
                o = {"module": pt["module"], "channel": pt["channel"], "part": None, "raw": None,
                     "volts": None, "error": None}
                try:
                    m, ci = fan_output(sc, pt)
                except ValueError as e:          # wrong setup for this node, not a comms problem
                    o["error"] = str(e)
                else:
                    raw = wago.read_ao(client, m, ci)
                    o.update(part=m.key, raw=raw, volts=raw_to_volts(raw, m))
                res["outputs"].append(o)
            first = next((o for o in res["outputs"] if o["volts"] is not None), None)
            if first:
                res["master"] = first
            else:
                client.read_holding_registers(wago.REG_CNF_ANALOG_OUT, 1)   # still check it answers
            res["online"] = True
        except (ModbusError, OSError, KeyError, ValueError) as e:
            forget(n["address"])           # rescan when it comes back (it may be a different node)
            forget_fans(n["address"])
            res["error"] = str(e)
            return res
        res["fans"] = _fan_speeds(client, sc, profile, model, fan_ids, n["address"], hold_s, delay_s)
        if temps:                          # after the (slow) fan reads, so they are the freshest values
            res["temps"] = _temps(client, sc, temps)
        return res

    if not nodes:
        return []
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(nodes))) as ex:
        return list(ex.map(one, nodes))


def write_master(nodes: list[dict], volts: float, get_scan: Callable, forget: Callable,
                 pool, busy: set, fan_ao: Optional[list[dict]] = None) -> list[dict]:
    """Write the master speed to the 0-10 V output of every fan on every node."""
    fan_ao = fan_ao or DEFAULT_FAN_AO

    def one(n):
        res = {"id": n["id"], "name": n["name"], "address": n["address"], "ok": False, "error": None,
               "outputs": []}
        if n["id"] in busy:
            res["error"] = "under test - not changed"
            return res
        try:
            sc = get_scan(n["address"])
            client = pool.get(n["address"])
        except (ModbusError, OSError, KeyError, ValueError) as e:
            forget(n["address"])
            res["error"] = str(e)
            return res
        errors = []
        for i, pt in enumerate(fan_ao):
            o = {"fan": i + 1, "module": pt["module"], "channel": pt["channel"], "ok": False, "error": None}
            try:
                m, ci = fan_output(sc, pt)
                raw = volts_to_raw(volts, m)
                wago.write_ao(client, m, ci, raw)
                back = wago.read_ao(client, m, ci)
                o.update(ok=back == raw, raw=raw, volts=raw_to_volts(back, m))
                if back != raw:
                    o["error"] = f"read back {back}, wrote {raw}"
            except ValueError as e:
                o["error"] = str(e)
            except (ModbusError, OSError, KeyError) as e:
                forget(n["address"])
                o["error"] = str(e)
            if o["error"]:
                errors.append(f"fan {i + 1}: {o['error']}")
            res["outputs"].append(o)
        good = [o for o in res["outputs"] if o["ok"]]
        res.update(ok=len(good) == len(fan_ao), error="; ".join(errors) or None,
                   volts=good[0]["volts"] if good else None)
        return res

    if not nodes:
        return []
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(nodes))) as ex:
        return list(ex.map(one, nodes))


class GroupPoller:
    """Reads the whole fleet in the background and keeps the result.

    The Group page only fetches the latest snapshot, so switching pages keeps the values and many
    browsers don't multiply the RS-485 traffic. It reads continuously (one pass every refresh_s)
    only while at least one browser with "Auto refresh" on has asked within IDLE_S. Otherwise it is
    quiet, and refresh() (Refresh now, a new master speed) runs exactly one pass.
    """
    IDLE_S = 600

    def __init__(self, run_pass: Callable[[], dict], settings: Callable[[], dict]):
        self.run_pass, self.settings = run_pass, settings
        self.snapshot: Optional[dict] = None
        self.viewers: dict[str, tuple[float, bool]] = {}    # browser id -> (last request, auto on)
        self.passes = 0
        self.running = False
        self.next_at: Optional[float] = None
        self.last_error: Optional[str] = None
        self._once = False
        self._wake = threading.Event()
        self._done = threading.Condition()
        self._lock = threading.Lock()
        self._thread: Optional[threading.Thread] = None

    def touch(self, client: str = "", auto: bool = True):
        """A browser asked for the snapshot; auto=False takes it out of continuous reading."""
        now = time.time()
        with self._lock:
            self.viewers[client] = (now, auto)
            for k in [k for k, (t, _a) in self.viewers.items() if now - t > self.IDLE_S]:
                self.viewers.pop(k)
        self._start()
        self._wake.set()            # re-evaluate (e.g. go quiet at once when auto was switched off)

    @property
    def auto(self) -> bool:
        now = time.time()
        with self._lock:
            return any(a and now - t <= self.IDLE_S for t, a in self.viewers.values())

    def _start(self):
        with self._lock:
            if self._thread is None or not self._thread.is_alive():
                self._thread = threading.Thread(target=self._loop, daemon=True, name="group-poller")
                self._thread.start()

    def refresh(self):
        """Run one pass now (after the current one, if one is running)."""
        self._once = True
        self._start()
        self._wake.set()

    def wait_fresh(self, timeout: float = 180):
        """Block until a pass that started after this call has finished."""
        with self._done:
            target = self.passes + (2 if self.running else 1)
        self.refresh()
        with self._done:
            self._done.wait_for(lambda: self.passes >= target, timeout)

    def wait_first(self, timeout: float = 180):
        if self.snapshot is None and not self.running:
            self.refresh()
        with self._done:
            self._done.wait_for(lambda: self.snapshot is not None or self.passes > 0, timeout)

    def _loop(self):
        while True:
            try:
                g = self.settings()
            except Exception:
                g = {"enabled": True, "refresh_s": 10}
            if not g.get("enabled", True) or not (self._once or self.auto):
                self.next_at = None
                self._wake.wait(5)
                self._wake.clear()
                continue
            self._once = False
            self._wake.clear()
            self.running = True
            try:
                snap, err = self.run_pass(), None
            except Exception as e:          # keep the last snapshot, report the error
                snap, err = None, f"{type(e).__name__}: {e}"
            self.running = False
            delay = float(g.get("refresh_s") or 10)
            with self._done:
                if snap is not None:
                    self.snapshot = snap
                self.last_error = err
                self.passes += 1
                self.next_at = time.time() + delay if self.auto else None
                self._done.notify_all()
            # wait for the next pass; touch() wakes us early only to re-check (quiet / once)
            end = time.time() + delay
            while time.time() < end and not self._once:
                self._wake.wait(max(0.0, end - time.time()))
                self._wake.clear()
                if not self.auto:
                    self.next_at = None
                    break
