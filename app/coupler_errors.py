"""I/O LED blink codes of the WAGO 750-3xx Modbus TCP couplers.

The coupler shows a fault on the I/O LED as: fast flashing (about 10 Hz) to
announce the fault, pause, <error code> flashes at 1 Hz, pause, <argument>
flashes at 1 Hz, repeated. The same values can be read from
register 0x1020 (LedErrCode) and 0x1021 (LedErrArg); 0 = no error.

Codes 1-6: text from the WAGO 750-341 manual (same coupler family as the
750-362). Codes 7 and 9 are from WAGO 4th-generation coupler manuals and
are not confirmed for the 750-362.
"""
from __future__ import annotations

REG_LED_ERR_CODE = 0x1020
REG_LED_ERR_ARG = 0x1021

CODES = {
    1: "Hardware and configuration fault",
    2: "Not used",
    3: "Internal bus (K-bus) protocol fault",
    4: "Internal bus (K-bus) physical fault",
    5: "Internal bus (K-bus) initialization fault",
    6: "Fieldbus specific error",
    7: "I/O module not supported",
    8: "Not used",
    9: "CPU trap error",
}

ARGS = {
    1: {1: "Overflow of the internal buffer memory for the inline code",
        2: "I/O module(s) with unsupported data type",
        3: "Checksum error of the parameter data",
        4: "Acknowledge fault when writing data to the EEPROM",
        5: "Fault when reading data from the EEPROM",
        6: "Changed I/O module configuration found after AUTORESET",
        7: "Firmware does not run on this hardware",
        8: "Timeout when writing data to the EEPROM",
        9: "Bus coupler initialization fault",
        10: "RTC power fail",
        11: "Fault reading the time from the RTC",
        12: "Fault writing the time to the RTC",
        13: "Clock interrupt error",
        14: "Maximum number of gateway or mailbox I/O modules exceeded"},
    6: {1: "Invalid MAC ID",
        2: "Ethernet hardware initialization error",
        3: "TCP/IP initialization error",
        4: "Network configuration error (no IP address)",
        5: "Application protocol initialization error",
        6: "Process image is too large",
        7: "Duplicate IP address in the network",
        8: "Error when building the process image"},
    9: {1: "Illegal opcode", 2: "Stack overflow", 3: "Stack underflow", 4: "NMI"},
}

ACTIONS = {
    1: "Cycle power on the node. If it persists, check the module configuration or replace the coupler.",
    3: "Check every module is seated and the end module 750-600 is fitted; replace faulty modules.",
    4: "Check the module after the reported position (and the one before it); re-seat or replace it.",
    5: "Replace the module at the reported position.",
    6: "Check the IP configuration (DIP switch / BootP / DHCP) and look for duplicate IP addresses.",
    7: "Remove or replace the unsupported module at the reported position.",
    9: "Cycle power on the node; replace the coupler if it repeats.",
}


def describe(code: int, arg: int) -> dict:
    """Plain-language description of an I/O LED blink code."""
    if not code:
        return {"code": 0, "arg": 0, "ok": True, "title": "No error", "detail": "", "action": "",
                "blink": "steady green"}
    title = CODES.get(code, f"Unknown error code {code}")
    if code in (4, 5, 7) and arg:
        detail = {4: f"Internal bus interrupted after I/O module {arg}",
                  5: f"Register communication error during K-bus initialization at I/O module {arg}",
                  7: f"I/O module at position {arg} is not supported"}[code]
    elif code == 4:
        detail = "Error in K-bus data communication or K-bus interrupted at the coupler"
    elif code == 3:
        detail = "K-bus communication malfunction; the faulty module cannot be located"
    else:
        detail = ARGS.get(code, {}).get(arg, f"argument {arg}" if arg else "")
    note = " (position counts only modules with process data; supply modules are not counted)" \
        if code in (4, 5, 7) and arg else ""
    return {"code": code, "arg": arg, "ok": False, "title": title, "detail": detail + note,
            "action": ACTIONS.get(code, ""), "blink": f"{code} – {arg}" if arg else f"{code}"}
