"""Catalog of WAGO 750 I/O modules and decoding of the coupler's module-ID words.

The 750-362 reports the connected modules in registers 0x2030..0x2033
(word 0 of 0x2030 is the coupler itself, then one word per module).

* Complex modules (analog, serial, ...) report their article number,
  e.g. 461 (0x01CD) for a 750-461.
* Digital modules cannot report an article number; instead they report a
  bit code:
      bit 0      = module has inputs
      bit 1      = module has outputs
      bits 2-7   = not used
      bits 8-14  = module size in bits
      bit 15     = 1 -> this is a digital module
  e.g. 0x8401 = 4 channel DI, 0x8202 = 2 channel DO.

Complex modules occupy whole words in the register process image; the sizes
below are the factory-default sizes. Anything not listed can be described in
the test profile under `module_overrides`.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Optional

KIND_DI = "DI"
KIND_DO = "DO"
KIND_DIO = "DIO"
KIND_AI = "AI"
KIND_AO = "AO"
KIND_SPECIAL = "SPECIAL"
KIND_UNKNOWN = "UNKNOWN"


@dataclass
class CatalogEntry:
    kind: str
    channels: int
    in_words: int
    out_words: int
    description: str
    # Engineering scaling of the raw value (optional, for display only).
    unit: str = ""
    raw_full: int = 0          # raw value representing eng_full
    eng_full: float = 0.0
    eng_zero: float = 0.0
    signed: bool = False       # raw is a signed 16 bit value
    scale: float = 0.0         # alternative: eng = raw * scale (e.g. RTD 0.1 degC)
    diag: str = ""             # sensor diagnostics in the data word: "rtd" | "rtd_150" | "lowbits_4_20" | ""


def _ai(ch, desc, unit="", raw_full=0x7FFF, eng_full=0.0, eng_zero=0.0, signed=False, scale=0.0, diag=""):
    return CatalogEntry(KIND_AI, ch, ch, 0, desc, unit, raw_full, eng_full, eng_zero, signed, scale, diag)


def _ao(ch, desc, unit="", raw_full=0x7FFF, eng_full=0.0, eng_zero=0.0, signed=False):
    return CatalogEntry(KIND_AO, ch, 0, ch, desc, unit, raw_full, eng_full, eng_zero, signed)


CATALOG: dict[int, CatalogEntry] = {
    # ---- Analog inputs (green) ----
    450: _ai(4, "4AI RTD, configurable", "°C", signed=True, scale=0.1, diag="rtd"),
    451: _ai(8, "8AI RTD, configurable", "°C", signed=True, scale=0.1, diag="rtd"),
    452: _ai(2, "2AI 0-20 mA", "mA", eng_full=20.0),
    453: _ai(4, "4AI 0-20 mA", "mA", eng_full=20.0),
    454: _ai(2, "2AI 4-20 mA", "mA", eng_full=20.0, eng_zero=4.0, diag="lowbits_4_20"),
    455: _ai(4, "4AI 4-20 mA", "mA", eng_full=20.0, eng_zero=4.0, diag="lowbits_4_20"),
    456: _ai(2, "2AI ±10 V diff.", "V", eng_full=10.0, signed=True),
    457: _ai(4, "4AI ±10 V", "V", eng_full=10.0, signed=True),
    458: _ai(8, "8AI thermocouple", "°C", signed=True, scale=0.1),
    459: _ai(4, "4AI 0-10 V", "V", eng_full=10.0),
    460: _ai(4, "4AI RTD Pt100", "°C", signed=True, scale=0.1, diag="rtd"),
    461: _ai(2, "2AI RTD Pt100", "°C", signed=True, scale=0.1, diag="rtd"),
    462: _ai(2, "2AI thermocouple", "°C", signed=True, scale=0.1),
    463: _ai(4, "4AI RTD Pt1000, -30…+150 °C", "°C", signed=True, scale=0.1, diag="rtd_150"),
    464: _ai(4, "2/4AI RTD (4-ch default)", "°C", signed=True, scale=0.1, diag="rtd"),
    465: _ai(2, "2AI 0-20 mA", "mA", eng_full=20.0),
    466: _ai(2, "2AI 4-20 mA", "mA", eng_full=20.0, eng_zero=4.0),
    467: _ai(2, "2AI 0-10 V", "V", eng_full=10.0),
    468: _ai(4, "4AI 0-10 V", "V", eng_full=10.0),
    469: _ai(2, "2AI thermocouple", "°C", signed=True, scale=0.1),
    470: _ai(2, "2AI 0-20 mA", "mA", eng_full=20.0),
    472: _ai(2, "2AI 0-20 mA 16 bit", "mA", eng_full=20.0),
    474: _ai(2, "2AI 4-20 mA 16 bit", "mA", eng_full=20.0, eng_zero=4.0),
    475: _ai(2, "2AI 0-1 A AC/DC", "A", eng_full=1.0),
    476: _ai(2, "2AI ±10 V", "V", eng_full=10.0, signed=True),
    477: _ai(2, "2AI 0-10 V AC/DC", "V", eng_full=10.0),
    478: _ai(2, "2AI 0-10 V", "V", eng_full=10.0),
    479: _ai(2, "2AI ±10 V", "V", eng_full=10.0, signed=True),
    480: _ai(2, "2AI 0-20 mA diff.", "mA", eng_full=20.0),
    483: _ai(2, "2AI 0-30 V DC", "V", eng_full=30.0),
    485: _ai(2, "2AI 4-20 mA Ex i", "mA", eng_full=20.0, eng_zero=4.0),
    492: _ai(2, "2AI 4-20 mA isolated", "mA", eng_full=20.0, eng_zero=4.0),
    496: _ai(8, "8AI 0/4-20 mA", "mA", eng_full=20.0),
    497: _ai(8, "8AI 0-10 V", "V", eng_full=10.0),
    # ---- Analog outputs (blue) ----
    550: _ao(2, "2AO 0-10 V", "V", eng_full=10.0),
    552: _ao(2, "2AO 0-20 mA", "mA", eng_full=20.0),
    553: _ao(4, "4AO 0-20 mA", "mA", eng_full=20.0),
    554: _ao(2, "2AO 4-20 mA", "mA", eng_full=20.0, eng_zero=4.0),
    555: _ao(4, "4AO 4-20 mA", "mA", eng_full=20.0, eng_zero=4.0),
    556: _ao(2, "2AO ±10 V", "V", eng_full=10.0, signed=True),
    557: _ao(4, "4AO ±10 V", "V", eng_full=10.0, signed=True),
    559: _ao(4, "4AO 0-10 V", "V", eng_full=10.0),
    560: _ao(2, "2AO 0-10 V 10 bit", "V", eng_full=10.0),
    562: _ao(2, "2AO ±10 V 16 bit", "V", eng_full=10.0, signed=True),
    563: _ao(2, "2AO 0/4-20 mA 16 bit", "mA", eng_full=20.0),
    # ---- Specialty (grey) ----
    # 750-652 serial interface, default configuration 48 bytes in / 48 bytes out
    652: CatalogEntry(KIND_SPECIAL, 1, 24, 24, "Serial interface RS-232/RS-485 (48 byte PI)"),
}


@dataclass
class Module:
    position: int                 # 1-based position on the K-bus
    code: int                     # raw ID word from 0x2030..
    key: str                      # "750-461", "DI8", "DO4", "DIO2"
    part: str                     # display text
    kind: str
    description: str
    channels: int
    in_words: int = 0             # complex modules: words in register input image
    out_words: int = 0
    in_bits: int = 0              # digital modules: bits in digital image
    out_bits: int = 0
    in_word_offset: Optional[int] = None   # register address in input image
    out_word_offset: Optional[int] = None  # register address in output image
    di_offset: Optional[int] = None        # discrete-input index (FC2)
    do_offset: Optional[int] = None        # coil index (FC5/FC15)
    unit: str = ""
    diag: str = ""
    known: bool = True
    scaling: dict = field(default_factory=dict)

    def to_dict(self):
        return asdict(self)


def decode_module(position: int, code: int, overrides: Optional[dict] = None) -> Module:
    overrides = overrides or {}
    if code & 0x8000:
        size = (code >> 8) & 0x7F
        is_in = bool(code & 0x01)
        is_out = bool(code & 0x02)
        if is_in and is_out:
            kind, key, part = KIND_DIO, f"DIO{size}", f"Digital I/O, {size} bit"
        elif is_out:
            kind, key, part = KIND_DO, f"DO{size}", f"Digital output, {size} ch"
        else:
            kind, key, part = KIND_DI, f"DI{size}", f"Digital input, {size} ch"
        return Module(
            position=position, code=code, key=key, part=part, kind=kind,
            description=part, channels=size,
            in_bits=size if is_in else 0, out_bits=size if is_out else 0,
        )

    key = f"750-{code}"
    ov = overrides.get(key) or overrides.get(str(code)) or {}
    entry = CATALOG.get(code)
    if entry is None and not ov:
        return Module(position=position, code=code, key=key, part=key, kind=KIND_UNKNOWN,
                      description="Unknown complex module - add it to module_overrides in the profile",
                      channels=0, known=False)
    base = asdict(entry) if entry else {
        "kind": KIND_SPECIAL, "channels": 1, "in_words": 0, "out_words": 0,
        "description": "Module defined in profile", "unit": "", "raw_full": 0,
        "eng_full": 0.0, "eng_zero": 0.0, "signed": False, "scale": 0.0, "diag": ""}
    base.update({k: v for k, v in ov.items() if k in base})
    if base["kind"] == KIND_SPECIAL or code == 652:
        base["kind"] = KIND_SPECIAL
    scaling = {k: base[k] for k in ("raw_full", "eng_full", "eng_zero", "signed", "scale")}
    return Module(
        position=position, code=code, key=key, part=key, kind=base["kind"],
        description=base["description"], channels=int(base["channels"]),
        in_words=int(base["in_words"]), out_words=int(base["out_words"]),
        unit=base["unit"], scaling=scaling, diag=base.get("diag") or "",
    )


def to_signed(v: int) -> int:
    return v - 0x10000 if v & 0x8000 else v


# Sensor diagnostics visible in the data word of the default process image.
# (The status byte is only reachable through register communication.)
#  rtd          WAGO RTD modules, standard format, 0.1 degC: open sensor / broken wire -> overrange,
#               value limited to 8500 (850.0 degC); short circuit / underrange -> -2000 or 0x8001.
#               (750-461, 750-464, 750-451 manuals)
#  rtd_150      WAGO 750-463 (4AI RTD, -30 .. +150 degC, Pt1000 default): the value is limited to the
#               range ends like on the 750-464, so open sensor / broken wire -> 1500 (150.0 degC),
#               short circuit / underrange -> -300 (-30.0 degC).
#               NOTE: inferred from the 750-464 manual (Table 28) and the 750-463 data sheet range;
#               confirm with an open channel on a real 750-463.
#  lowbits_4_20 WAGO 4-20 mA modules: B0 and B1 set with value 0x0003 below 4 mA / wire break;
#               B0 set at the top of the range (0x7FF9 / 0x7FFB) for overrange. (750-454, 750-455 manuals)
def channel_diag(raw: int, diag: str) -> Optional[dict]:
    if diag == "rtd":
        v = to_signed(raw)
        if v >= 8500:
            return {"code": "wire_break", "text": "Broken wire / sensor open",
                    "detail": "RTD reads the 850 °C limit (overrange): open sensor or broken wire"}
        if v <= -2000:
            return {"code": "short", "text": "Short circuit / underrange",
                    "detail": "RTD reads the -200 °C limit: sensor or wiring short-circuited"}
    elif diag == "rtd_150":
        v = to_signed(raw)
        if v >= 1500:
            return {"code": "wire_break", "text": "Broken wire / sensor open",
                    "detail": "RTD reads the 150 °C limit (overrange): open sensor or broken wire"}
        if v <= -300:
            return {"code": "short", "text": "Short circuit / underrange",
                    "detail": "RTD reads the -30 °C limit: sensor or wiring short-circuited"}
    elif diag == "lowbits_4_20":
        if raw & 0x3 == 0x3 and raw < 0x4000:
            return {"code": "wire_break", "text": "Broken wire / below 4 mA",
                    "detail": "Current below 4 mA: open loop, broken wire or transmitter without power"}
        if raw & 0x1 and raw >= 0x7FF0:
            return {"code": "overrange", "text": "Overrange (> 20 mA)",
                    "detail": "Current above 20 mA: transmitter fault or short to supply"}
    return None


def raw_to_eng(raw: int, scaling: dict) -> Optional[float]:
    """Best-effort engineering value for display. Returns None if unknown."""
    if not scaling:
        return None
    val = to_signed(raw) if scaling.get("signed") else raw
    if scaling.get("scale"):
        return round(val * scaling["scale"], 2)
    full = scaling.get("raw_full") or 0
    if not full or not scaling.get("eng_full"):
        return None
    z, f = scaling.get("eng_zero", 0.0), scaling["eng_full"]
    if scaling.get("signed"):
        return round(val / full * f, 3)
    return round(z + (val / full) * (f - z), 3)


def build_process_image(modules: list[Module]) -> dict:
    """Assign process-image addresses.

    WAGO register image layout: all complex (word) modules first in K-bus
    order, then the digital bits packed LSB-first into the following words.
    The coil / discrete-input address space only contains the digital bits.
    """
    ai = ao = di = do = 0
    for m in modules:
        if m.in_words:
            m.in_word_offset = ai
            ai += m.in_words
        if m.out_words:
            m.out_word_offset = ao
            ao += m.out_words
    for m in modules:
        if m.in_bits:
            m.di_offset = di
            di += m.in_bits
        if m.out_bits:
            m.do_offset = do
            do += m.out_bits
    return {
        "analog_in_words": ai,
        "analog_out_words": ao,
        "digital_in_bits": di,
        "digital_out_bits": do,
        "total_in_words": ai + (di + 15) // 16,
        "total_out_words": ao + (do + 15) // 16,
    }
