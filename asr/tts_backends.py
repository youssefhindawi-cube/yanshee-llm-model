"""Text-to-speech engines for Q's Egyptian Arabic replies, behind one tiny interface.

    tts = make_tts("voicetut:Ahmed")         # local, Egyptian (VoiceTut-TTS in its own venv, GPU or CPU)
    tts = make_tts("munsit:Fares")           # cloud, Munsit Faseeh (no Egyptian voices yet: Fusha/Gulf only)
    tts = make_tts("piper:ar_JO-kareem-medium")   # local, robotic baseline
    for sr, pcm in tts.synth("أهلاً بيك في كيوب"):   # chunks of int16 samples, sentence by sentence when possible
        play(sr, pcm)

Engine specs are "engine" or "engine:voice". Keys (Munsit) come from the environment or llm_model/.env.
"""
import io
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import wave
from concurrent.futures import ThreadPoolExecutor

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
from q_yanshee import for_speech, emotion_tags  # noqa: E402  the same cleaning the robot-side script uses

sys.path.insert(0, HERE)
from cloud_asr import _env  # noqa: E402  (reads llm_model/.env too)

def voice_settings_from_env(name, defaults):
    """`defaults` updated with the JSON object in environment variable `name` (or llm_model/.env), e.g.
    ELEVENLABS_VOICE_SETTINGS='{"stability": 0.5, "speed": 1.0}'. Unknown keys are passed through to the API;
    the empty string / "{}" keeps the defaults, "null" sends no settings at all (the voice's stored defaults)."""
    try:
        raw = _env(name)
    except RuntimeError:
        raw = ""
    raw = (raw or "").strip()
    if not raw:
        return dict(defaults)
    try:
        override = json.loads(raw)
    except ValueError as e:
        raise RuntimeError("%s is not valid JSON (%s): %s" % (name, e, raw[:120]))
    if override is None:
        return None
    if not isinstance(override, dict):
        raise RuntimeError("%s must be a JSON object, e.g. {\"stability\": 0.6}" % name)
    out = dict(defaults)
    out.update(override)
    return out


VOICETUT_PYTHON = os.path.expanduser("~/.venvs/voicetut/bin/python")
VOICETUT_MODEL = os.environ.get("VOICETUT_MODEL", "mohammedaly22/VoiceTut-TTS")


def wav_bytes(sr, pcm):
    """int16 samples -> WAV file bytes (mono)."""
    b = io.BytesIO()
    with wave.open(b, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(int(sr))
        w.writeframes(np.asarray(pcm, dtype=np.int16).tobytes())
    return b.getvalue()


def read_wav(data_or_path):
    """WAV bytes or path -> (sr, int16 mono samples)."""
    src = io.BytesIO(data_or_path) if isinstance(data_or_path, (bytes, bytearray)) else data_or_path
    with wave.open(src, "rb") as w:
        sr, ch, sw = w.getframerate(), w.getnchannels(), w.getsampwidth()
        raw = w.readframes(w.getnframes())
    if sw != 2:
        raise ValueError("expected 16-bit WAV, got %d-byte samples" % sw)
    pcm = np.frombuffer(raw, dtype=np.int16)
    if ch > 1:
        pcm = pcm.reshape(-1, ch).mean(axis=1).astype(np.int16)
    return sr, pcm


class PiperTTS:
    """Offline baseline (robotic): any .onnx voice in llm_model/voices."""
    def __init__(self, voice="ar_JO-kareem-medium"):
        from piper import PiperVoice
        path = os.path.join(ROOT, "voices", voice + ".onnx")
        if not os.path.exists(path):
            raise RuntimeError("no Piper voice " + path)
        self.voice, self.name, self.sr = PiperVoice.load(path), "piper:" + voice, None

    def synth(self, text):
        pcm, sr = [], None
        for chunk in self.voice.synthesize(text):
            sr = chunk.sample_rate
            pcm.append(np.frombuffer(chunk.audio_int16_bytes, dtype=np.int16))
        if pcm:
            self.sr = sr
            yield sr, np.concatenate(pcm)


class MunsitTTS:
    """Munsit Faseeh (cloud): POST text, get a 24 kHz WAV back. Voice = name or voice_id from GET /voices/public."""
    BASE = "https://api.munsit.com/api/v1"
    MODEL = "faseeh-v1-preview"

    VOICE_SETTINGS = {"stability": 0.5, "speed": 1.0}      # Faseeh's two knobs; MUNSIT_VOICE_SETTINGS='{"speed": 0.95}' overrides

    def __init__(self, voice="Fares", stability=None, speed=None):
        self.key = _env("MUNSIT_API_KEY")
        if not self.key:
            raise RuntimeError("MUNSIT_API_KEY is not set (put it in llm_model/.env)")
        vs = voice_settings_from_env("MUNSIT_VOICE_SETTINGS", self.VOICE_SETTINGS) or dict(self.VOICE_SETTINGS)
        self.stability = vs["stability"] if stability is None else stability
        self.speed = vs["speed"] if speed is None else speed
        self.voices = self.list_voices()
        hit = [v for v in self.voices if v.get("voice_id") == voice] or [v for v in self.voices if (v.get("name") or "").lower() == voice.lower()]
        if not hit:
            raise RuntimeError("Munsit voice %r not found; names: %s" % (voice, ", ".join(sorted(v.get("name", "?") for v in self.voices))[:600]))
        self.voice = hit[0]
        self.name = "munsit:%s (%s)" % (self.voice.get("name"), "/".join(self.voice.get("dialect") or ["?"]))
        self.sr = 24000

    def list_voices(self):
        req = urllib.request.Request(self.BASE + "/voices/public", headers={"x-api-key": self.key})
        data = json.loads(urllib.request.urlopen(req, timeout=60).read())
        return data if isinstance(data, list) else (data.get("voices") or data.get("data") or [])

    MIN_WORDS = 4          # sentences shorter than this are joined to the next one before they go to the cloud

    @classmethod
    def sentences(cls, text):
        """Split a reply at sentence ends so the first sentence sounds while the rest is still being synthesised."""
        parts, cur = [], ""
        for piece in re.split(r"(?<=[.!?؟…])\s+", text.strip()):
            cur = (cur + " " + piece).strip()
            if len(cur.split()) >= cls.MIN_WORDS:
                parts.append(cur)
                cur = ""
        if cur:
            if parts and len(cur.split()) < cls.MIN_WORDS:
                parts[-1] = parts[-1] + " " + cur
            else:
                parts.append(cur)
        return parts or [text]

    def synth(self, text):
        """Sentence by sentence, two requests in flight: the next sentence is fetched while the current one plays."""
        parts = self.sentences(text)
        if len(parts) == 1:
            for item in self._synth_one(parts[0]):
                yield item
            return
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(lambda t: list(self._synth_one(t)), part) for part in parts]
            for f in futures:
                for item in f.result():
                    yield item

    def _synth_one(self, text):
        body = json.dumps({"voice_id": self.voice["voice_id"], "text": text, "stability": self.stability, "speed": self.speed, "streaming": False}).encode()
        req = urllib.request.Request(self.BASE + "/text-to-speech/" + self.MODEL, data=body, method="POST",
                                     headers={"x-api-key": self.key, "Content-Type": "application/json"})
        for attempt in range(3):
            try:
                r = urllib.request.urlopen(req, timeout=120)
                ct, data = r.headers.get("Content-Type", ""), r.read()
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(3 * (attempt + 1))
                    continue
                raise RuntimeError("Munsit TTS HTTP %d: %s" % (e.code, e.read().decode(errors="replace")[:300]))
        if "json" in ct:
            raise RuntimeError("Munsit TTS returned JSON instead of audio: %s" % data[:300].decode(errors="replace"))
        sr, pcm = read_wav(data)
        self.sr = sr
        yield sr, pcm


class VoiceTutTTS:
    """VoiceTut-TTS (local, Egyptian) through asr/voicetut_worker.py running in the ~/.venvs/voicetut Python."""
    def __init__(self, speaker="Ahmed", device=None, steps=32, python=None):
        py = python or os.environ.get("VOICETUT_PYTHON") or VOICETUT_PYTHON
        if not os.path.exists(py):
            raise RuntimeError("VoiceTut environment not found at %s (run scripts/setup_voicetut.sh)" % py)
        self.tmp = tempfile.mkdtemp(prefix="voicetut_")
        cmd = [py, os.path.join(HERE, "voicetut_worker.py"), "--model", VOICETUT_MODEL, "--out", self.tmp, "--steps", str(steps), "--speaker", speaker]
        if device:
            cmd += ["--device", device]
        env = dict(os.environ, HF_HUB_DISABLE_PROGRESS_BARS="1", PYTHONUNBUFFERED="1")
        self.p = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True, bufsize=1, env=env)
        line = self.p.stdout.readline()
        if not line:
            raise RuntimeError("VoiceTut worker died while loading (see the messages above)")
        self.info = json.loads(line)
        self.speakers = self.info.get("speakers") or []          # [{"id": "spk_01_male", "name": "Ahmed", "gender": "male"}, ...]
        known = {x["id"] for x in self.speakers} | {x["name"] for x in self.speakers}
        if known and speaker not in known:
            raise RuntimeError("VoiceTut speaker %r unknown; choose one of: %s" % (speaker, ", ".join("%s (%s)" % (x["name"], x["gender"]) for x in self.speakers)))
        self.speaker, self.sr, self.lock, self.n = speaker, self.info["sr"], threading.Lock(), 0
        self.name = "voicetut:%s (%s %s, %d steps)" % (speaker, self.info["device"], self.info["dtype"], self.info["steps"])
        self.last = {}

    def synth(self, text):
        with self.lock:
            self.n += 1
            rid = self.n
            self.p.stdin.write(json.dumps({"id": rid, "text": text, "speaker": self.speaker}, ensure_ascii=False) + "\n")
            self.p.stdin.flush()
            while True:
                line = self.p.stdout.readline()
                if not line:
                    raise RuntimeError("VoiceTut worker exited")
                msg = json.loads(line)
                if msg.get("id") != rid:
                    continue
                if msg.get("done"):
                    self.last = msg
                    if msg.get("error"):
                        raise RuntimeError("VoiceTut: " + msg["error"])
                    return
                sr, pcm = read_wav(msg["chunk"])
                os.remove(msg["chunk"])
                yield sr, pcm

    def close(self):
        try:
            self.p.stdin.write('{"cmd": "quit"}\n')
            self.p.stdin.flush()
            self.p.wait(timeout=10)
        except Exception:
            self.p.kill()



class ElevenLabsTTS:
    """ElevenLabs (cloud): the streaming endpoint, 24 kHz PCM back. Voice = a name from the account's voices (premade
    ones on the free plan; library voices such as the Egyptian Haytham/Masry/Hazem on a paid plan) or a voice_id.
    Model: eleven_v4 (default: the expressive one, emotions through audio tags), eleven_v4_turbo, eleven_v3,
    eleven_flash_v2_5, eleven_multilingual_v2 via 'elevenlabs:Voice@model'. Sentence by sentence with one request
    prefetched (see MunsitTTS.sentences). Expressive (EXPRESSIVE: v3/v4): '!' and '?' are kept for the delivery and
    [[emotion:excited]] markers in an answer become audio tags ([excited], [laughs], [whispers], [sighs] ...)."""
    BASE = "https://api.elevenlabs.io/v1"
    MODEL = "eleven_v4"
    LANGUAGE = "ar"      # passed to the v2.5 models; v3/v4 detect the language themselves
    # The ceremony delivery (director's notes: confident, warm, alive, not robotic). Eleven v4 takes only stability and
    # similarity_boost: stability 0.35 = expressive (0.3 "drama", 0.4 "conversational" in the docs), close to the voice.
    # v2/v3: steadier, a little style, speaker boost, slightly slower (speed 0.7-1.2 per the docs).
    # ELEVENLABS_VOICE_SETTINGS='{"stability": 0.5}' (JSON) overrides any key; 'null' sends none.
    VOICE_SETTINGS = {"stability": 0.6, "similarity_boost": 0.8, "style": 0.25, "use_speaker_boost": True, "speed": 0.95}
    VOICE_SETTINGS_V4 = {"stability": 0.35, "similarity_boost": 0.8}
    V4_KEYS = ("stability", "similarity_boost", "clone_strength")

    def __init__(self, voice="George", model=None, voice_settings=None):
        self.key = _env("ELEVENLABS_API_KEY")
        if not self.key:
            raise RuntimeError("ELEVENLABS_API_KEY is not set (put it in llm_model/.env)")
        if "@" in voice:
            voice, model = voice.split("@", 1)
        self.model = model or self.MODEL
        self.expressive = "v3" in self.model or "v4" in self.model
        if voice_settings is None:
            voice_settings = voice_settings_from_env("ELEVENLABS_VOICE_SETTINGS",
                                                     self.VOICE_SETTINGS_V4 if "v4" in self.model else self.VOICE_SETTINGS)
        self.voice_settings = self.settings_for_model(voice_settings, self.model)
        self.voices = self.list_voices()
        hit = [v for v in self.voices if v.get("voice_id") == voice] or \
              [v for v in self.voices if (v.get("name") or "").split(" - ")[0].strip().lower() == voice.strip().lower()]
        if not hit:
            raise RuntimeError("ElevenLabs voice %r is not in this account; names: %s" % (
                voice, ", ".join(sorted((v.get("name") or "?").split(" - ")[0] for v in self.voices))[:600]))
        self.voice = hit[0]
        labels = self.voice.get("labels") or {}
        self.name = "elevenlabs:%s (%s, %s %s)" % (self.voice.get("name", "?").split(" - ")[0], self.model,
                                                  labels.get("accent", "?"), labels.get("language", ""))
        self.sr = 24000

    def list_voices(self):
        req = urllib.request.Request(self.BASE + "/voices", headers={"xi-api-key": self.key})
        return json.loads(urllib.request.urlopen(req, timeout=60).read()).get("voices") or []

    sentences = MunsitTTS.sentences
    MIN_WORDS = MunsitTTS.MIN_WORDS

    def synth(self, text):
        parts = self.sentences(text)
        if len(parts) == 1:
            for item in self._synth_one(parts[0]):
                yield item
            return
        with ThreadPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(lambda t: list(self._synth_one(t)), part) for part in parts]
            for f in futures:
                for item in f.result():
                    yield item

    @classmethod
    def settings_for_model(cls, settings, model):
        """Eleven v4 takes only stability, similarity_boost (and clone_strength): the other keys are dropped. Eleven v3
        exposes stability as three steps only (Creative 0.0 / Natural 0.5 / Robust 1.0): snap to the nearest; other
        models take any value in 0..1. Speed is clamped to the documented 0.7..1.2."""
        if settings is None:
            return None
        out = dict(settings)
        if "v4" in model:
            out = dict((k, v) for k, v in out.items() if k in cls.V4_KEYS)
        if "stability" in out and "v3" in model:
            out["stability"] = min((0.0, 0.5, 1.0), key=lambda x: abs(x - float(out["stability"])))
        if "speed" in out:
            out["speed"] = min(1.2, max(0.7, float(out["speed"])))
        return out

    def _synth_one(self, text):
        body = {"text": text, "model_id": self.model}
        if self.voice_settings:
            body["voice_settings"] = self.voice_settings
        if "v3" not in self.model and "v4" not in self.model:
            body["language_code"] = self.LANGUAGE
        req = urllib.request.Request("%s/text-to-speech/%s/stream?output_format=pcm_24000" % (self.BASE, self.voice["voice_id"]),
                                     data=json.dumps(body).encode(), method="POST",
                                     headers={"xi-api-key": self.key, "Content-Type": "application/json"})
        for attempt in range(3):
            try:
                r = urllib.request.urlopen(req, timeout=120)
                data = r.read()
                break
            except urllib.error.HTTPError as e:
                if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                    time.sleep(3 * (attempt + 1))
                    continue
                raise RuntimeError("ElevenLabs TTS HTTP %d: %s" % (e.code, e.read().decode(errors="replace")[:300]))
        pcm = np.frombuffer(data[:len(data) - len(data) % 2], dtype=np.int16)
        yield self.sr, pcm


ENGINES = {"voicetut": VoiceTutTTS, "munsit": MunsitTTS, "elevenlabs": ElevenLabsTTS, "piper": PiperTTS}
DEFAULT_VOICE = {"voicetut": "Ahmed", "munsit": "Fares", "elevenlabs": "George", "piper": "ar_JO-kareem-medium"}


class Spoken(object):
    """An engine whose synth() first turns the written reply into what the voice should say (q_yanshee.for_speech:
    no '!' or '?' noises, no markdown)."""

    def __init__(self, engine):
        self.engine = engine

    def __getattr__(self, name):
        return getattr(self.engine, name)

    def synth(self, text):
        expressive = bool(getattr(self.engine, "expressive", False))
        return self.engine.synth(for_speech(emotion_tags(text, expressive), expressive))


def make_tts(spec, device=None, steps=32):
    """'voicetut', 'voicetut:Hassan', 'munsit:Fares', 'elevenlabs:George', 'elevenlabs:Haytham@eleven_turbo_v2_5',
    'piper:ar_JO-kareem-medium' -> engine with .name, .sr, .synth(text)."""
    engine, _, voice = spec.partition(":")
    engine = engine.strip().lower()
    if engine not in ENGINES:
        raise ValueError("unknown TTS engine %r (choose from %s)" % (engine, ", ".join(ENGINES)))
    voice = voice.strip() or DEFAULT_VOICE[engine]
    if engine == "voicetut":
        return Spoken(VoiceTutTTS(voice, device=device, steps=steps))
    return Spoken(ENGINES[engine](voice))


if __name__ == "__main__":  # python3 asr/tts_backends.py munsit:Fares "نص" out.wav
    spec, text, out = sys.argv[1], sys.argv[2], sys.argv[3]
    tts = make_tts(spec)
    t = time.time()
    chunks = list(tts.synth(text))
    pcm = np.concatenate([c[1] for c in chunks])
    open(out, "wb").write(wav_bytes(chunks[0][0], pcm))
    print("%s: %.1f s of audio in %.2f s -> %s" % (tts.name, len(pcm) / chunks[0][0], time.time() - t, out))
