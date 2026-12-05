# -*- coding: utf-8 -*-
"""What the recognisers' spelling does to the matcher (found by tools/spoken_eval.py running real TTS audio through Cohere):
punctuation glued to Arabic words, the wake word inside other words and in Cohere's spellings, "مين كيو" losing its كيو,
brand names in Latin letters, years and small numbers spelt out. q_yanshee.norm / stems / wake_split only; the two brains
are consulted for the rows these sentences must reach.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest tests/test_matcher_asr.py -q"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import q_yanshee as q  # noqa: E402

BRAIN_AR = os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md")
BRAIN_EN = os.path.join(ROOT, "Q_Brain_Brief_Yanshee.md")


@pytest.fixture(scope="module")
def brain():
    return q.load_brain(BRAIN_AR)


def title_of(sentence, brain):
    rules, fallback = brain
    addressed, rest = q.wake_split(sentence)
    return q.best_answer(rest if addressed and rest else sentence, rules, fallback)[0]


# ---------------------------------------------------------------- 1. punctuation
def test_arabic_punctuation_is_stripped():
    assert q.stems(u"أنت مين؟") == [u"انت", u"مين"]
    assert q.stems(u"مين عملائكم؟") == q.stems(u"مين عملائكم")
    assert q.stems(u"المشروع فين؟") == [u"مشروع", u"فين"]
    assert q.norm(u"كيوب، شركة: استشارات؛ هندسية... «كبيرة» (جداً)!") == u" كيوب شركه استشارات هندسيه كبيره جدا "
    assert q.norm(u"٪ ٫ ٬ ٭ ۔ ؍ ؞ ﴾x﴿") == u" x "
    assert q.norm("who? are, you...") == " who are you "


def test_punctuated_questions_reach_their_rows(brain):
    assert title_of(u"أنت مين؟", brain).startswith("Who is Q?")
    assert title_of(u"مين عملائكم؟", brain) == title_of(u"مين عملائكم", brain) and title_of(u"مين عملائكم؟", brain).startswith("Clients")
    assert title_of(u"المشروع فين؟", brain) == title_of(u"المشروع فين", brain) and title_of(u"المشروع فين؟", brain).startswith("Alex: where?")


# ---------------------------------------------------------------- 2. the wake word
def test_wake_word_needs_a_word_boundary():
    assert q.wake_split(u"ايه الإمكانيات") == (False, u"ايه الإمكانيات")       # ...يات is not "يا ت"
    assert q.wake_split(u"الحكايات دي") == (False, u"الحكايات دي")
    assert q.wake_split(u"يا كابتن") == (False, u"يا كابتن") and q.wake_split(u"يا كمان") == (False, u"يا كمان")
    assert q.wake_split(u"يا كيو") == (True, "") and q.wake_split(u"ياكيو ازيك") == (True, u"ازيك")
    assert q.wake_split(u"ازيك يا كيو") == (True, u"ازيك") and q.wake_split(u"hey Q, who are you?") == (True, "who are you")


def test_recogniser_spellings_of_the_wake_word():
    for s in (u"ياتيو", u"يا تي", u"يا قيو", u"ياكويو", u"ياكي و"):
        assert q.wake_split(s) == (True, ""), s
    # the greeting wake, as Cohere writes it: the greeting is kept (spelt as the rows carry it), so Q greets back
    for s in (u"هي كيو", u"هيكيو", u"هاي كو يو", u"هاي كيو", u"هاي كيوب"):
        assert q.wake_split(s) == (True, u"هاي"), s
    # "هي" is also the pronoun: a question about Cube is not a wake word
    assert q.wake_split(u"ايه هي كيوب") == (False, u"ايه هي كيوب")
    assert q.wake_split(u"هي كيوب شركة ايه") == (False, u"هي كيوب شركة ايه")


def test_recogniser_spellings_reach_the_greeting(brain):
    for s in (u"هي كيو", u"هيكيو", u"هاي كو يو"):
        assert title_of(s, brain).startswith("Greeting"), s
    assert title_of(u"ايه هي كيوب", brain).startswith("What is Cube?")


# ---------------------------------------------------------------- 3. "مين كيو", Latin brand names
def test_a_question_about_q_keeps_its_q():
    assert q.wake_split(u"مين كيو") == (True, u"مين كيو") and q.wake_split(u"كيو مين") == (True, u"كيو مين")
    assert q.wake_split(u"يا كيو ايه") == (True, u"يا كيو ايه") and q.wake_split(u"كيو فين؟") == (True, u"كيو فين")
    assert q.wake_split(u"يا كيو انت مين") == (True, u"انت مين")          # more than question words: the rest, as before
    assert q.wake_split(u"كيو") == (True, "")                              # the bare wake word alone still gives "yes?"


def test_latin_q_and_cube_are_the_arabic_tokens():
    assert q.norm(u"مين q") == u" مين كيو " and q.norm(u"مين Q؟") == u" مين كيو "
    assert q.norm(u"شركة cube") == u" شركه كيوب " and q.norm("Cubes") == u" كيوب "
    assert q.norm(u"كيو") != q.norm(u"كيوب")                                 # Q and Cube stay different tokens


def test_who_is_q_rows(brain):
    for s in (u"مين كيو", u"كيو مين", u"مين q", u"مين كيو؟"):
        assert title_of(s, brain).startswith("Who is Q?"), s


def test_english_brain_still_matches_and_is_not_taken_for_arabic():
    rules, fallback = q.load_brain(BRAIN_EN)
    assert not q.is_arabic(rules, fallback) and q.is_arabic(*q.load_brain(BRAIN_AR))
    assert q.best_answer("who founded cube", rules, fallback)[0].startswith("Who founded Cube?")
    assert q.best_answer("who founded Cube?", rules, fallback)[0].startswith("Who founded Cube?")


# ---------------------------------------------------------------- 4. numbers spelt out
def test_number_words_become_digits():
    assert q.norm(u"الفين وسبعة وعشرين") == " 2027 " and q.norm(u"ألفين و سبعة و عشرين") == " 2027 "
    assert q.norm(u"الفين وعشرين") == " 2020 " and q.norm(u"الفين وخمسين") == " 2050 " and q.norm(u"الفين و عشرين") == " 2020 "
    assert q.norm(u"الفين وخمسة") == " 2005 " and q.norm(u"الفين واحد") == " 2001 " and q.norm(u"سنة الفين") == u" سنه 2000 "
    assert q.norm(u"اربعة وعشرين") == " 24 " and q.norm(u"خمسة وتلاتين") == " 35 " and q.norm(u"خمسة وثلاثين") == " 35 "
    assert q.norm(u"خمسة") == " 5 " and q.norm(u"عشرة") == " 10 " and q.norm(u"اتناشر") == " 12 " and q.norm(u"واحد وعشرين") == " 21 "
    assert q.norm(u"القاهرة ٢٠٥٠") == u" قاهره 2050 " and q.norm(u"القاهرة الفين وخمسين") == u" قاهره 2050 "
    # "واحد" / "اتنين" alone stay words (someone, Monday); ordinals are not numbers
    assert q.norm(u"واحد من الموظفين") == u" احد من موظفين " and q.norm(u"يوم الاتنين") == u" يوم اتنين "
    assert q.norm(u"المهمة الخامسة") == u" مهمه خامسه "
    assert q.stems(u"الفين وسبعة وعشرين") == ["2027"] == q.stems("2027")      # a keyword may carry the digits


def test_spoken_years_reach_the_rows_with_digits(brain):
    assert title_of(u"القاهرة الفين وخمسين دي ايه", brain) == title_of(u"القاهرة 2050 دي ايه", brain)
    assert title_of(u"القاهرة الفين وخمسين دي ايه", brain).startswith("What is Cairo 2050?")
