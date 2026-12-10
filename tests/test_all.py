import asyncio
import os
import socket
import tempfile
import threading
import time

import pytest

os.environ["DATA_DIR"] = tempfile.mkdtemp()

from app import storage, wago  # noqa: E402
from app.catalog import build_process_image, decode_module  # noqa: E402
from app.modbus_tcp import ModbusTcpClient  # noqa: E402
from app.profile import load_profile_text, parse_profile  # noqa: E402
from app.rtu import RtuMaster, RtuTimeout, add_crc, check_crc, crc16, transport_for  # noqa: E402
from app.sequence import RunManager  # noqa: E402
from app.fans import FanReader, load_models  # noqa: E402
from app.modbus_tcp import ConnectionPool  # noqa: E402
from simulator import sim  # noqa: E402


# ---------------------------------------------------------------- unit tests

def test_crc_known_frame():
    assert add_crc(bytes.fromhex("01030000000A")) == bytes.fromhex("01030000000AC5CD")
    assert check_crc(bytes.fromhex("01030000000AC5CD"))
    assert crc16(b"") == 0xFFFF


def test_decode_digital_codes():
    m = decode_module(1, 0x8401)
    assert (m.kind, m.key, m.in_bits, m.out_bits) == ("DI", "DI4", 4, 0)
    m = decode_module(2, 0x8202)
    assert (m.kind, m.key, m.in_bits, m.out_bits) == ("DO", "DO2", 0, 2)
    m = decode_module(3, 0x8203)
    assert m.kind == "DIO"


def test_decode_complex_and_override():
    assert decode_module(1, 461).kind == "AI"
    assert decode_module(1, 559).kind == "AO"
    m = decode_module(1, 652)
    assert (m.kind, m.in_words, m.out_words) == ("SPECIAL", 24, 24)
    m = decode_module(1, 652, {"750-652": {"in_words": 12, "out_words": 12}})
    assert m.in_words == 12
    assert decode_module(1, 999).kind == "UNKNOWN"


def test_process_image_layout():
    mods = [decode_module(i + 1, c) for i, c in enumerate(sim.LAYOUT)]
    img = build_process_image(mods)
    # 2+2+4 AI words + 24 serial = 32 in; 4 AO + 24 serial = 28 out
    assert img["analog_in_words"] == 32 and img["analog_out_words"] == 28
    assert img["digital_in_bits"] == 16 and img["digital_out_bits"] == 8
    serial = mods[7]
    assert serial.in_word_offset == 8 and serial.out_word_offset == 4
    assert mods[2].do_offset == 0 and mods[1].di_offset == 8


def test_default_profile_valid():
    p = parse_profile(load_profile_text())
    assert p.expected_layout[-1] == "750-652"
    assert len(p.fans.devices) == 3


# --------------------------------------------------------- simulator fixture

def _free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    p = s.getsockname()[1]
    s.close()
    return p


@pytest.fixture(scope="module")
def sim_nodes():
    base = _free_port()
    while True:  # need 5 consecutive free ports
        try:
            socks = []
            for i in range(5):
                s = socket.socket()
                s.bind(("127.0.0.1", base + i))
                socks.append(s)
            for s in socks:
                s.close()
            break
        except OSError:
            for s in socks:
                s.close()
            base = _free_port()
    loop = asyncio.new_event_loop()
    t = threading.Thread(target=lambda: loop.run_until_complete(sim.main_async(5, base)), daemon=True)
    t.start()
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", base), 0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    return [f"127.0.0.1:{base + i}" for i in range(5)]


def _client(addr):
    host, port = addr.split(":")
    return ModbusTcpClient(host, int(port))


def test_scan(sim_nodes):
    c = _client(sim_nodes[0])
    sc = wago.scan(c, sim_nodes[0])
    assert sc.coupler["part"] == "750-362"
    assert sc.layout_keys() == ["DI8", "DI8", "DO8", "750-461", "750-461", "750-455", "750-559", "750-652"]
    assert sc.warnings == []


def test_io_read_write(sim_nodes):
    c = _client(sim_nodes[0])
    sc = wago.scan(c, sim_nodes[0])
    do = sc.module(3)
    wago.write_do(c, do, 1, True)            # DO 3.2 is looped back to DI 2.1 in the simulator
    time.sleep(0.05)
    assert wago.read_do(c, sc, do, 1)
    assert wago.read_di(c, sc, sc.module(2), 0)
    ao = sc.module(7)
    wago.write_ao(c, ao, 0, 12345)
    assert wago.read_ao(c, ao, 0) == 12345
    inp, out = wago.read_images(c, sc)
    io = wago.decode_io(sc, inp, out)
    rtd = io[3]["ai"][0]
    assert 20 < rtd["eng"] < 30
    wago.all_outputs_off(c, sc)
    assert not wago.read_do(c, sc, do, 1)


def test_rtu_through_652(sim_nodes):
    c = _client(sim_nodes[0])
    sc = wago.scan(c, sim_nodes[0])
    m = RtuMaster(transport_for(c, sc.serial_modules()[0]), timeout=1.0)
    assert m.read_input_registers(2, 0xD000, 1) == [0x0013]       # ebm-papst identification
    assert m.read_holding_registers(3, 0xD119, 1) == [3000]
    with pytest.raises(RtuTimeout):
        m.read_input_registers(9, 0xD000, 1)                       # no slave 9


def test_fan_models_valid():
    models = load_models()
    assert "ebmpapst" in models and "generic-example" in models
    with pytest.raises(ValueError):
        load_models({"bad": {"speed_point": "x", "points": {"y": {"register": 1}}}})


def test_fan_reader_follows_ao(sim_nodes):
    c = _client(sim_nodes[0])
    sc = wago.scan(c, sim_nodes[0])
    reader = FanReader(RtuMaster(transport_for(c, sc.serial_modules()[0]), timeout=1.0),
                       load_models()["ebmpapst"])
    snap = reader.read(1)
    assert snap["identification"]["severity"] is None
    assert snap["max_speed"]["value"] == 3000
    assert snap["motor_status"]["text"] == "OK"
    wago.write_ao(c, sc.module(7), 1, 16384)                      # AO 7.2 -> fan 1 at 50 %
    time.sleep(9)
    assert abs(reader.speed(1) - 1500) < 100
    wago.write_ao(c, sc.module(7), 1, 0)


def test_full_sequence(sim_nodes):
    text = load_profile_text().replace("settle_s: 15", "settle_s: 4").replace("on_time_s: 0.5", "on_time_s: 0.05")
    text = text.replace("feedback: []\n  #  - {do:", "feedback:\n    - {do: {module: 3, channel: 2}, di: {module: 2, channel: 1}}\n  #  - {do:")
    p = parse_profile(text)
    assert p.digital_outputs.feedback
    nodes = [{"id": storage.add_node(f"Node {i + 1}", a), "name": f"Node {i + 1}", "address": a}
             for i, a in enumerate(sim_nodes)]
    nodes = storage.list_nodes()
    rm = RunManager(ConnectionPool())
    run_id = rm.start(nodes, p, text, "pytest", "")
    deadline = time.time() + 120
    while storage.get_run(run_id)["status"] == "running":
        assert time.time() < deadline
        time.sleep(0.5)
    problems = storage.get_results(run_id, only_problems=True)
    by_node = {}
    for r in problems:
        by_node.setdefault(r["node_name"], []).append(r)
    assert "Node 1" not in by_node, by_node.get("Node 1")
    assert any("Fan 3 @" in r["item"] and r["status"] == "FAIL" for r in by_node["Node 2"])   # slow fan
    assert any("Warning" in r["item"] and "P_Limit" in r["actual"] for r in by_node["Node 2"])
    assert any("Fan 2" in r["item"] and "communication" in r["item"] for r in by_node["Node 3"])
    items4 = " ".join(r["item"] for r in by_node["Node 4"])
    assert "PT3" in items4 and "Leak" in items4
    sensor4 = [r for r in by_node["Node 4"] if r["step"] == "sensor diagnostics"]
    assert {r["item"].split(" (")[0] for r in sensor4} == {"PT3 inlet air", "Return pressure"}
    assert all(r["status"] == "FAIL" for r in sensor4)
    assert storage.get_run(run_id)["summary"]["sensor_faults"] == 2
    assert any(r["step"] == "layout" for r in by_node["Node 5"])
    all_rows = storage.get_results(run_id)
    fan_pass = [r for r in all_rows if r["node_name"] == "Node 1" and r["step"] == "fans" and "@" in r["item"]]
    assert len(fan_pass) == 9 and all(r["status"] == "PASS" for r in fan_pass)
    assert any(r["status"] == "PASS" and "feedback verified" in r["actual"] for r in all_rows)


# ------------------------------------------------------------ web API tests

def test_simulate_address_and_api():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        r = client.post("/api/node/scan", json={"address": "simulate"})
        assert r.status_code == 200, r.text
        assert r.json()["coupler"]["part"] == "750-362"
        assert len(r.json()["modules"]) == 8
        r = client.post("/api/node/scan", json={"address": "simulate5"})   # swapped-module scenario
        assert r.json()["layout_match"] is False
        io = client.get("/api/node/io", params={"address": "simulate"}).json()
        assert io["modules"][3]["ai"][0]["eng"] > 15
        assert io["coupler"]["ok"] is True
        r = client.post("/api/node/scan", json={"address": "simulate6"}).json()
        st = r["coupler"]["status"]
        assert (st["code"], st["arg"], st["ok"]) == (4, 6, False)
        assert "after I/O module 6" in st["detail"]
        io = client.get("/api/node/io", params={"address": "simulate6"}).json()
        assert io["coupler"]["blink"] == "4 – 6"


def test_blink_code_descriptions():
    from app.coupler_errors import describe
    assert describe(0, 0)["ok"]
    assert describe(6, 7)["detail"] == "Duplicate IP address in the network"
    assert describe(3, 0)["blink"] == "3"
    assert "Unknown" in describe(42, 1)["title"]


def test_settings_logo_and_pdf(sim_nodes):
    import base64
    from fastapi.testclient import TestClient
    from app.main import app
    png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==")
    with TestClient(app) as client:
        r = client.put("/api/settings", json={"site_name": "Test Site", "digital_parts": {"DI8": "750-1415"}})
        assert r.json()["site_name"] == "Test Site" and r.json()["digital_parts"]["DI8"] == "750-1415"
        r = client.post("/api/settings/logo", json={"filename": "logo.png",
                                                    "data": "data:image/png;base64," + base64.b64encode(png).decode()})
        assert r.status_code == 200
        assert client.get("/api/logo").content == png
        assert client.post("/api/settings/logo", json={"filename": "x.exe", "data": "AA=="}).status_code == 400
        runs = storage.list_runs()
        assert runs, "test_full_sequence must have created a run"
        pdf = client.get(f"/api/runs/{runs[0]['id']}/pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
        full = client.get(f"/api/runs/{runs[0]['id']}/pdf", params={"full": "true"})
        assert len(full.content) > len(pdf.content)
        client.delete("/api/settings/logo")
        assert client.get("/api/logo").status_code == 404


def test_channel_diag_rules():
    from app.catalog import channel_diag
    assert channel_diag(8500, "rtd")["code"] == "wire_break"
    assert channel_diag(0x8001, "rtd")["code"] == "short"
    assert channel_diag(0xF830, "rtd")["code"] == "short"        # -2000 = -200.0 degC limit
    assert channel_diag(235, "rtd") is None                       # 23.5 degC
    assert channel_diag(1500, "rtd_150")["code"] == "wire_break"   # 750-463: 150.0 degC limit
    assert channel_diag(0xFED4, "rtd_150")["code"] == "short"      # -300 = -30.0 degC limit
    assert channel_diag(1499, "rtd_150") is None
    assert channel_diag(0xFED5, "rtd_150") is None                 # -29.9 degC
    assert channel_diag(235, "rtd_150") is None
    assert channel_diag(0x0003, "lowbits_4_20")["code"] == "wire_break"
    assert channel_diag(0x7FFB, "lowbits_4_20")["code"] == "overrange"
    assert channel_diag(0x7FF9, "lowbits_4_20")["code"] == "overrange"
    assert channel_diag(0x4000, "lowbits_4_20") is None          # 12 mA
    assert channel_diag(0x0000, "lowbits_4_20") is None          # exactly 4 mA
    assert channel_diag(8500, "") is None


def test_simulator_layout_api():
    from fastapi.testclient import TestClient
    from app.main import app
    with TestClient(app) as client:
        r = client.get("/api/sim").json()
        assert r["is_default"] and r["layout"] == r["default"]
        assert any(o["key"] == "750-652" for o in r["options"])
        layout = ["DI16", "DO4", "750-460", "750-455", "750-550", "750-652"]
        assert client.post("/api/sim/preview", json={"layout": layout}).json()["image"]["digital_in_bits"] == 16
        assert client.put("/api/sim", json={"layout": ["DI8", "750-999"]}).status_code == 400
        assert client.put("/api/sim", json={"layout": ["XX"]}).status_code == 400
        r = client.put("/api/sim", json={"layout": layout})
        assert r.status_code == 200 and r.json()["layout"] == layout
        scan = client.post("/api/node/scan", json={"address": "simulate"}).json()
        assert [m["key"] for m in scan["modules"]] == layout
        io = client.get("/api/node/io", params={"address": "simulate"}).json()
        assert 15 < io["modules"][2]["ai"][0]["eng"] < 40           # 750-460 Pt100 reads a temperature
        r = client.delete("/api/sim").json()
        assert r["is_default"]
        scan = client.post("/api/node/scan", json={"address": "simulate"}).json()
        assert len(scan["modules"]) == 8


def test_simulate_address_matching():
    from app.modbus_tcp import is_simulated, simulated_index
    for a in ("simulate", "SIMULATE", "simulate2", "simulate:3", "simulate-4", " simulate6 "):
        assert is_simulated(a), a
    for a in ("simulator:5020", "simulator", "simulated", "10.0.0.5", "simulate:abc"):
        assert not is_simulated(a), a
    assert simulated_index("simulate") == 0 and simulated_index("simulate:3") == 2


def test_test_cases_burn_in(sim_nodes):
    text = load_profile_text()
    p = parse_profile(text)
    p.steps = ["test_cases"]
    p.test_cases.burn_in_cycles = 2
    p.test_cases.sample_interval_s = 0.25
    p.test_cases.cases[0].hold_s = 9
    p.test_cases.cases[1].hold_s = 9
    nodes = [n for n in storage.list_nodes() if n["address"] in (sim_nodes[0], sim_nodes[2])]
    assert len(nodes) == 2
    rm = RunManager(ConnectionPool())
    run_id = rm.start(nodes, p, text, "pytest", "burn-in")
    deadline = time.time() + 180
    while storage.get_run(run_id)["status"] == "running":
        assert time.time() < deadline
        time.sleep(0.5)
    run = storage.get_run(run_id)
    assert run["summary"]["cases_run"] == 8 and run["summary"]["burn_in_cycles"] == 2
    cases = storage.get_cases(run_id)
    good = [c for c in cases if c["address"] == sim_nodes[0]]
    bad = [c for c in cases if c["address"] == sim_nodes[2]]
    assert [c["status"] for c in good] == ["PASS"] * 4, [c["detail"] for c in good if c["status"] != "PASS"]
    # node 3 has a silent fan 2: its speed checks fail, everything else is evaluated
    assert all(c["status"] == "FAIL" for c in bad)
    exp = bad[0]["detail"]["expectations"]
    assert any(e["point"] == "Fan 2" and e["status"] == "FAIL" and "no reading" in e["actual"] for e in exp)
    assert any(e["point"] == "Fan 1" and e["status"] == "PASS" for e in exp)
    one = storage.get_cases(run_id, with_trace=True, case_id=good[0]["id"])[0]
    tr = one["trace"]
    assert len(tr["t"]) >= 20 and tr["t"][-1] >= 9
    labels = [s["label"] for s in tr["series"]]
    assert "Fan 1" in labels and any(l.startswith("PT1 supply water") for l in labels)
    fan1 = next(s for s in tr["series"] if s["label"] == "Fan 1")
    assert fan1["values"][-1] > 1300 and fan1["refs"] == [1500.0]
    di = next(s for s in tr["series"] if s["label"] == "DI 2.1")
    assert di["digital"] and di["values"][-1] == 1
    problems = storage.get_results(run_id, only_problems=True)
    assert problems and all(r["step"] == "test cases" for r in problems)
    from app import pdf_report
    short = pdf_report.build(run, problems, full=False)
    full = pdf_report.build(run, storage.get_results(run_id), full=True)
    assert short.startswith(b"%PDF") and len(full) > len(short)


def test_value_parsing():
    from app.testcases import parse_value, CaseError
    assert parse_value("5V") == (5.0, "v") and parse_value("50 %") == (50.0, "%")
    assert parse_value("on") == (True, "") and parse_value(False) == (False, "")
    assert parse_value("1500rpm") == (1500.0, "rpm") and parse_value(12) == (12.0, "")
    with pytest.raises(CaseError):
        parse_value("fast")


def test_ui_translations_complete():
    import sys as _sys
    from pathlib import Path
    _sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
    import i18n_keys
    keys, d = i18n_keys.keys(), i18n_keys.dictionary()
    assert len(keys) > 200
    for lang in ("zh", "de", "es"):
        missing = [k for k in keys if k not in d[lang]]
        assert not missing, (lang, missing)
        for k in keys:   # placeholders must survive translation
            import re
            assert sorted(re.findall(r"{\w+}", k)) == sorted(re.findall(r"{\w+}", d[lang][k])), (lang, k)


def test_750_463_catalog_and_simulated_open_channel():
    from app.catalog import channel_diag
    m = decode_module(1, 463)
    assert (m.kind, m.channels, m.in_words, m.out_words, m.diag) == ("AI", 4, 4, 0, "rtd_150")
    node = sim.Node(1, layout=[sim.key_to_code("750-463")], fan_ao={})
    node.faults = {"open_rtd": (1, 3)}
    node.tick()
    raws = node.inp[:4]
    assert raws[2] == 1500
    assert channel_diag(raws[2], "rtd_150")["code"] == "wire_break"
    assert all(channel_diag(r, "rtd_150") is None for i, r in enumerate(raws) if i != 2)


# ------------------------------------------------- 750-652 size auto-detection

def test_fit_652_size_from_coupler_image():
    # Reported case: coupler says 448 / 256 bits, catalog (48 byte 652) gives 40 / 28 words
    layout = [461, 461, 455, 455, 460, 559, 652]
    mods = [decode_module(i + 1, c) for i, c in enumerate(layout)]
    img = build_process_image(mods)
    assert (img["analog_in_words"], img["analog_out_words"]) == (40, 28)
    assert wago.fit_652_size(mods, 448, 256) == 12                       # 24 byte setting
    assert wago.fit_652_size(mods, 28, 16) == 12                         # firmware reporting words
    assert wago.fit_652_size(mods, 40 * 16, 28 * 16) == 24               # 48 byte setting
    assert wago.fit_652_size(mods, 20 * 16, 8 * 16) == 4                 # 8 byte setting
    assert wago.fit_652_size(mods, 448, 272) is None                     # in/out disagree
    assert wago.fit_652_size(mods, 30 * 16, 18 * 16) is None             # 14 words: not a 652 size
    assert wago.fit_652_size(mods, 448, 256, {"750-652": {"in_words": 24, "out_words": 24}}) == 12
    no_serial = [decode_module(1, 461)]
    assert wago.fit_652_size(no_serial, 448, 256) is None


def _start_sim_node(node):
    port = _free_port()
    async def run():
        await asyncio.gather(sim.ticker([node]), sim.serve_node(node, port))

    threading.Thread(target=lambda: asyncio.new_event_loop().run_until_complete(run()), daemon=True).start()
    for _ in range(50):
        try:
            socket.create_connection(("127.0.0.1", port), 0.2).close()
            break
        except OSError:
            time.sleep(0.1)
    return f"127.0.0.1:{port}"


def test_scan_autodetects_24_byte_652_and_rtu_works():
    addr = _start_sim_node(sim.Node(0, serial_bytes=24))
    c = _client(addr)
    sc = wago.scan(c, addr)
    assert sc.warnings == []
    assert len(sc.notes) == 1 and "24 bytes" in sc.notes[0]
    serial = sc.serial_modules()[0]
    assert (serial.in_words, serial.out_words, serial.in_word_offset, serial.out_word_offset) == (12, 12, 8, 4)
    assert sc.image["analog_in_words"] == 20 and sc.image["analog_out_words"] == 16
    m = RtuMaster(transport_for(c, serial), timeout=1.0)
    assert m.read_input_registers(2, 0xD000, 1) == [0x0013]
    assert m.read_holding_registers(3, 0xD119, 1) == [3000]


def test_8_byte_652_detected_but_rtu_refused():
    from app.rtu import RtuError
    addr = _start_sim_node(sim.Node(0, serial_bytes=8))
    c = _client(addr)
    sc = wago.scan(c, addr)
    assert sc.warnings == [] and "8 bytes" in sc.notes[0]
    with pytest.raises(RtuError):
        transport_for(c, sc.serial_modules()[0])


def test_scan_corrects_652_size_set_in_profile():
    # Profile says 48 bytes (old default profile), module is really set to 24 bytes
    addr = _start_sim_node(sim.Node(0, serial_bytes=24))
    c = _client(addr)
    sc = wago.scan(c, addr, {"750-652": {"in_words": 24, "out_words": 24}})
    assert sc.warnings == []
    assert "module_overrides" in sc.notes[0] and "24 byte" in sc.notes[0]
    assert sc.serial_modules()[0].in_words == 12


def test_default_profile_has_no_652_override():
    p = parse_profile(load_profile_text())
    assert "750-652" not in p.module_overrides


def test_ebmpapst_simple_model_reads_speed(sim_nodes):
    c = _client(sim_nodes[0])
    sc = wago.scan(c, sim_nodes[0])
    reader = FanReader(RtuMaster(transport_for(c, sc.serial_modules()[0]), timeout=1.0),
                       load_models()["ebmpapst-simple"])
    snap = reader.read(1)
    assert list(snap) == ["max_speed", "speed"]
    assert snap["max_speed"]["value"] == 3000 and snap["speed"]["error"] is None


class _StuckClient:
    """Fake coupler whose 750-652 acknowledges IR but then never follows TR."""
    def __init__(self):
        import threading as _t
        self.lock = _t.RLock()
        self.out = [0] * 12
        self.inits = 0

    def read_input_registers(self, addr, n):
        s0 = 0x04 if self.out[0] & 0x04 else 0x00         # IA follows IR, TA never follows TR
        return ([s0] + [0] * 11)[:n]

    def write_single_register(self, addr, v):
        self.out[0] = v

    def write_multiple_registers(self, addr, vals):
        if vals[0] & 0x04:
            self.inits += 1
        self.out[:len(vals)] = vals


def test_652_handshake_timeout_reinitializes():
    from app.rtu import Rtu652Timeout, Wago652Transport
    c = _StuckClient()
    m = RtuMaster(Wago652Transport(c, 0, 0, 24, poll_interval=0.001), timeout=0.05, retries=1)
    with pytest.raises(Rtu652Timeout) as e:
        m.read_input_registers(1, 0xD010, 1)
    assert "S0=0x" in str(e.value) and "24 byte PI" in str(e.value)
    assert c.inits == 2          # the retry started over with IR instead of staying stuck


# ------------------------------------------------------------------ Group page

def test_group_status_master_and_settings():
    from fastapi.testclient import TestClient
    from app.main import app
    from app import storage as st
    for n in st.list_nodes():
        st.delete_node(n["id"])
    st.add_node("G1", "simulate")
    st.add_node("G2", "simulate3")              # fan 2 does not answer
    st.add_node("G3", "10.255.255.1:5999")      # offline
    with TestClient(app) as client:
        g = client.get("/api/settings").json()["group"]
        assert (g["refresh_s"], g["fan_hold_s"], g["fan_delay_s"]) == (10, 300, 3)     # defaults
        assert client.put("/api/settings", json={"group": {"fan_delay_s": 31}}).status_code == 400
        client.put("/api/settings", json={"group": {"fan_delay_s": 0}})                # keep the test fast
        assert g["fan_ao"] == [{"module": 6, "channel": c} for c in (1, 2, 3)]          # defaults
        for bad in ([{"module": 7, "channel": 1}] * 3, [{"module": 7, "channel": 9}] * 3, []):
            assert client.put("/api/settings", json={"group": {"fan_ao": bad}}).status_code == 400, bad
        d = client.get("/api/group/status?fresh=1").json()     # simulated module 6 is a 750-455 input
        assert "not a 0-10 V output" in d["nodes"][0]["outputs"][0]["error"]
        fan_ao = [{"module": 7, "channel": c} for c in (1, 2, 3)]                       # 750-559 ch 1-3
        assert client.put("/api/settings", json={"group": {"fan_ao": fan_ao}}).status_code == 200
        r = client.get("/api/group/status?fresh=1")
        assert r.status_code == 200, r.text
        d = r.json()
        assert [f["id"] for f in d["fans"]] == [11, 12, 13] and d["settings"]["enabled"] is True
        g1, g2, g3 = d["nodes"]
        assert g1["online"] and g1["master"]["part"] == "750-559"
        assert all(f["rpm"] is not None and f["max_rpm"] == 3000 for f in g1["fans"])
        assert [f["slave"] for f in g1["fans"]] == [11, 12, 13]
        assert g2["online"] and g2["fans"][1]["rpm"] is None and g2["fans"][1]["error"]
        assert g2["fans"][0]["rpm"] is not None
        assert not g3["online"] and g3["error"]

        r = client.post("/api/group/master", json={"volts": 5.0}).json()
        assert (r["ok"], r["total"]) == (2, 3)
        assert [o["channel"] for o in r["results"][0]["outputs"]] == [1, 2, 3]
        assert all(o["ok"] and abs(o["volts"] - 5.0) < 0.01 for o in r["results"][0]["outputs"])
        assert {x["address"]: x["ok"] for x in r["results"]}["10.255.255.1:5999"] is False
        d = client.get("/api/group/status?fresh=1").json()      # waits for a pass after the write
        assert d["master_volts"] == 5.0 and d["pass_end"] and d["next_in"] is not None
        f = d["nodes"][1]["fans"][1]
        assert f["fail"] >= 2 and d["nodes"][0]["fans"][0]["ok"] >= 2      # read / fail counters
        assert client.post("/api/group/reset-counters").status_code == 200
        assert client.post("/api/group/refresh").status_code == 200
        assert client.get("/api/health").json()["version"]
        assert "version" in client.get("/api/settings").json()
        assert abs(d["nodes"][0]["master"]["volts"] - 5.0) < 0.01
        assert [round(o["volts"], 1) for o in d["nodes"][0]["outputs"]] == [5.0, 5.0, 5.0]
        assert client.post("/api/group/master", json={"volts": 10.5}).status_code == 400

        # Setup: rpm scaling, refresh, and turning Group mode off
        r = client.put("/api/settings", json={"group": {"rpm_at_0v": 0, "rpm_at_10v": 3000, "refresh_s": 5}})
        assert r.status_code == 200 and r.json()["group"]["rpm_at_10v"] == 3000
        assert client.put("/api/settings", json={"group": {"rpm_at_0v": 500, "rpm_at_10v": 500}}).status_code == 400
        assert client.put("/api/settings", json={"group": {"rpm_at_0v": 500, "rpm_at_10v": -1}}).status_code == 400
        assert client.put("/api/settings", json={"group": {"rpm_at_0v": 1325, "rpm_at_10v": None}}).status_code == 400
        r = client.put("/api/settings", json={"group": {"rpm_at_0v": 1325, "rpm_at_10v": 0}})   # inverted
        assert r.status_code == 200 and r.json()["group"]["rpm_at_10v"] == 0.0
        assert (r.json()["group"]["rpm_at_0v"], r.json()["group"]["rpm_at_10v"]) == (1325.0, 0.0)
        client.put("/api/settings", json={"group": {"rpm_at_0v": 0, "rpm_at_10v": 3000}})
        assert client.put("/api/settings", json={"group": {"refresh_s": 0}}).status_code == 400
        for bad in ({"fan_ids": [11, 11, 13]}, {"fan_ids": [11, 12]}, {"fan_ids": [0, 12, 13]},
                    {"tol_ok_pct": 20, "tol_warn_pct": 10}):
            assert client.put("/api/settings", json={"group": bad}).status_code == 400, bad
        r = client.put("/api/settings", json={"group": {"fan_ids": [21, 22, 23], "tol_ok_pct": 3}})
        assert r.json()["group"]["fan_ids"] == [21, 22, 23] and r.json()["group"]["tol_warn_pct"] == 15
        client.put("/api/settings", json={"group": {"fan_ids": [11, 12, 13]}})
        client.put("/api/settings", json={"group": {"enabled": False}})
        assert client.get("/api/group/status").status_code == 403
        assert client.post("/api/group/master", json={"volts": 1}).status_code == 403
        client.put("/api/settings", json={"group": {"enabled": True}})
        assert client.get("/api/settings").json()["group"]["refresh_s"] == 5   # other values kept
        client.post("/api/group/master", json={"volts": 0})
        client.put("/api/settings", json={"group": {"fan_ao": [{"module": 6, "channel": c} for c in (1, 2, 3)]}})
    for n in st.list_nodes():
        st.delete_node(n["id"])


def test_group_keeps_last_fan_reading_until_hold_expires():
    from app import group
    from app.modbus_tcp import ConnectionPool
    node = sim.Node(0, fan_ao={11: (7, 1), 12: (7, 1), 13: (7, 1)})
    addr = _start_sim_node(node)
    pool = ConnectionPool(timeout=1.0)
    prof_ = parse_profile(load_profile_text())
    prof_.fans.rtu_timeout_s = 0.3
    model = load_models()["ebmpapst-simple"]
    scans = {}

    def get_scan(a):
        if a not in scans:
            scans[a] = wago.scan(pool.get(a), a)
        return scans[a]

    n = [{"id": 1, "name": "N", "address": addr}]
    run = lambda hold: group.status(n, prof_, model, get_scan, lambda a: None, pool, set(), [11, 12, 13], hold)[0]
    r = run(90)
    assert [f["rpm"] is not None and not f["stale"] for f in r["fans"]] == [True] * 3
    assert group._max_rpm[(addr, 12)] == 3000                 # max. speed read once and cached
    node.fans.pop(12)                                         # fan 12 stops answering
    r = run(90)
    f2 = r["fans"][1]
    assert f2["stale"] and f2["rpm"] is not None and f2["error"] and f2["age"] >= 0
    assert not r["fans"][0]["stale"] and r["fans"][0]["age"] == 0
    assert (f2["ok"], f2["fail"]) == (1, 1) and (r["fans"][0]["ok"], r["fans"][0]["fail"]) == (2, 0)
    r = run(0)                                                # hold time over -> no answer
    assert r["fans"][1]["rpm"] is None and not r["fans"][1]["stale"]


def test_group_delay_between_fans_and_read_times():
    from app import group
    from app.modbus_tcp import ConnectionPool
    addr = _start_sim_node(sim.Node(0, fan_ao={11: (7, 1), 12: (7, 1), 13: (7, 1)}))
    pool = ConnectionPool(timeout=1.0)
    prof_ = parse_profile(load_profile_text())
    sc = wago.scan(pool.get(addr), addr)
    model = load_models()["ebmpapst-simple"]
    n = [{"id": 1, "name": "N", "address": addr}]
    t0 = time.time()
    r = group.status(n, prof_, model, lambda a: sc, lambda a: None, pool, set(), [11, 12, 13], 300, 0.5)[0]
    took = time.time() - t0
    assert took >= 1.0                                   # two pauses of 0.5 s between three fans
    ts = [f["t_read"] for f in r["fans"]]
    assert all(t is not None for t in ts) and ts[1] - ts[0] >= 0.45 and ts[2] - ts[1] >= 0.45


# ------------------------------------------------------------------ shared reads (many browsers)

def test_shared_reads_coalesce_and_share_errors():
    from concurrent.futures import ThreadPoolExecutor
    from app.shared import SharedReads
    s, calls = SharedReads(), []

    def slow():
        calls.append(1)
        time.sleep(0.3)
        return len(calls)

    with ThreadPoolExecutor(8) as ex:
        res = list(ex.map(lambda _: s.get("k", slow, 0.0), range(8)))
    assert res == [1] * 8 and len(calls) == 1             # 8 browsers, one read
    assert s.get("k", slow, 5.0) == 1 and len(calls) == 1  # recent enough -> shared
    assert s.get("k", slow, 0.0) == 2                      # max_age 0 -> new read
    s.invalidate(lambda k: k == "k")
    assert s.get("k", slow, 5.0) == 3

    def bad():
        calls.append(1)
        time.sleep(0.2)
        raise OSError("timed out")
    n = len(calls)
    with ThreadPoolExecutor(4) as ex:
        errs = list(ex.map(lambda _: _raises(lambda: s.get("b", bad, 0.0)), range(4)))
    assert errs == ["timed out"] * 4 and len(calls) == n + 1


def _raises(fn):
    try:
        fn()
    except Exception as e:
        return str(e)


def test_live_io_from_many_browsers_is_one_read(monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from fastapi.testclient import TestClient
    from app import main
    with TestClient(main.app) as client:
        assert client.get("/api/node/io?address=simulate").status_code == 200
        n = main.shared.reads
        real = main.wago.read_images

        def slow_read(*a):
            time.sleep(0.3)
            return real(*a)
        monkeypatch.setattr(main.wago, "read_images", slow_read)
        main.shared.invalidate(lambda k: True)
        with ThreadPoolExecutor(6) as ex:
            rs = list(ex.map(lambda _: client.get("/api/node/io?address=simulate"), range(6)))
        assert all(r.status_code == 200 for r in rs)
        assert main.shared.reads == n + 1
        # writing an output makes the next Live I/O read the coupler again
        do = next(m for m in rs[0].json()["modules"] if m.get("do"))
        assert client.post("/api/node/do", json={"address": "simulate", "module": do["position"],
                                                 "channel": 1, "value": True}).status_code == 200
        client.get("/api/node/io?address=simulate")
        assert main.shared.reads == n + 2
        client.post("/api/node/outputs-off", json={"address": "simulate"})


def test_fleet_reboot_coupler():
    from fastapi.testclient import TestClient
    from app import main
    from app import storage as st
    for n in st.list_nodes():
        st.delete_node(n["id"])
    st.add_node("R1", "simulate")
    st.add_node("R2", "10.255.255.1:5999")      # offline
    with TestClient(main.app) as client:
        r1, r2 = st.list_nodes()
        assert client.post(f"/api/nodes/{r1['id']}/check").json()["online"]
        io = client.get("/api/node/io?address=simulate").json()
        do = next(m for m in io["modules"] if m.get("do"))
        client.post("/api/node/do", json={"address": "simulate", "module": do["position"], "channel": 1, "value": True})
        r = client.post(f"/api/nodes/{r1['id']}/reboot")
        assert r.status_code == 200, r.text
        assert client.post(f"/api/nodes/{r1['id']}/check").json()["online"] is False   # restarting
        t0 = time.time()
        while not client.post(f"/api/nodes/{r1['id']}/check").json()["online"]:
            assert time.time() - t0 < 15
            time.sleep(0.5)
        io = client.get("/api/node/io?address=simulate").json()
        assert not any(m["do"][0] for m in io["modules"] if m.get("do"))              # outputs went to 0
        assert client.post(f"/api/nodes/{r2['id']}/reboot").status_code == 502         # offline: error
        assert client.post("/api/nodes/9999/reboot").status_code == 404
        main.runs.busy_nodes.add(r1["id"])
        try:
            assert client.post(f"/api/nodes/{r1['id']}/reboot").status_code == 409     # under test
        finally:
            main.runs.busy_nodes.discard(r1["id"])
    for n in st.list_nodes():
        st.delete_node(n["id"])


def test_group_poller_goes_quiet_without_auto_refresh():
    from app.group import GroupPoller
    calls = []

    def run_pass():
        calls.append(time.time())
        time.sleep(0.05)
        return {"nodes": [], "pass_end": time.time()}

    p = GroupPoller(run_pass, lambda: {"enabled": True, "refresh_s": 0.3})
    p.touch("a", auto=True)
    time.sleep(1.0)
    assert len(calls) >= 3 and p.auto                 # continuous while a browser has auto on
    p.touch("a", auto=False)                          # the only browser switched auto off
    time.sleep(0.4)
    n = len(calls)
    time.sleep(1.0)
    assert len(calls) == n and not p.auto and p.next_at is None     # quiet
    p.wait_fresh(5)                                   # Refresh now: exactly one pass
    time.sleep(1.0)
    assert len(calls) == n + 1
    p.touch("b", auto=True)                           # another browser with auto on: reads again
    time.sleep(1.0)
    assert len(calls) >= n + 3
    p.touch("b", auto=False)


def test_group_fan_temperatures():
    from fastapi.testclient import TestClient
    from app import main
    from app import storage as st
    for n in st.list_nodes():
        st.delete_node(n["id"])
    st.add_node("T1", "simulate")
    with TestClient(main.app) as client:
        g = client.get("/api/settings").json()["group"]
        assert g["temps"][0] == {"in": {"module": 2, "channel": 4}, "out": {"module": 2, "channel": 1}}
        assert g["temps"][2]["in"] == {"module": 3, "channel": 2}
        assert (g["temp_cold"], g["temp_hot"]) == (20, 60)
        assert client.put("/api/settings", json={"group": {"temp_cold": 50, "temp_hot": 40}}).status_code == 400
        for bad in ([], [{"in": {"module": 2, "channel": 9}, "out": None}] * 3,
                    [{"in": {"module": 65, "channel": 1}, "out": None}] * 3):
            assert client.put("/api/settings", json={"group": {"temps": bad}}).status_code == 400, bad
        client.put("/api/settings", json={"group": {"fan_delay_s": 0}})
        # simulated layout: module 2 is a DI8 -> clear error; modules 4/5 are 750-461 RTD inputs
        d = client.get("/api/group/status?fresh=1").json()
        t0 = d["nodes"][0]["temps"][0]
        assert t0["in"]["error"] and "not an analog input" in t0["in"]["error"]
        temps = [{"in": {"module": 4, "channel": 1}, "out": {"module": 5, "channel": 2}},
                 {"in": {"module": 4, "channel": 2}, "out": {"module": 0, "channel": 1}},
                 {"in": {"module": 9, "channel": 1}, "out": {"module": 4, "channel": 3}}]
        assert client.put("/api/settings", json={"group": {"temps": temps}}).status_code == 200
        d = client.get("/api/group/status?fresh=1").json()
        t = d["nodes"][0]["temps"]
        assert t[0]["in"]["value"] is not None and t[0]["in"]["unit"] == "°C" and not t[0]["in"]["error"]
        assert t[0]["out"]["value"] is not None
        assert t[1]["out"] is None                                   # not used
        assert t[2]["in"]["error"] == "no module 9 on this node"
        assert "has no channel 3" in t[2]["out"]["error"]             # the 750-461 has 2 channels
        client.put("/api/settings", json={"group": {"temps": main.site.DEFAULTS["group"]["temps"]}})
    for n in st.list_nodes():
        st.delete_node(n["id"])
