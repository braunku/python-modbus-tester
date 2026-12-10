"""Group page: fleet-wide fan speed overview and one master fan speed for every node.

* Status: for every node in the fleet, whether it answers, the read-back of channel 1 of its
  0-10 V output module, and the actual speed of each fan in the profile (read with the
  speed-only ebm-papst model through the node's 750-652).
* Master: writes one 0-10 V value to channel 1 of the 0-10 V output module on every node.
"""
from __future__ import annotations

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


def master_ao_module(sc: wago.NodeScan) -> Optional[Module]:
    """First 0-10 V analog output module on the node (e.g. 750-559, 750-550)."""
    for m in sc.modules:
        s = m.scaling or {}
        if (m.kind == KIND_AO and m.unit == "V" and not s.get("signed") and not s.get("eng_zero")
                and s.get("eng_full") == 10.0 and m.out_words > MASTER_CHANNEL):
            return m
    return None


def _full(m: Module) -> int:
    return int((m.scaling or {}).get("raw_full") or 0x7FFF)


def raw_to_volts(raw: int, m: Module) -> float:
    return round(max(0, min(raw, _full(m))) / _full(m) * 10.0, 2)


def volts_to_raw(volts: float, m: Module) -> int:
    return int(round(max(0.0, min(10.0, volts)) / 10.0 * _full(m)))


def _fan_speeds(client, sc: wago.NodeScan, profile, model: dict, fan_ids: list[int]) -> list[dict]:
    """Read the fans one after another (one RS-485 line, one request at a time)."""
    fans = profile.fans
    out = [{"name": f"Fan {i + 1}", "slave": sid, "rpm": None, "max_rpm": None, "error": None}
           for i, sid in enumerate(fan_ids)]
    if not out:
        return out
    serial = sc.serial_modules()
    if len(serial) < fans.serial_module:
        for f in out:
            f["error"] = "no 750-652 in this node"
        return out
    try:
        t = transport_for(client, serial[fans.serial_module - 1], fans.byte_order)
    except RtuError as e:
        for f in out:
            f["error"] = str(e)
        return out
    reader = FanReader(RtuMaster(t, timeout=profile.fans.rtu_timeout_s, retries=0), model)
    module_error = None
    for f in out:
        if module_error:                       # the 652 itself is not answering: don't wait per fan
            f["error"] = module_error
            continue
        try:
            r = reader.read(f["slave"])
        except (RtuError, ModbusError, OSError) as e:
            r = {"speed": {"value": None, "error": str(e)}}
        sp, mx = r.get("speed", {}), r.get("max_speed", {})
        f["rpm"], f["max_rpm"] = sp.get("value"), mx.get("value")
        f["error"] = sp.get("error") if sp.get("value") is None else None
        if f["error"] and "750-652" in f["error"]:
            module_error = f["error"]
    return out


def status(nodes: list[dict], profile, model: dict, get_scan: Callable, forget: Callable,
           pool, busy: set, fan_ids: list[int]) -> list[dict]:
    def one(n):
        res = {"id": n["id"], "name": n["name"], "address": n["address"], "online": False,
               "busy": n["id"] in busy, "error": None, "master": None, "fans": []}
        try:
            sc = get_scan(n["address"])
            client = pool.get(n["address"])
            m = master_ao_module(sc)
            if m:
                raw = wago.read_ao(client, m, MASTER_CHANNEL)
                res["master"] = {"module": m.position, "part": m.key, "raw": raw,
                                 "volts": raw_to_volts(raw, m)}
            else:
                client.read_holding_registers(wago.REG_CNF_ANALOG_OUT, 1)   # still check it answers
            res["online"] = True
        except (ModbusError, OSError, KeyError, ValueError) as e:
            forget(n["address"])           # rescan when it comes back (it may be a different node)
            res["error"] = str(e)
            return res
        res["fans"] = _fan_speeds(client, sc, profile, model, fan_ids)
        return res

    if not nodes:
        return []
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(nodes))) as ex:
        return list(ex.map(one, nodes))


def write_master(nodes: list[dict], volts: float, get_scan: Callable, forget: Callable,
                 pool, busy: set) -> list[dict]:
    def one(n):
        res = {"id": n["id"], "name": n["name"], "address": n["address"], "ok": False, "error": None}
        if n["id"] in busy:
            res["error"] = "under test - not changed"
            return res
        try:
            sc = get_scan(n["address"])
            m = master_ao_module(sc)
            if not m:
                res["error"] = "no 0-10 V output module"
                return res
            client = pool.get(n["address"])
            raw = volts_to_raw(volts, m)
            wago.write_ao(client, m, MASTER_CHANNEL, raw)
            back = wago.read_ao(client, m, MASTER_CHANNEL)
            res.update(ok=back == raw, module=m.position, raw=raw, volts=raw_to_volts(back, m))
            if back != raw:
                res["error"] = f"read back {back}, wrote {raw}"
        except (ModbusError, OSError, KeyError, ValueError) as e:
            forget(n["address"])
            res["error"] = str(e)
        return res

    if not nodes:
        return []
    with ThreadPoolExecutor(max_workers=min(MAX_WORKERS, len(nodes))) as ex:
        return list(ex.map(one, nodes))
