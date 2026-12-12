"""Provider-specific voice catalogs. Credentials are supplied by the saved connection."""

import asyncio
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, ClassVar
from urllib.parse import urlparse, urlunparse

import httpx

from api.schemas.voices import VoiceInfo
from api.services.configuration.options.deepgram import DEEPGRAM_DEFAULT_BASE_URL
from api.services.configuration.options.sarvam import (
    SARVAM_V3_VOICES,
    SARVAM_V4_VOICES,
)


@dataclass(frozen=True)
class VoiceQuery:
    model: str | None = None
    language: str | None = None
    q: str | None = None
    gender: str | None = None
    accent: str | None = None


def _catalog_url(base_url: str, path: str) -> str:
    parsed = urlparse(base_url if "://" in base_url else f"https://{base_url}")
    scheme = {"wss": "https", "ws": "http"}.get(parsed.scheme, parsed.scheme)
    if (
        scheme not in {"http", "https"}
        or not parsed.hostname
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("Invalid connection base URL")
    return urlunparse(
        (scheme, parsed.netloc, f"{parsed.path.rstrip('/')}{path}", "", "", "")
    )


def _next_cursor(value: Any, seen: set[str]) -> str:
    if not isinstance(value, str) or not value or value in seen:
        raise ValueError("Invalid voice catalog pagination")
    seen.add(value)
    return value


class VoiceCatalog(ABC):
    name: str
    base_url = ""
    path = ""
    auth_header: str | None = None
    auth_prefix = ""
    server_filters: ClassVar[frozenset[str]] = frozenset()

    def __init__(self, api_key: str | None, base_url: str | None):
        self.url = (
            _catalog_url(base_url or self.base_url, self.path) if self.path else None
        )
        self.headers = (
            {self.auth_header: f"{self.auth_prefix}{api_key}"}
            if self.auth_header and api_key
            else {}
        )

    async def get(
        self, client: httpx.AsyncClient, params=None, url: str | None = None
    ) -> Any:
        response = await client.get(
            url or self.url, headers=self.headers, params=params
        )
        response.raise_for_status()
        return response.json()

    @abstractmethod
    async def voices(
        self, client: httpx.AsyncClient, query: VoiceQuery
    ) -> list[VoiceInfo]:
        """Fetch voices, applying model/language filters supported by this provider."""


class ElevenLabsVoiceCatalog(VoiceCatalog):
    name = "ElevenLabs"
    base_url = "https://api.elevenlabs.io"
    path = "/v2/voices"
    auth_header = "xi-api-key"
    server_filters = frozenset({"q", "gender", "accent"})

    async def voices(self, client, query):
        # https://elevenlabs.io/docs/api-reference/voices/search
        params = {"page_size": 100, "include_total_count": "false"}
        for name, value in (
            ("search", query.q),
            ("language", query.language),
            ("gender", query.gender),
            ("accent", query.accent),
        ):
            if value:
                params[name] = value
        voices = []
        seen = set()
        while True:
            page = await self.get(client, params)
            for entry in page["voices"]:
                voice = self._voice_for_model(entry, query)
                if voice is not None:
                    voices.append(voice)
            if not page.get("has_more"):
                return voices
            params["next_page_token"] = _next_cursor(page.get("next_page_token"), seen)

    @staticmethod
    def _voice_for_model(voice: dict[str, Any], query: VoiceQuery) -> VoiceInfo | None:
        # The API has no model filter. High-quality model IDs and verified
        # languages are not exhaustive compatibility allow-lists.
        states = (voice.get("fine_tuning") or {}).get("state") or {}
        if (
            query.model
            and query.model in states
            and states[query.model] != "fine_tuned"
        ):
            return None
        labels = voice.get("labels") or {}
        previews = [
            entry
            for entry in voice.get("verified_languages") or []
            if (not query.model or entry.get("model_id") == query.model)
            and (not query.language or entry.get("language") == query.language)
        ]
        preview = previews[0] if previews else {}
        return VoiceInfo(
            voice_id=voice["voice_id"],
            name=voice["name"],
            description=voice.get("description"),
            accent=preview.get("accent") or labels.get("accent"),
            gender=labels.get("gender"),
            language=preview.get("language") or labels.get("language"),
            preview_url=preview.get("preview_url") or voice.get("preview_url"),
        )


class CartesiaVoiceCatalog(VoiceCatalog):
    name = "Cartesia"
    base_url = "https://api.cartesia.ai"
    path = "/voices"
    auth_header = "Authorization"
    auth_prefix = "Bearer "
    server_filters = frozenset({"q", "gender"})

    async def voices(self, client, query):
        # https://docs.cartesia.ai/api-reference/voices/list
        # Catalog voices work across Sonic models; the API has no model filter.
        self.headers["Cartesia-Version"] = "2026-08-14"
        params = {"limit": 100, "expand[]": "preview_file_url"}
        genders = {
            "female": "feminine",
            "male": "masculine",
            "neutral": "gender_neutral",
        }
        for name, value in (
            ("q", query.q),
            ("language", query.language),
            ("gender", genders.get(query.gender, query.gender)),
        ):
            if value:
                params[name] = value
        voices = []
        seen = set()
        while True:
            page = await self.get(client, params)
            for entry in page["data"]:
                accents = entry.get("accents") or []
                native = next((item for item in accents if item.get("is_native")), {})
                voices.append(
                    VoiceInfo(
                        voice_id=entry["id"],
                        name=entry["name"],
                        description=entry.get("description"),
                        gender={v: k for k, v in genders.items()}.get(
                            entry.get("gender"), entry.get("gender")
                        ),
                        language=entry.get("language"),
                        accent=native.get("accent"),
                        preview_url=entry.get("preview_file_url"),
                    )
                )
            if not page.get("has_more"):
                return voices
            params["starting_after"] = _next_cursor(page.get("next_page"), seen)


class DeepgramVoiceCatalog(VoiceCatalog):
    name = "Deepgram"
    base_url = DEEPGRAM_DEFAULT_BASE_URL
    path = "/v1/models"
    auth_header = "Authorization"
    auth_prefix = "Token "
    # Aura voices are listed by /v1/models and Flux voices by /v2/models, and
    # neither listing includes the other family. Each listing's architecture
    # names are mapped onto the configuration's model values.
    listings: ClassVar[tuple[tuple[str, dict[str, str]], ...]] = (
        ("/v1/models", {"aura": "aura-1", "aura-2": "aura-2"}),
        ("/v2/models", {"flux-tts": "flux"}),
    )

    def __init__(self, api_key: str | None, base_url: str | None):
        super().__init__(api_key, base_url)
        self.listing_urls = [
            (_catalog_url(base_url or self.base_url, path), models)
            for path, models in self.listings
        ]

    async def voices(self, client, query):
        # https://developers.deepgram.com/guides/fundamentals/model-metadata
        voices = []
        for url, models in self.listing_urls:
            if query.model and query.model not in models.values():
                continue
            data = await self.get(client, url=url)
            for entry in data["tts"]:
                voice_id = entry["canonical_name"]
                architecture = entry.get("architecture")
                if not architecture:
                    architecture = (
                        "aura-2" if voice_id.startswith("aura-2-") else "aura"
                    )
                model = models.get(architecture, architecture)
                if query.model and model != query.model:
                    continue
                languages = entry.get("languages") or []
                if query.language and query.language not in languages:
                    continue
                metadata = entry.get("metadata") or {}
                tags = metadata.get("tags") or []
                voices.append(
                    VoiceInfo(
                        voice_id=voice_id,
                        name=metadata.get("display_name") or entry["name"].title(),
                        description=", ".join(tags) or None,
                        accent=metadata.get("accent"),
                        gender=next(
                            (
                                {"feminine": "female", "masculine": "male"}[tag]
                                for tag in tags
                                if tag in {"feminine", "masculine"}
                            ),
                            None,
                        ),
                        language=query.language or next(iter(languages), None),
                        preview_url=metadata.get("sample"),
                    )
                )
        return voices


class RimeVoiceCatalog(VoiceCatalog):
    name = "Rime"
    base_url = "https://users.rime.ai"
    path = "/data/voices/all-v2.json"
    # Rime's catalog is public. Do not send the connection's secret to it.
    # https://docs.rime.ai/api-reference/data/voices-v2
    languages: ClassVar[dict[str, str]] = {
        "eng": "en",
        "spa": "es",
        "fra": "fr",
        "fre": "fr",
        "ger": "de",
        "deu": "de",
        "hin": "hi",
        "por": "pt",
        "jpn": "ja",
        "ara": "ar",
        "ita": "it",
        "nld": "nl",
    }

    async def voices(self, client, query):
        data = await self.get(client)
        wanted = query.model
        # Rime serves "arcana" requests with Coda and dropped Arcana from this
        # catalog, so show Coda's voices for agents still set to arcana.
        if wanted == "arcana" and "arcana" not in data and "coda" in data:
            wanted = "coda"
        voices = []
        for model, languages in data.items():
            if wanted and model != wanted:
                continue
            for language, names in languages.items():
                language = self.languages.get(language, language)
                if query.language and language != self.languages.get(
                    query.language, query.language
                ):
                    continue
                voices.extend(
                    VoiceInfo(
                        voice_id=name,
                        name=name.replace("_", " ").title(),
                        language=language,
                    )
                    for name in names
                )
        return voices


SARVAM_LANG_NAMES: dict[str, tuple[str, str]] = {
    "as": ("Assamese", "as"),
    "bn": ("Bengali", "bn"),
    "en": ("English", "en"),
    "enhi": ("English-Hindi", "en-hi"),
    "gu": ("Gujarati", "gu"),
    "hi": ("Hindi", "hi"),
    "kn": ("Kannada", "kn"),
    "mr": ("Marathi", "mr"),
    "pa": ("Punjabi", "pa"),
    "ta": ("Tamil", "ta"),
    "te": ("Telugu", "te"),
}


def _sarvam_style_name(style_key: str) -> str:
    if style_key == "kyc":
        return "KYC"
    return style_key.replace("_", " ").title()


class SarvamVoiceCatalog(VoiceCatalog):
    name = "Sarvam"

    async def voices(self, client, query):
        # Bulbul v3/v4 speakers are static. The separate voice-cloning API uses
        # a different synthesis endpoint that our current service doesn't use.
        # https://docs.sarvam.ai/api/migrations/from-cartesia/text-to-speech
        options = {
            "bulbul:v4-flash": SARVAM_V4_VOICES,
            "bulbul:v3": SARVAM_V3_VOICES,
        }
        names = options.get(query.model or "bulbul:v4-flash", ())
        if query.model == "bulbul:v3":
            return [
                VoiceInfo(
                    voice_id=name,
                    name=name.title(),
                    description="Multilingual",
                    language="multilingual",
                )
                for name in names
            ]
        voices = []
        for voice_id in names:
            parts = voice_id.split("_", 2)
            if len(parts) == 3:
                raw_name, lang_code, style_key = parts
                lang_name, lang_tag = SARVAM_LANG_NAMES.get(
                    lang_code, (lang_code.title(), lang_code)
                )
                style_name = _sarvam_style_name(style_key)
                voices.append(
                    VoiceInfo(
                        voice_id=voice_id,
                        name=raw_name.title(),
                        description=f"{lang_name} • {style_name} • {voice_id}",
                        language=lang_tag,
                    )
                )
            else:
                voices.append(
                    VoiceInfo(
                        voice_id=voice_id,
                        name=voice_id.replace("_", " ").title(),
                    )
                )
        return voices


# ---------------------------------------------------------------------------
# More providers. Each class only lists voices; synthesis is unchanged.
# Classes that need connection settings (region, credentials, host) set
# uses_settings and receive the saved connection's settings and credentials.
# ---------------------------------------------------------------------------


class _SettingsVoiceCatalog(VoiceCatalog):
    uses_settings: ClassVar[bool] = True

    def __init__(
        self, api_key: str | None, base_url: str | None, settings: dict | None = None
    ):
        self.settings = settings or {}
        self.api_key = api_key
        super().__init__(api_key, base_url)


def _language_matches(voice_language: str | None, wanted: str | None) -> bool:
    if not wanted:
        return True
    if not voice_language:
        return False
    a = voice_language.replace("_", "-").casefold()
    b = wanted.replace("_", "-").casefold()
    return a == b or a.split("-")[0] == b.split("-")[0]


class GoogleVoiceCatalog(_SettingsVoiceCatalog):
    """Cloud Text-to-Speech voices.list; Dograh streams Chirp 3 HD voices."""

    name = "Google"
    # Either an API key or a service account works, so no key is required here.
    auth_header = None

    async def voices(self, client, query):
        # https://cloud.google.com/text-to-speech/docs/reference/rest/v1/voices/list
        location = self.settings.get("location") or "global"
        host = (
            "texttospeech.googleapis.com"
            if location in ("global", "")
            else f"{location}-texttospeech.googleapis.com"
        )
        headers = {}
        if self.settings.get("credentials"):
            from api.services.configuration.model_catalog import _vertex_token

            token = await asyncio.to_thread(_vertex_token, self.settings["credentials"])
            headers["Authorization"] = f"Bearer {token}"
        elif self.api_key:
            headers["x-goog-api-key"] = self.api_key
        else:
            raise ValueError("No Google credentials")
        params = {"languageCode": query.language} if query.language else None
        response = await client.get(
            f"https://{host}/v1/voices", headers=headers, params=params
        )
        response.raise_for_status()
        voices = []
        for entry in response.json().get("voices", []):
            name = entry.get("name", "")
            if "Chirp3-HD" not in name:
                continue
            languages = entry.get("languageCodes") or []
            voices.append(
                VoiceInfo(
                    voice_id=name,
                    name=name.rsplit("-", 1)[-1],
                    description=f"{', '.join(languages)} • Chirp 3 HD",
                    gender=(entry.get("ssmlGender") or "").lower() or None,
                    language=next(iter(languages), None),
                )
            )
        return voices


class AzureSpeechVoiceCatalog(_SettingsVoiceCatalog):
    name = "Azure Speech"
    auth_header = "Ocp-Apim-Subscription-Key"

    async def voices(self, client, query):
        # https://learn.microsoft.com/azure/ai-services/speech-service/rest-text-to-speech#get-a-list-of-voices
        region = str(self.settings.get("region") or "eastus")
        if not region.replace("-", "").isalnum():
            raise ValueError("Invalid Azure region")
        data = await self.get(
            client,
            url=f"https://{region}.tts.speech.microsoft.com/cognitiveservices/voices/list",
        )
        voices = []
        for entry in data:
            locale = entry.get("Locale")
            if not _language_matches(locale, query.language):
                continue
            voices.append(
                VoiceInfo(
                    voice_id=entry["ShortName"],
                    name=entry.get("DisplayName") or entry["ShortName"],
                    description=" • ".join(
                        filter(None, (entry.get("LocaleName"), entry.get("VoiceType")))
                    )
                    or None,
                    gender=(entry.get("Gender") or "").lower() or None,
                    language=locale,
                )
            )
        return voices


class InworldVoiceCatalog(VoiceCatalog):
    name = "Inworld"
    base_url = "https://api.inworld.ai"
    path = "/voices/v1/voices"
    auth_header = "Authorization"
    auth_prefix = "Basic "

    async def voices(self, client, query):
        # https://docs.inworld.ai/api-reference/voiceAPI/voiceservice/list-voices
        params = {"pageSize": 200}
        if query.language:
            base = query.language.replace("_", "-").split("-")[0]
            params["filter"] = f'lang_code="{base}"'
        voices = []
        seen = set()
        for _ in range(50):
            page = await self.get(client, params)
            for entry in page.get("voices", []):
                tags = entry.get("tags") or []
                voices.append(
                    VoiceInfo(
                        voice_id=entry["voiceId"],
                        name=entry.get("displayName") or entry["voiceId"],
                        description=entry.get("description"),
                        gender=entry.get("gender")
                        or next(
                            (t for t in tags if t in ("male", "female", "neutral")),
                            None,
                        ),
                        language=entry.get("languageCode") or entry.get("langCode"),
                    )
                )
            token = page.get("nextPageToken")
            if not token:
                break
            params["pageToken"] = _next_cursor(token, seen)
        return voices


class SmallestVoiceCatalog(VoiceCatalog):
    name = "Smallest AI"
    auth_header = "Authorization"
    auth_prefix = "Bearer "
    languages: ClassVar[dict[str, str]] = {
        "english": "en", "hindi": "hi", "tamil": "ta", "telugu": "te",
        "kannada": "kn", "malayalam": "ml", "marathi": "mr", "bengali": "bn",
        "gujarati": "gu", "punjabi": "pa", "odia": "or", "arabic": "ar",
        "chinese": "zh", "mandarin": "zh", "indonesian": "id", "japanese": "ja",
        "korean": "ko", "malay": "ms", "turkish": "tr", "vietnamese": "vi",
        "german": "de", "spanish": "es", "french": "fr", "italian": "it",
        "dutch": "nl", "swedish": "sv", "portuguese": "pt", "russian": "ru",
        "greek": "el", "finnish": "fi", "norwegian": "no", "polish": "pl",
        "hebrew": "he",
    }  # fmt: skip

    async def voices(self, client, query):
        # https://docs.smallest.ai/api-reference/models/text-to-speech/get-waves-voices
        pool = (
            "lightning-v3.1"
            if query.model == "lightning_v3.1"
            else "lightning-v3.1-pro"
        )
        data = await self.get(
            client, url=f"https://api.smallest.ai/waves/v1/{pool}/get_voices"
        )
        voices = []
        for entry in data.get("voices", []):
            tags = entry.get("tags") or {}
            codes = [
                self.languages.get(lang, lang) for lang in tags.get("language") or []
            ]
            if query.language and not any(
                _language_matches(code, query.language) for code in codes
            ):
                continue
            voices.append(
                VoiceInfo(
                    voice_id=entry["voiceId"],
                    name=entry.get("displayName") or entry["voiceId"],
                    description=", ".join(tags.get("usecases") or []) or None,
                    accent=tags.get("accent"),
                    gender=tags.get("gender"),
                    language=next(iter(codes), None),
                )
            )
        return voices


class MiniMaxVoiceCatalog(VoiceCatalog):
    name = "MiniMax"
    base_url = "https://api.minimax.io"
    path = "/v1/get_voice"
    auth_header = "Authorization"
    auth_prefix = "Bearer "

    def __init__(self, api_key: str | None, base_url: str | None):
        # The connection stores the synthesis URL (…/v1/t2a_v2); voices live on
        # the same host.
        host = urlparse(base_url).netloc if base_url and "://" in base_url else None
        super().__init__(api_key, f"https://{host}" if host else None)

    async def voices(self, client, query):
        # https://platform.minimax.io/docs/api-reference/voice-management-get
        response = await client.post(
            self.url, headers=self.headers, json={"voice_type": "all"}
        )
        response.raise_for_status()
        data = response.json()
        voices = []
        for group in ("system_voice", "voice_cloning", "voice_generation"):
            for entry in data.get(group) or []:
                voice_id = entry.get("voice_id")
                if not voice_id:
                    continue
                description = entry.get("description")
                if isinstance(description, list):
                    description = " ".join(map(str, description))
                voices.append(
                    VoiceInfo(
                        voice_id=voice_id,
                        name=entry.get("voice_name") or voice_id.replace("_", " "),
                        description=description or None,
                        language=voice_id.split("_", 1)[0]
                        if group == "system_voice"
                        else None,
                    )
                )
        return voices


class CambVoiceCatalog(VoiceCatalog):
    name = "Camb.ai"
    base_url = "https://client.camb.ai"
    path = "/apis/list-voices"
    auth_header = "x-api-key"

    async def voices(self, client, query):
        # https://docs.camb.ai/api-reference/endpoint/list-voices
        data = await self.get(client)
        entries = data if isinstance(data, list) else data.get("voices", [])
        voices = []
        for entry in entries:
            language = entry.get("language")
            if not _language_matches(
                str(language) if language else None, query.language
            ):
                continue
            voices.append(
                VoiceInfo(
                    voice_id=str(entry["id"]),
                    name=entry.get("voice_name") or str(entry["id"]),
                    description=entry.get("description"),
                    gender={1: "male", 2: "female"}.get(entry.get("gender")),
                    language=str(language) if language else None,
                )
            )
        return voices


class SpeechifyVoiceCatalog(VoiceCatalog):
    name = "Speechify"
    base_url = "https://api.speechify.ai"
    path = "/v1/voices"
    auth_header = "Authorization"
    auth_prefix = "Bearer "

    async def voices(self, client, query):
        # https://docs.speechify.ai/api-reference/api-reference/tts/voices/list
        params = {}
        entries = []
        seen = set()
        for _ in range(50):
            page = await self.get(client, params or None)
            entries.extend(page if isinstance(page, list) else page.get("voices", []))
            if isinstance(page, list) or not page.get("has_more"):
                break
            params["cursor"] = _next_cursor(page.get("next_cursor"), seen)

        def model_of(entry):
            return next(
                (m for m in entry.get("models") or [] if m.get("name") == query.model),
                None,
            )

        # Only filter by model when the API names it; otherwise show every voice.
        by_model = bool(query.model) and any(model_of(e) for e in entries)
        voices = []
        for entry in entries:
            if by_model:
                model = model_of(entry)
                if model is None:
                    continue
                locales = [lang.get("locale") for lang in model.get("languages") or []]
                if query.language and not any(
                    _language_matches(loc, query.language) for loc in locales
                ):
                    continue
            voices.append(
                VoiceInfo(
                    voice_id=entry["id"],
                    name=entry.get("display_name") or entry["id"],
                    gender=entry.get("gender")
                    if entry.get("gender") != "not_specified"
                    else None,
                    language=entry.get("locale"),
                    preview_url=entry.get("preview_audio"),
                )
            )
        return voices


class MurfVoiceCatalog(VoiceCatalog):
    name = "Murf"
    base_url = "https://api.murf.ai"
    path = "/v1/speech/voices"
    auth_header = "api-key"

    def __init__(self, api_key: str | None, base_url: str | None):
        # The connection's base_url is the regional synthesis host; the voice
        # list is only served from api.murf.ai.
        super().__init__(api_key, None)

    async def voices(self, client, query):
        # https://murf.ai/api/docs/api-reference/voices/get-voices
        # Dograh streams with Falcon, so list the Falcon voices.
        data = await self.get(client, {"model": "falcon-2.1"})
        voices = []
        for entry in data if isinstance(data, list) else []:
            locales = list((entry.get("supportedLocales") or {}).keys()) or [
                entry.get("locale")
            ]
            if query.language and not any(
                _language_matches(loc, query.language) for loc in locales
            ):
                continue
            voices.append(
                VoiceInfo(
                    voice_id=entry["voiceId"],
                    name=entry.get("displayName") or entry["voiceId"],
                    description=entry.get("displayLanguage"),
                    accent=entry.get("accent"),
                    gender=(entry.get("gender") or "").lower() or None,
                    language=entry.get("locale"),
                )
            )
        return voices


class UltravoxVoiceCatalog(VoiceCatalog):
    name = "Ultravox"
    base_url = "https://api.ultravox.ai"
    path = "/api/voices"
    auth_header = "X-API-Key"
    server_filters = frozenset({"q"})

    async def voices(self, client, query):
        # https://docs.ultravox.ai/api-reference/voices/voices-list
        params = {"pageSize": 200}
        if query.language:
            params["primaryLanguage"] = query.language.replace("_", "-").split("-")[0]
        if query.q:
            params["search"] = query.q
        voices = []
        url = self.url
        for _ in range(50):
            page = await self.get(client, params, url=url)
            for entry in page.get("results", []):
                voices.append(
                    VoiceInfo(
                        voice_id=entry["voiceId"],
                        name=entry.get("name") or entry["voiceId"],
                        description=entry.get("description"),
                        language=entry.get("primaryLanguage"),
                        preview_url=entry.get("previewUrl"),
                    )
                )
            next_url = page.get("next")
            if not next_url or not str(next_url).startswith(f"{self.base_url}/"):
                break
            url, params = next_url, None
        return voices


VOICE_CATALOGS: dict[str, type[VoiceCatalog]] = {
    "elevenlabs": ElevenLabsVoiceCatalog,
    "cartesia": CartesiaVoiceCatalog,
    "deepgram": DeepgramVoiceCatalog,
    "rime": RimeVoiceCatalog,
    "sarvam": SarvamVoiceCatalog,
    "google": GoogleVoiceCatalog,
    "azure_speech": AzureSpeechVoiceCatalog,
    "inworld": InworldVoiceCatalog,
    "smallest": SmallestVoiceCatalog,
    "minimax": MiniMaxVoiceCatalog,
    "camb": CambVoiceCatalog,
    "speechify": SpeechifyVoiceCatalog,
    "murf": MurfVoiceCatalog,
    "ultravox_realtime": UltravoxVoiceCatalog,
}


def create_voice_catalog(
    provider: str,
    *,
    api_key: str | None,
    base_url: str | None,
    settings: dict | None = None,
) -> VoiceCatalog:
    catalog_type = VOICE_CATALOGS[provider]
    if getattr(catalog_type, "uses_settings", False):
        return catalog_type(api_key=api_key, base_url=base_url, settings=settings)
    return catalog_type(api_key=api_key, base_url=base_url)
