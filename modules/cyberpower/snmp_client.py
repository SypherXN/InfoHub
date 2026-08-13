#!/usr/bin/env python3
"""Minimal SNMPv1/v2c GET helpers (stdlib only) for CyberPower RMCARD polling."""

from __future__ import annotations

import socket
from typing import Any


class SNMPError(RuntimeError):
    pass


def _encode_length(n: int) -> bytes:
    if n < 0x80:
        return bytes([n])
    if n < 0x100:
        return bytes([0x81, n])
    if n < 0x10000:
        return bytes([0x82, (n >> 8) & 0xFF, n & 0xFF])
    raise SNMPError(f"length too large: {n}")


def _encode_oid(oid: str) -> bytes:
    parts = [int(p) for p in oid.lstrip(".").split(".") if p != ""]
    if len(parts) < 2:
        raise SNMPError(f"invalid oid: {oid}")
    body = bytes([40 * parts[0] + parts[1]])
    for part in parts[2:]:
        if part < 0:
            raise SNMPError(f"invalid oid component: {part}")
        stack: list[int] = []
        v = part
        stack.append(v & 0x7F)
        v >>= 7
        while v:
            stack.append(0x80 | (v & 0x7F))
            v >>= 7
        body += bytes(reversed(stack))
    return bytes([0x06]) + _encode_length(len(body)) + body


def _encode_octet_string(s: bytes | str) -> bytes:
    raw = s.encode("utf-8") if isinstance(s, str) else s
    return bytes([0x04]) + _encode_length(len(raw)) + raw


def _encode_integer(n: int) -> bytes:
    if n == 0:
        raw = b"\x00"
    else:
        neg = n < 0
        v = -n if neg else n
        raw = b""
        while v:
            raw = bytes([v & 0xFF]) + raw
            v >>= 8
        if neg:
            # two's complement simplification for small negatives not needed for SNMP version/request-id
            raise SNMPError("negative integers unsupported")
        if raw[0] & 0x80:
            raw = b"\x00" + raw
    return bytes([0x02]) + _encode_length(len(raw)) + raw


def _encode_null() -> bytes:
    return b"\x05\x00"


def _encode_sequence(items: bytes, tag: int = 0x30) -> bytes:
    return bytes([tag]) + _encode_length(len(items)) + items


def _decode_length(data: bytes, i: int) -> tuple[int, int]:
    if i >= len(data):
        raise SNMPError("truncated length")
    first = data[i]
    i += 1
    if first < 0x80:
        return first, i
    n = first & 0x7F
    if i + n > len(data):
        raise SNMPError("truncated length bytes")
    value = 0
    for _ in range(n):
        value = (value << 8) | data[i]
        i += 1
    return value, i


def _decode_tlv(data: bytes, i: int) -> tuple[int, bytes, int]:
    if i >= len(data):
        raise SNMPError("truncated TLV")
    tag = data[i]
    i += 1
    length, i = _decode_length(data, i)
    if i + length > len(data):
        raise SNMPError("truncated value")
    return tag, data[i : i + length], i + length


def _decode_integer(raw: bytes) -> int:
    if not raw:
        return 0
    value = 0
    for b in raw:
        value = (value << 8) | b
    if raw[0] & 0x80:
        # signed
        bit_len = len(raw) * 8
        value -= 1 << bit_len
    return value


def _decode_oid(raw: bytes) -> str:
    if not raw:
        return ""
    first = raw[0]
    parts = [first // 40, first % 40]
    i = 1
    while i < len(raw):
        value = 0
        while True:
            b = raw[i]
            i += 1
            value = (value << 7) | (b & 0x7F)
            if not (b & 0x80):
                break
            if i >= len(raw):
                raise SNMPError("truncated oid")
        parts.append(value)
    return "." + ".".join(str(p) for p in parts)


def _decode_value(tag: int, raw: bytes) -> Any:
    if tag == 0x02:  # INTEGER
        return _decode_integer(raw)
    if tag == 0x04:  # OCTET STRING
        try:
            return raw.decode("utf-8")
        except UnicodeDecodeError:
            return raw.hex()
    if tag == 0x05:  # NULL
        return None
    if tag == 0x06:  # OBJECT IDENTIFIER
        return _decode_oid(raw)
    if tag == 0x40:  # IpAddress
        if len(raw) == 4:
            return ".".join(str(b) for b in raw)
        return raw.hex()
    if tag in (0x41, 0x42, 0x43, 0x46):  # Counter32, Gauge32, TimeTicks, Counter64-ish
        # Counter64 is 0x46 in some encodings; treat unsigned
        value = 0
        for b in raw:
            value = (value << 8) | b
        return value
    if tag == 0x44:  # Opaque
        return raw.hex()
    return {"tag": tag, "hex": raw.hex()}


def snmp_get(
    host: str,
    community: str,
    oid: str,
    *,
    port: int = 161,
    timeout: float = 3.0,
    version: int = 1,
) -> Any:
    """SNMPv1/v2c GET. version=0 -> SNMPv1, version=1 -> SNMPv2c."""
    if version not in (0, 1):
        raise SNMPError("only SNMPv1 (0) and SNMPv2c (1) supported")

    varbind = _encode_sequence(_encode_oid(oid) + _encode_null())
    varbind_list = _encode_sequence(varbind)
    pdu_body = _encode_integer(0x1234) + _encode_integer(0) + _encode_integer(0) + varbind_list
    # GetRequest PDU: v1=0xA0, v2c=0xA0 also for GET
    pdu = _encode_sequence(pdu_body, tag=0xA0)
    message = _encode_sequence(_encode_integer(version) + _encode_octet_string(community) + pdu)

    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(timeout)
    try:
        sock.sendto(message, (host, port))
        data, _ = sock.recvfrom(65535)
    except TimeoutError as e:
        raise SNMPError(f"timeout waiting for {host}:{port}") from e
    except OSError as e:
        raise SNMPError(f"{host}:{port}: {e}") from e
    finally:
        sock.close()

    # Parse Message -> PDU -> VarBindList -> value
    tag, body, _ = _decode_tlv(data, 0)
    if tag != 0x30:
        raise SNMPError("expected SNMP sequence")
    i = 0
    _, _, i = _decode_tlv(body, i)  # version
    _, _, i = _decode_tlv(body, i)  # community
    pdu_tag, pdu_raw, _ = _decode_tlv(body, i)
    if pdu_tag not in (0xA0, 0xA1, 0xA2):  # get-response is 0xA2
        # still try to parse
        pass
    j = 0
    _, _, j = _decode_tlv(pdu_raw, j)  # request-id
    err_tag, err_raw, j = _decode_tlv(pdu_raw, j)  # error-status
    _, _, j = _decode_tlv(pdu_raw, j)  # error-index
    error_status = _decode_integer(err_raw) if err_tag == 0x02 else 0
    if error_status:
        raise SNMPError(f"snmp error-status={error_status} for {oid}")
    vb_tag, vb_raw, _ = _decode_tlv(pdu_raw, j)
    if vb_tag != 0x30:
        raise SNMPError("expected varbind list")
    # first varbind
    _, first_vb, _ = _decode_tlv(vb_raw, 0)
    k = 0
    _, _, k = _decode_tlv(first_vb, k)  # oid
    val_tag, val_raw, _ = _decode_tlv(first_vb, k)
    if val_tag == 0x80:  # noSuchObject
        raise SNMPError(f"noSuchObject: {oid}")
    if val_tag == 0x81:  # noSuchInstance
        raise SNMPError(f"noSuchInstance: {oid}")
    if val_tag == 0x82:  # endOfMibView
        raise SNMPError(f"endOfMibView: {oid}")
    return _decode_value(val_tag, val_raw)


def snmp_get_many(
    host: str,
    community: str,
    oids: dict[str, str],
    *,
    port: int = 161,
    timeout: float = 3.0,
    version: int = 1,
) -> tuple[dict[str, Any], dict[str, str]]:
    values: dict[str, Any] = {}
    errors: dict[str, str] = {}
    for name, oid in oids.items():
        try:
            values[name] = snmp_get(
                host, community, oid, port=port, timeout=timeout, version=version
            )
        except SNMPError as e:
            errors[name] = str(e)
    return values, errors
