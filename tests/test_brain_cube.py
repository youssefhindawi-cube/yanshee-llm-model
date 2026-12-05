# -*- coding: utf-8 -*-
"""The Cube-profile rows (merged 2 Dec 2026 into both brains, TV column cube/cube_pNN.mp4): paraphrased questions land on
the new rows, project and client questions reach "Past work" / "Clients" (the client phrases left the guard row), prices
and safety stay with the hand-off, the old rows keep their own questions and room chatter stays fallback. The English
brain gets a shorter check of the same. No robot, no TV.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_brain_cube.py"""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import q_yanshee  # noqa: E402

BRAIN = os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md")
BRAIN_EN = os.path.join(ROOT, "Q_Brain_Brief_Yanshee.md")


@pytest.fixture(scope="module")
def brain():
    return q_yanshee.load_brain(BRAIN)


@pytest.fixture(scope="module")
def brain_en():
    return q_yanshee.load_brain(BRAIN_EN)


def title_of(question, rules_fallback):
    rules, fallback = rules_fallback
    return q_yanshee.best_answer(question, rules, fallback)[0]


# ---------------------------------------------------------------- the rows themselves
@pytest.mark.parametrize("path", [BRAIN, BRAIN_EN])
def test_rows_are_well_formed(path):
    rules, _ = q_yanshee.load_brain(path)
    new = [r for r in rules if r.get("tv", "").startswith("cube/") and not r["title"].startswith("Saudi")]
    assert len(new) == 52
    titles = [r["title"] for r in rules]
    assert len(set(titles)) == len(titles), "duplicate titles"
    for r in new:
        assert not r["guard"], "a new row must not be a guard row: " + r["title"]
        assert 8 <= len(r["kws"]) <= 100, (r["title"], len(r["kws"]))
        assert len(r["answer"].split()) <= q_yanshee.MAX_WORDS, "answer longer than %d words (trim_words would cut it): %s (%d)" % (
            q_yanshee.MAX_WORDS, r["title"], len(r["answer"].split()))
        assert re.match(r"^cube/cube_p\d\d\.mp4$", r["tv"]), r["tv"]
        assert r["gesture"] == ""
        # a keyword must not be a bare stop word (it would match any sentence containing it)
        for k, slots in zip(r["kws"], r["pat"]):
            assert any(kind == "c" for _, _, kind in slots) or len(slots) >= 2, "function-word-only keyword %r in %s" % (k, r["title"])


def test_guard_row_keeps_prices_and_safety_only(brain):
    rules, _ = brain
    guard = [r for r in rules if r["guard"]]
    assert len(guard) == 1
    kws = set(k.strip() for k in guard[0]["kws"])
    for gone in (u"عميل", u"عملاء", u"زباين", u"بتشتغلوا مع مين", u"مشروع", u"مشاريع", u"بورتفوليو", u"اعمالكم"):
        assert gone not in kws, gone
    for kept in (u"سعر", u"تكلفه", u"عقد", u"مناقصه", u"امان", u"مطابق", u"رخصه"):
        assert kept in kws, kept


# ---------------------------------------------------------------- paraphrases that must reach the new rows
NEW = [
    ("احكيلي عن الدكتور اشرف", "Founder bio"),
    ("عايز اعرف سيرة المؤسس", "Founder bio"),
    ("الدكتور أشرف عمل إيه في حياته", "Founder bio"),
    ("توتيرا دي ايه", "Tutera & METATUT"),
    ("المؤسس بيشتغل على ايه دلوقتي", "Tutera & METATUT"),
    ("احكيلي تاريخكم بالتفصيل سنة بسنة", "Milestones"),
    ("ايه اهم المحطات في تاريخ كيوب", "Milestones"),
    ("اسم الشركة الرسمي ايه", "Company card"),
    ("رؤيتكم الجديدة في 2026 ايه", "Vision 2026"),
    ("مهمة كيوب ايه", "Mission statement"),
    ("ايه المبادئ الأخلاقية عندكم", "Moral principles"),
    ("بتلتزموا بالمواعيد", "Moral principles"),
    ("ايه فلسفة التصميم بتاعتكم في 2026", "Design principles 2026"),
    ("بتهتموا بالبيئة والاستدامة", "Sustainability"),
    ("بتستخدموا الذكاء الاصطناعي في الشغل", "AI & technology"),
    ("ايه الخدمات اللي بتقدموها", "Services"),
    ("بتعملوا تصميم داخلي", "Services"),
    ("بتعملوا فيديوهات وريندر", "Opet visuals"),
    ("بتشرفوا على التنفيذ ولا تصميم بس", "Construction supervision"),
    ("عندكم خبرة كام سنة", "Numbers"),
    ("عندكم ابحاث علمية", "Numbers"),
    ("خدتوا جوايز", "Awards"),
    ("اشتغلتوا مع مين", "Clients"),
    ("مين شركاءكم", "Clients"),
    ("مين عملاءكم", "Clients"),
    ("بتشتغلوا مع مين", "Clients"),
    ("عملاء كيوب مين", "Clients"),
    ("بتشتغلوا مع الحكومة", "Government partners"),
    ("اشتغلتوا مع وزارات ايه", "Government partners"),
    ("بتشتغلوا في كام دولة", "Countries"),
    ("عندكم شغل في اوروبا", "Countries"),
    ("الهيكل التنظيمي بتاع الشركة ايه", "Organization"),
    ("عندكم كام موظف", "Organization"),
    ("رقم التليفون بتاعكم ايه", "Contact"),
    ("ايميل الشركة ايه", "Contact"),
    ("انجازاتكم ايه", "Past work"),
    ("صممتوا ايه قبل كده", "Past work"),
    ("ايه اخر شغل عملتوه", "Past work"),
    ("ايه مشاريعكم السابقة", "Past work"),
    ("ورينا البورتفوليو بتاعكم", "Past work"),
    ("اعمالكم السابقة", "Past work"),
    ("اشتغلتوا على ايه قبل كده", "Past work"),
    ("خططتوا مدن ايه", "City visions"),
    ("عملتوا ايه في العاصمة الادارية", "New Capital"),
    ("رؤية عمان السياحية ايه", "Oman tourism vision"),
    ("عملتوا ايه في عمان", "Oman tourism vision"),
    ("عملتوا ايه لغزة", "Gaza vision"),
    ("عندكم شغل في ليبيا", "Libya new capital"),
    ("اشتغلتوا في فيتنام", "Vinhomes Vietnam"),
    ("عملتوا ايه في الامارات", "Majarra UAE"),
    ("عندكم شغل في روسيا", "Grozny Russia"),
    ("صممتوا كمبوندات", "Residential & resorts"),
    ("عملتوا ايه في الغردقة", "Residential & resorts"),
    ("كمبوند زمرة ده ايه", "Zomra East"),
    ("احكيلي عن بوردووك", "Boardwalk"),
    ("ريد هيلز في سهل حشيش", "Red Hills"),
    ("فورتكس ده ايه", "Vortex Hurghada"),
    ("عندكم شغل في الساحل الشمالي", "Ras El Hekma"),
    ("صممتوا مولات", "Retail & commercial"),
    ("محطة المونوريل في العاصمة", "LRT mall & station"),
    ("صممتوا ابراج", "Towers"),
    ("برج كيميت ده ايه", "Kemet Tower"),
    ("ايه حكاية ابراج الشبيلي", "Shubaily Twin Towers"),
    ("عملتوا ايه في جدة", "Al Mutlaq Tower"),
    ("صممتوا مدارس", "Cultural & educational"),
    ("مدرسة صحارى الدولية", "Sahara International School"),
    ("المسرح القومي عملتوا فيه ايه", "National Theatre"),
    ("عندكم مدن صناعية", "Industrial & logistics"),
    ("مدينة طربول الصناعية", "Tarboul Industrial City"),
    ("اشتغلتوا في الاقصر", "Luxor"),
    ("مستشفى 57357", "Governmental & public"),
    ("قصر مصر ده ايه", "Egypt Palace"),
    ("عملتوا ايه في دمياط", "Damietta Governorate HQ"),
    ("السفارة الفلسطينية", "Palestinian Embassy"),
    ("جزر لجين في صلالة", "Lujain Islands"),
]


@pytest.mark.parametrize("question,title", NEW)
def test_new_rows_answer_paraphrases(brain, question, title):
    assert title_of(question, brain).startswith(title), q_yanshee.explain(question, brain[0])[:4]


# ---------------------------------------------------------------- latest project vs past work, and the guard
@pytest.mark.parametrize("question", ["اخر مشروع ليكم ايه", "احدث مشروع عندكم", "شغالين على ايه دلوقتي", "المشروع الحالي ايه"])
def test_latest_project_questions_stay_on_alex(brain, question):
    assert title_of(question, brain).startswith("Latest project"), q_yanshee.explain(question, brain[0])[:4]


def test_plural_latest_projects_reach_a_portfolio_row(brain):
    # "اخر مشاريعكم" sits on both rows; Past work covers "مشاريعكم ايه" too and lists the portfolio ending with ALEX 2040
    assert title_of("اخر مشاريعكم ايه", brain).startswith(("Past work", "Latest project"))


def test_prices_and_safety_still_guarded(brain):
    for q in ("المشروع ده هيتكلف كام", "المبنى ده آمن", "التصميم بيتكلف كام", "الشغل ده غالي", "هتكسبوا المناقصة",
              "عرض السعر كام", "نوقع العقد امتى"):
        assert title_of(q, brain).startswith("Projects / prices / safety"), q


# ---------------------------------------------------------------- the old rows keep their own questions
OLD = [
    ("مين مؤسس الشركة", "Who founded Cube?"),
    ("مين اللي اسس كيوب", "Who founded Cube?"),
    ("الدكتور اشرف مين", "Who founded Cube?"),
    ("مين صاحب الشركة دي", "Who founded Cube?"),
    ("ازيك يا كيو", "Greeting"),
    ("صباح الخير", "Greeting"),
    ("رؤيتكم ايه للمستقبل", "Vision"),
    ("رؤية كيوب ايه", "Vision"),
    ("حلمكم ايه", "Vision"),
    ("مكتبكم فين", "Where are you?"),
    ("مقركم فين بالظبط", "Where are you?"),
    ("عنوانكم ايه", "Where are you?"),
    ("انت مين", "Who is Q?"),
    ("انت ذكاء اصطناعي", "Who is Q?"),
    ("القاهرة 2050 دي ايه", "What is Cairo 2050?"),
    ("احكيلي عن الاهتمامات الاربعة", "The Four Cares"),
    ("ايه قيم كيوب", "The Four Cares"),
    ("رسالتكم ايه", "The Four Cares"),
    ("عندكم كام استوديو", "How many studios?"),
    ("كيوب اتأسست امتى", "Company history"),
    ("احكيلي قصة كيوب", "Company history"),
    ("كيوب بتشتغل في ايه", "What is Cube?"),
    ("عندكم شغل برا مصر", "Saudi / Gulf work"),
    ("القرية الصناعية في جازان", "Saudi / Gulf work"),
    ("اقدر اسألك عن ايه", "Capabilities"),
    ("شكرا يا كيو مع السلامة", "Closing"),
    ("المشروع ده هيتكلف كام", "Projects / prices / safety"),
    ("المبنى ده آمن", "Projects / prices / safety"),
    ("ايه هو مشروع اليكس 2040", "Alex: what is it?"),
    ("اعرض مشروع اسكندرية", "Alex full presentation"),
]


@pytest.mark.parametrize("question,title", OLD)
def test_old_rows_keep_their_questions(brain, question, title):
    assert title_of(question, brain).startswith(title), q_yanshee.explain(question, brain[0])[:4]


# ---------------------------------------------------------------- chatter stays unanswered
CHATTER = [
    "هاتلي كوباية شاي لو سمحت", "انا هروح اشتري حاجة واجي", "الاجتماع هيبدأ الساعة كام", "ايه رأيك في الماتش امبارح",
    "ممكن تعلي الصوت شوية", "اكيد", "ماشي تمام", "عايز اشرب حاجة", "مين اللي جه النهارده", "الطريق كان زحمة اوي",
    "روح هات الورق من فوق", "الشركة دي كبيرة", "المحسن ده مين", "قول تاني لو سمحت", "انا تعبان شوية النهارده",
    "الجو عامل ايه النهارده", "هات التليفون من الشنطة", "رايح المول بعد الشغل", "الشمس حامية النهارده",
    "دي حاجة مهمة اوي", "الكوبري زحمة", "هاخد تاكسي", "الوقت اتأخر",
]


@pytest.mark.parametrize("sentence", CHATTER)
def test_chatter_falls_back(brain, sentence):
    assert title_of(sentence, brain) == "(fallback)", q_yanshee.explain(sentence, brain[0])[:3]


# ---------------------------------------------------------------- the English brain, briefly
NEW_EN = [
    ("tell me about the founder", "Founder bio"),
    ("what is tutera", "Tutera & METATUT"),
    ("what services do you offer", "Services"),
    ("do you use artificial intelligence", "AI & technology"),
    ("have you won awards", "Awards"),
    ("who are your clients", "Clients"),
    ("which countries do you work in", "Countries"),
    ("how can i contact you", "Contact"),
    ("what are your past projects", "Past work"),
    ("show me your portfolio", "Past work"),
    ("what is your latest project", "Latest project"),
    ("what did you do in the new capital", "New Capital"),
    ("tell me about kemet tower", "Kemet Tower"),
    ("the national theatre", "National Theatre"),
    ("tell me about the company", "What is Cube?"),
    ("where is your office", "Where are you?"),
    ("how much does a project cost", "Projects / prices / safety"),
]


@pytest.mark.parametrize("question,title", NEW_EN)
def test_english_rows(brain_en, question, title):
    assert title_of(question, brain_en).startswith(title), q_yanshee.explain(question, brain_en[0])[:4]


@pytest.mark.parametrize("sentence", ["the meeting starts at ten", "that was a long drive this morning", "what time is it",
                                      "my car is parked outside", "the station is far from here", "sure", "let us go for lunch"])
def test_english_chatter_falls_back(brain_en, sentence):
    assert title_of(sentence, brain_en) == "(fallback)", q_yanshee.explain(sentence, brain_en[0])[:3]
