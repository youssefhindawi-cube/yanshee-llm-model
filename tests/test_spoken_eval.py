# -*- coding: utf-8 -*-
"""tools/spoken_eval.py without any model: the TSV parser, the title matching, the from-brain case extraction, the
noise mixer (RMS), the cache path and the cached synthesis, the device choice, and run_cases against a fake voice and a
fake recogniser.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_spoken_eval.py"""
import hashlib
import os
import sys
import types

import numpy as np
import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import spoken_eval as se  # noqa: E402


# ---------------------------------------------------------------- cases
def test_parse_cases_skips_comments_and_blanks_and_extra_columns():
    text = (u"# comment\n\n"
            u"مين مؤسس كيوب\tWho founded Cube?\n"
            u"  الجو حلو النهارده \t (fallback) \t note\n"
            u"   # indented comment\n")
    assert se.parse_cases(text) == [(u"مين مؤسس كيوب", u"Who founded Cube?"), (u"الجو حلو النهارده", u"(fallback)")]


def test_parse_cases_rejects_a_line_without_a_tab():
    with pytest.raises(ValueError) as e:
        se.parse_cases(u"ok\tRow\nno tab here\n")
    assert "line 2" in str(e.value)


def test_cases_712_file_parses_and_names_all_17_rows():
    cases = se.load_cases(os.path.join(ROOT, "tools", "cases_712.tsv"))
    titles = {c[1] for c in cases}
    assert all(("712 Q%02d" % n) in titles for n in range(1, 18))
    assert u"(fallback)" in titles
    assert all(c[0] and c[1] for c in cases)
    assert not any(u"كفاية" in c[0] for c in cases)        # a stop word, not a row


# ---------------------------------------------------------------- title matching
RULES = [{"title": u"Greeting · تحية"}, {"title": u"Who founded Cube? · مين أسس كيوب"},
         {"title": u"Alex: the New Corniche · الكورنيش الجديد"}, {"title": u"712 Q01 · عرفنا بنفسك"},
         {"title": u"No Arabic here"}, {"title": u"Odd · 2040"}]


def test_title_matches_is_a_case_insensitive_substring():
    assert se.title_matches(u"who founded cube?", u"Who founded Cube? · مين أسس كيوب")
    assert se.title_matches(u"712 Q01", u"712 Q01 · عرفنا بنفسك")
    assert se.title_matches(u" Corniche ", u"Alex: the New Corniche · الكورنيش الجديد")
    assert not se.title_matches(u"712 Q02", u"712 Q01 · عرفنا بنفسك")


def test_title_matches_fallback_means_no_row():
    assert se.title_matches(u"(fallback)", u"(fallback)")
    assert se.title_matches(u"(FALLBACK)", se.DROPPED)        # a dropped (noise) sentence is also "no answer"
    assert not se.title_matches(u"(fallback)", u"Greeting · تحية")
    assert not se.title_matches(u"Greeting", u"(fallback)")
    assert not se.title_matches(u"Greeting", se.DROPPED)


def test_row_exists_reports_missing_rows():
    assert se.row_exists(u"greeting", RULES)
    assert se.row_exists(u"(fallback)", RULES)
    assert not se.row_exists(u"712 Q17", RULES)


# ---------------------------------------------------------------- from-brain extraction
def test_cases_from_brain_takes_the_arabic_part_after_the_dot():
    cases = se.cases_from_brain(RULES)
    assert (u"تحية", u"Greeting · تحية") in cases
    assert (u"مين أسس كيوب", u"Who founded Cube? · مين أسس كيوب") in cases
    assert (u"عرفنا بنفسك", u"712 Q01 · عرفنا بنفسك") in cases
    assert all(title != u"No Arabic here" for _, title in cases)      # no " · "
    assert all(title != u"Odd · 2040" for _, title in cases)           # no Arabic letters after the dot
    assert len(cases) == 4
    assert all(se.title_matches(exp, exp) for _, exp in cases)         # each expected title finds its own row


def test_arabic_question_edge_cases():
    assert se.arabic_question(u"Alex: what is it? · إيه هو أليكس 2040") == u"إيه هو أليكس 2040"
    assert se.arabic_question(u"English only") == u""
    assert se.arabic_question(u"Two · parts · هنا") == u"parts · هنا"


# ---------------------------------------------------------------- noise mixer
def test_add_noise_hits_the_requested_snr():
    rng = np.random.RandomState(1)
    t = np.arange(16000 * 2) / 16000.0
    speech = (6000 * np.sin(2 * np.pi * 220 * t)).astype(np.int16)
    for snr in (20.0, 10.0, 0.0):
        mixed = se.add_noise(speech, snr, np.random.RandomState(7))
        noise = mixed.astype(np.float64) - speech.astype(np.float64)
        got = 20 * np.log10(se.rms(speech) / se.rms(noise))
        assert abs(got - snr) < 0.3, (snr, got)
        assert mixed.dtype == np.int16 and len(mixed) == len(speech)
    assert np.array_equal(se.add_noise(speech, None), speech)
    assert se.rms(np.zeros(10)) == 0.0 and se.rms(np.array([])) == 0.0
    del rng


def test_add_noise_clips_instead_of_wrapping():
    loud = np.full(16000, 32000, dtype=np.int16)
    mixed = se.add_noise(loud, -10.0, np.random.RandomState(3))
    assert mixed.max() <= 32767 and mixed.min() >= -32768
    assert mixed.dtype == np.int16


def test_with_room_pads_silence_before_and_after():
    pcm = np.ones(1600, dtype=np.int16)
    out = se.with_room(pcm, 16000)
    assert len(out) == 1600 + int(0.3 * 16000) + int(0.2 * 16000)
    assert out[:100].sum() == 0 and out[-100:].sum() == 0 and out[4800:4800 + 1600].sum() == 1600


def test_to_rate_resamples_keeps_duration():
    sr = 22050
    t = np.arange(sr) / float(sr)
    pcm = (8000 * np.sin(2 * np.pi * 440 * t)).astype(np.int16)
    out = se.to_rate(sr, pcm, 16000)
    assert abs(len(out) - 16000) <= 2 and out.dtype == np.int16
    assert abs(se.rms(out) - se.rms(pcm)) / se.rms(pcm) < 0.02
    assert se.to_rate(16000, pcm) is not None and len(se.to_rate(16000, pcm)) == len(pcm)


def test_change_speed_identity_without_ffmpeg():
    pcm = np.arange(100, dtype=np.int16)
    assert np.array_equal(se.change_speed(pcm, None), pcm)
    assert np.array_equal(se.change_speed(pcm, 1.0), pcm)
    with pytest.raises(ValueError):
        se.change_speed(pcm, 3.0)


# ---------------------------------------------------------------- cache
def test_cache_path_uses_the_voice_and_sha1_of_the_text(tmp_path):
    text = u"مين مؤسس كيوب"
    p = se.cache_path("voicetut:Hassan", text, str(tmp_path))
    assert p == os.path.join(str(tmp_path), "voicetut_Hassan", hashlib.sha1(text.encode("utf-8")).hexdigest() + ".wav")
    assert se.cache_path("piper", text, str(tmp_path)) != p
    assert se.cache_path("piper", text + u"؟", str(tmp_path)) != se.cache_path("piper", text, str(tmp_path))
    assert se.CACHE_DIR.endswith(os.path.join(".cache", "q_spoken_eval"))


class FakeTTS(object):
    def __init__(self, sr=22050):
        self.sr, self.calls, self.name = sr, [], "fake"

    def synth(self, text):
        self.calls.append(text)
        yield self.sr, np.full(1000, 100, dtype=np.int16)
        yield self.sr, np.full(500, -100, dtype=np.int16)


def test_synth_cached_writes_once_and_reads_back(tmp_path):
    tts = FakeTTS()
    sr, pcm = se.synth_cached(tts, "piper", u"سؤال", str(tmp_path))
    assert sr == 22050 and len(pcm) == 1500 and pcm[0] == 100 and pcm[-1] == -100
    assert os.path.exists(se.cache_path("piper", u"سؤال", str(tmp_path)))
    sr2, pcm2 = se.synth_cached(None, "piper", u"سؤال", str(tmp_path))     # a hit: no voice needed at all
    assert sr2 == sr and np.array_equal(pcm2, pcm)
    assert tts.calls == [u"سؤال"]


def test_synth_cached_refuses_silence(tmp_path):
    class Mute(object):
        def synth(self, text):
            return iter(())
    with pytest.raises(RuntimeError):
        se.synth_cached(Mute(), "piper", u"x", str(tmp_path))


# ---------------------------------------------------------------- device choice
def test_pick_device():
    warnings = []
    assert se.pick_device("auto", 7000, warn=warnings.append) == "cuda" and not warnings
    assert se.pick_device("auto", 3000, warn=warnings.append) == "cpu" and "live pipeline" in warnings[0]
    assert se.pick_device("cuda", 3000, warn=warnings.append) == "cuda"
    assert se.pick_device("cpu", 7000, warn=warnings.append) == "cpu"
    assert se.pick_device("auto", None, warn=warnings.append) == "cpu"
    assert se.pick_device("cuda", None, warn=warnings.append) == "cuda"


# ---------------------------------------------------------------- the decision and the run, with fakes
def test_decide_mirrors_the_live_pipeline():
    import q_yanshee
    rules, fallback = q_yanshee.load_brain(os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md"))
    never = lambda t: False
    title, _ = se.decide(u"يا كيو", rules, fallback, q_yanshee.wake_split, q_yanshee.best_answer, never)
    assert title == u"Wake · يا كيو"
    title, _ = se.decide(u"يا كيو مكتبكم فين", rules, fallback, q_yanshee.wake_split, q_yanshee.best_answer, never)
    assert title.startswith("Where are you?")
    title, _ = se.decide(u"هاي كيو", rules, fallback, q_yanshee.wake_split, q_yanshee.best_answer, never)
    assert title.startswith("Greeting")
    title, _ = se.decide(u"", rules, fallback, q_yanshee.wake_split, q_yanshee.best_answer, lambda t: True)
    assert title == se.DROPPED


def test_run_cases_with_fake_voice_and_recogniser(tmp_path):
    import q_yanshee
    rules, fallback = q_yanshee.load_brain(os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md"))
    cases = [(u"مكتبكم فين", u"Where are you?"), (u"مين مؤسس كيوب", u"Who founded Cube?"),
             (u"الجو حلو النهارده", u"(fallback)"), (u"عرفنا بنفسك", u"712 Q99")]
    heard = {u"مكتبكم فين": u"مكتبكم فين", u"مين مؤسس كيوب": u"مين مؤسس كيوب",   # exact
             u"الجو حلو النهارده": u"الجو حلو النهاردة", u"عرفنا بنفسك": u"عرفنا بنفسك"}
    heard[u"مين مؤسس كيوب"] = u"مين مكتب كيوب"      # a recogniser slip that lands on the wrong row
    questions = {}

    def audio_of(q):
        pcm = np.full(16000, 1000, dtype=np.int16)
        questions[pcm.tobytes()] = q
        return pcm

    def recognise(pcm):
        # the recogniser only sees cleaned audio; find the question through its length (all equal) is impossible,
        # so this fake records the order instead
        return recognise.queue.pop(0)
    recognise.queue = [heard[q] for q, _ in cases]
    a = types.SimpleNamespace(repeat=1, speed=None, noise=None)
    lines = []
    results = se.run_cases(cases, rules, fallback, recognise, audio_of, a, log=lines.append)
    assert [r["status"] for r in results] == ["PASS", "FAIL", "PASS", "NO ROW"]
    assert results[1]["transcript"] == u"مين مكتب كيوب" and results[1]["title"] != u"(fallback)"
    assert results[2]["title"] == u"(fallback)"
    assert results[3]["row_exists"] is False
    tot = se.summarise(results)
    assert tot == {"cases": 4, "scored": 3, "passed": 2, "failed": 1, "no_such_row": 1, "pass_rate": 66.7}
    assert any("no such row" in line for line in lines) and any("FAIL" in line for line in lines)
    out = []
    se.print_summary(tot, log=out.append)
    assert "2 passed, 1 failed of 3" in out[0] and "66.7" in out[0] and "no such row" in out[0]


def test_run_cases_repeat_adds_fresh_noise_each_time():
    rules, fallback = [{"title": u"X · س", "kws": [], "pat": [], "answer": "", "tv": "", "gesture": "", "guard": False}], "f"
    seen = []

    def recognise(pcm):
        seen.append(pcm.copy())
        return u"صوت"
    a = types.SimpleNamespace(repeat=3, speed=None, noise=10.0)
    results = se.run_cases([(u"س", u"X")], rules, fallback, recognise, lambda q: np.full(16000, 2000, dtype=np.int16), a, log=lambda s: None)
    assert len(results) == 3 and [r["repeat"] for r in results] == [1, 2, 3]
    assert not np.array_equal(seen[0], seen[1])         # a different noise draw per repeat
    assert 0 <= (16000 + int(0.5 * 16000)) - len(seen[0]) < 128   # the room padding; the spectral gate trims up to one hop


def test_summarise_without_scored_cases():
    assert se.summarise([])["pass_rate"] is None
    out = []
    se.print_summary(se.summarise([]), log=out.append)
    assert "n/a" in out[0]
