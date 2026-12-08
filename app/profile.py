"""Node test profile: what a correctly built node looks like and how to test it."""
from __future__ import annotations

import os
import shutil
from pathlib import Path
from typing import Literal, Optional, Union

import yaml
from pydantic import BaseModel, Field

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
PROFILE_PATH = DATA_DIR / "profile.yaml"
DEFAULT_PROFILE = Path(__file__).resolve().parent.parent / "config" / "default_profile.yaml"


class Point(BaseModel):
    module: int          # K-bus position, 1 = first module after the coupler
    channel: int         # 1-based channel


class AnalogSignal(BaseModel):
    name: str
    module: int
    channel: int
    # Engineering conversion: eng = raw * scale + offset
    scale: float = 1.0
    offset: float = 0.0
    signed: bool = False
    unit: str = ""
    min: Optional[float] = None     # expected range in engineering units
    max: Optional[float] = None


class DigitalSignal(BaseModel):
    name: str
    module: int
    channel: int
    expected: Optional[bool] = None   # expected state at rest (None = just record)


class DoTest(BaseModel):
    enabled: bool = True
    channels: Literal["all", "listed"] = "all"
    listed: list[Point] = []
    names: dict[str, str] = {}       # "module.channel" -> name
    on_time_s: float = 0.5
    # DO -> DI loopbacks (feedback contacts) to verify wiring
    feedback: list[dict] = []        # [{do: {module, channel}, di: {module, channel}, invert: false}]


class AoTest(BaseModel):
    enabled: bool = True
    test_points_raw: list[int] = [0, 16383, 32767]
    settle_s: float = 1.0
    names: dict[str, str] = {}
    # AO -> AI loopbacks: [{ao: {module, channel}, ai: {module, channel}, tolerance_raw: 800}]
    feedback: list[dict] = []


class FanDevice(BaseModel):
    name: str
    slave_id: int
    ao: Optional[Point] = None            # analog output that commands this fan's speed
    model: Optional[str] = None           # overrides fans.model for this fan


class FanTest(BaseModel):
    enabled: bool = True
    serial_module: int = 1                 # which 750-652 in the node (1 = first one)
    byte_order: Literal["low_first", "high_first"] = "low_first"
    model: str = "ebmpapst"                # key in fan_models.yaml / profile fan_models
    devices: list[FanDevice] = Field(default_factory=lambda: [
        FanDevice(name="Fan 1", slave_id=1), FanDevice(name="Fan 2", slave_id=2),
        FanDevice(name="Fan 3", slave_id=3)])
    rtu_timeout_s: float = 1.0
    # Speed command via analog output: raw value written for 0 % and 100 %
    ao_raw_0: int = 0
    ao_raw_100: int = 32767
    max_rpm: Union[float, Literal["auto"]] = "auto"   # rpm at 100 %; auto = read from the fan
    speeds_pct: list[float] = [30, 60, 100]
    stagger: bool = False                  # run fans at different speeds simultaneously
    settle_s: float = 15
    tolerance_pct: float = 10              # % of max rpm


Value = Union[bool, int, float, str]


class CaseAction(BaseModel):
    point: str                        # "DO 3.1", "AO 7.2", "fan:Fan 1", "fan:all", or a signal name
    value: Value                      # on/off, 5V, 12mA, 50%, 1500rpm, raw number


class CaseExpect(BaseModel):
    point: str                        # "DI 2.1", "AI 4.1", "fan:all", "PT1 supply water", ...
    eq: Optional[Value] = None        # equals (digital) / approximately equals (analog, with tol)
    tol: Optional[Value] = None       # tolerance for eq (same unit; default: fans.tolerance_pct for fans)
    lt: Optional[Value] = None
    le: Optional[Value] = None
    gt: Optional[Value] = None
    ge: Optional[Value] = None
    between: Optional[list[Value]] = None
    when: Literal["end", "always"] = "end"   # check at the end of the hold, or every sample after settle_s


class TestCase(BaseModel):
    name: str
    set: list[CaseAction] = []
    hold_s: float = 5.0
    settle_s: float = 0.0             # samples before this are not checked by when: always
    expect: list[CaseExpect] = []
    record: list[str] = []            # extra points to record in the fingerprint


class TestCases(BaseModel):
    enabled: bool = True
    burn_in_cycles: int = Field(1, ge=1, le=10000)   # repeat the whole case list this many times
    pause_between_cycles_s: float = 0.0
    sample_interval_s: float = Field(0.5, ge=0.1)
    record: list[str] = []            # points recorded in every case
    stop_on_failure: bool = False     # stop the burn-in at the first failed case
    cases: list[TestCase] = []


class Profile(BaseModel):
    name: str = "Cooling node"
    expected_layout: list[str] = []        # e.g. ["DI8", "DO8", "750-461", ...]
    module_overrides: dict[str, dict] = {}
    steps: list[str] = ["layout", "inputs", "digital_outputs", "analog_outputs", "fans", "test_cases"]
    analog_signals: list[AnalogSignal] = []
    digital_signals: list[DigitalSignal] = []
    digital_outputs: DoTest = DoTest()
    analog_outputs: AoTest = AoTest()
    fans: FanTest = FanTest()
    fan_models: dict[str, dict] = {}       # extra / overriding fan model definitions
    test_cases: TestCases = TestCases()
    parallel_nodes: int = 10
    modbus_timeout_s: float = 2.0


def ensure_profile():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if not PROFILE_PATH.exists():
        shutil.copy(DEFAULT_PROFILE, PROFILE_PATH)


def load_profile_text() -> str:
    ensure_profile()
    return PROFILE_PATH.read_text()


def parse_profile(text: str) -> Profile:
    data = yaml.safe_load(text) or {}
    return Profile.model_validate(data)


def load_profile() -> Profile:
    return parse_profile(load_profile_text())


def save_profile_text(text: str) -> Profile:
    p = parse_profile(text)   # validate before writing
    ensure_profile()
    PROFILE_PATH.write_text(text)
    return p


def set_expected_layout(layout: list[str]) -> Profile:
    """Write the learned layout into the profile, keeping comments elsewhere."""
    text = load_profile_text()
    lines = text.splitlines()
    out, skipping = [], False
    new_block = ["expected_layout:"] + [f"  - \"{k}\"" for k in layout]
    replaced = False
    for line in lines:
        if line.startswith("expected_layout:"):
            out += new_block
            skipping, replaced = True, True
            continue
        if skipping:
            if line.startswith((" ", "-")) or not line.strip():
                if not line.strip():
                    out.append(line)
                    skipping = False
                continue
            skipping = False
        out.append(line)
    if not replaced:
        out = new_block + [""] + out
    return save_profile_text("\n".join(out) + "\n")
