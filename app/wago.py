"""WAGO 750-362 Modbus TCP coupler access: K-bus scan, process image, I/O."""
from __future__ import annotations

import time
from typing import Optional

from .catalog import (KIND_AI, KIND_AO, KIND_DI, KIND_DIO, KIND_DO, KIND_SPECIAL,
                      KIND_UNKNOWN, Module, build_process_image, channel_diag, decode_module,
                      raw_to_eng)
from .modbus_tcp import ModbusError, ModbusExceptionResponse, ModbusTcpClient

# Register addresses (WAGO 750-3xx Modbus TCP coupler register map)
REG_MODULE_IDS = (0x2030, 0x2031, 0x2032, 0x2033)  # coupler + modules 1-64, 65-128, ...
REG_CNF_ANALOG_OUT = 0x1022    # size of word (analog/complex) output image
REG_CNF_ANALOG_IN = 0x1023     # size of word (analog/complex) input image
REG_CNF_DIGITAL_OUT = 0x1024   # number of digital output bits
REG_CNF_DIGITAL_IN = 0x1025    # number of digital input bits
REG_FW_REVISION = 0x2010
REG_SERIES = 0x2011
REG_ITEM = 0x2012
REG_FW_MAJOR = 0x2013
REG_FW_MINOR = 0x2014
REG_WATCHDOG_TIME = 0x1000
OUTPUT_READBACK_OFFSET = 0x0200   # FC3 at 0x0200+ reads back the output image

COLORS = {KIND_DI: "yellow", KIND_DO: "red", KIND_DIO: "orange", KIND_AI: "green",
          KIND_AO: "blue", KIND_SPECIAL: "grey", KIND_UNKNOWN: "grey"}


class NodeScan:
    def __init__(self, address: str, coupler: dict, modules: list[Module], image: dict,
                 warnings: list[str], notes: Optional[list[str]] = None):
        self.address, self.coupler, self.modules = address, coupler, modules
        self.image, self.warnings = image, warnings
        self.notes = notes or []      # informational, e.g. an auto-detected 750-652 size
        self.timestamp = time.time()

    def module(self, position: int) -> Module:
        for m in self.modules:
            if m.position == position:
                return m
        raise KeyError(f"no module at position {position}")

    def serial_modules(self) -> list[Module]:
        return [m for m in self.modules if m.code == 652]

    def layout_keys(self) -> list[str]:
        return [m.key for m in self.modules]

    def to_dict(self):
        mods = []
        for m in self.modules:
            d = m.to_dict()
            d["color"] = COLORS.get(m.kind, "grey")
            mods.append(d)
        return {"address": self.address, "coupler": self.coupler, "modules": mods,
                "image": self.image, "warnings": self.warnings, "notes": self.notes, "timestamp": self.timestamp}


def _try(fn, default=None):
    try:
        return fn()
    except ModbusError:
        return default


SERIAL_652_SIZES = (4, 12, 24)   # 750-652 process image: 8, 24 or 48 bytes (same size in and out)


def _image_matches(raw: int, words: int) -> bool:
    # The analog sizes are documented in bits on some firmware and words on others.
    return raw in (words, words * 16)


def fit_652_size(modules: list[Module], ai_raw: int, ao_raw: int,
                 overrides: Optional[dict] = None) -> Optional[int]:
    """Words per 750-652 that make the module list match the coupler's analog image sizes.

    The coupler's sizes are what the hardware really uses, so this also corrects a 652 size set
    in module_overrides. The answer is accepted only if inputs and outputs give the same size
    and it is a real 652 setting. Returns None if there is no such size.
    """
    serial = [m for m in modules if m.code == 652]
    if not serial or any(m.kind == KIND_UNKNOWN for m in modules):
        return None
    fixed_in = sum(m.in_words for m in modules if m.code != 652)
    fixed_out = sum(m.out_words for m in modules if m.code != 652)
    for unit in (16, 1):
        if ai_raw % unit or ao_raw % unit:
            continue
        d_in, d_out = ai_raw // unit - fixed_in, ao_raw // unit - fixed_out
        if d_in == d_out and d_in > 0 and d_in % len(serial) == 0 and d_in // len(serial) in SERIAL_652_SIZES:
            return d_in // len(serial)
    return None


def scan(client: ModbusTcpClient, address: str, overrides: Optional[dict] = None) -> NodeScan:
    warnings: list[str] = []
    notes: list[str] = []
    with client.lock:
        ids: list[int] = []
        for i, reg in enumerate(REG_MODULE_IDS):
            count = 65 if i == 0 else (64 if i < 3 else 63)
            words = client.read_holding_registers(reg, count)
            ids += words
            if 0 in words:
                break
        coupler_code = ids[0]
        codes = []
        for w in ids[1:]:
            if w == 0:
                break
            codes.append(w)

        def one(reg):  # configuration registers are read one word at a time
            return _try(lambda: client.read_holding_registers(reg, 1)[0])

        cnf = [one(r) for r in (REG_CNF_ANALOG_OUT, REG_CNF_ANALOG_IN,
                                REG_CNF_DIGITAL_OUT, REG_CNF_DIGITAL_IN)]
        cnf = None if None in cnf else cnf
        fw = [one(r) for r in (REG_FW_REVISION, REG_SERIES, REG_ITEM, REG_FW_MAJOR, REG_FW_MINOR)]
        fw = None if None in fw else fw
        wd = one(REG_WATCHDOG_TIME)
    status = read_coupler_status(client)

    coupler = {"code": coupler_code, "part": f"750-{coupler_code}", "series": None,
               "firmware": None, "watchdog_time": wd, "status": status}
    if fw:
        coupler["series"] = fw[1]
        coupler["firmware"] = f"{fw[3]}.{fw[4]} (rev {fw[0]})"
    if status and not status["ok"]:
        warnings.append(f"Coupler I/O LED blink code {status['blink']}: {status['title']}"
                        + (f" - {status['detail']}" if status["detail"] else ""))
    if coupler_code != 362:
        warnings.append(f"Coupler reports 750-{coupler_code}, expected 750-362")

    modules = [decode_module(i + 1, c, overrides) for i, c in enumerate(codes)]
    image = build_process_image(modules)
    unknown = [m for m in modules if m.kind == KIND_UNKNOWN]
    if unknown:
        warnings.append("Unknown module(s) " + ", ".join(f"#{m.position} {m.key}" for m in unknown)
                        + ": process-image addresses after them may be wrong. Define them in module_overrides.")
    if cnf:
        ao_raw, ai_raw, do_bits, di_bits = cnf
        if not (_image_matches(ai_raw, image["analog_in_words"])
                and _image_matches(ao_raw, image["analog_out_words"])):
            per = fit_652_size(modules, ai_raw, ao_raw, overrides)
            if per is not None:
                serial = [m for m in modules if m.code == 652]
                old = serial[0].in_words
                for m in serial:
                    m.in_words = m.out_words = per
                    m.description = f"Serial interface RS-232/RS-485 ({per * 2} byte PI, auto-detected)"
                image = build_process_image(modules)
                where = ", ".join(f"#{m.position}" for m in serial)
                ov = (overrides or {}).get("750-652") or (overrides or {}).get("652") or {}
                if "in_words" in ov or "out_words" in ov:
                    note = (f"750-652 {where}: the coupler's image size shows a {per * 2} byte process image, "
                            f"but module_overrides in the profile says {old * 2} bytes. Using {per * 2} bytes; "
                            f"change module_overrides to {{\"750-652\": {{in_words: {per}, out_words: {per}}}}} "
                            f"or remove it.")
                else:
                    note = (f"750-652 {where}: process image size auto-detected as {per * 2} bytes from the "
                            f"coupler's image size (catalog default {old * 2} bytes).")
                if per * 2 < 24:
                    note += " RS-485 fan reading needs the 24 or 48 byte setting (WAGO-I/O-CHECK)."
                notes.append(note)
        image["coupler_reported"] = {"analog_out": ao_raw, "analog_in": ai_raw,
                                     "digital_out_bits": do_bits, "digital_in_bits": di_bits}
        for name, raw, words in (("analog input", ai_raw, image["analog_in_words"]),
                                 ("analog output", ao_raw, image["analog_out_words"])):
            if not _image_matches(raw, words):
                warnings.append(f"Coupler reports {name} image size {raw} but the module list gives "
                                f"{words} words. Check module sizes (e.g. 750-652 PI size).")
        if do_bits != image["digital_out_bits"] or di_bits != image["digital_in_bits"]:
            warnings.append(f"Coupler digital sizes DI={di_bits}/DO={do_bits} bits differ from "
                            f"module list DI={image['digital_in_bits']}/DO={image['digital_out_bits']}")
    return NodeScan(address, coupler, modules, image, warnings, notes)


def read_coupler_status(client: ModbusTcpClient) -> Optional[dict]:
    """I/O LED blink code from registers 0x1020/0x1021, decoded. None if not readable."""
    from .coupler_errors import REG_LED_ERR_ARG, REG_LED_ERR_CODE, describe
    with client.lock:
        code = _try(lambda: client.read_holding_registers(REG_LED_ERR_CODE, 1)[0])
        arg = _try(lambda: client.read_holding_registers(REG_LED_ERR_ARG, 1)[0])
    if code is None:
        return None
    return describe(code, arg or 0)


REG_SOFTWARE_RESET = 0x2040     # write 0x55AA (or 0xAA55): software reset of the coupler
RESET_KEY = 0x55AA


def reboot_coupler(client: ModbusTcpClient) -> bool:
    """Restart the coupler. Returns True if it acknowledged the write, False if it dropped the
    connection first (it is restarting either way). Raises ModbusError if the node is not
    reachable or refuses the reset."""
    with client.lock:
        client.read_holding_registers(0x2030, 1)          # reachable? (else: plain offline error)
        try:
            client.write_single_register(REG_SOFTWARE_RESET, RESET_KEY)
            acked = True
        except ModbusExceptionResponse as e:
            raise ModbusError(f"coupler refused the software reset (register 0x2040): {e}") from e
        except (ModbusError, OSError):
            acked = False                                 # restarted before answering
        finally:
            client.close()                                # the old TCP connection is gone anyway
    return acked


def read_images(client: ModbusTcpClient, sc: NodeScan) -> tuple[list[int], list[int]]:
    img = sc.image
    with client.lock:
        inp = client.read_input_registers(0, img["total_in_words"]) if img["total_in_words"] else []
        out = (client.read_holding_registers(OUTPUT_READBACK_OFFSET, img["total_out_words"])
               if img["total_out_words"] else [])
    return inp, out


def _bit(words: list[int], base_word: int, index: int) -> bool:
    w = base_word + index // 16
    return bool(words[w] >> (index % 16) & 1) if w < len(words) else False


def decode_io(sc: NodeScan, inp: list[int], out: list[int]) -> list[dict]:
    img = sc.image
    result = []
    for m in sc.modules:
        entry = {"position": m.position, "key": m.key, "kind": m.kind, "unit": m.unit}
        if m.in_bits:
            entry["di"] = [_bit(inp, img["analog_in_words"], m.di_offset + i) for i in range(m.in_bits)]
        if m.out_bits:
            entry["do"] = [_bit(out, img["analog_out_words"], m.do_offset + i) for i in range(m.out_bits)]
        if m.in_words:
            raw = inp[m.in_word_offset:m.in_word_offset + m.in_words]
            if m.kind == KIND_AI:
                entry["ai"] = [{"raw": r, "eng": raw_to_eng(r, m.scaling), "diag": channel_diag(r, m.diag)}
                               for r in raw]
                entry["diag_supported"] = bool(m.diag)
            else:
                entry["in_words"] = raw
        if m.out_words:
            raw = out[m.out_word_offset:m.out_word_offset + m.out_words]
            if m.kind == KIND_AO:
                entry["ao"] = [{"raw": r, "eng": raw_to_eng(r, m.scaling)} for r in raw]
            else:
                entry["out_words"] = raw
        result.append(entry)
    return result


# ---- output helpers ------------------------------------------------------

def write_do(client: ModbusTcpClient, m: Module, channel: int, value: bool):
    if not m.out_bits or not (0 <= channel < m.out_bits):
        raise ValueError(f"module {m.position} has no digital output channel {channel + 1}")
    client.write_single_coil(m.do_offset + channel, value)


def read_do(client: ModbusTcpClient, sc: NodeScan, m: Module, channel: int) -> bool:
    w = sc.image["analog_out_words"] + (m.do_offset + channel) // 16
    v = client.read_holding_registers(OUTPUT_READBACK_OFFSET + w, 1)[0]
    return bool(v >> ((m.do_offset + channel) % 16) & 1)


def read_di(client: ModbusTcpClient, sc: NodeScan, m: Module, channel: int) -> bool:
    w = sc.image["analog_in_words"] + (m.di_offset + channel) // 16
    v = client.read_input_registers(w, 1)[0]
    return bool(v >> ((m.di_offset + channel) % 16) & 1)


def write_ao(client: ModbusTcpClient, m: Module, channel: int, raw: int):
    if m.kind != KIND_AO or not (0 <= channel < m.out_words):
        raise ValueError(f"module {m.position} has no analog output channel {channel + 1}")
    client.write_single_register(m.out_word_offset + channel, raw & 0xFFFF)


def read_ao(client: ModbusTcpClient, m: Module, channel: int) -> int:
    return client.read_holding_registers(OUTPUT_READBACK_OFFSET + m.out_word_offset + channel, 1)[0]


def read_ai(client: ModbusTcpClient, m: Module, channel: int) -> int:
    return client.read_input_registers(m.in_word_offset + channel, 1)[0]


def all_outputs_off(client: ModbusTcpClient, sc: NodeScan):
    """Digital outputs off and analog outputs to 0. Serial modules are not touched."""
    with client.lock:
        do_bits = sc.image["digital_out_bits"]
        if do_bits:
            client.write_multiple_coils(0, [False] * do_bits)
        for m in sc.modules:
            if m.kind == KIND_AO:
                client.write_multiple_registers(m.out_word_offset, [0] * m.out_words)
