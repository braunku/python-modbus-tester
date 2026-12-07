"""Read-only Modbus RTU fan monitoring driven by model definitions (config/fan_models.yaml)."""
from __future__ import annotations

from pathlib import Path
from typing import Optional

import yaml

from .catalog import to_signed
from .rtu import RtuError, RtuMaster, RtuTimeout

BUILTIN_MODELS = Path(__file__).resolve().parent.parent / "config" / "fan_models.yaml"


def load_models(extra: Optional[dict] = None) -> dict:
    models = yaml.safe_load(BUILTIN_MODELS.read_text()) or {}
    for key, m in (extra or {}).items():
        models[key] = m
    for key, m in models.items():
        validate_model(key, m)
    return models


def validate_model(key: str, m: dict):
    pts = m.get("points") or {}
    if not pts:
        raise ValueError(f"fan model '{key}' has no points")
    for ref in [m.get("speed_point"), m.get("max_speed_point"), *m.get("fault_points", []),
                *m.get("warning_points", [])]:
        if ref and ref not in pts:
            raise ValueError(f"fan model '{key}' refers to unknown point '{ref}'")
    for pk, p in pts.items():
        if "register" not in p:
            raise ValueError(f"fan model '{key}' point '{pk}' has no register")
        if p.get("kind") == "relative" and p.get("ref") not in pts:
            raise ValueError(f"fan model '{key}' point '{pk}' needs a valid ref point")


class FanReader:
    def __init__(self, master: RtuMaster, model: dict):
        self.master, self.model = master, model
        self.points: dict = model["points"]

    def _needed(self, keys) -> list[str]:
        out = []
        for k in keys:
            p = self.points[k]
            if p.get("kind") == "relative" and p["ref"] not in out:
                out.append(p["ref"])
            if k not in out:
                out.append(k)
        return out

    def _read_raw(self, slave: int, keys: list[str]) -> tuple[dict, dict]:
        """Read registers in contiguous blocks; fall back to single reads on errors."""
        raw, errors = {}, {}
        maxn = max(1, int(self.model.get("max_regs_per_read", 8)))
        silent = None   # set when the slave does not answer at all: stop asking
        for rtype in ("input", "holding"):
            addrs = sorted({int(self.points[k]["register"]) for k in keys
                            if self.points[k].get("type", "input") == rtype})
            blocks, cur = [], []
            for a in addrs:
                if cur and (a != cur[-1] + 1 or len(cur) >= maxn):
                    blocks.append(cur)
                    cur = []
                cur.append(a)
            if cur:
                blocks.append(cur)
            fn = (self.master.read_input_registers if rtype == "input"
                  else self.master.read_holding_registers)
            for b in blocks:
                if silent:
                    errors.update({(rtype, a): silent for a in b})
                    continue
                try:
                    vals = fn(slave, b[0], len(b))
                    raw.update({(rtype, a): v for a, v in zip(b, vals)})
                except RtuTimeout as e:
                    silent = str(e)
                    errors.update({(rtype, a): silent for a in b})
                except RtuError as e:
                    if len(b) == 1:
                        errors[(rtype, b[0])] = str(e)
                        continue
                    for a in b:
                        try:
                            raw[(rtype, a)] = fn(slave, a, 1)[0]
                        except RtuError as e2:
                            errors[(rtype, a)] = str(e2)
        return raw, errors

    def read(self, slave: int, keys: Optional[list[str]] = None) -> dict:
        keys = list(keys or self.points.keys())
        need = self._needed(keys)
        raw, errors = self._read_raw(slave, need)
        results: dict = {}

        def evaluate(k):
            if k in results:
                return results[k]
            p = self.points[k]
            addr = (p.get("type", "input"), int(p["register"]))
            r = {"key": k, "name": p.get("name", k), "unit": p.get("unit", ""), "register": addr[1],
                 "type": addr[0], "raw": None, "value": None, "text": "", "error": None, "severity": None}
            results[k] = r
            if addr not in raw:
                r["error"] = errors.get(addr, "not read")
                r["text"] = "n/a"
                return r
            v = raw[addr]
            r["raw"] = v
            kind = p.get("kind", "value")
            if kind == "relative":
                ref = evaluate(p["ref"])
                if ref["value"] is None:
                    r["error"] = f"reference {p['ref']} unavailable"
                    r["text"] = "n/a"
                    return r
                r["value"] = round(v / float(p.get("full_scale", 64000)) * ref["value"], 1)
            elif kind == "bits":
                ignore = set(p.get("ignore", []))
                names = {int(b): n for b, n in (p.get("bits") or {}).items()}
                active = [names.get(b, f"bit {b}") for b in range(16) if v >> b & 1 and b not in ignore]
                r["value"] = v
                r["active"] = active
                r["text"] = ", ".join(active) if active else "OK"
            elif kind == "enum":
                r["value"] = v
                r["text"] = str((p.get("values") or {}).get(v, f"unknown ({v})"))
            else:
                x = to_signed(v) if p.get("signed") else v
                r["value"] = round(x * float(p.get("scale", 1)) + float(p.get("offset", 0)), 2)
            if not r["text"]:
                r["text"] = (f"0x{v:04X}" if p.get("format") == "hex" else f"{r['value']}"
                             + (f" {r['unit']}" if r["unit"] else ""))
            if "expect" in p and v != p["expect"]:
                r["severity"] = "warn"
                r["error"] = f"expected {p['expect']:#06x}" if p.get("format") == "hex" else f"expected {p['expect']}"
            if k in self.model.get("fault_points", []) and r.get("active"):
                r["severity"] = "fault"
            elif k in self.model.get("warning_points", []) and r.get("active"):
                r["severity"] = "warn"
            return r

        for k in keys:
            evaluate(k)
        return {k: results[k] for k in keys}

    # convenience ----------------------------------------------------------
    def speed(self, slave: int) -> float:
        r = self.read(slave, [self.model["speed_point"]])[self.model["speed_point"]]
        if r["value"] is None:
            raise RtuError(r["error"] or "speed not available")
        return float(r["value"])

    def max_speed(self, slave: int) -> Optional[float]:
        k = self.model.get("max_speed_point")
        if not k:
            return None
        return self.read(slave, [k])[k]["value"]

    def status_keys(self) -> list[str]:
        return list(self.model.get("fault_points", [])) + list(self.model.get("warning_points", []))
