"""Turns two states of an item into a readable list of changes (fork, add-only).

Secrets never leave this module: a changed key is reported as changed, but
neither its old nor its new value is included.
"""

from __future__ import annotations

import json
import re
from typing import Any, NamedTuple

MAX_CHANGES = 200
MAX_TEXT = 4000

_SECRET = re.compile(
    r"(secret|passw|token|credential|private|signature|authorization|bearer|cookie"
    r"|headers?$|api_?key|access_?key|auth_?key|service_?key|(^|_)(key|auth|sid)$)",
    re.IGNORECASE,
)
# Names that match above but only point at something, or count something.
_NOT_SECRET = re.compile(
    r"(_uuids?|_ids?|_name|_type|_prefix|_url|_count)$|^max_|tokens$", re.IGNORECASE
)
_URL_PARAM = re.compile(
    r"([?&][^=&#\s]*(?:key|token|secret|sig|auth|pass)[^=&#\s]*=)[^&#\s\"']+",
    re.IGNORECASE,
)
_URL_LOGIN = re.compile(r"(://[^/\s:@]*:)[^/\s@]+(@)")
# Fields that only describe how the editor draws an agent.
_DRAWING = {"position", "positionAbsolute", "width", "height", "measured", "selected"}
_DRAWING |= {"dragging", "invalid", "validationMessage"}


class Field(NamedTuple):
    label: str
    value: Any
    secret: bool


def _is_secret(name: str) -> bool:
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", str(name))
    return bool(_SECRET.search(name)) and not _NOT_SECRET.search(name)


def _hide(value: Any, *, secret: bool = False) -> Any:
    """A copy of ``value`` with everything secret inside it replaced."""
    if isinstance(value, dict):
        # {"name": "Authorization", "value": "Bearer ..."} style pairs.
        label = value.get("key", value.get("name"))
        pair = isinstance(label, str) and _is_secret(label)
        return {
            k: _hide(v, secret=secret or _is_secret(k) or (pair and k == "value"))
            for k, v in value.items()
            if k not in ("key", "name") or not isinstance(v, str)
        } | {k: value[k] for k in ("key", "name") if isinstance(value.get(k), str)}
    if isinstance(value, list):
        return [_hide(v, secret=secret) for v in value]
    if secret and isinstance(value, str) and value:
        return "(hidden)"
    if isinstance(value, str):
        return _URL_LOGIN.sub(r"\1(hidden)\2", _URL_PARAM.sub(r"\1(hidden)", value))
    return value


def text(value: Any) -> str | None:
    """How a value is shown. None means "nothing there"."""
    if value is None or value == "" or value == [] or value == {}:
        return None
    if isinstance(value, bool):
        return "Yes" if value else "No"
    value = _hide(value)
    if not isinstance(value, str):
        value = json.dumps(value, ensure_ascii=False, indent=1, default=str)
    return value if len(value) <= MAX_TEXT else value[:MAX_TEXT] + "… (cut)"


def _words(name: str) -> str:
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", " ", str(name)).replace("_", " ").strip()
    return name[:1].upper() + name[1:]


def _flatten(
    out: dict[str, Field], key: str, label: str, value: Any, *, secret: bool = False
) -> None:
    if isinstance(value, dict) and value:
        for name, inner in value.items():
            if name in _DRAWING:
                continue
            _flatten(
                out,
                f"{key}.{name}",
                f"{label} › {_words(name)}" if label else _words(name),
                inner,
                secret=secret or _is_secret(name),
            )
        return
    # Numbers and switches are never secrets, whatever they are called.
    hidden = secret and value not in (None, "", [], {}) and not isinstance(value, bool)
    out[key] = Field(label, value, hidden and not isinstance(value, (int, float)))


def fields(data: dict[str, Any]) -> dict[str, Field]:
    """Every value of an item by a stable key, with its label."""
    out: dict[str, Field] = {}
    for name, value in data.items():
        if name == "definition" and isinstance(value, dict) and "nodes" in value:
            _agent_steps(out, value)
        else:
            _flatten(out, name, _words(name), value, secret=_is_secret(name))
    return out


def _agent_steps(out: dict[str, Field], definition: dict[str, Any]) -> None:
    """An agent's flow, labelled by step and connection names."""
    names: dict[str, str] = {}
    for node in definition.get("nodes") or []:
        data = node.get("data") or {}
        name = str(data.get("name") or _words(node.get("type") or "step"))
        names[str(node.get("id"))] = name
        key = f"node.{node.get('id')}"
        out[f"{key}#type"] = Field(f"Step “{name}”", _words(node.get("type")), False)
        _flatten(out, key, f"Step “{name}”", data)
    for edge in definition.get("edges") or []:
        data = edge.get("data") or {}
        source, target = str(edge.get("source")), str(edge.get("target"))
        route = f"{names.get(source, source)} → {names.get(target, target)}"
        label = f"Connection “{data.get('label') or route}”"
        key = f"edge.{edge.get('id')}"
        out[f"{key}#route"] = Field(label, route, False)
        _flatten(out, key, label, data)


def changes(
    before: dict[str, Any] | None, after: dict[str, Any] | None
) -> list[dict[str, Any]]:
    """What differs between two states; one side may be missing (created or
    deleted). Raw values are compared, so a replaced secret still counts."""
    old = fields(before) if before is not None else {}
    new = fields(after) if after is not None else {}
    found = []
    for key in [*new, *(k for k in old if k not in new)]:
        a, b = old.get(key), new.get(key)
        was, now = (a.value if a else None), (b.value if b else None)
        if was == now and type(was) is type(now):
            continue
        shown_was, shown_now = text(was), text(now)
        if shown_was is None and shown_now is None:
            continue
        secret = bool((a and a.secret) or (b and b.secret))
        found.append(
            {
                "field": (b or a).label,
                "before": "(hidden)" if secret and shown_was else shown_was,
                "after": "(hidden)" if secret and shown_now else shown_now,
                "secret": secret,
            }
        )
    if len(found) > MAX_CHANGES:
        extra = len(found) - MAX_CHANGES
        found = found[:MAX_CHANGES]
        found.append(
            {
                "field": f"{extra} more changes",
                "before": None,
                "after": None,
                "secret": False,
            }
        )
    return found
