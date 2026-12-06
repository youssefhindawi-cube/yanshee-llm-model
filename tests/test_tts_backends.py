# -*- coding: utf-8 -*-
"""The cloud voices send the delivery settings (calm, warm, confident: director's notes for the 7 Dec ceremony) and
the ELEVENLABS_VOICE_SETTINGS / MUNSIT_VOICE_SETTINGS JSON overrides reach the request body. No network: urlopen is faked.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_tts_backends.py"""
import io
import json
import os
import sys

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "asr"))
import tts_backends  # noqa: E402


class FakeResponse(object):
    def __init__(self, data, content_type):
        self.data, self.headers = data, {"Content-Type": content_type}

    def read(self):
        return self.data


def fake_urlopen(calls, audio_type="application/octet-stream"):
    """urlopen replacement: GET /voices -> one voice; POST text-to-speech -> 100 silent PCM samples (or a WAV)."""
    def urlopen(req, timeout=None):
        url, body = req.full_url, req.data
        calls.append((url, json.loads(body.decode()) if body else None))
        if url.endswith("/voices") or url.endswith("/voices/public"):
            return FakeResponse(json.dumps({"voices": [{"voice_id": "v1", "name": "George", "labels": {"accent": "british"}}]}).encode(),
                                "application/json")
        if audio_type == "audio/wav":
            return FakeResponse(tts_backends.wav_bytes(24000, np.zeros(100, dtype=np.int16)), "audio/wav")
        return FakeResponse(np.zeros(100, dtype=np.int16).tobytes(), audio_type)
    return urlopen


@pytest.fixture
def env(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_API_KEY", "test-key")
    monkeypatch.setenv("MUNSIT_API_KEY", "test-key")
    monkeypatch.delenv("ELEVENLABS_VOICE_SETTINGS", raising=False)
    monkeypatch.delenv("MUNSIT_VOICE_SETTINGS", raising=False)
    monkeypatch.setattr(tts_backends, "_env", lambda name: os.environ.get(name) or "")


def eleven_body(monkeypatch, voice="George", model=None):
    calls = []
    monkeypatch.setattr(tts_backends.urllib.request, "urlopen", fake_urlopen(calls))
    tts = tts_backends.ElevenLabsTTS(voice, model=model)
    chunks = list(tts.synth("أهلاً بيكم في كيوب"))
    assert chunks and chunks[0][0] == 24000
    posts = [b for u, b in calls if "/text-to-speech/" in u]
    assert posts, calls
    return tts, posts[0]


def test_elevenlabs_sends_calm_warm_settings_by_default(env, monkeypatch):
    tts, body = eleven_body(monkeypatch, model="eleven_multilingual_v2")
    vs = body["voice_settings"]
    assert 0.55 <= vs["stability"] <= 0.65
    assert vs["similarity_boost"] == pytest.approx(0.8)
    assert vs["style"] == pytest.approx(0.25)
    assert vs["use_speaker_boost"] is True
    assert vs["speed"] == pytest.approx(0.95)
    assert body["model_id"] == "eleven_multilingual_v2" and body["language_code"] == "ar"


def test_elevenlabs_v4_is_the_default_expressive_and_sends_only_its_two_settings(env, monkeypatch):
    tts, body = eleven_body(monkeypatch)            # default model: eleven_v4
    assert body["model_id"] == "eleven_v4" and "language_code" not in body and tts.expressive
    assert body["voice_settings"] == {"stability": pytest.approx(0.35), "similarity_boost": pytest.approx(0.8)}
    monkeypatch.setenv("ELEVENLABS_VOICE_SETTINGS", '{"stability": 0.5, "style": 0.4, "speed": 0.9, "clone_strength": 0.1}')
    tts, body = eleven_body(monkeypatch, model="eleven_v4_turbo")
    assert body["voice_settings"] == {"stability": 0.5, "similarity_boost": pytest.approx(0.8), "clone_strength": 0.1}   # style/speed dropped on v4


def test_spoken_wrapper_keeps_tags_and_punctuation_only_for_an_expressive_voice():
    class Engine(object):
        expressive = True

        def synth(self, text):
            yield text
    spoken = tts_backends.Spoken(Engine())
    assert list(spoken.synth(u"[[emotion:laughs]] مكتفي بالكهرباء! ⏸ [[emotion: Whispers ]] هنتكلم؟ (سر)")) == [u"[laughs] مكتفي بالكهرباء! ⏸ [whispers] هنتكلم؟ سر"]
    plain = Engine()
    plain.expressive = False
    assert list(tts_backends.Spoken(plain).synth(u"[[emotion:laughs]] مكتفي بالكهرباء! هنتكلم؟")) == [u"مكتفي بالكهرباء. هنتكلم."]


def test_elevenlabs_v3_snaps_stability_to_its_three_steps(env, monkeypatch):
    tts, body = eleven_body(monkeypatch, model="eleven_v3")
    vs = body["voice_settings"]
    assert vs["stability"] in (0.0, 0.5, 1.0) and vs["stability"] == 0.5
    assert vs["speed"] == pytest.approx(0.95) and vs["use_speaker_boost"] is True
    assert "language_code" not in body


def test_elevenlabs_env_json_overrides_and_clamps(env, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_VOICE_SETTINGS", '{"stability": 0.3, "speed": 0.5, "style": 0.0}')
    tts, body = eleven_body(monkeypatch, model="eleven_flash_v2_5")
    vs = body["voice_settings"]
    assert vs["stability"] == pytest.approx(0.3)
    assert vs["speed"] == pytest.approx(0.7)                      # clamped to the documented minimum
    assert vs["style"] == 0.0 and vs["similarity_boost"] == pytest.approx(0.8)   # untouched keys keep the defaults


def test_elevenlabs_env_null_sends_no_settings(env, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_VOICE_SETTINGS", "null")
    tts, body = eleven_body(monkeypatch)
    assert "voice_settings" not in body


def test_elevenlabs_env_bad_json_is_an_error(env, monkeypatch):
    monkeypatch.setenv("ELEVENLABS_VOICE_SETTINGS", "{stability: 1}")
    monkeypatch.setattr(tts_backends.urllib.request, "urlopen", fake_urlopen([]))
    with pytest.raises(RuntimeError):
        tts_backends.ElevenLabsTTS("George")


def test_munsit_settings_come_from_env(env, monkeypatch):
    monkeypatch.setenv("MUNSIT_VOICE_SETTINGS", '{"speed": 0.9}')
    calls = []
    monkeypatch.setattr(tts_backends.urllib.request, "urlopen", fake_urlopen(calls, audio_type="audio/wav"))
    tts = tts_backends.MunsitTTS("George")
    list(tts.synth("أهلاً بيكم في كيوب"))
    posts = [b for u, b in calls if "/text-to-speech/" in u]
    assert posts[0]["speed"] == pytest.approx(0.9) and posts[0]["stability"] == pytest.approx(0.5)
