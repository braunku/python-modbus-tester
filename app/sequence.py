"""Fleet startup test sequence.

For every node: connect, verify K-bus layout, check inputs, exercise every
digital and analog output, run the fans through the speed steps, then put the
node back in a safe state (outputs off, fans stopped). Every check is stored
as a result row; FAIL and WARN rows form the punch list for the builders.
"""
from __future__ import annotations

import threading
import time
import traceback
from concurrent.futures import ThreadPoolExecutor

from . import storage, wago
from .catalog import KIND_AI, KIND_AO, KIND_DI, KIND_DIO, KIND_DO, channel_diag, to_signed
from .modbus_tcp import ConnectionPool, ModbusError
from .profile import Profile
from .fans import FanReader, load_models
from .rtu import RtuError, RtuMaster, transport_for

PASS, FAIL, WARN, INFO = "PASS", "FAIL", "WARN", "INFO"
SENSOR_STEP = "sensor diagnostics"


class Cancelled(Exception):
    pass


class NodeTester:
    def __init__(self, run_id: int, node: dict, profile: Profile, pool: ConnectionPool,
                 cancel: threading.Event, progress: dict):
        self.run_id, self.node, self.p, self.pool = run_id, node, profile, pool
        self.cancel, self.progress = cancel, progress
        self.client = pool.get(node["address"])
        self.client.timeout = profile.modbus_timeout_s
        self.scan: wago.NodeScan | None = None
        self._fan_ctx: dict | None = None
        self.fan_ctx_error = ""

    # -- helpers ------------------------------------------------------------
    def rec(self, step, item, status, expected="", actual="", message=""):
        storage.add_result(self.run_id, self.node, step, item, status, expected, actual, message)
        if status in (PASS, FAIL, WARN):
            self.progress[status.lower()] += 1
        if step == SENSOR_STEP and status == FAIL:
            self.progress["sensor"] = self.progress.get("sensor", 0) + 1

    def sleep(self, s: float):
        if self.cancel.wait(s):
            raise Cancelled()

    def check_cancel(self):
        if self.cancel.is_set():
            raise Cancelled()

    def point_module(self, module: int, kinds: tuple, step: str, item: str):
        try:
            m = self.scan.module(module)
        except KeyError:
            self.rec(step, item, FAIL, f"module at position {module}", "no module",
                     "Configured point does not exist on this node")
            return None
        if m.kind not in kinds:
            self.rec(step, item, FAIL, "/".join(kinds), f"{m.key} ({m.kind})",
                     f"Module {module} is the wrong type for this point")
            return None
        return m

    # -- sequence ------------------------------------------------------------
    def run(self):
        self.progress["state"] = "running"
        try:
            self.step_connect()
            for step in self.p.steps:
                self.check_cancel()
                fn = getattr(self, f"step_{step}", None)
                if fn is None:
                    self.rec(step, "step", WARN, message=f"Unknown step '{step}' in profile")
                    continue
                self.progress["step"] = step
                try:
                    fn()
                except Cancelled:
                    raise
                except Exception as e:  # keep going with the next step
                    self.rec(step, "step error", FAIL, message=f"{type(e).__name__}: {e}")
            self.progress["state"] = "done"
        except Cancelled:
            self.rec("run", "cancelled", WARN, message="Test cancelled by operator")
            self.progress["state"] = "cancelled"
        except _NodeDown as e:
            self.progress["state"] = "error"
            self.progress["message"] = str(e)
        except Exception as e:
            self.rec("run", "internal error", FAIL, message=f"{e}\n{traceback.format_exc(limit=3)}")
            self.progress["state"] = "error"
        finally:
            self.progress["step"] = "safe state"
            self.safe_state()
            self.progress["step"] = ""

    def safe_state(self):
        if not self.scan:
            return
        try:
            wago.all_outputs_off(self.client, self.scan)
        except Exception as e:
            self.rec("safe state", "outputs off", FAIL, message=f"Could not switch outputs off: {e}")

    def step_connect(self):
        self.progress["step"] = "connect"
        try:
            self.scan = wago.scan(self.client, self.node["address"], self.p.module_overrides)
        except Exception as e:
            self.rec("connect", "Modbus TCP", FAIL, "coupler responds", "no response",
                     f"Node not reachable: {e}")
            raise _NodeDown(str(e))
        c = self.scan.coupler
        self.rec("connect", "Modbus TCP", PASS, "", f"{c['part']} fw {c['firmware'] or '?'}",
                 f"{len(self.scan.modules)} modules on K-bus")
        st = c.get("status")
        if st is None:
            self.rec("connect", "Coupler status (I/O LED)", WARN, "no error", "not readable",
                     "Registers 0x1020/0x1021 could not be read")
        elif st["ok"]:
            self.rec("connect", "Coupler status (I/O LED)", PASS, "no error", "I/O LED green")
        else:
            self.rec("connect", "Coupler status (I/O LED)", FAIL, "no error", f"blink code {st['blink']}",
                     f"{st['title']}: {st['detail']}. {st['action']}".strip())

    def step_layout(self):
        sc = self.scan
        for w in sc.warnings:
            self.rec("layout", "process image", WARN, message=w)
        for n in sc.notes:
            self.rec("layout", "process image", INFO, message=n)
        exp, act = self.p.expected_layout, sc.layout_keys()
        if not exp:
            self.rec("layout", "K-bus layout", WARN, "", " | ".join(act),
                     "No expected layout in profile (use 'Learn layout')")
            return
        if exp == act:
            self.rec("layout", "K-bus layout", PASS, f"{len(exp)} modules", f"{len(act)} modules")
            return
        for i in range(max(len(exp), len(act))):
            e = exp[i] if i < len(exp) else "(none)"
            a = act[i] if i < len(act) else "(none)"
            if e != a:
                self.rec("layout", f"Module position {i + 1}", FAIL, e, a,
                         "Missing module" if a == "(none)" else
                         "Extra module" if e == "(none)" else "Wrong module / wrong order")

    def step_inputs(self):
        inp, _ = wago.read_images(self.client, self.scan)
        img = self.scan.image
        # Sensor diagnostics (broken wire / short circuit) on modules that report it
        named = {(s.module, s.channel): s.name for s in self.p.analog_signals}
        faulty = set()
        for m in self.scan.modules:
            if m.kind != KIND_AI or not m.diag:
                continue
            for ch in range(1, m.in_words + 1):
                raw = inp[m.in_word_offset + ch - 1]
                d = channel_diag(raw, m.diag)
                name = named.get((m.position, ch))
                item = f"{name} (AI {m.position}.{ch})" if name else f"AI {m.position}.{ch} {m.key} (unassigned)"
                if d is None:
                    if name:
                        self.rec(SENSOR_STEP, item, PASS, "sensor OK", "OK")
                    continue
                faulty.add((m.position, ch))
                if name:
                    self.rec(SENSOR_STEP, item, FAIL, "sensor OK", f"{d['text']} (raw {raw})",
                             f"Sensor fault: {d['detail']}. Check sensor, terminals and wiring.")
                else:
                    self.rec(SENSOR_STEP, item, INFO, "", f"{d['text']} (raw {raw})",
                             "Spare channel without a sensor? Assign it in the profile to test it.")
        for s in self.p.analog_signals:
            item = f"{s.name} (AI {s.module}.{s.channel})"
            m = self.point_module(s.module, (KIND_AI,), "inputs", item)
            if not m:
                continue
            if not 1 <= s.channel <= m.in_words:
                self.rec("inputs", item, FAIL, f"channel 1..{m.in_words}", s.channel, "No such channel")
                continue
            if (s.module, s.channel) in faulty:
                continue   # already reported as a sensor fault
            raw = inp[m.in_word_offset + s.channel - 1]
            v = to_signed(raw) if s.signed else raw
            eng = round(v * s.scale + s.offset, 3)
            rng = f"{s.min if s.min is not None else '-inf'} .. {s.max if s.max is not None else 'inf'} {s.unit}"
            ok = (s.min is None or eng >= s.min) and (s.max is None or eng <= s.max)
            self.rec("inputs", item, PASS if ok else FAIL, rng, f"{eng} {s.unit} (raw {raw})",
                     "" if ok else "Out of range - check sensor, wiring, or module")
        for s in self.p.digital_signals:
            item = f"{s.name} (DI {s.module}.{s.channel})"
            m = self.point_module(s.module, (KIND_DI, KIND_DIO), "inputs", item)
            if not m:
                continue
            if not 1 <= s.channel <= m.in_bits:
                self.rec("inputs", item, FAIL, f"channel 1..{m.in_bits}", s.channel, "No such channel")
                continue
            idx = m.di_offset + s.channel - 1
            val = bool(inp[img["analog_in_words"] + idx // 16] >> (idx % 16) & 1)
            if s.expected is None:
                self.rec("inputs", item, INFO, "", int(val))
            else:
                ok = val == s.expected
                self.rec("inputs", item, PASS if ok else FAIL, int(s.expected), int(val),
                         "" if ok else "Unexpected state at rest")
        # Snapshot of every input for the record
        for entry in wago.decode_io(self.scan, inp, []):
            if "ai" in entry:
                raws = ", ".join(str(c["raw"]) for c in entry["ai"])
                self.rec("inputs", f"Snapshot AI module {entry['position']} {entry['key']}", INFO, "", raws)
            if "di" in entry:
                bits = "".join("1" if b else "0" for b in entry["di"])
                self.rec("inputs", f"Snapshot DI module {entry['position']} {entry['key']}", INFO, "", bits)

    def _do_points(self):
        cfg = self.p.digital_outputs
        if cfg.channels == "listed":
            pts = []
            for pt in cfg.listed:
                m = self.point_module(pt.module, (KIND_DO, KIND_DIO), "digital_outputs",
                                      f"DO {pt.module}.{pt.channel}")
                if m and 1 <= pt.channel <= m.out_bits:
                    pts.append((m, pt.channel))
            return pts
        return [(m, ch + 1) for m in self.scan.modules if m.out_bits for ch in range(m.out_bits)]

    def step_digital_outputs(self):
        cfg = self.p.digital_outputs
        if not cfg.enabled:
            return
        fb = {(f["do"]["module"], f["do"]["channel"]): f for f in cfg.feedback}
        wago.all_outputs_off(self.client, self.scan)
        for m, ch in self._do_points():
            self.check_cancel()
            name = cfg.names.get(f"{m.position}.{ch}", "")
            item = f"DO {m.position}.{ch}" + (f" {name}" if name else "")
            f = fb.get((m.position, ch))
            fdi = None
            if f:
                fdi = self.point_module(f["di"]["module"], (KIND_DI, KIND_DIO), "digital_outputs",
                                        f"{item} feedback")
            inv = bool(f and f.get("invert"))
            problems = []
            if fdi:
                if wago.read_di(self.client, self.scan, fdi, f["di"]["channel"] - 1) != inv:
                    problems.append(f"feedback DI {fdi.position}.{f['di']['channel']} already active "
                                    "before output on")
            wago.write_do(self.client, m, ch - 1, True)
            self.sleep(cfg.on_time_s)
            if not wago.read_do(self.client, self.scan, m, ch - 1):
                problems.append("output did not read back ON")
            if fdi and wago.read_di(self.client, self.scan, fdi, f["di"]["channel"] - 1) == inv:
                problems.append(f"feedback DI {fdi.position}.{f['di']['channel']} did not follow ON")
            wago.write_do(self.client, m, ch - 1, False)
            if fdi:
                self.sleep(cfg.on_time_s)
                if wago.read_di(self.client, self.scan, fdi, f["di"]["channel"] - 1) != inv:
                    problems.append(f"feedback DI {fdi.position}.{f['di']['channel']} did not follow OFF")
            if wago.read_do(self.client, self.scan, m, ch - 1):
                problems.append("output did not read back OFF")
            exp = "ON/OFF" + (" with feedback" if fdi else "")
            if problems:
                self.rec("digital_outputs", item, FAIL, exp, "", "; ".join(problems))
            else:
                self.rec("digital_outputs", item, PASS, exp, "OK" + (" (feedback verified)" if fdi else ""))

    def step_analog_outputs(self):
        cfg = self.p.analog_outputs
        if not cfg.enabled:
            return
        fb = {(f["ao"]["module"], f["ao"]["channel"]): f for f in cfg.feedback}
        fan_aos = self.fan_aos()
        for m in [m for m in self.scan.modules if m.kind == KIND_AO]:
            for ch in range(1, m.out_words + 1):
                self.check_cancel()
                name = cfg.names.get(f"{m.position}.{ch}", "")
                item = f"AO {m.position}.{ch}" + (f" {name}" if name else "")
                if (m.position, ch) in fan_aos:
                    self.rec("analog_outputs", item, INFO, message="Fan speed command - tested in the fan step")
                    continue
                f = fb.get((m.position, ch))
                fai = self.point_module(f["ai"]["module"], (KIND_AI,), "analog_outputs",
                                        f"{item} feedback") if f else None
                problems, seen = [], []
                for raw in cfg.test_points_raw:
                    wago.write_ao(self.client, m, ch - 1, raw)
                    if fai:
                        self.sleep(cfg.settle_s)
                    rb = wago.read_ao(self.client, m, ch - 1)
                    if rb != raw & 0xFFFF:
                        problems.append(f"wrote {raw}, read back {rb}")
                    if fai:
                        ai = wago.read_ai(self.client, fai, f["ai"]["channel"] - 1)
                        seen.append(f"{raw}->{ai}")
                        tol = f.get("tolerance_raw", 800)
                        if abs(ai - raw) > tol:
                            problems.append(f"feedback AI {fai.position}.{f['ai']['channel']} = {ai} "
                                            f"for output {raw} (tol ±{tol})")
                wago.write_ao(self.client, m, ch - 1, 0)
                exp = "points " + ",".join(map(str, cfg.test_points_raw))
                if problems:
                    self.rec("analog_outputs", item, FAIL, exp, "; ".join(seen), "; ".join(problems))
                else:
                    self.rec("analog_outputs", item, PASS, exp, "; ".join(seen) or "readback OK")

    # -- test cases (profile-defined sequences, burn-in) ---------------------------
    def step_test_cases(self):
        from .testcases import CaseRunner
        CaseRunner(self).run()

    def fan_context(self) -> dict:
        """fan name -> {dev, reader, max_rpm} for test cases (built once per node)."""
        if self._fan_ctx is not None:
            return self._fan_ctx
        self._fan_ctx = {}
        f = self.p.fans
        serials = self.scan.serial_modules()
        if len(serials) < f.serial_module:
            self.fan_ctx_error = "no 750-652 serial module found"
            return self._fan_ctx
        try:
            models = load_models(self.p.fan_models)
            tr = transport_for(self.client, serials[f.serial_module - 1], f.byte_order)
            master = RtuMaster(tr, timeout=f.rtu_timeout_s, retries=1)
            tr.initialize()
        except Exception as e:
            self.fan_ctx_error = f"serial module: {e}"
            return self._fan_ctx
        for dev in f.devices:
            model = models.get(dev.model or f.model)
            if not model:
                continue
            reader = FanReader(master, model)
            mx = None if f.max_rpm == "auto" else float(f.max_rpm)
            if mx is None:
                try:
                    mx = reader.max_speed(dev.slave_id)
                except RtuError:
                    mx = None
            if mx:
                self._fan_ctx[dev.name] = {"dev": dev, "reader": reader, "max_rpm": float(mx)}
            else:
                self.fan_ctx_error = f"{dev.name}: max speed not readable (fan not responding?)"
        return self._fan_ctx

    # -- fans -----------------------------------------------------------------
    def fan_aos(self) -> set:
        f = self.p.fans
        return {(d.ao.module, d.ao.channel) for d in f.devices if d.ao} if f.enabled else set()

    def _fan_raw(self, pct: float) -> int:
        f = self.p.fans
        return round(f.ao_raw_0 + pct / 100 * (f.ao_raw_100 - f.ao_raw_0))

    def _check_status(self, dev, reader, item, when) -> None:
        keys = reader.status_keys()
        if not keys:
            return
        try:
            res = reader.read(dev.slave_id, keys)
        except RtuError as e:
            self.rec("fans", f"{item} status", FAIL, message=str(e))
            return
        for r in res.values():
            if r["severity"] == "fault":
                self.rec("fans", f"{item} {r['name']} {when}", FAIL, "OK", r["text"], "Fan reports a fault")
            elif r["severity"] == "warn":
                self.rec("fans", f"{item} {r['name']} {when}", WARN, "OK", r["text"], "Fan reports a warning")
            elif r["error"]:
                self.rec("fans", f"{item} {r['name']} {when}", WARN, "", "n/a", r["error"])

    def step_fans(self):
        f = self.p.fans
        if not f.enabled:
            return
        models = load_models(self.p.fan_models)
        serials = self.scan.serial_modules()
        if len(serials) < f.serial_module:
            self.rec("fans", "750-652 serial module", FAIL, f"serial module #{f.serial_module}",
                     f"{len(serials)} found", "No 750-652 found - cannot read the fans")
            return
        sm = serials[f.serial_module - 1]
        tr = transport_for(self.client, sm, f.byte_order)
        master = RtuMaster(tr, timeout=f.rtu_timeout_s, retries=1)
        try:
            tr.initialize()
        except Exception as e:
            self.rec("fans", f"750-652 at position {sm.position}", FAIL, "init handshake", "",
                     f"Serial module did not initialize: {e}")
            return

        # 1) communication, identification and status at rest
        alive = []   # (device, reader, ao_module, max_rpm)
        for dev in f.devices:
            self.check_cancel()
            item = f"{dev.name} (slave {dev.slave_id})"
            model_key = dev.model or f.model
            if model_key not in models:
                self.rec("fans", item, FAIL, message=f"Unknown fan model '{model_key}'")
                continue
            reader = FanReader(master, models[model_key])
            try:
                snap = reader.read(dev.slave_id)
            except RtuError as e:
                snap = {}
            sp = snap.get(reader.model["speed_point"])
            if not sp or sp["value"] is None:
                self.rec("fans", f"{item} communication", FAIL, "responds", "no response",
                         "Check RS-485 wiring, termination, slave address, baud rate/parity"
                         + (f" ({sp['error']})" if sp and sp["error"] else ""))
                continue
            summary = "; ".join(f"{r['name']}={r['text']}" for r in snap.values() if r["error"] is None)
            self.rec("fans", f"{item} communication", PASS, "responds", f"{sp['value']:.0f} rpm at rest",
                     f"model {model_key}")
            self.rec("fans", f"{item} snapshot", INFO, "", summary)
            for r in snap.values():
                if r["severity"] == "warn" and r["key"] not in reader.status_keys():
                    self.rec("fans", f"{item} {r['name']}", WARN, "", r["text"], r["error"] or "")
            self._check_status(dev, reader, item, "at rest")

            if f.max_rpm == "auto":
                mx = snap.get(reader.model.get("max_speed_point") or "", {}).get("value")
                if not mx:
                    self.rec("fans", f"{item} max speed", FAIL, message="max_rpm: auto but the fan model "
                             "has no readable max speed point - set fans.max_rpm")
                    continue
            else:
                mx = float(f.max_rpm)
            if not dev.ao:
                self.rec("fans", f"{item} speed test", WARN, message="No AO assigned to this fan - speed test skipped")
                continue
            aom = self.point_module(dev.ao.module, (KIND_AO,), "fans", f"{item} AO {dev.ao.module}.{dev.ao.channel}")
            if not aom or not 1 <= dev.ao.channel <= aom.out_words:
                if aom:
                    self.rec("fans", f"{item} AO", FAIL, message=f"AO channel {dev.ao.channel} does not exist")
                continue
            alive.append((dev, reader, aom, mx))
        if not alive:
            return

        # 2) speed steps commanded through the analog outputs
        speeds = f.speeds_pct
        try:
            for step_i in range(len(speeds)):
                self.check_cancel()
                targets = {}
                for i, (dev, _r, aom, _mx) in enumerate(alive):
                    pct = speeds[(step_i + i) % len(speeds)] if f.stagger else speeds[step_i]
                    targets[dev.slave_id] = pct
                    wago.write_ao(self.client, aom, dev.ao.channel - 1, self._fan_raw(pct))
                self.progress["step"] = f"fans {step_i + 1}/{len(speeds)} - settling {f.settle_s:.0f}s"
                self.sleep(f.settle_s)
                for dev, reader, aom, mx in alive:
                    pct = targets[dev.slave_id]
                    item = f"{dev.name} @ {pct:g}% (AO {dev.ao.module}.{dev.ao.channel})"
                    want, tol = pct / 100 * mx, f.tolerance_pct / 100 * mx
                    try:
                        rpm = reader.speed(dev.slave_id)
                    except RtuError as e:
                        self.rec("fans", item, FAIL, f"{want:.0f} rpm", "no response", str(e))
                        continue
                    ok = abs(rpm - want) <= tol
                    self.rec("fans", item, PASS if ok else FAIL, f"{want:.0f} ±{tol:.0f} rpm", f"{rpm:.0f} rpm",
                             "" if ok else ("Fan not turning - check AO wiring to fan 0-10V input, enable, supply"
                                            if rpm < 0.05 * mx and want > 0 else
                                            "Speed out of tolerance - check AO wiring/scaling, fan, blockage"))
                    self._check_status(dev, reader, item, "running")
        finally:
            for dev, _r, aom, _mx in alive:
                try:
                    wago.write_ao(self.client, aom, dev.ao.channel - 1, f.ao_raw_0)
                except Exception:
                    pass


class _NodeDown(Exception):
    pass


class RunManager:
    def __init__(self, pool: ConnectionPool):
        self.pool = pool
        self.runs: dict[int, dict] = {}
        self.busy_nodes: set[int] = set()
        self._lock = threading.Lock()

    def start(self, nodes: list[dict], profile: Profile, profile_yaml: str, operator: str, notes: str) -> int:
        with self._lock:
            busy = [n["name"] for n in nodes if n["id"] in self.busy_nodes]
            if busy:
                raise ValueError("Already under test: " + ", ".join(busy))
            self.busy_nodes.update(n["id"] for n in nodes)
        run_id = storage.create_run(operator, notes, profile.name, profile_yaml, [n["id"] for n in nodes])
        cancel = threading.Event()
        progress = {n["id"]: {"node_id": n["id"], "name": n["name"], "address": n["address"],
                              "state": "queued", "step": "", "pass": 0, "fail": 0, "warn": 0,
                              "message": ""} for n in nodes}
        self.runs[run_id] = {"cancel": cancel, "progress": progress, "started": time.time()}
        threading.Thread(target=self._run, args=(run_id, nodes, profile, cancel, progress),
                         daemon=True).start()
        return run_id

    def _run(self, run_id, nodes, profile, cancel, progress):
        try:
            with ThreadPoolExecutor(max_workers=max(1, profile.parallel_nodes)) as ex:
                for n in nodes:
                    ex.submit(NodeTester(run_id, n, profile, self.pool, cancel, progress[n["id"]]).run)
            summary = {
                "nodes": len(nodes),
                "nodes_ok": sum(1 for p in progress.values() if p["state"] == "done" and not p["fail"]),
                "nodes_failed": sum(1 for p in progress.values() if p["fail"] or p["state"] == "error"),
                "pass": sum(p["pass"] for p in progress.values()),
                "fail": sum(p["fail"] for p in progress.values()),
                "warn": sum(p["warn"] for p in progress.values()),
                "sensor_faults": sum(p.get("sensor", 0) for p in progress.values()),
                "cases_run": sum(p.get("cases", 0) for p in progress.values()),
                "cases_failed": sum(p.get("cases_failed", 0) for p in progress.values()),
                "burn_in_cycles": profile.test_cases.burn_in_cycles if "test_cases" in profile.steps else 0,
            }
            storage.finish_run(run_id, "cancelled" if cancel.is_set() else "finished", summary)
        finally:
            with self._lock:
                self.busy_nodes.difference_update(n["id"] for n in nodes)

    def status(self, run_id: int):
        r = self.runs.get(run_id)
        return list(r["progress"].values()) if r else None

    def cancel(self, run_id: int):
        r = self.runs.get(run_id)
        if r:
            r["cancel"].set()
