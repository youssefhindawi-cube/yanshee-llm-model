# -*- coding: utf-8 -*-
"""Markers inside an answer: slides [[slide:alex/alex_p01.mp4]], pauses ⏸ / ⏸⏸ and gestures [[gesture:wave both]]
(q_yanshee.split_segments / pause_pieces / strip_markers), the pipeline that runs such an answer (live_arabic_web.on_sentence
-> say_reply -> present, against a fake voice, TV and gesture layer): slides in order, pauses timed, gestures started at their
segment, a refused gesture logged, the stop phrase, a plain reply staying as it was, present_local for the typed mode, and TV
media in a subfolder (q_tv.parse_action, the robot's sync). No robot, no TV, no voice model.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest tests/test_presentation.py -q"""
import hashlib
import io
import os
import sys
import threading
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "asr"))
import q_gestures  # noqa: E402
import q_tv  # noqa: E402
import q_yanshee as q  # noqa: E402
import live_arabic_web as web  # noqa: E402

ALEX = (u"[[slide:alex/alex_p01.mp4]] أهلاً بكم في مشروع الإسكندرية ⏸ المشروع ده بدأ سنة 2015. "
        u"[[slide:alex/alex_p02.mp4]] هنا الواجهة البحرية. ⏸ "
        u"[[slide:alex/alex_p03.mp4]] وده المخطط العام للمدينة.")
# the demo-day kind of row: no slide, a beat before the punchline and a gesture with it, then the hands go down
JOKE = u"الحكاية بسيطة. ⏸ [[gesture:wave both]] ⏸ أنا الوحيد هنا اللي مش بيشرب قهوة! [[gesture:none]] نرجع للشغل."
PAUSES = u"جملة أولى. ⏸⏸ جملة تانية. ⏸ وخلاص."
MIXED = u"[[gesture:bow]] [[slide:alex/alex_p01.mp4]] مقدمة. ⏸ [[gesture:raise right]] [[slide:alex/alex_p02.mp4]] الواجهة."
REFUSED = u"[[gesture:walk]] أنا مش بمشي هنا. ⏸ [[gesture:Victory]] بس بعرف أفرح."


def until(cond, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


# ---------------------------------------------------------------- the markers
def test_split_presentation_keeps_order_and_pauses():
    segs = q.split_presentation(ALEX)
    assert [s for s, _ in segs] == ["alex/alex_p01.mp4", "alex/alex_p02.mp4", "alex/alex_p03.mp4"]
    assert segs[0][1] == u"أهلاً بكم في مشروع الإسكندرية ⏸ المشروع ده بدأ سنة 2015."
    assert q.split_pauses(segs[0][1]) == [u"أهلاً بكم في مشروع الإسكندرية", u"المشروع ده بدأ سنة 2015."]
    # a ⏸ right before a slide marker belongs to the next segment: the slide is cast, then the silence, then its text
    assert segs[1][1] == u"هنا الواجهة البحرية." and segs[2][1] == u"⏸ وده المخطط العام للمدينة."
    assert q.pause_pieces(segs[2][1]) == [(1, u"وده المخطط العام للمدينة.")]
    # text before the first marker is a segment without a slide; spaces and backslashes in a marker are tolerated
    segs = q.split_presentation(u"مقدمة قصيرة. [[slide: alex\\alex_p05.mp4 ]] الشريحة الخامسة. [[slide:end.png]]")
    assert segs == [(None, u"مقدمة قصيرة."), ("alex/alex_p05.mp4", u"الشريحة الخامسة."), ("end.png", "")]
    # a plain answer is one segment without a slide, and is not a presentation
    assert q.split_presentation(u"رد عادي.") == [(None, u"رد عادي.")]
    assert not q.is_presentation(u"رد عادي ⏸ مع وقفة") and q.is_presentation(ALEX)


def test_has_markers_tells_a_plain_answer_from_a_marked_one():
    assert not q.has_markers(u"رد عادي.") and not q.has_markers("") and not q.has_markers(None)
    assert q.has_markers(u"رد ⏸ عادي") and q.has_markers(u"رد ⏸️ عادي") and q.has_markers(JOKE) and q.has_markers(ALEX)
    assert q.has_markers(u"[[ Gesture : bow ]] نص") and not q.has_markers(u"[[row:x]] نص")   # only slide/gesture markers count


def test_split_segments_with_pauses_and_gestures():
    segs = q.split_segments(JOKE)
    assert segs == [(None, None, u"الحكاية بسيطة."),
                    (None, "wave both", u"⏸ ⏸ أنا الوحيد هنا اللي مش بيشرب قهوة!"),     # the ⏸ before the marker joins the one after it
                    (None, "none", u"نرجع للشغل.")]
    assert q.pause_pieces(segs[1][2]) == [(2, u"أنا الوحيد هنا اللي مش بيشرب قهوة!")]   # two pauses = 2 * PAUSE_S before the line
    assert q.split_segments(u"[[gesture:wave both]] أهلاً.") == [(None, "wave both", u"أهلاً.")]   # a marker first: the first segment
    assert q.split_segments(u"نص [[gesture:bow]]") == [(None, None, u"نص"), (None, "bow", "")]   # a marker last: a gesture with nothing said
    assert q.split_segments(u"[[gesture:wave]] [[gesture:bow]] نص") == [(None, "bow", u"نص")]  # two gestures in a row: the later one
    assert q.split_segments(u"رد عادي.") == [(None, None, u"رد عادي.")]
    assert q.split_segments(u"⏸ [[gesture:look]] نص ⏸") == [(None, "look", u"⏸ نص ⏸")]      # (pause_pieces drops the last one)


def test_split_segments_mixed_with_slides():
    assert q.split_segments(MIXED) == [("alex/alex_p01.mp4", "bow", u"مقدمة."), ("alex/alex_p02.mp4", "raise right", u"⏸ الواجهة.")]
    assert q.split_segments(u"[[slide:a.png]] [[gesture:wave]] نص") == q.split_segments(u"[[gesture:wave]] [[slide:a.png]] نص") == [("a.png", "wave", u"نص")]
    assert q.split_segments(u"[[slide:a.png]][[slide:b.png]] نص") == [("a.png", None, ""), ("b.png", None, u"نص")]   # two slides: a slide with nothing said
    assert q.split_segments(u"[[slide:a.png]] أ [[gesture:bow]] ب [[slide:b.png]] ج") == [("a.png", None, u"أ"), (None, "bow", u"ب"), ("b.png", None, u"ج")]
    assert q.is_presentation(MIXED) and not q.is_presentation(JOKE)


def test_pause_pieces_counts_runs_of_pauses():
    assert q.pause_pieces(PAUSES) == [(0, u"جملة أولى."), (2, u"جملة تانية."), (1, u"وخلاص.")]
    assert q.pause_pieces(u"⏸ ⏸ ب ⏸") == [(2, u"ب")] and q.pause_pieces(u"⏸️⏸️ x") == [(2, "x")] and q.pause_pieces("") == []
    assert q.split_pauses(PAUSES) == [u"جملة أولى.", u"جملة تانية.", u"وخلاص."]


def test_strip_markers_gives_plain_readable_text():
    plain = q.strip_markers(ALEX)
    assert "[[" not in plain and u"⏸" not in plain
    assert plain == u"أهلاً بكم في مشروع الإسكندرية، المشروع ده بدأ سنة 2015. هنا الواجهة البحرية. وده المخطط العام للمدينة."
    assert q.strip_markers(u"hello ⏸ world. ⏸ end") == "hello, world. end"      # a Latin comma after Latin text, none after a full stop
    assert q.for_speech(plain) == plain                                      # nothing left for the voice cleaner to change
    # gesture markers go, a run of pauses is one comma, nothing is left for the page or the log to show
    assert q.strip_markers(JOKE) == u"الحكاية بسيطة. أنا الوحيد هنا اللي مش بيشرب قهوة! نرجع للشغل."
    assert q.strip_markers(PAUSES) == u"جملة أولى. جملة تانية. وخلاص."
    assert q.strip_markers(u"كلمة ⏸⏸ [[gesture:wave both]] كلمة") == u"كلمة، كلمة"
    assert q.strip_markers(MIXED) == u"مقدمة. الواجهة." and q.strip_markers(u"[[gesture:bow]]") == ""


def test_marked_answers_are_not_trimmed_to_max_words():
    long_plain = " ".join(["كلمة"] * 70)
    assert len(q.answer_text({"answer": long_plain}).split()) <= q.MAX_WORDS
    marked = u"[[gesture:wave both]] " + long_plain + u" ⏸ آخر كلمة"
    assert q.answer_text({"answer": marked}) == marked                      # whole: trim_words would cut a marker in half


def test_best_answer_returns_the_raw_cell_and_tv_cell_is_unchanged(tmp_path):
    md = tmp_path / "brain.md"
    md.write_text(u"### Speech-ready quick answers\n\n| الكلمات المفتاحية | السؤال | الرد | TV |\n|---|---|---|---|\n"
                  u"| اهلا, هاي | Greeting · تحية | أهلاً! أنا كيو. | welcome.mp4 |\n"
                  u"| الاسكندريه, مشروع الاسكندريه | Alex · الإسكندرية | %s | |\n"
                  u"| (anything else) | fallback | معنديش المعلومة دي. | |\n" % ALEX, encoding="utf-8")
    rules, fallback = q.load_brain(str(md))
    title, answer = q.best_answer(u"احكيلي عن مشروع الاسكندرية", rules, fallback)
    assert title.startswith("Alex") and answer == ALEX                     # whole, markers included, not trimmed to MAX_WORDS
    assert q.tv_cell(title, rules) == "" and q.tv_cell("Greeting · تحية", rules) == "welcome.mp4"


def test_stop_phrases():
    for s in (u"كفاية يا كيو", u"خلاص", u"بس كده", u"وقّف", u"استوب", u"ستوب", "stop", "ok stop it", "that's enough"):
        assert q.is_stop_phrase(s), s
    for s in (u"مين اسس كيوب", u"احكيلي عن الاسكندرية", "what is cube"):
        assert not q.is_stop_phrase(s), s


# ---------------------------------------------------------------- TV media in a subfolder
def test_parse_action_with_a_subfolder():
    assert q_tv.parse_action("alex/alex_p05.mp4") == {"file": "alex/alex_p05.mp4", "loop": False}
    assert q_tv.parse_action("alex\\alex_p05.mp4 loop") == {"file": "alex/alex_p05.mp4", "loop": True}
    assert q_tv.parse_action("./alex//alex_p05.mp4") == {"file": "alex/alex_p05.mp4", "loop": False}
    assert q_tv.parse_action("welcome.mp4") == {"file": "welcome.mp4", "loop": False}
    assert q_tv.media_name("../etc/passwd") is None and q_tv.media_name("/abs/x.mp4") is None and q_tv.media_name("") is None
    assert q_tv.media_path("/m", "alex/alex_p05.mp4") == os.path.join("/m", "alex", "alex_p05.mp4")
    assert q_tv.media_path("/m", "../x.mp4") is None


def test_laptop_caster_accepts_a_subfolder(tmp_path):
    (tmp_path / "alex").mkdir()
    (tmp_path / "alex" / "alex_p05.mp4").write_bytes(b"v")
    c = q_tv.TvCaster("auto", str(tmp_path), port=0, off_after=0, log=lambda m: None)   # not started: no scan
    note = c.act(q_tv.parse_action("alex/alex_p05.mp4"))
    assert note.startswith("tv: no TV connected yet; alex/alex_p05.mp4 is cast") and c.pending == "alex/alex_p05.mp4"
    assert c.act(q_tv.parse_action("alex/missing.mp4")).startswith("tv: missing alex/missing.mp4")
    assert c.act(q_tv.parse_action("../alex/alex_p05.mp4")).startswith("tv: bad file name")


def test_robot_sync_copies_subfolders_and_casts_the_relative_name(tmp_path, monkeypatch):
    media = tmp_path / "tv_media"
    (media / "alex").mkdir(parents=True)
    (media / "welcome.mp4").write_bytes(b"w")
    (media / "alex" / "alex_p05.mp4").write_bytes(b"p5")
    (media / "alex" / "notes.txt").write_text("not media")
    (media / "_extracted").mkdir()
    (media / "_extracted" / "frame.png").write_bytes(b"source material, stays on the laptop")
    (tmp_path / "q_tv_copy.py").write_text("# q_tv\n")
    cmds, files = [], {}

    def pi(cmd, input=None, timeout=25):
        cmds.append(cmd)
        if "md5sum" in cmd:
            return 0, "".join("%s  %s\n" % (hashlib.md5(d).hexdigest(), p) for p, d in files.items()).encode(), b""
        if cmd.startswith("cat > "):
            files[cmd[len("cat > "):].strip()] = input
        return 0, b"", b""
    monkeypatch.setattr(q_tv, "CACHE", str(tmp_path / "no_last_tv.json"))
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: False)
    c = q_tv.RobotTvCaster(pi, host="192.168.89.49", media_dir=str(media), off_after=0, log=lambda m: None,
                           local_script=str(tmp_path / "q_tv_copy.py")).start()
    assert cmds[0].startswith("mkdir -p /home/pi/tv_media /home/pi/.cache/q_tv /home/pi/tv_media/alex && md5sum /home/pi/q_tv.py /home/pi/tv_media/* /home/pi/tv_media/alex/*")
    assert sorted(files) == ["/home/pi/q_tv.py", "/home/pi/tv_media/alex/alex_p05.mp4", "/home/pi/tv_media/welcome.mp4"]
    note = c.act(q_tv.parse_action("alex/alex_p05.mp4"))
    assert note.startswith("tv (robot): casting alex/alex_p05.mp4")
    assert until(lambda: any("systemd-run" in x for x in cmds))
    cast = [x for x in cmds if "systemd-run" in x][0]
    assert "q_tv.py alex/alex_p05.mp4 --tv-media /home/pi/tv_media" in cast
    c.closed.set()


# ---------------------------------------------------------------- the pipeline with a fake voice, TV and gesture layer
class FakeTTS(object):
    """synth() records what is spoken and yields one chunk of `dur` seconds (so the pipeline's timing is real but short)."""
    name = "fake"

    def __init__(self, order, dur=0.1):
        self.order, self.dur = order, dur

    def synth(self, text):
        self.order.append(("say", text))
        yield 16000, np.zeros(int(16000 * self.dur), dtype=np.int16)


class FakeTv(object):
    def __init__(self, order):
        self.order = order

    def act(self, action):
        self.order.append(("slide", action["file"] if action and action.get("file") else action))
        return "tv: %s" % action.get("file") if action else None       # like TvCaster.act: no note for an empty cell


class FakeGestures(object):
    """act() at a reply's start records ("act", title, text, cell) in calls; a [[gesture:...]] marker records ("gesture", cell)
    in the shared order list (so its place among the slides and spoken pieces can be checked) and in calls."""
    def __init__(self, order):
        self.order, self.calls = order, []

    def act(self, title, text, cell="", marker=None):
        if marker is None:
            self.calls.append(("act", title, text, cell))
            return "gesture: talk"
        self.order.append(("gesture", marker))
        self.calls.append(("marker", marker, text))
        return "gesture: %s (marker)" % marker

    def stop(self, hard=False):
        self.calls.append(("stop",))

    def stop_later(self, delay):
        self.calls.append(("stop_later", round(delay, 1)))


class RecordingHub(web.Hub):
    def __init__(self):
        web.Hub.__init__(self)
        self.events = []

    def publish(self, ev):
        self.events.append(dict(ev, t=time.time()))
        web.Hub.publish(self, ev)

    def of(self, kind):
        return [e for e in self.events if e["type"] == kind]


def make_pipeline(tmp_path, monkeypatch, answer=ALEX, with_voice=True, dur=0.1, gestures=None):
    md = tmp_path / "brain.md"
    md.write_text(u"### Speech-ready quick answers\n\n| الكلمات المفتاحية | السؤال | الرد | TV | Gesture |\n|---|---|---|---|---|\n"
                  u"| اهلا, هاي | Greeting · تحية | أهلاً! أنا كيو. | welcome.mp4 | |\n"
                  u"| الاسكندريه, مشروع الاسكندريه | Alex · الإسكندرية | %s | | |\n"
                  u"| نكته, قول نكته | Joke · نكتة | %s | | talk |\n"
                  u"| وقفه, اتكلم بوقفات | Pauses · وقفات | %s | welcome.mp4 | |\n"
                  u"| مختلط, عرض مختلط | Mixed · مختلط | %s | | |\n"
                  u"| امشي, بتمشي | Refused · ممنوع | %s | | |\n"
                  u"| (anything else) | fallback | معنديش المعلومة دي. | | |\n" % (answer, JOKE, PAUSES, MIXED, REFUSED), encoding="utf-8")
    monkeypatch.setattr(web, "PAUSE_S", 0.3)
    monkeypatch.setattr(web, "SLIDE_GAP_S", 0.1)
    monkeypatch.setattr(web, "READ_S_PER_WORD", 0.02)
    brain = web.load_q_brain(str(md))
    order = []
    hub = RecordingHub()
    hub.tv, hub.gestures = FakeTv(order), gestures or FakeGestures(order)
    tts = FakeTTS(order, dur) if with_voice else None
    if tts is not None:
        threading.Thread(target=web.speaker, args=(hub, tts, None, None), daemon=True).start()
    a = types.SimpleNamespace(no_wake=True, strict_wake=False, wake_window=15.0, dump=None, busy_grace=0.0)   # busy gate without its grace: these tests ask right after a reply
    log = io.StringIO()

    def hear(text):
        ev = {"type": "final", "text": text, "time": "12:00:00", "audio_s": 1.0, "proc_s": 0.1, "conf": -0.2, "unclear": False}
        web.on_sentence(hub, brain, a, log, tts, text, ev, {"until": 0.0})
        return ev
    return hub, tts, order, hear, log


def test_presentation_casts_speaks_and_pauses_in_order(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch)
    hear(u"احكيلي عن مشروع الاسكندرية")
    assert until(lambda: any(e["state"] == "done" for e in hub.of("presentation")), 8.0), order
    assert order == [
        ("act", "Alex · الإسكندرية", q.strip_markers(ALEX), ""),
        ("slide", "alex/alex_p01.mp4"), ("say", u"أهلاً بكم في مشروع الإسكندرية"), ("say", u"المشروع ده بدأ سنة 2015."),
        ("slide", "alex/alex_p02.mp4"), ("say", u"هنا الواجهة البحرية."),
        ("slide", "alex/alex_p03.mp4"), ("say", u"وده المخطط العام للمدينة."),
    ][1:]
    # the gesture: started once for the whole presentation with the plain text, lowered when the last audio ends, never cut
    assert hub.gestures.calls[0] == ("act", "Alex · الإسكندرية", q.strip_markers(ALEX), "")
    assert [c[0] for c in hub.gestures.calls[1:]] == ["stop_later"]
    # the page: one reply (text filled by the segments), a presentation event per slide, then done
    reply = hub.of("reply")
    assert len(reply) == 1 and reply[0]["text"] == "" and reply[0]["presentation"] == 3 and reply[0]["title"] == "Alex"
    pres = hub.of("presentation")
    assert [(e["n"], e["total"], e["slide"], e["state"]) for e in pres] == [
        (1, 3, "alex/alex_p01.mp4", "playing"), (2, 3, "alex/alex_p02.mp4", "playing"), (3, 3, "alex/alex_p03.mp4", "playing"), (3, 3, None, "done")]
    assert pres[0]["text"] == u"أهلاً بكم في مشروع الإسكندرية، المشروع ده بدأ سنة 2015." and pres[1]["text"] == u"هنا الواجهة البحرية."
    # the ⏸: the second piece of slide 1 is sent only after the first has sounded plus the pause
    audio = hub.of("audio")
    assert len(audio) == 4 and audio[1]["t"] - audio[0]["t"] >= 0.1 + 0.3 - 0.05
    # the next slide waits for the previous voice to end (plus the gap)
    assert pres[1]["t"] - audio[1]["t"] >= 0.1 + 0.1 - 0.05
    # the ⏸ written before slide 3's marker: the slide is cast, and its text waits for the silence (counted from the end of
    # the previous voice, like the slide gap: the two overlap)
    assert audio[3]["t"] - audio[2]["t"] >= 0.1 + 0.3 - 0.05
    assert hub.presentation is None
    assert hub.gestures.calls == [("act", "Alex · الإسكندرية", q.strip_markers(ALEX), ""), ("stop_later", 0.0)] or hub.gestures.calls[-1][0] == "stop_later"
    assert u"Q (presentation, 3 slides): " + q.strip_markers(ALEX) in log.getvalue()   # the log keeps the plain text


def test_stop_phrase_ends_the_presentation(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch, dur=0.4)
    hear(u"احكيلي عن مشروع الاسكندرية")
    assert until(lambda: ("say", u"أهلاً بكم في مشروع الإسكندرية") in order)
    # a question meanwhile is ignored and logged; no new reply
    ev = hear(u"مين اسس كيوب")
    assert ev["ignored"] is True and len(hub.of("reply")) == 1 and "ignored during the presentation" in log.getvalue()
    # the stop phrase: the presentation ends, the gesture is lowered, a short acknowledgement is said
    ev = hear(u"كفاية يا كيو")
    assert ev["ignored"] is False
    assert until(lambda: ("say", u"تمام.") in order, 5.0), order
    assert until(lambda: hub.presentation is None)
    kinds = [c[0] for c in hub.gestures.calls]
    assert kinds[1] == "stop" and "stop_later" not in kinds[:kinds.index("stop")]   # lowered at once (the ack's own stop_later may follow)
    assert any(e["state"] == "stopped" for e in hub.of("presentation"))
    assert not any(e["state"] == "done" for e in hub.of("presentation"))
    slides = [x for x in order if x[0] == "slide"]
    assert len(slides) <= 2 and ("say", u"وده المخطط العام للمدينة.") not in order    # the last slide never came
    ack = hub.of("reply")[-1]
    assert ack["text"] == u"تمام." and ack["title"] == "Stop"
    time.sleep(0.6)
    assert ("say", u"وده المخطط العام للمدينة.") not in order                         # and does not come later either
    # afterwards (once the ack has sounded: the busy gate) Q answers normally again
    assert until(lambda: web.voice_ends(hub) < time.monotonic())
    hear(u"هاي")
    assert until(lambda: ("say", u"أهلاً! أنا كيو.") in order)


def test_plain_reply_is_unchanged(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch)
    puts = []
    real_put = hub.tts_q.put
    monkeypatch.setattr(hub.tts_q, "put", lambda item: (puts.append(item), real_put(item)))
    hear(u"هاي")
    assert until(lambda: ("say", u"أهلاً! أنا كيو.") in order)
    assert order[:2] == [("slide", "welcome.mp4"), ("say", u"أهلاً! أنا كيو.")]      # the row's TV column, then the voice
    assert puts == [(1, u"أهلاً! أنا كيو.")]                                        # the plain (id, text) tuple, not a segment item
    reply = hub.of("reply")
    assert len(reply) == 1 and reply[0] == dict(type="reply", id=1, title="Greeting", text=u"أهلاً! أنا كيو.", t=reply[0]["t"])
    assert hub.of("presentation") == [] and hub.presentation is None
    assert hub.gestures.calls[0] == ("act", "Greeting · تحية", u"أهلاً! أنا كيو.", "")
    assert until(lambda: ("stop_later", 0.1) in hub.gestures.calls)
    assert [e["type"] for e in hub.events] == ["final", "reply", "tv", "gesture", "audio"]
    assert "Q: أهلاً! أنا كيو." in log.getvalue()


def test_presentation_without_a_voice_still_turns_the_slides(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch, with_voice=False)
    hear(u"احكيلي عن مشروع الاسكندرية")
    assert until(lambda: any(e["state"] == "done" for e in hub.of("presentation")), 8.0)
    assert [x for x in order if x[0] == "slide"] == [("slide", "alex/alex_p01.mp4"), ("slide", "alex/alex_p02.mp4"), ("slide", "alex/alex_p03.mp4")]
    assert hub.of("audio") == [] and hub.presentation is None


def audible(hub):
    """The audio chunks and gesture markers in the order they reach the listener (the fake voice records a 'say' when it
    synthesises, which runs ahead of the playback; the audio events are published when a chunk is sent to play)."""
    return [("audio", round(e["audio_s"], 1)) if e["type"] == "audio" else ("gesture", e["text"]) for e in hub.events if e["type"] in ("audio", "gesture") and (e["type"] == "audio" or "(marker)" in e["text"] or "ignored" in e["text"])]


def test_pause_only_answer_goes_through_present_with_the_row_tv_and_timed_pauses(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch)
    hear(u"اتكلم بوقفات")
    assert until(lambda: hub.presentation is None and len(hub.of("audio")) == 3, 8.0), order
    # the row's TV column plays as for a plain reply (the answer has no slides); no slide is cast
    assert order[0] == ("slide", "welcome.mp4") and [x for x in order if x[0] == "slide"] == [("slide", "welcome.mp4")]
    assert [x for x in order if x[0] == "say"] == [("say", u"جملة أولى."), ("say", u"جملة تانية."), ("say", u"وخلاص.")]
    # the page: one reply with the plain text at once (as a plain reply), no "presentation" (slide n/N) events
    reply = hub.of("reply")
    assert len(reply) == 1 and reply[0]["text"] == u"جملة أولى. جملة تانية. وخلاص." and "presentation" not in reply[0]
    assert hub.of("presentation") == []
    # the pauses: ⏸⏸ is two pauses (2 * 0.3 s) after the first chunk (0.1 s), ⏸ one
    audio = hub.of("audio")
    assert audio[1]["t"] - audio[0]["t"] >= 0.1 + 0.6 - 0.05 and audio[1]["t"] - audio[0]["t"] < 0.1 + 0.6 + 0.4
    assert audio[2]["t"] - audio[1]["t"] >= 0.1 + 0.3 - 0.05 and audio[2]["t"] - audio[1]["t"] < 0.1 + 0.3 + 0.4
    # the row's gesture plan once for the whole answer, lowered when the voice ends
    assert hub.gestures.calls[0] == ("act", "Pauses · وقفات", u"جملة أولى. جملة تانية. وخلاص.", "")
    assert [c[0] for c in hub.gestures.calls[1:]] == ["stop_later"]
    assert "Q (with markers, 1 segments): جملة أولى. جملة تانية. وخلاص." in log.getvalue()


def test_gesture_markers_start_at_their_segment(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch, dur=0.2)
    hear(u"قول نكته")
    assert until(lambda: hub.presentation is None and len(hub.of("audio")) == 3, 8.0), order
    # the row's own plan at the start (its cell, "talk"), then each marker as the voice reaches its segment, then the lowering
    assert hub.gestures.calls[0] == ("act", "Joke · نكتة", q.strip_markers(JOKE), "talk")
    assert hub.gestures.calls[1] == ("marker", "wave both", u"أنا الوحيد هنا اللي مش بيشرب قهوة! نرجع للشغل.")   # paced on what is left to say
    assert hub.gestures.calls[2] == ("marker", "none", u"نرجع للشغل.")
    assert hub.gestures.calls[3][0] == "stop_later" and len(hub.gestures.calls) == 4
    # what the listener gets, in order: first line, the wave, (two pauses), the punchline, hands down, the last line
    assert audible(hub) == [("audio", 0.2), ("gesture", "gesture: wave both (marker)"), ("audio", 0.2), ("gesture", "gesture: none (marker)"), ("audio", 0.2)]
    a, g = hub.of("audio"), [e for e in hub.of("gesture") if "(marker)" in e["text"]]
    assert g[0]["t"] >= a[0]["t"] + 0.2 - 0.05                 # the wave starts when the first line has sounded, not before
    assert a[1]["t"] >= g[0]["t"] + 0.6 - 0.05                 # ... then the two pauses, then the punchline
    assert g[1]["t"] >= a[1]["t"] + 0.2 - 0.05 and a[2]["t"] >= g[1]["t"]
    assert hub.of("tv") == []                                           # no TV action in the row, no slide
    assert [x for x in order if x[0] == "slide"] == [("slide", None)]   # the row's empty TV cell, as for a plain reply
    assert hub.of("reply")[0]["text"] == q.strip_markers(JOKE)
    assert "Q (with markers, 3 segments): " + q.strip_markers(JOKE) in log.getvalue()


def test_gesture_markers_mixed_with_slides(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch)
    hear(u"عرض مختلط")
    assert until(lambda: any(e["state"] == "done" for e in hub.of("presentation")), 8.0), order
    assert [x for x in order if x[0] != "say"] == [("slide", "alex/alex_p01.mp4"), ("gesture", "bow"), ("slide", "alex/alex_p02.mp4"), ("gesture", "raise right")]
    assert [x for x in order if x[0] == "say"] == [("say", u"مقدمة."), ("say", u"الواجهة.")]
    pres = hub.of("presentation")
    assert [(e["n"], e["slide"], e["text"], e["state"]) for e in pres] == [
        (1, "alex/alex_p01.mp4", u"مقدمة.", "playing"), (2, "alex/alex_p02.mp4", u"الواجهة.", "playing"), (2, None, "", "done")]
    assert hub.of("reply")[0]["presentation"] == 2 and hub.of("reply")[0]["text"] == ""


def test_gesture_markers_fire_without_a_voice_too(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch, with_voice=False)
    hear(u"قول نكته")
    assert until(lambda: hub.presentation is None, 8.0)
    assert [x for x in order if x[0] == "gesture"] == [("gesture", "wave both"), ("gesture", "none")]
    assert hub.of("audio") == [] and hub.of("presentation") == []


def test_refused_gesture_marker_is_logged_and_ignored(tmp_path, monkeypatch, capsys):
    # the real gesture layer, pointed at a port where nothing listens: the marker's allow-list is checked before any REST call
    lines = []
    port = __import__("socket").socket()
    port.bind(("127.0.0.1", 0))
    addr = "127.0.0.1:%d" % port.getsockname()[1]
    port.close()
    g = q_gestures.Gestures(log=lines.append).start(addr)
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch, gestures=g)
    hear(u"بتمشي")
    assert until(lambda: hub.presentation is None and len(hub.of("audio")) == 2, 8.0), order
    notes = [e["text"] for e in hub.of("gesture")]
    assert "gesture marker [[gesture:walk]] refused: not an upper-body motion; ignored" in notes
    assert any(n.startswith("gesture: Victory (talk, marker)") for n in notes)       # the allowed one went to the layer
    assert [x for x in order if x[0] == "say"] == [("say", u"أنا مش بمشي هنا."), ("say", u"بس بعرف أفرح.")]   # the voice went on
    assert "gesture marker [[gesture:walk]] refused" in capsys.readouterr().out
    assert not any("Traceback" in l for l in lines) and not any("walk" in l for l in lines)   # nothing reached the REST side for it
    g.close()


def test_stop_phrase_ends_an_answer_with_pauses(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch, dur=0.4)
    hear(u"اتكلم بوقفات")
    assert until(lambda: ("say", u"جملة أولى.") in order)
    ev = hear(u"خلاص")
    assert ev["ignored"] is False
    assert until(lambda: ("say", u"تمام.") in order, 5.0), order
    assert until(lambda: hub.presentation is None)
    assert hub.gestures.calls[1] == ("stop",)
    assert hub.of("presentation") == []                                     # no slides: nothing for the slide bar
    time.sleep(1.2)
    assert ("say", u"وخلاص.") not in order                                  # the last piece never came
    assert "ignored during the answer" not in log.getvalue()                 # the stop phrase itself was not ignored
    assert until(lambda: web.voice_ends(hub) < time.monotonic())             # the ack has sounded: the busy gate opens
    hear(u"هاي")
    assert until(lambda: ("say", u"أهلاً! أنا كيو.") in order)


def test_present_local_speaks_segments_with_pauses(monkeypatch):
    order = []
    monkeypatch.setattr(q, "speak", lambda text, yan, echo=True: order.append(("say", text)))
    monkeypatch.setattr(q.time, "sleep", lambda s: order.append(("sleep", s)))
    q.present_local(ALEX, None, tv=FakeTv(order), pause=0.8, gap=0.5)
    assert order == [
        ("slide", "alex/alex_p01.mp4"), ("say", u"أهلاً بكم في مشروع الإسكندرية"), ("sleep", 0.8), ("say", u"المشروع ده بدأ سنة 2015."),
        ("sleep", 0.5), ("slide", "alex/alex_p02.mp4"), ("say", u"هنا الواجهة البحرية."),
        ("sleep", 0.5), ("slide", "alex/alex_p03.mp4"), ("sleep", 0.8), ("say", u"وده المخطط العام للمدينة.")]


def test_present_local_prints_gesture_tags_and_drives_a_gesture_layer(monkeypatch, capsys):
    order = []
    monkeypatch.setattr(q, "speak", lambda text, yan, echo=True: order.append(("say", text)))
    monkeypatch.setattr(q.time, "sleep", lambda s: order.append(("sleep", s)))
    q.present_local(JOKE, None, tv=None, pause=0.8, gap=0.5)                 # typed mode, no robot: the tags are printed
    out = capsys.readouterr().out
    assert out.splitlines() == [u"Q: " + q.strip_markers(JOKE), "[gesture: wave both]", "[gesture: none]"]
    assert order == [("say", u"الحكاية بسيطة."), ("sleep", 1.6), ("say", u"أنا الوحيد هنا اللي مش بيشرب قهوة!"), ("say", u"نرجع للشغل.")]
    # with a gesture layer (the robot): each marker goes to act(marker=...) with what is left to say, then stop() at the end
    g = FakeGestures(order)
    g.stop = lambda hard=False: order.append(("gstop",))
    del order[:]
    q.present_local(JOKE, None, tv=None, pause=0.8, gap=0.5, gestures=g, title="Joke · نكتة", cell="talk")
    assert order == [("say", u"الحكاية بسيطة."), ("gesture", "wave both"), ("sleep", 1.6), ("say", u"أنا الوحيد هنا اللي مش بيشرب قهوة!"),
                     ("gesture", "none"), ("say", u"نرجع للشغل."), ("gstop",)]
    assert g.calls == [("marker", "wave both", u"أنا الوحيد هنا اللي مش بيشرب قهوة! نرجع للشغل."), ("marker", "none", u"نرجع للشغل.")]
    capsys.readouterr()
    g.act = lambda *a, **k: 1 / 0                                            # a failing layer never stops the voice
    del order[:]
    q.present_local(u"[[gesture:bow]] نص", None, gestures=g)
    assert order == [("say", u"نص"), ("gstop",)] and "gesture marker failed" in capsys.readouterr().out


# ---------------------------------------------------------------- the gesture layer's side of a marker (no robot)
def test_gesture_plan_for_a_marker():
    talk, greet = "Vision · الرؤية", "Greeting · تحية"
    label, steps, note = q_gestures.plan(talk, "a b c d e f", "", marker="wave both")
    assert label == "wave both" and steps[0] == ("motion", "wave", "both", 1) and steps[1][0] == "talk"   # the built-in, then the row's head turns
    assert note == "gesture: wave both (talk, marker), then the row's head turns"
    assert q_gestures.plan(talk, "x", "", marker="none") == ("none", [], "gesture: none (talk, marker)")
    assert q_gestures.plan(greet, "x", "none", marker="Victory")[1] == [("motion", "Victory", "", 1)]   # row plan "none": nothing after
    assert q_gestures.plan(talk, "x", "", marker="head left x2")[1][0] == ("motion", "head", "left", 2)
    assert q_gestures.plan(talk, " ".join(["w"] * 30), "", marker="talk")[1] == [("talk", 13.5)]       # paced on what is left to say
    assert q_gestures.plan(talk, "x", "", marker="H_Wave_B")[1][0] == ("motion", "H_Wave_B", "", 1)
    assert q_gestures.plan(talk, "x", "", marker="walk") == (None, [], "gesture marker [[gesture:walk]] refused: not an upper-body motion; ignored")
    assert q_gestures.plan(talk, "x", "", marker="") == (None, [], "gesture marker [[gesture:]] is empty; ignored")
    assert q_gestures.plan(talk, "x", "")[1][0][0] == "talk"                                            # no marker: as before


def test_gesture_layer_refuses_a_marker_without_a_robot_call():
    lines = []
    g = q_gestures.Gestures(log=lines.append)
    g.enabled, g.ip, g.port = True, "127.0.0.1", 9             # never started: a REST call would be logged as a failure
    assert g.act("Vision · الرؤية", "x", marker="walk") == "gesture marker [[gesture:walk]] refused: not an upper-body motion; ignored"
    assert not g.busy() and g.current is None and lines == [] and g.stats["sent"] == 0
    assert q_gestures.Gestures().act("Vision · الرؤية", "x", marker="walk") is None   # off: a no-op as every other call


def test_sound_markers_stay_in_the_text_and_are_split_out_for_the_voice():
    """[[sound:NAME]] is a marker for the voice stream: has_markers sees it, strip_markers drops it, split_segments keeps
    it inside the segment's text (it is not a gesture), sound_pieces() takes it apart for present()."""
    ans = u"مريم! [[gesture:clap]] [[sound:applause]] ⏸ شكراً"
    assert q.has_markers(u"اسم [[sound:applause]]") and not q.has_markers(u"اسم")
    assert q.strip_markers(ans) == u"مريم! شكراً"          # "!" already ends the piece: no comma for the ⏸
    assert q.split_segments(ans) == [(None, None, u"مريم!"), (None, "clap", u"[[sound:applause]] ⏸ شكراً")]
    assert q.pause_pieces(u"[[sound:applause]] ⏸ شكراً") == [(0, u"[[sound:applause]]"), (1, u"شكراً")]
    assert q.sound_pieces(u"[[sound:applause]]") == [("sound", "applause")]
    assert q.sound_pieces(u"قبل [[sound: Applause ]] بعد") == [("say", u"قبل"), ("sound", "Applause"), ("say", u"بعد")]
    assert q.sound_pieces(u"كلام بس") == [("say", u"كلام بس")] and q.sound_pieces("") == []
    assert web.load_sound("applause") is not None and web.load_sound("applause")[1].dtype == np.int16
    assert web.load_sound("no_such_clip") is None and web.load_sound("../q_yanshee.py") is None and web.load_sound("") is None
    assert os.path.isfile(os.path.join(ROOT, "sounds", "applause.wav"))


def test_sound_marker_plays_the_clip_in_the_voice_stream(tmp_path, monkeypatch):
    """An answer "name [[gesture:clap]] [[sound:applause]]": the name is voiced, the gesture starts when it ends, the clip
    is the next audio chunk (4.5 s, a "sound" event), a missing clip is noted and skipped; the busy gate covers the clip."""
    ans = u"مريم! [[gesture:wave both]] [[sound:applause]] [[sound:no_such_clip]] ⏸ شكراً"
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch, answer=ans)
    hear(u"احكيلي عن مشروع الاسكندرية")
    assert until(lambda: hub.presentation is None and ("say", u"شكراً") in order, 10.0), order
    audio = hub.of("audio")
    assert [e["audio_s"] for e in audio] == [0.1, 4.5, 0.1]
    assert audio[1]["t"] >= audio[0]["t"] + 0.1 - 0.05 and audio[2]["t"] >= audio[1]["t"] + 4.5 + 0.3 - 0.1
    sounds = [e["text"] for e in hub.of("sound")]
    assert sounds == ["sound: applause (4.5 s)", "sound marker [[sound:no_such_clip]]: no sounds/no_such_clip.wav; ignored"]
    assert any(c[0] == "marker" and c[1] == "wave both" for c in hub.gestures.calls)
