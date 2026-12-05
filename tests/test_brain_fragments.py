# -*- coding: utf-8 -*-
"""Fragment resistance of the 712 rows (Q_Brain_Brief_Yanshee_ar.md, English brain for the hall list).

On a rehearsal the presenter's question arrived in two fragments ("ما كنتش عايزك تتخرج في الجامعة" ... 27 s later "في شهر ابريل")
and the second fragment alone matched 712 Q07 through a short keyword, so Q repeated the whole answer. The hall will be noisy, so:
(a) the heads and tails of every 712 question (first/last 2 and 3 words) must not reach any 712 row at MIN_SCORE unless the
    fragment alone is unambiguous (EXCEPTIONS, kept short);
(b) typical hall chatter must fall back (or hit Greeting/Closing where that is the right behaviour);
(c) a 712 question followed by trailing chatter still reaches its row.
No robot, no TV. Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_brain_fragments.py"""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, HERE)
import q_yanshee as q  # noqa: E402
from test_brain_dialogue import QUESTIONS, TITLES  # noqa: E402

AR_MD = os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md")
EN_MD = os.path.join(ROOT, "Q_Brain_Brief_Yanshee.md")
PUNCT = re.compile(u"[،؟?.!,]")

# Fragments that may reach their own 712 row although they are only a head or a tail of the question: each is, on its own,
# a complete question to the robot (nobody says these to a neighbour in the hall). Keep this list short.
EXCEPTIONS = {
    (1, u"أنت مين"), (1, u"لنا أنت مين"),                 # "who are you" is the oldest keyword of the brain
    (5, u"تطلب مرتب"), (5, u"ناوي تطلب مرتب"),          # "ask for a salary": only the robot is asked that
    (8, u"طموح إنك تسبقه"),                              # "the ambition to overtake it" (the AI progress)
    (11, u"تفتكر تستحق جايزة"),                         # "do you think you deserve an award"
    (16, u"عايز حاجة مننا"),                             # "do you want anything from us"
}

# Hall chatter: guests talking near the robot, the MC's own sentences, stage crew. None of these is a question to Q.
# Greetings and thanks may reach Greeting / Closing (short, harmless answers); everything else must fall back.
HALL = [
    u"هات الكرسي ده", u"فين الميكروفون", u"الصوت واطي", u"صوروا هنا", u"ابدأوا", u"خلاص جاهزين", u"في شهر ابريل",
    u"الجامعة فين", u"كام واحد جه", u"الفريق كله هنا", u"الجوائز على الطاولة", u"دكتور أشرف وصل", u"الذكاء الاصطناعي حلو",
    u"الروبوت بيتكلم", u"المشروع ده حلو", u"في الجامعة", u"عندك كام", u"المهندسين جم", u"المعماريين فين", u"الحفلة هتبدأ امتى",
    u"اقعدوا لو سمحتوا", u"الكاميرا شغالة", u"الشركة كبيرة", u"نهاية السنة", u"خمس دقايق وهنبدأ", u"واحد واحد لو سمحتوا",
    u"يا جماعة اهدوا شوية", u"مبروك يا جماعة", u"الجايزة دي لمين", u"مكان دكتور أشرف فين",
    u"قبل ما نبدأ توزيع الجوائز كلمة لدكتور أشرف", u"النهارده بنحتفل بإنجازات فريق كيوب", u"الكلمة الختامية لدكتور أشرف",
    u"هاتوا الشهادات", u"رايحين فين بعد الحفلة", u"تعمل ايه بعد الحفلة", u"هتقول ايه في الكلمة", u"السنة الجاية هنعمل حفلة أكبر",
    u"مين اكتر واحد جه بدري", u"الصور هتبقى حلوة", u"في خمس دقايق هنبدأ", u"ممكن تعرفنا على الدكتور", u"هو في الجامعة لسه",
    u"ايه اللي اتغير", u"حلو اوي الشغل ده", u"مرتبي اتأخر الشهر ده", u"دكتور أشرف عايزك", u"بتشتغل كام ساعة", u"لو ليك وقت",
    u"تاخد مكانك", u"عايز حاجة", u"الحفلة هتكون فين", u"انت ايه رأيك", u"في دكتور اشرف", u"المعماريين والمهندسين",
    u"الكلمة الاخيرة", u"بعد سنة", u"رايحين فين", u"عندك طلب", u"نفسك تاخد ايه", u"المشروع الناجح ده",
]
GREETINGS = [(u"ازيك يا دكتور", "Greeting"), (u"اهلا وسهلا اتفضل", "Greeting"), (u"صباح الخير يا جماعة", "Greeting"),
             (u"شكراً", "Closing"), (u"شكرا جزيلا", "Closing"), (u"مع السلامة", "Closing")]

TRAILING = [u" يا كيو، وبعدين هنتغدى", u"، خلاص كده", u" وبعدين نصور", u"... يلا بسرعة", u" يا كيو، ايه رأيك"]

EN_HALL = ["bring the chair", "where is the microphone", "the sound is low", "take a photo here", "in april", "where is the university",
           "the whole team is here", "the awards are on the table", "dr ashraf has arrived", "ai is cool", "this project is nice",
           "when does the party start", "the company is big", "end of the year", "who is this award for", "the closing word",
           "before we start handing out the awards a word from dr ashraf", "today we celebrate the achievements of the cube team",
           "employee of the year", "he is still at university", "my salary is late", "the future is bright", "replace the battery",
           "the project", "nice work team", "what are you doing after", "where are we going after the party", "next year we do a bigger party"]


@pytest.fixture(scope="module")
def brain():
    return q.load_brain(AR_MD)


@pytest.fixture(scope="module")
def brain_en():
    return q.load_brain(EN_MD)


def words(question):
    return PUNCT.sub(" ", question).split()


def fragments():
    out = []
    for i, qt in enumerate(QUESTIONS, 1):
        w = words(qt)
        for frag in (w[:2], w[:3], w[-2:], w[-3:]):
            out.append((i, " ".join(frag)))
    return sorted(set(out))


def best_712(fragment, rules):
    """(score, title) of the best 712 row for a fragment."""
    hits = [(sc, title) for sc, cov, title in q.explain(fragment, rules) if "712 Q" in title]
    return max(hits) if hits else (0.0, "")


# ---------------------------------------------------------------- (a) heads and tails
@pytest.mark.parametrize("i,fragment", fragments())
def test_head_or_tail_alone_does_not_fire_a_712_row(brain, i, fragment):
    rules, _ = brain
    score, title = best_712(fragment, rules)
    if (i, fragment) in EXCEPTIONS:
        assert score >= q.MIN_SCORE and TITLES[i - 1] in title, (fragment, score, title)   # the exception is real and its own row
    else:
        assert score < q.MIN_SCORE, (fragment, score, title, q.explain(fragment, rules)[:3])


def test_exceptions_are_few_and_all_used():
    assert len(EXCEPTIONS) <= 8
    assert EXCEPTIONS <= set(fragments()), EXCEPTIONS - set(fragments())


# ---------------------------------------------------------------- (b) hall chatter
@pytest.mark.parametrize("sentence", HALL)
def test_hall_chatter_falls_back(brain, sentence):
    rules, fallback = brain
    title, _ = q.best_answer(sentence, rules, fallback)
    assert title == "(fallback)", (sentence, title, q.explain(sentence, rules)[:3])


@pytest.mark.parametrize("sentence,want", GREETINGS)
def test_greetings_and_thanks_reach_the_short_rows(brain, sentence, want):
    rules, fallback = brain
    assert q.best_answer(sentence, rules, fallback)[0].startswith(want), sentence


def test_hall_list_is_long_enough():
    assert len(HALL) >= 40


@pytest.mark.parametrize("sentence", EN_HALL)
def test_english_hall_chatter_falls_back(brain_en, sentence):
    rules, fallback = brain_en
    title, _ = q.best_answer(sentence, rules, fallback)
    assert title == "(fallback)", (sentence, title, q.explain(sentence, rules)[:3])


# ---------------------------------------------------------------- (c) the question plus trailing chatter
@pytest.mark.parametrize("i", range(1, 18))
@pytest.mark.parametrize("tail", TRAILING)
def test_question_with_trailing_chatter_still_routes(brain, i, tail):
    rules, fallback = brain
    sentence = QUESTIONS[i - 1].rstrip(u"؟? ") + tail
    title, _ = q.best_answer(sentence, rules, fallback)
    assert TITLES[i - 1] in title, (sentence, title, q.explain(sentence, rules)[:3])


# ---------------------------------------------------------------- the keyword cells themselves
# single-word keywords a 712 row may keep: verbs that only mean "keep up" / "graduate" in this hall
ALLOWED_SINGLE = set(q.norm(w).strip() for w in (u"تواكب", u"مواكب", u"تخرج"))


def test_712_rows_have_no_bare_generic_keyword(brain):
    """No 712 keyword phrase is one bare content word (a bare "جوايز", "2027" or "ذكاء اصطناعي" fires on half the hall)."""
    rules, _ = brain
    for r in rules:
        if "712 Q" not in r["title"]:
            continue
        for k, slots in zip(r["kws"], r["pat"]):
            if len(slots) == 1 and slots[0][2] == "c":
                assert " ".join(k.split()) in ALLOWED_SINGLE, "bare keyword in %s: %r" % (r["title"], k)


def test_other_rows_lost_their_bare_hall_words(brain):
    """The words a 712 question or the hall is full of are no longer single keywords of any other row."""
    rules, _ = brain
    hall_words = set(q.stem(q.norm(w).strip()) for w in (u"جوايز", u"جايزه", u"2027", u"مشروعكم", u"جامعات", u"انجازات", u"رساله", u"رسالتكم",
                                                        u"محلات", u"معموره", u"اعمار", u"طموحكم", u"مكانكم", u"مكتب", u"حفلات", u"تكنولوجيا", u"مستقبل",
                                                        u"ذكا اصطناعي", u"دكتور اشرف", u"فريق كيوب", u"مهندسين معماريين", u"هيبدا امتي", u"ختام", u"تحليل"))
    for r in rules:
        if "712 Q" in r["title"] or r["guard"]:
            continue
        for k, slots in zip(r["kws"], r["pat"]):
            stems = " ".join("/".join(alts) for alts, w, kind in slots)
            if len(slots) <= 2 and all(kind == "c" for _, _, kind in slots):
                assert stems not in hall_words and " ".join(q.stems(k)) not in hall_words, (r["title"], k)
