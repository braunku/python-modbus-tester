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
            s.update({k: v for k, v in stored.items() if k in DEFAULTS})
        except (ValueError, OSError):
            pass
    return s


def save(values: dict) -> dict:
    s = load()
    if "site_name" in values:
        s["site_name"] = str(values["site_name"] or "")[:80]
    if "digital_parts" in values and isinstance(values["digital_parts"], dict):
        s["digital_parts"] = {str(k)[:10]: str(v)[:20] for k, v in values["digital_parts"].items() if str(v).strip()}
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
