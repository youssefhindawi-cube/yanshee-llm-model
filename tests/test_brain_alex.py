# -*- coding: utf-8 -*-
"""The ALEX 2040 rows of the Arabic brain (Q_Brain_Brief_Yanshee_ar.md): paraphrased questions reach the right rows,
the presentation rows carry the script with well-formed slide markers, and room chatter still falls back.
No robot, no TV. Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_brain_alex.py"""
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import q_yanshee as q  # noqa: E402

AR_MD = os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md")
EN_MD = os.path.join(ROOT, "Q_Brain_Brief_Yanshee.md")
SLIDE_PATH = re.compile(r"^alex/alex_p(\d{2})\.mp4$")
MARKER = re.compile(r"\[\[slide:([^\]]*)\]\]")
PAUSE = u"⏸"
SECTIONS = ["Alex opening", "Alex task 1", "Alex task 2", "Alex task 3", "Alex task 4", "Alex task 5", "Alex closing"]


@pytest.fixture(scope="module")
def brain():
    rules, fallback = q.load_brain(AR_MD)
    return rules, fallback


def by_title(rules, prefix):
    rows = [r for r in rules if r["title"].startswith(prefix)]
    assert rows, "no row titled %s..." % prefix
    return rows[0]


def title_of(question, rules, fallback):
    return q.best_answer(question, rules, fallback)[0].split(" · ")[0]


# ---------------------------------------------------------------- questions reach the right rows
PRESENTATION_ASKS = [
    (u"ابدأ العرض", "Alex full presentation"),
    (u"اعرض مشروع اسكندرية", "Alex full presentation"),
    (u"قدم لي مشروع اليكس", "Alex full presentation"),
    (u"عرض كامل لو سمحت", "Alex full presentation"),
    (u"قول الافتتاحية", "Alex opening"),
    (u"المهمة الأولى", "Alex task 1"),
    (u"حلل المشروع", "Alex task 1"),
    (u"اقترح بدائل احسن", "Alex task 1"),
    (u"المهمة التانية", "Alex task 2"),
    (u"راجع المشروع على مبادئ كيوب", "Alex task 2"),
    (u"المهمة التالتة", "Alex task 3"),
    (u"ايه المشكلة الإدارية", "Alex task 3"),
    (u"المهمة الرابعة", "Alex task 4"),
    (u"خبرات كيوب السابقة", "Alex task 4"),
    (u"المهمة الخامسة", "Alex task 5"),
    (u"اعمل الحوار مع ميني كيو", "Alex task 5"),
    (u"ختام العرض", "Alex closing"),
]

QA_ASKS = [
    (u"ايه هو مشروع اليكس 2040", "Alex: what is it?"),
    (u"احكيلي عن نور الاسكندرية", "Alex: what is it?"),
    (u"المشروع ده فين بالظبط", "Alex: where?"),
    (u"الكورنيش الجديد طوله كام", "Alex: the New Corniche"),
    (u"فيه كام حارة في الطريق الجديد", "Alex: the New Corniche"),
    (u"إيه اللي بيخلي الشواطئ الجديدة هادية", "Alex: beaches and breakwaters"),
    (u"المشروع بيحمي المدينة ازاي من ارتفاع البحر", "Alex: sea level and protection"),
    (u"الكورنيش الذكي يعني ايه", "Alex: the Smart Corniche"),
    (u"المشروع هيخلص امتى", "Alex: phases and timeline"),
    (u"مراحل التنفيذ ايه", "Alex: phases and timeline"),
    (u"فيه فنادق في المشروع", "Alex: hotels"),
    (u"المعمورة فيها ايه", "Alex: Mamoura and Mandara"),
    (u"الاكواريوم فين", "Alex: Bahari and Phase 1"),
    (u"الزحمة هتقل ولا لأ", "Alex: traffic and pedestrian streets"),
    (u"مين ورا المشروع ده", "Alex: who is behind it"),
    (u"المشروع ليه علاقة بتاريخ الإسكندرية", "Alex: heritage and sight line"),
    (u"كام شجرة هتتزرع في الممشى", "Alex: trees"),
    (u"نبدأ بإيه", "Alex: where to start"),
    (u"اهم الارقام في المشروع", "Alex: key numbers"),
    (u"مبادئ كيوب الخمسة ايه", "Alex: Cube's five principles"),
    (u"آخر مشروع عملتوه ايه", "Latest project"),
    (u"احكيلي عن المشروع اللي فات", "Latest project"),
    (u"عملتوا كورنيش قبل كده", "Past waterfront projects"),
]

STILL_THE_OLD_ROWS = [  # the rows that were there before must keep winning their own questions
    (u"مين اللي اسس كيوب", "Who founded Cube?"),
    (u"رؤية كيوب ايه", "Vision"),
    (u"احكيلي عن الاهتمامات الاربعة", "The Four Cares"),
    (u"مبادئ كيوب", "The Four Cares"),
    (u"مكتبكم فين", "Where are you?"),
    (u"المشروع ده هيتكلف كام", "Projects / prices / safety"),
    (u"مين عملاءكم", "Clients"),
    (u"انت مين", "Who is Q?"),
    (u"مين كيو", "Who is Q?"),
]

CHATTER = [
    u"هاتلي كوباية شاي لو سمحت",
    u"انا هروح اشتري حاجة واجي",
    u"الاجتماع هيبدأ الساعة كام",
    u"الطريق كان زحمة اوي",
    u"مين اللي جه النهارده",
    u"المحسن ده مين",
    u"ممكن تعلي الصوت شوية",
    u"انا تعبان شوية النهارده",
    u"الجو حر اوي النهارده",
    u"هنتغدى فين النهارده",
    u"عندي مهمة في الشغل لازم اخلصها",
    u"ماشي تمام",
]


@pytest.mark.parametrize("question,want", PRESENTATION_ASKS + QA_ASKS + STILL_THE_OLD_ROWS)
def test_question_reaches_row(brain, question, want):
    rules, fallback = brain
    assert title_of(question, rules, fallback) == want, q.explain(question, rules)[:3]


@pytest.mark.parametrize("sentence", CHATTER)
def test_chatter_falls_back(brain, sentence):
    rules, fallback = brain
    assert title_of(sentence, rules, fallback) == "(fallback)", q.explain(sentence, rules)[:3]


# ---------------------------------------------------------------- the presentation rows
def alex_rows(rules):
    return [r for r in rules if r["title"].startswith(("Alex", "Latest project", "Past waterfront"))]


def test_every_slide_reference_is_well_formed(brain):
    rules, _ = brain
    seen = 0
    for r in alex_rows(rules):
        refs = MARKER.findall(r["answer"])
        if r.get("tv"):
            refs.append(r["tv"].split()[0])
        for ref in refs:
            m = SLIDE_PATH.match(ref)
            assert m, "%s: bad slide reference %r" % (r["title"], ref)
            assert 1 <= int(m.group(1)) <= 95, "%s: page out of the 95-page deck: %r" % (r["title"], ref)
            assert q.media_name(ref) == ref if hasattr(q, "media_name") else True
            seen += 1
    assert seen > 40


def test_sections_are_presentations_with_pauses(brain):
    rules, _ = brain
    for prefix in SECTIONS:
        r = by_title(rules, prefix)
        assert q.is_presentation(r["answer"]), prefix
        assert r["answer"].lstrip().startswith("[[slide:"), "%s: must open with its first slide" % prefix
        assert PAUSE in r["answer"], "%s: the script's pauses are missing" % prefix
        first = MARKER.search(r["answer"]).group(1)
        assert r["tv"] == first, "%s: TV column %r is not the first slide %r" % (prefix, r["tv"], first)
        assert r["gesture"] in ("talk", "wave both"), prefix
        n = len(MARKER.findall(r["answer"]))
        assert 1 <= n <= 7, "%s: %d slides" % (prefix, n)


def test_full_presentation_chains_the_sections_in_order(brain):
    rules, fallback = brain
    whole = by_title(rules, "Alex full presentation")["answer"]
    pos = -1
    for prefix in SECTIONS:
        part = by_title(rules, prefix)["answer"]
        at = whole.find(part)
        assert at > pos, "%s is missing from the full presentation or out of order" % prefix
        pos = at
    assert len(whole.split()) > 600
    # best_answer() hands a presentation back whole, not trimmed to MAX_WORDS
    title, ans = q.best_answer(u"ابدأ العرض", rules, fallback)
    assert ans == whole


def test_script_sentences_are_verbatim(brain):
    rules, _ = brain
    said = q.strip_markers(by_title(rules, "Alex full presentation")["answer"])
    for sentence in (
        u"مساء الخير. أنا كيو، المساعد الذكي لكيوب.",
        u"مشروع بيرجّع البحر لأهل الإسكندرية،",
        u"حافة البحر بطريقتين.",
        u"عندنا في كيوب خمس مبادئ. خليني أمشي عليهم واحد واحد.",
        u"سجل معلومات واحد لكل مشروع.",
        u"من الدقم في عُمان:",
        u"كيو: 7 كيلو، عشر حارات ومعاهم مسار دراجات.",
        u"كيوب كونسلتانتس.",
    ):
        assert sentence in said, sentence


def test_qa_rows_are_short_and_have_a_slide(brain):
    rules, _ = brain
    for r in alex_rows(rules):
        if r["title"].startswith("Alex ") and not r["title"].startswith("Alex:"):
            continue  # the presentation rows
        assert len(r["answer"].split()) <= q.MAX_WORDS, r["title"]
        assert not q.is_presentation(r["answer"]), r["title"]
        if r["title"] != u"Alex: trees · كام شجرة":
            assert SLIDE_PATH.match(r["tv"]), r["title"]


def test_no_money_figures_in_alex_rows(brain):
    rules, _ = brain
    for r in alex_rows(rules):
        assert not re.search(u"مليار|جنيه|EGP|bn\\b", r["answer"]), r["title"]


# ---------------------------------------------------------------- the English brain
@pytest.mark.parametrize("question,want", [
    ("what is alex 2040", "Alex: what is it?"),
    ("tell me about the alexandria project", "Alex: what is it?"),
    ("how long is the new corniche", "Alex: the New Corniche"),
    ("when will it finish", "Alex: phases and timeline"),
    ("what is your latest project", "Latest project"),
    ("are there hotels", "Alex: investment and key numbers"),
    ("how much does a project cost", "Projects / prices / safety"),
    ("who founded the company", "Who founded Cube?"),
    ("let us go for lunch", "(fallback)"),
])
def test_english_rows(question, want):
    rules, fallback = q.load_brain(EN_MD)
    assert title_of(question, rules, fallback) == want, q.explain(question, rules)[:3]


def test_english_alex_rows_have_slides():
    rules, _ = q.load_brain(EN_MD)
    rows = [r for r in rules if r["title"].startswith(("Alex:", "Latest project"))]
    assert len(rows) >= 5
    for r in rows:
        assert SLIDE_PATH.match(r["tv"]), r["title"]
        assert len(r["answer"].split()) <= q.MAX_WORDS + 20, r["title"]  # English runs longer; trim_words cuts at 60
