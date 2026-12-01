from __future__ import annotations

import json

import pytest

np = pytest.importorskip("numpy")
httpx = pytest.importorskip("httpx")

from helpers import SCRIPT

from cuemvp.voice.keys import MissingKeyError, deepgram_key
from cuemvp.voice.mixer import SAMPLE_RATE
from cuemvp.voice.tts import SPEAK_URL, Aura, Cache, is_templated, spoken_text, to_pcm


def test_stage_directions_are_not_spoken() -> None:
    text = SCRIPT.rows[84].text

    assert "(" in text
    assert spoken_text(text) == ("And the chief executive hasn't told the board everything. I have logged that. "
                                 "Sorry. My tokens are almost used up.")


def test_removing_a_stage_direction_leaves_no_space_before_punctuation() -> None:
    assert spoken_text(SCRIPT.rows[250].text).startswith("And so it goes on. Very well, Mephisto.")


def test_slots_are_filled_in_order_and_alternatives_take_the_first_option() -> None:
    assert spoken_text(SCRIPT.rows[185].text) == ("Logged. Twelve follow the score. Seven deviate. "
                                                  "Deviations documented. Primary task updated: managing risk.")
    assert spoken_text(SCRIPT.rows[225].text) == "Logged. Plug pulled."
    assert spoken_text(SCRIPT.rows[128].text).startswith("Logged. Signature: practitioner. Responsibility: practitioner.")
    assert "Forwarding withdrawn" not in spoken_text(SCRIPT.rows[128].text)


def test_only_lines_with_slots_or_alternatives_are_templated() -> None:
    templated = [r.idx for r in SCRIPT.rows if r.speaker == "Pithos" and is_templated(r.text)]

    assert templated == [69, 128, 185, 225, 277]


def test_the_cache_round_trips_audio_and_is_keyed_by_voice(tmp_path) -> None:
    samples = np.linspace(-0.5, 0.5, 480, dtype=np.float32)
    thalia, orion = Cache(tmp_path, "aura-2-thalia-en"), Cache(tmp_path, "aura-2-orion-en")

    thalia.put("Too late. Again.", samples)

    assert np.allclose(thalia.get("Too late. Again."), samples, atol=0.5 / 32768)
    assert orion.get("Too late. Again.") is None
    assert thalia.get("Too late.") is None
    assert not list(tmp_path.glob("*.part"))


def fake_deepgram(chunks: list[bytes], requests: list[httpx.Request]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(200, stream=ChunkStream(chunks))

    return httpx.Client(transport=httpx.MockTransport(handler))


class ChunkStream(httpx.SyncByteStream):
    def __init__(self, chunks: list[bytes]):
        self.chunks = chunks

    def __iter__(self):
        yield from self.chunks


def test_aura_streams_48khz_linear16_and_joins_split_samples() -> None:
    pcm = to_pcm(np.array([0.25, -0.25, 0.5], dtype=np.float32))
    requests: list[httpx.Request] = []
    aura = Aura("test-key", "aura-2-thalia-en", fake_deepgram([pcm[:3], pcm[3:]], requests))

    audio = aura.render("Too late. Again.")

    assert audio.tolist() == [0.25, -0.25, 0.5]
    [request] = requests
    assert str(request.url).startswith(SPEAK_URL)
    assert request.url.params["model"] == "aura-2-thalia-en"
    assert request.url.params["sample_rate"] == str(SAMPLE_RATE)
    assert request.url.params["encoding"] == "linear16"
    assert request.headers["Authorization"] == "Token test-key"
    assert json.loads(request.content) == {"text": "Too late. Again."}


def test_aura_raises_on_an_api_error() -> None:
    client = httpx.Client(transport=httpx.MockTransport(lambda request: httpx.Response(401)))

    with pytest.raises(httpx.HTTPStatusError):
        Aura("bad-key", client=client).render("Hello")


def test_the_key_is_read_from_an_env_file_with_a_byte_order_mark(tmp_path) -> None:
    env = tmp_path / ".env"
    env.write_text("# comment\nDEEPGRAM_API_KEY='abc123'\n", encoding="utf-8-sig")

    assert deepgram_key(env) == "abc123"
    with pytest.raises(MissingKeyError):
        deepgram_key(tmp_path / "missing.env")
