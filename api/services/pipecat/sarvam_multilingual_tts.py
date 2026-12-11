"""Sarvam TTS that speaks the language of each reply.

Sarvam's streaming TTS takes one ``target_language_code`` per connection
config, so an agent saved with ``hi-IN`` treats a Gujarati or Tamil reply as
Hindi text. When an agent's Sarvam voice language is set to
``multi`` ("Multilingual (Auto-detect)"), Dograh builds this service instead
of the plain one. It looks at the script of the first sentence of every reply
and, when that script belongs to another Sarvam language, re-sends the
connection config with that language before the text is synthesised. The
agent keeps its own voice: Sarvam's voices read every one of its languages
(checked on Dec 11 2026 by speaking Gujarati, Tamil, Punjabi, Malayalam and
Odia with bulbul:v4-flash aarti_hi_customer, and Gujarati with bulbul:v3, and
transcribing the audio back), so callers do not hear a different person mid-call.

Only the ``multi`` setting builds this class. Every saved agent keeps the
language it was saved with and the plain service, exactly as before.
"""

from __future__ import annotations

import unicodedata
from collections.abc import AsyncGenerator

from loguru import logger

from pipecat.frames.frames import Frame
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.utils.tracing.service_decorators import traced_tts

MULTILINGUAL_LANGUAGE = "multi"

# Language a call starts in, until a reply shows another script. Latin text
# keeps the current language: Sarvam's Indian voices read English and
# code-mixed text in any language setting.
DEFAULT_BASE_LANGUAGE = "hi-IN"

# Unicode block of each Indic script Sarvam TTS speaks.
_SCRIPT_RANGES: tuple[tuple[int, int, str], ...] = (
    (0x0900, 0x097F, "devanagari"),
    (0x0980, 0x09FF, "bn-IN"),
    (0x0A00, 0x0A7F, "pa-IN"),
    (0x0A80, 0x0AFF, "gu-IN"),
    (0x0B00, 0x0B7F, "od-IN"),
    (0x0B80, 0x0BFF, "ta-IN"),
    (0x0C00, 0x0C7F, "te-IN"),
    (0x0C80, 0x0CFF, "kn-IN"),
    (0x0D00, 0x0D7F, "ml-IN"),
)

# Common Marathi words that Hindi does not use, to tell the two apart in
# Devanagari. A miss only means a Marathi sentence is read with hi-IN.
_MARATHI_WORDS = frozenset(
    {
        "आहे",
        "आहेत",
        "आहात",
        "आहोत",
        "तुम्ही",
        "तुम्हाला",
        "तुमचे",
        "तुमची",
        "तुमचा",
        "मला",
        "आम्ही",
        "आम्हाला",
        "काय",
        "नाही",
        "होय",
        "करतो",
        "करते",
        "करू",
        "शकतो",
        "शकते",
        "मध्ये",
        "आणि",
        "पण",
        "कसे",
        "कसा",
        "कशी",
        "बोला",
        "धन्यवाद",
    }
)


def detect_sarvam_language(text: str, current: str | None = None) -> str | None:
    """Return the Sarvam language code for the script ``text`` is written in.

    Returns ``None`` when the text has no Indic letters (Latin, digits,
    punctuation), meaning "keep the current language".
    """
    counts: dict[str, int] = {}
    for character in text:
        code = ord(character)
        if code < 0x0900 or code > 0x0D7F:
            continue
        # Letters and combining vowel signs; skip digits and danda marks.
        if not (character.isalpha() or unicodedata.category(character)[0] == "M"):
            continue
        for start, end, language in _SCRIPT_RANGES:
            if start <= code <= end:
                counts[language] = counts.get(language, 0) + 1
                break
    if not counts:
        return None
    script = max(counts, key=counts.get)
    if script != "devanagari":
        return script
    words = {word.strip(".,!?।॥;:\"'()") for word in text.split()}
    if words & _MARATHI_WORDS:
        return "mr-IN"
    if current == "mr-IN":
        return "mr-IN"
    return "hi-IN"


class SarvamMultilingualTTSService(SarvamTTSService):
    """SarvamTTSService that follows the language of each reply."""

    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self._language_context_id: str | None = None

    async def _switch_language(self, language: str) -> None:
        if language == self._settings.language:
            return
        logger.info(
            f"Sarvam TTS switching language {self._settings.language} -> {language}"
        )
        self._settings.language = language
        if self._websocket:
            try:
                await self._send_config()
            except Exception as e:  # noqa: BLE001 - run_tts reconnects and resends config
                logger.warning(f"Sarvam TTS language switch config failed: {e}")

    @traced_tts
    async def run_tts(
        self, text: str, context_id: str
    ) -> AsyncGenerator[Frame | None, None]:
        # Decide once per reply, on its first sentence. The previous reply was
        # flushed when it ended, so the new config applies only to this one;
        # switching inside a reply would need a flush, which ends its audio.
        if context_id != self._language_context_id:
            self._language_context_id = context_id
            language = detect_sarvam_language(text, self._settings.language)
            if language:
                await self._switch_language(language)
        async for frame in super().run_tts(text, context_id):
            yield frame
