"""YourVoiceOS (fork): a call keeps talking when its voice provider fails.

The primary voice in these tests is the real Sarvam service talking to a local
WebSocket server that can be told to misbehave the way a provider does. The
backup is a small in-process service, so what the caller would hear can be told
apart by the value of the audio samples.
"""

from __future__ import annotations

import asyncio
import base64
import json
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest
from pipecat.frames.frames import (
    ErrorFrame,
    Frame,
    InterruptionFrame,
    LLMFullResponseEndFrame,
    LLMFullResponseStartFrame,
    LLMTextFrame,
    MetricsFrame,
    TTSAudioRawFrame,
    TTSSpeakFrame,
    TTSStartedFrame,
    TTSStoppedFrame,
    TTSTextFrame,
)
from pipecat.metrics.metrics import TTSUsageMetricsData
from pipecat.pipeline.pipeline import Pipeline
from pipecat.pipeline.worker import PipelineParams
from pipecat.processors.frame_processor import FrameDirection, FrameProcessor
from pipecat.services.cartesia.tts import CartesiaTTSService
from pipecat.services.sarvam.tts import SarvamTTSService
from pipecat.services.settings import TTSSettings
from pipecat.services.tts_service import TTSService
from pipecat.workers.runner import WorkerRunner
from websockets.asyncio.server import serve

from api.services.configuration.registry import (
    REGISTRY,
    GoogleTTSConfiguration,
    SarvamTTSConfiguration,
    ServiceType,
)
from api.services.pipecat.audio_config import AudioConfig
from api.services.pipecat.pipeline_worker import DograhPipelineWorker
from api.services.pipecat.service_factory import create_tts_service
from api.services.yvos import backup_voice
from api.tests.test_model_language_matrix import FAKE_CREDENTIALS, _cases

RATE = 8000
PRIMARY = b"\x01\x00"
BACKUP = b"\x02\x00"
# Seconds of audio the fake Sarvam speaks per character, the speed the backup
# assumes when it works out how much of a reply was heard.
PER_CHAR = 1 / 14


class FakeSarvam:
    """Sarvam's streaming protocol, with a switch for each way it can fail."""

    def __init__(self):
        self.mode = "ok"
        self.texts: list[str] = []
        self.connections = 0
        self.rate = 0
        self.url = ""

    async def handle(self, ws):
        self.connections += 1
        pending = ""
        async for raw in ws:
            message = json.loads(raw)
            if message["type"] == "config":
                self.rate = int(message["data"]["speech_sample_rate"])
            elif message["type"] == "text":
                self.texts.append(message["data"]["text"])
                pending += message["data"]["text"]
            elif message["type"] == "flush":
                text, pending = pending, ""
                await self.speak(ws, text)

    async def audio(self, ws, seconds):
        data = base64.b64encode(PRIMARY * int(self.rate * seconds)).decode()
        await ws.send(json.dumps({"type": "audio", "data": {"audio": data}}))

    async def speak(self, ws, text):
        if self.mode == "silent":
            return
        if self.mode == "error":
            await ws.send(
                json.dumps({"type": "error", "data": {"message": "Internal error"}})
            )
            return
        if self.mode == "drop":
            await ws.close(1011, "server error")
            return
        if self.mode == "half":
            # The first sentence is heard, then the provider goes away.
            await self.audio(ws, len(text) / 2 * PER_CHAR)
            await ws.close(1011, "server error")
            return
        await self.audio(ws, len(text) * PER_CHAR)
        await ws.send(json.dumps({"type": "event", "data": {"event_type": "final"}}))


@pytest.fixture
async def sarvam():
    fake = FakeSarvam()
    async with serve(fake.handle, "127.0.0.1", 0) as server:
        fake.url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
        yield fake


class FakeBackup(TTSService):
    """A provider that answers over HTTP."""

    def __init__(self, *, fail=False, slow=0.0, log=None):
        super().__init__(
            push_start_frame=True,
            push_stop_frames=True,
            settings=TTSSettings(model="backup-model", voice="b", language="hi-IN"),
        )
        self.spoken = log if log is not None else []
        self.fail = fail
        self.slow = slow

    def can_generate_metrics(self) -> bool:
        return True

    async def run_tts(
        self, text: str, context_id: str
    ) -> AsyncGenerator[Frame | None, None]:
        if self.fail:
            yield ErrorFrame(error="backup is down too")
            return
        self.spoken.append(text)
        await self.start_tts_usage_metrics(text)
        for _ in range(4):
            await asyncio.sleep(self.slow)
            yield TTSAudioRawFrame(BACKUP * 800, RATE, 1, context_id=context_id)


class Collector(FrameProcessor):
    def __init__(self):
        super().__init__()
        self.frames: list[Frame] = []

    async def process_frame(self, frame, direction):
        await super().process_frame(frame, direction)
        if direction == FrameDirection.DOWNSTREAM:
            self.frames.append(frame)
        await self.push_frame(frame, direction)

    def heard(self) -> str:
        """Who spoke, in order: P for the primary voice, B for the backup."""
        voices = ""
        for frame in self.frames:
            if isinstance(frame, TTSAudioRawFrame) and any(frame.audio):
                voice = "P" if frame.audio[0] == 1 else "B"
                if not voices.endswith(voice):
                    voices += voice
        return voices

    def count(self, kind) -> int:
        return sum(isinstance(f, kind) for f in self.frames)

    def text(self) -> str:
        return " ".join(
            f.text.strip() for f in self.frames if isinstance(f, TTSTextFrame)
        )


def make_primary(url: str, **kwargs) -> SarvamTTSService:
    return SarvamTTSService(
        api_key="k",
        url=url,
        settings=SarvamTTSService.Settings(model="bulbul:v4-flash", language="hi-IN"),
        **kwargs,
    )


class Call:
    def __init__(self, tts, collector, worker, errors):
        self.tts, self.collector, self.worker, self.errors = (
            tts,
            collector,
            worker,
            errors,
        )

    async def reply(self, *sentences):
        await self.worker.queue_frames(
            [
                LLMFullResponseStartFrame(),
                *[LLMTextFrame(s + " ") for s in sentences],
                LLMFullResponseEndFrame(),
            ]
        )

    async def until(self, condition, timeout=6.0):
        async with asyncio.timeout(timeout):
            while not condition():
                await asyncio.sleep(0.01)

    async def replies_done(self, n):
        await self.until(lambda: self.collector.count(LLMFullResponseEndFrame) >= n)


@asynccontextmanager
async def call(tts, *, backup=None, switched=None):
    if backup is not None:
        backup_voice.attach(tts, backup, on_switched=switched, first_audio_timeout=0.4)
        tts._stop_frame_timeout_s = 0.4
    collector = Collector()
    worker = DograhPipelineWorker(
        Pipeline([tts, collector]),
        params=PipelineParams(
            audio_out_sample_rate=RATE, enable_metrics=True, enable_usage_metrics=True
        ),
        enable_rtvi=False,
        enable_turn_tracking=False,
        cancel_on_idle_timeout=False,
    )
    errors: list[ErrorFrame] = []

    @worker.event_handler("on_pipeline_error")
    async def on_error(_worker, frame):
        errors.append(frame)

    started = asyncio.Event()

    @worker.event_handler("on_pipeline_started")
    async def on_started(_worker, _frame):
        started.set()

    runner = WorkerRunner(handle_sigint=False, handle_sigterm=False)
    await runner.add_workers(worker)
    task = asyncio.create_task(runner.run())
    try:
        async with asyncio.timeout(10):
            await started.wait()
        yield Call(tts, collector, worker, errors)
    finally:
        await runner.cancel()
        await task


# ---------------------------------------------------------------------- #
# calls that do not fail
# ---------------------------------------------------------------------- #
async def test_a_healthy_call_never_builds_the_backup(sarvam):
    built = []

    def factory():
        built.append(1)
        return FakeBackup()

    async with call(make_primary(sarvam.url), backup=factory) as c:
        await c.reply("Hello there.", "How are you?")
        await c.replies_done(1)
        await c.reply("Goodbye.")
        await c.replies_done(2)
    assert c.collector.heard() == "P"
    assert built == []
    assert c.errors == []


async def test_a_healthy_call_sends_the_same_frames_as_without_a_backup(sarvam):
    def shape(collector):
        return [
            (type(f).__name__, getattr(f, "text", None), len(getattr(f, "audio", b"")))
            for f in collector.frames
            if not isinstance(f, MetricsFrame)
        ]

    shapes = []
    for backup in (None, FakeBackup):
        async with call(make_primary(sarvam.url), backup=backup) as c:
            await c.reply("Hello there.", "How are you?")
            await c.replies_done(1)
            await c.worker.queue_frame(TTSSpeakFrame("One moment."))
            await c.until(lambda: c.collector.count(TTSStoppedFrame) == 2)
        shapes.append(shape(c.collector))
    assert shapes[0] == shapes[1]


async def test_a_dropped_idle_connection_is_not_a_failure(sarvam):
    async with call(make_primary(sarvam.url), backup=FakeBackup) as c:
        await c.reply("Hello there.")
        await c.replies_done(1)
        await c.tts._websocket.close()
        await asyncio.sleep(0.2)
        await c.reply("Still me.")
        await c.replies_done(2)
    assert c.collector.heard() == "P"


# ---------------------------------------------------------------------- #
# the provider fails
# ---------------------------------------------------------------------- #
@pytest.mark.parametrize("mode", ["silent", "error", "drop"])
async def test_backup_speaks_the_whole_reply_and_the_call_goes_on(sarvam, mode):
    backup, reasons = FakeBackup(), []
    async with call(
        make_primary(sarvam.url), backup=lambda: backup, switched=reasons.append
    ) as c:
        await c.reply("Hello.")
        await c.replies_done(1)
        sarvam.mode = mode
        await c.reply("First sentence here.", "Second sentence here.")
        await c.replies_done(2)
        await c.reply("Third reply.")
        await c.replies_done(3)
    assert c.collector.heard() == "PB"
    assert [t.strip() for t in backup.spoken] == [
        "First sentence here.",
        "Second sentence here.",
        "Third reply.",
    ]
    assert c.errors == []
    assert len(reasons) == 1
    # The transcript the model sees still has every sentence.
    assert "Second sentence here." in c.collector.text()
    assert "Third reply." in c.collector.text()
    assert c.collector.count(TTSStartedFrame) == c.collector.count(TTSStoppedFrame) == 3


async def test_what_was_already_heard_is_not_repeated(sarvam):
    backup = FakeBackup()
    sarvam.mode = "half"
    async with call(make_primary(sarvam.url), backup=lambda: backup) as c:
        await c.reply("This one was heard.", "This one was lost.")
        await c.replies_done(1)
    assert c.collector.heard() == "PB"
    assert [t.strip() for t in backup.spoken] == ["This one was lost."]


async def test_a_provider_that_is_down_from_the_start_does_not_end_the_call():
    backup = FakeBackup()
    async with call(make_primary("ws://127.0.0.1:9"), backup=lambda: backup) as c:
        await c.worker.queue_frame(TTSSpeakFrame("Hi, this is Aria."))
        await c.until(lambda: c.collector.count(TTSStoppedFrame) == 1)
        await c.reply("How can I help?")
        await c.replies_done(1)
    assert c.collector.heard() == "B"
    assert [t.strip() for t in backup.spoken] == [
        "Hi, this is Aria.",
        "How can I help?",
    ]


async def test_a_rejected_key_switches_instead_of_ending_the_call(sarvam):
    async def reject(connection, request):
        return connection.respond(401, "invalid key\n")

    async with serve(sarvam.handle, "127.0.0.1", 0, process_request=reject) as server:
        url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
        async with call(make_primary(url), backup=FakeBackup) as c:
            await c.reply("Hello.")
            await c.replies_done(1)
            assert c.tts.is_usable
    assert c.collector.heard() == "B"
    assert c.errors == []


async def test_the_caller_can_interrupt_the_backup(sarvam):
    backup = FakeBackup(slow=0.15)
    sarvam.mode = "error"
    async with call(make_primary(sarvam.url), backup=lambda: backup) as c:
        await c.reply("A long answer.", "Never reached.")
        await c.until(lambda: c.collector.heard() == "B")
        await c.worker.queue_frame(InterruptionFrame())
        await c.until(lambda: c.collector.count(InterruptionFrame) == 1)
        cut = len(c.collector.frames)
        await c.reply("Sure, go ahead.")
        await c.replies_done(1)
    spoken = [t.strip() for t in backup.spoken]
    assert spoken == ["A long answer.", "Sure, go ahead."]
    after = [f for f in c.collector.frames[cut:] if isinstance(f, TTSAudioRawFrame)]
    assert after and len({f.context_id for f in after}) == 1


async def test_backup_characters_are_metered_under_the_backup_model(sarvam):
    sarvam.mode = "error"
    async with call(make_primary(sarvam.url), backup=FakeBackup) as c:
        await c.reply("Hello there.")
        await c.replies_done(1)
    usage = [
        data
        for f in c.collector.frames
        if isinstance(f, MetricsFrame)
        for data in f.data
        if isinstance(data, TTSUsageMetricsData) and data.model == "backup-model"
    ]
    assert sum(data.value for data in usage) == len("Hello there.")


async def test_both_providers_down_behaves_as_it_does_today(sarvam):
    sarvam.mode = "error"
    built = []

    def factory():
        built.append(1)
        return FakeBackup(fail=True)

    async with call(make_primary(sarvam.url), backup=factory) as c:
        await c.reply("Hello.")
        await c.replies_done(1)
        assert c.errors  # reported, as without a backup
        sarvam.mode = "ok"
        await c.reply("Back again.")
        await c.replies_done(2)
    assert c.collector.heard() == "P"
    assert len(built) == 2  # one retry, then left alone


async def test_a_real_websocket_service_can_be_the_backup(sarvam):
    other = FakeSarvam()
    async with serve(other.handle, "127.0.0.1", 0) as server:
        url = f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}"
        sarvam.mode = "drop"
        async with call(
            make_primary(sarvam.url), backup=lambda: make_primary(url)
        ) as c:
            await c.reply("One sentence.", "Two sentences.")
            await c.replies_done(1)
            await c.reply("Third.")
            await c.replies_done(2)
    assert [t.strip() for t in other.texts] == [
        "One sentence.",
        "Two sentences.",
        "Third.",
    ]
    assert c.errors == []


async def test_a_failing_http_provider_repeats_only_the_failed_sentence():
    class Http(FakeBackup):
        async def run_tts(self, text, context_id):
            if "Second" in text:
                yield ErrorFrame(error="500 from provider")
                return
            async for frame in super().run_tts(text, context_id):
                frame.audio = PRIMARY * 800
                yield frame

    backup = FakeBackup()
    async with call(Http(), backup=lambda: backup) as c:
        await c.reply("First one.", "Second one.", "Third one.")
        await c.replies_done(1)
    assert c.collector.heard() == "PB"
    assert [t.strip() for t in backup.spoken] == ["Second one.", "Third one."]


async def test_a_hanging_http_provider_is_given_up_on():
    class Hangs(FakeBackup):
        async def run_tts(self, text, context_id):
            await asyncio.sleep(60)
            yield None

    async with call(Hangs(), backup=FakeBackup) as c:
        await c.reply("Anyone there?")
        await c.replies_done(1)
    assert c.collector.heard() == "B"


async def test_a_service_that_times_its_words_can_fail_over_too():
    """Cartesia opens its own audio contexts and reports each spoken word."""

    async def silent(ws):
        async for _message in ws:
            pass

    backup = FakeBackup()
    async with serve(silent, "127.0.0.1", 0) as server:
        tts = CartesiaTTSService(
            api_key="k",
            url=f"ws://127.0.0.1:{server.sockets[0].getsockname()[1]}",
            settings=CartesiaTTSService.Settings(voice="v", model="sonic-3"),
        )
        async with call(tts, backup=lambda: backup) as c:
            await c.reply("One sentence.", "Two sentences.")
            await c.replies_done(1)
            await c.reply("Third.")
            await c.replies_done(2)
    assert c.collector.heard() == "B"
    assert [t.strip() for t in backup.spoken] == [
        "One sentence.",
        "Two sentences.",
        "Third.",
    ]
    assert "Two sentences." in c.collector.text()
    assert c.collector.count(TTSStartedFrame) == c.collector.count(TTSStoppedFrame) == 2
    assert c.errors == []


@pytest.mark.parametrize("config_cls", REGISTRY[ServiceType.TTS].values())
async def test_every_voice_provider_accepts_a_backup(config_cls):
    _model, _language, data = next(_cases(config_cls))
    try:
        tts = create_tts_service(
            SimpleNamespace(tts=config_cls.model_validate(data)),
            AudioConfig(transport_in_sample_rate=RATE, transport_out_sample_rate=RATE),
        )
    except ValueError as e:
        pytest.skip(str(e))  # providers that have shut down
    kind = type(tts)
    backup_voice.attach(tts, FakeBackup)
    assert isinstance(tts, kind) and type(tts) is not kind
    assert (type(tts).__name__, type(tts).__module__) == (
        kind.__name__,
        kind.__module__,
    )


# ---------------------------------------------------------------------- #
# language and choice of the backup
# ---------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text,expected",
    [
        ("નમસ્તે, કેમ છો?", ("gu-IN-Chirp3-HD-Aoede", "gu-IN")),
        ("வணக்கம்", ("ta-IN-Chirp3-HD-Aoede", "ta-IN")),
        ("Hello there", ("hi-IN-Chirp3-HD-Aoede", "hi-IN")),
        ("ନମସ୍କାର", ("hi-IN-Chirp3-HD-Aoede", "hi-IN")),  # Google has no Odia voice
    ],
)
def test_google_backup_keeps_its_voice_in_the_language_of_the_reply(text, expected):
    assert (
        backup_voice.google_voice_for(text, "hi-IN-Chirp3-HD-Aoede", "hi-IN")
        == expected
    )


def _runtime(tts):
    return SimpleNamespace(
        visit_id="v1",
        tts=tts,
        user_config=SimpleNamespace(tts=SarvamTTSConfiguration(api_key="k")),
        runtime_configuration={"tts_provider": "sarvam"},
    )


def _setup(name="Backup voice", uuid="u1"):
    return SimpleNamespace(name=name, uuid=uuid, is_active=True)


@pytest.fixture
def catalog(monkeypatch):
    """Named model setups per workspace, and what each resolves to."""
    state = SimpleNamespace(setups={}, shared=False, resolved=[], tts=None)
    state.tts = GoogleTTSConfiguration(
        credentials="{}", voice="hi-IN-Chirp3-HD-Aoede", language="hi-IN"
    )

    async def setups(org):
        return state.setups.get(org, [])

    async def shared(org):
        return [object()] if state.shared else []

    async def resolve(org, workflow_override=None):
        state.resolved.append((org, workflow_override))
        return SimpleNamespace(effective=SimpleNamespace(tts=state.tts))

    monkeypatch.setattr(
        backup_voice.db_client, "list_named_model_configurations", setups
    )
    monkeypatch.setattr(backup_voice.yvos_db, "list_platform_connections", shared)
    monkeypatch.setattr(backup_voice, "resolve_model_configuration", resolve)
    monkeypatch.setenv("YVOS_PLATFORM_KEYS_ORG_ID", "1")
    monkeypatch.delenv("YVOS_BACKUP_VOICE", raising=False)
    backup_voice.forget()
    yield state
    backup_voice.forget()


async def _enabled(org, tts=None):
    tts = tts or make_primary("ws://127.0.0.1:9")
    before = type(tts)
    await backup_voice.enable(_runtime(tts), organization_id=org, audio_config=None)
    return type(tts) is not before


async def test_no_setup_leaves_the_voice_service_untouched(catalog):
    assert not await _enabled(7)


async def test_a_workspace_uses_its_own_backup_setup(catalog):
    catalog.setups = {7: [_setup("Main"), _setup(" backup VOICE ", "mine")]}
    assert await _enabled(7)
    assert catalog.resolved == [(7, {"model_configuration_uuid": "mine"})]


async def test_customers_on_our_keys_use_our_backup(catalog):
    catalog.setups = {1: [_setup(uuid="ours")]}
    catalog.shared = True
    assert await _enabled(7)
    assert catalog.resolved == [(1, {"model_configuration_uuid": "ours"})]


async def test_customers_on_their_own_keys_never_use_ours(catalog):
    catalog.setups = {1: [_setup(uuid="ours")]}
    assert not await _enabled(7)


async def test_the_google_backup_is_built_and_follows_the_language(catalog):
    catalog.setups = {7: [_setup()]}
    catalog.tts = GoogleTTSConfiguration(
        credentials=FAKE_CREDENTIALS["credentials"],
        voice="hi-IN-Chirp3-HD-Aoede",
        language="hi-IN",
    )
    runtime = _runtime(make_primary("ws://127.0.0.1:9"))
    await backup_voice.enable(runtime, organization_id=7, audio_config=None)
    state = runtime.tts._yvos
    backup = state.factory()
    state.prepare(backup, "નમસ્તે")
    assert (backup._settings.voice, backup._settings.language) == (
        "gu-IN-Chirp3-HD-Aoede",
        "gu-IN",
    )
    state.on_switched("Internal error")
    assert runtime.runtime_configuration["tts_backup"] == {
        "provider": "google",
        "model": "chirp_3_hd",
        "reason": "Internal error",
    }


async def test_the_same_provider_is_no_backup(catalog):
    catalog.setups = {7: [_setup()]}
    catalog.tts = SarvamTTSConfiguration(api_key="k")
    assert not await _enabled(7)


async def test_it_can_be_switched_off(catalog, monkeypatch):
    catalog.setups = {7: [_setup()]}
    monkeypatch.setenv("YVOS_BACKUP_VOICE", "false")
    assert not await _enabled(7)


async def test_a_broken_setup_never_stops_a_call(catalog, monkeypatch):
    catalog.setups = {7: [_setup()]}

    async def broken(*a, **k):
        raise RuntimeError("database is away")

    monkeypatch.setattr(backup_voice, "resolve_model_configuration", broken)
    assert not await _enabled(7)


async def test_the_setup_is_looked_up_once_for_many_calls(catalog):
    catalog.setups = {7: [_setup()]}
    assert await _enabled(7)
    assert await _enabled(7)
    assert len(catalog.resolved) == 1


async def test_every_agent_visit_is_offered_the_backup(monkeypatch):
    """The one hook in Dograh's code: attaching a visit asks for a backup."""
    from api.services.pipecat import agent_runtime_factory as factory

    seen = []

    class Stop(Exception):
        pass

    async def enable(runtime, *, organization_id, audio_config):
        seen.append((runtime, organization_id, audio_config))
        raise Stop

    monkeypatch.setattr(factory, "enable_backup_voice", enable)
    subject = factory.AgentRuntimeFactory(
        organization_id=7,
        workflow_run_id=1,
        call_worker=SimpleNamespace(name="call"),
        audio_config=None,
        callbacks_factory=lambda _visit: None,
    )
    runtime = SimpleNamespace(worker=None, retired=False)
    with pytest.raises(Stop):
        await subject.attach(runtime)
    assert seen == [(runtime, 7, None)]
