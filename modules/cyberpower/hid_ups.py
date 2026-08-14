"""Live CyberPower USB HID snapshot (Windows). PowerPanel SQLite does not store load/watts."""

from __future__ import annotations

import ctypes
import sys
from ctypes import wintypes
from typing import Any

CYBERPOWER_VID = 0x0764
HIDP_STATUS_SUCCESS = 0x00110000
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 1
FILE_SHARE_WRITE = 2
OPEN_EXISTING = 3
DIGCF_PRESENT = 0x02
DIGCF_DEVICEINTERFACE = 0x10
INVALID_HANDLE_VALUE = ctypes.c_void_p(-1).value

# USB HID Battery System buttons observed on CP1500AVRLCD3.
BTN_AC_PRESENT = 0xD0
BTN_CHARGING = 0x44
BTN_DISCHARGING = 0x45
BTN_FULLY_CHARGED = 0x46
BTN_NEED_REPLACEMENT = 0x4B

POWER_SOURCE = {1: "AC Utility Power", 2: "Battery Power"}
INPUT_CONDITION = {4: "Normal"}
OUTPUT_CONDITION = {3: "Normal"}
BATTERY_STATUS = {1: "Fully Charged", 2: "Charging", 3: "Discharging"}
HARDWARE_STATUS = {3: "Normal"}

USAGE_KEYS = {
    (0x84, 0x30): "voltage",
    (0x84, 0x33): "apparent_power",
    (0x84, 0x34): "power",
    (0x84, 0x35): "percent_load",
    (0x84, 0x40): "config_voltage",
    (0x84, 0x43): "config_apparent_power",
    (0x84, 0x44): "config_power",
    (0x85, 0x2C): "capacity_mode",
    (0x85, 0x66): "remaining_capacity",
    (0x85, 0x68): "runtime_to_empty",
    (0x85, 0x89): "input_condition",
    (0x85, 0x8B): "battery_status",
    (0x85, 0x8F): "output_condition",
    (0x84, 0xFE): "power_source",
    (0x84, 0xFD): "hardware_status",
}


def _is_invalid(handle: object) -> bool:
    if handle is None:
        return True
    value = handle.value if isinstance(handle, ctypes.c_void_p) else int(handle)
    return value in (0, -1, 0xFFFFFFFF, INVALID_HANDLE_VALUE)


def read_live() -> dict[str, Any] | None:
    if sys.platform != "win32":
        return None
    try:
        return _read_windows()
    except Exception:  # noqa: BLE001
        return None


def _read_windows() -> dict[str, Any] | None:
    hid = ctypes.WinDLL("hid", use_last_error=True)
    setupapi = ctypes.WinDLL("setupapi", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)

    class GUID(ctypes.Structure):
        _fields_ = [
            ("Data1", wintypes.DWORD),
            ("Data2", wintypes.WORD),
            ("Data3", wintypes.WORD),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    class SP_DEVICE_INTERFACE_DATA(ctypes.Structure):
        _fields_ = [
            ("cbSize", wintypes.DWORD),
            ("InterfaceClassGuid", GUID),
            ("Flags", wintypes.DWORD),
            ("Reserved", ctypes.c_size_t),
        ]

    class SP_DEVICE_INTERFACE_DETAIL_DATA_A(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.DWORD), ("DevicePath", ctypes.c_char * 1024)]

    class HIDD_ATTRIBUTES(ctypes.Structure):
        _fields_ = [
            ("Size", wintypes.ULONG),
            ("VendorID", wintypes.USHORT),
            ("ProductID", wintypes.USHORT),
            ("VersionNumber", wintypes.USHORT),
        ]

    class HIDP_CAPS(ctypes.Structure):
        _fields_ = [
            ("Usage", wintypes.USHORT),
            ("UsagePage", wintypes.USHORT),
            ("InputReportByteLength", wintypes.USHORT),
            ("OutputReportByteLength", wintypes.USHORT),
            ("FeatureReportByteLength", wintypes.USHORT),
            ("Reserved", wintypes.USHORT * 17),
            ("NumberLinkCollectionNodes", wintypes.USHORT),
            ("NumberInputButtonCaps", wintypes.USHORT),
            ("NumberInputValueCaps", wintypes.USHORT),
            ("NumberInputDataIndices", wintypes.USHORT),
            ("NumberOutputButtonCaps", wintypes.USHORT),
            ("NumberOutputValueCaps", wintypes.USHORT),
            ("NumberOutputDataIndices", wintypes.USHORT),
            ("NumberFeatureButtonCaps", wintypes.USHORT),
            ("NumberFeatureValueCaps", wintypes.USHORT),
            ("NumberFeatureDataIndices", wintypes.USHORT),
        ]

    HDEVINFO = ctypes.c_void_p
    hid.HidD_GetHidGuid.argtypes = [ctypes.POINTER(GUID)]
    hid.HidD_GetAttributes.argtypes = [wintypes.HANDLE, ctypes.POINTER(HIDD_ATTRIBUTES)]
    hid.HidD_GetAttributes.restype = wintypes.BOOLEAN
    hid.HidD_GetPreparsedData.argtypes = [wintypes.HANDLE, ctypes.POINTER(ctypes.c_void_p)]
    hid.HidD_GetPreparsedData.restype = wintypes.BOOLEAN
    hid.HidD_FreePreparsedData.argtypes = [ctypes.c_void_p]
    hid.HidD_GetFeature.argtypes = [wintypes.HANDLE, ctypes.c_void_p, wintypes.ULONG]
    hid.HidD_GetFeature.restype = wintypes.BOOLEAN
    hid.HidP_GetCaps.argtypes = [ctypes.c_void_p, ctypes.POINTER(HIDP_CAPS)]
    hid.HidP_GetCaps.restype = ctypes.c_long
    hid.HidP_GetUsageValue.argtypes = [
        ctypes.c_int,
        wintypes.USHORT,
        wintypes.USHORT,
        wintypes.USHORT,
        ctypes.POINTER(wintypes.ULONG),
        ctypes.c_void_p,
        ctypes.c_char_p,
        wintypes.ULONG,
    ]
    hid.HidP_GetUsageValue.restype = ctypes.c_long
    hid.HidP_GetUsages.argtypes = [
        ctypes.c_int,
        wintypes.USHORT,
        wintypes.USHORT,
        ctypes.POINTER(wintypes.USHORT),
        ctypes.POINTER(wintypes.ULONG),
        ctypes.c_void_p,
        ctypes.c_char_p,
        wintypes.ULONG,
    ]
    hid.HidP_GetUsages.restype = ctypes.c_long

    setupapi.SetupDiGetClassDevsA.restype = HDEVINFO
    setupapi.SetupDiGetClassDevsA.argtypes = [ctypes.POINTER(GUID), wintypes.LPCSTR, wintypes.HWND, wintypes.DWORD]
    setupapi.SetupDiEnumDeviceInterfaces.restype = wintypes.BOOL
    setupapi.SetupDiEnumDeviceInterfaces.argtypes = [
        HDEVINFO,
        ctypes.c_void_p,
        ctypes.POINTER(GUID),
        wintypes.DWORD,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
    ]
    setupapi.SetupDiGetDeviceInterfaceDetailA.restype = wintypes.BOOL
    setupapi.SetupDiGetDeviceInterfaceDetailA.argtypes = [
        HDEVINFO,
        ctypes.POINTER(SP_DEVICE_INTERFACE_DATA),
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.POINTER(wintypes.DWORD),
        ctypes.c_void_p,
    ]
    setupapi.SetupDiDestroyDeviceInfoList.argtypes = [HDEVINFO]
    kernel32.CreateFileA.restype = wintypes.HANDLE
    kernel32.CreateFileA.argtypes = [
        wintypes.LPCSTR,
        wintypes.DWORD,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
        wintypes.DWORD,
        wintypes.HANDLE,
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]

    guid = GUID()
    hid.HidD_GetHidGuid(ctypes.byref(guid))
    devs = setupapi.SetupDiGetClassDevsA(ctypes.byref(guid), None, None, DIGCF_PRESENT | DIGCF_DEVICEINTERFACE)
    if _is_invalid(devs):
        return None
    try:
        index = 0
        while True:
            iface = SP_DEVICE_INTERFACE_DATA()
            iface.cbSize = ctypes.sizeof(SP_DEVICE_INTERFACE_DATA)
            if not setupapi.SetupDiEnumDeviceInterfaces(devs, None, ctypes.byref(guid), index, ctypes.byref(iface)):
                break
            index += 1
            needed = wintypes.DWORD()
            setupapi.SetupDiGetDeviceInterfaceDetailA(devs, ctypes.byref(iface), None, 0, ctypes.byref(needed), None)
            detail = SP_DEVICE_INTERFACE_DETAIL_DATA_A()
            detail.cbSize = 8 if ctypes.sizeof(ctypes.c_void_p) == 8 else 5
            if not setupapi.SetupDiGetDeviceInterfaceDetailA(
                devs, ctypes.byref(iface), ctypes.byref(detail), ctypes.sizeof(detail), None, None
            ):
                continue
            handle = kernel32.CreateFileA(
                detail.DevicePath,
                GENERIC_READ | GENERIC_WRITE,
                FILE_SHARE_READ | FILE_SHARE_WRITE,
                None,
                OPEN_EXISTING,
                0,
                None,
            )
            if _is_invalid(handle):
                handle = kernel32.CreateFileA(
                    detail.DevicePath,
                    GENERIC_READ,
                    FILE_SHARE_READ | FILE_SHARE_WRITE,
                    None,
                    OPEN_EXISTING,
                    0,
                    None,
                )
            if _is_invalid(handle):
                continue
            try:
                attrs = HIDD_ATTRIBUTES()
                attrs.Size = ctypes.sizeof(HIDD_ATTRIBUTES)
                if not hid.HidD_GetAttributes(handle, ctypes.byref(attrs)):
                    continue
                if attrs.VendorID != CYBERPOWER_VID:
                    continue
                prep = ctypes.c_void_p()
                if not hid.HidD_GetPreparsedData(handle, ctypes.byref(prep)):
                    continue
                try:
                    caps = HIDP_CAPS()
                    if hid.HidP_GetCaps(prep, ctypes.byref(caps)) != HIDP_STATUS_SUCCESS:
                        continue
                    snap = _parse_features(hid, handle, prep, caps.FeatureReportByteLength)
                    if snap:
                        snap["product_id"] = int(attrs.ProductID)
                        return snap
                finally:
                    hid.HidD_FreePreparsedData(prep)
            finally:
                kernel32.CloseHandle(handle)
    finally:
        setupapi.SetupDiDestroyDeviceInfoList(devs)
    return None


def _parse_features(hid: Any, handle: Any, prep: Any, feat_len: int) -> dict[str, Any] | None:
    if not feat_len:
        return None
    by_report: dict[int, dict[str, int]] = {}
    buttons: set[int] = set()
    for rid in range(1, 32):
        buf = (ctypes.c_ubyte * feat_len)()
        buf[0] = rid
        if not hid.HidD_GetFeature(handle, buf, feat_len):
            continue
        raw = bytes(buf)
        report = ctypes.create_string_buffer(raw)
        parsed: dict[str, int] = {}
        for (page, usage), key in USAGE_KEYS.items():
            val = wintypes.ULONG()
            st = hid.HidP_GetUsageValue(2, page, 0, usage, ctypes.byref(val), prep, report, feat_len)
            if st == HIDP_STATUS_SUCCESS:
                parsed[key] = int(val.value)
        by_report[rid] = parsed
        for page in (0x84, 0x85):
            usages = (wintypes.USHORT * 64)()
            ulen = wintypes.ULONG(64)
            st = hid.HidP_GetUsages(2, page, 0, usages, ctypes.byref(ulen), prep, report, feat_len)
            if st == HIDP_STATUS_SUCCESS:
                buttons.update(int(usages[i]) for i in range(ulen.value))
    if not by_report:
        return None

    def from_rid(rid: int, key: str) -> int | None:
        return by_report.get(rid, {}).get(key)

    def first(key: str) -> int | None:
        for parsed in by_report.values():
            if key in parsed:
                return parsed[key]
        return None

    pack_raw = from_rid(10, "voltage")
    battery_voltage = None
    if pack_raw is not None:
        battery_voltage = round(pack_raw / 10.0, 1) if pack_raw >= 200 else float(pack_raw)

    runtime = first("runtime_to_empty")
    load = first("percent_load")
    watts = first("power")
    return {
        "ac_present": BTN_AC_PRESENT in buttons,
        "charging": BTN_CHARGING in buttons,
        "discharging": BTN_DISCHARGING in buttons,
        "fully_charged": BTN_FULLY_CHARGED in buttons,
        "need_replacement": BTN_NEED_REPLACEMENT in buttons,
        "capacity_percent": first("remaining_capacity"),
        "runtime_seconds": runtime,
        "runtime_minutes": round(runtime / 60.0, 1) if runtime is not None else None,
        "load_percent": load,
        "watts": watts,
        "apparent_power": first("apparent_power"),
        "output_voltage": from_rid(15, "voltage") or from_rid(18, "voltage"),
        "input_voltage": from_rid(18, "voltage") or from_rid(15, "voltage"),
        "battery_voltage": battery_voltage,
        "rated_watts": first("config_power"),
        "rated_va": first("config_apparent_power"),
        "power_source_code": from_rid(1, "power_source"),
        "input_condition_code": from_rid(3, "input_condition"),
        "output_condition_code": from_rid(4, "output_condition"),
        "battery_status_code": from_rid(5, "battery_status"),
        "hardware_status_code": from_rid(13, "hardware_status"),
        "buttons": sorted(buttons),
    }


def label(mapping: dict[int, str], code: int | None, fallback: str | None = None) -> str | None:
    if code is None:
        return fallback
    return mapping.get(int(code), fallback or f"code {int(code)}")
