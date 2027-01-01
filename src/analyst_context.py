"""Bounded, signed conversation state and conservative replay time parsing."""

from base64 import b64decode, urlsafe_b64encode
from binascii import Error as Base64Error
from datetime import datetime, timezone
import hmac
import json
import re

from store import StoreError

SCHEMA = "atlas.analyst.context.v1"
MAX_CONTEXT_BYTES = 1800
FOLLOW_UP = re.compile(
    r"^(?:and\b|then\b|also\b|instead\b|another\b|why\??$|show me (?:the|their|those)\b|"
    r"what (?:about|if)\b|how (?:about|much|long)\b|(?:which|what) of (?:those|these|them)\b)"
    r"|\b(?:those|these|them|their|same case|same scenario|that plan|that company|that facility|"
    r"compared with the last|again)\b"
)
T_HOUR = re.compile(r"\bt\s*\+\s*(\d+)\s*(?:hours?\b|h\b)?", re.I)
ABSOLUTE_TIME = re.compile(
    r"\b(?:as of|by|before|known on|known at|available on|cutoff)\s+"
    r"(\d{4}-\d{2}-\d{2}(?:[Tt ]\d{2}:\d{2}(?::\d{2})?(?:[Zz]|[+-]\d{2}:\d{2})?)?)",
    re.I,
)


def stamp(value):
    """Read an explicit timestamp, rejecting timezone-free evidence clocks."""
    timestamp = datetime.fromisoformat(value.replace("Z", "+00:00").replace("z", "+00:00"))
    if timestamp.utcoffset() is None:
        raise ValueError("Replay timestamps need an explicit timezone.")
    return timestamp.astimezone(timezone.utc)


def scope(view, inputs, model_version):
    return {"case": view["case"]["id"], "site": view["site"]["id"], "hours": view["hours"],
            "as_of": view["as_of"], "input_basis": dict(inputs or {}), "model_version": model_version}


def requested_hour(question, view):
    """Resolve one explicit cutoff, conservatively rounding back to a replay hour."""
    hours = T_HOUR.findall(question)
    times = ABSOLUTE_TIME.findall(question)
    if len(set(hours)) + len(set(times)) > 1:
        raise ValueError("Choose one replay cutoff for this turn.")
    if hours:
        if len(hours[0]) > 4:
            raise ValueError("The replay hour is outside the supported range.")
        return int(hours[0]), f"T+{hours[0]}h"
    if times:
        origin = view["case"].get("origin_utc")
        if not origin:
            raise ValueError("This case does not define an exercise origin.")
        candidate = times[0]
        label = candidate
        if len(candidate) == 10:
            label += " at 00:00 UTC"
            candidate += "T00:00:00Z"
        elapsed = (stamp(candidate) - stamp(origin)).total_seconds()
        return int(elapsed // 3600), label
    return None


def _body(state):
    return json.dumps(state, sort_keys=True, allow_nan=False, separators=(",", ":")).encode("utf-8")


def seal_context(state, key):
    """Attach server provenance to context state without storing question or evidence text."""
    payload = _body(state)
    if len(payload) > MAX_CONTEXT_BYTES:
        raise StoreError(400, "The investigation context is too large. Start a new thread.")
    token = urlsafe_b64encode(payload).rstrip(b"=") + b"." + urlsafe_b64encode(
        hmac.digest(key, payload, "sha256")
    ).rstrip(b"=")
    return token.decode("ascii")


def _decode(part):
    return b64decode(part + "=" * (-len(part) % 4), altchars=b"-_", validate=True)


def open_context(token, key):
    """Read a signed continuation. An invalid or expired token cannot select evidence."""
    try:
        if not isinstance(token, str) or len(token) > 2600:
            raise ValueError("Invalid token size.")
        encoded, signature = token.split(".")
        payload = _decode(encoded)
        signed = _decode(signature)
        if len(payload) > MAX_CONTEXT_BYTES or not hmac.compare_digest(hmac.digest(key, payload, "sha256"), signed):
            raise ValueError("Invalid token signature.")
        state = json.loads(payload)
        if not isinstance(state, dict) or state.get("schema") != SCHEMA:
            raise ValueError("Unsupported context version.")
        return state
    except (ValueError, TypeError, UnicodeError, Base64Error) as exc:
        raise StoreError(400, "This investigation thread is invalid or expired. Start a new thread.") from exc
