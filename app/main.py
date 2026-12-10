"""Web API and UI for the WAGO 750-362 node tester."""
from __future__ import annotations

import csv
import html
import io
import ipaddress
import os
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, PlainTextResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import profile as prof
from . import group, pdf_report, storage, wago
from .shared import SharedReads
from . import settings as site
from .catalog import KIND_AO
from .modbus_tcp import ConnectionPool, ModbusError
from .fans import FanReader, load_models
from .rtu import RtuError, RtuMaster, transport_for
from .sequence import RunManager

STATIC = Path(__file__).parent / "static"
app = FastAPI(title="WAGO Node Tester")
pool = ConnectionPool(timeout=2.0)
# Live I/O and fan auto-read from several browsers share one read per node / fan
shared = SharedReads()
IO_SHARE_S = 0.4          # browsers poll Live I/O every 0.5 s
FAN_SHARE_S = 1.5         # fan auto-read every 2 s
runs = RunManager(pool)
_scans: dict[str, wago.NodeScan] = {}   # last scan per address (for live I/O)


def _sim_config():
    """Layout + fan AO wiring for embedded simulated nodes (read whenever a node starts)."""
    from simulator.sim import key_to_code
    keys = site.load().get("sim_layout")
    layout = [key_to_code(k) for k in keys] if keys else None
    fan_ao = {}
    try:
        devs = prof.load_profile().fans.devices
        fan_ao = {d.slave_id: (d.ao.module, d.ao.channel) for d in devs if d.ao}
    except Exception:
        pass
    # Group fans (Setup page) hang on channel 1 of the node's 0-10 V output module
    try:
        from simulator.sim import LAYOUT
        from .catalog import decode_module
        from types import SimpleNamespace
        mods = [decode_module(i + 1, c) for i, c in enumerate(layout or LAYOUT)]
        m = group.master_ao_module(SimpleNamespace(modules=mods))
        if m:
            for sid in site.load()["group"]["fan_ids"]:
                fan_ao.setdefault(sid, (m.position, 1))
    except Exception:
        pass
    return layout, fan_ao or None


@app.on_event("startup")
def _startup():
    from simulator.sim import configure_embedded
    configure_embedded(_sim_config)
    prof.ensure_profile()
    storage.db()
    storage.mark_interrupted_runs()


def _err(e: Exception, code=502):
    raise HTTPException(code, f"{type(e).__name__}: {e}")


def _get_scan(address: str, rescan=False) -> wago.NodeScan:
    sc = _scans.get(address)
    if sc is None or rescan:
        p = prof.load_profile()
        client = pool.get(address)
        client.timeout = p.modbus_timeout_s
        sc = wago.scan(client, address, p.module_overrides)
        _scans[address] = sc
    return sc


# ---- single node ----------------------------------------------------------

class AddressIn(BaseModel):
    address: str


@app.post("/api/node/scan")
def node_scan(body: AddressIn):
    try:
        sc = _get_scan(body.address.strip(), rescan=True)
    except (ModbusError, OSError) as e:
        _err(e)
    d = sc.to_dict()
    exp = prof.load_profile().expected_layout
    d["expected_layout"] = exp
    d["layout_match"] = (exp == sc.layout_keys()) if exp else None
    return d


@app.get("/api/node/io")
def node_io(address: str):
    def read():
        sc = _get_scan(address)
        client = pool.get(address)
        inp, out = wago.read_images(client, sc)
        status = wago.read_coupler_status(client)
        return {"timestamp": time.time(), "coupler": status, "modules": wago.decode_io(sc, inp, out)}
    try:
        return shared.get(("io", address), read, IO_SHARE_S)
    except (ModbusError, OSError) as e:
        _err(e)


def _io_changed(address: str):
    """An output was written: the next Live I/O request reads the coupler again."""
    shared.invalidate(lambda k: k == ("io", address))


class DoIn(BaseModel):
    address: str
    module: int
    channel: int     # 1-based
    value: bool


@app.post("/api/node/do")
def node_do(body: DoIn):
    try:
        sc = _get_scan(body.address)
        wago.write_do(pool.get(body.address), sc.module(body.module), body.channel - 1, body.value)
        _io_changed(body.address)
    except (KeyError, ValueError) as e:
        _err(e, 400)
    except (ModbusError, OSError) as e:
        _err(e)
    return {"ok": True}


class AoIn(BaseModel):
    address: str
    module: int
    channel: int
    raw: int


@app.post("/api/node/ao")
def node_ao(body: AoIn):
    try:
        sc = _get_scan(body.address)
        wago.write_ao(pool.get(body.address), sc.module(body.module), body.channel - 1, body.raw)
        _io_changed(body.address)
    except (KeyError, ValueError) as e:
        _err(e, 400)
    except (ModbusError, OSError) as e:
        _err(e)
    return {"ok": True}


@app.post("/api/node/outputs-off")
def node_outputs_off(body: AddressIn):
    try:
        wago.all_outputs_off(pool.get(body.address), _get_scan(body.address))
        _io_changed(body.address)
    except (ModbusError, OSError) as e:
        _err(e)
    return {"ok": True}


class RtuIn(BaseModel):
    address: str
    module: int                  # K-bus position of the 750-652
    slave: int = 1
    function: int = 3            # 3, 4, 6, 16
    register: int = 0
    count: int = 1
    values: list[int] = []
    byte_order: str = "low_first"
    timeout: float = 1.0


@app.post("/api/node/rtu")
def node_rtu(body: RtuIn):
    try:
        sc = _get_scan(body.address)
        m = sc.module(body.module)
        if m.code != 652:
            raise ValueError(f"module {body.module} is {m.key}, not a 750-652")
        master = RtuMaster(transport_for(pool.get(body.address), m, body.byte_order),
                           timeout=body.timeout, retries=0)
    except (KeyError, ValueError) as e:
        _err(e, 400)
    except (ModbusError, OSError) as e:
        _err(e)
    result, error = None, None
    try:
        if body.function == 3:
            result = master.read_holding_registers(body.slave, body.register, body.count)
        elif body.function == 4:
            result = master.read_input_registers(body.slave, body.register, body.count)
        elif body.function == 6:
            master.write_single_register(body.slave, body.register, (body.values or [0])[0])
        elif body.function == 16:
            master.write_multiple_registers(body.slave, body.register, body.values)
        else:
            raise HTTPException(400, "supported functions: 3, 4, 6, 16")
    except (RtuError, ModbusError) as e:
        error = str(e)
    return {"result": result, "error": error, "tx": master.last_tx.hex(" "), "rx": master.last_rx.hex(" ")}


@app.get("/api/fan-models")
def fan_models():
    try:
        models = load_models(prof.load_profile().fan_models)
    except Exception as e:
        raise HTTPException(400, f"Fan model definitions invalid: {e}")
    return [{"key": k, "name": m.get("name", k), "manufacturer": m.get("manufacturer", ""),
             "default": k == prof.load_profile().fans.model} for k, m in models.items()]


class FanReadIn(BaseModel):
    address: str
    module: int
    slave: int
    model: str
    byte_order: str = "low_first"
    timeout: float = 1.0
    auto: bool = False       # periodic auto-read: may share a result up to FAN_SHARE_S old


@app.post("/api/node/fan-read")
def fan_read(body: FanReadIn):
    try:
        models = load_models(prof.load_profile().fan_models)
        if body.model not in models:
            raise ValueError(f"unknown fan model {body.model}")
        sc = _get_scan(body.address)
        m = sc.module(body.module)
        if m.code != 652:
            raise ValueError(f"module {body.module} is {m.key}, not a 750-652")
        def read():
            master = RtuMaster(transport_for(pool.get(body.address), m, body.byte_order),
                               timeout=body.timeout, retries=0)
            return FanReader(master, models[body.model]).read(body.slave)
        # a click on Read never gets an old result, but joins a read of the same fan still running
        key = ("fan", body.address, body.module, body.slave, body.model, body.byte_order, body.timeout)
        res = shared.get(key, read, FAN_SHARE_S if body.auto else 0.0)
    except (KeyError, ValueError) as e:
        _err(e, 400)
    except (ModbusError, OSError) as e:
        _err(e)
    return list(res.values())


@app.get("/api/node/serial-status")
def serial_status(address: str, module: int, byte_order: str = "low_first"):
    try:
        sc = _get_scan(address)
        t = transport_for(pool.get(address), sc.module(module), byte_order)
        return t.status()
    except (KeyError, ValueError) as e:
        _err(e, 400)
    except (ModbusError, OSError) as e:
        _err(e)


@app.post("/api/node/serial-init")
def serial_init(body: RtuIn):
    try:
        sc = _get_scan(body.address)
        t = transport_for(pool.get(body.address), sc.module(body.module), body.byte_order)
        t.initialize()
        return t.status()
    except (KeyError, ValueError) as e:
        _err(e, 400)
    except (ModbusError, OSError, RtuError) as e:
        _err(e)


# ---- fleet -----------------------------------------------------------------

class NodeIn(BaseModel):
    name: str
    address: str
    location: str = ""
    notes: str = ""


@app.get("/api/nodes")
def nodes_list():
    return storage.list_nodes()


@app.post("/api/nodes")
def nodes_add(body: NodeIn):
    if not body.name.strip() or not body.address.strip():
        raise HTTPException(400, "name and address are required")
    storage.add_node(body.name.strip(), body.address.strip(), body.location, body.notes)
    return storage.list_nodes()


@app.put("/api/nodes/{node_id}")
def nodes_update(node_id: int, body: NodeIn):
    storage.update_node(node_id, body.name, body.address, body.location, body.notes)
    return storage.list_nodes()


@app.delete("/api/nodes/{node_id}")
def nodes_delete(node_id: int):
    storage.delete_node(node_id)
    return storage.list_nodes()


class ImportIn(BaseModel):
    csv: str = ""
    # or generate a range
    prefix: str = ""
    first_ip: str = ""
    count: int = 0
    port: Optional[int] = None


@app.post("/api/nodes/import")
def nodes_import(body: ImportIn):
    added = 0
    if body.csv.strip():
        for row in csv.reader(io.StringIO(body.csv.strip())):
            row = [c.strip() for c in row]
            if len(row) < 2 or row[0].lower() == "name":
                continue
            storage.add_node(row[0], row[1], row[2] if len(row) > 2 else "", row[3] if len(row) > 3 else "")
            added += 1
    elif body.first_ip and body.count:
        try:
            ip = ipaddress.ip_address(body.first_ip.strip())
        except ValueError as e:
            raise HTTPException(400, str(e))
        for i in range(min(body.count, 255)):
            addr = str(ip + i) + (f":{body.port}" if body.port else "")
            storage.add_node(f"{body.prefix or 'Node'}{i + 1:02d}", addr)
            added += 1
    return {"added": added, "nodes": storage.list_nodes()}


def _check_node(n: dict, p) -> dict:
    t0 = time.time()
    try:
        client = pool.get(n["address"])
        client.timeout = min(p.modbus_timeout_s, 1.5)
        sc = wago.scan(client, n["address"], p.module_overrides)
        _scans[n["address"]] = sc
        keys = sc.layout_keys()
        return {"id": n["id"], "online": True, "modules": len(keys),
                "layout_match": (keys == p.expected_layout) if p.expected_layout else None,
                "warnings": sc.warnings, "ms": round((time.time() - t0) * 1000)}
    except Exception as e:
        return {"id": n["id"], "online": False, "error": str(e)}


def _node(node_id: int) -> dict:
    n = next((x for x in storage.list_nodes() if x["id"] == node_id), None)
    if n is None:
        raise HTTPException(404, "node not found")
    return n


@app.post("/api/nodes/scan-all")
def nodes_scan_all():
    nodes = storage.list_nodes()
    p = prof.load_profile()
    with ThreadPoolExecutor(max_workers=25) as ex:
        return list(ex.map(lambda n: _check_node(n, p), nodes))


@app.post("/api/nodes/{node_id}/check")
def nodes_check_one(node_id: int):
    return _check_node(_node(node_id), prof.load_profile())


@app.post("/api/nodes/{node_id}/reboot")
def nodes_reboot(node_id: int):
    """Software reset of the coupler (register 0x2040). Outputs drop to 0 while it restarts."""
    n = _node(node_id)
    if node_id in runs.busy_nodes:
        raise HTTPException(409, f"{n['name']} is under test - stop the run first")
    client = pool.get(n["address"])
    client.timeout = 2.0
    try:
        acked = wago.reboot_coupler(client)
    except (ModbusError, OSError) as e:
        _err(e)
    finally:
        _scans.pop(n["address"], None)
        shared.invalidate(lambda k: len(k) > 1 and k[1] == n["address"])
    return {"ok": True, "acknowledged": acked, "address": n["address"]}


# ---- group: fleet-wide fan speeds and master fan speed ----------------------

def _group_scan(address: str) -> wago.NodeScan:
    sc = _scans.get(address)
    if sc is None:
        p = prof.load_profile()
        client = pool.get(address)
        client.timeout = min(p.modbus_timeout_s, 1.5)
        sc = wago.scan(client, address, p.module_overrides)
        _scans[address] = sc
    return sc


def _group_pass() -> dict:
    """One background read of the whole fleet (runs in the poller thread)."""
    p = prof.load_profile()
    model = load_models(p.fan_models)[group.SIMPLE_MODEL]
    gs = site.load()["group"]
    nodes = group.status(storage.list_nodes(), p, model, _group_scan, lambda a: _scans.pop(a, None),
                         pool, set(runs.busy_nodes), gs["fan_ids"], gs["fan_hold_s"], gs["fan_delay_s"],
                         gs.get("temps"))
    return {"nodes": nodes, "pass_end": time.time(),
            "fans": [{"name": f"Fan {i + 1}", "id": sid} for i, sid in enumerate(gs["fan_ids"])]}


group_poller = group.GroupPoller(_group_pass, lambda: site.load()["group"])


def _group_enabled():
    if not site.load()["group"]["enabled"]:
        raise HTTPException(403, "Group mode is turned off (Setup page)")


@app.get("/api/group/status")
def group_status(fresh: bool = False, client: str = "", auto: bool = True):
    """Latest background reading. fresh=1 waits for a pass that starts after this request.
    client / auto: the browser's id and its "Auto refresh" box; with no browser on auto the
    poller stays quiet."""
    _group_enabled()
    group_poller.touch(client[:64], auto)
    if fresh:
        group_poller.wait_fresh()
    elif group_poller.snapshot is None:
        group_poller.wait_first()
    gs = site.load()["group"]
    snap = group_poller.snapshot or {"nodes": [], "pass_end": None,
                                     "fans": [{"name": f"Fan {i + 1}", "id": sid} for i, sid in enumerate(gs["fan_ids"])]}
    now = time.time()
    nxt = group_poller.next_at
    return {**snap, "master_volts": site.load().get("group_master_volts"), "settings": gs,
            "timestamp": now, "reading": group_poller.running, "error": group_poller.last_error,
            "next_in": None if nxt is None or group_poller.running else round(max(0.0, nxt - now), 1),
            "auto": group_poller.auto}


@app.post("/api/group/refresh")
def group_refresh():
    _group_enabled()
    group_poller.refresh()
    return {"ok": True}


@app.post("/api/group/reset-counters")
def group_reset_counters():
    group.reset_counters()
    return {"ok": True}


class MasterIn(BaseModel):
    volts: float


@app.post("/api/group/master")
def group_master(body: MasterIn):
    if not site.load()["group"]["enabled"]:
        raise HTTPException(403, "Group mode is turned off (Setup page)")
    if not 0.0 <= body.volts <= 10.0:
        raise HTTPException(400, "master fan speed must be 0.0 … 10.0 V")
    results = group.write_master(storage.list_nodes(), body.volts, _group_scan,
                                 lambda a: _scans.pop(a, None), pool, set(runs.busy_nodes))
    site.set_group_master(body.volts)
    if group_poller.auto:                 # read the fans again with the new setpoint
        group_poller.refresh()            # (auto refresh off: the page asks for one pass itself)
    return {"volts": round(body.volts, 3), "results": results,
            "ok": sum(1 for r in results if r["ok"]), "total": len(results)}


# ---- profile ---------------------------------------------------------------

@app.get("/api/profile", response_class=PlainTextResponse)
def profile_get():
    return prof.load_profile_text()


class ProfileIn(BaseModel):
    yaml: str


@app.put("/api/profile")
def profile_put(body: ProfileIn):
    try:
        p = prof.save_profile_text(body.yaml)
    except Exception as e:
        raise HTTPException(400, f"Profile not saved: {e}")
    _scans.clear()
    return {"ok": True, "name": p.name}


@app.post("/api/profile/learn")
def profile_learn(body: AddressIn):
    try:
        sc = _get_scan(body.address.strip(), rescan=True)
    except (ModbusError, OSError) as e:
        _err(e)
    prof.set_expected_layout(sc.layout_keys())
    return {"ok": True, "layout": sc.layout_keys()}


@app.get("/api/profile/default", response_class=PlainTextResponse)
def profile_default():
    return prof.DEFAULT_PROFILE.read_text()


# ---- test runs -------------------------------------------------------------

class RunIn(BaseModel):
    node_ids: list[int]
    operator: str = ""
    notes: str = ""


@app.post("/api/runs")
def run_start(body: RunIn):
    nodes = storage.get_nodes(body.node_ids)
    if not nodes:
        raise HTTPException(400, "select at least one node")
    text = prof.load_profile_text()
    try:
        p = prof.parse_profile(text)
        run_id = runs.start(nodes, p, text, body.operator, body.notes)
    except ValueError as e:
        raise HTTPException(409, str(e))
    return {"run_id": run_id}


@app.get("/api/runs")
def run_list():
    return storage.list_runs()


@app.get("/api/runs/{run_id}")
def run_get(run_id: int):
    r = storage.get_run(run_id)
    if not r:
        raise HTTPException(404, "run not found")
    r.pop("profile_yaml", None)
    r["progress"] = runs.status(run_id)
    r["problems"] = storage.get_results(run_id, only_problems=True)
    return r


@app.get("/api/runs/{run_id}/results")
def run_results(run_id: int):
    return storage.get_results(run_id)


@app.get("/api/runs/{run_id}/cases")
def run_cases(run_id: int):
    """Test case results of a run (without traces) - for the burn-in matrix."""
    return storage.get_cases(run_id)


@app.get("/api/runs/{run_id}/cases/{case_id}")
def run_case(run_id: int, case_id: int):
    rows = storage.get_cases(run_id, with_trace=True, case_id=case_id)
    if not rows:
        raise HTTPException(404, "test case result not found")
    return rows[0]


@app.post("/api/runs/{run_id}/cancel")
def run_cancel(run_id: int):
    runs.cancel(run_id)
    return {"ok": True}


@app.get("/api/runs/{run_id}/csv")
def run_csv(run_id: int, problems: bool = True):
    rows = storage.get_results(run_id, only_problems=problems)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Node", "Address", "Step", "Item", "Status", "Expected", "Actual", "Message", "Time"])
    for r in rows:
        w.writerow([r["node_name"], r["address"], r["step"], r["item"], r["status"], r["expected"],
                    r["actual"], r["message"], time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(r["ts"]))])
    kind = "punchlist" if problems else "results"
    return Response(buf.getvalue(), media_type="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="run{run_id}_{kind}.csv"'})


@app.get("/api/runs/{run_id}/report", response_class=HTMLResponse)
def run_report(run_id: int, full: bool = False):
    r = storage.get_run(run_id)
    if not r:
        raise HTTPException(404, "run not found")
    rows = storage.get_results(run_id, only_problems=not full)
    e = html.escape
    started = time.strftime("%Y-%m-%d %H:%M", time.localtime(r["started"]))
    s = r["summary"] or {}
    body = []
    current = None
    for row in rows:
        if row["node_name"] != current:
            if current is not None:
                body.append("</tbody></table>")
            current = row["node_name"]
            body.append(f"<h2>{e(current)} <small>{e(row['address'])}</small></h2>"
                        "<table><thead><tr><th>☐</th><th>Status</th><th>Step</th><th>Item</th>"
                        "<th>Expected</th><th>Actual</th><th>Problem</th></tr></thead><tbody>")
        body.append(f"<tr class='{row['status']}'><td>☐</td><td>{row['status']}</td><td>{e(row['step'])}</td>"
                    f"<td>{e(row['item'])}</td><td>{e(row['expected'])}</td><td>{e(row['actual'])}</td>"
                    f"<td>{e(row['message'])}</td></tr>")
    if current is not None:
        body.append("</tbody></table>")
    if not rows:
        body.append("<p class='ok'>No problems found. All nodes passed.</p>")
    title = "Full test results" if full else "Punch list"
    return f"""<!DOCTYPE html><html><head><meta charset="utf-8"><title>Run {run_id} {title}</title>
<style>body{{font:13px system-ui,sans-serif;margin:24px;color:#222}}h1{{margin:0}}
h2{{margin:22px 0 6px;font-size:16px}}h2 small{{color:#777;font-weight:normal}}
table{{border-collapse:collapse;width:100%}}th,td{{border:1px solid #ccc;padding:4px 6px;text-align:left;vertical-align:top}}
th{{background:#f2f2f2}}tr.FAIL td:nth-child(2){{color:#b00;font-weight:bold}}tr.WARN td:nth-child(2){{color:#a60;font-weight:bold}}
tr.PASS td:nth-child(2){{color:#080}}.meta{{color:#555;margin:6px 0 12px}}.ok{{color:#080;font-size:16px}}
@media print{{button{{display:none}}}}</style></head><body>
<div style="float:right;text-align:right">{'<img src="/api/logo" style="max-height:56px;max-width:220px"><br>' if site.logo_path() else ''}
<button onclick="print()">Print</button></div>
<h1>Run #{run_id} – {title}</h1>{f'<div class="meta">{e(site.load()["site_name"])}</div>' if site.load()["site_name"] else ''}
<div class="meta">Started {started} · Operator: {e(r['operator'] or '-')} · Profile: {e(r['profile_name'] or '')}
 · Nodes: {s.get('nodes', '?')} · Passed: {s.get('nodes_ok', '?')} · Failed: {s.get('nodes_failed', '?')}
 · Failures: {s.get('fail', '?')} · Warnings: {s.get('warn', '?')}
 · Sensor faults (broken wire / short): {s.get('sensor_faults', '?')}<br>{e(r['notes'] or '')}</div>
{''.join(body)}</body></html>"""


@app.get("/api/runs/{run_id}/pdf")
def run_pdf(run_id: int, full: bool = False):
    r = storage.get_run(run_id)
    if not r:
        raise HTTPException(404, "run not found")
    rows = storage.get_results(run_id, only_problems=not full)
    data = pdf_report.build(r, rows, full)
    kind = "results" if full else "punchlist"
    return Response(data, media_type="application/pdf",
                    headers={"Content-Disposition": f'attachment; filename="run{run_id}_{kind}.pdf"'})


# ---- simulator setup ---------------------------------------------------------

def _sim_options():
    from .catalog import CATALOG, KIND_AI, KIND_AO
    parts = site.load().get("digital_parts", {})
    opts = []
    for prefix, kind, word in (("DI", "Digital inputs", "inputs"), ("DO", "Digital outputs", "outputs")):
        for n in (2, 4, 8, 16):
            k = f"{prefix}{n}"
            opts.append({"key": k, "group": kind, "label": f"{n} digital {word}" + (f" ({parts[k]})" if parts.get(k) else "")})
    groups = {KIND_AI: "Analog inputs", KIND_AO: "Analog outputs"}
    for code, e in sorted(CATALOG.items()):
        opts.append({"key": f"750-{code}", "group": groups.get(e.kind, "Specialty"), "label": f"750-{code} – {e.description}"})
    return opts


def _sim_preview(keys: list[str]) -> dict:
    from simulator.sim import key_to_code
    from .catalog import build_process_image, decode_module
    overrides = prof.load_profile().module_overrides
    mods = [decode_module(i + 1, key_to_code(k), overrides) for i, k in enumerate(keys)]
    unknown = [m.key for m in mods if m.kind == "UNKNOWN"]
    if unknown:
        raise ValueError("Not in the module catalog: " + ", ".join(unknown))
    img = build_process_image(mods)
    return wago.NodeScan("simulate", {"code": 362, "part": "750-362"}, mods, img, []).to_dict()


class SimLayoutIn(BaseModel):
    layout: list[str]


@app.get("/api/sim")
def sim_get():
    from simulator.sim import LAYOUT
    from .catalog import decode_module
    default = [decode_module(i + 1, c).key for i, c in enumerate(LAYOUT)]
    keys = site.load().get("sim_layout") or default
    return {"layout": keys, "default": default, "is_default": not site.load().get("sim_layout"),
            "options": _sim_options(), "expected_layout": prof.load_profile().expected_layout,
            "preview": _sim_preview(keys)}


@app.post("/api/sim/preview")
def sim_preview(body: SimLayoutIn):
    try:
        return _sim_preview(body.layout)
    except ValueError as e:
        raise HTTPException(400, str(e))


def _restart_sim_nodes():
    from simulator.sim import reset_embedded
    reset_embedded()
    from .modbus_tcp import is_simulated
    for addr in [a for a in _scans if is_simulated(a)]:
        _scans.pop(addr, None)


@app.put("/api/sim")
def sim_put(body: SimLayoutIn):
    if not body.layout:
        raise HTTPException(400, "add at least one module")
    if len(body.layout) > 64:
        raise HTTPException(400, "a node can hold at most 64 modules")
    try:
        _sim_preview(body.layout)
    except ValueError as e:
        raise HTTPException(400, str(e))
    site.set_sim_layout(body.layout)
    _restart_sim_nodes()
    return sim_get()


@app.delete("/api/sim")
def sim_reset():
    site.set_sim_layout(None)
    _restart_sim_nodes()
    return sim_get()


# ---- setup -----------------------------------------------------------------

@app.get("/api/settings")
def settings_get():
    s = site.load()
    s["has_logo"] = site.logo_path() is not None
    s["version"] = APP_VERSION
    return s


class SettingsIn(BaseModel):
    site_name: Optional[str] = None
    digital_parts: Optional[dict] = None
    group: Optional[dict] = None


@app.put("/api/settings")
def settings_put(body: SettingsIn):
    try:
        return site.save(body.model_dump(exclude_none=True))
    except ValueError as e:
        raise HTTPException(400, str(e))


class LogoIn(BaseModel):
    filename: str
    data: str      # base64 (data URL accepted)


@app.post("/api/settings/logo")
def logo_upload(body: LogoIn):
    try:
        site.set_logo(body.filename, body.data)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"ok": True}


@app.delete("/api/settings/logo")
def logo_delete():
    site.remove_logo()
    return {"ok": True}


@app.get("/api/logo")
def logo_get():
    p = site.logo_path()
    if not p:
        raise HTTPException(404, "no logo")
    ext = p.suffix.lower().lstrip(".")
    return FileResponse(p, media_type=site.LOGO_TYPES.get(ext, "application/octet-stream"),
                        headers={"Cache-Control": "no-cache"})


# ---- static UI -------------------------------------------------------------

APP_VERSION = os.environ.get("APP_VERSION", "dev")


@app.get("/api/health")
def health():
    return {"ok": True, "version": APP_VERSION}


@app.middleware("http")
async def _no_stale_ui(request, call_next):
    """Browsers must re-check the page and its scripts after an update (cheap 304 if unchanged)."""
    resp = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static/"):
        resp.headers["Cache-Control"] = "no-cache"
    return resp


app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")
