#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Spoken evaluation of the Q brain: "if someone says this question out loud, does Q pick the right row?"

For each (question, expected row title) the question is spoken by a TTS voice, the audio goes through the same
recogniser and the same cleaning the live pipeline uses (asr/live_arabic_web.py --model cohere: high-pass, spectral
gate, Cohere transcribe-arabic + Sygma decoding, the hallucination filter), the transcript goes through the wake-word
split and q_yanshee.best_answer with the brain, and the row Q picked is compared with the expected title. No robot,
no microphone, no TV.

  python3 tools/spoken_eval.py --brain Q_Brain_Brief_Yanshee_ar.md --cases tools/cases_712.tsv
  python3 tools/spoken_eval.py --brain Q_Brain_Brief_Yanshee_ar.md --from-brain --voice voicetut:Hassan --noise 15
  python3 tools/spoken_eval.py --brain Q_Brain_Brief_Yanshee_ar.md --cases tools/cases_712.tsv --only 712 --json out.json

Cases: a tab-separated file (question<TAB>expected title; '#' comments) and/or --from-brain (every row's own Arabic
question, the part of the title cell after " · "). The expected title is a case-insensitive substring of the row's
title; "(fallback)" means Q must answer with no row. A case whose expected row is not in the brain is reported as
"no such row" and left out of the pass rate (it still shows where the sentence lands today).

Synthesised audio is cached under ~/.cache/q_spoken_eval/<voice>/<sha1 of the text>.wav, so reruns only pay for the
recogniser. --noise SNR_DB mixes white noise at that signal-to-noise ratio (a hall), --speed changes the tempo with
ffmpeg (a fast or slow speaker), --repeat N runs each case N times (with --noise each run gets fresh noise).

Before the recogniser is loaded the free GPU memory is checked: below 5000 MiB the live pipeline is probably running
on it, and the recogniser goes to the CPU unless --device cuda is given.
"""
from __future__ import print_function

import argparse
import hashlib
import io
import json
import os
import re
import subprocess
import sys
import time

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "asr"))

RATE = 16000                       # what the recogniser expects (asr/backends.py)
CACHE_DIR = os.path.expanduser("~/.cache/q_spoken_eval")
MIN_FREE_MIB = 5000                # below this the GPU is probably busy with the live pipeline
HIGHPASS_HZ = 100.0                # live_arabic_web.py --highpass default
PRE_ROLL_S, POST_ROLL_S = 0.3, 0.2   # the live phrase has ~300 ms of room before the voice and a little after
FALLBACK = "(fallback)"
DROPPED = "(dropped)"
NO_ROW = "no such row"
AR = re.compile(u"[؀-ۿ]")


# ---------------------------------------------------------------- cases
def parse_cases(text):
    """TSV text -> [(question, expected_title)]. '#' starts a comment, blank lines are skipped, extra columns are
    ignored. A line without a tab is an error (the file is wrong, not the brain)."""
    cases = []
    for n, raw in enumerate(text.splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = [p.strip() for p in line.split("\t")]
        if len(parts) < 2 or not parts[0] or not parts[1]:
            raise ValueError("cases line %d: expected question<TAB>expected title, got %r" % (n, raw))
        cases.append((parts[0], parts[1]))
    return cases


def load_cases(path):
    with io.open(path, encoding="utf-8") as f:
        return parse_cases(f.read())


def arabic_question(title):
    """The Arabic question of a title cell such as "Alex: what is it? · إيه هو أليكس 2040" ("" when there is none)."""
    if u" · " not in title:
        return ""
    q = title.split(u" · ", 1)[1].strip()
    return q if AR.search(q) else ""


def cases_from_brain(rules):
    """One case per row: the row's own Arabic question, expected to land on that row. Rows without one are skipped."""
    cases = []
    for r in rules:
        q = arabic_question(r["title"])
        if q:
            cases.append((q, r["title"]))
    return cases


def title_matches(expected, title):
    """Case-insensitive substring match of the expected title; "(fallback)" means exactly no row."""
    if expected.strip().lower() == FALLBACK:
        return title in (FALLBACK, DROPPED)
    return title not in (FALLBACK, DROPPED) and expected.strip().lower() in title.lower()


def row_exists(expected, rules):
    return expected.strip().lower() == FALLBACK or any(title_matches(expected, r["title"]) for r in rules)


# ---------------------------------------------------------------- audio
def cache_path(voice, text, cache_dir=CACHE_DIR):
    """~/.cache/q_spoken_eval/<voice>/<sha1 of the text>.wav; the voice spec is made file-system safe."""
    safe = re.sub(r"[^A-Za-z0-9._-]+", "_", voice.strip()) or "voice"
    digest = hashlib.sha1(text.encode("utf-8")).hexdigest()
    return os.path.join(cache_dir, safe, digest + ".wav")


def synth_cached(tts, voice, text, cache_dir=CACHE_DIR):
    """(sr, int16 pcm) of the question in this voice, from the cache when it is there. tts: make_tts(voice) object
    (or anything with .synth(text) yielding (sr, pcm) chunks); it is only called on a cache miss."""
    from tts_backends import read_wav, wav_bytes
    path = cache_path(voice, text, cache_dir)
    if os.path.exists(path):
        return read_wav(path)
    chunks = list(tts.synth(text))
    if not chunks:
        raise RuntimeError("the voice produced no audio for %r" % text)
    sr = chunks[0][0]
    pcm = np.concatenate([np.asarray(c[1], dtype=np.int16) for c in chunks])
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".part"
    with open(tmp, "wb") as f:
        f.write(wav_bytes(sr, pcm))
    os.replace(tmp, path)
    return sr, pcm


def to_rate(sr, pcm, rate=RATE):
    """Resample int16 pcm from sr to rate (polyphase; exact for the usual 22050/24000 -> 16000)."""
    if sr == rate:
        return np.asarray(pcm, dtype=np.int16)
    from math import gcd
    from scipy.signal import resample_poly
    g = gcd(int(sr), int(rate))
    y = resample_poly(np.asarray(pcm, dtype=np.float64), rate // g, sr // g)
    return np.clip(y, -32768, 32767).astype(np.int16)


def rms(pcm):
    x = np.asarray(pcm, dtype=np.float64)
    return float(np.sqrt(np.mean(x * x))) if len(x) else 0.0


def add_noise(pcm, snr_db, rng=None):
    """Mix white noise so that speech RMS / noise RMS = snr_db (the speech RMS is taken over the whole clip).
    snr_db None -> unchanged."""
    if snr_db is None:
        return np.asarray(pcm, dtype=np.int16)
    rng = rng or np.random.RandomState(0)
    x = np.asarray(pcm, dtype=np.float64)
    target = rms(x) / (10.0 ** (snr_db / 20.0))
    noise = rng.standard_normal(len(x)) * target
    return np.clip(x + noise, -32768, 32767).astype(np.int16)


def change_speed(pcm, speed, rate=RATE):
    """ffmpeg atempo: 1.1 = 10 % faster (shorter), 0.9 = slower; pitch is kept. speed None/1.0 -> unchanged."""
    if speed is None or abs(speed - 1.0) < 1e-6:
        return np.asarray(pcm, dtype=np.int16)
    if not 0.5 <= speed <= 2.0:
        raise ValueError("--speed must be between 0.5 and 2.0 (ffmpeg atempo), got %r" % speed)
    cmd = ["ffmpeg", "-v", "error", "-f", "s16le", "-ar", str(rate), "-ac", "1", "-i", "pipe:0",
           "-filter:a", "atempo=%.4f" % speed, "-f", "s16le", "-ar", str(rate), "-ac", "1", "pipe:1"]
    p = subprocess.run(cmd, input=np.asarray(pcm, dtype=np.int16).tobytes(), stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    if p.returncode != 0:
        raise RuntimeError("ffmpeg atempo failed: " + p.stderr.decode(errors="replace").strip())
    return np.frombuffer(p.stdout[: len(p.stdout) - len(p.stdout) % 2], dtype=np.int16)


def with_room(pcm, rate=RATE):
    """A little silence before and after, as the live phrase detector delivers it (pre-roll and the end pause)."""
    pre = np.zeros(int(PRE_ROLL_S * rate), dtype=np.int16)
    post = np.zeros(int(POST_ROLL_S * rate), dtype=np.int16)
    return np.concatenate([pre, np.asarray(pcm, dtype=np.int16), post])


def clean_like_live(pcm, highpass_hz=HIGHPASS_HZ):
    """The live pipeline's cleaning: the 100 Hz high-pass (a fresh filter per phrase) and the spectral gate."""
    from denoise import Highpass, SpectralGate
    x = np.asarray(pcm, dtype=np.int16)
    if highpass_hz > 0:
        x = Highpass(highpass_hz)(x)
    return SpectralGate()(x)


# ---------------------------------------------------------------- the brain side
def decide(transcript, rules, fallback, wake_split, best_answer, is_hallucination):
    """What the live pipeline does with one final transcript -> (title, answer). Noise-only outputs are dropped
    (no answer at all, reported as "(dropped)"); "يا كيو" alone gives the wake reply."""
    if is_hallucination(transcript):
        return DROPPED, ""
    addressed, question = wake_split(transcript)
    if addressed and not question.strip():
        return u"Wake · يا كيو", ""
    return best_answer(question, rules, fallback)


# ---------------------------------------------------------------- devices
def gpu_free_mib():
    """Free GPU memory in MiB from nvidia-smi, or None when there is no usable nvidia-smi."""
    try:
        out = subprocess.run(["nvidia-smi", "--query-gpu=memory.free", "--format=csv,noheader"],
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=20).stdout.decode()
        m = re.search(r"(\d+)", out)
        return int(m.group(1)) if m else None
    except (OSError, subprocess.SubprocessError):
        return None


def pick_device(requested, free_mib, min_free=MIN_FREE_MIB, warn=print):
    """'auto' -> cuda when the GPU has room, else cpu with a warning; 'cuda'/'cpu' are obeyed (cuda with a warning)."""
    if requested == "cpu":
        return "cpu"
    if free_mib is None:
        if requested == "cuda":
            return "cuda"
        warn("no nvidia-smi: the recogniser runs on the CPU (--device cuda to force the GPU)")
        return "cpu"
    if free_mib < min_free:
        warn("only %d MiB of GPU memory is free: the live pipeline is probably running on it." % free_mib)
        if requested == "cuda":
            warn("--device cuda given: trying the GPU anyway.")
            return "cuda"
        warn("the recogniser runs on the CPU (slow; --device cuda to force the GPU).")
        return "cpu"
    return "cuda"


# ---------------------------------------------------------------- the run
def run_cases(cases, rules, fallback, recognise, audio_of, a, log=print):
    """Recognise every case (times a.repeat) and decide the row. audio_of(question) -> int16 pcm at 16 kHz (speech
    only); recognise(pcm) -> transcript. Returns the list of result dicts."""
    import q_yanshee
    from live_arabic import is_hallucination
    results = []
    for i, (question, expected) in enumerate(cases, 1):
        exists = row_exists(expected, rules)
        speech = audio_of(question)
        for rep in range(a.repeat):
            rng = np.random.RandomState(1000 * i + rep)
            pcm = change_speed(speech, a.speed)
            pcm = add_noise(with_room(pcm), a.noise, rng)
            t0 = time.time()
            transcript = recognise(clean_like_live(pcm))
            title, _ = decide(transcript, rules, fallback, q_yanshee.wake_split, q_yanshee.best_answer, is_hallucination)
            ok = title_matches(expected, title)
            status = "PASS" if ok else ("NO ROW" if not exists else "FAIL")
            results.append({"n": i, "repeat": rep + 1, "question": question, "expected": expected, "transcript": transcript,
                            "title": title, "pass": ok, "row_exists": exists, "status": status,
                            "audio_s": round(len(pcm) / float(RATE), 2), "asr_s": round(time.time() - t0, 2)})
            tag = {"PASS": "ok  ", "FAIL": "FAIL", "NO ROW": "----"}[status]
            extra = "" if ok else ("   (%s: %s)" % (NO_ROW, expected) if not exists else "   (expected: %s)" % expected)
            log(u"%s %2d%s  %s\n       heard: %s\n       row:   %s%s" % (tag, i, "" if a.repeat == 1 else ".%d" % (rep + 1), question,
                                                                   transcript or "(nothing)", title, extra))
    return results


def summarise(results):
    scored = [r for r in results if r["row_exists"]]
    passed = sum(1 for r in scored if r["pass"])
    missing = [r for r in results if not r["row_exists"]]
    return {"cases": len(results), "scored": len(scored), "passed": passed, "failed": len(scored) - passed,
            "no_such_row": len(missing), "pass_rate": round(100.0 * passed / len(scored), 1) if scored else None}


def print_summary(tot, log=print):
    rate = "%.1f %%" % tot["pass_rate"] if tot["pass_rate"] is not None else "n/a"
    log("\n%d runs: %d passed, %d failed of %d with a row (%s)%s" % (
        tot["cases"], tot["passed"], tot["failed"], tot["scored"], rate,
        "; %d with no such row in the brain (not scored)" % tot["no_such_row"] if tot["no_such_row"] else ""))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter,
                                 epilog="\n".join(__doc__.split("\n\n")[1:]))
    ap.add_argument("--brain", default=os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md"), help="the brain markdown (default: Q_Brain_Brief_Yanshee_ar.md)")
    ap.add_argument("--cases", help="tab-separated cases: question<TAB>expected title ('#' comments)")
    ap.add_argument("--from-brain", action="store_true", help="add one case per brain row: its own Arabic question -> that row")
    ap.add_argument("--voice", default="piper", help="TTS voice spec (asr/tts_backends.py): piper (default, fast, local), voicetut:Hassan, voicetut:Hanan, elevenlabs:George, ...")
    ap.add_argument("--noise", type=float, default=None, metavar="SNR_DB", help="mix white noise at this SNR in dB before recognition (15 = a busy hall)")
    ap.add_argument("--speed", type=float, default=None, help="speaking rate factor through ffmpeg atempo (0.9 slower, 1.1 faster)")
    ap.add_argument("--repeat", type=int, default=1, help="run each case this many times (fresh noise each time)")
    ap.add_argument("--limit", type=int, default=0, help="only the first N cases")
    ap.add_argument("--only", default="", help="only cases whose expected title contains this (case-insensitive)")
    ap.add_argument("--device", default="auto", choices=["auto", "cuda", "cpu"], help="recogniser device (auto: cuda when >= %d MiB are free)" % MIN_FREE_MIB)
    ap.add_argument("--json", help="write the per-case details and totals here")
    ap.add_argument("--cache", default=CACHE_DIR, help="where synthesised audio is kept (default %s)" % CACHE_DIR)
    ap.add_argument("--tts-device", default=None, help="device for a local TTS (VoiceTut), default: its own choice")
    a = ap.parse_args(argv)
    if not a.cases and not a.from_brain:
        ap.error("give --cases FILE and/or --from-brain")
    if a.repeat < 1:
        ap.error("--repeat must be at least 1")

    import q_yanshee
    rules, fallback = q_yanshee.load_brain(a.brain)
    cases = []
    if a.cases:
        cases += load_cases(a.cases)
    if a.from_brain:
        cases += cases_from_brain(rules)
    if a.only:
        cases = [c for c in cases if a.only.lower() in c[1].lower()]
    if a.limit > 0:
        cases = cases[: a.limit]
    if not cases:
        sys.exit("no cases left after the filters")
    print("brain: %s (%d rows)   cases: %d   voice: %s   noise: %s   speed: %s   repeat: %d" % (
        os.path.basename(a.brain), len(rules), len(cases), a.voice, "%g dB SNR" % a.noise if a.noise is not None else "none",
        "x%g" % a.speed if a.speed else "normal", a.repeat), flush=True)
    missing = sorted({c[1] for c in cases if not row_exists(c[1], rules)})
    if missing:
        print("%s for %d expected title(s): %s" % (NO_ROW, len(missing), ", ".join(missing)), flush=True)

    # 1. voice: synthesise everything first (cached), then free the voice before the recogniser takes the GPU
    from tts_backends import make_tts
    todo = [q for q in dict.fromkeys(c[0] for c in cases) if not os.path.exists(cache_path(a.voice, q, a.cache))]
    tts = None
    if todo:
        tts = make_tts(a.voice, device=a.tts_device)
        print("voice: %s, synthesising %d new question(s) (%d cached)" % (tts.name, len(todo), len(set(c[0] for c in cases)) - len(todo)), flush=True)
    t0 = time.time()
    audio = {}
    for q in dict.fromkeys(c[0] for c in cases):
        sr, pcm = synth_cached(tts, a.voice, q, a.cache)
        audio[q] = to_rate(sr, pcm)
    if tts is not None:
        print("synthesis done in %.1f s" % (time.time() - t0), flush=True)
        if hasattr(tts, "close"):
            tts.close()

    # 2. recogniser: the live pipeline's --model cohere
    device = pick_device(a.device, gpu_free_mib())
    from backends import make_backend
    t0 = time.time()
    asr = make_backend("cohere", device=device)
    print("recogniser: %s on %s (%.1f s to load)\n" % (asr.name, device, time.time() - t0), flush=True)

    def recognise(pcm):
        return asr(pcm, "ar", beams=1)       # the live final line: greedy (--beams-final 1)

    results = run_cases(cases, rules, fallback, recognise, audio.__getitem__, a)
    tot = summarise(results)
    print_summary(tot)
    if a.json:
        out = {"brain": os.path.abspath(a.brain), "voice": a.voice, "noise_db": a.noise, "speed": a.speed, "repeat": a.repeat,
               "device": device, "recogniser": asr.name, "totals": tot, "results": results}
        with io.open(a.json, "w", encoding="utf-8") as f:
            json.dump(out, f, ensure_ascii=False, indent=1)
        print("details: %s" % a.json)
    return 0 if tot["failed"] == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
