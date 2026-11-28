"""Versioned, signed SIL envelopes. Enrollment is local; packets cannot enroll keys."""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from typing import Any, Mapping

from .identity import load_identity, sign_bytes, verify_signature
from .sil import validate_inbound_sil

DOMAIN = b"fieldlight.sil.envelope/1\x00"
MAX_LIFETIME = 86400
CLOCK_SKEW = 60


def _json_value(value: Any, depth: int = 0) -> None:
    # A deliberately narrow canonical profile, without float/NaN ambiguity.
    if depth > 32:
        raise ValueError("envelope nesting limit exceeded")
    if value is None or type(value) in (str, bool):
        return
    if type(value) is int and abs(value) <= 2**53 - 1:
        return
    if type(value) is list:
        for item in value:
            _json_value(item, depth + 1)
        return
    if type(value) is dict and all(type(k) is str for k in value):
        for item in value.values():
            _json_value(item, depth + 1)
        return
    raise ValueError("envelopes require JSON strings, booleans, safe integers, lists and objects")


def canonical(value: Any) -> bytes:
    _json_value(value)
    return json.dumps(value, sort_keys=True, separators=(",", ":"),
                      ensure_ascii=False, allow_nan=False).encode("utf-8")


def message_digest(message: dict[str, Any]) -> str:
    return hashlib.sha256(canonical(message)).hexdigest()


def _validate_message(message: Any) -> None:
    if type(message) is not dict:
        raise ValueError("envelope message must be an object")
    validate_inbound_sil(message)
    mid = message.get("msg_id")
    if not isinstance(mid, str) or not mid.strip() or len(mid) > 512:
        raise ValueError("signed messages require a stable msg_id")


def sign_envelope(home: Path, message: dict[str, Any], *,
                  now: int | None = None, lifetime: int = 300) -> dict[str, Any]:
    _validate_message(message)
    if message["from"] != load_identity(home)["node_id"]:
        raise ValueError("sender does not match signing identity")
    if type(lifetime) is not int or not 0 < lifetime <= MAX_LIFETIME:
        raise ValueError("invalid envelope lifetime")
    issued = int(time.time()) if now is None else now
    if type(issued) is not int:
        raise ValueError("issued_at must be integer epoch seconds")
    payload = {"version": 1, "issued_at": issued, "expires_at": issued + lifetime,
               "message": message}
    encoded = canonical(payload)
    # Detach the caller's mutable message from the signed representation.
    return {"payload": json.loads(encoded), "signature": sign_bytes(home, DOMAIN + encoded)}


def verify_envelope(envelope: Any, *, trusted_keys: Mapping[str, str],
                    recipient: str, now: int | None = None) -> dict[str, Any]:
    if type(envelope) is not dict or set(envelope) != {"payload", "signature"}:
        raise ValueError("invalid envelope shape")
    payload = envelope["payload"]
    if type(payload) is not dict or set(payload) != {"version", "issued_at", "expires_at", "message"}:
        raise ValueError("invalid signed payload")
    if type(payload["version"]) is not int or payload["version"] != 1:
        raise ValueError("unsupported envelope version")
    message = payload["message"]
    _validate_message(message)
    if message["to"] != recipient:
        raise ValueError("wrong envelope recipient")
    key = trusted_keys.get(message["from"])
    if not key:
        raise ValueError("sender has no enrolled key")
    encoded = canonical(payload)
    try:
        valid = isinstance(envelope["signature"], str) and verify_signature(
            key, DOMAIN + encoded, envelope["signature"])
    except (ValueError, TypeError, UnicodeError):
        valid = False
    if not valid:
        raise ValueError("invalid envelope signature")
    issued, expires = payload["issued_at"], payload["expires_at"]
    current = int(time.time()) if now is None else now
    if type(issued) is not int or type(expires) is not int or not 0 < expires - issued <= MAX_LIFETIME:
        raise ValueError("invalid envelope lifetime")
    if issued > current + CLOCK_SKEW or expires <= current:
        raise ValueError("envelope expired or issued in the future")
    return json.loads(canonical(message))


def decode_envelope(raw: bytes) -> dict[str, Any]:
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("duplicate JSON field")
            result[key] = value
        return result

    result = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs)
    canonical(result)
    return result
