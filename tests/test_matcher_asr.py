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


def test_persian_block_letters_and_the_meem_mishearing_reach_q01():
    """6 Dec 2026 on the real robot: Cohere wrote "يا گيو، أنت مين؟" (Persian gaf) -> 'not for Q' in strict mode, and
    "ميم كيو." -> fallback. Foreign-block letters fold to Arabic before the trigger patterns; ميم -> مين."""
    import q_yanshee as q
    rules, fb = q.load_brain("Q_Brain_Brief_Yanshee_ar.md")
    for text in (u"يا گيو، أنت مين؟", u"ميم كيو.", u"ياگيو انت مين", u"هاي گيو مين كيو", u"يا کيو، مين کيو؟"):
        assert q.has_trigger(text), text
        addressed, rest = q.wake_split(text)
        assert addressed, text
        hit = q.best_answer(text, rules, fb)
        assert hit and "712 Q01" in hit[0], (text, hit)
    assert q.norm(u"گيو ی ک") == u" كيو ي ك "
    assert u" مين " in q.norm(u"ميم كيو")


def test_live_mishearings_of_the_trigger_and_the_year_6_dec():
    """Heard on the robot with the Anker over USB (6 Dec 2026), all 'not for Q' or fallback before the fix."""
    import q_yanshee as q
    rules, fb = q.load_brain("Q_Brain_Brief_Yanshee_ar.md")
    cases = ((u"EQ ايه هو المشروع المعماري الناجح؟", "712 Q03"), (u"يكيوب، ايه هو المشروع المعماري الناجح؟", "712 Q03"),
             (u"يكيوب إيه خطة يكيوب في نهاية 2027؟", "712 Q04"), (u"AQA هي نهاية عشرين سبعة وعشرين", "712 Q04"),
             (u"يا كيو ايه هو المشروع اللي نجح", "712 Q03"), (u"يكيو مين كيو", "712 Q01"),
             (u"ABQ هتاخد مكان دكتور أشرف؟", "712 Q06"), (u"ya cube هتاخد مكان دكتور أشرف", "712 Q06"),
             (u"يوتيوب، هتتخرج في إبريل 27؟", "712 Q07"), (u"يو، بتركب التطور ازاي؟", "712 Q08"),
             (u"يوتيوب إحنا بنحتفل بإنجازات الفريق، هتقولنا إيه؟", "712 Q17"),
             (u"U بتواكب التطور إزاي؟", "712 Q08"), (u"يو، مين كيو", "712 Q01"))
    assert q.wake_split(u"الـ Q") == (True, "")          # a bare call with the article: the wake reply, not the fallback
    assert q.wake_split(u"يا كيو") == (True, "")
    for text, want in cases:
        addressed, rest = q.wake_split(text)
        assert addressed, text
        hit = q.best_answer(rest, rules, fb)
        assert hit and want in hit[0], (text, hit)
    assert q.norm(u"عشرين سبعة وعشرين") == u" 2027 " and q.norm(u"عشرين") == u" 20 "
    assert q.norm(u"عشرين خمسه") == u" 20 5 "
    # the company's name alone is still not a trigger
    for text in (u"كيوب في نهاية 2027 هتبقى فين", u"يقول ايه", u"كيوب كونسلتنتس"):
        assert not q.has_trigger(text), text


def test_call_word_spellings_from_the_spoken_bench_6_dec():
    """tools/spoken_eval.py --gate strict on tools/cases_712_calls.tsv (VoiceTut Hassan/Hanan through Cohere, 6 Dec 2026): what
    the recogniser wrote where "يا كيو" / "كيو،" / "يا كيوب" was said. Each is a trigger; the negatives below stay silent."""
    import q_yanshee as q
    rules, fb = q.load_brain("Q_Brain_Brief_Yanshee_ar.md")
    cases = ((u"آآآآ كايو، ممكن تعرفنا بنفسك وتقولنا إنت مين؟", "712 Q01"),      # "يا" became a hesitation, كيو -> كايو
             (u"كايو، انت مين؟", "712 Q01"), (u"مين كيو يا كايو", "712 Q01"), (u"انت مين يا كايو", "712 Q01"),
             (u"أأأ... كايو، هل إنت جاي علشان تحل محل المعماريين والمهندسين في كيوب؟", "712 Q02"),
             (u"كيف؟ إنت مين؟", "712 Q01"),                                        # "كيو،" heard as "كيف؟" (the comma's intonation)
             (u"كيف، مين أنت؟", "712 Q01"), (u"كي تحل محل المهندسين", "712 Q02"),       # "كيو،" heard as a bare "كي"
             (u"كيو تيوب في نهاية 2027", "712 Q04"),                              # "كيو، كيوب" heard as "كيو تيوب"
             (u"يكيوب... آه... إنت... مين؟", "712 Q01"), (u"يكيوب آه تحل محل المعماريين", "712 Q02"),
             (u"كيو مين q", "712 Q01"), (u"روبوت مين Q", "712 Q01"))
    for text, want in cases:
        assert q.has_trigger(text), text
        addressed, rest = q.wake_split(text)
        assert addressed, text
        hit = q.best_answer(rest if rest else text, rules, fb)
        assert hit and want in hit[0], (text, hit)
    assert q.wake_split(u"يا كايو") == (True, "") and q.wake_split(u"كايو") == (True, "")
    assert q.norm(u"مين كايو") == q.norm(u"مين كيو")
    # not triggers: the company, the city, the weekday, other vocatives, the English queue, "كيف" inside a sentence
    for text in (u"كيوب كونسلتنتس", u"كيوب في نهاية 2027 هتبقى فين", u"يوم الخميس", u"القاهرة", u"روبوتات كتير",
                 "the queue is long", u"يا كابتن", u"يا كمان", u"كيوب بتعمل ايه", u"كيف حالك", u"كيف تحل محل المعماريين",
                 u"الحكايات دي", u"عرفنا كيف نعمل", u"كيوب كي تكبر", u"لكي"):
        assert not q.has_trigger(text), text
        assert q.wake_split(text) == (False, text), text


def test_alex_rows_reach_their_rows_with_the_recognisers_spellings():
    """tools/spoken_eval.py --gate strict on tools/cases_alex_calls.tsv (VoiceTut Hassan through Cohere, 7 Dec 2026): what the
    recogniser wrote for the call word and the Alex question words. Cohere writes "كيف" (no comma) and "كيفية" for "كيو،" before a
    noun, "ربوت" for "روبوت", MSA "كم" for "كام", "Mini Q" and "Protocol Cube" in Latin letters, "كونسيبت", "الساحي" for "الساحل",
    "يحلل" for "حلل". Each reaches its Alex row; the hall chatter below (about Alexandria, no call word) stays silent."""
    import q_yanshee as q
    rules, fb = q.load_brain("Q_Brain_Brief_Yanshee_ar.md")
    cases = ((u"كايو الافتتاحية", "Alex opening"), (u"كيف افتتاحية العرض", "Alex opening"),       # "كيو،" heard as a bare "كيف"
             (u"كيف؟ ابدأ المقدمة", "Alex opening"), (u"ربوت افتتاحية العرض", "Alex opening"),    # "روبوت" lost its و
             (u"يكيوب آه افتتاحية العرض", "Alex opening"), (u"كي يحلل لنا المشروع", "Alex task 1"),
             (u"الحوار مع Mini Q", "Alex task 5"), (u"Robot - الحوار مع Mini Q", "Alex task 5"),
             (u"كيو، كم فندق؟", "Alex: hotels"), (u"كيف؟ كم فندق؟", "Alex: hotels"), (u"كم فندق؟ يا كايو!", "Alex: hotels"),
             (u"يا كيوب آه كم فندق", "Alex: hotels"), (u"كيو Protocol Cube", "Alex: Cube's five principles"),
             (u"كيف ارتفاع منسوب البحر؟", "Alex: sea level"), (u"كيف منطقة المعمورة", "Alex: Mamoura"),
             (u"كيف منطقة بحري", "Alex: Bahari"), (u"كيفية مناطق المشروع", "Alex: the seven zones"),
             (u"كايو نبدأ بإيه؟", "Alex: where to start"), (u"روبوت؟ كام شجرة؟", "Alex: trees"), (u"يا كيوب اه كام شجرة", "Alex: trees"),
             (u"الساحي الاستثماري يا كايو", "Alex: the two coasts"), (u"يا كايو كونسيبت المشروع", "Alex: the concept"),
             (u"ياكايو مشروع الإسكندرية", "Alex: what is it?"), (u"كايو: أعرض لنا مشروع الاسكندرية", "Alex full presentation"),
             (u"آآآآ كايو المهمة التانية", "Alex task 2"), (u"كيو: خبرات كيوب السابقة", "Alex task 4"))
    for text, want in cases:
        assert q.has_trigger(text), text
        addressed, rest = q.wake_split(text)
        assert addressed, text
        hit = q.best_answer(rest if rest else text, rules, fb)
        assert hit and want in hit[0], (text, hit)
    assert q.norm(u"كم فندق") == q.norm(u"كام فندق") and q.norm(u"ربوت") == q.norm(u"روبوت") and q.norm(u"Mini Q") == q.norm(u"ميني كيو")
    # hall chatter about Alexandria and the show, no call word: not a trigger, and not a scripted (712) row either, so the
    # strict gate drops it (tests/test_wake_gate.py); "كيف" is a trigger only at the start and only before a noun
    for text in (u"مشروع الاسكندرية حلو", u"الكورنيش زحمة النهارده", u"رايحين اسكندرية بعد الحفلة", u"كيف حالك يا دكتور",
                 u"كيف الحال", u"كيف كان العرض", u"المهمة التانية خلصت", u"العرض هيبدأ امتى", u"كم واحد جه", u"عرفنا كيف نعمل"):
        assert not q.has_trigger(text), text
        assert q.wake_split(text) == (False, text), text
        assert "712" not in q.best_answer(text, rules, fb)[0], text


def test_q10_survives_the_company_heard_as_two_words_7_dec():
    """Live on 7 Dec 2026 Cohere wrote "إيه أصعب حاجة اتعلمتها في كيوب؟" as "ما هي أصعب حاجة تعلمتها في كيو كود؟" and the
    building "كود" of the prices/safety guard row took the question away from Q10. The two-word spelling is folded back
    into كيوب, and a scripted 712 row matched at GUARD_OVERRIDE or better keeps its answer over a guard word."""
    rules, fb = q.load_brain(BRAIN_AR)
    assert q.norm("كيو كود") == " كيوب "
    for s in ["ما هي أصعب حاجة تعلمتها في كيو كود؟", "ايه اصعب حاجة تعلمتها في كيو كود", "اصعب حاجة تعلمتها في كيو كود",
              "اصعب حاجه اتعلمتها في كيو كود يا كيو", "يا كيو ايه اصعب حاجه اتعلمتها في كيو كود"]:
        assert q.best_answer(s, rules, fb)[0].startswith("712 Q10"), s
    # the guard still protects what it is for
    for s in ["المشروع ده هيتكلف كام", "عندكم كود البناء", "التصميم بكام يا كيو", "فيه امان في الموقع"]:
        assert q.best_answer(s, rules, fb)[0].startswith("Projects / prices"), s
    # a guard word inside a loosely scripted sentence does not open the 712 rows
    assert q.best_answer("كيوب بكام سنة", rules, fb)[0].startswith("Projects / prices")
