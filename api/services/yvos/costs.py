"""Provider cost of one call (fork, add-only).

Dograh already records, for every call, how much each service was used
(``workflow_runs.usage_info``):

* ``llm``  {"processor|||model": {"prompt_tokens": .., "completion_tokens": ..}}
* ``tts``  {"processor|||model": characters spoken}
* ``stt``  {"processor|||model": seconds of audio heard}
* ``live_audio_seconds`` {"processor|||model": seconds} for speech-to-speech
* ``call_duration_seconds``

This module prices that usage with the provider rate card
(``yvos_provider_rates``) so the admin can see, per call and in total,
what the platform paid and what it kept. Nothing here changes what the
customer is charged; that is still the plan's price per minute.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

PHONE_MODES = {
    "ari",
    "plivo",
    "twilio",
    "vonage",
    "vobiz",
    "cloudonix",
    "exotel",
    "telnyx",
    "dial",
}
KINDS = ("phone", "stt", "tts", "llm", "live")
UNITS = {
    "phone": "per minute of call",
    "stt": "per minute of audio",
    "tts": "per 1,000 characters",
    "llm": "per 1M tokens (input / output)",
    "live": "per minute of session",
}


def normalize(value: str | None) -> str:
    return re.sub(r"[^a-z0-9*]", "", (value or "").lower())


@dataclass(frozen=True)
class Rate:
    kind: str
    match: str
    label: str
    price_in: Decimal
    price_out: Decimal | None = None
    audio_in: Decimal | None = None
    audio_out: Decimal | None = None

    @classmethod
    def from_row(cls, row) -> Rate:
        def dec(name: str) -> Decimal | None:
            value = getattr(row, name, None)
            return Decimal(str(value)) if value is not None else None

        return cls(
            kind=row.kind,
            match=normalize(row.match),
            label=row.label,
            price_in=Decimal(str(row.price_in_paise or 0)),
            price_out=dec("price_out_paise"),
            audio_in=dec("price_audio_in_paise"),
            audio_out=dec("price_audio_out_paise"),
        )


def find_rate(rates: Iterable[Rate], kind: str, key: str) -> Rate | None:
    """The rate of this kind whose match is the longest part of ``key``.

    "*" matches anything but loses to every real match.
    """
    target = normalize(key)
    best: Rate | None = None
    best_len = -1
    for rate in rates:
        if rate.kind != kind:
            continue
        if rate.match == "*":
            length = 0
        elif rate.match and rate.match in target:
            length = len(rate.match)
        else:
            continue
        if length > best_len:
            best, best_len = rate, length
    return best


def _num(value: Any) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return 0.0
    return number if math.isfinite(number) and number > 0 else 0.0


def _model_of(key: str) -> str:
    return key.split("|||", 1)[1] if "|||" in key else key


def run_cost(
    usage_info: dict | None, mode: str | None, rates: Iterable[Rate]
) -> tuple[int, dict[str, Any]]:
    """Return (cost in whole paise, rounded up; detail) for one call."""
    usage = usage_info or {}
    rates = list(rates)
    lines: list[dict[str, Any]] = []
    unpriced: list[dict[str, Any]] = []
    total = Decimal(0)

    def add(kind: str, key: str, quantity: float, unit: str, paise: Decimal, rate):
        nonlocal total
        total += paise
        lines.append(
            {
                "kind": kind,
                "model": _model_of(key),
                "quantity": round(quantity, 3),
                "unit": unit,
                "rate": rate.label,
                "paise": float(round(paise, 4)),
            }
        )

    duration = _num(usage.get("call_duration_seconds"))
    mode_value = str(getattr(mode, "value", mode) or "").lower()
    if mode_value in PHONE_MODES and duration:
        rate = find_rate(rates, "phone", mode_value)
        if rate:
            add(
                "phone",
                mode_value,
                duration / 60,
                "min",
                rate.price_in * Decimal(str(duration)) / 60,
                rate,
            )
        else:
            unpriced.append({"kind": "phone", "model": mode_value})

    for key, seconds in (usage.get("stt") or {}).items():
        seconds = _num(seconds)
        if not seconds:
            continue
        rate = find_rate(rates, "stt", key)
        if rate:
            add(
                "stt",
                key,
                seconds / 60,
                "min",
                rate.price_in * Decimal(str(seconds)) / 60,
                rate,
            )
        else:
            unpriced.append({"kind": "stt", "model": _model_of(key)})

    for key, chars in (usage.get("tts") or {}).items():
        chars = _num(chars)
        if not chars:
            continue
        rate = find_rate(rates, "tts", key)
        if rate:
            add(
                "tts",
                key,
                chars,
                "chars",
                rate.price_in * Decimal(str(chars)) / 1000,
                rate,
            )
        else:
            unpriced.append({"kind": "tts", "model": _model_of(key)})

    for key, tokens in (usage.get("llm") or {}).items():
        tokens = tokens if isinstance(tokens, dict) else {}
        prompt = _num(tokens.get("prompt_tokens"))
        completion = _num(tokens.get("completion_tokens"))
        if not prompt and not completion:
            continue
        rate = find_rate(rates, "llm", key)
        if rate:
            out_price = rate.price_out if rate.price_out is not None else rate.price_in
            # Audio tokens (Gemini Live) are part of the prompt/completion
            # counts; price them at the audio rate when the rate has one.
            audio_in = min(_num(tokens.get("input_audio_tokens")), prompt)
            audio_out = min(_num(tokens.get("output_audio_tokens")), completion)
            if rate.audio_in is None:
                audio_in = 0.0
            if rate.audio_out is None:
                audio_out = 0.0
            paise = (
                rate.price_in * Decimal(str(prompt - audio_in))
                + out_price * Decimal(str(completion - audio_out))
                + (rate.audio_in or 0) * Decimal(str(audio_in))
                + (rate.audio_out or 0) * Decimal(str(audio_out))
            ) / 1_000_000
            add("llm", key, prompt + completion, "tokens", paise, rate)
        else:
            unpriced.append({"kind": "llm", "model": _model_of(key)})

    for key, seconds in (usage.get("live_audio_seconds") or {}).items():
        seconds = _num(seconds)
        if not seconds:
            continue
        rate = find_rate(rates, "live", key)
        if rate:
            add(
                "live",
                key,
                seconds / 60,
                "min",
                rate.price_in * Decimal(str(seconds)) / 60,
                rate,
            )
        else:
            unpriced.append({"kind": "live", "model": _model_of(key)})

    cost = int(math.ceil(total)) if total > 0 else 0
    detail: dict[str, Any] = {"lines": lines}
    if unpriced:
        detail["unpriced"] = unpriced
    return cost, detail
