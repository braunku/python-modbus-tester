"use strict";
const $ = (s, el = document) => el.querySelector(s);
const $$ = (s, el = document) => [...el.querySelectorAll(s)];
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const hex4 = v => "0x" + (v & 0xffff).toString(16).toUpperCase().padStart(4, "0");
const fmtTime = ts => ts ? new Date(ts * 1000).toLocaleString(I18N.locale) : "";
const nowTime = () => new Date().toLocaleTimeString(I18N.locale);

async function api(method, url, body) {
  const opt = { method, headers: {} };
  if (body !== undefined) { opt.headers["Content-Type"] = "application/json"; opt.body = JSON.stringify(body); }
  const r = await fetch(url, opt);
  const ct = r.headers.get("content-type") || "";
  const data = ct.includes("json") ? await r.json() : await r.text();
  if (!r.ok) throw new Error(typeof data === "object" ? (data.detail || JSON.stringify(data)) : data);
  return data;
}

function toast(msg, error = false) {
  const d = document.createElement("div");
  d.textContent = msg;
  if (error) d.className = "error";
  $("#toast").appendChild(d);
  setTimeout(() => d.remove(), error ? 7000 : 3000);
}

// ---------------- tabs ----------------
$$("#tabs button").forEach(b => b.onclick = () => showTab(b.dataset.tab));
function showTab(name) {
  $$("#tabs button").forEach(b => b.classList.toggle("active", b.dataset.tab === name));
  $$(".tab").forEach(t => t.classList.toggle("active", t.id === "tab-" + name));
  if (name === "fleet") loadFleet().then(() => { if (localStorage.getItem("autoCheck") && !autoCheckTimer) setAutoCheck(true); });
  if (name === "runs") loadRuns();
  if (name === "profile" && !$("#profile-text").value) loadProfile();
  if (name === "setup") renderSetup();
  if (name === "sim") loadSim();
  if (name === "group") groupStart(); else groupStop();
  localStorage.setItem("tab", name);
}

// =====================================================================
// NODE I/O
// =====================================================================
const node = { address: "", scan: null, timer: null, busy: false };
const isSimAddress = a => /^simulate(?:[-:]?\d+)?$/i.test(String(a || "").trim());
let fanModels = [];

// ---- rack graphic: module images cut from the reference picture (all 908 px tall) ----
const IMG_H = 908;
const TPL_W = { coupler: 427, "602": 108, "600": 108, di8: 108, do8: 109, ai8: 109, ai4: 108, ao: 108,
  serial: 108, di16: 108, do16: 108 };
// LED centre positions in template pixels
const LED8 = [[35.5, 129.5], [35.5, 148], [35.5, 167.5], [35.5, 185.5], [73.5, 129.5], [73.5, 148], [73.5, 167.5], [73.5, 185.5]];
const LED16 = [121, 143.5, 165.5, 188, 212, 234.5, 256, 279.5].flatMap(y => [[37.5, y], [70.5, y]]);
const LED4 = [[22.5, 139], [67.5, 139], [22.5, 179.5], [67.5, 179.5]];
const LED_SIZE = { rect: [16, 8], sq: [13, 12], round: [30, 30] };

function templateFor(m) {
  const t8 = img => ({ img, leds: LED8, shape: "rect" });
  const t16 = img => ({ img, leds: LED16, shape: "sq", tall: true });
  switch (m.kind) {
    case "DI": return m.in_bits > 8 ? t16("di16") : t8("di8");
    case "DIO": return Math.max(m.in_bits, m.out_bits) > 8 ? t16("do16") : t8("do8");
    case "DO": return m.out_bits > 8 ? t16("do16") : t8("do8");
    case "AI": return m.in_words > 4 ? t8("ai8") : { img: "ai4", leds: LED4, shape: "round" };
    case "AO": return m.out_words > 4 ? t8("ai8") : { img: "ao", leds: LED4, shape: "round" };
    default: return t8("serial");
  }
}
function ledCount(m) {
  if (m.kind === "AI") return m.in_words;
  if (m.kind === "AO") return m.out_words;
  if (m.in_bits || m.out_bits) return Math.max(m.in_bits, m.out_bits);
  return 8;
}
function partLabel(m) {
  if (m.in_bits || m.out_bits) return (settings.digital_parts || {})[m.key] || m.key;
  return m.part;
}
function rackHtml(sc, address = node.address) {
  const slice = (img, inner, cls, attrs) =>
    `<div class="mod ${cls}" ${attrs}><img src="/static/img/modules/${img}.png" alt="" draggable="false">${inner}</div>`;
  const cled = (id, x0, y0, x1, y1) => `<i class="mled cled" data-shape="cled" id="${id}" style="left:${(x0 + x1) / 2 / TPL_W.coupler * 100}%;top:${(y0 + y1) / 2 / IMG_H * 100}%;width:${(x1 - x0 + 1) / TPL_W.coupler * 100}%;height:${(y1 - y0 + 1) / IMG_H * 100}%"></i>`;
  let h = slice("coupler", `<span class="addr">${esc(address)}</span>` +
    cled("cpl-link", 302, 94, 327, 119) + cled("cpl-io", 301, 287, 327, 314), "static coupler", `title="${esc(t("750-362 Modbus TCP fieldbus coupler"))}"`);
  h += slice("602", `<div class="plabel">750-602</div>`, "static", `title="${esc(t("750-602 potential feed (passive, always right of the coupler)"))}"`);
  for (const m of sc.modules) {
    const tp = templateFor(m), w = TPL_W[tp.img], [lw, lh] = LED_SIZE[tp.shape];
    const leds = tp.leds.slice(0, Math.min(ledCount(m), tp.leds.length)).map(([x, y], i) =>
      `<i class="mled ${tp.shape}" data-shape="${tp.shape}" id="led-${m.position}-${i}" style="left:${x / w * 100}%;top:${y / IMG_H * 100}%;width:${lw / w * 100}%;height:${lh / IMG_H * 100}%"></i>`).join("");
    const short = { DI: "DI", DO: "DO", DIO: "DIO", AI: "AI", AO: "AO", SPECIAL: "SER", UNKNOWN: "?" }[m.kind];
    h += slice(tp.img, `<div class="band ${m.color}">${short}</div>${leds}<div class="plabel ${partLabel(m).length > 7 ? "long" : ""}">${esc(partLabel(m))}</div><div class="pos">${m.position}</div>`,
      tp.tall ? "tall" : "", `data-pos="${m.position}" title="#${m.position} ${esc(partLabel(m))} – ${esc(m.description)}"`);
  }
  h += slice("600", `<div class="plabel">750-600</div>`, "static", `title="${esc(t("750-600 end module"))}"`);
  return h;
}
// ---- coupler LEDs: LINK 1 flashes on every read, I/O LED shows the blink code ----
function blinkLink() {
  setMled("cpl-link", "g");
  setTimeout(() => setMled("cpl-link", ""), 140);
}
const ioLed = { key: null, timer: null };
function setIoLed(st) {
  const key = !st ? "unknown" : st.ok ? "ok" : `${st.code}-${st.arg}`;
  if (key === ioLed.key) return;
  ioLed.key = key;
  clearTimeout(ioLed.timer);
  if (!st) return setMled("cpl-io", "");
  if (st.ok) return setMled("cpl-io", "g");
  // WAGO blink code: ~10 Hz announce, pause, <code> flashes at 1 Hz, pause, <argument> flashes, repeat
  const seq = [];
  for (let i = 0; i < 10; i++) seq.push(["r", 50], ["", 50]);
  seq.push(["", 1000]);
  for (let i = 0; i < st.code; i++) seq.push(["r", 500], ["", 500]);
  seq.push(["", 1000]);
  for (let i = 0; i < st.arg; i++) seq.push(["r", 500], ["", 500]);
  seq.push(["", 2000]);
  let i = 0;
  const step = () => {
    const [state, ms] = seq[i];
    setMled("cpl-io", state);
    i = (i + 1) % seq.length;
    ioLed.timer = setTimeout(step, ms);
  };
  step();
}
function showCouplerStatus(st) {
  setIoLed(st);
  const badge = $("#cpl-badge"), box = $("#cpl-status");
  if (!badge) return;
  const html = !st ? `<span class="badge idle">${t("not readable")}</span>`
    : st.ok ? `<span class="badge ok">${t("OK · I/O LED green")}</span>`
    : `<span class="badge bad">${t("I/O LED blink code {code}", { code: esc(st.blink) })}</span>`;
  if (badge.innerHTML !== html) badge.innerHTML = html;
  const boxHtml = st && !st.ok ? `<div class="blinkbox">
      <div class="code">${esc(st.blink)}</div>
      <div><b>${esc(st.title)}</b>${st.detail ? `<div>${esc(st.detail)}</div>` : ""}
        ${st.action ? `<div class="muted">${t("What to do:")} ${esc(st.action)}</div>` : ""}
        <div class="muted" style="font-size:12px">${st.arg ? t("I/O LED: fast red flashing, then {code} red flash(es), then {arg} red flash(es), repeated.", { code: st.code, arg: st.arg })
          : t("I/O LED: fast red flashing, then {code} red flash(es), repeated.", { code: st.code })}
          ${t("Read from registers 0x1020 / 0x1021.")}</div></div></div>` : "";
  if (box.dataset.h !== boxHtml) { box.innerHTML = boxHtml; box.dataset.h = boxHtml; }
}

// ---- rack size slider
const RACK_BASE = 420;
function setRackScale(pct) {
  pct = Math.max(50, Math.min(125, +pct || 100));
  document.documentElement.style.setProperty("--rack-h", Math.round(RACK_BASE * pct / 100) + "px");
  $("#rack-scale").value = pct;
  $("#rack-scale-val").textContent = pct + "%";
  localStorage.setItem("rackScale", pct);
}
$("#rack-scale").oninput = e => setRackScale(e.target.value);
setRackScale(localStorage.getItem("rackScale") || 100);

function setMled(id, st) {
  const el = document.getElementById(id);
  if (!el) return;
  const state = st === true ? "g" : st || "";
  const cls = "mled " + el.dataset.shape + (state ? " " + state : "");
  if (el.className !== cls) el.className = cls;
}
async function loadFanModels() {
  try { fanModels = await api("GET", "/api/fan-models"); } catch (e) { fanModels = []; toast(e.message, true); }
}
$("#node-address").value = localStorage.getItem("nodeAddress") || "";
$("#node-address").addEventListener("keydown", e => { if (e.key === "Enter") scanNode(); });
$("#btn-scan").onclick = () => scanNode();
$("#live").onchange = () => setLive($("#live").checked);
$("#btn-all-off").onclick = async () => {
  if (!confirm(t("Switch all digital outputs off and set all analog outputs to 0?"))) return;
  try { await api("POST", "/api/node/outputs-off", { address: node.address }); toast(t("All outputs off")); pollIO(); }
  catch (e) { toast(e.message, true); }
};

async function scanNode(address) {
  if (address) $("#node-address").value = address;
  const addr = $("#node-address").value.trim();
  if (!addr) return toast(t("Enter the node IP address"), true);
  setLive(false);
  $("#node-status").textContent = t("Scanning…");
  $("#btn-scan").disabled = true;
  try {
    const sc = await api("POST", "/api/node/scan", { address: addr });
    await loadFanModels();
    node.address = addr; node.scan = sc;
    localStorage.setItem("nodeAddress", addr);
    renderScan(sc);
    $("#node-status").textContent = t("Scanned {time}", { time: nowTime() });
    $("#btn-all-off").disabled = false;
    $("#live").checked = true; setLive(true);
  } catch (e) {
    $("#node-status").textContent = "";
    toast(t("Scan failed:") + " " + e.message, true);
  } finally { $("#btn-scan").disabled = false; }
}

function setLive(on) {
  clearInterval(node.timer); node.timer = null;
  $("#live").checked = on;
  if (on && node.scan) { pollIO(); node.timer = setInterval(pollIO, 500); }
}

function renderScan(sc) {
  const c = sc.coupler, img = sc.image;
  const match = sc.layout_match === null ? `<span class="badge idle">${t("no expected layout")}</span>`
    : sc.layout_match ? `<span class="badge ok">${t("matches profile")}</span>` : `<span class="badge bad">${t("differs from profile")}</span>`;
  $("#scan-info").innerHTML = `
    <div class="info-bar">
      <div><b>${t("Coupler")}</b>${esc(c.part)} ${isSimAddress(node.address) ? `<span class="badge sim">${t("SIMULATED")}</span>` : ""}</div>
      <div><b>${t("Firmware")}</b>${esc(c.firmware || "–")}</div>
      <div><b>${t("Modules")}</b>${sc.modules.length}</div>
      <div><b>${t("Analog in / out")}</b>${img.analog_in_words} / ${img.analog_out_words} ${t("words")}</div>
      <div><b>${t("Digital in / out")}</b>${img.digital_in_bits} / ${img.digital_out_bits} ${t("bits")}</div>
      <div><b>${t("Watchdog")}</b>${c.watchdog_time == null ? "–" : c.watchdog_time ? c.watchdog_time * 100 + " ms" : t("off")}</div>
      <div><b>${t("Layout")}</b>${match}</div>
      <div><b>${t("Coupler status")}</b><span id="cpl-badge"></span></div>
    </div>
    <div id="cpl-status"></div>
    ${sc.warnings.filter(w => !w.startsWith("Coupler I/O LED")).length ? `<ul class="warnings">${sc.warnings.filter(w => !w.startsWith("Coupler I/O LED")).map(w => `<li>${esc(w)}</li>`).join("")}</ul>` : ""}
    ${(sc.notes || []).length ? `<ul class="muted" style="margin:0 0 12px;padding-left:30px">${sc.notes.map(n => `<li>${esc(n)}</li>`).join("")}</ul>` : ""}`;

  // rack graphic
  $("#rack").innerHTML = rackHtml(sc);
  ioLed.key = null;
  showCouplerStatus(c.status);
  $$("#rack .mod[data-pos]").forEach(s => s.onclick = () => {
    const card = $(`#card-${s.dataset.pos}`);
    $$("#rack .mod").forEach(x => x.classList.toggle("selected", x === s));
    card.scrollIntoView({ behavior: "smooth", block: "center" });
    card.classList.remove("flash"); void card.offsetWidth; card.classList.add("flash");
  });

  $("#modules").innerHTML = sc.modules.map(cardHtml).join("");
  bindCards();
}

function cardTitle(m) {
  // digital modules: the server text is "Digital input, 8 ch" - show it in the UI language
  if (m.kind === "DI") return t("Digital input, {n} ch", { n: m.in_bits });
  if (m.kind === "DO") return t("Digital output, {n} ch", { n: m.out_bits });
  if (m.kind === "DIO") return t("Digital I/O, {n} bit", { n: Math.max(m.in_bits, m.out_bits) });
  return m.part;
}

function cardHtml(m) {
  let body = "";
  if (m.in_bits) {
    body += `<div class="chan-grid">${Array.from({ length: m.in_bits }, (_, i) =>
      `<div class="di-chan"><i class="led ${m.color}" id="di-${m.position}-${i}"></i>DI ${i + 1}</div>`).join("")}</div>`;
  }
  if (m.out_bits) {
    body += `<div class="chan-grid" style="margin-top:${m.in_bits ? 8 : 0}px">${Array.from({ length: m.out_bits }, (_, i) =>
      `<button class="do-btn" id="do-${m.position}-${i}" data-pos="${m.position}" data-ch="${i + 1}">DO ${i + 1}: ${t("OFF")}</button>`).join("")}</div>`;
  }
  if (m.kind === "AI") {
    body += `<table class="io"><tr><th>${t("Ch")}</th><th>${t("Raw")}</th><th>Hex</th><th>${t("Value")}</th>${m.diag ? `<th>${t("Sensor")}</th>` : ""}</tr>${Array.from({ length: m.in_words }, (_, i) =>
      `<tr id="air-${m.position}-${i}"><td>${i + 1}</td><td class="num" id="ai-${m.position}-${i}">–</td><td class="num" id="aih-${m.position}-${i}"></td>
       <td id="aie-${m.position}-${i}"></td>${m.diag ? `<td id="aid-${m.position}-${i}" class="muted">–</td>` : ""}</tr>`).join("")}</table>
      ${m.diag ? `<div class="muted" style="font-size:11px;margin-top:4px">${t("Broken-wire / short-circuit detection:")} ${m.diag === "rtd" ? t("RTD (850 °C / −200 °C limit)") : m.diag === "rtd_150" ? t("RTD (150 °C / −30 °C limit)") : t("4–20 mA status bits")}</div>` : ""}`;
  }
  if (m.kind === "AO") {
    body += `<table class="io"><tr><th>${t("Ch")}</th><th>${t("Output (raw)")}</th><th>${t("Value")}</th><th>${t("Force")}</th></tr>${Array.from({ length: m.out_words }, (_, i) =>
      `<tr><td>${i + 1}</td><td class="num" id="ao-${m.position}-${i}">–</td><td id="aoe-${m.position}-${i}"></td>
       <td><div class="ao-ctrl" data-pos="${m.position}" data-ch="${i + 1}">
         <input type="range" min="0" max="32767" step="1" value="0">
         <input type="number" min="-32768" max="65535" value="0">
         <button class="small primary ao-set">${t("Set")}</button><button class="small ao-zero">0</button>
       </div></td></tr>`).join("")}</table>`;
  }
  if (m.code === 652) {
    body += `
      <div class="bits" id="ser-bits-${m.position}"></div>
      <div class="fan-mon" data-pos="${m.position}">
        <div class="toolbar" style="margin:8px 0 6px">
          <b style="font-size:13px">${t("Fan monitor")}</b>
          <label class="inline">${t("Slave")} <input class="f-slave" type="number" min="1" max="247" value="1" style="width:60px"></label>
          <select class="f-model">${fanModels.map(f => `<option value="${esc(f.key)}" ${f.default ? "selected" : ""}>${esc(f.name)}</option>`).join("")}</select>
          <button class="small primary f-read">${t("Read")}</button>
          <label class="switch" style="font-size:12px"><input type="checkbox" class="f-auto"> ${t("auto")}</label>
        </div>
        <table class="io f-table"></table>
      </div>
      <details style="margin-top:10px"><summary style="cursor:pointer;font-size:13px"><b>${t("Raw RTU console")}</b></summary>
      <div class="rtu-form" data-pos="${m.position}">
        <label>${t("Slave")}<input class="r-slave" type="number" min="1" max="247" value="1"></label>
        <label>${t("Function")}<select class="r-fc">
          <option value="3">03 ${t("Read holding")}</option><option value="4">04 ${t("Read input")}</option>
          <option value="6">06 ${t("Write single")}</option><option value="16">16 ${t("Write multiple")}</option></select></label>
        <label>${t("Register")}<input class="r-reg" type="number" min="0" max="65535" value="0"></label>
        <label>${t("Count / value(s)")}<input class="r-val" value="2" title="${esc(t("Count for reads; value or comma separated values for writes"))}"></label>
      </div>
      <div class="toolbar" style="margin-bottom:8px">
        <button class="small primary r-send">${t("Send RTU request")}</button>
        <button class="small r-init">${t("Init module")}</button>
        <label class="switch" style="font-size:12px"><input type="checkbox" class="r-swap"> ${t("Swap PI byte order")}</label>
      </div>
      <div class="rtu-log" id="rtu-log-${m.position}"></div></details>`;
  } else if (m.kind === "SPECIAL" || m.kind === "UNKNOWN") {
    body += `<div class="muted">In: <span class="num" id="raw-in-${m.position}">–</span><br>Out: <span class="num" id="raw-out-${m.position}">–</span></div>`;
  }
  const words = m.in_words || m.out_words ? `${m.in_words}/${m.out_words} ${t("words")}` : `${m.in_bits || m.out_bits} ${t("bits")}`;
  return `<div class="card ${m.color}" id="card-${m.position}">
    <div class="head"><div><b>#${m.position} ${esc(cardTitle(m))}</b> <span id="cardbadge-${m.position}"></span><br><span>${esc(m.in_bits || m.out_bits ? cardTitle(m) : m.description)}</span></div>
    <span>${words}<br>ID ${hex4(m.code)}</span></div>
    <div class="body">${body}</div></div>`;
}

function bindCards() {
  $$(".do-btn").forEach(b => b.onclick = async () => {
    const on = !b.classList.contains("on");
    try {
      await api("POST", "/api/node/do", { address: node.address, module: +b.dataset.pos, channel: +b.dataset.ch, value: on });
      setDoBtn(b, on); pollIO();
    } catch (e) { toast(e.message, true); }
  });
  $$(".ao-ctrl").forEach(c => {
    const range = $("input[type=range]", c), num = $("input[type=number]", c);
    range.oninput = () => num.value = range.value;
    num.oninput = () => range.value = num.value;
    const send = async raw => {
      try {
        await api("POST", "/api/node/ao", { address: node.address, module: +c.dataset.pos, channel: +c.dataset.ch, raw: +raw });
        pollIO();
      } catch (e) { toast(e.message, true); }
    };
    $(".ao-set", c).onclick = () => send(num.value);
    num.onkeydown = e => { if (e.key === "Enter") send(num.value); };
    $(".ao-zero", c).onclick = () => { num.value = range.value = 0; send(0); };
  });
  $$(".fan-mon").forEach(fm => {
    const pos = +fm.dataset.pos, card = fm.closest(".card");
    let busy = false, timer = null;
    const read = async (auto) => {
      if (busy) return; busy = true;
      try {
        const rows = await api("POST", "/api/node/fan-read", { address: node.address, module: pos,
          slave: +$(".f-slave", fm).value, model: $(".f-model", fm).value, auto: !!auto,
          byte_order: $(".r-swap", card).checked ? "high_first" : "low_first" });
        $(".f-table", fm).innerHTML = `<tr><th>${t("Point")}</th><th>${t("Register")}</th><th>${t("Raw")}</th><th>${t("Value")}</th></tr>` + rows.map(r =>
          `<tr class="sev-${r.severity || ""}"><td>${esc(r.name)}</td><td class="num">${r.type === "holding" ? "HR" : "IR"} ${hex4(r.register)}</td>
           <td class="num">${r.raw == null ? "" : r.raw}</td>
           <td>${esc(r.text)}${r.error ? ` <span class="muted" title="${esc(r.error)}">⚠ ${esc(r.error.slice(0, 40))}</span>` : ""}</td></tr>`).join("");
      } catch (e) { $(".f-table", fm).innerHTML = `<tr><td class="FAIL">${esc(e.message)}</td></tr>`; }
      finally { busy = false; }
    };
    $(".f-read", fm).onclick = () => read(false);
    $(".f-auto", fm).onchange = e => {
      clearInterval(timer);
      if (e.target.checked) {
        read(false);
        timer = setInterval(() => { if (!document.body.contains(fm)) return clearInterval(timer); read(true); }, 2000);
      }
    };
  });
  $$(".rtu-form").forEach(f => {
    const pos = +f.dataset.pos, card = f.closest(".card");
    const order = () => $(".r-swap", card).checked ? "high_first" : "low_first";
    $(".r-send", card).onclick = async () => {
      const fc = +$(".r-fc", f).value, vals = $(".r-val", f).value.split(/[,\s]+/).filter(Boolean).map(Number);
      const req = { address: node.address, module: pos, slave: +$(".r-slave", f).value, function: fc,
        register: +$(".r-reg", f).value, count: fc <= 4 ? (vals[0] || 1) : vals.length, values: fc <= 4 ? [] : vals, byte_order: order() };
      const log = $(`#rtu-log-${pos}`);
      try {
        const r = await api("POST", "/api/node/rtu", req);
        let line = `<span class="tx">TX ${esc(r.tx)}</span>\n` + (r.rx ? `RX ${esc(r.rx)}\n` : "");
        if (r.error) line += `<span class="err">ERROR ${esc(r.error)}</span>\n`;
        else if (r.result) line += `= [${r.result.join(", ")}]  (${r.result.map(hex4).join(" ")})\n`;
        else line += "= OK\n";
        log.innerHTML += line; log.scrollTop = log.scrollHeight;
      } catch (e) { log.innerHTML += `<span class="err">${esc(e.message)}</span>\n`; }
    };
    $(".r-init", card).onclick = async () => {
      try {
        await api("POST", "/api/node/serial-init", { address: node.address, module: pos, byte_order: order() });
        $(`#rtu-log-${pos}`).innerHTML += t("Module initialized") + "\n";
      } catch (e) { toast(e.message, true); }
    };
  });
}

function setDoBtn(b, on) {
  b.classList.toggle("on", on);
  b.textContent = `DO ${b.dataset.ch}: ${on ? t("ON") : t("OFF")}`;
}
function setLed(id, on) { const el = document.getElementById(id); if (el) el.classList.toggle("on", !!on); }
function setText(id, t) { const el = document.getElementById(id); if (el && el.textContent !== String(t)) el.textContent = t; }

async function pollIO() {
  if (node.busy || !node.scan) return;
  node.busy = true;
  try {
    const io = await api("GET", "/api/node/io?address=" + encodeURIComponent(node.address));
    blinkLink();
    showCouplerStatus(io.coupler);
    for (const m of io.modules) {
      const p = m.position;
      (m.di || []).forEach((v, i) => { setLed(`di-${p}-${i}`, v); setMled(`led-${p}-${i}`, v); });
      (m.do || []).forEach((v, i) => {
        const b = document.getElementById(`do-${p}-${i}`);
        if (b && b.classList.contains("on") !== v) setDoBtn(b, v);
        setMled(`led-${p}-${i}`, v);
      });
      (m.ai || []).forEach((v, i) => {
        setText(`ai-${p}-${i}`, v.raw); setText(`aih-${p}-${i}`, hex4(v.raw));
        setText(`aie-${p}-${i}`, v.eng == null ? "" : `${v.eng} ${m.unit}`);
        setMled(`led-${p}-${i}`, v.diag ? "r" : v.raw !== 0 ? "g" : "");
        if (m.diag_supported) {
          const cell = document.getElementById(`aid-${p}-${i}`), row = document.getElementById(`air-${p}-${i}`);
          const txt = v.diag ? "⚠ " + t(v.diag.text) : t("OK");
          if (cell && cell.textContent !== txt) { cell.textContent = txt; cell.title = v.diag ? t(v.diag.detail) : ""; cell.className = v.diag ? "" : "muted"; }
          if (row) row.classList.toggle("sev-fault", !!v.diag);
        }
      });
      if (m.ai) {
        const n = m.ai.filter(v => v.diag).length;
        const mod = $(`#rack .mod[data-pos="${p}"]`);
        if (mod) mod.classList.toggle("fault", n > 0);
        const b = document.getElementById(`cardbadge-${p}`);
        const html = n ? `<span class="badge bad">${t(n > 1 ? "{n} sensor faults" : "{n} sensor fault", { n })}</span>` : "";
        if (b && b.innerHTML !== html) b.innerHTML = html;
      }
      (m.ao || []).forEach((v, i) => {
        setText(`ao-${p}-${i}`, v.raw); setText(`aoe-${p}-${i}`, v.eng == null ? "" : `${v.eng} ${m.unit}`);
        setMled(`led-${p}-${i}`, v.raw !== 0);
      });
      if (m.in_words && document.getElementById(`ser-bits-${p}`)) renderSerial(p, m.in_words, m.out_words);
      if (m.in_words) setText(`raw-in-${p}`, m.in_words.map(hex4).join(" "));
      if (m.out_words) setText(`raw-out-${p}`, m.out_words.map(hex4).join(" "));
    }
    $("#node-status").textContent = t("Live") + " · " + nowTime();
  } catch (e) {
    $("#node-status").textContent = "⚠ " + e.message;
    setMled("cpl-link", ""); setIoLed(null);
  } finally { node.busy = false; }
}

function renderSerial(pos, inw, outw) {
  const swap = $(`#card-${pos} .r-swap`)?.checked;
  const lo = w => swap ? w >> 8 : w & 0xff, hi = w => swap ? w & 0xff : w >> 8;
  const s0 = lo(inw[0]), s1 = hi(inw[0]), c0 = lo(outw[0]);
  const bit = (name, on, err) => `<span class="bit ${on ? "on" : ""} ${err ? "err" : ""}">${name}</span>`;
  const il = ((s0 >> 3) & 7) | ((s1 & 7) << 3);
  const html = `S0 ${bit("TA", s0 & 1)}${bit("RR", s0 & 2)}${bit("IA", s0 & 4)}${bit("BUF_F", s0 & 64, 1)}
    <span class="bit">IL=${il}</span> S1 ${bit("BUF_E", s1 & 8)}${bit("CTS", s1 & 16)}${bit("EPR", s1 & 32, 1)}${bit("EFR", s1 & 64, 1)}${bit("EOV", s1 & 128, 1)}
    &nbsp;C0 ${bit("TR", c0 & 1)}${bit("RA", c0 & 2)}${bit("IR", c0 & 4)}`;
  const el = $(`#ser-bits-${pos}`);
  if (el.dataset.h !== html) { el.innerHTML = html; el.dataset.h = html; }
  setMled(`led-${pos}-0`, s0 & 1 ? "g" : ""); setMled(`led-${pos}-1`, s0 & 2 ? "g" : "");
  setMled(`led-${pos}-4`, s1 & 0xE0 ? "r" : ""); setMled(`led-${pos}-5`, s0 & 64 ? "y" : "");
}

// =====================================================================
// FLEET
// =====================================================================
let fleet = [], fleetStatus = {}, rebooting = {};   // rebooting: id -> {t0, seenOffline}

async function loadFleet() {
  fleet = await api("GET", "/api/nodes");
  renderFleet();
}

function renderFleet() {
  const sel = new Set($$("#fleet-table .sel:checked").map(c => +c.value));
  $("#fleet-table tbody").innerHTML = fleet.map(n => {
    const s = fleetStatus[n.id], rb = rebooting[n.id];
    const st = rb ? `<span class="badge warn">⟳ ${t("restarting… {s} s", { s: Math.round((Date.now() - rb.t0) / 1000) })}</span>` : !s ? '<span class="badge idle">–</span>' : s.online ? `<span class="badge ok">${t("online")} ${s.ms} ms</span>`
      : `<span class="badge bad" title="${esc(s.error)}">${t("offline")}</span>`;
    const lay = !s || !s.online ? "" : s.layout_match === null ? `<span class="badge idle">${t("no profile")}</span>`
      : s.layout_match ? `<span class="badge ok">${t("OK")}</span>` : `<span class="badge bad">${t("mismatch")}</span>`;
    return `<tr><td><input type="checkbox" class="sel" value="${n.id}" ${sel.has(n.id) ? "checked" : ""}></td>
      <td>${esc(n.name)}</td><td>${esc(n.address)}</td><td>${esc(n.location)}</td><td>${st}</td>
      <td>${s && s.online ? s.modules : ""}</td><td>${lay}</td>
      <td style="white-space:nowrap"><button class="small" data-open="${esc(n.address)}">${t("Open I/O")}</button>
        <button class="small" data-edit="${n.id}">${t("Edit")}</button>
        <button class="small warn" data-reboot="${n.id}" ${rb ? "disabled" : ""} title="${esc(t("Restart the coupler (software reset over Modbus TCP)"))}">⟳ ${t("Reboot")}</button>
        <button class="small danger" data-del="${n.id}">✕</button></td></tr>`;
  }).join("") || `<tr><td colspan="8" class="muted">${t("No nodes yet. Add them above.")}</td></tr>`;
  $$("[data-open]").forEach(b => b.onclick = () => { showTab("node"); scanNode(b.dataset.open); });
  $$("[data-del]").forEach(b => b.onclick = async () => {
    const n = fleet.find(x => x.id === +b.dataset.del);
    if (!confirm(t("Remove {name} ({address})?", { name: n.name, address: n.address }))) return;
    fleet = await api("DELETE", "/api/nodes/" + n.id); renderFleet();
  });
  $$("[data-reboot]").forEach(b => b.onclick = () => rebootNode(fleet.find(x => x.id === +b.dataset.reboot)));
  $$("[data-edit]").forEach(b => b.onclick = async () => {
    const n = fleet.find(x => x.id === +b.dataset.edit);
    const name = prompt(t("Name"), n.name); if (name === null) return;
    const address = prompt(t("Address"), n.address); if (address === null) return;
    const location = prompt(t("Location"), n.location || ""); if (location === null) return;
    try { fleet = await api("PUT", "/api/nodes/" + n.id, { name, address, location, notes: n.notes || "" }); renderFleet(); }
    catch (e) { toast(e.message, true); }
  });
  $("#fleet-status").textContent = t("{n} node(s)", { n: fleet.length });
}

$("#sel-all").onchange = e => $$("#fleet-table .sel").forEach(c => c.checked = e.target.checked);
$("#btn-add-node").onclick = async () => {
  try {
    fleet = await api("POST", "/api/nodes", { name: $("#n-name").value, address: $("#n-address").value, location: $("#n-location").value });
    $("#n-name").value = $("#n-address").value = ""; renderFleet();
  } catch (e) { toast(e.message, true); }
};
$("#btn-add-range").onclick = async () => {
  try {
    const r = await api("POST", "/api/nodes/import", { prefix: $("#r-prefix").value, first_ip: $("#r-first").value,
      count: +$("#r-count").value, port: $("#r-port").value ? +$("#r-port").value : null });
    fleet = r.nodes; renderFleet(); toast(t("{n} node(s) added", { n: r.added }));
  } catch (e) { toast(e.message, true); }
};
$("#btn-import").onclick = async () => {
  try {
    const r = await api("POST", "/api/nodes/import", { csv: $("#csv-text").value });
    fleet = r.nodes; renderFleet(); toast(t("{n} node(s) imported", { n: r.added }));
  } catch (e) { toast(e.message, true); }
};
async function rebootNode(n) {
  if (!n || rebooting[n.id]) return;
  if (!confirm(t("Reboot the coupler of {name} ({address})?", { name: n.name, address: n.address }) + "\n\n" +
               t("All outputs go to 0 while it restarts, including the 0–10 V fan output. Set the master fan speed again afterwards if needed.")))
    return;
  try {
    await api("POST", `/api/nodes/${n.id}/reboot`);
  } catch (e) { return toast(e.message, true); }
  const rb = rebooting[n.id] = { t0: Date.now(), seenOffline: false };
  renderFleet();
  const LIMIT_MS = 120000;
  const finish = (r) => { rebooting[n.id] = undefined; if (r) fleetStatus[n.id] = r; renderFleet(); };
  const step = async () => {
    const s = (Date.now() - rb.t0) / 1000;
    let r = null;
    try { r = await api("POST", `/api/nodes/${n.id}/check`); } catch (e) { /* server busy: try again */ }
    if (r && !r.online) rb.seenOffline = true;
    // it may still answer for a moment right after the reset command: count it back once it was gone,
    // or once enough time has passed for a real restart
    if (r && r.online && (rb.seenOffline || s > 20)) {
      finish(r);
      return toast(t("{name} is back online after {s} s", { name: n.name, s: Math.round(s) }));
    }
    if (Date.now() - rb.t0 > LIMIT_MS) {
      finish(r);
      return toast(t("{name} did not come back within {s} s", { name: n.name, s: LIMIT_MS / 1000 }), true);
    }
    renderFleet();
    setTimeout(step, 3000);
  };
  setTimeout(step, 3000);
}

let checking = false, autoCheckTimer = null;
async function checkAllNodes(auto = false) {
  if (checking) return;            // previous round still running (offline nodes take longer)
  checking = true;
  if (!auto) $("#fleet-status").textContent = t("Checking all nodes…");
  try {
    const res = await api("POST", "/api/nodes/scan-all");
    res.forEach(r => fleetStatus[r.id] = r);
    renderFleet();
    const on = res.filter(r => r.online).length;
    $("#fleet-status").textContent = t("{on}/{total} online · checked {time}", { on, total: res.length, time: nowTime() });
  } catch (e) {
    if (auto) $("#fleet-status").textContent = "⚠ " + e.message; else toast(e.message, true);
  } finally { checking = false; }
}
$("#btn-check-all").onclick = () => checkAllNodes(false);
function setAutoCheck(on) {
  clearInterval(autoCheckTimer); autoCheckTimer = null;
  $("#auto-check").checked = on;
  localStorage.setItem("autoCheck", on ? "1" : "");
  if (on) { checkAllNodes(true); autoCheckTimer = setInterval(() => {
    if ($("#tab-fleet").classList.contains("active")) checkAllNodes(true);   // only while the Fleet page is shown
  }, 5000); }
}
$("#auto-check").onchange = e => setAutoCheck(e.target.checked);
$("#btn-test-selected").onclick = () => {
  const ids = $$("#fleet-table .sel:checked").map(c => +c.value);
  if (!ids.length) return toast(t("Select the nodes to test"), true);
  const names = fleet.filter(n => ids.includes(n.id)).map(n => n.name);
  $("#run-dialog-nodes").textContent = t("{n} node(s):", { n: ids.length }) + " " + names.join(", ");
  $("#run-operator").value = localStorage.getItem("operator") || "";
  const dlg = $("#run-dialog");
  dlg.returnValue = "";
  dlg.onclose = async () => {
    if (dlg.returnValue !== "ok") return;
    localStorage.setItem("operator", $("#run-operator").value);
    try {
      const r = await api("POST", "/api/runs", { node_ids: ids, operator: $("#run-operator").value, notes: $("#run-notes").value });
      showTab("runs"); watchRun(r.run_id);
    } catch (e) { toast(e.message, true); }
  };
  dlg.showModal();
};

// =====================================================================
// RUNS
// =====================================================================
let runTimer = null, watchedRun = null;

async function loadRuns() {
  const runs = await api("GET", "/api/runs");
  $("#runs-table tbody").innerHTML = runs.map(r => {
    const s = r.summary || {};
    return `<tr><td>${r.id}</td><td>${fmtTime(r.started)}</td><td>${esc(t(r.status))}</td><td>${esc(r.operator)}</td>
      <td>${r.node_ids.length}</td><td>${s.nodes_ok ?? ""}</td><td>${s.nodes_failed ?? ""}</td>
      <td class="${s.fail ? "FAIL" : ""}">${s.fail ?? ""}</td><td class="${s.warn ? "WARN" : ""}">${s.warn ?? ""}</td>
      <td style="white-space:nowrap"><button class="small" data-run="${r.id}">${t("Open")}</button>
        <a href="/api/runs/${r.id}/pdf"><button class="small">PDF</button></a></td></tr>`;
  }).join("") || `<tr><td colspan="10" class="muted">${t("No test runs yet. Start one from the Fleet tab.")}</td></tr>`;
  $$("[data-run]").forEach(b => b.onclick = () => watchRun(+b.dataset.run));
  if (!watchedRun && runs.length) watchRun(runs[0].id);
}

function watchRun(id) {
  watchedRun = id;
  clearInterval(runTimer);
  const tick = async () => {
    try {
      const r = await api("GET", `/api/runs/${id}`);
      renderRun(r);
      if (r.status !== "running") { clearInterval(runTimer); runTimer = null; }
    } catch (e) { clearInterval(runTimer); toast(e.message, true); }
  };
  tick();
  runTimer = setInterval(tick, 1000);
}

let lastRunStatus = {};
function renderRun(r) {
  const running = r.status === "running";
  if (lastRunStatus[r.id] === "running" && !running) setTimeout(loadRuns, 200);
  lastRunStatus[r.id] = r.status;
  const prog = r.progress || [];
  const s = r.summary || {};
  const fails = running ? prog.reduce((a, p) => a + p.fail, 0) : s.fail;
  const warns = running ? prog.reduce((a, p) => a + p.warn, 0) : s.warn;
  const sensors = running ? prog.reduce((a, p) => a + (p.sensor || 0), 0) : s.sensor_faults;
  const casesRun = running ? prog.reduce((a, p) => a + (p.cases || 0), 0) : (s.cases_run || 0);
  const casesFailed = running ? prog.reduce((a, p) => a + (p.cases_failed || 0), 0) : (s.cases_failed || 0);
  loadCases(r.id, casesRun, running);
  const done = prog.filter(p => ["done", "error", "cancelled"].includes(p.state)).length;
  const nodesFailed = running ? prog.filter(p => p.fail || p.state === "error").length : s.nodes_failed;

  let progressTable = "";
  if (prog.length) {
    progressTable = `<table class="data" style="margin-bottom:14px"><thead><tr><th>${t("Node")}</th><th>${t("Address")}</th><th>${t("State")}</th>
      <th>${t("Current step")}</th><th>${t("Pass")}</th><th>${t("Fail")}</th><th>${t("Warn")}</th><th></th></tr></thead><tbody>${prog.map(p => {
        const tot = p.pass + p.fail + p.warn || 1;
        const badge = p.state === "done" ? (p.fail ? "bad" : "ok") : p.state === "error" ? "bad" : p.state === "running" ? "warn" : "idle";
        return `<tr><td>${esc(p.name)}</td><td>${esc(p.address)}</td><td><span class="badge ${badge}">${esc(t(p.state))}</span></td>
          <td>${esc(p.step)}</td><td>${p.pass}</td><td class="${p.fail ? "FAIL" : ""}">${p.fail}</td><td class="${p.warn ? "WARN" : ""}">${p.warn}</td>
          <td><div class="progress"><div class="p" style="width:${p.pass / tot * 100}%"></div><div class="f" style="width:${p.fail / tot * 100}%"></div><div class="w" style="width:${p.warn / tot * 100}%"></div></div></td></tr>`;
      }).join("")}</tbody></table>`;
  }

  let punch = "";
  let cur = null;
  for (const p of r.problems) {
    if (p.node_name !== cur) { cur = p.node_name; punch += `<tr class="group"><td colspan="6">${esc(p.node_name)} <span class="muted">${esc(p.address)}</span></td></tr>`; }
    punch += `<tr><td class="${p.status}">${t(p.status)}</td><td>${esc(t(p.step))}</td><td>${esc(p.item)}</td>
      <td>${esc(p.expected)}</td><td>${esc(p.actual)}</td><td>${esc(p.message)}</td></tr>`;
  }
  punch = r.problems.length ? `<table class="data"><thead><tr><th>${t("Status")}</th><th>${t("Step")}</th><th>${t("Item")}</th><th>${t("Expected")}</th><th>${t("Actual")}</th><th>${t("Problem")}</th></tr></thead><tbody>${punch}</tbody></table>`
    : `<p class="muted">${running ? t("No problems so far.") : t("No problems found.")}</p>`;

  $("#run-active").innerHTML = `<div class="panel">
    <div class="run-head"><h3>${t("Run")} #${r.id} · ${esc(t(r.status))} <span class="muted" style="font-weight:400">· ${fmtTime(r.started)} · ${esc(r.operator || "")}</span></h3>
      <div class="toolbar" style="margin:0">
        ${running ? `<button class="danger" id="btn-cancel-run">${t("Cancel run")}</button>` : ""}
        <a href="/api/runs/${r.id}/pdf"><button class="primary">${t("PDF punch list")}</button></a>
        <a href="/api/runs/${r.id}/pdf?full=true"><button>${t("PDF full results")}</button></a>
        <a href="/api/runs/${r.id}/report" target="_blank"><button>${t("Printable punch list")}</button></a>
        <a href="/api/runs/${r.id}/csv?problems=true"><button>${t("Punch list CSV")}</button></a>
        <a href="/api/runs/${r.id}/csv?problems=false"><button>${t("All results CSV")}</button></a>
        <a href="/api/runs/${r.id}/report?full=true" target="_blank"><button>${t("Full report")}</button></a>
      </div></div>
    <div class="summary">
      <div><span class="muted">${t("Nodes")}</span><b>${prog.length ? `${done}/${prog.length}` : (s.nodes ?? "–")}</b></div>
      <div class="${nodesFailed ? "bad" : "good"}"><span class="muted">${t("Nodes with faults")}</span><b>${nodesFailed ?? "–"}</b></div>
      <div class="${fails ? "bad" : "good"}"><span class="muted">${t("Failures")}</span><b>${fails ?? "–"}</b></div>
      <div class="${warns ? "warn" : ""}"><span class="muted">${t("Warnings")}</span><b>${warns ?? "–"}</b></div>
      <div class="${sensors ? "bad" : "good"}" title="${esc(t("Broken wire / short circuit on assigned analog inputs"))}"><span class="muted">${t("Sensor faults")}</span><b>${sensors ?? "–"}</b></div>
      ${casesRun ? `<div class="${casesFailed ? "bad" : "good"}" title="${esc(t("Profile test cases"))}${s.burn_in_cycles > 1 ? `, ${esc(t("burn-in · {n} cycles", { n: s.burn_in_cycles }))}` : ""}"><span class="muted">${t("Test cases passed")}</span><b>${casesRun - casesFailed}/${casesRun}</b></div>` : ""}
    </div>
    ${progressTable}
    <h3>${t("Punch list")}</h3>${punch}</div>`;
  const cb = $("#btn-cancel-run");
  if (cb) cb.onclick = async () => { if (confirm(t("Cancel this run? Nodes will be put in safe state."))) await api("POST", `/api/runs/${r.id}/cancel`); };
}

// =====================================================================
// TEST CASES: burn-in matrix, case detail, fingerprint
// =====================================================================
const casesView = { runId: null, count: -1, rows: [], open: {} };

async function loadCases(runId, count, running) {
  if (casesView.runId !== runId) { casesView.runId = runId; casesView.count = -1; casesView.open = {}; $("#run-cases").innerHTML = ""; }
  if (count === casesView.count && !(running && count === 0)) return;
  casesView.count = count;
  if (!count) { $("#run-cases").innerHTML = ""; return; }
  try { casesView.rows = await api("GET", `/api/runs/${runId}/cases`); } catch (e) { return; }
  renderCases();
}

function renderCases() {
  const rows = casesView.rows;
  const byNode = new Map();
  rows.forEach(c => { if (!byNode.has(c.node_id)) byNode.set(c.node_id, []); byNode.get(c.node_id).push(c); });
  const cycles = Math.max(1, ...rows.map(c => c.cycle));
  let html = `<div class="panel"><h3>${t("Test cases")} ${cycles > 1 ? `<small class="muted">${t("burn-in · {n} cycles", { n: cycles })}</small>` : ""}</h3>`;
  for (const [nodeId, list] of byNode) {
    const names = [...new Map(list.map(c => [c.idx, c.name])).entries()].sort((a, b) => a[0] - b[0]);
    const passed = list.filter(c => c.status === "PASS").length;
    html += `<div class="case-node"><div class="case-node-head"><b>${esc(list[0].node_name)}</b>
      <span class="muted">${esc(list[0].address)}</span>
      <span class="badge ${passed === list.length ? "ok" : "bad"}">${passed === list.length ? "✓" : "✗"} ${t("{ok}/{n} passed", { ok: passed, n: list.length })}</span></div>
      <div class="matrix-wrap"><table class="matrix"><thead><tr><th>${t("Case")}</th>${cycles > 1
        ? Array.from({ length: cycles }, (_, i) => `<th title="${t("Cycle")} ${i + 1}">${i + 1}</th>`).join("") : `<th>${t("Result")}</th>`}
        ${cycles > 1 ? `<th>${t("Pass rate")}</th>` : ""}</tr></thead><tbody>`;
    for (const [idx, name] of names) {
      const cells = Array.from({ length: cycles }, (_, i) => list.find(c => c.idx === idx && c.cycle === i + 1));
      const done = cells.filter(Boolean);
      const ok = done.filter(c => c.status === "PASS").length;
      html += `<tr><td class="case-name">#${idx} ${esc(name)}</td>${cells.map(c => !c ? `<td class="cell"></td>` :
        `<td class="cell"><button class="cellbtn ${c.status}" data-case="${c.id}" data-node="${nodeId}" title="${t("Cycle")} ${c.cycle}: ${t(c.status)}">${
          c.status === "PASS" ? "✓" : "✗"}${cycles > 1 ? "" : " " + t(c.status)}</button></td>`).join("")}
        ${cycles > 1 ? `<td class="muted">${ok}/${done.length}</td>` : ""}</tr>`;
    }
    html += `</tbody></table></div><div class="case-detail" id="case-detail-${nodeId}"></div></div>`;
  }
  $("#run-cases").innerHTML = html + "</div>";
  $$("#run-cases .cellbtn").forEach(b => b.onclick = () => openCase(+b.dataset.node, +b.dataset.case));
  // open a case automatically only where something failed (keeps a 50-node page short); click any cell to open
  for (const [nodeId, list] of byNode) {
    const pick = casesView.open[nodeId] || (list.find(c => c.status === "FAIL") || {}).id;
    if (pick) openCase(nodeId, pick);
  }
}

async function openCase(nodeId, caseId) {
  casesView.open[nodeId] = caseId;
  $$(`#run-cases .cellbtn[data-node="${nodeId}"]`).forEach(b => b.classList.toggle("sel", +b.dataset.case === caseId));
  const box = document.getElementById(`case-detail-${nodeId}`);
  if (!box) return;
  try {
    const c = await api("GET", `/api/runs/${casesView.runId}/cases/${caseId}`);
    const d = c.detail;
    box.innerHTML = `<div class="case-card">
      <div class="case-title"><span class="badge ${c.status === "PASS" ? "ok" : "bad"}">${c.status === "PASS" ? "✓ " + t("PASS") : "✗ " + t("FAIL")}</span>
        <b>#${c.idx} ${esc(c.name)}</b><span class="muted">${t("cycle")} ${c.cycle} · ${t("hold")} ${d.hold_s} s${d.settle_s ? ` · ${t("settle")} ${d.settle_s} s` : ""}</span></div>
      ${d.error ? `<div class="warnings" style="list-style:none;padding-left:14px">${esc(d.error)}</div>` : ""}
      <div class="case-cols">
        <div><div class="case-sub">${t("Set")}</div>${(d.actions || []).map(a => `<div class="case-act">${esc(a)}</div>`).join("") || '<div class="muted">–</div>'}</div>
        <div style="flex:2"><div class="case-sub">${t("Pass criteria")}</div>
          <table class="io"><tr><th>${t("Point")}</th><th>${t("Expected")}</th><th>${t("Measured")}</th><th></th></tr>
          ${(d.expectations || []).map(e => `<tr><td>${esc(e.point)}</td><td>${esc(e.expected)} <span class="muted">(${esc(t(e.when))})</span></td>
            <td>${esc(e.actual)}</td><td class="${e.status}">${e.status === "PASS" ? "✓ " + t("PASS") : "✗ " + t("FAIL")}</td></tr>`).join("") || `<tr><td class="muted">${t("no expectations")}</td></tr>`}</table></div>
      </div>
      <div class="case-sub" style="margin-top:10px">${t("Fingerprint")} <span class="muted" style="font-weight:400">· ${t("hover for values · dashed = pass limit")}</span></div>
      <div class="fp" id="fp-${nodeId}"></div></div>`;
    drawFingerprint(document.getElementById(`fp-${nodeId}`), c.trace, d.settle_s);
  } catch (e) { box.innerHTML = `<div class="muted">${esc(e.message)}</div>`; }
}

// Small multiples: one row per signal, each on its own scale, sharing the time axis (never a dual axis).
function drawFingerprint(el, trace, settle) {
  const ts = trace.t || [], series = trace.series || [];
  if (!ts.length || !series.length) { el.innerHTML = `<div class="muted">${t("No samples recorded.")}</div>`; return; }
  const W = Math.max(520, el.clientWidth || 900), LBL = 210, VAL = 120, X0 = LBL, X1 = W - VAL;
  const rowH = s => s.digital ? 30 : 48, GAP = 8, AX = 26;
  const tMax = Math.max(ts[ts.length - 1], 0.001);
  const x = tt => X0 + (tt / tMax) * (X1 - X0);
  let y0 = 4, svg = "";
  const rows = [];
  for (const s of series) {
    const h = rowH(s), vals = s.values.filter(v => v != null);
    let lo = Math.min(...vals, ...(s.refs || [])), hi = Math.max(...vals, ...(s.refs || []));
    if (s.digital) { lo = 0; hi = 1; }
    if (!isFinite(lo)) { lo = 0; hi = 1; }
    if (hi - lo < 1e-9) { hi += 0.5; lo -= 0.5; }
    const pad = s.digital ? 0.12 : 0.12 * (hi - lo);
    lo -= pad; hi += pad;
    const y = v => y0 + h - ((v - lo) / (hi - lo)) * h;
    rows.push({ s, y, y0, h });
    const last = [...s.values].reverse().find(v => v != null);
    const fmtv = v => v == null ? "–" : s.digital ? (v ? t("ON") : t("OFF")) : (Math.abs(v) >= 100 ? v.toFixed(0) : (+v.toFixed(2)).toString());
    svg += `<text x="0" y="${y0 + h / 2 + 4}" class="fp-label">${esc(s.label)}</text>`;
    if (!s.digital && s.unit) svg += `<text x="0" y="${y0 + h / 2 + 18}" class="fp-unit">${esc(s.unit)}</text>`;
    svg += `<line x1="${X0}" x2="${X1}" y1="${y0 + h}" y2="${y0 + h}" class="fp-grid"/>`;
    for (const r of s.refs || []) svg += `<line x1="${X0}" x2="${X1}" y1="${y(r)}" y2="${y(r)}" class="fp-ref"/><text x="${X1 + 4}" y="${y(r) + 4}" class="fp-unit">${fmtv(r)}</text>`;
    let d = "", prev = null;
    s.values.forEach((v, i) => {
      if (v == null) { prev = null; return; }
      const px = x(ts[i]), py = y(v);
      if (prev == null) d += `M${px.toFixed(1)},${py.toFixed(1)}`;
      else d += s.digital ? `H${px.toFixed(1)}V${py.toFixed(1)}` : `L${px.toFixed(1)},${py.toFixed(1)}`;
      prev = v;
    });
    svg += `<path d="${d}" class="fp-line"/>`;
    if (!s.digital) svg += `<text x="${W - 4}" y="${y0 + h / 2 + 4}" class="fp-end" text-anchor="end">${fmtv(last)}</text>
      <text x="${W - 4}" y="${y0 + h / 2 + 18}" class="fp-unit" text-anchor="end">${fmtv(Math.min(...vals))}…${fmtv(Math.max(...vals))}</text>`;
    else svg += `<text x="${W - 4}" y="${y0 + h / 2 + 4}" class="fp-end" text-anchor="end">${fmtv(last)}</text>`;
    y0 += h + GAP;
  }
  const H = y0 + AX;
  // shared time axis
  const step = [0.5, 1, 2, 5, 10, 15, 30, 60, 120, 300].find(s => tMax / s <= 8) || 600;
  let ax = `<line x1="${X0}" x2="${X1}" y1="${y0}" y2="${y0}" class="fp-axis"/>`;
  for (let tt = 0; tt <= tMax + 1e-9; tt += step) ax += `<line x1="${x(tt)}" x2="${x(tt)}" y1="${y0}" y2="${y0 + 4}" class="fp-axis"/><text x="${x(tt)}" y="${y0 + 16}" class="fp-unit" text-anchor="middle">${+tt.toFixed(1)} s</text>`;
  if (settle) ax += `<line x1="${x(settle)}" x2="${x(settle)}" y1="0" y2="${y0}" class="fp-settle"/><text x="${x(settle) + 3}" y="10" class="fp-unit">${t("settle")}</text>`;
  el.innerHTML = `<svg width="${W}" height="${H}" viewBox="0 0 ${W} ${H}" role="img" aria-label="${esc(t("Fingerprint"))}">${svg}${ax}
    <line class="fp-cross" x1="0" x2="0" y1="0" y2="${y0}" visibility="hidden"/><g class="fp-dots"></g>
    <rect x="${X0}" y="0" width="${X1 - X0}" height="${y0}" fill="transparent" class="fp-hit"/></svg><div class="fp-tip" hidden></div>`;
  const svgEl = el.querySelector("svg"), cross = el.querySelector(".fp-cross"), dots = el.querySelector(".fp-dots"), tip = el.querySelector(".fp-tip");
  const hit = el.querySelector(".fp-hit");
  hit.addEventListener("mousemove", ev => {
    const r = svgEl.getBoundingClientRect(), mx = (ev.clientX - r.left) * (W / r.width);
    const tt = (mx - X0) / (X1 - X0) * tMax;
    let i = 0; for (let k = 1; k < ts.length; k++) if (Math.abs(ts[k] - tt) < Math.abs(ts[i] - tt)) i = k;
    const px = x(ts[i]);
    cross.setAttribute("x1", px); cross.setAttribute("x2", px); cross.setAttribute("visibility", "visible");
    dots.innerHTML = rows.map(({ s, y }) => s.values[i] == null ? "" : `<circle cx="${px}" cy="${y(s.values[i])}" r="4" class="fp-dot"/>`).join("");
    tip.hidden = false;
    tip.innerHTML = `<b>${ts[i]} s</b>` + rows.map(({ s }) => {
      const v = s.values[i];
      return `<div><span class="muted">${esc(s.label)}</span> ${v == null ? "–" : s.digital ? (v ? t("ON") : t("OFF")) : (+v.toFixed(2)) + " " + esc(s.unit || "")}</div>`;
    }).join("");
    const left = px / W * r.width;
    tip.style.left = Math.min(left + 14, r.width - 240) + "px";
  });
  hit.addEventListener("mouseleave", () => { cross.setAttribute("visibility", "hidden"); dots.innerHTML = ""; tip.hidden = true; });
}

// =====================================================================
// PROFILE
// =====================================================================
async function loadProfile() {
  $("#profile-text").value = await api("GET", "/api/profile");
  $("#profile-status").textContent = "";
}
$("#btn-reload-profile").onclick = loadProfile;
$("#btn-default-profile").onclick = async () => {
  if (!confirm(t("Replace the editor contents with the factory default profile? (Not saved until you click Save.)"))) return;
  $("#profile-text").value = await api("GET", "/api/profile/default");
};
$("#btn-save-profile").onclick = async () => {
  try {
    await api("PUT", "/api/profile", { yaml: $("#profile-text").value });
    $("#profile-status").textContent = t("Saved {time}", { time: nowTime() });
    toast(t("Profile saved"));
  } catch (e) { toast(e.message, true); }
};
$("#btn-learn").onclick = async () => {
  const address = $("#learn-address").value.trim() || node.address;
  if (!address) return toast(t("Enter the IP of a known-good node"), true);
  if (!confirm(t("Overwrite expected_layout with the modules found on {address}?", { address }))) return;
  try {
    const r = await api("POST", "/api/profile/learn", { address });
    await loadProfile();
    toast(t("Learned {n} modules from {address}", { n: r.layout.length, address }));
  } catch (e) { toast(e.message, true); }
};
$("#profile-text").addEventListener("keydown", e => {
  if (e.key === "Tab") { e.preventDefault(); document.execCommand("insertText", false, "  "); }
  if ((e.metaKey || e.ctrlKey) && e.key === "s") { e.preventDefault(); $("#btn-save-profile").click(); }
});

// =====================================================================
// SETUP / THEME / BRANDING
// =====================================================================
let settings = { digital_parts: {}, group: { enabled: true, refresh_s: 10, rpm_at_0v: 0, rpm_at_10v: null,
  fan_ids: [11, 12, 13], tol_ok_pct: 5, tol_warn_pct: 15, fan_hold_s: 300, fan_delay_s: 3 } };
const PART_KEYS = ["DI2", "DI4", "DI8", "DI16", "DO2", "DO4", "DO8", "DO16"];

async function loadSettings() {
  try { settings = await api("GET", "/api/settings"); } catch (e) { return; }
  $("#site-name").textContent = settings.site_name || "";
  const img = $("#logo");
  if (settings.has_logo) { img.src = "/api/logo?t=" + Date.now(); img.classList.add("show"); }
  else { img.removeAttribute("src"); img.classList.remove("show"); }
  if (settings.site_name) document.title = settings.site_name + " – WAGO " + t("Node Tester");
  $("#app-version").textContent = t("Version {v}", { v: settings.version || "dev" });
  const on = settings.group ? settings.group.enabled : true;
  $('#tabs button[data-tab="group"]').hidden = !on;
  if (!on && $("#tab-group").classList.contains("active")) showTab("node");
}

function currentTheme() { return document.documentElement.getAttribute("data-theme") || "light"; }
function setTheme(t) {
  document.documentElement.setAttribute("data-theme", t);
  localStorage.setItem("theme", t);
  $$("input[name=theme]").forEach(r => r.checked = r.value === t);
  $("#theme-toggle").textContent = t === "dark" ? "☀" : "☾";
}
$("#theme-toggle").onclick = () => setTheme(currentTheme() === "dark" ? "light" : "dark");
$$("input[name=theme]").forEach(r => r.onchange = () => setTheme(r.value));
setTheme(currentTheme());

function renderSetup() {
  $("#set-site").value = settings.site_name || "";
  $("#logo-preview").innerHTML = settings.has_logo ? `<img src="/api/logo?t=${Date.now()}" alt="logo">` : esc(t("No logo"));
  const parts = settings.digital_parts || {};
  $("#parts-grid").innerHTML = PART_KEYS.map(k => `<span>${t(k.startsWith("DI") ? "Digital in, {n} ch" : "Digital out, {n} ch", { n: k.slice(2) })}</span>
    <input data-part="${k}" value="${esc(parts[k] || "")}" placeholder="${k}">`).join("");
  $$("input[name=theme]").forEach(r => r.checked = r.value === currentTheme());
  const g = settings.group || {};
  $("#set-grp-enabled").checked = g.enabled !== false;
  const sel = $("#set-grp-refresh"), rv = String(+(g.refresh_s || 10));
  if (![...sel.options].some(o => o.value === rv)) sel.add(new Option(rv + " s", rv));
  sel.value = rv;
  $("#set-grp-r0").value = g.rpm_at_0v ?? 0;
  $("#set-grp-r10").value = g.rpm_at_10v ?? "";
  (g.fan_ids || [11, 12, 13]).forEach((id, i) => $("#set-grp-id" + (i + 1)).value = id);
  $("#set-grp-tok").value = g.tol_ok_pct ?? 5;
  $("#set-grp-twarn").value = g.tol_warn_pct ?? 15;
  $("#set-grp-hold").value = g.fan_hold_s ?? 300;
  $("#set-grp-delay").value = g.fan_delay_s ?? 3;
  (g.fan_ao || [1, 2, 3].map(c => ({ module: 6, channel: c }))).forEach((pt, i) => {
    $(`#set-grp-ao${i + 1}-m`).value = String(pt.module);
    $(`#set-grp-ao${i + 1}-c`).value = String(pt.channel);
  });
  $("#set-grp-tcold").value = g.temp_cold ?? 20;
  $("#set-grp-thot").value = g.temp_hot ?? 60;
  (g.temps || GRP_TEMPS_DEFAULT).forEach((tp, i) => ["in", "out"].forEach(side => {
    const pt = (tp && tp[side]) || {};
    $(`#set-grp-t${i + 1}-${side}-m`).value = String(pt.module ?? 0);
    $(`#set-grp-t${i + 1}-${side}-c`).value = String(pt.channel ?? 1);
  }));
}
$("#logo-file").onchange = e => {
  const f = e.target.files[0];
  if (!f) return;
  const rd = new FileReader();
  rd.onload = async () => {
    try {
      await api("POST", "/api/settings/logo", { filename: f.name, data: rd.result });
      await loadSettings(); renderSetup(); toast(t("Logo updated"));
    } catch (err) { toast(err.message, true); }
    e.target.value = "";
  };
  rd.readAsDataURL(f);
};
$("#btn-logo-remove").onclick = async () => {
  await api("DELETE", "/api/settings/logo"); await loadSettings(); renderSetup(); toast(t("Logo removed"));
};
$("#btn-save-setup").onclick = async () => {
  const digital_parts = {};
  $$("#parts-grid input").forEach(i => { if (i.value.trim()) digital_parts[i.dataset.part] = i.value.trim(); });
  try {
    const r10 = $("#set-grp-r10").value.trim();
    const group = { enabled: $("#set-grp-enabled").checked, refresh_s: +$("#set-grp-refresh").value,
                    rpm_at_0v: +($("#set-grp-r0").value || 0), rpm_at_10v: r10 === "" ? null : +r10,
                    fan_ids: [1, 2, 3].map(i => +$("#set-grp-id" + i).value),
                    tol_ok_pct: +$("#set-grp-tok").value, tol_warn_pct: +$("#set-grp-twarn").value,
                    fan_hold_s: +($("#set-grp-hold").value || 0), fan_delay_s: +($("#set-grp-delay").value || 0),
                    temp_cold: +$("#set-grp-tcold").value, temp_hot: +$("#set-grp-thot").value,
                    fan_ao: [1, 2, 3].map(f => ({ module: +$(`#set-grp-ao${f}-m`).value, channel: +$(`#set-grp-ao${f}-c`).value })),
                    temps: [1, 2, 3].map(f => Object.fromEntries(["in", "out"].map(side => [side,
                      { module: +$(`#set-grp-t${f}-${side}-m`).value, channel: +$(`#set-grp-t${f}-${side}-c`).value }]))) };
    await api("PUT", "/api/settings", { site_name: $("#set-site").value, digital_parts, group });
    await loadSettings(); renderSetup();
    if (node.scan) $("#rack").innerHTML = rackHtml(node.scan), renderScan(node.scan);
    toast(t("Setup saved"));
  } catch (e) { toast(e.message, true); }
};

// =====================================================================
// SIMULATOR SETUP
// =====================================================================
const sim = { layout: [], saved: [], options: [], expected: [], preview: null, dirty: false };

async function loadSim() {
  try {
    const r = await api("GET", "/api/sim");
    sim.layout = [...r.layout]; sim.saved = [...r.layout]; sim.options = r.options; sim.expected = r.expected_layout;
    sim.preview = r.preview; sim.dirty = false;
    $("#sim-add-select").innerHTML = simOptionsHtml("");
    renderSim(r.is_default ? t("Built-in default layout") : t("Custom layout"));
  } catch (e) { toast(e.message, true); }
}
function simOptionsHtml(selected) {
  const groups = {};
  sim.options.forEach(o => (groups[o.group] = groups[o.group] || []).push(o));
  return Object.entries(groups).map(([g, opts]) => `<optgroup label="${esc(g)}">${opts.map(o =>
    `<option value="${esc(o.key)}" ${o.key === selected ? "selected" : ""}>${esc(o.label)}</option>`).join("")}</optgroup>`).join("");
}
function renderSim(statusText) {
  const pv = sim.preview;
  const mods = pv ? pv.modules : [];
  $("#sim-table tbody").innerHTML = sim.layout.map((k, i) => {
    const m = mods[i] || {};
    const pi = m.in_bits || m.out_bits ? `${m.in_bits ? t("{n} DI bits", { n: m.in_bits }) : ""}${m.in_bits && m.out_bits ? ", " : ""}${m.out_bits ? t("{n} DO bits", { n: m.out_bits }) : ""}`
      : t("{i} in / {o} out words", { i: m.in_words || 0, o: m.out_words || 0 });
    return `<tr><td>${i + 1}</td>
      <td><select data-i="${i}" class="sim-sel">${simOptionsHtml(k)}</select></td>
      <td><span class="sw ${m.color || "grey"}"></span>${esc(m.kind || "")}</td>
      <td class="muted">${pi}</td>
      <td style="white-space:nowrap"><button class="small" data-up="${i}" ${i === 0 ? "disabled" : ""}>↑</button>
        <button class="small" data-down="${i}" ${i === sim.layout.length - 1 ? "disabled" : ""}>↓</button>
        <button class="small" data-dup="${i}" title="${esc(t("Duplicate"))}">⧉</button>
        <button class="small danger" data-rm="${i}">✕</button></td></tr>`;
  }).join("") || `<tr><td colspan="5" class="muted">${t("No modules. Add some below.")}</td></tr>`;
  $("#sim-count").textContent = t("{n} module(s)", { n: sim.layout.length });
  if (pv) {
    $("#sim-rack").innerHTML = rackHtml(pv, "simulate").replace(/ id="[^"]*"/g, "");
    const img = pv.image;
    const match = sim.expected.length ? (JSON.stringify(sim.expected) === JSON.stringify(sim.layout)
      ? `<span class="badge ok">${t("matches the profile's expected layout")}</span>` : `<span class="badge warn">${t("differs from the profile's expected layout")}</span>`) : "";
    $("#sim-status").innerHTML = `${esc(statusText || "")}${sim.dirty ? ` · <b style="color:var(--warn)">${t("unsaved changes")}</b>` : ""} ·
      ${t("process image {aw} words, {db} digital bits", { aw: `${img.analog_in_words}/${img.analog_out_words}`, db: `${img.digital_in_bits}/${img.digital_out_bits}` })} ${match}`;
  }
  $$(".sim-sel").forEach(sel => sel.onchange = () => { sim.layout[+sel.dataset.i] = sel.value; simChanged(); });
  $$("[data-up]").forEach(b => b.onclick = () => { const i = +b.dataset.up; [sim.layout[i - 1], sim.layout[i]] = [sim.layout[i], sim.layout[i - 1]]; simChanged(); });
  $$("[data-down]").forEach(b => b.onclick = () => { const i = +b.dataset.down; [sim.layout[i + 1], sim.layout[i]] = [sim.layout[i], sim.layout[i + 1]]; simChanged(); });
  $$("[data-dup]").forEach(b => b.onclick = () => { const i = +b.dataset.dup; sim.layout.splice(i + 1, 0, sim.layout[i]); simChanged(); });
  $$("[data-rm]").forEach(b => b.onclick = () => { sim.layout.splice(+b.dataset.rm, 1); simChanged(); });
}
async function simChanged(statusText) {
  sim.dirty = JSON.stringify(sim.layout) !== JSON.stringify(sim.saved);
  if (!sim.layout.length) { sim.preview = { modules: [], image: { analog_in_words: 0, analog_out_words: 0, digital_in_bits: 0, digital_out_bits: 0 } }; return renderSim(statusText); }
  try { sim.preview = await api("POST", "/api/sim/preview", { layout: sim.layout }); }
  catch (e) { toast(e.message, true); }
  renderSim(statusText);
}
$("#sim-add").onclick = () => { sim.layout.push($("#sim-add-select").value); simChanged(); };
$("#sim-from-profile").onclick = () => {
  if (!sim.expected.length) return toast(t("The profile has no expected_layout yet"), true);
  sim.layout = [...sim.expected]; simChanged(t("Copied from the profile"));
};
$("#sim-from-node").onclick = async () => {
  const addr = prompt(t("IP address of the node to copy the module list from"), localStorage.getItem("nodeAddress") || "");
  if (!addr) return;
  try {
    const r = await api("POST", "/api/node/scan", { address: addr });
    sim.layout = r.modules.map(m => m.key); simChanged(t("Copied from {address}", { address: addr }));
  } catch (e) { toast(e.message, true); }
};
$("#sim-default").onclick = async () => {
  if (!confirm(t("Go back to the built-in simulated layout? Running simulated nodes restart."))) return;
  try { await api("DELETE", "/api/sim"); await loadSim(); toast(t("Simulator reset to the built-in layout")); }
  catch (e) { toast(e.message, true); }
};
$("#sim-save").onclick = async () => {
  try {
    await api("PUT", "/api/sim", { layout: sim.layout });
    await loadSim();
    toast(t("Saved. Simulated nodes restart with the new modules (rescan them on the Node I/O page)."));
    if (node.scan && isSimAddress(node.address)) scanNode(node.address);
  } catch (e) { toast(e.message, true); }
};

// ---- simulated fleet helper
$("#btn-add-sim").onclick = async () => {
  const csv = [1, 2, 3, 4, 5].map(i => `SIM ${String(i).padStart(2, "0")}, simulate${i}, Simulation`).join("\n");
  try { const r = await api("POST", "/api/nodes/import", { csv }); fleet = r.nodes; renderFleet(); toast(t("5 simulated nodes added")); }
  catch (e) { toast(e.message, true); }
};

// =====================================================================
// GROUP: fan speeds of the whole fleet + master fan speed
// =====================================================================
const grp = { timer: null, busy: false, data: null, kp: "", settleUntil: 0 };
const GRP_SETTLE_MS = 12000;     // fans ramp after a new setpoint: don't colour them red meanwhile
const fmtRpm = v => v == null ? "–" : Math.round(v).toLocaleString(I18N.locale);
const fmtV = v => v == null ? "–" : (+v).toFixed(1);

// master command scaling (Setup page): rpm <-> 0-10 V on a straight line; null rpm_at_10v = volts
function grpScale() {
  const g = (grp.data && grp.data.settings) || settings.group || {};
  if (g.rpm_at_10v == null || g.rpm_at_10v === "" || +g.rpm_at_10v === (+g.rpm_at_0v || 0)) return null;
  const r0 = +g.rpm_at_0v || 0, r10 = +g.rpm_at_10v;          // r10 may be below r0 (inverted)
  return { r0, r10, lo: Math.min(r0, r10), hi: Math.max(r0, r10) };
}
const voltsToRpm = (v, sc) => sc.r0 + (sc.r10 - sc.r0) * v / 10;
const rpmToVolts = (r, sc) => (r - sc.r0) / (sc.r10 - sc.r0) * 10;

// "seconds since last read" counters: server-side age at answer time + time since the answer
// (independent of the browser's clock)
function grpAge(tRead) {
  if (tRead == null || !grp.data) return null;
  return Math.max(0, grp.data.timestamp - tRead + (Date.now() - (grp.recvAt || Date.now())) / 1000);
}
function grpTick() {
  $$("#grp-table .grp-age[data-tread]").forEach(el => {
    const a = grpAge(+el.dataset.tread);
    if (a != null) el.textContent = `⏱ ${Math.floor(a)} s`;
  });
  grpStatusLine();
}
function grpStatusLine() {
  const d = grp.data;
  if (!d) return;
  const since = (Date.now() - (grp.recvAt || Date.now())) / 1000;
  const last = d.pass_end ? Math.max(0, Math.floor(d.timestamp - d.pass_end + since)) : null;
  const auto = $("#grp-auto").checked;
  let txt = grp.manual || (auto && (d.reading || d.next_in == null))
    ? t("Reading fans…") + (last != null ? " · " + t("last pass {a} s ago", { a: last }) : "")
    : !auto
      ? t("Auto refresh off") + (last != null ? " · " + t("last pass {a} s ago", { a: last }) : "")
      : t("Last pass {a} s ago · next in {b} s", { a: last ?? 0, b: Math.max(0, Math.ceil(d.next_in - since)) });
  if (d.error) txt = "⚠ " + d.error + " · " + txt;
  $("#grp-status").textContent = txt;
}

const GRP_POLL_MS = 2000;        // the page only fetches the server's latest snapshot
function groupStart() {
  clearInterval(grp.tick);
  grp.tick = setInterval(grpTick, 1000);
  if (grp.data) renderGroup();     // show the last values right away when coming back
  else $("#grp-status").textContent = t("Reading all nodes…");
  groupPoll();
}
function groupStop() { clearTimeout(grp.timer); grp.timer = null; clearInterval(grp.tick); grp.tick = null; }

// this browser's id: the server reads continuously only while some browser has Auto refresh on
grp.client = Math.random().toString(36).slice(2, 12);
const grpQuery = (extra = "") => `/api/group/status?client=${grp.client}&auto=${$("#grp-auto").checked ? 1 : 0}${extra}`;

async function groupPoll(fresh = false) {
  clearTimeout(grp.timer); grp.timer = null;
  if (grp.busy) return;
  grp.busy = true;
  try {
    const d = await api("GET", grpQuery(fresh ? "&fresh=1" : ""));
    const key = JSON.stringify([d.pass_end, d.master_volts, d.settings]);
    grp.data = d; grp.recvAt = Date.now();
    if (key !== grp.renderKey) { grp.renderKey = key; renderGroup(); }
    grpStatusLine();
  } catch (e) {
    $("#grp-status").textContent = "⚠ " + e.message;
  } finally {
    grp.busy = false;
    if ($("#tab-group").classList.contains("active") && $("#grp-auto").checked)
      grp.timer = setTimeout(groupPoll, GRP_POLL_MS);
  }
}

function renderGroup() {
  const d = grp.data, nodes = d.nodes, fanNames = d.fans;
  renderMasterDisplay(d.master_volts);
  if ($("#keypad").open) kpRender();       // node count on the Send button follows the fleet
  // summary tiles
  const online = nodes.filter(n => n.online);
  const fans = online.flatMap(n => n.fans);
  const read = fans.filter(f => f.rpm != null), running = read.filter(f => f.rpm > 50);
  const graded = online.flatMap(n => n.fans.map((f, i) => grpGrade(n, f, i))).filter(Boolean);
  const offSet = graded.filter(g => g.cls === "warn" || g.cls === "bad").length;
  const held = read.filter(f => f.stale).length;
  $("#gs-online").textContent = `${online.length} / ${nodes.length}`;
  $("#gs-online-sub").textContent = nodes.length - online.length ? t("{n} offline", { n: nodes.length - online.length }) : "";
  $("#gs-fans").textContent = `${running.length} / ${fans.length}`;
  $("#gs-fans-sub").textContent = [fans.length - read.length ? t("{n} not answering", { n: fans.length - read.length }) : "",
    offSet ? t("{n} off setpoint", { n: offSet }) : "",
    held ? t("{n} showing last value", { n: held }) : ""].filter(Boolean).join(" · ");
  $("#gs-avg").textContent = read.length ? fmtRpm(read.reduce((a, f) => a + f.rpm, 0) / read.length) : "–";
  const rpms = read.map(f => f.rpm);
  $("#gs-range").textContent = rpms.length ? `${fmtRpm(Math.min(...rpms))} – ${fmtRpm(Math.max(...rpms))}` : "–";
  $(".grp-stat:nth-child(1)").classList.toggle("bad", nodes.length > online.length);
  $(".grp-stat:nth-child(2)").classList.toggle("bad", fans.length > read.length || graded.some(g => g.cls === "bad"));

  $("#grp-table thead").innerHTML = `<tr><th>${t("Status")}</th><th>${t("IP address")}</th><th>${t("Name")}</th>
    <th class="num">${t("Fan outputs")} <small>V</small></th>${fanNames.map((f, i) => `<th class="num">${esc(t("Fan {n}", { n: i + 1 }))} <small class="muted">ID ${esc(f.id)} · rpm</small></th>`).join("")}</tr>`;
  if (!nodes.length) {
    $("#grp-table tbody").innerHTML = `<tr><td colspan="${4 + fanNames.length}" class="grp-empty">${t("No nodes in the fleet. Add them on the Fleet page.")}</td></tr>`;
    return;
  }
  $("#grp-table tbody").innerHTML = nodes.map(n => {
    const state = !n.online ? "off" : n.busy ? "busy" : "on";
    const label = { on: t("Online"), off: t("Offline"), busy: t("Under test") }[state];
    const out = !n.online ? "" : (n.outputs || []).length ? (n.outputs.map((o, k) => o.volts == null
        ? `<span class="grp-terr" title="${esc(t("Fan {n}", { n: k + 1 }) + ": " + (o.error || ""))}">⚠</span>`
        : `<span class="grp-volt" title="${esc(t("Fan {n}", { n: k + 1 }) + " · " + t("module {m} ch {c}", { m: o.module, c: o.channel }) + (o.part ? " · " + o.part : ""))}">${fmtV(o.volts)}</span>`)
      .join('<span class="muted"> · </span>')) : `<span class="muted">–</span>`;
    const fanCells = fanNames.map((_, i) => {
      if (!n.online) return `<td class="num muted">–</td>`;
      const f = n.fans[i], temps = grpTemps((n.temps || [])[i]);
      if (!f || f.rpm == null) return `<td class="num"><div class="grp-rpm"><span class="grp-ferr" title="${esc(f && f.error || "")}">⚠ ${t("no answer")}</span>${f ? grpCounts(f) : ""}${temps}</div></td>`;
      const pct = f.max_rpm ? Math.max(0, Math.min(100, f.rpm / f.max_rpm * 100)) : 0;
      const g = grpGrade(n, f, i);
      let tip = g ? t("Setpoint {sp} rpm · off by {d} rpm ({p} % of max.)", { sp: fmtRpm(g.sp), d: fmtRpm(Math.abs(f.rpm - g.sp)), p: g.pct.toFixed(1) }) : "";
      if (f.stale) tip = t("Last value, {s} s old – no new reading yet", { s: Math.round(f.age) }) + (f.error ? ` (${f.error})` : "") + (tip ? "\n" + tip : "");
      const a = grpAge(f.t_read);
      const age = a == null ? "" : `<small class="grp-age" data-tread="${f.t_read}" title="${esc(t("Seconds since this fan was last read"))}">⏱ ${Math.floor(a)} s</small>`;
      return `<td class="num"><div class="grp-rpm ${g ? g.cls : ""} ${f.stale ? "stale" : ""}" title="${esc(tip)}"><b>${age}${fmtRpm(f.rpm)}</b><span class="grp-bar"><i style="width:${pct.toFixed(1)}%"></i></span>${grpCounts(f)}${temps}</div></td>`;
    }).join("");
    return `<tr class="grp-${state}" title="${esc(n.error || "")}">
      <td><span class="grp-pill ${state}"><i></i>${label}</span></td>
      <td><span class="grp-ip ${state}">${esc(n.address)}</span></td>
      <td>${esc(n.name)}</td>
      <td class="num">${out}</td>${fanCells}</tr>`;
  }).join("");
}

// setpoint of a fan from the read-back of its own 0-10 V output; colour by the difference
function grpGrade(n, f, i) {
  const o = (n.outputs || [])[i];
  if (!o || o.volts == null || f.rpm == null) return null;
  const sc = grpScale(), max = f.max_rpm || (sc ? sc.hi : 0);
  if (!max) return null;
  const sp = sc ? voltsToRpm(o.volts, sc) : o.volts / 10 * max;
  const pct = Math.abs(f.rpm - sp) / max * 100;
  const g = (grp.data && grp.data.settings) || settings.group || {};
  if (Date.now() < grp.settleUntil) return { cls: "settle", sp, pct };
  return { cls: pct <= (g.tol_ok_pct ?? 5) ? "ok" : pct <= (g.tol_warn_pct ?? 15) ? "warn" : "bad", sp, pct };
}

const GRP_TEMPS_DEFAULT = [{ in: { module: 2, channel: 4 }, out: { module: 2, channel: 1 } },
                           { in: { module: 3, channel: 1 }, out: { module: 2, channel: 2 } },
                           { in: { module: 3, channel: 2 }, out: { module: 2, channel: 3 } }];
// "inlet → outlet" temperature line of one fan cell
function grpTemps(tp) {
  if (!tp || (!tp.in && !tp.out)) return "";
  const one = (pt, name) => {
    if (!pt) return { html: `<span class="muted">–</span>`, tip: `${name}: ${t("not used")}` };
    const where = t("module {m} ch {c}", { m: pt.module, c: pt.channel });
    if (pt.error) return { html: `<span class="grp-terr">⚠</span>`, tip: `${name} (${where}): ${pt.error}` };
    if (pt.diag) return { html: `<span class="grp-terr">⚠</span>`, tip: `${name} (${where}): ${t(pt.diag)}` };
    if (pt.value == null) return { html: `<span class="muted">?</span>`, tip: `${name} (${where})` };
    const v = `${pt.value.toFixed(1)}${pt.unit === "°C" ? "°" : ""}`;
    return { html: `<b style="color:${grpTempColor(pt.value)}">${v}</b>`, tip: `${name} (${where}): ${pt.value.toFixed(1)} ${pt.unit}` };
  };
  const a = one(tp.in, t("Inlet")), b = one(tp.out, t("Outlet"));
  const dt = tp.in && tp.out && tp.in.value != null && tp.out.value != null && !tp.in.error && !tp.out.error && !tp.in.diag && !tp.out.diag
    ? `\nΔT ${(tp.out.value - tp.in.value).toFixed(1)} ${tp.out.unit}` : "";
  const unit = (tp.out && tp.out.unit) || (tp.in && tp.in.unit) || "";
  return `<small class="grp-temp" title="${esc(a.tip + "\n" + b.tip + dt)}">🌡 ${a.html} <span class="grp-tarrow">→</span> ${b.html}${unit && unit !== "°C" ? " " + esc(unit) : ""}</small>`;
}
// green (cool) -> yellow -> red (hot) between the Setup limits
function grpTempColor(v) {
  const g = (grp.data && grp.data.settings) || settings.group || {};
  const lo = +(g.temp_cold ?? 20), hi = +(g.temp_hot ?? 60);
  const f = hi > lo ? Math.max(0, Math.min(1, (v - lo) / (hi - lo))) : 0;
  return `hsl(${Math.round(120 * (1 - f))} 72% 38%)`;
}

function grpCounts(f) {
  return `<small class="grp-cnt" title="${esc(t("Successful / failed Modbus reads of this fan"))}">✓ ${f.ok ?? 0} <span class="${f.fail ? "bad" : ""}">✗ ${f.fail ?? 0}</span></small>`;
}

function renderMasterDisplay(v) {
  const sc = grpScale();
  $("#grp-entry-v").textContent = v == null ? "–" : sc ? fmtRpm(voltsToRpm(v, sc)) : fmtV(v);
  $(".grp-entry-num small").textContent = sc ? "rpm" : "V";
  $("#grp-entry-pct").textContent = v == null ? t("not set") : sc ? `${fmtV(v)} V · ${Math.round(v * 10)} %` : `${Math.round(v * 10)} %`;
  $("#grp-entry-fill").style.width = v == null ? "0" : `${Math.max(0, Math.min(100, v * 10))}%`;
}

// ---- keypad ----
function kpVolts() {          // keypad entry -> volts (NaN if empty/invalid)
  const sc = grpScale(), x = parseFloat(grp.kp);
  return grp.kp === "" || isNaN(x) ? NaN : sc ? rpmToVolts(x, sc) : x;
}
function kpRender() {
  const s = grp.kp, sc = grpScale(), v = kpVolts();
  const valid = !isNaN(v) && v >= -1e-9 && v <= 10 + 1e-9;
  $("#kp-value").textContent = s === "" ? "0" : s;
  $("#keypad .kp-display small").textContent = sc ? "rpm" : "V";
  $("#kp-hint").textContent = sc ? t("Enter {a} – {b} rpm", { a: fmtRpm(sc.lo), b: fmtRpm(sc.hi) }) : t("Enter 0.0 – 10.0 V");
  $('#keypad [data-kp="."]').disabled = !!sc;
  $$("#keypad [data-kp-set]").forEach(b => b.textContent = sc ? fmtRpm(voltsToRpm(+b.dataset.kpSet, sc)) : `${+b.dataset.kpSet * 10} %`);
  $("#kp-pct").textContent = valid ? (sc ? `${fmtV(v)} V · ${Math.round(v * 10)} %` : `${Math.round(v * 10)} %`) : "– %";
  $("#kp-hint").classList.toggle("bad", s !== "" && !valid);
  const online = grp.data ? grp.data.nodes.filter(n => n.online && !n.busy).length : 0;
  $("#kp-send").textContent = t("Send to {n} nodes", { n: online });
  $("#kp-send").disabled = !valid || !online;
}
function kpPress(k) {
  let s = grp.kp;
  if (k === "back") s = s.slice(0, -1);
  else if (k === ".") { if (grpScale()) return; if (!s.includes(".")) s = (s || "0") + "."; }
  else if (/^\d$/.test(k)) {
    const dec = s.split(".")[1];
    if (dec != null && dec.length >= 2) return;           // two decimals are enough
    s = (s === "0" ? "" : s) + k;
  }
  if (s.length > (grpScale() ? 6 : 5)) return;
  grp.kp = s; kpRender();
}
$("#grp-entry").onclick = () => {
  const v = grp.data && grp.data.master_volts, sc = grpScale();
  grp.kp = v == null ? "" : sc ? String(Math.round(voltsToRpm(v, sc))) : String(+(+v).toFixed(2));
  kpRender();
  $("#keypad").showModal();
};
$$("#keypad [data-kp]").forEach(b => b.onclick = () => kpPress(b.dataset.kp));
$$("#keypad [data-kp-set]").forEach(b => b.onclick = () => {
  const sc = grpScale(), v = +b.dataset.kpSet;
  grp.kp = sc ? String(Math.round(voltsToRpm(v, sc))) : b.dataset.kpSet; kpRender();
});
$("#kp-clear").onclick = () => { grp.kp = ""; kpRender(); };
$("#kp-cancel").onclick = () => $("#keypad").close();
$("#keypad").addEventListener("keydown", e => {
  if (/^\d$/.test(e.key) || e.key === ".") kpPress(e.key);
  else if (e.key === ",") kpPress(".");
  else if (e.key === "Backspace") kpPress("back");
  else if (e.key === "Enter") { if (!$("#kp-send").disabled) $("#kp-send").click(); }
  else return;
  e.preventDefault();
});
$("#kp-send").onclick = async () => {
  const volts = Math.max(0, Math.min(10, Math.round(kpVolts() * 1000) / 1000));
  $("#kp-send").disabled = true;
  try {
    const r = await api("POST", "/api/group/master", { volts });
    $("#keypad").close();
    const failed = r.results.filter(x => !x.ok), sc = grpScale();
    const what = sc ? `${fmtRpm(voltsToRpm(r.volts, sc))} rpm (${fmtV(r.volts)} V)` : `${fmtV(r.volts)} V`;
    $("#grp-apply-result").innerHTML = `<div class="${failed.length ? "bad" : "good"}">${failed.length ? "⚠" : "✓"} ${esc(t("Sent {v} to {ok}/{total} nodes", { v: what, ok: r.ok, total: r.total }))} · ${nowTime()}</div>`
      + (failed.length ? `<ul>${failed.map(x => `<li><b>${esc(x.address)}</b> ${esc(x.error || "")}</li>`).join("")}</ul>` : "");
    if (grp.data) grp.data.master_volts = r.volts;
    grp.settleUntil = Date.now() + GRP_SETTLE_MS;
    renderMasterDisplay(r.volts);
    if ($("#grp-auto").checked) groupPoll(); else $("#grp-refresh").onclick();
  } catch (e) { toast(e.message, true); kpRender(); }
};
$("#grp-refresh").onclick = async () => {
  if ($("#grp-auto").checked) {
    try { await api("POST", "/api/group/refresh"); } catch (e) { toast(e.message, true); }
    return setTimeout(groupPoll, 300);
  }
  // auto refresh off: one pass, wait for it, then stay quiet again
  if (grp.manual) return;
  grp.manual = true; grpStatusLine();
  try { await groupPoll(true); } finally { grp.manual = false; grpStatusLine(); }
};
$("#grp-reset").onclick = async () => {
  try {
    await api("POST", "/api/group/reset-counters");
    if (grp.data) { grp.data.nodes.forEach(n => n.fans.forEach(f => { f.ok = 0; f.fail = 0; })); renderGroup(); }
    toast(t("Counters reset"));
  } catch (e) { toast(e.message, true); }
};
$("#grp-auto").onchange = e => {
  localStorage.setItem("grpAuto", e.target.checked ? "1" : "0");
  clearTimeout(grp.timer); grp.timer = null;
  if (e.target.checked) return groupPoll();
  // tell the server this browser no longer wants continuous reading (it goes quiet if no one else does)
  api("GET", grpQuery()).catch(() => {});
  grpStatusLine();
};
$("#grp-auto").checked = localStorage.getItem("grpAuto") !== "0";

const qs = new URLSearchParams(location.search);
loadSettings().then(() => { if (localStorage.getItem("tab") === "setup") renderSetup(); });
if (qs.get("node")) { showTab("node"); scanNode(qs.get("node")); }
else showTab(qs.get("tab") || localStorage.getItem("tab") || "node");
