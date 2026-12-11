"""Sarvam TTS that speaks the language of each reply.

Sarvam's streaming TTS takes one ``target_language_code`` per connection
config, so an agent saved with ``hi-IN`` reads a Gujarati or Tamil reply with
a Hindi voice, or not at all. When an agent's Sarvam voice language is set to
``multi`` ("Multilingual (Auto-detect)"), Dograh builds this service instead
of the plain one. It looks at the script of the first sentence of every reply
and, when that script belongs to another Sarvam language, re-sends the
connection config with that language (and, on bulbul:v4-flash, a persona
built for it) before the text is synthesised.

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

# Language used until a reply shows another script. Latin text keeps the
# current language: Sarvam's Indian voices read English and code-mixed text in
# any language setting.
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

# bulbul:v4-flash personas are built for one language ("pooja_gu_customer").
# When the agent's own voice has no persona for the reply's language, this one
# is used. Malayalam and Odia have no dedicated personas; Sarvam documents that
# any v4 persona speaks them, so the agent's own voice is kept there.
V4_FALLBACK_PERSONAS: dict[str, str] = {
    "bn-IN": "roopa_bn_conversational",
    "en-IN": "ishita_en_customer",
    "gu-IN": "pooja_gu_customer",
    "hi-IN": "ritu_hi_customer",
    "kn-IN": "chaitra_kn_conversation",
    "mr-IN": "ishita_mr_conversational",
    "pa-IN": "harpreet_pa_narration",
    "ta-IN": "gokul_ta_narration",
    "te-IN": "pooja_te_conversation",
}

# Language tag used in v4-flash persona names.
_PERSONA_TAGS: dict[str, tuple[str, ...]] = {
    "bn-IN": ("bn",),
    "en-IN": ("en", "enhi"),
    "gu-IN": ("gu",),
    "hi-IN": ("hi", "enhi"),
    "kn-IN": ("kn",),
    "mr-IN": ("mr",),
    "pa-IN": ("pa",),
    "ta-IN": ("ta",),
    "te-IN": ("te",),
}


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


def base_language_for_voice(voice: str) -> str:
    """Language a call starts in: the one the voice is built for, else Hindi."""
    parts = voice.split("_")
    if len(parts) >= 2:
        for language, tags in _PERSONA_TAGS.items():
            if parts[1] == tags[0]:
                return language
    return DEFAULT_BASE_LANGUAGE


def persona_for_language(
    voice: str, language: str, available: tuple[str, ...] | None = None
) -> str:
    """Pick a bulbul:v4-flash persona that speaks ``language``.

    Keeps ``voice`` when it is already built for that language, then tries the
    same speaker's persona for the language (``ishita_enhi_customer`` ->
    ``ishita_mr_conversational``), then a fallback persona.
    """
    parts = voice.split("_")
    if len(parts) < 2:
        return voice
    tags = _PERSONA_TAGS.get(language)
    if tags is None:
        # Malayalam, Odia: any persona speaks them.
        return voice
    if parts[1] in tags:
        return voice
    if available:
        name = parts[0]
        same_style = "_".join(parts[2:])
        candidates = [
            persona
            for persona in available
            if persona.split("_")[0] == name
            and len(persona.split("_")) >= 2
            and persona.split("_")[1] in tags
        ]
        for persona in candidates:
            if "_".join(persona.split("_")[2:]) == same_style:
                return persona
        if candidates:
            return candidates[0]
    return V4_FALLBACK_PERSONAS.get(language, voice)


class SarvamMultilingualTTSService(SarvamTTSService):
    """SarvamTTSService that follows the language of each reply."""

    def __init__(
        self,
        *,
        base_voice: str,
        available_personas: tuple[str, ...] | None = None,
        **kwargs,
    ):
        super().__init__(**kwargs)
        self._base_voice = base_voice
        self._available_personas = available_personas
        self._language_context_id: str | None = None

    def _voice_for(self, language: str) -> str:
        if self._settings.model == "bulbul:v4-flash":
            return persona_for_language(
                self._base_voice, language, self._available_personas
            )
        return self._base_voice

    async def _switch_language(self, language: str) -> None:
        voice = self._voice_for(language)
        if language == self._settings.language and voice == self._settings.voice:
            return
        logger.info(
            f"Sarvam TTS switching language {self._settings.language} -> {language}"
            f" (voice {voice})"
        )
        self._settings.language = language
        self._settings.voice = voice
        if self._websocket:
            try:
                await self._send_config()
            except Exception as e:  # noqa: BLE001 - run_tts reconnects and resends config
                logger.warning(f"Sarvam TTS language switch config failed: {e}")

    @traced_tts
    async def run_tts(self, text: str, context_id: str) -> AsyncGenerator[Frame | None]:
        # Decide once per reply, on its first sentence: switching inside a
        # reply would need a flush, which ends the reply's audio context.
        if context_id != self._language_context_id:
            self._language_context_id = context_id
            language = detect_sarvam_language(text, self._settings.language)
            if language:
                await self._switch_language(language)
        async for frame in super().run_tts(text, context_id):
            yield frame
