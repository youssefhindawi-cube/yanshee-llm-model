# -*- coding: utf-8 -*-
"""The awards ceremony (q_awards.py, its hooks in asr/live_arabic_web.py, the → / ← keys in asr/panic_key.py): the trigger
phrases (and the 712 Q16 question that must not start it), the next / previous / jump / end vocabulary, the composed line per
recipient, the state machine against the fake pipeline of test_presentation (fake voice, TV and gestures), a next queued
during a call, the auto-arm after 712 Q17, Esc twice, the arrow keys through a fake pynput, GET/POST /awards and the SSE
event. A fake awards.json (3 awards, 6 recipients, one tbd, one with a note) is written to tmp_path; no robot, TV or voice.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest tests/test_awards_mode.py -q"""
import io
import json
import os
import sys
import threading
import time
import types
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "asr"))
import q_awards as A  # noqa: E402
import q_yanshee as q  # noqa: E402
import panic_key  # noqa: E402
import live_arabic_web as web  # noqa: E402
from test_presentation import FakeGestures, FakeTTS, FakeTv, RecordingHub, until  # noqa: E402
from test_panic_key import FakeKeyboard  # noqa: E402

Q17 = u"قد أمتلك يوماً ذاكرة أكبر من ذاكرتكم. ⏸ [[gesture:bow]] شكراً لكل إنسان ساهم في هذه الرحلة."
Q16 = u"الحقيقة أنني أنتظر منكم شيئاً واحداً. [[gesture:raise right]] استمروا في الحلم."

DATA = {"version": 2,
        "tiers": [{"id": "trophy", "en": "Trophies", "ar": u"الدروع", "card": "awards/tier_trophy.mp4"},
                  {"id": "big_trophy", "en": "Big trophies", "ar": u"الكؤوس", "card": "awards/tier_big_trophy.mp4"},
                  {"id": "stage", "en": "Announced on stage", "ar": u"يُعلن على المسرح", "card": "awards/tier_stage.mp4"}],
        "awards": [{"id": "spark", "en": "The Spark Award", "ar": u"جائزة الإبداع", "category": "Individual", "card": "awards/card_spark.mp4"},
                   {"id": "lead", "en": "The Leadership Award", "ar": u"جائزة القيادة", "category": "Managers", "card": "awards/card_lead.mp4"},
                   {"id": "film", "en": "Best Department Film", "ar": u"جائزة أفضل فيلم", "category": "Best department film", "card": "awards/card_film.mp4"}],
        "recipients": [
            {"order": 1, "sheet_no": 1, "tier": "trophy", "tier_en": "Trophies", "tier_ar": u"الدروع", "award": "spark", "studio": "CDS", "name_en": "Mariam Shrief Ramadan", "name_ar": u"مريم شريف رمضان", "prize_en": "Trophy + Certificate",
             "prize_ar": u"درع وشهادة", "note_en": "", "note_ar": "", "photo": "awards/photos/01.jpg", "clip": "awards/01_mariam.mp4", "tbd": False},
            {"order": 2, "sheet_no": 2, "tier": "trophy", "tier_en": "Trophies", "tier_ar": u"الدروع", "award": "spark", "studio": "OPET", "name_en": "Ahmed Ali", "name_ar": u"أحمد علي", "prize_en": "Certificate", "prize_ar": u"شهادة",
             "note_en": "youngest member", "note_ar": u"أصغر عضو في الفريق", "photo": "awards/photos/02.jpg", "clip": "awards/02_ahmed.mp4", "tbd": False},
            {"order": 3, "sheet_no": 3, "tier": "big_trophy", "tier_en": "Big trophies", "tier_ar": u"الكؤوس", "award": "lead", "studio": "Management", "name_en": "Sara Nabil", "name_ar": u"سارة نبيل", "prize_en": "Trophy", "prize_ar": u"درع",
             "note_en": "", "note_ar": "", "photo": "awards/photos/03.jpg", "clip": "awards/03_sara.mp4", "tbd": False},
            {"order": 4, "sheet_no": 4, "tier": "big_trophy", "tier_en": "Big trophies", "tier_ar": u"الكؤوس", "award": "lead", "studio": "CTS", "name_en": "Omar Hassan", "name_ar": u"عمر حسن", "prize_en": "Trophy", "prize_ar": u"درع",
             "note_en": "", "note_ar": "", "photo": "awards/photos/04.jpg", "clip": "awards/04_omar.mp4", "tbd": False},
            {"order": 5, "sheet_no": 5, "tier": "stage", "tier_en": "Announced on stage", "tier_ar": u"يُعلن على المسرح", "award": "film", "studio": "All departments", "name_en": "", "name_ar": "", "prize_en": "Trophy", "prize_ar": u"درع",
             "note_en": "", "note_ar": "", "photo": "", "clip": "", "tbd": True},
            {"order": 6, "sheet_no": 6, "tier": "stage", "tier_en": "Announced on stage", "tier_ar": u"يُعلن على المسرح", "award": "film", "studio": "CTS", "name_en": "Nour Adel", "name_ar": u"نور عادل", "prize_en": "Trophy", "prize_ar": u"درع",
             "note_en": "", "note_ar": "", "photo": "awards/photos/06.jpg", "clip": "awards/06_nour.mp4", "tbd": False}]}


def write_json(tmp_path, data=DATA, shuffle=False):
    d = dict(data)
    if shuffle:
        d["recipients"] = list(reversed(data["recipients"]))
    p = tmp_path / "awards.json"
    p.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    return str(p)


# ---------------------------------------------------------------- the data
def test_load_sorts_by_order_and_checks_awards(tmp_path):
    d = A.load(write_json(tmp_path, shuffle=True))
    assert [r["order"] for r in d["recipients"]] == [1, 2, 3, 4, 5, 6] and list(d["by_id"]) == ["spark", "lead", "film"]
    assert d["recipients"][4]["tbd"] is True and d["recipients"][0]["tbd"] is False
    bad = dict(DATA, recipients=[dict(DATA["recipients"][0], award="nope")])
    (tmp_path / "bad.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(ValueError, match="unknown award"):
        A.load(str(tmp_path / "bad.json"))
    assert A.default_path(str(tmp_path)) is None                              # no tv_media/awards/awards.json there: awards mode off
    (tmp_path / "awards").mkdir()
    (tmp_path / "awards" / "awards.json").write_text("{}")
    assert A.default_path(str(tmp_path)) == str(tmp_path / "awards" / "awards.json")


# ---------------------------------------------------------------- what is heard
def test_trigger_phrases():
    for s in (u"يلا نكرم الفريق", u"نبدأ التكريم", u"نبدأ توزيع الجوائز", u"يلا نوزع الجوائز", u"نعلن الجوائز", u"يلا نعلن الأسماء", u"ابدأ التكريم",
              u"ابدأ الجوائز", u"مراسم التكريم", "let's announce", "start the awards", u"يا كيو نبدأ التكريم", u"يلا يا كيو نبدأ التكريم بقى",
              u"طيب نبدأ توزيع الجوائز", "ok Q let's announce the awards",
              # 7 Dec 2026, live: "الجوايز" heard as "الجايز"; and more of the MC's phrasings
              u"ماشي يلا بينا نوزع الجايز", u"يلا بينا نوزع الجوايز", u"يلا نوزع الجايزه", u"نبدأ توزيع الجواز", u"ماشي نبدأ التوزيع",
              u"نعلن الفايزين", u"يلا نسلم الجوائز", u"نبدأ تكريم الفريق",
              u"يلا يا كيو نوزع الجايز", "ok let's give the awards"):
        assert A.is_trigger(s), s
    for s in (u"الجوائز على الطاولة", u"قبل توزيع الجوائز", u"عايز حاجه مننا قبل ما نبدا توزيع الجوائز", u"الجوائز", u"التكريم", u"جوائز",
              u"مين اسس كيوب", u"احكيلي عن الاسكندرية", u"مش هنبدأ التكريم دلوقتي", u"بعد ما نبدأ التكريم", "the awards", "", u"يا كيو",
              u"نبدأ الحفل", u"يلا نبدأ الحفل",                                      # the MC opens the evening with it: too generic
              u"يلا", u"يلا بينا", u"ماشي يلا", u"نوزع", u"الجايز", u"يلا بينا نتصور", u"يلا بينا نتعشى", u"جايز نبدأ بعدين",   # hall talk
              u"عايز حاجة قبل ما نوزع الجايز", u"قبل تكريم الفريق", u"يلا التكريم", u"يلا بينا نوزع",   # one content word: the rule                 # 712 Q16 with the recogniser's spelling
              u"هل نبدأ التكريم؟", u"نكرم الفريق إمتى؟", u"نبدأ التكريم ولا نستنى", u"هل نبدأ التكريم", "when do we start the awards?"):   # questions
        assert not A.is_trigger(s), s
    assert A.is_question(u"خلص التكريم؟") and A.is_question(u"نكرم الفريق إمتى") and A.is_question(u"خلصنا ولا لسه") and not A.is_question(u"يلا نكرم الفريق")


def test_next_previous_end_and_jump_words():
    for s in (u"التالي", u"اللي بعده", u"بعده", u"بعدين", u"يلا كمل", u"كمل التالي", u"التاني", u"اللي بعد كده", u"يلا التالي", u"التالي يلا", "next", "go on",
              u"يا كيو التالي", u"التالي يا كيو", u"طيب التالي", u"التالي.", "Next!"):
        assert A.is_next(s), s
    for s in (u"احكيلي عن اللي بعده", u"مين اسس كيوب", u"السابق", "", u"التالي ايه",
              u"يلا", u"كمل", u"كملي", u"كمّل", u"يا كيو يلا", u"يلا بقى"):              # the MC's words to the hall: not "next" by themselves
        assert not A.is_next(s), s
    for s in (u"يلا", u"كمل", u"يا كيو يلا", u"يا كيو ابدأ", "start", u"يلا كمل"):     # with the wake word they start the armed ceremony (on_sentence)
        assert A.is_go(s), s
    assert not A.is_go(u"يلا نكرم الفريق") and not A.is_go(u"التالي") and not A.is_go(u"يلا ننزل")
    for s in (u"السابق", u"اللي قبله", u"ارجع", u"رجع", u"قبله", "back", "previous", u"يا كيو ارجع"):
        assert A.is_prev(s), s
    assert not A.is_prev(u"التالي") and not A.is_prev(u"ارجع للاسكندرية")
    for s in (u"اقفل التكريم", u"خلص التكريم", u"يا كيو خلص التكريم", "end the awards", u"خلاص اقفل التكريم"):
        assert A.is_end(s), s
    assert not A.is_end(u"كفاية") and not A.is_end(u"التالي")
    for s in (u"خلصنا التكريم ولا لسه؟", u"خلص التكريم؟", u"هل خلص التكريم", u"خلص التكريم امتى", u"مش هنقفل التكريم", "did we end the awards?"):
        assert not A.is_end(s), s                                                 # questions about it, not the order to end it
    assert A.wanted_number(u"رقم خمسة") == 5 and A.wanted_number("number 5") == 5 and A.wanted_number(u"يا كيو رقم اتناشر") == 12 and A.wanted_number(u"رقم ٣") == 3
    assert A.wanted_number(u"خمسة") is None and A.wanted_number(u"مين اسس كيوب") is None
    d = {"awards": DATA["awards"], "by_id": dict((a["id"], a) for a in DATA["awards"])}
    assert A.wanted_award(u"جائزة الإبداع", d)["id"] == "spark" and A.wanted_award(u"يا كيو جائزة القيادة", d)["id"] == "lead"
    assert A.wanted_award("the spark award", d)["id"] == "spark" and A.wanted_award(u"جائزة أفضل فيلم", d)["id"] == "film"
    assert A.wanted_award(u"جائزة الإبداع دي بتتاخد على ايه بالظبط", d) is None             # a question about it, not a jump
    assert A.wanted_award(u"الجوائز على الطاولة", d) is None


# ---------------------------------------------------------------- the lines
def test_composed_lines(tmp_path, monkeypatch):
    d = A.load(write_json(tmp_path))
    monkeypatch.setattr(A, "clap_cell", lambda: "clap")
    r = d["recipients"]
    first = A.compose(r[0], d, prev_award=None, first=True)
    # the first call: the tier's card and line, the award's card and header, the clip with the award, the prize, the studio, the name
    assert first == (u"[[slide:awards/tier_trophy.mp4]] نبدأ بالدروع. "
                     u"[[slide:awards/card_spark.mp4]] الجائزة الأولى: جائزة الإبداع، للأفراد. "
                     u"[[slide:awards/01_mariam.mp4]] جائزة الإبداع، درع وشهادة، من استوديو التصميم: ⏸ مريم شريف رمضان! [[gesture:clap]] [[sound:applause]]")
    assert q.split_segments(first) == [("awards/tier_trophy.mp4", None, u"نبدأ بالدروع."), ("awards/card_spark.mp4", None, u"الجائزة الأولى: جائزة الإبداع، للأفراد."),
                                       ("awards/01_mariam.mp4", None, u"جائزة الإبداع، درع وشهادة، من استوديو التصميم: ⏸ مريم شريف رمضان!"), (None, "clap", u"[[sound:applause]]")]
    assert q.pause_pieces(u"⏸ مريم شريف رمضان!") == [(A.REVEAL_PAUSES, u"مريم شريف رمضان!")]       # the name after REVEAL_PAUSES of silence
    # same award and tier as the call before: no headers; the prize is said once per recipient; the note after the name, one pause before it
    second = A.compose(r[1], d, prev_award="spark", prev_tier="trophy")
    assert second == u"[[slide:awards/02_ahmed.mp4]] جائزة الإبداع، شهادة، من أوبت: ⏸ أحمد علي! ⏸ أصغر عضو في الفريق [[gesture:clap]] [[sound:applause]]"
    assert second.startswith("[[slide:") and "[[gesture:clap]]" in second and second.count(u"شهادة") == 1
    # the tier and the award change: the tier's card ("وننتقل..."), then the header on the award's card, with the category
    third = A.compose(r[2], d, prev_award="spark", prev_tier="trophy")
    assert third.startswith(u"[[slide:awards/tier_big_trophy.mp4]] وننتقل دلوقتي إلى الكؤوس. [[slide:awards/card_lead.mp4]] والجائزة التالية: جائزة القيادة، للمديرين. "
                            u"[[slide:awards/03_sara.mp4]] جائزة القيادة، درع، من الإدارة: ⏸ سارة نبيل! [[gesture:clap]] [[sound:applause]]")
    assert A.compose(r[3], d, prev_award="lead", prev_tier="big_trophy") == u"[[slide:awards/04_omar.mp4]] جائزة القيادة، درع، من الاستوديو التقني: ⏸ عمر حسن! [[gesture:clap]] [[sound:applause]]"
    # only the award changes (same tier): the award's card alone; only the tier changes: the tier's card alone
    assert A.compose(r[2], d, prev_award="spark", prev_tier="big_trophy").startswith(u"[[slide:awards/card_lead.mp4]] والجائزة التالية")
    assert A.compose(r[3], d, prev_award="lead", prev_tier="trophy").startswith(u"[[slide:awards/tier_big_trophy.mp4]] وننتقل دلوقتي إلى الكؤوس. [[slide:awards/04_omar.mp4]]")
    # tbd: the card, the award and prize, the pauses, the winner on stage; with a header the card is cast once
    tbd = A.compose(r[4], d, prev_award="lead", prev_tier="stage")
    assert tbd == u"[[slide:awards/card_film.mp4]] والجائزة التالية: جائزة أفضل فيلم، لأفضل فيلم قسم. ⏸ جائزة أفضل فيلم، درع… ⏸ والفائز يُعلن على المسرح!"
    assert A.compose(r[4], d, prev_award="film", prev_tier="stage") == u"[[slide:awards/card_film.mp4]] جائزة أفضل فيلم، درع… ⏸ والفائز يُعلن على المسرح!"
    assert "[[gesture:" not in tbd
    # tbd with its own suspense clip (the real 51_tbd_keystone.mp4 / 52_tbd_frame.mp4): the card for the header when the award changes, then the clip
    tbd_clip = A.compose(dict(r[4], clip="awards/51_tbd_keystone.mp4"), d, prev_award="lead", prev_tier="stage")
    assert tbd_clip == (u"[[slide:awards/card_film.mp4]] والجائزة التالية: جائزة أفضل فيلم، لأفضل فيلم قسم. "
                        u"[[slide:awards/51_tbd_keystone.mp4]] جائزة أفضل فيلم، درع… ⏸ والفائز يُعلن على المسرح!")
    assert [s for s, _, _ in q.split_segments(tbd_clip)] == ["awards/card_film.mp4", "awards/51_tbd_keystone.mp4"]
    assert A.compose(dict(r[4], clip="awards/52_tbd_frame.mp4"), d, prev_award="film", prev_tier="stage") == u"[[slide:awards/52_tbd_frame.mp4]] جائزة أفضل فيلم، درع… ⏸ والفائز يُعلن على المسرح!"
    # the tier line on the stage tier, and without a prize the award alone
    assert A.compose(r[4], d, prev_award="film", prev_tier="big_trophy").startswith(u"[[slide:awards/tier_stage.mp4]] وننتقل دلوقتي إلى الجوائز اللي هتتعلن على المسرح. ")
    assert A.compose(dict(r[3], prize_ar=""), d, prev_award="lead", prev_tier="big_trophy").startswith(u"[[slide:awards/04_omar.mp4]] جائزة القيادة، من الاستوديو التقني:")
    # a version-1 file (no tiers): no tier cards, the rest as before
    old = dict(DATA, version=1, recipients=[dict((k, v) for k, v in x.items() if not k.startswith("tier")) for x in DATA["recipients"]])
    del old["tiers"]
    d1 = A.load(write_json(tmp_path, old))
    assert d1["tiers"] == [] and A.compose(d1["recipients"][0], d1, first=True).startswith(u"[[slide:awards/card_spark.mp4]] الجائزة الأولى")
    with pytest.raises(ValueError, match="unknown tier"):
        A.load(write_json(tmp_path, dict(DATA, recipients=[dict(DATA["recipients"][0], tier="gold")])))
    # the pause count is the tunable
    assert A.compose(r[3], d, prev_award="lead", prev_tier="big_trophy", pauses=3).count(u"⏸") == 3 and A.REVEAL_PAUSES == 1 and A.REVEAL_S == 2.5
    assert A.studio_phrase("All departments") == u"على مستوى الشركة كلها" and A.studio_phrase("CTS") == u"الاستوديو التقني" and A.studio_phrase("Unknown") == "Unknown"
    assert A.category_ar("Best department achievement") == u"لأفضل إنجاز قسم"
    assert A.opening() == u"[[slide:awards/intro.mp4]] " + A.OPENING and A.closing().startswith(u"[[slide:awards/outro.mp4]] مبروك لكل الفريق!")
    assert len(q.strip_markers(A.opening()).split()) <= 20


def test_clap_falls_back_to_wave_both_when_the_layer_refuses_it(monkeypatch):
    import q_gestures
    monkeypatch.setattr(q_gestures, "parse_cell", lambda cell: {"refused": cell})
    assert A.clap_cell() == "wave both"
    monkeypatch.setattr(q_gestures, "parse_cell", lambda cell: {"motion": "clap", "direction": "", "repeat": 1})
    assert A.clap_cell() == "clap"
    monkeypatch.setattr(q_gestures, "parse_cell", lambda cell: 1 / 0)
    assert A.clap_cell() == "wave both"


# ---------------------------------------------------------------- the pipeline with the ceremony
def make_awards_pipeline(tmp_path, monkeypatch, dur=0.1, wake="off", auto_arm=True, start_at=None, with_voice=True):
    md = tmp_path / "brain.md"
    md.write_text(u"### Speech-ready quick answers\n\n| الكلمات المفتاحية | السؤال | الرد | TV | Gesture |\n|---|---|---|---|---|\n"
                  u"| اهلا, هاي | Greeting · تحية | أهلاً! أنا كيو. | welcome.mp4 | |\n"
                  u"| عايز حاجه مننا, قبل ما نبدا توزيع الجوائز, عايز حاجه قبل توزيع الجوائز | Wish · 712 Q16 · قبل الجوائز | %s | | |\n"
                  u"| رساله ختاميه, الرساله الختاميه, كلمه اخيره | Closing · 712 Q17 · الرسالة الختامية | %s | | |\n"
                  u"| (anything else) | fallback | معنديش المعلومة دي. | | |\n" % (Q16, Q17), encoding="utf-8")
    monkeypatch.setattr(web, "PAUSE_S", 0.1)
    monkeypatch.setattr(web, "SLIDE_GAP_S", 0.05)
    monkeypatch.setattr(web, "READ_S_PER_WORD", 0.02)
    brain = web.load_q_brain(str(md))
    order = []
    hub = RecordingHub()
    hub.tv, hub.gestures = FakeTv(order), FakeGestures(order)
    tts = FakeTTS(order, dur) if with_voice else None
    if tts is not None:
        threading.Thread(target=web.speaker, args=(hub, tts, None, None), daemon=True).start()
    a = types.SimpleNamespace(no_wake=wake == "off", wake=wake if wake != "off" else None, strict_wake=False, wake_window=10.0, dump=None, busy_grace=0.0,
                              awards=write_json(tmp_path), awards_auto_arm=auto_arm, awards_start=start_at, tv_media=None, brain=str(md))
    log = io.StringIO()
    lines = []
    hub.awards = A.Ceremony(A.load(a.awards), hub, say=lambda title, answer: web.say_reply(hub, brain, a, log, tts, title, answer),
                            voice_ends=lambda: web.voice_ends(hub), wake_mode=web.wake_mode(a), log=lines.append, logfile=log,
                            auto_arm=auto_arm, start_at=start_at)
    attention = {"until": 0.0}

    def hear(text):
        ev = {"type": "final", "text": text, "time": "12:00:00", "audio_s": 1.0, "proc_s": 0.1, "conf": -0.2, "unclear": False}
        web.on_sentence(hub, brain, a, log, tts, text, ev, attention)
        return ev
    return hub, order, hear, log, lines, attention


def said(order):
    return [x[1] for x in order if x[0] == "say"]


def slides(order):
    return [x[1] for x in order if x[0] == "slide" and isinstance(x[1], str)]


def quiet(hub):
    return until(lambda: hub.presentation is None and web.voice_ends(hub) < time.monotonic(), 8.0)


def test_trigger_starts_the_ceremony_and_next_calls_each_recipient(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch)
    cer = hub.awards
    assert cer.state == "off" and cer.snapshot()["state"] == "off"
    # chatter with the word in it, and the 712 Q16 question, do not start it
    ev = hear(u"الجوائز على الطاولة")
    assert "awards" not in (ev.get("why") or "") and cer.state == "off"  # the brain's business (the fallback here), not the ceremony's
    assert quiet(hub)
    hear(u"عايز حاجه مننا قبل ما نبدا توزيع الجوائز")
    assert cer.state == "off" and until(lambda: (u"الحقيقة أنني أنتظر منكم شيئاً واحداً." in said(order)))   # answered by the brain (712 Q16)
    assert quiet(hub)
    ev = hear(u"يلا نكرم الفريق")
    assert ev["ignored"] is False and ev["why"] == "awards: ceremony started" and cer.state == "running" and cer.index == -1
    assert until(lambda: "awards/intro.mp4" in slides(order)) and until(lambda: u"ودلوقتي نبدأ تكريم فريق كيوب." in said(order))
    assert hub.of("reply")[-1]["title"] == "Awards" and hub.of("awards")[-1]["state"] == "running" and hub.of("awards")[-1]["index"] == 0
    assert quiet(hub)
    # next: the first call (header on the card, the clip, the words, the clap, the name)
    ev = hear(u"التالي")
    assert ev["why"] == "awards: next" and cer.index == 0
    assert until(lambda: u"مريم شريف رمضان!" in said(order), 8.0), order
    assert slides(order)[-3:] == ["awards/tier_trophy.mp4", "awards/card_spark.mp4", "awards/01_mariam.mp4"]
    clap = A.clap_cell()                                                    # "clap" once q_gestures knows it, "wave both" until then
    assert until(lambda: ("gesture", clap) in order) and any(c[0] == "marker" and c[1] == clap and c[2] == "" for c in hub.gestures.calls)   # nothing said after the clap
    snap = hub.of("awards")[-1]
    assert snap["index"] == 1 and snap["name"] == u"مريم شريف رمضان" and snap["award"] == u"جائزة الإبداع" and snap["tier"] == u"الدروع" and snap["total"] == 6
    assert quiet(hub)
    rid = hub.of("reply")[-1]["id"]                                         # the name, then the clap with the applause clip (sounds/applause.wav, 4.5 s) as the last audio
    g = [e for e in hub.of("gesture") if e.get("id") == rid and "(marker)" in e["text"]]
    audio = [e for e in hub.of("audio") if e["id"] == rid]
    assert len(g) == 1 and len(audio) == 5 and audio[3]["t"] <= g[0]["t"] <= audio[4]["t"] + 0.05 and audio[3]["t"] - audio[2]["t"] >= 0.1 + A.REVEAL_PAUSES * 0.1 - 0.05
    assert audio[4]["audio_s"] == 4.5 and hub.of("sound")[-1]["text"].startswith("sound: applause")
    assert until(lambda: any("name sent" in l and "after the cast" in l for l in lines)), lines    # the timing log for the rehearsal
    # next again: same award, no header, the note
    hear(u"يا كيو اللي بعده")
    assert until(lambda: u"أصغر عضو في الفريق" in said(order), 8.0)
    assert "awards/card_spark.mp4" not in slides(order)[-2:] and slides(order)[-1] == "awards/02_ahmed.mp4"
    assert quiet(hub)
    assert hub.gestures.calls[-1][0] == "stop_later"                        # the arms come down after the voice
    # jump by number, by award name, previous
    hear(u"رقم خمسة")
    assert cer.index == 4 and until(lambda: u"والفائز يُعلن على المسرح!" in said(order), 8.0) and slides(order)[-1] == "awards/card_film.mp4"
    assert quiet(hub)
    hear(u"جائزة القيادة")
    assert cer.index == 2 and until(lambda: u"سارة نبيل!" in said(order), 8.0)
    assert quiet(hub)
    hear(u"السابق")
    assert cer.index == 1 and until(lambda: said(order).count(u"أحمد علي!") == 2, 8.0)
    assert quiet(hub)
    ev = hear(u"الكؤوس")                                                    # jump by tier: its first recipient, the tier's card again
    assert ev["why"] == "awards: tier big_trophy" and cer.index == 2 and until(lambda: said(order).count(u"سارة نبيل!") == 2, 8.0)
    assert slides(order)[-3:] == ["awards/tier_big_trophy.mp4", "awards/card_lead.mp4", "awards/03_sara.mp4"]
    assert quiet(hub)
    # the end: the last recipient, then next casts the outro
    hear(u"رقم ستة")
    assert cer.index == 5 and until(lambda: u"نور عادل!" in said(order), 8.0) and quiet(hub)
    hear(u"التالي")
    assert cer.state == "done" and until(lambda: "awards/outro.mp4" in slides(order)) and until(lambda: u"مبروك لكل الفريق!" in said(order))
    assert hub.of("awards")[-1]["state"] == "done"
    assert quiet(hub)
    ev = hear(u"التالي")                                                    # nothing more: the ceremony is over, the brain gets it
    assert "awards" not in (ev.get("why") or "")
    assert "awards: call 1/6" in log.getvalue() and "awards: ended" in log.getvalue()


def test_next_during_a_call_is_queued_once_and_runs_when_the_voice_ends(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch, dur=0.5)
    cer = hub.awards
    cer.start("test")
    assert until(lambda: u"ودلوقتي نبدأ تكريم فريق كيوب." in said(order)) and quiet(hub)
    cer.next("test")
    assert until(lambda: ("say", u"جائزة الإبداع، درع وشهادة، من استوديو التصميم:") in order)
    ev = hear(u"التالي")                                                    # while call 1 is spoken: queued
    assert ev["ignored"] is False and "queued" in ev["why"] and cer.pending == "next" and cer.index == 0
    ev = hear(u"بعدين")                                                     # a second one: ignored
    assert "ignored" in ev["why"] and cer.pending == "next"
    assert any("already queued" in l for l in lines)
    ev = hear(u"مين اسس كيوب")                                              # anything else: the usual "Q is speaking"
    assert ev["ignored"] is True and ev["why"].startswith("Q is speaking")
    assert until(lambda: cer.index == 1 and u"أحمد علي!" in said(order), 10.0), (said(order), lines)
    assert cer.pending is None and said(order).index(u"أحمد علي!") > said(order).index(u"مريم شريف رمضان!")
    # the key works the same: a queued next while speaking, then it runs
    assert quiet(hub)
    cer.command("next", source="→ key")
    assert until(lambda: ("say", u"جائزة القيادة، درع، من الإدارة:") in order)
    res = cer.command("next", source="→ key")
    assert res["ok"] is True and res["pending"] == "next" and res["index"] == 3
    assert until(lambda: cer.index == 3 and u"عمر حسن!" in said(order), 10.0)


def test_stop_phrase_ends_the_call_and_drops_the_queued_next(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch, dur=0.5)
    cer = hub.awards
    cer.start("test")
    assert quiet(hub)
    cer.next("test")
    assert until(lambda: ("say", u"جائزة الإبداع، درع وشهادة، من استوديو التصميم:") in order)
    hear(u"التالي")
    assert cer.pending == "next"
    ev = hear(u"كفاية")                                                     # the pipeline's own stop: the call ends, Q says تمام.
    assert ev["ignored"] is False and until(lambda: ("say", u"تمام.") in order, 5.0)
    assert until(lambda: cer.pending is None, 5.0) and cer.state == "running" and cer.index == 0
    time.sleep(0.8)
    rid = hub.of("reply")[-2]["id"]                                         # the call's reply (the last is the "Stop" ack)
    assert len([e for e in hub.of("audio") if e["id"] == rid]) <= 3         # the name's audio never went out (the tier line, the header, the words; the fake voice synthesises ahead; the playback is what counts)
    assert u"أحمد علي!" not in said(order)                                   # nor the queued call
    assert any("dropped" in l for l in lines)
    assert quiet(hub)
    hear(u"التالي")                                                         # the ceremony goes on from where it was
    assert cer.index == 1 and until(lambda: u"أحمد علي!" in said(order), 8.0)


def test_end_phrase_and_esc_twice_leave_the_ceremony(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch, dur=0.5)
    cer = hub.awards
    cer.start("test")
    assert quiet(hub)
    cer.next("test")
    assert until(lambda: ("say", u"جائزة الإبداع، درع وشهادة، من استوديو التصميم:") in order)
    ev = hear(u"يا كيو اقفل التكريم")                                       # while the call runs: the call is cut, the outro follows
    assert ev["why"] == "awards: end" and cer.state == "done"
    assert until(lambda: u"مبروك لكل الفريق!" in said(order), 8.0) and "awards/outro.mp4" in slides(order)
    assert quiet(hub)
    call = hub.of("reply")[-2]["id"]
    assert len([e for e in hub.of("audio") if e["id"] == call]) <= 3          # the name's audio never went out (the tier line, the header, the words; the fake voice synthesises ahead)
    # again, with Esc: one press cuts the call, a second within 3 s ends the ceremony (the main() wiring, replayed here)
    brain = None
    hub.panic_at = 0.0

    def on_panic(source="panic key"):
        stopped = web.panic_stop(hub, brain, log, source)
        if stopped and hub.awards is not None:
            hub.awards.on_panic(source)
        return stopped
    cer.reset("test")                                                       # "done" would resume at recipient 2; off then the trigger: the intro again
    hear(u"نبدأ التكريم")
    assert cer.state == "running" and until(lambda: slides(order).count("awards/intro.mp4") == 2) and quiet(hub)
    hear(u"التالي")
    assert until(lambda: said(order).count(u"جائزة الإبداع، درع وشهادة، من استوديو التصميم:") == 2)
    assert on_panic("Esc key") is True and cer.state == "running" and len(cer.panics) == 1
    assert until(lambda: hub.presentation is None or hub.presentation["stop"].is_set())
    assert any("Esc again" in l for l in lines)
    hub.panic_at = time.time() - 1.1                                        # past the 1 s debounce, inside the 3 s window
    hub.panic_until = 0.0
    assert on_panic("Esc key") is True and cer.state == "done"
    assert until(lambda: said(order).count(u"مبروك لكل الفريق!") == 2, 8.0)
    # Esc when the ceremony is off: nothing for it
    hub.panic_at = 0.0
    assert on_panic("Esc key") is True and cer.state == "done" and cer.panics == []


def panic_wiring(hub, log, cooldown=0.6):
    """main()'s on_panic as the tests replay it: panic_stop, then the ceremony's on_panic when the stop was accepted."""
    def on_panic(source="panic key"):
        stopped = web.panic_stop(hub, None, log, source, cooldown=cooldown)
        if stopped and hub.awards is not None:
            hub.awards.on_panic(source)
        return stopped
    return on_panic


def test_esc_twice_while_armed_does_not_end_the_ceremony(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch)
    cer = hub.awards
    on_panic = panic_wiring(hub, log)
    cer.arm("test")
    hub.panic_at = 0.0
    assert on_panic("Esc key") is True and cer.state == "armed" and cer.panics == []
    hub.panic_at = time.time() - 1.1
    assert on_panic("Esc key") is True and cer.state == "armed" and cer.panics == []        # Esc twice while only armed: nothing of ours
    assert "awards/outro.mp4" not in slides(order) and not any("Esc again" in l for l in lines)
    hub.panic_until = 0.0
    cer.command("next", source="→ key")                                                      # still armed: → starts it as before
    assert cer.state == "running" and until(lambda: "awards/intro.mp4" in slides(order)) and quiet(hub)


def test_esc_twice_defers_the_outro_past_the_cooldown_and_done_resumes(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch, dur=0.5)
    cer = hub.awards
    on_panic = panic_wiring(hub, log, cooldown=0.8)
    cer.start("test")
    assert quiet(hub)
    cer.next("test")
    assert until(lambda: ("say", u"جائزة الإبداع، درع وشهادة، من استوديو التصميم:") in order)
    hub.panic_at = 0.0
    assert on_panic("Esc key") is True and cer.state == "running" and len(cer.panics) == 1
    hub.panic_at = time.time() - 1.1
    assert on_panic("Esc key") is True and cer.state == "done"
    # the outro waits for the cooldown (the voice is muted meanwhile: InterruptibleTTS), then goes out by itself
    assert cer.deferred is not None and cer.deferred[0] == "Awards · outro" and u"مبروك لكل الفريق!" not in said(order) and cer.speaking()
    assert any("waits" in l and "cooldown" in l for l in lines)
    time.sleep(0.3)
    assert u"مبروك لكل الفريق!" not in said(order) and "awards/outro.mp4" not in slides(order)
    assert until(lambda: cer.deferred is None and u"مبروك لكل الفريق!" in said(order), 8.0), lines
    assert "awards/outro.mp4" in slides(order) and hub.of("awards")[-1]["state"] == "done"
    assert quiet(hub)
    # done is resumable: → / Next / start go on at the first recipient not called yet (no intro again)
    n_intro = slides(order).count("awards/intro.mp4")
    res = cer.command("next", source="→ key")
    assert res["ok"] is True and res["state"] == "running" and cer.index == 1 and until(lambda: u"أحمد علي!" in said(order), 8.0)
    assert slides(order).count("awards/intro.mp4") == n_intro and any("resumed (→ key) after the end: 2" in l for l in lines)
    assert quiet(hub)
    cer.goto(6, "test")
    assert until(lambda: u"نور عادل!" in said(order), 8.0) and quiet(hub)
    cer.end("test")
    assert cer.state == "done" and until(lambda: said(order).count(u"مبروك لكل الفريق!") == 2, 8.0) and quiet(hub)
    res = cer.command("start", source="page")                                                # all were called: the last one again
    assert res["ok"] is True and cer.state == "running" and cer.index == 5 and until(lambda: said(order).count(u"نور عادل!") == 2, 8.0)
    assert slides(order).count("awards/intro.mp4") == n_intro
    # a next heard while the deferred line waits is queued, not run over it
    assert quiet(hub)
    hub.panic_until = time.time() + 0.5
    cer._say("Awards · test", u"اختبار.")
    assert cer.deferred is not None and cer.speaking()
    hear(u"التالي")
    assert cer.pending == "next"
    assert until(lambda: cer.deferred is None and u"اختبار." in said(order), 8.0)
    # off then start: the intro again
    cer.reset("test")
    assert cer.deferred is None and cer.state == "off"
    cer.start("test")
    assert until(lambda: slides(order).count("awards/intro.mp4") == n_intro + 1)


def test_auto_arm_after_q17_then_next_starts(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch, dur=0.2)
    cer = hub.awards
    hear(u"هاي")                                                            # another row: nothing
    assert quiet(hub) and cer.state == "off"
    hear(u"الرساله الختاميه")
    assert until(lambda: u"شكراً لكل إنسان ساهم في هذه الرحلة." in said(order), 8.0)
    assert cer.state == "off"                                               # not while it is still being said
    assert until(lambda: cer.state == "armed", 8.0), lines
    assert hub.of("awards")[-1]["state"] == "armed" and any("armed (after 712 Q17)" in l for l in lines)
    assert "awards/intro.mp4" not in slides(order) and len([s for s in said(order) if "تكريم" in s]) == 0   # Q said nothing yet, the TV kept its clip
    # while armed the MC's words to the hall start nothing: a bare "يلا" is no next-word at all, "التالي" / "رقم خمسة" without the wake word
    # are taken and dropped (Q stays silent, the brain does not answer them)
    assert quiet(hub)
    ev = hear(u"يلا")
    assert cer.state == "armed" and ev["ignored"] is True and ev["why"].startswith("awards: the hall's")   # taken and dropped: no fallback answer to it
    ev = hear(u"التالي")
    assert cer.state == "armed" and ev["ignored"] is True and ev["why"].startswith("awards: armed: next needs the wake word")
    ev = hear(u"رقم خمسة")
    assert cer.state == "armed" and ev["ignored"] is True and "wake word" in ev["why"]
    time.sleep(0.3)
    assert quiet(hub) and "awards/intro.mp4" not in slides(order) and said(order).count(u"معنديش المعلومة دي.") == 0
    # → (or "يا كيو يلا" / "يا كيو التالي") now starts it
    ev = hear(u"يا كيو يلا")
    assert ev["why"] == "awards: next" and ev["ignored"] is False and cer.state == "running"
    assert until(lambda: "awards/intro.mp4" in slides(order)) and until(lambda: u"ودلوقتي نبدأ تكريم فريق كيوب." in said(order))
    assert quiet(hub)
    ev = hear(u"يلا")                                                       # running: still nothing, and no fallback answer to it either
    assert ev["ignored"] is True and ev["why"].startswith("awards: the hall's") and cer.index == -1
    time.sleep(0.3)
    assert said(order).count(u"معنديش المعلومة دي.") == 0
    assert quiet(hub)
    ev = hear(u"التالي")                                                    # running: next needs no wake word
    assert ev["why"] == "awards: next" and cer.index == 0 and until(lambda: u"مريم شريف رمضان!" in said(order), 8.0)
    # a trigger phrase while armed starts it too; --no-awards-auto-arm never arms
    hub2, order2, hear2, log2, lines2, _ = make_awards_pipeline(tmp_path, monkeypatch, dur=0.1, auto_arm=False)
    hear2(u"كلمه اخيره")
    assert until(lambda: u"شكراً لكل إنسان ساهم في هذه الرحلة." in said(order2), 8.0) and quiet(hub2)
    time.sleep(0.3)
    assert hub2.awards.state == "off"
    hub.awards.close()
    hub2.awards.close()


def test_strict_wake_mode_trigger_phrases_start_without_the_wake_word(tmp_path, monkeypatch):
    """The MC's cue is the trigger: "يلا بينا نوزع الجوائز" (heard on stage 6 Dec 2026) starts the ceremony in strict mode
    with no "يا كيو"; a question about the awards or a NOT_TRIGGER sentence still does not."""
    hub, order, hear, log, lines, attention = make_awards_pipeline(tmp_path, monkeypatch, wake="strict")
    cer = hub.awards
    ev = hear(u"هل نوزع الجوائز دلوقتي؟")
    assert cer.state == "off"                                             # a question: not the cue
    ev = hear(u"يلا بينا نوزع الجوائز")
    assert ev["why"] == "awards: ceremony started" and cer.state == "running"
    assert quiet(hub)
    cer.reset("test")
    attention["until"] = 0.0
    ev = hear(u"نبدأ التكريم")
    assert ev["why"] == "awards: ceremony started" and cer.state == "running"
    assert quiet(hub)
    cer.reset("test")
    ev = hear(u"يا كيو يلا نكرم الفريق")
    assert cer.state == "running"
    assert quiet(hub)
    hear(u"التالي")                                                         # next-words need no wake word
    assert cer.index == 0


def test_start_at_resumes_without_the_intro(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch, start_at=3)
    cer = hub.awards
    assert cer.state == "armed" and cer.snapshot()["index"] == 2 and any("armed (--awards-start 3)" in l for l in lines)
    hear(u"يا كيو التالي")                                                  # armed: the wake word is needed (the → key is not)
    assert cer.state == "running" and cer.index == 2 and until(lambda: u"سارة نبيل!" in said(order), 8.0)
    assert "awards/intro.mp4" not in slides(order) and slides(order)[:2] == ["awards/tier_big_trophy.mp4", "awards/card_lead.mp4"]   # the headers: tier and award are new to this run
    with pytest.raises(ValueError, match="awards-start"):
        A.Ceremony(A.load(write_json(tmp_path)), RecordingHub(), say=lambda t, a: None, start_at=99)


def test_without_a_voice_the_slides_still_turn(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch, with_voice=False)
    cer = hub.awards
    hear(u"ابدأ التكريم")
    assert until(lambda: "awards/intro.mp4" in slides(order)) and quiet(hub)
    hear(u"التالي")
    assert until(lambda: slides(order)[-1] == "awards/01_mariam.mp4", 8.0) and quiet(hub)
    assert cer.index == 0 and hub.of("audio") == []


# ---------------------------------------------------------------- the keys, the routes, the page
def test_hotkeys_register_esc_right_and_left_in_one_listener():
    kb, lines, hits = FakeKeyboard(), [], []
    listener = panic_key.start_hotkeys({"esc": lambda: hits.append("stop"), "right": lambda: hits.append("next"), "left": lambda: hits.append("prev")},
                                       log=lines.append, keyboard=kb, names={"esc": "stop", "right": "awards next", "left": "awards previous"})
    assert listener is kb.instances[0] and listener.started and listener.daemon
    assert list(listener.hotkeys) == ["<esc>", "<right>", "<left>"]
    assert lines == ["hotkeys: Esc (stop), Right (awards next), Left (awards previous), anywhere on this screen"]
    listener.press("<right>")
    listener.press("<left>")
    listener.press("<esc>")
    assert hits == ["next", "prev", "stop"]
    panic_key.stop_listener(listener)
    assert listener.stopped
    # a failing action is logged, not raised; a none spec is skipped; the same key twice is refused; nothing to catch -> None
    kb, lines = FakeKeyboard(), []

    def boom():
        raise RuntimeError("hub gone")
    listener = panic_key.start_hotkeys({"none": lambda: None, "right": boom}, log=lines.append, keyboard=kb)
    assert list(listener.hotkeys) == ["<right>"]
    listener.press("<right>")
    assert lines[-1] == "hotkey Right: the action failed: hub gone"
    with pytest.raises(ValueError, match="twice"):
        panic_key.start_hotkeys({"esc": boom, "escape": boom}, log=lines.append, keyboard=kb)
    assert panic_key.start_hotkeys({"none": boom}, log=lines.append, keyboard=kb) is None and lines[-1].startswith("hotkeys: none")
    # no display: logged as unavailable, the page's buttons remain
    kb = FakeKeyboard(fail="init")
    del lines[:]
    assert panic_key.start_hotkeys({"esc": boom, "right": boom}, log=lines.append, keyboard=kb) is None
    assert lines[0].startswith("panic key unavailable (") and "Esc, Right is not caught here" in lines[0]
    # the old API is untouched
    kb, lines = FakeKeyboard(), []
    listener = panic_key.start_listener("esc", lambda: None, log=lines.append, keyboard=kb)
    assert list(listener.hotkeys) == ["<esc>"] and lines[0].startswith("panic key: Esc, anywhere on this screen")


def test_arrow_keys_drive_the_ceremony_through_the_main_wiring(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch)
    cer = hub.awards
    kb = FakeKeyboard()
    a = types.SimpleNamespace(panic_key="esc")
    hub.on_panic = lambda source="panic key": web.panic_stop(hub, None, log, source)
    on_key = lambda: hub.on_panic(panic_key.describe(a.panic_key) + " key")   # noqa: E731
    listener = panic_key.start_hotkeys({a.panic_key: on_key, "right": lambda: hub.awards.command("next", source="→ key"), "left": lambda: hub.awards.command("prev", source="← key")},
                                       log=lines.append, keyboard=kb, names={a.panic_key: "stop", "right": "awards next", "left": "awards previous"})

    def press(key):                                                        # a second press of the same key within HELD_GAP_S is the key held down (panic_key.held_key)
        time.sleep(panic_key.HELD_GAP_S + 0.05)
        listener.press(key)
    press("<right>")                                                       # off: ignored
    assert cer.state == "off" and any("next (→ key) ignored: the ceremony is off" in l for l in lines)
    cer.arm("test")
    press("<right>")                                                       # armed: starts
    assert cer.state == "running" and until(lambda: "awards/intro.mp4" in slides(order)) and quiet(hub)
    press("<right>")
    assert cer.index == 0 and until(lambda: u"مريم شريف رمضان!" in said(order), 8.0) and quiet(hub)
    press("<right>")
    assert cer.index == 1 and until(lambda: u"أحمد علي!" in said(order), 8.0) and quiet(hub)
    press("<left>")
    assert cer.index == 0 and until(lambda: said(order).count(u"مريم شريف رمضان!") == 2, 8.0)
    press("<esc>")                                                         # the panic key: the call is cut
    assert until(lambda: hub.presentation is None) and hub.of("panic")
    panic_key.stop_listener(listener)


def serve(hub):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(hub))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


def post(url, body):
    req = urllib.request.Request(url, method="POST", data=json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=3) as r:
        return r.status, json.loads(r.read().decode("utf-8"))


def test_awards_routes_and_the_page(tmp_path, monkeypatch):
    hub, order, hear, log, lines, _ = make_awards_pipeline(tmp_path, monkeypatch)
    cer = hub.awards
    srv, base = serve(hub)
    try:
        with urllib.request.urlopen(base + "/awards", timeout=3) as r:
            d = json.loads(r.read().decode("utf-8"))
        assert d["state"] == "off" and d["total"] == 6 and [x["order"] for x in d["recipients"]] == [1, 2, 3, 4, 5, 6]
        assert d["recipients"][0] == {"order": 1, "name": u"مريم شريف رمضان", "award": u"جائزة الإبداع", "studio": "CDS", "tier": u"الدروع", "tbd": False} and d["recipients"][4]["tbd"] is True
        status, res = post(base + "/awards", {"cmd": "next"})
        assert status == 200 and res["ok"] is False and res["state"] == "off"
        status, res = post(base + "/awards", {"cmd": "start"})
        assert res["ok"] is True and res["state"] == "running" and until(lambda: "awards/intro.mp4" in slides(order)) and quiet(hub)
        status, res = post(base + "/awards", {"cmd": "goto", "n": 3})
        assert res["ok"] is True and res["index"] == 3 and res["name"] == u"سارة نبيل" and until(lambda: u"سارة نبيل!" in said(order), 8.0) and quiet(hub)
        status, res = post(base + "/awards", {"cmd": "prev"})
        assert res["ok"] is True and res["index"] == 2 and quiet(hub)
        status, res = post(base + "/awards", {"cmd": "end"})
        assert res["ok"] is True and res["state"] == "done" and until(lambda: "awards/outro.mp4" in slides(order))
        status, res = post(base + "/awards", {"cmd": "bogus"})
        assert res["ok"] is False
        # the SSE events: one per transition, and the state is sent to a page that connects now
        ev = hub.of("awards")
        assert [e["state"] for e in ev][:2] == ["running", "running"] and ev[-1]["state"] == "done" and ev[-1]["type"] == "awards"
        assert {"type", "state", "index", "name", "award", "total", "tbd", "pending"} <= set(ev[-1])
        req = urllib.request.urlopen(base + "/events", timeout=3)
        head = "".join(req.readline().decode("utf-8", "ignore") for _ in range(4))   # the status event, then the ceremony's state (before the history)
        req.close()
        assert '"type": "awards"' in head and '"state": "done"' in head
        # the page: the box, the buttons, the handler, the route
        with urllib.request.urlopen(base + "/", timeout=3) as r:
            page = r.read().decode("utf-8")
        for needle in ('<div id="awards" hidden>', '<button id="aprev"', '<button id="anext"', '<button id="astop"', '<button id="aend"', "ev.type === 'awards'",
                       "fetch('/awards'", 'id="alist"', "Awards armed: say"):
            assert needle in page, needle
        # a hub without the ceremony: the routes say off
        bare = RecordingHub()
        srv2, base2 = serve(bare)
        try:
            with urllib.request.urlopen(base2 + "/awards", timeout=3) as r:
                assert json.loads(r.read().decode("utf-8")) == {"state": "off", "recipients": []}
            assert post(base2 + "/awards", {"cmd": "next"})[1] == {"ok": False, "state": "off"}
        finally:
            srv2.shutdown()
            srv2.server_close()
    finally:
        srv.shutdown()
        srv.server_close()
        cer.close()


def test_setup_awards_from_the_arguments(tmp_path, monkeypatch, capsys):
    path = write_json(tmp_path)
    md = tmp_path / "brain.md"
    md.write_text(u"### Speech-ready quick answers\n\n| الكلمات المفتاحية | السؤال | الرد |\n|---|---|---|\n| اهلا | Greeting · تحية | أهلاً! |\n| (anything else) | fallback | لا. |\n", encoding="utf-8")
    brain = web.load_q_brain(str(md))
    hub = RecordingHub()
    a = types.SimpleNamespace(awards=path, awards_auto_arm=True, awards_start=None, tv_media=None, brain=str(md), no_wake=False, wake="strict", strict_wake=False)
    cer = web.setup_awards(hub, brain, a, None, None)
    assert cer is not None and cer.wake_mode == "strict" and cer.auto_arm and cer.state == "off"
    assert "awards mode: 6 recipients, 3 awards" in capsys.readouterr().out
    cer.close()
    # auto: the file next to the TV media, else off; off: off; a bad file: a warning, off
    assert web.setup_awards(hub, brain, types.SimpleNamespace(awards="off"), None, None) is None
    a.awards = "auto"
    (tmp_path / "tv_media" / "awards").mkdir(parents=True)
    assert web.setup_awards(hub, brain, a, None, None) is None and "awards mode: off" in capsys.readouterr().out
    (tmp_path / "tv_media" / "awards" / "awards.json").write_text(json.dumps(DATA, ensure_ascii=False), encoding="utf-8")
    cer = web.setup_awards(hub, brain, a, None, None)
    assert cer is not None and cer.data["path"] == str(tmp_path / "tv_media" / "awards" / "awards.json")
    cer.close()
    (tmp_path / "tv_media" / "awards" / "awards.json").write_text("{}", encoding="utf-8")
    assert web.setup_awards(hub, brain, a, None, None) is None and "WARNING: awards mode off" in capsys.readouterr().out
    assert web.setup_awards(hub, None, a, None, None) is None                       # no brain: no ceremony
    src = io.open(os.path.join(ROOT, "asr", "live_arabic_web.py"), encoding="utf-8").read()
    for needle in ('"--awards", default="auto"', '"--awards-auto-arm"', '"--no-awards-auto-arm"', '"--awards-start", type=int', "panic_key.start_hotkeys(",
                   "hub.awards = setup_awards(hub, brain, a, log, tts)", "awards.on_sentence(text, ev, attention)", "hub.awards.note_reply(title, rid)",
                   'ThreadingHTTPServer(("127.0.0.1", a.port)'):
        assert needle in src, needle
