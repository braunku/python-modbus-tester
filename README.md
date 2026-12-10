# WAGO 750-362 Node Tester

A web tool for bringing up and testing WAGO 750-362 Modbus TCP nodes in the server
cooling system. It has two modes:

* **Node I/O** reads the K-bus module list from one coupler and draws the node. It
  shows the raw value of every input and output live. You can switch each digital
  output, force analog outputs, and send Modbus RTU requests through the 750-652 to the fans.
* **Fleet test** checks up to 50 identical nodes against one **test profile**. It
  verifies the module layout, checks every sensor against its expected range, switches
  every DO, steps every AO, and runs each fan at several speeds. The result is a
  punch list of failures for the builders, which you can print or export as CSV.

The Node I/O page draws the node the way it looks in the panel: the coupler, the 750-602 potential feed (assumed
to always sit right of the coupler), every detected module with its part number, and the 750-600 end module. The LEDs
show live states. Module colors on top of each module: **yellow** = DI, **red** = DO, **green** = AI, **blue** = AO,
**grey** = specialty (750-652).

On the coupler, **LINK 1** flashes green on every read, and the **I/O** LED is green when the coupler reports no
error. When there is an error it flashes red in WAGO's blink code (fast flashing, then *code* flashes, then
*argument* flashes). The page also shows the decoded code, e.g. **4 – 6: K-bus interrupted after I/O module 6**,
with what to do, so nobody has to count flashes. The code is read from registers **0x1020/0x1021** (LedErrCode /
LedErrArg). A test run fails a node that reports a blink code. A **Size** slider under the node scales the graphic from 50% to 125%.

**Broken-wire detection (PT sensor fail):** analog input modules that report sensor errors in their data word are
checked on every live read. A faulty channel lights its LED red, the module pulses red on the graphic, and the channel
row shows *Broken wire / sensor open*, *Short circuit*, *Broken wire / below 4 mA* or *Overrange*. Test runs report it
under the *sensor diagnostics* step and count **Sensor faults** in the summary, the PDF and the printed report.

| Modules | Detected from the data word (default process image) |
|---|---|
| RTD 750-461, 750-460, 750-464, 750-450, 750-451 | ≥ 8500 (850.0 °C limit) = open sensor / broken wire; ≤ −2000 (−200.0 °C) = short circuit / underrange |
| RTD 750-463 (Pt1000, −30 … +150 °C) | ≥ 1500 (150.0 °C limit) = open sensor / broken wire; ≤ −300 (−30.0 °C) = short circuit / underrange. *Inferred from the 750-464 manual; check once with an open channel on a real module.* |
| 4–20 mA 750-454, 750-455 | value 0x0003 with bits 0+1 set = below 4 mA / broken wire; bit 0 set near full scale = overrange |

Other 4–20 mA modules can be added with `module_overrides: {"750-466": {diag: lowbits_4_20}}` once you've confirmed
their behavior. Spare channels with no sensor read as broken wire. That's expected, so they are only noted (INFO).

On the **Fleet** page, **Recheck every 5 s** keeps the online/layout status current while the page is open.

**Languages:** English, 中文 (Simplified Chinese), Deutsch and Español, picked from the menu at the top right. Each
browser remembers its choice; the first visit follows the browser language, and `?lang=de` in the URL sets it directly.
The web interface is translated. Texts produced by the test engine (punch-list messages, module descriptions, blink-code
explanations) and the PDF/CSV reports stay in English. Translations are in
[app/static/i18n.js](app/static/i18n.js); `python tools/i18n_keys.py` (also run by the tests) lists any UI text that
is missing a translation.

Other features: **dark mode** (☾/☀ button, top right), a **Setup** page (site name, logo shown top right and on
reports, part numbers shown for digital modules), and **PDF** downloads of the punch list and full results.

![Node I/O page: simulated 750-362 node with live I/O](docs/node-io.png)

*Node I/O page in dark mode showing a simulated node: node graphic with live LEDs, coupler status and module cards.*

![Test runs page: fleet test with summary, per-node progress and punch list](docs/test-runs.png)

*Test runs page after a fleet test on five simulated nodes: summary (including sensor faults), per-node progress and
the punch list grouped by node, with PDF/CSV downloads.*

## Quick start

```bash
docker compose up -d --build          # UI on http://<host>:8081
```

All data (the profile, node list and run history) lives in the `tester-data` volume, mounted at `/data`.

### Simulation mode (no hardware)

Type **`simulate`** as the IP address on the Node I/O page, or use it as a node address in the fleet. The tester
then starts a simulated 750-362 node inside its own process: the same module layout, live analog values, and
ebm-papst fans on the 750-652 that follow their AO speed command. There are five scenarios:

| Address | Scenario |
|---|---|
| `simulate` / `simulate1` | healthy node |
| `simulate2` | fan 3 cannot exceed 2100 rpm (speed fail + P_Limit warning) |
| `simulate3` | fan 2 does not answer on RS-485 |
| `simulate4` | PT3 open circuit, leak detector active |
| `simulate5` | modules 4 and 6 swapped |
| `simulate6` | K-bus fault: I/O LED blink code 4 – 6 |

The **Simulator** page sets which modules the simulated node has. You can pick, reorder, duplicate and remove
modules, copy the list from the profile's expected layout or from a real node, and see the node graphic update as
you edit. Saving restarts the simulated nodes with the new modules. Simulated fans follow the AO channels assigned to
them in the profile, so a layout that doesn't match the profile's wiring shows up as fan failures, just as it would
on a real node.

**Fleet → Add 5 simulated nodes** adds all five, so you can try a full test run and the PDF punch list.
Simulated nodes are marked **SIMULATED** on the Node I/O page. They reset when the container restarts.

The separate simulator container (`docker compose --profile sim up -d`, nodes at `simulator:5020` to `5024`)
still works too, for testing over real TCP.

### Deploy on a site laptop / server

1. Install Docker. Copy this folder to the machine, or `docker save wago-node-tester | gzip > tester.tar.gz`
   and `docker load` it on the target.
2. The machine needs an IP address on the node network. Modbus TCP uses port 502.
3. `TZ=America/Chicago docker compose up -d` (use your site's time zone; it is used for report timestamps), then open
   `http://<machine>:8081`.
4. In **Setup**, enter the site name and upload the logo.

## Workflow for the build crew

1. **Profile tab**: describe one correct node. Scan a known-good node and click
   **Learn layout from node**. Then name the sensors with their valid ranges, enter the fan register map,
   and add any DO→DI or AO→AI feedback wiring.
2. **Fleet tab**: add the nodes (one at a time, an IP range, or CSV). Click
   **Check all nodes** to see which ones are online and which have the wrong layout.
3. Select nodes and click **Test selected nodes…**. Up to `parallel_nodes` nodes run at the same time.
4. **Test runs tab** shows live progress per node and the punch list. Hand out the **PDF punch list**, which has
   a "Done" column so builders can tick items off. **PDF full results** is the complete record of every check.
   A fixed node can be re-tested on its own.

Test steps per node (order and selection set by `steps` in the profile):

| Step | What is checked |
|---|---|
| connect | Coupler answers and identifies as 750-362 |
| layout | K-bus modules match `expected_layout` position by position; process-image size matches what the coupler reports |
| inputs | **Sensor diagnostics**: broken wire / short circuit on every channel of modules that report it (FAIL for assigned signals, INFO for spare channels); each `analog_signals` entry is within min/max; each `digital_signals` entry is in its expected state; a snapshot of all raw inputs is saved |
| digital_outputs | Each DO is switched ON then OFF and read back. If feedback is configured, the DI must follow |
| analog_outputs | Each AO is driven through `test_points_raw` and read back. If feedback is configured, the AI must be within tolerance |
| fans | 750-652 init handshake; each fan answers on RTU (identification, max speed, temperatures recorded); motor status = OK, warnings flagged; for each speed in `speeds_pct`, the fan's AO is set and the rpm read over RTU must be within tolerance after `settle_s` |
| test_cases | The profile's test cases (and burn-in cycles). See *Test cases, burn-in and fingerprints* below |
| safe state | Always runs, including after errors or cancel: DOs off, AOs 0 (which also stops the fans) |

**Safety:** a test run switches real outputs and starts fans. The UI asks for
confirmation first. Make sure the equipment is safe to operate before starting.

## Group page: all fans, one master speed

The **Group** tab reads every node in the fleet and shows one row per node: online/offline (the IP address turns
green or red), the read-back of channel 1 of the node's 0–10 V output module, and the actual speed of its three fans.
The fans are read one after another over the node's 750-652 with the speed-only ebm-papst model.

* **Master fan speed:** tap the big number to open the keypad. The value is written to channel 1 of the first
  0–10 V output module (e.g. 750-559) on every online node; that output drives all three fans. Nodes that are under
  test are left alone.
* **Colors:** each fan speed is compared with the setpoint of its node: green = in range, yellow = slightly off,
  red = far off (difference in % of the fan's max. speed). For 12 s after a new master speed the fans show grey
  while they ramp.
* **Setup page → Group mode:** turn the page on/off, the refresh rate (1–60 s), the 0–10 V ↔ rpm scaling of the
  master command (empty = enter volts), the three fan Modbus IDs (default 11, 12, 13) and the color limits
  (default 5 % / 15 %).
* **Fan temperatures:** under each fan speed, inlet → outlet temperature from the node's analog inputs
  (Setup: module position + channel per fan; defaults fan 1 mod 2 ch 4 → mod 2 ch 1, fan 2 mod 3 ch 1 → mod 2 ch 2,
  fan 3 mod 3 ch 2 → mod 2 ch 3). Colored green → red over the RTD scale min … max (Setup, default 20 … 60 °C); hover for ΔT.
* **Background reading:** the server reads the fans in the background and keeps the last result; every open
  Group page shows that same result. Each fan shows ✓ / ✗ counters of successful and failed Modbus reads.
  The server only reads continuously while at least one browser has **Auto refresh** ticked; with it off
  everywhere it is quiet, and *Refresh now* (or sending a master speed) reads the fleet exactly once.

**Several browsers at once:** the Group page never multiplies the traffic. Live I/O and fan auto-read on the
Node I/O page are shared too: browsers asking for the same node (or the same fan) at the same time get one
coupler read between them. A click on *Read* or writing an output always gets fresh data.

## Technical reference

### 750-362 registers used

| Address | Access | Use |
|---|---|---|
| 0x0000+ | FC4 (or FC3) | Input process image. Complex/analog words come first in K-bus order, then digital inputs packed LSB-first |
| 0x0000+ | FC6/FC16 | Output process image, same layout |
| 0x0200+ | FC3 | Read back the output process image |
| 0x0000+ | FC2 / FC5 / FC15 | Discrete inputs / coils (digital bits only) |
| 0x1022 to 0x1025 | FC3 | Size of the analog-out / analog-in / digital-out / digital-in image (used as a cross-check) |
| 0x1020 / 0x1021 | FC3 | I/O LED error code / argument (blink code), 0 = no error; decoded in [app/coupler_errors.py](app/coupler_errors.py) |
| 0x2010 to 0x2014 | FC3 | Firmware revision, series, item number, firmware version |
| 0x2030 (65 words), 0x2031 to 0x2033 | FC3 | Module description: word 0 = coupler (362), then one word per module |
| 0x2040 | FC6 | Software reset: write 0x55AA (the Fleet page's **Reboot** button). Outputs go to 0 while the coupler restarts. Taken from the 750-341/352 register maps, so confirm it on the first real 750-362 |

Module ID words: complex modules return their part number (e.g. `461`). Digital modules
return a code: bit 15 = digital, bits 8–14 = size in bits, bit 0 = input, bit 1 = output
(e.g. `0x8401` = 4 DI, `0x8202` = 2 DO). Process-image sizes for complex modules come from
[app/catalog.py](app/catalog.py). Add any module that is missing, or configured differently, under
`module_overrides` in the profile.

### 750-652 / Modbus RTU tunnel

[app/rtu.py](app/rtu.py) contains an RTU master (CRC16, FC 1/3/4/5/6/16, exception and
CRC checks, retries). It moves bytes through the module's 48-byte process image (C0/S0, C1/S1, D0–D45)
using the TR/TA transmit and RA/RR receive handshakes, plus IR/IA initialization. The module's
register position in the image is worked out from the K-bus scan, so it can sit anywhere in the node.
Serial settings (baud, parity, RS-485) are kept in the module and set with WAGO-I/O-CHECK.

### Test cases, burn-in and fingerprints

Besides the fixed steps, the profile can define **test cases**, which run in order as the `test_cases` step.
Each case **sets** outputs, **holds** while recording every signal involved, and then checks its **pass criteria**:

```yaml
test_cases:
  burn_in_cycles: 1            # repeat the whole list N times (burn-in)
  sample_interval_s: 0.5
  cases:
    - name: "Pump on, fans 50 %"
      set:
        - {point: "DO 3.2", value: on}
        - {point: "AO 7.2", value: 5V}           # or 12mA, 50%, raw; "fan:all" = 50% sets every fan's AO
      hold_s: 10
      settle_s: 4                                # 'always' checks start after 4 s
      expect:
        - {point: "DI 2.1", eq: on}
        - {point: "fan:all", eq: 50%, tol: 10%}  # fan speed read over Modbus RTU (% of max speed or rpm)
        - {point: "PT1 supply water", lt: 25}    # profile signal names work too
        - {point: "Supply pressure", gt: 2.5, when: always}
    - name: "Pump off, fans stopped"
      set: [{point: "DO 3.2", value: off}, {point: "fan:all", value: 0%}]
      hold_s: 8
      expect: [{point: "DI 2.1", eq: off}, {point: "fan:all", eq: 0%, tol: 5%}]
```

- **Points:** `DO 3.1`, `DI 2.1`, `AI 4.1`, `AO 7.2` (module.channel), any signal or output name from the profile,
  `fan:<name>` or `fan:all`.
- **Checks:** `eq` (with `tol`), `lt`, `le`, `gt`, `ge`, `between: [a, b]`. Each is checked either at the end of the
  hold (`when: end`, the default) or on **every sample** after `settle_s` (`when: always`).
- **Burn-in:** `burn_in_cycles` repeats the list. `stop_on_failure` stops at the first failure, and
  `pause_between_cycles_s` adds a pause between cycles.
- **Fingerprint:** every case records its signals at `sample_interval_s`. The Test runs page shows a **burn-in
  matrix** (case × cycle) per node. Click a cell to see what was set, each pass criterion with its measured value, and
  the fingerprint: one small line chart per signal on a shared time axis, with dashed lines at the pass limits and a
  hover readout.
- **Reports:** failed criteria appear in the punch list. The PDFs have a *Test cases* section with the matrix and the
  case details with fingerprints. The punch-list PDF includes cycle 1 of every case plus every failed cycle; the
  full-results PDF includes every case run.

### Fans: speed by AO, monitoring over RTU

The fans are never written to over Modbus. Each fan in `fans.devices` is assigned an analog output
(`ao: {module, channel}`), which drives the fan's 0–10 V set-value input. The tester steps that AO through
`speeds_pct` (scaled between `ao_raw_0` and `ao_raw_100`) and reads the fan back over RTU.
AO channels assigned to fans are skipped in the general analog-output step.

Fan register maps are defined as **models** in [config/fan_models.yaml](config/fan_models.yaml). The
built-in `ebmpapst` model follows the ebm-papst *MODBUS parameter specification, product range V6.3*
(identification 0x0013 at IR 0xD000):

| Register | Point | Decoding |
|---|---|---|
| IR 0xD010 | Actual speed | raw / 64000 × max speed |
| HR 0xD119 | Max. speed | rpm (used when `max_rpm: auto`) |
| IR 0xD011 | Motor status | bits: PHA, TFE, SKF, FB, TFM, HLL, BLK, n_Limit, RL_Cal, UzLow → **FAIL** |
| IR 0xD012 | Warning | bits: I_Limit, L_high, P_Limit, TE/TM/TEI_high, UzLow, Braking, n_Low, OpenCir, UzHigh, UeHigh, LRF → **WARN** |
| IR 0xD015–D017 | Module / motor / electronics temperature | °C, signed |
| IR 0xD018, D019, D01A, D01C, D027, D028 | Direction, modulation, current set value, enable input, power (W), set value source | see the YAML |

The relative speed register (0xD010) is used because it exists on all spec versions. The absolute rpm
register 0xD02D was only added in V6.x.

**Adding another make/model:** copy the `generic-example` block into the profile under `fan_models:`, give it a
key, list its points (register, input/holding, kind `value`/`relative`/`bits`/`enum`, scaling), and name the
`speed_point`, `fault_points` and `warning_points`. Then set `fans.model` (all fans) or `model:` on a single
device. Mixed makes in one node are fine. The 750-652 card on the Node I/O page has a **Fan monitor** that reads
and decodes every point of a chosen slave and model, which is useful for checking a new model definition.

### Check these on the first real node

These details come from WAGO manuals for the 750-652 and the sister couplers 750-341/750-830.
I could not open the 750-362 manual itself, so check these on site:

1. **750-652 byte order inside a register.** The default is `low_first` (byte 0 = low byte).
   If RTU requests time out but the S0 bits in the Node I/O card look wrong, tick
   **Swap PI byte order**, or set `fans.byte_order: high_first`.
2. **750-652 mode.** The module must be in serial mode, not in data-exchange mode. The process image
   can be 24 or 48 bytes. The size is **detected automatically**: if the coupler's analog image sizes
   (0x1022/0x1023) don't match the module list, the scan works out the 652 size from the difference.
   It accepts the result only when inputs and outputs agree on an 8, 24 or 48 byte setting, and shows
   it as a note (not a warning). An 8-byte 652 is detected so the other addresses are right, but RS-485
   through the tester needs 24 or 48 bytes. The coupler's numbers win over a size in
   `module_overrides`; if the two disagree, the note says so and tells you what to change.
3. **0x1022/0x1023 units.** Some firmware reports bits and some reports words. Both are
   accepted, and any other value raises a layout warning.
4. **Fans.** The fan AO assignments in the default profile (AO 7.2–7.4) are examples; set the real ones.
   ebm-papst fans are commonly delivered at 19200 baud 8E1, address 1 (check your model's data sheet), so give each fan its own address
   (HR 0xD100, for example with EC-Control) and set the same serial settings in the 750-652. Fans set to speed-control
   mode reach `speed% × max speed`. In open-loop (PWM) mode the rpm does not follow the AO linearly; raise
   `tolerance_pct`, or set `max_rpm` to a measured value.
5. **Modbus watchdog** (0x1000). The Node I/O page shows its value. If it is enabled, outputs drop
   when no Modbus traffic arrives in time. This is normally fine, since the tester polls continuously.

### Node graphics

The module images in `app/static/img/modules/` were cut from `assets/wago_reference.png` by
[tools/make_module_images.py](tools/make_module_images.py). The script blanks the printed part numbers and LEDs; the
web page writes the detected part number and lights the LEDs. Digital modules use the 8- or 16-channel graphic, analog
modules use the round-LED graphic for up to 4 channels and the LED-panel graphic for 8, and the 750-652 and unknown
modules use the 750-652 graphic. Digital modules don't report an article number, so the part number shown for them
comes from **Setup**. To change the look, edit the reference picture and run the script again (it needs Pillow).

## Development

```bash
pip install -r requirements-dev.txt
pytest -q                      # unit tests + full sequence against simulated nodes
python -m simulator.sim        # simulator on ports 5020-5024
DATA_DIR=./data uvicorn app.main:app --reload --port 8080
```

```
app/
  main.py        FastAPI routes + printable report
  wago.py        coupler scan, process image map, I/O read/write
  catalog.py     module catalog + ID-word decoding
  modbus_tcp.py  Modbus TCP client and connection pool
  rtu.py         Modbus RTU master + 750-652 transport
  fans.py        model-driven fan reader (decoding, faults, warnings)
  sequence.py    fleet test runner
  profile.py     test profile model (YAML)
  storage.py     SQLite (nodes, runs, results)
  settings.py    site name, logo, digital part numbers
  pdf_report.py  PDF punch list / full results
  static/        web UI (no build step)
config/default_profile.yaml
config/fan_models.yaml   fan register maps (ebm-papst + example)
simulator/sim.py 750-362 + 750-652 + RTU fan simulator (also embedded for "simulate" addresses)
tools/make_module_images.py   cuts the node picture into module graphics
assets/wago_reference.png     the reference picture
tests/
```

## License

MIT, see [LICENSE](LICENSE). WAGO, ebm-papst and Modbus are trademarks of their respective owners; this project is not affiliated with them.
