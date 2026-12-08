"""Profile-defined test cases with burn-in and signal fingerprints.

A case sets outputs (DO on/off, AO in V/mA/%/raw, fan speed via its AO), holds for
hold_s while every involved signal is sampled, then checks the expectations
(DI state, AI/AO value, fan speed in % or rpm). The samples form the case's
fingerprint: one small line chart per signal on a shared time axis.

Point names:
  "DO 3.1", "DI 2.1", "AI 4.1", "AO 7.2"   module.channel (module 1 = first after the coupler)
  "PT1 supply water"                        a name from analog_signals / digital_signals /
                                            digital_outputs.names / analog_outputs.names
  "fan:Fan 1", "fan:all", "Fan 1"           fans from fans.devices (speed read over Modbus RTU)
"""
from __future__ import annotations

import re
import time
from dataclasses import dataclass
from typing import Callable, Optional

from . import wago
from .catalog import KIND_AI, KIND_AO, Module, raw_to_eng, to_signed
from .rtu import RtuError

POINT_RE = re.compile(r"^\s*(DI|DO|AI|AO)\s*(\d+)\s*\.\s*(\d+)\s*$", re.I)
VALUE_RE = re.compile(r"^\s*([-+]?\d+(?:\.\d+)?)\s*(%|v|mv|ma|rpm|raw|°c|c|bar)?\s*$", re.I)
ON = {"on", "true", "1", "yes", "high"}
OFF = {"off", "false", "0", "no", "low"}

CASE_STEP = "test cases"


class CaseError(Exception):
    pass


@dataclass
class Point:
    kind: str                     # DI DO AI AO FAN
    label: str
    module: Optional[Module] = None
    channel: int = 0              # 1-based
    unit: str = ""
    conv: Optional[Callable[[int], Optional[float]]] = None   # raw -> engineering (AI/AO)
    fan: Optional[dict] = None    # {"dev", "reader", "max_rpm"}
    key: str = ""

    @property
    def digital(self):
        return self.kind in ("DI", "DO")


def parse_value(v):
    """-> (number or bool, unit lower-case or '')."""
    if isinstance(v, bool):
        return v, ""
    if isinstance(v, (int, float)):
        return float(v), ""
    s = str(v).strip()
    if s.lower() in ON:
        return True, ""
    if s.lower() in OFF:
        return False, ""
    m = VALUE_RE.match(s)
    if not m:
        raise CaseError(f"cannot read value '{v}' (examples: on, off, 5V, 12mA, 50%, 1500rpm, 23.5)")
    unit = (m.group(2) or "").lower().replace("°c", "c")
    return float(m.group(1)), unit


def fmt(v, unit=""):
    if v is None:
        return "no reading"
    if isinstance(v, bool):
        return "ON" if v else "OFF"
    s = f"{v:.2f}".rstrip("0").rstrip(".") if abs(v) < 1000 else f"{v:.0f}"
    return f"{s} {unit}".strip()


class CaseRunner:
    """Runs the profile's test_cases on one node (used by sequence.NodeTester)."""

    def __init__(self, tester):
        self.t = tester
        self.p = tester.p
        self.client = tester.client
        self.scan = tester.scan

    # ------------------------------------------------------------ point resolution
    def resolve(self, name: str) -> list[Point]:
        name = str(name).strip()
        low = name.lower()
        fans = self.p.fans.devices
        if low.startswith("fan:") or any(low == d.name.lower() for d in fans):
            target = name[4:].strip() if low.startswith("fan:") else name
            devs = fans if target.lower() == "all" else [d for d in fans if d.name.lower() == target.lower()]
            if not devs:
                raise CaseError(f"no fan named '{target}' in fans.devices")
            ctx = self.t.fan_context()
            out = []
            for d in devs:
                # a fan that doesn't answer still gets a point: its AO can be set, its reading is "no reading"
                fallback = {"dev": d, "reader": None,
                            "max_rpm": None if self.p.fans.max_rpm == "auto" else float(self.p.fans.max_rpm)}
                out.append(Point("FAN", d.name, unit="rpm", fan=ctx.get(d.name, fallback), key=f"fan:{d.name}"))
            return out
        m = POINT_RE.match(name)
        if m:
            kind, mod, ch = m.group(1).upper(), int(m.group(2)), int(m.group(3))
            return [self._io_point(kind, mod, ch, None)]
        for s in self.p.analog_signals:
            if s.name.lower() == low:
                pt = self._io_point("AI", s.module, s.channel, s.name)

                def conv(raw, s=s):
                    v = to_signed(raw) if s.signed else raw
                    return round(v * s.scale + s.offset, 3)
                pt.conv, pt.unit = conv, s.unit
                return [pt]
        for s in self.p.digital_signals:
            if s.name.lower() == low:
                return [self._io_point("DI", s.module, s.channel, s.name)]
        for kind, names in (("DO", self.p.digital_outputs.names), ("AO", self.p.analog_outputs.names)):
            for mc, n in names.items():
                if n.lower() == low:
                    mod, ch = (int(x) for x in mc.split("."))
                    return [self._io_point(kind, mod, ch, n)]
        raise CaseError(f"unknown point '{name}' (use DO 3.1, AI 4.2, fan:Fan 1 or a signal name from the profile)")

    def _io_point(self, kind, mod, ch, label) -> Point:
        try:
            m = self.scan.module(mod)
        except KeyError:
            raise CaseError(f"{kind} {mod}.{ch}: there is no module at position {mod}")
        size = {"DI": m.in_bits, "DO": m.out_bits,
                "AI": m.in_words if m.kind == KIND_AI else 0,
                "AO": m.out_words if m.kind == KIND_AO else 0}[kind]
        if not 1 <= ch <= size:
            raise CaseError(f"{kind} {mod}.{ch}: module {mod} ({m.key}) has no such {kind} channel")
        tag = f"{kind} {mod}.{ch}"
        pt = Point(kind, f"{label} ({tag})" if label else tag, module=m, channel=ch, key=tag)
        if kind in ("AI", "AO"):
            pt.unit = m.unit or "raw"
            pt.conv = (lambda raw, sc=m.scaling: raw_to_eng(raw, sc)) if m.scaling.get("scale") or \
                m.scaling.get("eng_full") else (lambda raw: float(raw))
        return pt

    # ------------------------------------------------------------ actions
    def apply(self, action) -> list[str]:
        done = []
        for pt in self.resolve(action.point):
            val, unit = parse_value(action.value)
            if pt.kind == "DO":
                if not isinstance(val, bool):
                    val = bool(val)
                wago.write_do(self.client, pt.module, pt.channel - 1, val)
                done.append(f"{pt.label} = {fmt(val)}")
            elif pt.kind == "AO":
                raw = self._ao_raw(pt.module, val, unit)
                wago.write_ao(self.client, pt.module, pt.channel - 1, raw)
                done.append(f"{pt.label} = {fmt(val, unit.upper() if unit in ('v', 'ma') else unit)} (raw {raw})")
            elif pt.kind == "FAN":
                f = self.p.fans
                dev = pt.fan["dev"]
                if not dev.ao:
                    raise CaseError(f"{dev.name} has no AO assigned in fans.devices")
                if unit == "rpm" and not pt.fan["max_rpm"]:
                    raise CaseError(f"{dev.name}: max speed unknown - give the speed in %")
                pct = val / pt.fan["max_rpm"] * 100 if unit == "rpm" else float(val)
                raw = round(f.ao_raw_0 + pct / 100 * (f.ao_raw_100 - f.ao_raw_0))
                aom = self.scan.module(dev.ao.module)
                wago.write_ao(self.client, aom, dev.ao.channel - 1, raw)
                done.append(f"{dev.name} = {fmt(pct, '%')} (AO {dev.ao.module}.{dev.ao.channel} raw {raw})")
            else:
                raise CaseError(f"{pt.label} is an input and cannot be set")
        return done

    @staticmethod
    def _ao_raw(m: Module, val, unit) -> int:
        sc = m.scaling or {}
        full = sc.get("raw_full") or 0x7FFF
        if isinstance(val, bool):
            return full if val else 0
        if unit == "%":
            raw = full * val / 100
        elif unit in ("v", "ma", "mv"):
            x = val / 1000 if unit == "mv" else val
            ef, ez = sc.get("eng_full") or 0, sc.get("eng_zero") or 0
            if not ef:
                raise CaseError(f"{m.key}: no engineering scaling known - give the value in % or raw")
            raw = x / ef * full if sc.get("signed") else (x - ez) / (ef - ez) * full
        else:
            raw = val
        return int(round(max(-32768, min(65535, raw)))) & 0xFFFF

    # ------------------------------------------------------------ sampling
    def sample(self, points: list[Point]) -> list:
        inp, out = wago.read_images(self.client, self.scan)
        img = self.scan.image
        vals = []
        for pt in points:
            if pt.kind == "DI":
                idx = pt.module.di_offset + pt.channel - 1
                vals.append(bool(inp[img["analog_in_words"] + idx // 16] >> (idx % 16) & 1))
            elif pt.kind == "DO":
                idx = pt.module.do_offset + pt.channel - 1
                vals.append(bool(out[img["analog_out_words"] + idx // 16] >> (idx % 16) & 1))
            elif pt.kind == "AI":
                vals.append(pt.conv(inp[pt.module.in_word_offset + pt.channel - 1]))
            elif pt.kind == "AO":
                vals.append(pt.conv(out[pt.module.out_word_offset + pt.channel - 1]))
            else:
                try:
                    reader = pt.fan["reader"]
                    vals.append(round(reader.speed(pt.fan["dev"].slave_id), 1) if reader else None)
                except RtuError:
                    vals.append(None)
        return vals

    # ------------------------------------------------------------ evaluation
    def _compare(self, pt: Point, e, values: list) -> tuple[bool, str, str, list]:
        """-> (ok, expected text, actual text, reference lines in the point's unit)."""
        ops = [(k, getattr(e, k)) for k in ("eq", "lt", "le", "gt", "ge", "between") if getattr(e, k) is not None]
        if not ops:
            raise CaseError(f"expectation for {e.point} has no condition (eq, lt, le, gt, ge, between)")
        refs, texts, ok_all = [], [], True
        to_native: Callable[[float, str], float]
        if pt.kind == "FAN":
            mx = pt.fan["max_rpm"]
            show_pct = any(parse_value(v)[1] == "%" for _, v in ops if not isinstance(v, list)) or \
                any(parse_value(x)[1] == "%" for k, v in ops if k == "between" for x in v)

            def to_native(x, unit, mx=mx):   # -> rpm
                if unit == "%":
                    return x / 100 * mx if mx else None
                return x
        else:
            show_pct = False

            def to_native(x, unit):
                return x

        def disp(v):
            if v is None:
                return "no reading"
            if pt.digital:
                return fmt(bool(v))
            if pt.kind == "FAN" and show_pct and pt.fan["max_rpm"]:
                return f"{fmt(v / pt.fan['max_rpm'] * 100, '%')} ({fmt(v, 'rpm')})"
            return fmt(v, pt.unit)

        def check(v):
            if v is None:
                return False
            ok = True
            for k, target in ops:
                if k == "between":
                    lo, hi = (to_native(*parse_value(x)) for x in target)
                    ok &= lo <= v <= hi
                    continue
                tv, tu = parse_value(target)
                if pt.digital:
                    if k != "eq":
                        raise CaseError(f"{pt.label}: digital points only support eq: on/off")
                    ok &= bool(v) == bool(tv)
                    continue
                tn = to_native(tv, tu)
                if k == "eq":
                    if e.tol is not None:
                        tolv, tolu = parse_value(e.tol)
                        tol = to_native(tolv, tolu or tu)
                    elif pt.kind == "FAN":
                        tol = self.p.fans.tolerance_pct / 100 * (pt.fan["max_rpm"] or 0)
                    else:
                        tol = 0.0
                    ok &= abs(v - tn) <= tol + 1e-9
                else:
                    ok &= {"lt": v < tn, "le": v <= tn, "gt": v > tn, "ge": v >= tn}[k]
            return ok

        for k, target in ops:
            sym = {"eq": "=", "lt": "<", "le": "≤", "gt": ">", "ge": "≥", "between": "between"}[k]
            if k == "between":
                texts.append(f"between {target[0]} and {target[1]}")
                refs += [to_native(*parse_value(x)) for x in target]
            else:
                tv, tu = parse_value(target)
                if pt.digital:
                    texts.append(f"{fmt(bool(tv))}")
                else:
                    t = f"{sym} {target}" + (f" ± {e.tol}" if k == "eq" and e.tol is not None else "")
                    if k == "eq" and e.tol is None and pt.kind == "FAN":
                        t += f" ± {self.p.fans.tolerance_pct:g}%"
                    texts.append(t)
                    refs.append(to_native(tv, tu))
        results = [check(v) for v in values]
        ok_all = bool(values) and all(results)
        if len(values) == 1:
            actual = disp(values[0])
        else:
            nums = [v for v in values if v is not None]
            bad = sum(1 for r in results if not r)
            actual = (f"{disp(min(nums))} … {disp(max(nums))}" if nums and not pt.digital
                      else ", ".join(sorted({disp(v) for v in values})))
            actual += f" over {len(values)} samples" + (f", {bad} outside" if bad else "")
        return ok_all, " and ".join(texts), actual, [r for r in refs if r is not None]

    # ------------------------------------------------------------ one case
    def run_case(self, case, cycle: int, idx: int, total: int, cycles: int) -> bool:
        tc = self.p.test_cases
        t = self.t
        tag = f"C{cycle} #{idx} {case.name}" if cycles > 1 else f"#{idx} {case.name}"
        detail = {"name": case.name, "cycle": cycle, "idx": idx, "hold_s": case.hold_s, "settle_s": case.settle_s,
                  "actions": [], "expectations": [], "error": None}
        trace = {"t": [], "series": []}
        status = "PASS"
        t.progress["step"] = f"test case {idx}/{total}" + (f", cycle {cycle}/{cycles}" if cycles > 1 else "") + \
            f": {case.name}"
        try:
            # points to record: everything set, expected or listed
            points: list[Point] = []
            seen = set()
            exp_points = []
            for name in [a.point for a in case.set] + [e.point for e in case.expect] + list(case.record) + list(tc.record):
                for pt in self.resolve(name):
                    if pt.key not in seen:
                        seen.add(pt.key)
                        points.append(pt)
            for e in case.expect:
                exp_points.append((e, self.resolve(e.point)))
            # act
            for a in case.set:
                detail["actions"] += self.apply(a)
            # hold + sample
            samples, times = [], []
            start = time.monotonic()
            nxt = start
            while True:
                t.check_cancel()
                now = time.monotonic()
                el = now - start
                vals = self.sample(points)
                times.append(round(el, 2))
                samples.append(vals)
                if el >= case.hold_s:
                    break
                nxt += tc.sample_interval_s
                wait = min(nxt, start + case.hold_s) - time.monotonic()
                if wait > 0:
                    t.sleep(wait)
            trace["t"] = times
            index = {pt.key: i for i, pt in enumerate(points)}
            refs_by_key: dict = {}
            # evaluate
            for e, pts in exp_points:
                for pt in pts:
                    col = [row[index[pt.key]] for row in samples]
                    if e.when == "always":
                        vals = [v for tt, v in zip(times, col) if tt >= case.settle_s] or col[-1:]
                    else:
                        vals = col[-1:]
                    ok, exp_txt, act_txt, refs = self._compare(pt, e, vals)
                    refs_by_key.setdefault(pt.key, []).extend(refs)
                    when = "throughout" if e.when == "always" else "at end"
                    detail["expectations"].append({"point": pt.label, "expected": exp_txt, "actual": act_txt,
                                                   "when": when, "status": "PASS" if ok else "FAIL"})
                    t.rec(CASE_STEP, f"{tag}: {pt.label}", "PASS" if ok else "FAIL", exp_txt + f" ({when})",
                          act_txt, "" if ok else f"Test case '{case.name}' failed")
                    if not ok:
                        status = "FAIL"
            for pt in points:
                i = index[pt.key]
                trace["series"].append({
                    "label": pt.label, "kind": pt.kind, "unit": "" if pt.digital else pt.unit,
                    "digital": pt.digital, "values": [None if r[i] is None else (1 if r[i] is True else 0 if r[i] is False else r[i])
                                                      for r in samples],
                    "refs": sorted(set(round(x, 3) for x in refs_by_key.get(pt.key, []))) if not pt.digital else [],
                    "max": pt.fan["max_rpm"] if pt.kind == "FAN" else None})
        except CaseError as e:
            status = "FAIL"
            detail["error"] = str(e)
            t.rec(CASE_STEP, f"{tag}: setup", "FAIL", "", "", f"Test case '{case.name}': {e}")
        if not case.expect and status == "PASS":
            t.rec(CASE_STEP, f"{tag}", "INFO", "", "recorded", "No expectations defined - fingerprint only")
        from . import storage
        storage.add_case(t.run_id, t.node, cycle, idx, case.name, status, detail, trace)
        t.progress["cases"] = t.progress.get("cases", 0) + 1
        if status == "FAIL":
            t.progress["cases_failed"] = t.progress.get("cases_failed", 0) + 1
        return status == "PASS"

    # ------------------------------------------------------------ all cases, burn-in
    def run(self):
        tc = self.p.test_cases
        if not tc.enabled or not tc.cases:
            return
        cycles = tc.burn_in_cycles
        for cycle in range(1, cycles + 1):
            for i, case in enumerate(tc.cases, start=1):
                ok = self.run_case(case, cycle, i, len(tc.cases), cycles)
                if not ok and tc.stop_on_failure:
                    self.t.rec(CASE_STEP, "burn-in", "WARN", "", f"stopped in cycle {cycle}",
                               "stop_on_failure: burn-in stopped at the first failed case")
                    return
            if cycle < cycles and tc.pause_between_cycles_s:
                self.t.sleep(tc.pause_between_cycles_s)
        if cycles > 1:
            self.t.rec(CASE_STEP, "burn-in", "INFO", f"{cycles} cycles", f"{cycles} cycles completed")
