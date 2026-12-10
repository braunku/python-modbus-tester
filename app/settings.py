"""Site settings: name, logo and display part numbers for digital modules."""
from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Optional

from .profile import DATA_DIR

SETTINGS_PATH = DATA_DIR / "settings.json"
LOGO_TYPES = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "svg": "image/svg+xml",
              "webp": "image/webp"}
MAX_LOGO_BYTES = 2 * 1024 * 1024

DEFAULTS = {
    "site_name": "",
    "logo": None,   # file name inside DATA_DIR
    "sim_layout": None,   # module keys of the simulated node; None = built-in default
    "group_master_volts": None,   # last master fan speed sent from the Group page (0-10 V)
    # Group page: on/off, how often fan speeds are read, and 0-10 V <-> rpm scaling of the
    # master command (rpm_at_10v None = the master speed is entered in volts)
    # fan_ids: Modbus IDs of the three fans on every node, read one after another.
    # tol_ok_pct / tol_warn_pct: |actual - setpoint| in % of the fan's max. speed for green / yellow.
    "group": {"enabled": True, "refresh_s": 10, "rpm_at_0v": 0, "rpm_at_10v": None,
              "fan_ids": [11, 12, 13], "tol_ok_pct": 5, "tol_warn_pct": 15,
              "fan_hold_s": 300,   # keep showing the last good fan reading this long when reads fail
              "fan_delay_s": 3},   # pause between the three fan reads on one node
    # Digital modules only report "n inputs / n outputs" - which part number to show for them.
    "digital_parts": {
        "DI2": "750-400", "DI4": "750-402", "DI8": "750-430", "DI16": "750-1405",
        "DO2": "750-501", "DO4": "750-504", "DO8": "750-530", "DO16": "750-1504",
    },
}


def load() -> dict:
    s = json.loads(json.dumps(DEFAULTS))
    if SETTINGS_PATH.exists():
        try:
            stored = json.loads(SETTINGS_PATH.read_text())
            s.update({k: v for k, v in stored.items() if k in DEFAULTS and k != "group"})
            if isinstance(stored.get("group"), dict):
                s["group"].update({k: v for k, v in stored["group"].items() if k in DEFAULTS["group"]})
        except (ValueError, OSError):
            pass
    return s


def save(values: dict) -> dict:
    s = load()
    if "site_name" in values:
        s["site_name"] = str(values["site_name"] or "")[:80]
    if "digital_parts" in values and isinstance(values["digital_parts"], dict):
        s["digital_parts"] = {str(k)[:10]: str(v)[:20] for k, v in values["digital_parts"].items() if str(v).strip()}
    if "group" in values and isinstance(values["group"], dict):
        s["group"] = clean_group({**s["group"], **values["group"]})
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(s, indent=2))
    return s


def clean_group(g: dict) -> dict:
    """Validate the Group page settings. Raises ValueError with a readable message."""
    try:
        refresh = float(10 if g.get("refresh_s") in (None, "") else g["refresh_s"])
        r0 = float(0 if g.get("rpm_at_0v") in (None, "") else g["rpm_at_0v"])
        r10 = g.get("rpm_at_10v")
        r10 = None if r10 in (None, "") else float(r10)
    except (TypeError, ValueError):
        raise ValueError("Group settings: refresh and rpm values must be numbers")
    if not 1 <= refresh <= 60:
        raise ValueError("Group settings: refresh rate must be 1 … 60 s")
    # rpm may rise or fall with the voltage (e.g. 0 V = 1325 rpm, 10 V = 0 rpm), but not be flat
    if r0 < 0 or (r10 is not None and (r10 < 0 or r10 == r0)):
        raise ValueError("Group settings: rpm at 0 V and at 10 V must differ and not be negative")
    if r10 is None and r0:
        # a half-filled scale would be ignored silently and every fan would grade against volts × max
        raise ValueError("Group settings: enter the rpm at 10 V as well (e.g. 0 for 0 V = 1325 rpm, 10 V = 0 rpm)")
    ids = g.get("fan_ids", DEFAULTS["group"]["fan_ids"])
    try:
        ids = [int(i) for i in ids]
    except (TypeError, ValueError):
        raise ValueError("Group settings: fan IDs must be whole numbers")
    if len(ids) != 3 or not all(1 <= i <= 247 for i in ids) or len(set(ids)) != 3:
        raise ValueError("Group settings: enter three different fan IDs, 1 … 247")
    try:
        ok = float(g.get("tol_ok_pct", 5))
        warn = float(g.get("tol_warn_pct", 15))
    except (TypeError, ValueError):
        raise ValueError("Group settings: tolerances must be numbers")
    if not 0 < ok < warn <= 100:
        raise ValueError("Group settings: tolerances must be 0 < green < yellow ≤ 100 %")
    try:
        hold = float(g.get("fan_hold_s", 300))
        delay = float(g.get("fan_delay_s", 3))
    except (TypeError, ValueError):
        raise ValueError("Group settings: keep-last-reading time must be a number")
    if not 0 <= hold <= 3600:
        raise ValueError("Group settings: keep the last fan reading 0 … 3600 s")
    if not 0 <= delay <= 30:
        raise ValueError("Group settings: delay between fans 0 … 30 s")
    return {"enabled": bool(g.get("enabled", True)), "refresh_s": refresh,
            "rpm_at_0v": r0, "rpm_at_10v": r10, "fan_ids": ids, "tol_ok_pct": ok, "tol_warn_pct": warn,
            "fan_hold_s": hold, "fan_delay_s": delay}


def set_group_master(volts: float) -> dict:
    s = load()
    s["group_master_volts"] = round(float(volts), 3)
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(s, indent=2))
    return s


def set_sim_layout(keys: Optional[list]) -> dict:
    s = load()
    s["sim_layout"] = list(keys) if keys else None
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    SETTINGS_PATH.write_text(json.dumps(s, indent=2))
    return s


def logo_path() -> Optional[Path]:
    name = load().get("logo")
    if name:
        p = DATA_DIR / name
        if p.exists():
            return p
    return None


def set_logo(filename: str, data_b64: str) -> dict:
    ext = filename.rsplit(".", 1)[-1].lower() if "." in filename else ""
    if ext not in LOGO_TYPES:
        raise ValueError("Logo must be PNG, JPG, SVG or WebP")
    data = base64.b64decode(data_b64.split(",", 1)[-1])
    if len(data) > MAX_LOGO_BYTES:
        raise ValueError("Logo is larger than 2 MB")
    remove_logo()
    name = f"logo.{'jpg' if ext == 'jpeg' else ext}"
    (DATA_DIR / name).write_bytes(data)
    s = load()
    s["logo"] = name
    SETTINGS_PATH.write_text(json.dumps(s, indent=2))
    return s


def remove_logo():
    s = load()
    if s.get("logo"):
        (DATA_DIR / s["logo"]).unlink(missing_ok=True)
        s["logo"] = None
        SETTINGS_PATH.write_text(json.dumps(s, indent=2))
