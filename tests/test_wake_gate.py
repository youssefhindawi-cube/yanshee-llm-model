# -*- coding: utf-8 -*-
"""The gates in front of the brain in the live pipeline (live_arabic_web.on_sentence), after the 5 Dec 2026 stage rehearsal,
where a presenter's question heard in two fragments 27 s apart was answered twice in full:
- the trigger words (q_yanshee.WAKE / wake_split): "يا كيو", "كيو", "q", "روبوت", "robot", ... at the start, middle or end;
- --wake strict: a trigger word or the attention window after a bare trigger (which gets the short wake reply); --wake lenient
  keeps answering any sentence that matches a row;
- the busy gate (all modes): sentences heard while Q speaks (+ grace) are dropped, a stop phrase still stops Q;
- the fragment rule (strict): a short sentence is answered only at a full match;
- the repeat guard and the fallback rate limit.
Fake hub (no browser, no robot, no voice model), fake clock (time.monotonic), no sleeps.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest tests/test_wake_gate.py -q"""
import io
import os
import sys
import threading
import time
import types

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "asr"))
import q_yanshee as q  # noqa: E402
import live_arabic_web as web  # noqa: E402

BRAIN = (u"### Speech-ready quick answers\n\n| الكلمات المفتاحية | السؤال | الرد | TV |\n|---|---|---|---|\n"
         u"| اهلا, هاي, hello, hi | Greeting · تحية | أهلاً! أنا كيو. | |\n"
         u"| مكتب, مكتبكم فين, where is your office, office | Office · المكتب | مكتبنا في القاهرة. | |\n"
         u"| مين اسس كيوب, مؤسس الشركه, who founded cube, founder | Founder · المؤسس | الدكتور أشرف أسس كيوب. | |\n"
         u"| عايزك تتخرج, تتخرج من الجامعه, تتخرج في شهر ابريل | Graduation · التخرج | أنا في ابتدائي. | |\n"
         u"| انت مين, انت روبوت, who are you, are you a robot | Who is Q? · مين كيو | أنا كيو، العقل الذكي لكيوب. | |\n"
         u"| رؤيه كيوب, vision | Vision · الرؤية | رؤيتنا بناء عقل يجمع خبرات الجميع. | |\n"
         u"| (anything else) | fallback | معنديش المعلومة دي. | |\n")
WAKE_TITLE = u"Wake · يا كيو"


class Clock(object):
    def __init__(self, t=1000.0):
        self.t = t

    def __call__(self):
        return self.t

    def tick(self, s):
        self.t += s


@pytest.fixture
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(time, "monotonic", c)
    return c


class RecordingHub(web.Hub):
    def __init__(self):
        web.Hub.__init__(self)
        self.events = []

    def publish(self, ev):
        self.events.append(dict(ev))
        web.Hub.publish(self, ev)

    def of(self, kind):
        return [e for e in self.events if e["type"] == kind]


def make(tmp_path, **kw):
    """The pipeline around on_sentence with no voice: hear(text) -> the published "final" event; p.replies() -> [(title, text)]."""
    md = tmp_path / "brain.md"
    md.write_text(BRAIN, encoding="utf-8")
    p = types.SimpleNamespace(hub=RecordingHub(), brain=web.load_q_brain(str(md)), log=io.StringIO(), attention={"until": 0.0})
    args = dict(no_wake=False, wake="strict", wake_window=10.0, repeat_after=60.0, fallback_after=20.0, busy_grace=1.5, dump=None)
    args.update(kw)
    p.a = types.SimpleNamespace(**args)

    def hear(text, audio_s=1.0):
        ev = {"type": "final", "text": text, "time": "12:00:00", "audio_s": audio_s, "proc_s": 0.1, "conf": -0.2, "unclear": False}
        web.on_sentence(p.hub, p.brain, p.a, p.log, None, text, ev, p.attention)
        return ev

    def speak(seconds, rid=1):
        """What the speaker thread does when it sends a chunk: the hub learns how long Q's voice will sound."""
        p.hub.publish({"type": "audio", "id": rid, "audio_s": seconds, "gen_s": 0.1, "url": "/reply_audio/1.wav"})
    p.hear, p.speak = hear, speak
    p.replies = lambda: [(e["title"], e["text"]) for e in p.hub.of("reply")]
    return p


# ---------------------------------------------------------------- the trigger words (q_yanshee)
BARE = [u"يا كيو", u"كيو", u"يا كيوو", u"كيو يا", u"ياتيو", u"يا تي", u"يا كايو", u"يا قيو", u"ياكويو",
        u"روبوت", u"يا روبوت", u"الروبوت", "robot", "hey robot", "Robot!", "q", "Q", "hey q", "Hey Q!", u"يا q", u"يا Q"]


def test_bare_trigger_words_arabic_and_latin():
    for s in BARE:
        assert q.has_trigger(s), s
        assert q.wake_split(s) == (True, ""), s
    for s in (u"هي كيو", u"هيكيو", u"هاي كيو", u"هاي كيوب", "hello robot", "hello q"):   # a greeting with the trigger keeps the greeting
        assert q.wake_split(s)[0] and q.wake_split(s)[1] in (u"هاي", "hello"), s
    for s in (u"ايه الإمكانيات", u"يا كابتن", u"يا كمان", u"كيوب بتعمل ايه", u"القاهرة", u"روبوتات كتير", "the queue is long",
              "robotics", u"في شهر ابريل", u"ما كنتش عايزك تتخرج في الجامعة"):
        assert not q.has_trigger(s), s
        assert q.wake_split(s) == (False, s), s


def test_trigger_word_anywhere_in_the_sentence():
    assert q.wake_split(u"يا كيو مكتبكم فين") == (True, u"مكتبكم فين")             # start
    assert q.wake_split(u"مكتبكم يا كيو فين") == (True, u"مكتبكم فين")             # middle
    assert q.wake_split(u"عرفنا بنفسك يا كيو") == (True, u"عرفنا بنفسك")           # end
    assert q.wake_split(u"عرفنا بنفسك يا كيوو") == (True, u"عرفنا بنفسك")
    assert q.wake_split(u"مكتبكم فين كيو") == (True, u"مكتبكم فين")
    assert q.wake_split(u"مكتبكم فين يا q") == (True, u"مكتبكم فين")
    assert q.wake_split("hey q where is your office") == (True, "where is your office")
    assert q.wake_split("where is your office, hey robot?") == (True, "where is your office, hey robot")   # robot forms: the whole sentence (below)
    assert q.wake_split("q, where is your office") == (True, "where is your office")
    # the robot's generic name is also a keyword of the "Who is Q?" row: the whole sentence is kept for the brain
    assert q.wake_split(u"انت روبوت") == (True, u"انت روبوت") and q.wake_split("are you a robot?") == (True, "are you a robot")
    assert q.wake_split(u"يا روبوت مكتبكم فين") == (True, u"يا روبوت مكتبكم فين")
    # a question about Q itself keeps its "كيو" (as before)
    assert q.wake_split(u"مين كيو") == (True, u"مين كيو") and q.wake_split(u"يا كيو انت مين") == (True, u"انت مين")


def test_content_words_drop_the_trigger_and_function_words():
    assert q.content_words(u"يا كيو في شهر ابريل") == [u"شهر", u"ابريل"]
    assert q.content_words(u"في شهر ابريل") == [u"شهر", u"ابريل"]
    assert q.content_words(u"يا كيو مكتبكم فين") == [u"مكتبكم"]
    assert q.content_words(u"عرفنا بنفسك يا كيو") == [u"عرفنا", u"بنفسك"]
    assert q.content_words(u"يا كيو") == [] and q.content_words("hey q, who are you?") == []
    assert q.content_words("hey robot where is your office") == ["where", "office"] or q.content_words("hey robot where is your office") == ["office"]


# ---------------------------------------------------------------- strict: trigger word or attention window
def test_bare_trigger_gets_the_short_wake_reply_and_opens_the_window(tmp_path, clock):
    p = make(tmp_path)
    ev = p.hear(u"يا كيو")
    assert ev["ignored"] is False and p.replies() == [(WAKE_TITLE.split(" · ")[0], u"أيوه، اتفضل.")]
    assert len(p.brain["wake_reply"].split()) <= 4                     # the wake reply is a short "yes?", not a monologue
    clock.tick(3)
    ev = p.hear(u"مكتبكم فين")                                        # inside the window: answered without the trigger
    assert ev["ignored"] is False and p.replies()[-1][0] == "Office"
    clock.tick(6)                                                      # 9 s after the trigger: still inside
    assert p.hear(u"مين اسس كيوب")["ignored"] is False and p.replies()[-1][0] == "Founder"
    clock.tick(2)                                                      # 11 s: the window is over
    ev = p.hear(u"رؤية كيوب")
    assert ev["ignored"] is True and "why" not in ev and len(p.replies()) == 3
    assert u"رؤية كيوب   (not for Q)" in p.log.getvalue()
    # every bare trigger form opens it, and greetings with the trigger are greetings
    for s, title in ((u"روبوت", "Wake"), ("hey robot", "Wake"), ("q", "Wake"), (u"يا q", "Wake"), (u"هاي كيو", "Greeting"), ("hello robot", "Greeting")):
        clock.tick(20)
        p.hear(s)
        assert p.replies()[-1][0] == title, s


def test_strict_drops_a_row_matching_sentence_without_trigger_lenient_answers_it(tmp_path, clock):
    strict, lenient = make(tmp_path), make(tmp_path, wake="lenient")
    ev = strict.hear(u"مكتبكم فين")
    assert ev["ignored"] is True and strict.replies() == []
    assert strict.hear(u"مين اسس كيوب")["ignored"] is True and strict.replies() == []
    ev = lenient.hear(u"مكتبكم فين")
    assert ev["ignored"] is False and lenient.replies()[-1][0] == "Office"
    # lenient: the follow-up window after an answer lets even an unknown sentence through (as before); strict never does
    clock.tick(5)
    assert lenient.hear(u"الجو حلو النهارده")["ignored"] is False and lenient.replies()[-1][0] == "(fallback)"
    assert strict.hear(u"الجو حلو النهارده")["ignored"] is True
    clock.tick(11)
    assert lenient.hear(u"الجو حلو النهارده")["ignored"] is True       # outside the window, no row: not for Q
    # strict: the trigger word anywhere answers
    for s, title in ((u"يا كيو مكتبكم فين", "Office"), (u"مكتبكم يا كيو فين", "Office"), (u"مين اسس كيوب يا كيو", "Founder"),
                     ("hey robot where is your office", "Office"), (u"انت روبوت", "Who is Q?"), ("who founded cube q", "Founder")):
        clock.tick(70)
        assert strict.hear(s)["ignored"] is False and strict.replies()[-1][0] == title, s


def test_strict_wake_alias_and_old_namespaces():
    assert web.wake_mode(types.SimpleNamespace(no_wake=False, wake="strict")) == "strict"
    assert web.wake_mode(types.SimpleNamespace(no_wake=False, wake="lenient")) == "lenient"
    assert web.wake_mode(types.SimpleNamespace(no_wake=True, wake="strict")) == "off"
    assert web.wake_mode(types.SimpleNamespace(no_wake=False, strict_wake=True)) == "strict"      # the old flag, old test namespaces
    assert web.wake_mode(types.SimpleNamespace(no_wake=False, strict_wake=False)) == "lenient"
    assert web.wake_mode(types.SimpleNamespace()) == "lenient"


# ---------------------------------------------------------------- the busy gate
def test_busy_gate_drops_sentences_while_q_speaks_in_every_mode(tmp_path, clock):
    for mode in ("strict", "lenient", "off"):
        p = make(tmp_path, wake=mode, no_wake=mode == "off")
        assert p.hear(u"يا كيو مكتبكم فين")["ignored"] is False and p.replies()[-1][0] == "Office"
        p.speak(5.0)                                                   # the voice: 5 s of audio sent now
        clock.tick(2)
        ev = p.hear(u"يا كيو مين اسس كيوب")
        assert ev["ignored"] is True and ev["why"] == "Q is speaking" and len(p.replies()) == 1, mode
        assert u"ignored (Q is speaking): يا كيو مين اسس كيوب" in p.log.getvalue()
        clock.tick(4.4)                                                # 6.4 s: the voice ended at 5 s, the 1.5 s grace runs
        assert p.hear(u"يا كيو مين اسس كيوب")["ignored"] is True, mode
        clock.tick(0.2)                                                # 6.6 s: silent
        assert p.hear(u"يا كيو مين اسس كيوب")["ignored"] is False and p.replies()[-1][0] == "Founder", mode
        assert web.voice_ends(p.hub) < time.monotonic()


def test_busy_gate_chunks_sound_back_to_back(tmp_path, clock):
    p = make(tmp_path)
    p.hear(u"يا كيو مكتبكم فين")
    p.speak(2.0)
    clock.tick(0.5)
    p.speak(2.0)                                                       # sent while the first still sounds: ends at 4.0, not 2.5
    assert web.voice_ends(p.hub) == pytest.approx(1000.0 + 4.0)
    clock.tick(4.5)                                                    # 5.0 s: the voice ended at 4.0 s, inside the grace
    assert p.hear(u"يا كيو مين اسس كيوب")["ignored"] is True
    clock.tick(1.0)
    assert p.hear(u"يا كيو مين اسس كيوب")["ignored"] is False


def test_busy_gate_on_the_robot_path_uses_the_links_clock(tmp_path, clock):
    p = make(tmp_path)
    p.hub.robot = types.SimpleNamespace(busy_until=time.time() + 4.0)   # RobotAudio: when the robot's speaker falls silent (time.time)
    p.hear(u"يا كيو مكتبكم فين")
    p.speak(0.5)                                                       # the hub's own estimate is shorter than the link's
    clock.tick(3.0)
    assert p.hear(u"يا كيو مين اسس كيوب")["ignored"] is True
    p.hub.robot.busy_until = time.time() - 2.0
    clock.tick(5.0)
    assert p.hear(u"يا كيو مين اسس كيوب")["ignored"] is False


def test_stop_phrase_is_honoured_while_q_speaks(tmp_path, clock):
    p = make(tmp_path)
    p.hear(u"يا كيو مكتبكم فين")
    p.speak(20.0)
    clock.tick(3)
    assert p.hear(u"مين اسس كيوب")["ignored"] is True
    for phrase in (u"كفاية", u"بس كده يا كيو", "stop", u"خلاص"):
        assert p.brain["is_stop_phrase"](phrase), phrase
    ev = p.hear(u"كفاية يا كيو")
    assert ev["ignored"] is False
    assert p.replies()[-1] == ("Stop", u"تمام.")                       # the acknowledgement (by voice on the browser path)
    assert p.hub.of("panic")[-1]["text"].startswith("stopped by panic key (stop phrase")   # the cut: page, queue, robot, TV, gesture
    assert p.hub.panic_gen == 1 and p.hub.tts_q.empty()
    assert u"stop phrase: Q stops: كفاية يا كيو" in p.log.getvalue() and u"Q: تمام." in p.log.getvalue()
    # Q is silent now: the next question is answered at once
    assert web.voice_ends(p.hub) < time.monotonic()
    clock.tick(0.1)
    assert p.hear(u"يا كيو مين اسس كيوب")["ignored"] is False and p.replies()[-1][0] == "Founder"


# ---------------------------------------------------------------- the repeat guard and the fallback rate limit
def test_repeat_guard(tmp_path, clock):
    p = make(tmp_path)
    assert p.hear(u"يا كيو مكتبكم فين")["ignored"] is False and p.replies()[-1][0] == "Office"
    clock.tick(30)
    ev = p.hear(u"يا كيو مكتبكم فين")                                  # the same row within 60 s: only 1 content word, not repeated
    assert ev["ignored"] is True and ev["why"].startswith(u"repeat of Office · المكتب ignored (asked again within 60 s; say it with يا كيو to repeat)")
    assert u"repeat of Office · المكتب ignored" in p.log.getvalue() and len(p.replies()) == 1
    clock.tick(1)
    assert p.hear(u"يا كيو مين اسس كيوب")["ignored"] is False and p.replies()[-1][0] == "Founder"   # a different row: answered
    clock.tick(30)                                                     # 61 s after the first office answer
    assert p.hear(u"يا كيو مكتبكم فين")["ignored"] is False and p.replies()[-1][0] == "Office"
    # trigger word + full match + 3 content words: the repeat is honoured
    clock.tick(1)
    assert p.hear(u"يا كيو عايزك تتخرج من الجامعه في شهر ابريل")["ignored"] is False and p.replies()[-1][0] == "Graduation"
    clock.tick(10)
    assert p.hear(u"يا كيو عايزك تتخرج من الجامعه في شهر ابريل")["ignored"] is False and p.replies()[-1][0] == "Graduation"
    clock.tick(10)
    ev = p.hear(u"يا كيو")                                             # the window, then the same row without the trigger: a repeat
    clock.tick(2)
    ev = p.hear(u"تتخرج من الجامعه في شهر ابريل")
    assert ev["ignored"] is True and ev["why"].startswith("repeat of Graduation")
    # the wake reply itself is never a "repeat"
    clock.tick(1)
    assert p.hear(u"يا كيو")["ignored"] is False and p.replies()[-1][0] == "Wake"


def test_repeat_guard_in_lenient_mode_and_configurable(tmp_path, clock):
    p = make(tmp_path, wake="lenient", repeat_after=30.0)
    assert p.hear(u"مكتبكم فين")["ignored"] is False
    clock.tick(20)
    ev = p.hear(u"مكتبكم فين")
    assert ev["ignored"] is True and "within 30 s" in ev["why"]
    clock.tick(11)
    assert p.hear(u"مكتبكم فين")["ignored"] is False and len(p.replies()) == 2


def test_fallback_is_rate_limited(tmp_path, clock):
    p = make(tmp_path)
    ev = p.hear(u"يا كيو الجو عامل ايه")
    assert ev["ignored"] is False and p.replies()[-1] == ("(fallback)", u"معنديش المعلومة دي.")
    clock.tick(5)
    ev = p.hear(u"يا كيو انهارده الجو حلو")
    assert ev["ignored"] is True and ev["why"].startswith("fallback ignored (said 5 s ago") and len(p.replies()) == 1
    clock.tick(5)
    assert p.hear(u"يا كيو مكتبكم فين")["ignored"] is False               # a real row meanwhile is fine
    clock.tick(11)                                                     # 21 s after the fallback
    assert p.hear(u"يا كيو الجو عامل ايه")["ignored"] is False and p.replies()[-1][0] == "(fallback)"


# ---------------------------------------------------------------- the fragment rule (strict)
def test_fragment_rule_in_strict_mode(tmp_path, clock):
    p = make(tmp_path)
    rules = p.brain["rules"]
    assert q.explain(u"في شهر ابريل", rules)[0][0] == pytest.approx(0.72, abs=0.01)   # a partial hit, as on stage (0.8 there)
    p.hear(u"يا كيو")
    clock.tick(2)
    ev = p.hear(u"في شهر ابريل")                                       # inside the window, 2 content words, score 0.72: a fragment
    assert ev["ignored"] is True and "2 content words, score 0.72 < 0.95" in ev["why"] and "Graduation" in ev["why"]
    assert "score 0.72" in p.log.getvalue() and len(p.replies()) == 1
    clock.tick(1)
    assert p.hear(u"مكتبكم فين")["ignored"] is False and p.replies()[-1][0] == "Office"     # 1 content word but a full match
    clock.tick(70)
    # with the trigger word a one-content-word partial hit is still a fragment ("مكاتبكم": one letter off "مكتب", 0.8)...
    assert q.explain(u"مكاتبكم", rules)[0][0] == pytest.approx(0.8, abs=0.01)
    ev = p.hear(u"يا كيو مكاتبكم")
    assert ev["ignored"] is True and "1 content word, score 0.80" in ev["why"]
    # ... two content words with the trigger are a question: answered even at 0.72
    assert p.hear(u"يا كيو في شهر ابريل")["ignored"] is False and p.replies()[-1][0] == "Graduation"
    # lenient has no fragment rule
    lenient = make(tmp_path, wake="lenient")
    assert lenient.hear(u"مكاتبكم")["ignored"] is False and lenient.replies()[-1][0] == "Office"


def test_the_rehearsal_sequence_is_answered_once(tmp_path, clock):
    """5 Dec 2026, 01:44:23: "ما كنتش عايزك تتخرج في الجامعة" -> Q07 (25 s); 01:44:50: "في شهر ابريل" -> Q07 again, in full."""
    p = make(tmp_path)
    p.hear(u"يا كيو")
    clock.tick(2)
    assert p.hear(u"ما كنتش عايزك تتخرج في الجامعة")["ignored"] is False and p.replies()[-1][0] == "Graduation"
    p.speak(25.0)
    clock.tick(27)                                                     # the second fragment, 27 s later, 2 s after the voice
    ev = p.hear(u"في شهر ابريل")
    assert ev["ignored"] is True and len(p.replies()) == 2             # not answered again (the window closed at 10 s; and a repeat / fragment anyway)
    clock.tick(40)                                                     # 69 s after the answer: the repeat guard is over
    assert p.hear(u"في شهر ابريل يا كيو")["ignored"] is False           # said to Q by name, two content words: a question, answered (0.72)
    clock.tick(70)
    assert p.hear(u"يا كيو عايزك تتخرج من الجامعه في شهر ابريل")["ignored"] is False   # the full question, said to Q: answered


def test_page_events_carry_the_reason(tmp_path, clock):
    p = make(tmp_path)
    p.hear(u"يا كيو مكتبكم فين")
    p.speak(3.0)
    ev = p.hear(u"مين اسس كيوب")
    finals = p.hub.of("final")
    assert finals[-1]["ignored"] is True and finals[-1]["why"] == "Q is speaking" and p.hub.history[-1] is not None
    assert "'why': 'Q is speaking'" in repr(ev) or ev["why"] == "Q is speaking"


# ---------------------------------------------------------------- after a panic: the clock, the repeat guard (the 5 Dec review)
def test_panic_resets_the_busy_clock_and_forgets_the_reply_cut(tmp_path, clock):
    """Esc at 1 s into a 40 s answer: the next reply (1 s) must end ~1 s from now, not 40 s (Hub.publish used to add it to the
    stale end of the cut answer), and the question cut may be asked again at once."""
    p = make(tmp_path)
    p.hear(u"يا كيو مكتبكم فين")
    assert p.replies()[-1][0] == "Office" and p.hub.last_reply[1].startswith("Office")
    p.speak(40.0)
    clock.tick(1.0)
    assert web.panic_stop(p.hub, p.brain, p.log, source="Esc key") is True
    assert p.hub.speaking_until == 0.0 and web.voice_ends(p.hub) == float("-inf")
    assert not any(t.startswith("Office") for t in p.hub.answered)        # the repeat guard forgets the reply cut
    p.speak(1.0, rid=2)
    assert web.voice_ends(p.hub) == pytest.approx(clock.t + 1.0, abs=0.01)   # not clock.t + 39 + 1
    clock.tick(1.0 + 1.5 + 0.1)
    p.hub.panic_until = 0.0                                               # the 2 s cooldown over (time.time clock)
    assert p.hear(u"يا كيو مكتبكم فين")["ignored"] is False and p.replies()[-1][0] == "Office"
    # a presentation cut: its title is forgotten too
    p.hub.answered[u"Alex · x"] = clock.t
    p.hub.presentation = {"id": 9, "title": u"Alex · x", "cell": "", "segments": [(None, None, u"a")], "slides": 0, "stop": __import__("threading").Event(), "n": 1}
    p.hub.panic_at = 0.0
    assert web.panic_stop(p.hub, p.brain, p.log, source="Esc key") is True
    assert u"Alex · x" not in p.hub.answered and p.hub.presentation["stop"].is_set()


# ---------------------------------------------------------------- the robot's speaker failing: the laptop plays the chunk
def test_robot_speaker_failure_falls_back_to_the_page(capsys):
    hub = RecordingHub()

    class DeadRobot(object):
        busy_until = 0.0

        def play(self, sr, pcm):
            raise RuntimeError("the robot's player is not running")
    hub.robot = DeadRobot()
    import numpy as np
    pcm = np.zeros(16000, dtype=np.int16)                                 # 1 s
    t0 = time.time()
    ends = web.play_chunk(hub, hub.robot, 1, 16000, pcm, t0, t0)
    assert t0 + 1.0 <= ends <= time.time() + 1.0
    ev = hub.of("audio")[-1]
    assert ev["url"].startswith("/reply_audio/") and ev["where"] == "laptop (robot speaker failed)" and ev["audio_s"] == 1.0
    assert hub.sounds[1][:4] == b"RIFF"                                   # the page can fetch it
    status = hub.of("status")
    assert len(status) == 1 and status[0]["text"] == "robot speaker failed -> laptop: the robot's player is not running"
    assert "robot speaker failed -> laptop" in capsys.readouterr().out
    # the next chunks of the reply: played on the page too, the line not repeated
    ends = web.play_chunk(hub, hub.robot, 1, 16000, pcm, t0, ends)
    assert len(hub.of("audio")) == 2 and len(hub.of("status")) == 1 and "url" in hub.of("audio")[-1]
    assert ends >= t0 + 2.0


# ---------------------------------------------------------------- the worker survives a recogniser error
class FakeDet(object):
    """speech for `talk` frames, then quiet; reset() starts the next phrase."""
    name, ready = "fake", True

    def __init__(self, talk):
        self.talk, self.i = talk, 0

    def update(self, frame, talking=False):
        self.i += 1
        speech = self.i <= self.talk
        return speech, not speech, 80 if speech else 5

    def reset(self):
        self.i = 0


def test_worker_survives_a_recogniser_error(monkeypatch, capsys):
    import numpy as np
    hub = RecordingHub()
    calls = []

    class FlakyASR(object):
        last_conf = -0.1

        def __call__(self, audio, language, beams=None):
            calls.append(len(audio))
            if len(calls) == 1:
                raise RuntimeError("CUDA out of memory")
            return u"يا كيو"
    frames_per_phrase = int(700 / web.FRAME_MS) + int(900 / web.FRAME_MS)      # 0.7 s of voice, then 0.9 s of quiet
    items = [{"cmd": "start", "device": "fake", "rate": 16000}]
    for _ in range(2):
        items += [np.zeros(web.FRAME, dtype=np.int16)] * frames_per_phrase
    done = threading.Event()

    def fake_frames(hub):
        for it in items:
            yield it
        done.set()
        while True:
            time.sleep(0.05)
            yield {"cmd": "noop"}
    monkeypatch.setattr(web, "frames", fake_frames)
    monkeypatch.setattr(web, "is_hallucination", lambda text: False)
    a = types.SimpleNamespace(highpass=0, no_denoise=True, dump=None, silence=600, partial_every=100.0, beams_final=1, language="ar", min_conf=-1.0)
    det = FakeDet(talk=int(700 / web.FRAME_MS))
    t = threading.Thread(target=web.worker, args=(hub, FlakyASR(), det, a, None, None, None), daemon=True)
    t.start()
    assert done.wait(5.0) and t.is_alive()                                # the error did not end the thread
    deadline = time.time() + 3.0
    while len(hub.of("final")) < 1 and time.time() < deadline:
        time.sleep(0.02)
    assert len(calls) == 2 and hub.of("final")[-1]["text"] == u"يا كيو"    # the second phrase was recognised
    status = [e["text"] for e in hub.of("status")]
    assert "recogniser error: RuntimeError: CUDA out of memory" in status
    out = capsys.readouterr()
    assert "Traceback" in out.err and "CUDA out of memory" in out.err and "recogniser error" in out.out


def test_strict_answers_a_whole_scripted_question_without_the_trigger(tmp_path, clock, monkeypatch):
    """6 Dec 2026: Cohere wrote the call as "EQ" and "AQA"; strict mode must not lose a whole scripted question for it.
    The 712 rows live in the real Arabic brain, so this test swaps it in."""
    real = open(os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md"), encoding="utf-8").read()
    monkeypatch.setattr(sys.modules[__name__], "BRAIN", real)
    strict = make(tmp_path)
    ev = strict.hear(u"ايه هو المشروع المعماري الناجح")
    assert ev["ignored"] is False and strict.replies()[-1][0].startswith("712 Q03")
    strict.hub.presentation = None                                       # the presentation (gesture markers) ended; no TTS here
    clock.tick(400)
    assert strict.hear(u"المشروع الناجح ده")["ignored"] is True          # a fragment: not a whole scripted question
    assert strict.hear(u"الجو حلو النهارده")["ignored"] is True
    clock.tick(400)
    ev = strict.hear(u"AQA هي نهاية عشرين سبعة وعشرين")
    assert ev["ignored"] is False and strict.replies()[-1][0].startswith("712 Q04")


def test_scripted_door_stays_shut_for_hall_chatter_and_fragments():
    """The strict-mode door for a whole scripted question (scripted_question) must not open for the hall sentences and
    the heads/tails of the 17 questions that tests/test_brain_fragments.py keeps silent, nor for an MC intro."""
    import importlib
    frag = importlib.import_module("test_brain_fragments")
    brain = web.load_q_brain(os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md"))
    opened = []
    for text in list(frag.HALL) + [u"النهارده بنحتفل بإنجازات فريق كيوب", u"قبل توزيع الجوائز عايزين نشكر الفريق",
                                   u"المشروع الناجح ده", u"في شهر ابريل"]:
        title = web.scripted_question(brain, text)
        if title:
            opened.append((text, title))
    assert opened == [], opened
    # and it opens for the questions themselves, with or without a mis-heard word
    for text in (u"ايه هو المشروع المعماري الناجح", u"هتاخد مكان دكتور أشرف", u"بتركب التطور ازاي", u"هتتخرج في ابريل 2027",
                 u"شايف كيوب في نهاية 2027 هتكون فين", u"ايه اصعب حاجة اتعلمتها",
                 u"ما كنتش عايزك تتخرج في الجامعة"):      # Dr Ashraf's lead-in to Q07: the same answer a few seconds early,
        assert web.scripted_question(brain, text), text   # and the question itself then lands in the busy gate (no double)


def test_scripted_door_opens_for_the_two_short_questions():
    """6 Dec 2026 rehearsal: "وانت عندك كام سنة؟" (712 Q09; "كام" and "عندك" are function words, so one content word) was
    logged "not for Q". A listed phrase heard whole, three words or longer, opens the door; two-word scraps do not.
    Question 1 lives in the "Who is Q? · 712 Q01" row, whose title does not start with the prefix."""
    brain = web.load_q_brain(os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md"))
    for text in (u"وانت عندك كام سنة؟", u"انت عندك كام سنة", u"Q عندك كم سنة؟", u"عندك كم سنة", u"انت عمرك كام"):
        assert (web.scripted_question(brain, text) or "").endswith(u"712 Q09 · عندك كام سنة"), text
    for text in (u"عرفنا بنفسك", u"ممكن تعرفنا بنفسك"):
        assert "712 Q01" in (web.scripted_question(brain, text) or ""), text
    for text in (u"عمرك كام", u"كام سنة", u"سنة", u"مين انت", u"انت مين", u"عندك كام"):
        assert web.scripted_question(brain, text) is None, text
