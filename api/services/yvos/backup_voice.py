"""A second voice provider that takes over when the first one fails mid-call.

Without this, a call whose voice provider stops working goes silent or ends.
With it, the reply being spoken is finished by the backup provider and the
backup speaks for the rest of that call. It does not switch back, so the caller
hears at most one change of voice. The next call starts on the main provider.

Turning it on needs no new setting: save a model setup named "Backup voice" on
the Models page. Only its voice is used. A workspace uses its own such setup;
a customer workspace that runs on our shared keys uses the one in the
platform's workspace. ``YVOS_BACKUP_VOICE=false`` switches the feature off.

How it works: the call keeps its original voice service, which still owns the
order of the audio, the transcript and interruptions. ``attach`` only gives
that one object extra behaviour, and until something fails it passes everything
through. The backup is not created or connected before it is needed.

Counted as a failure:

* the provider reports an error, or drops the connection, while part of a reply
  is still unspoken;
* a complete reply has been sent and no sound came back within
  ``FIRST_AUDIO_TIMEOUT`` seconds;
* the provider refuses us for good (a wrong key, no credit).

A connection that drops while nobody is being spoken to is not a failure: the
service reconnects by itself, as before. If the backup fails as well, it is
dropped for that call and the original error is handled as it always was.
"""

from __future__ import annotations

import asyncio
import re
import time
from collections import deque
from collections.abc import AsyncGenerator, Callable
from dataclasses import dataclass, field, replace
from functools import cache, partial
from types import SimpleNamespace
from typing import Any

from loguru import logger
from pipecat.frames.frames import (
    BotStartedSpeakingFrame,
    BotStoppedSpeakingFrame,
    ControlFrame,
    ErrorFrame,
    Frame,
    InterruptionFrame,
    MetricsFrame,
    StartFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    TTSStartedFrame,
    TTSStoppedFrame,
)
from pipecat.metrics.metrics import TTSUsageMetricsData
from pipecat.pipeline.pipeline import PipelineSink, PipelineSource
from pipecat.processors.frame_processor import FrameDirection, FrameProcessorSetup
from pipecat.services.tts_service import TTSService
from pipecat.utils.context.word_timestamp_tracker import WordTimestamp
from pipecat.utils.errors import ErrorCategory, classify_http_exception

from api.db import db_client
from api.db.yvos_client import yvos_db
from api.services.configuration.model_connections import resolve_model_configuration
from api.services.configuration.registry import ServiceProviders
from api.services.pipecat.sarvam_multilingual_tts import detect_sarvam_language
from api.services.pipecat.service_factory import create_tts_service
from api.services.yvos import config

SETUP_NAME = "backup voice"
# Silence after a complete reply was sent before the provider is given up on.
# Healthy providers answer in about 0.3 to 1.1 seconds.
FIRST_AUDIO_TIMEOUT = 3.0
# How long the backup may stay silent before it counts as failed too.
BACKUP_AUDIO_TIMEOUT = 5.0
# Average speaking speed, to tell how much of a cut-off reply was heard.
CHARS_PER_SECOND = 14
LOOKUP_TIMEOUT = 2.0
LOOKUP_TTL = 60.0


class BackupVoiceError(Exception):
    """The backup provider could not speak."""


# ---------------------------------------------------------------------- #
# the backup provider
# ---------------------------------------------------------------------- #
@dataclass
class _Done(ControlFrame):
    """Follows one text through the backup, behind the last of its audio."""


class _BackupSpeaker:
    """Runs a voice service on its own and hands back the audio of one text."""

    def __init__(self, tts: TTSService, on_metrics: Callable[[MetricsFrame], Any]):
        self._tts = tts
        self._on_metrics = on_metrics
        self._out: asyncio.Queue[TTSAudioRawFrame | ErrorFrame | _Done] = (
            asyncio.Queue()
        )
        self._contexts: set[str | None] = set()
        self._stale: set[str | None] = set()
        self._source = PipelineSource(self._receive)
        self._sink = PipelineSink(self._receive)
        self._source.link(tts)
        tts.link(self._sink)

    async def start(self, setup: FrameProcessorSetup) -> None:
        # The call's observers follow the main voice service only.
        internal = replace(setup, observer=None)
        for processor in (self._source, self._tts, self._sink):
            await processor.setup(internal)
        await self._source.queue_frame(StartFrame())

    async def close(self) -> None:
        for processor in (self._source, self._tts, self._sink):
            await processor.cleanup()

    async def speak(self, text: str) -> AsyncGenerator[TTSAudioRawFrame, None]:
        if not self._tts.is_usable:
            raise BackupVoiceError("the backup provider refused the connection")
        # Audio still arriving for an interrupted text must not be heard.
        self._stale, self._contexts = self._stale | self._contexts, set()
        self._out = asyncio.Queue()
        done = _Done()
        finished = heard = False
        await self._tts.queue_frame(TTSSpeakFrame(text, append_to_context=False))
        await self._tts.queue_frame(done)
        try:
            while True:
                try:
                    item = await asyncio.wait_for(self._out.get(), BACKUP_AUDIO_TIMEOUT)
                except TimeoutError:
                    raise BackupVoiceError("no audio from the backup") from None
                if isinstance(item, ErrorFrame):
                    raise BackupVoiceError(item.error)
                if isinstance(item, TTSAudioRawFrame):
                    heard = True
                    yield item
                elif item is done:
                    finished = True
                    if not heard:
                        raise BackupVoiceError("no audio from the backup")
                    return
        finally:
            if not finished:
                await self._tts.queue_frame(InterruptionFrame())

    async def _receive(self, frame: Frame, direction: FrameDirection) -> None:
        if isinstance(frame, TTSAudioRawFrame):
            if frame.context_id not in self._stale:
                self._contexts.add(frame.context_id)
                self._out.put_nowait(frame)
        elif isinstance(frame, (ErrorFrame, _Done)):
            self._out.put_nowait(frame)
        elif isinstance(frame, MetricsFrame):
            await self._on_metrics(frame)
        # Some services wait for the transport to say when playback starts and
        # ends. Nothing plays here, so both follow the audio.
        elif isinstance(frame, TTSStartedFrame):
            await self._tts.queue_frame(
                BotStartedSpeakingFrame(), FrameDirection.UPSTREAM
            )
        elif isinstance(frame, TTSStoppedFrame):
            await self._tts.queue_frame(
                BotStoppedSpeakingFrame(), FrameDirection.UPSTREAM
            )


# ---------------------------------------------------------------------- #
# the call's voice service
# ---------------------------------------------------------------------- #
# Queued in a reply, in order with its other frames: speak what is pending.
_SPEAK = object()


@dataclass
class _Reply:
    """What was sent to the provider for one audio context, and what came back."""

    pending: list[str] = field(default_factory=list)
    audio_seconds: float = 0.0
    # All text of the reply has been sent, since this moment.
    completed_at: float | None = None
    # A request that has not been answered yet was made at this moment.
    requested_at: float | None = None
    # The end of the audio is queued.
    ended: bool = False
    # The connection closed under the reply, or was closed by us on purpose.
    dropped: bool = False
    excused: bool = False
    stream: AsyncGenerator[Frame, None] | None = None
    finish: bool = False
    tail: deque = field(default_factory=deque)

    def unspoken(self) -> list[str]:
        """The texts that were not heard. One cut off part-way is said again."""
        heard = self.audio_seconds * CHARS_PER_SECOND
        position, out = 0.0, []
        for text in self.pending:
            if heard < position + 0.8 * len(text):
                out.append(text)
            position += len(text)
        return [text for text in out if _speakable(text)]


@dataclass
class _State:
    factory: Callable[[], TTSService]
    on_switched: Callable[[str], Any] | None
    prepare: Callable[[TTSService, str], None] | None
    first_audio_timeout: float
    replies: dict[str, _Reply] = field(default_factory=dict)
    failed: bool = False
    given_up: bool = False
    switched: bool = False
    reason: str = ""
    error: ErrorFrame | None = None
    permanent: bool = False
    speaker: _BackupSpeaker | None = None
    backup: TTSService | None = None
    setup: FrameProcessorSetup | None = None
    # A close or a silent reply that we know is not a failure.
    deliberate: bool = False
    request: asyncio.Timeout | None = None


def _speakable(text: str) -> bool:
    return any(character.isalnum() for character in text)


@cache
def _with_backup_voice(kind: type[TTSService]) -> type[TTSService]:
    """The class of a voice service, extended with a backup."""

    class WithBackupVoice(kind):
        _yvos: _State

        # -- lifecycle ------------------------------------------------------- #
        async def setup(self, setup: FrameProcessorSetup):
            self._yvos.setup = setup
            await super().setup(setup)

        async def cleanup(self):
            await super().cleanup()
            await self._close_backup()

        async def _close_backup(self):
            speaker, self._yvos.speaker = self._yvos.speaker, None
            if speaker:
                try:
                    await speaker.close()
                except Exception as e:  # noqa: BLE001 - closing must not hurt the call
                    logger.warning(f"{self} closing the backup voice failed: {e}")

        # -- noticing a failure ---------------------------------------------- #
        async def _fail(self, reason: str, error: ErrorFrame | None, permanent=False):
            state = self._yvos
            if state.failed or state.given_up:
                return
            state.failed = True
            state.reason, state.error, state.permanent = reason, error, permanent
            logger.warning(f"{self} voice provider failed, using the backup: {reason}")
            for context_id in self.get_audio_contexts():
                if context_id in state.replies:
                    await self._audio_context_manager.append(context_id, _SPEAK)
            if state.request:
                # Stop waiting for a request that may never be answered.
                state.request.reschedule(asyncio.get_running_loop().time())

        async def push_error_frame(
            self, error: ErrorFrame, force_treat_as_permanent: bool = False
        ):
            state = self._yvos
            if state.given_up or error.processor not in (None, self):
                await super().push_error_frame(
                    error, force_treat_as_permanent=force_treat_as_permanent
                )
                return
            category = error.category
            if category is None and error.exception:
                category = self._classify_error(
                    error.exception
                ) or classify_http_exception(error.exception)
            permanent = force_treat_as_permanent or bool(
                category and category.is_permanent
            )
            if category is not ErrorCategory.APPLICATION:
                if state.failed:
                    logger.debug(f"{self} error after switching voices: {error.error}")
                    return
                if permanent or (not state.deliberate and self._reply_cut_short()):
                    await self._fail(str(error.error), error, permanent)
                    return
            await super().push_error_frame(
                error, force_treat_as_permanent=force_treat_as_permanent
            )

        def _reply_cut_short(self) -> bool:
            replies = self._yvos.replies
            return any(
                context_id in replies
                and not replies[context_id].ended
                and replies[context_id].unspoken()
                for context_id in self.get_audio_contexts()
            )

        async def _record_context_audio_outcome(self, context_id, received_audio):
            # A reply that ends silent is judged in _next_audio_context_item. The
            # report made here is passed on as before.
            self._yvos.deliberate, before = True, self._yvos.deliberate
            try:
                await super()._record_context_audio_outcome(context_id, received_audio)
            finally:
                self._yvos.deliberate = before

        async def _close_connection_contexts(self):
            state = self._yvos
            if state.failed:
                # The old connection no longer matters to the replies being spoken.
                return
            for context_id in self.get_audio_contexts():
                reply = state.replies.get(context_id)
                if reply and not reply.ended:
                    reply.excused = state.deliberate
                    reply.dropped = not state.deliberate
            await super()._close_connection_contexts()

        async def _connect(self):
            # An interruption reopens the connection; a failed one stays closed.
            if not self._yvos.failed:
                await super()._connect()

        async def _handle_interruption(self, frame, direction):
            self._yvos.deliberate, before = True, self._yvos.deliberate
            try:
                await super()._handle_interruption(frame, direction)
            finally:
                self._yvos.deliberate = before

        async def _interrupt_audio_contexts(self):
            await super()._interrupt_audio_contexts()
            open_contexts = self.get_audio_contexts()
            for context_id in list(self._yvos.replies):
                if context_id not in open_contexts:
                    del self._yvos.replies[context_id]

        async def _update_settings(self, delta):
            self._yvos.deliberate, before = True, self._yvos.deliberate
            try:
                return await super()._update_settings(delta)
            finally:
                self._yvos.deliberate = before

        # -- sending text ---------------------------------------------------- #
        async def run_tts(
            self, text: str, context_id: str
        ) -> AsyncGenerator[Frame | None, None]:
            state = self._yvos
            if state.given_up:
                async for frame in super().run_tts(text, context_id):
                    yield frame
                return

            reply = state.replies.setdefault(context_id, _Reply())
            reply.pending.append(text)
            if not state.failed:
                answered = False
                reply.requested_at = time.monotonic()
                frames = super().run_tts(text, context_id)
                while not state.failed:
                    try:
                        async with asyncio.timeout(None) as state.request:
                            frame = await anext(frames)
                    except StopAsyncIteration:
                        break
                    except TimeoutError:
                        if state.failed:
                            break
                        raise
                    finally:
                        state.request = None
                    if isinstance(frame, ErrorFrame):
                        await self._fail(str(frame.error), frame)
                        break
                    answered = answered or isinstance(frame, TTSAudioRawFrame)
                    yield frame
                await frames.aclose()
                reply.requested_at = None
                if not state.failed:
                    if answered:
                        # The provider answers request by request: this is spoken.
                        reply.pending.remove(text)
                        reply.audio_seconds = 0.0
                    return
            if state.given_up:
                return
            if not self.audio_context_available(context_id):
                await self.create_audio_context(context_id)
                await self.append_to_audio_context(
                    context_id, TTSStartedFrame(context_id=context_id)
                )
            await self._audio_context_manager.append(context_id, _SPEAK)

        async def append_to_audio_context(self, context_id, frame):
            state = self._yvos
            if not state.given_up:
                if state.failed and (
                    frame is None
                    or isinstance(
                        frame,
                        (TTSAudioRawFrame, TTSStoppedFrame, WordTimestamp, ErrorFrame),
                    )
                ):
                    # Late answers of the failed provider.
                    return
                reply = state.replies.get(context_id)
                if reply and frame is None:
                    reply.ended = True
                elif reply and isinstance(frame, TTSAudioRawFrame):
                    reply.audio_seconds += len(frame.audio) / (
                        2 * frame.num_channels * frame.sample_rate
                    )
            await super().append_to_audio_context(context_id, frame)

        async def remove_active_audio_context(self):
            if not self._yvos.failed:
                await super().remove_active_audio_context()

        async def on_turn_context_completed(self):
            state, context_id = self._yvos, self._turn_context_id
            if context_id in state.replies:
                state.replies[context_id].completed_at = time.monotonic()
            if not state.failed:
                await super().on_turn_context_completed()
                return
            if context_id and self.audio_context_available(context_id):
                for item in (TTSStoppedFrame(context_id=context_id), None):
                    await self._audio_context_manager.append(context_id, item)
                if context_id in state.replies:
                    state.replies[context_id].ended = True
            self._turn_context_id = None

        # -- playing audio --------------------------------------------------- #
        async def _next_audio_context_item(self, context_id: str):
            state = self._yvos
            while True:
                reply = state.replies.get(context_id)
                if reply and reply.tail:
                    return reply.tail.popleft()
                if reply and reply.stream:
                    try:
                        return await anext(reply.stream)
                    except StopAsyncIteration:
                        reply.stream = None
                        if reply.finish or (reply.completed_at and not reply.ended):
                            # Nothing else will end this reply.
                            reply.tail.extend(
                                [TTSStoppedFrame(context_id=context_id), None]
                            )
                        continue

                item = await super()._next_audio_context_item(context_id)
                reply = state.replies.get(context_id)
                if item is _SPEAK:
                    if reply and state.failed:
                        reply.stream = self._speak_with_backup(context_id, reply)
                    continue
                if item is not None or reply is None or state.given_up:
                    return item

                # The reply ended, or nothing came for a while.
                unspoken = reply.unspoken()
                if not unspoken or reply.excused:
                    return None
                if not state.failed:
                    if not reply.ended and not reply.dropped:
                        # A reply still being written is no reason for alarm:
                        # some providers wait for its end before they speak.
                        since = reply.completed_at or reply.requested_at
                        if reply.audio_seconds or since is None:
                            return None
                        waited = time.monotonic() - since
                        if waited < state.first_audio_timeout * 0.98:
                            continue
                        await self._fail(f"no audio within {waited:.1f} s", None)
                    elif reply.dropped:
                        await self._fail("the connection closed during a reply", None)
                    elif not reply.audio_seconds:
                        await self._fail("the provider answered without audio", None)
                    else:
                        return None
                elif not reply.ended:
                    return None
                reply.finish = True
                reply.stream = self._speak_with_backup(context_id, reply)

        async def _end_audio_context(self, context_id, playback):
            await super()._end_audio_context(context_id, playback)
            self._yvos.replies.pop(context_id, None)

        # -- the backup speaks ----------------------------------------------- #
        async def _speak_with_backup(
            self, context_id: str, reply: _Reply
        ) -> AsyncGenerator[Frame, None]:
            reply.pending = reply.unspoken()
            reply.audio_seconds = 0.0
            while reply.pending:
                try:
                    async for frame in self._backup_audio(reply.pending[0]):
                        frame.context_id = context_id
                        yield frame
                except BackupVoiceError as e:
                    reply.pending.clear()
                    await self._give_up(e)
                    return
                reply.pending.pop(0)

        async def _backup_audio(
            self, text: str
        ) -> AsyncGenerator[TTSAudioRawFrame, None]:
            state = self._yvos
            for attempt in (1, 2):
                heard = False
                try:
                    if state.speaker is None:
                        await self._start_backup()
                    if state.prepare:
                        state.prepare(state.backup, text)
                    async for frame in state.speaker.speak(text):
                        heard = True
                        self._note_switch()
                        yield frame
                    return
                except Exception as e:  # noqa: BLE001 - any provider error counts
                    logger.warning(
                        f"{self} backup voice failed (attempt {attempt}): {e}"
                    )
                    await self._close_backup()
                    if heard:
                        return
                    if attempt == 2:
                        raise BackupVoiceError(str(e)) from e

        async def _start_backup(self):
            state = self._yvos
            state.backup = state.factory()
            state.speaker = _BackupSpeaker(state.backup, self._count_backup_usage)
            await state.speaker.start(state.setup)

        async def _count_backup_usage(self, frame: MetricsFrame):
            usage = [
                data for data in frame.data if isinstance(data, TTSUsageMetricsData)
            ]
            if usage:
                await self.push_frame(MetricsFrame(data=usage))

        def _note_switch(self):
            state = self._yvos
            if not state.switched:
                state.switched = True
                if state.on_switched:
                    state.on_switched(state.reason)

        async def _give_up(self, reason: Exception):
            """Neither provider works: carry on as if there were no backup."""
            state = self._yvos
            state.failed, state.given_up = False, True
            logger.error(
                f"{self} both voice providers failed: {state.reason}; {reason}"
            )
            await super().push_error_frame(
                state.error or ErrorFrame(error=f"TTS failed: {state.reason}"),
                force_treat_as_permanent=state.permanent,
            )

    # Logs, metrics and error reports go by the name of the original class.
    WithBackupVoice.__name__ = kind.__name__
    WithBackupVoice.__qualname__ = kind.__qualname__
    WithBackupVoice.__module__ = kind.__module__
    return WithBackupVoice


def attach(
    tts: TTSService,
    factory: Callable[[], TTSService],
    *,
    on_switched: Callable[[str], Any] | None = None,
    prepare: Callable[[TTSService, str], None] | None = None,
    first_audio_timeout: float = FIRST_AUDIO_TIMEOUT,
) -> None:
    """Give this one voice service a backup, built by ``factory`` when needed."""
    tts._yvos = _State(
        factory=factory,
        on_switched=on_switched,
        prepare=prepare,
        first_audio_timeout=first_audio_timeout,
    )
    tts.__class__ = _with_backup_voice(type(tts))


# ---------------------------------------------------------------------- #
# choosing the backup
# ---------------------------------------------------------------------- #
_GOOGLE_VOICE = re.compile(r"^[a-z]{2,3}-[A-Z]{2}-(Chirp3-HD-.+)$")
_GOOGLE_INDIC = {
    "bn-IN",
    "gu-IN",
    "hi-IN",
    "kn-IN",
    "ml-IN",
    "mr-IN",
    "pa-IN",
    "ta-IN",
    "te-IN",
}


def google_voice_for(text: str, voice: str, language: str) -> tuple[str, str]:
    """The same Chirp 3 HD speaker, in the language ``text`` is written in.

    Google names a voice per language ("hi-IN-Chirp3-HD-Aoede"), so an agent
    that answers in Gujarati or Tamil needs that language's name of the voice.
    """
    match = _GOOGLE_VOICE.match(voice or "")
    spoken = detect_sarvam_language(text)
    if not match or spoken not in _GOOGLE_INDIC:
        return voice, language
    return f"{spoken}-{match.group(1)}", spoken


def _google_prepare(voice: str, language: str, tts: TTSService, text: str) -> None:
    tts._settings.voice, tts._settings.language = google_voice_for(
        text, voice, language
    )


_lookups: dict[int, tuple[float, Any]] = {}


def forget() -> None:
    _lookups.clear()


async def _named_setup(organization_id: int) -> str | None:
    for row in await db_client.list_named_model_configurations(organization_id):
        if row.name.strip().lower() == SETUP_NAME:
            return row.uuid
    return None


async def _find_backup(organization_id: int) -> Any:
    owner, uuid = organization_id, await _named_setup(organization_id)
    platform = config.platform_keys_org_id()
    if uuid is None and platform and platform != organization_id:
        # Ours is for customers who run on our keys. Others chose their own
        # providers, so their calls are not sent to another one.
        if await yvos_db.list_platform_connections(organization_id):
            owner, uuid = platform, await _named_setup(platform)
    if uuid is None:
        return None
    resolved = await resolve_model_configuration(
        owner, workflow_override={"model_configuration_uuid": uuid}
    )
    return resolved.effective.tts


async def _backup_for(organization_id: int) -> Any:
    cached = _lookups.get(organization_id)
    if cached and cached[0] > time.monotonic():
        return cached[1]
    async with asyncio.timeout(LOOKUP_TIMEOUT):
        backup = await _find_backup(organization_id)
    _lookups[organization_id] = (time.monotonic() + LOOKUP_TTL, backup)
    return backup


async def enable(runtime: Any, *, organization_id: int, audio_config: Any) -> None:
    """Give an agent's voice a backup when one is set up. Never fails a call."""
    try:
        tts = runtime.tts
        if not config.backup_voice_enabled() or not isinstance(tts, TTSService):
            return
        if hasattr(tts, "_yvos"):
            return
        backup = await _backup_for(organization_id)
        if backup is None or backup.provider == runtime.user_config.tts.provider:
            return

        def switched(reason: str) -> None:
            runtime.runtime_configuration["tts_backup"] = {
                "provider": str(getattr(backup.provider, "value", backup.provider)),
                "model": backup.model,
                "reason": reason[:300],
            }

        prepare = None
        if backup.provider == ServiceProviders.GOOGLE:
            prepare = partial(_google_prepare, backup.voice, backup.language)
        attach(
            tts,
            lambda: create_tts_service(
                SimpleNamespace(tts=backup),
                audio_config,
                organization_id=organization_id,
            ),
            on_switched=switched,
            prepare=prepare,
        )
    except Exception as e:  # noqa: BLE001 - a call must start without a backup too
        logger.warning(f"[yvos backup voice] not available for this call: {e!r}")
