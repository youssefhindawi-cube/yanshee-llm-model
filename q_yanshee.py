# -*- coding: utf-8 -*-
"""Q on Yanshee - answers ONLY from Q_Brain_Brief_Yanshee.md (no server, no AI model).

Works on old Python 3 (3.5+), no extra packages needed except what the Yanshee already has.

Usage (on the Yanshee, or on a PC with --ip <robot-ip>):
  python3 q_yanshee.py --text            # type questions on the keyboard (test the brain, no audio)
  python3 q_yanshee.py --selftest        # run built-in checks of the keyword matcher
  python3 q_yanshee.py --probe           # list the voice/TTS/ASR functions your YanAPI really has
  python3 q_yanshee.py                   # live: listen with the robot's ASR, answer with its voice
  python3 q_yanshee.py --wake            # live, but only answer after "Hey Q"
  python3 q_yanshee.py --internal        # also answer Part 2 (INTERNAL) - private tests only
  python3 q_yanshee.py --ip 192.168.x.x  # control a Yanshee over the network from a PC
  python3 q_yanshee.py --text --voice en_GB-jenny_dioco-medium   # laptop voice: any .onnx in ./voices, or "espeak"
  python3 q_yanshee.py --mic             # laptop only: listen with the laptop microphone (offline), speak with the laptop voice
  python3 q_yanshee.py --mic --ip 192.168.x.x   # listen with the laptop microphone, speak through the robot
  python3 q_yanshee.py --md Q_Brain_Brief_Yanshee_ar.md --text --voice none   # silent typed test (TV found automatically)

TV layer (on by default, --tv off to disable): at start Q looks for a TV on the network by itself (q_tv.py); rows of the quick-answer table may have a 4th column, "التلفزيون (TV)": a video or image in
tv_media/ (e.g. welcome.mp4, or "welcome.mp4 loop"), or "stop". When that row answers, q_tv.py casts it to the TV
over DLNA while Q speaks. See q_tv.py.

Markers inside an answer: a cell may hold slide markers [[slide:alex/alex_p01.mp4]] (a file under tv_media/), pauses ⏸
(⏸⏸ = a longer one), gesture markers [[gesture:wave both]] (any cell q_gestures.parse_cell accepts), sound markers
[[sound:applause]] (sounds/applause.wav, played in the voice's stream by live_arabic_web.present()) and emotion markers
[[emotion:excited]] (an ElevenLabs audio tag for the words after it on Eleven v3/v4, silent on other voices). Q speaks the text
segment by segment: a slide is cast and a gesture started when the voice reaches its marker, every ⏸ is a short silence
(see split_segments() below and the README section "Presentations, pauses and gestures in an answer"). Saying "كفاية" /
"خلاص" / "stop" while such an answer runs ends it (live_arabic_web.py).

Laptop voice: if the Piper package is installed (pip install piper-tts) and a voice model sits in ./voices,
answers are spoken with that natural voice; otherwise espeak is used; otherwise answers are only printed.
On the robot (or with --ip) the robot's own TTS is used and this is ignored.

Laptop microphone: --mic needs the Vosk package (pip install vosk) and an English model folder in ./stt
(default vosk-model-small-en-us-0.15, from alphacephei.com/vosk/models). Recognition runs offline on the laptop.
"""
from __future__ import print_function

import argparse
import io
import os
import re
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MAX_WORDS = 60  # about 25-30 seconds of speech


# ---------------------------------------------------------------- knowledge (from the md)
AR = re.compile(r"[\u0600-\u06ff]")
NO_STRIP = {"الفين"}   # "الفين" is 2000 in speech ("سنة الفين"), not ال + فين (where)
# Arabic punctuation sits inside the Arabic block, so the "keep letters and digits" regex below would leave it glued to
# the word ("مين؟" is not "مين"): ، ؍ ؛ ؞ ؟ ٪ ٫ ٬ ٭ ۔ and the ornaments go first. The recognisers (Cohere above all) write
# a ؟ after nearly every question and ، : . ... inside sentences.
AR_PUNCT = re.compile(u"[\u060c\u060d\u061b\u061e\u061f\u066a-\u066d\u06d4\u06dd\u06de\u06e9\ufd3e\ufd3f]")
# Brand names the recognisers sometimes write in Latin letters: one token each, both spellings match the same keyword.
LATIN_NAMES = {"q": u"كيو", "cube": u"كيوب", "mini": u"ميني"}   # "الحوار مع Mini Q" (Alex task 5, 7 Dec 2026)
# Letters the recogniser sometimes writes from the Persian/Urdu blocks (it heard "يا گيو" for "يا كيو"), folded to their
# Arabic twins before anything else looks at the text; also a few whole-word mishearings of stage words (ASR_FIXES).
FOREIGN_LETTERS = {u"گ": u"ك", u"ک": u"ك", u"ڪ": u"ك", u"ی": u"ي", u"ې": u"ي", u"ۀ": u"ه", u"ە": u"ه", u"ھ": u"ه", u"پ": u"ب",
                   u"چ": u"ج", u"ڤ": u"ف", u"ڨ": u"ق", u"ژ": u"ز", u"ٹ": u"ت", u"ڈ": u"د", u"ں": u"ن", u"ۓ": u"ي", u"ے": u"ي"}
ASR_FIXES = {u"ميم": u"مين", u"يكيوب": u"كيوب",   # "ميم كيو" was heard for "مين كيو"; "يكيوب" for "يا كيو" and for "كيوب" (6 Dec 2026)
             u"كايو": u"كيو",                      # Cohere's usual spelling of the name after "يا" (tools/cases_712_calls.tsv, 6 Dec 2026)
             u"كم": u"كام",                        # the MSA "how many" for "كام" ("كم فندق", tools/cases_alex_calls.tsv, 7 Dec 2026)
             u"ربوت": u"روبوت"}                    # "ربوت افتتاحية العرض" (7 Dec 2026); ROBOT accepts it as a trigger too
ASR_PHRASES = {u" كيو كود ": u" كيوب "}            # Cohere heard the company as two words, "اتعلمتها في كيو كود" (live, 7 Dec 2026)


def fix_letters(text):
    """Fold foreign-block letters to Arabic (گيو -> كيو) so the trigger-word patterns and norm() see the same word."""
    for a, b in FOREIGN_LETTERS.items():
        if a in text:
            text = text.replace(a, b)
    return text.replace(u"\u0640", "")       # tatweel: "الـ Q" (6 Dec 2026) -> "ال Q"
# Egyptian number words -> digits, so a keyword may carry the digits ("2027", "24") whatever the recogniser wrote
# ("الفين وسبعة وعشرين", "اربعه وعشرين"). After the hamza/ة normalisation above, so "ألفين", "سبعة" are already "الفين", "سبعه".
# "واحد" and "اتنين" alone stay words (one/someone, Monday); inside a compound or after "الفين" they count.
NUM_UNITS = {u"واحد": 1, u"اتنين": 2, u"اثنين": 2, u"تلاته": 3, u"ثلاثه": 3, u"اربعه": 4, u"خمسه": 5, u"سته": 6, u"سبعه": 7,
             u"تمانيه": 8, u"ثمانيه": 8, u"تسعه": 9}
NUM_TEENS = {u"عشره": 10, u"حداشر": 11, u"احداشر": 11, u"اتناشر": 12, u"اطناشر": 12, u"اثناشر": 12, u"تلاتاشر": 13, u"ثلاثاشر": 13,
             u"اربعتاشر": 14, u"خمستاشر": 15, u"ستاشر": 16, u"سبعتاشر": 17, u"تمنتاشر": 18, u"تسعتاشر": 19}
NUM_TENS = {u"عشرين": 20, u"تلاتين": 30, u"ثلاثين": 30, u"اربعين": 40, u"خمسين": 50, u"ستين": 60, u"سبعين": 70, u"تمانين": 80,
            u"ثمانين": 80, u"تسعين": 90}


def _numword(w, table):
    """The value of number word w in table, with or without a leading و ("وعشرين"); None when it is not one."""
    if w in table:
        return table[w]
    if len(w) > 1 and w[0] == u"و" and w[1:] in table:
        return table[w[1:]]
    return None


def _small_number(words, i, alone=True):
    """A number below 100 spelt out at words[i]: (value, words used) or None. units + tens ("سبعه وعشرين", "سبعه و عشرين"),
    a teen, tens, or (alone=False, after "الفين") a lone unit; a lone unit of 3..9 counts anywhere, "واحد"/"اتنين" only in
    a compound."""
    if i >= len(words):
        return None
    u = _numword(words[i], NUM_UNITS)
    j = i + 2 if i + 1 < len(words) and words[i + 1] == u"و" else i + 1      # "و" said as its own word
    if u is not None and j < len(words) and _numword(words[j], NUM_TENS) is not None:
        return u + _numword(words[j], NUM_TENS), j + 1 - i
    t = _numword(words[i], NUM_TEENS)
    if t is not None:
        return t, 1
    t = _numword(words[i], NUM_TENS)
    if t is not None:
        return t, 1
    if u is not None and (u >= 3 or not alone):
        return u, 1
    return None


def number_words(words):
    """Spelt-out numbers in a normalised word list -> digits: "الفين وسبعه وعشرين" -> "2027", "اربعه وعشرين" -> "24",
    "خمسه" -> "5", "الفين" alone -> "2000"; a leading و on a number word is dropped with it ("وعشرين")."""
    out, i = [], 0
    while i < len(words):
        w = words[i]
        if w in (u"الفين", u"والفين"):
            j = i + 2 if i + 1 < len(words) and words[i + 1] == u"و" else i + 1
            n = _small_number(words, j, alone=False)
            if n:
                out.append(str(2000 + n[0]))
                i = j + n[1]
            else:
                out.append("2000")
                i += 1
            continue
        n = _small_number(words, i)
        if n:
            out.append(str(n[0]))
            i += n[1]
            continue
        out.append(w)
        i += 1
    merged, k = [], 0                      # "عشرين سبعه وعشرين" = twenty twenty-seven -> 2027 (heard 6 Dec 2026 for 2027)
    while k < len(out):
        if out[k] == "20" and k + 1 < len(out) and re.match(r"^[1-9][0-9]$", out[k + 1]):
            merged.append("20" + out[k + 1]); k += 2
        else:
            merged.append(out[k]); k += 1
    return merged


def norm(text):
    """Make keywords and recognised speech comparable: lower-case, strip punctuation (Latin and Arabic: ؟ ، ؛ ...), drop
    an English plural 's', and for Arabic: remove diacritics and tatweel, unify hamza/alef forms, ة->ه, ى->ي,
    Eastern->Western digits, spelt-out numbers -> digits (number_words()), a Latin "q"/"cube" -> كيو/كيوب, and strip a
    leading و/ف and the article ال from longer words ("والمكتب" -> "مكتب")."""
    text = fix_letters(text.lower())
    text = re.sub(r"[\u064b-\u0652\u0640]", "", text)
    text = AR_PUNCT.sub(" ", text)
    text = re.sub("[أإآ]", "ا", text).replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي").replace("ء", "")
    for e, w in zip("٠١٢٣٤٥٦٧٨٩", "0123456789"):
        text = text.replace(e, w)
    text = re.sub(r"[^a-z0-9\u0600-\u06ff ]+", " ", text)
    words = []
    for w in number_words(text.split()):
        if not AR.match(w) and len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        w = LATIN_NAMES.get(w, w)
        w = ASR_FIXES.get(w, w)
        if AR.match(w):
            if len(w) > 5 and w.startswith("هات"):      # Cohere writes the future prefix هـ as "هات": هاتاخد -> هتاخد
                w = "هت" + w[3:]
            if len(w) > 3 and w[0] in "وف":
                w = w[1:]
            if len(w) > 4 and w.startswith("ال") and w not in NO_STRIP:
                w = w[2:]
        words.append(w)
    text = " " + " ".join(words) + " "
    for a, b in ASR_PHRASES.items():
        text = text.replace(a, b)
    return text


def trim_words(text, limit=MAX_WORDS):
    words = text.split()
    if len(words) <= limit:
        return text
    cut = " ".join(words[:limit])
    end = max(cut.rfind(". "), cut.rfind("? "), cut.rfind("! "))
    return cut[:end + 1] if end > 40 else cut.rstrip(",;:") + "."


def load_brain(md_path, internal=False):
    """Parse the speech-ready table (public) and, optionally, the Part 2 bullets (internal)."""
    with io.open(md_path, encoding="utf-8") as f:
        lines = f.read().splitlines()

    rules, fallback = [], None
    in_table = False
    for line in lines:
        if line.startswith("### Speech-ready quick answers"):
            in_table = True
            continue
        if in_table and line.startswith("## "):
            in_table = False
        if in_table and line.startswith("|"):
            cells = [c.strip() for c in line.strip().strip("|").split("|")]
            if len(cells) < 3 or cells[0].lower() == "keywords" or cells[0] == "الكلمات المفتاحية" or set(cells[0]) <= set("-: "):
                continue
            keys, title, answer = cells[0], cells[1], cells[2]
            tv = cells[3] if len(cells) > 3 else ""          # optional TV column: a file in tv_media/ to show, or "stop"
            gesture = cells[4] if len(cells) > 4 else ""     # optional gesture column: wave, bow, none, ... (q_gestures.py)
            if keys.startswith("(anything else)"):
                fallback = answer
                continue
            raw = [k.strip() for k in keys.split(",") if k.strip()]
            rules.append({"title": title, "kws": [norm(k) for k in raw], "pat": [keyword_slots(k) for k in raw],
                          "answer": answer, "tv": tv, "gesture": gesture,
                          "guard": title.startswith("Projects") or "المشاريع" in title})

    if internal:
        part2 = False
        for line in lines:
            if line.startswith("## PART 2"):
                part2 = True
                continue
            if part2 and line.startswith("## "):
                break
            m = re.match(r"- \*\*(.+?)(?: \((?:employee|admin)\))?:\*\*\s*(.+)", line)
            if part2 and m:
                label, body = m.group(1), m.group(2)
                body = re.sub(r"\*+", "", body)
                label_words = [w for w in re.split(r"[^a-z\u0600-\u06ff]+", label.lower()) if len(w) > 3 or (AR.match(w) and len(w) > 2)]
                rules.append({"title": "INTERNAL: " + label, "kws": [norm(w) for w in label_words],
                              "pat": [keyword_slots(w) for w in label_words],
                              "answer": body, "guard": False, "internal": True})
    weigh_shared_words(rules)
    if not fallback:
        fallback = "I don't have that information. I can tell you about our history, vision and offices, or find a colleague who can help."
    return rules, fallback


def tv_cell(title, rules):
    """The TV column of the row best_answer() picked ("" when the row has none, or for the fallback)."""
    for r in rules:
        if r["title"] == title:
            return r.get("tv", "")
    return ""


def gesture_cell(title, rules):
    """The gesture column of the row best_answer() picked ("" when the row has none, or for the fallback)."""
    for r in rules:
        if r["title"] == title:
            return r.get("gesture", "")
    return ""


# ---------------------------------------------------------------- matcher
# A keyword cell is a list of phrases separated by commas; inside a phrase, a/b/c lists alternatives for one word
# ("مين اسس/عمل/بدا كيوب/الشركه"). Each word of a phrase is a slot. Matching is by stems (stem()), so "مكتبكم",
# "المكتب" and "مكاتبكم" all reach the keyword "مكتب", and a word may differ from the keyword by one letter when
# both are long enough (fuzzy_ok()), which absorbs recogniser slips ("استديو", "ستوديو"). A row's score is the
# best covered share of one of its phrases: content words weigh 1 (less when several rows share the word, see
# weigh_shared_words()), question words (QWORDS: "مين", "ايه", "who", ...) QW_W, other function words (STOP) STOP_W,
# and a fuzzy hit counts FUZZY_W of its word. A phrase counts only if at least one content word was found (or, for
# phrases made of function words only, such as "انت مين" or "فين", if it occurs whole and in order).
# Rows below MIN_SCORE lose to the fallback; addressed_enough() relies on that to leave room chatter alone.
AR_PREFIXES = ("وال", "فال", "بال", "كال", "لل", "ال", "و", "ف", "ب", "ل", "ك")
AR_SUFFIXES = ("كوا", "هم", "ها", "كم", "نا", "ني", "ين", "ون", "ات", "ي", "ه", "ت", "ك")
QWORDS = set(u"مين ايه فين كام امتي ازاي ليه who what where when how why which".split())
STOP = set((u"اللي الله انت انتي انتم انتو انتوا هو هي احنا انا ده دي دول في من عن علي مع لو هل يا كده بس طيب ممكن "
            u"عايز عاوز قول قولي احكي احكيلي ايوه لا مش ولا بقي هنا تاني بالظبط يعني شويه اوي خالص جدا كمان طب يلا "
            u"سمحت فضلك اعرف عارف عند عندك عندكم عندنا عندي انهارده النهارده دلوقتي "
            u"is are am was were the a an you your do does did can could me i we us our about of to it this that "
            u"tell please many much there here in on at for and or").split())
MIN_SCORE = 0.7    # a phrase must be covered this much: both words of a two-word phrase, 2 of 3 content words, 3 of 4
QW_W = 0.6         # a question word ("ايه", "مين", "what") is worth this much of a content word, and must be there
STOP_W = 0.6       # any other function word ("اللي", "دي", "the") is worth this much
FUZZY_W = 0.8      # a one-letter-off word is worth this much of an exact one
SHARED_W = {0: 1.0, 1: 1.0, 2: 0.7}   # weight of a content word by the number of rows whose keywords use it (else 0.5)
DIGITS = re.compile(r"[0-9]")
STOP_STEMS = set()   # filled below stem(): the stems of STOP, so "تانيه" counts as the function word "تاني"


def stem(w):
    """Light Arabic stem of one normalised word: one prefix (و ف ب ل ك ال and the joined forms), then up to two
    suffixes (كوا ها هم كم نا ني ين ون ات ي ه ت ك), never below 3 letters (4 after a one-letter prefix): "مكتبكم" ->
    "مكتب", "رسالتكم" -> "رسال" (as "رساله" does), "الاهتمامات" -> "اهتمام". Non-Arabic words are returned as they are."""
    if not AR.match(w) or w in NO_STRIP:
        return w
    for p in AR_PREFIXES:
        if w.startswith(p) and len(w) - len(p) >= (4 if len(p) == 1 else 3):
            w = w[len(p):]
            break
    for _ in (1, 2):
        for x in AR_SUFFIXES:
            if w.endswith(x) and len(w) - len(x) >= 3:
                w = w[:-len(x)]
                break
    return w


STOP_STEMS.update(stem(w) for w in STOP)


def stems(text):
    """The stemmed words of a sentence or keyword phrase."""
    return [stem(w) for w in norm(text).split()]


def keyword_slots(phrase):
    """One keyword phrase -> [(alternative stems, weight, kind), ...], one slot per word; "a/b" in a word lists
    alternatives. kind is "c" (content, weight 1), "q" (question word, QW_W) or "s" (other function word, STOP_W)."""
    slots = []
    for tok in phrase.split():
        alts = []
        for a in tok.split("/"):
            alts.extend(norm(a).split())
        if alts:
            if all(a in QWORDS for a in alts):
                slots.append(([stem(a) for a in alts], QW_W, "q"))
            elif all(a in STOP or stem(a) in STOP_STEMS for a in alts):
                slots.append(([stem(a) for a in alts], STOP_W, "s"))
            else:
                slots.append(([stem(a) for a in alts], 1.0, "c"))
    return slots


def weigh_shared_words(rules):
    """A content word that several rows share ("كيوب", "الشركه", "ايه هي") says less about which row is meant than a
    word only one row has ("رؤيه", "استوديو"): its slots weigh SHARED_W[rows that use it] (0.7 for two rows, 0.5 for
    more), so "رؤية كيوب ايه" goes to Vision and not to the generic "كيوب ايه". Function-word slots keep STOP_W."""
    rows_of = {}
    for r in rules:
        for slots in row_slots(r):
            for alts, w, kind in slots:
                if kind == "c":
                    for a in alts:
                        rows_of.setdefault(a, set()).add(r["title"])
    for r in rules:
        r["pat"] = [[(alts, SHARED_W.get(max(len(rows_of.get(a, ())) for a in alts), 0.5) if kind == "c" else w, kind)
                     for alts, w, kind in slots] for slots in row_slots(r)]


def fuzzy_ok(a, b):
    """Edit distance <= 1 between two stems of 4+ letters: for 5+ letters any one change (substitution, insertion or
    deletion), for 4-letter words only an inserted or dropped letter ("مكتب" ~ "مكاتب", but not "تراث" ~ "تراب").
    Never for words with digits ("2030" is not "2050")."""
    if a == b:
        return True
    la, lb = len(a), len(b)
    if min(la, lb) < 4 or abs(la - lb) > 1 or DIGITS.search(a) or DIGITS.search(b):
        return False
    if la == lb:
        return la >= 5 and sum(1 for x, y in zip(a, b) if x != y) <= 1
    if la > lb:
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i:] == b[i + 1:]


def word_match(k, w):
    """How well question stem w stands for keyword stem k: 1 exact, 0.9 when w begins with a 4+ letter k and is at
    most 3 letters longer ("سعود" in "سعوديا"), FUZZY_W one letter off, 0 otherwise."""
    if k == w:
        return 1.0
    if len(k) >= 4 and w.startswith(k) and len(w) - len(k) <= 3:
        return 0.9
    if fuzzy_ok(k, w):
        return FUZZY_W
    return 0.0


def phrase_score(slots, qs, exact=False):
    """Covered share (0..1) of one keyword phrase in the question stems qs, and {question position: slot weight}
    for the words it used. A phrase with a question word needs that word ("الشركه دي ايه" is not "الشركه دي").
    exact=True (guard rows) accepts only exact or prefix hits of every slot."""
    got, total, used, content = 0.0, 0.0, {}, False
    for alts, w, kind in slots:
        total += w
        best, where = 0.0, None
        for i, q in enumerate(qs):
            if i in used:                  # each heard word serves one slot: "باي باي" needs two of them
                continue
            for a in alts:
                m = word_match(a, q)
                if m > best:
                    best, where = m, i
        if (exact and best < 0.9) or (kind == "q" and not best):
            return 0.0, {}
        if best:
            got += w * best
            used[where] = w
            if kind == "c":
                content = True
    if not total:
        return 0.0, {}
    if content and not exact:
        return got / total, used
    # function words only, or no content word found: the whole phrase must be there, in order
    n = len(slots)
    for i in range(len(qs) - n + 1):
        if all(qs[i + j] in slots[j][0] for j in range(n)):
            return 1.0, dict((i + j, slots[j][1]) for j in range(n))
    return 0.0, {}


def row_slots(r):
    """The compiled phrases of a row (built here for rows made without load_brain())."""
    if "pat" not in r:
        r["pat"] = [keyword_slots(k) for k in r["kws"]]
    return r["pat"]


def row_score(r, qs):
    """(best phrase share, weight of the question words the row's good phrases cover) for ranking rows."""
    best, used = 0.0, {}
    for slots in row_slots(r):
        sc, u = phrase_score(slots, qs)
        if sc >= MIN_SCORE:
            used.update(u)
        if sc > best:
            best = sc
    return best, sum(used.values())


def guard_hit(r, qs):
    """A guard row (prices / safety / projects) fires on any phrase whose words are all there, exactly (no fuzzy)."""
    return any(phrase_score(slots, qs, exact=True)[0] >= 1.0 for slots in row_slots(r))


def explain(question, rules):
    """Every row's (score, covered weight, title), best first: for --text and for tuning the table."""
    qs = stems(question)
    out = [(row_score(r, qs), r["title"]) for r in rules if not r["guard"]]
    out.sort(key=lambda t: (-t[0][0], -t[0][1]))
    return [(sc, cov, title) for (sc, cov), title in out]


def answer_text(r):
    """A row's answer as best_answer() returns it: trimmed to MAX_WORDS, except an answer with markers (slides, pauses,
    gestures), which is returned whole, markers included (split_segments() / strip_markers() take it apart; trim_words()
    would count the markers as words and could cut one in half)."""
    return r["answer"] if has_markers(r["answer"]) else trim_words(r["answer"])


GUARD_OVERRIDE = 0.8   # a scripted "712 Q" row matched this well keeps its answer even when a guard word was heard


def best_answer(question, rules, fallback):
    qs = stems(question)
    # safety first: price / safety / project questions always go to the human-hand-off answer ... unless the sentence is
    # plainly one of the scripted 712 questions: the recogniser wrote "كيوب" as "كيو كود" (7 Dec 2026) and the building
    # "كود" of the guard row took "أصعب حاجة اتعلمتها في كيوب" away from Q10. The scripted questions are known in full.
    for r in rules:
        if r["guard"] and guard_hit(r, qs):
            scripted = [(row_score(x, qs), x) for x in rules if not x["guard"] and "712 Q" in x["title"]]
            scripted = [(k, x) for k, x in scripted if k[0] >= GUARD_OVERRIDE]
            if scripted:
                k, x = max(scripted, key=lambda t: t[0])
                return x["title"], answer_text(x)
            return r["title"], answer_text(r)
    best, best_key = None, None
    for r in rules:
        if r["guard"]:
            continue
        key = row_score(r, qs)                 # ties keep the earlier row
        if key[0] >= MIN_SCORE and (best is None or key > best_key):
            best, best_key = r, key
    if best:
        return best["title"], answer_text(best)
    return "(fallback)", fallback


# ---------------------------------------------------------------- Yanshee voice I/O
def load_yanapi(ip=None):
    try:
        import YanAPI  # provided by the Yanshee SDK
    except ImportError:
        return None
    if ip and hasattr(YanAPI, "yan_api_init"):
        YanAPI.yan_api_init(ip)
    return YanAPI


# ---------------------------------------------------------------- laptop voice (not used on the robot)
VOICES_DIR = os.path.join(HERE, "voices")
DEFAULT_VOICE = "en_US-lessac-medium"
_piper = {}  # the loaded Piper voice, kept in memory so each answer starts in about 0.3 s


def load_pc_voice(name):
    """Load Piper voice ./voices/<name>.onnx, or an engine from asr/tts_backends.py ("voicetut:Hassan", "munsit:Fares").
    Returns the voice name, or None if it is missing (the reason is kept in _piper["why"])."""
    if name.split(":")[0] in ("voicetut", "munsit"):
        sys.path.insert(0, os.path.join(HERE, "asr"))
        try:
            from tts_backends import make_tts
            _piper["engine"] = make_tts(name)
            return _piper["engine"].name
        except Exception as e:
            _piper["why"] = "%s: %s" % (name, e)
            return None
    model = os.path.join(VOICES_DIR, name + ".onnx")
    if not os.path.exists(model):
        _piper["why"] = "no file " + model
        return None
    try:
        from piper import PiperVoice  # pip install piper-tts
    except ImportError:
        _piper["why"] = "Piper is not installed for this Python: pip install piper-tts"
        return None
    _piper["voice"] = PiperVoice.load(model)
    return name


def pc_speak(text):
    """Speak on the laptop: Piper if loaded, else espeak, else just the printed text. --voice none: print only."""
    if _piper.get("mute"):
        return
    voice, engine = _piper.get("voice"), _piper.get("engine")
    if voice is not None or engine is not None:
        import subprocess
        player = None
        try:
            if engine is not None:             # VoiceTut / Munsit: (sample_rate, int16 samples) per sentence
                chunks = ((pcm.tobytes(), sr) for sr, pcm in engine.synth(text))
            else:
                chunks = ((c.audio_int16_bytes, c.sample_rate) for c in voice.synthesize(text))
            for data, sr in chunks:            # sentence by sentence: playback starts while the rest renders
                if player is None:
                    player = subprocess.Popen(["aplay", "-q", "-r", str(sr), "-f", "S16_LE",
                                               "-c", "1", "-t", "raw", "-"], stdin=subprocess.PIPE)
                player.stdin.write(data)
            if player is not None:
                player.stdin.close()
                player.wait()
            return
        except (OSError, RuntimeError) as e:  # aplay missing, audio device busy, engine failed: fall through to espeak
            print("(voice playback failed: %s)" % e)
    if os.system("which espeak >/dev/null 2>&1") == 0:
        os.system('espeak "%s"' % text.replace('"', ""))


def speak(text, yan, echo=True):
    if echo:
        print("Q:", text)
    text = for_speech(text)
    if yan is not None:
        for name in ("sync_do_tts", "start_voice_tts"):
            fn = getattr(yan, name, None)
            if fn:
                try:
                    fn(text)
                    return
                except TypeError:
                    fn(tts=text)
                    return
    pc_speak(text)  # laptop without the SDK


def listen(yan):
    """Return recognised text from the robot's ASR. Names differ between SDK versions, so try the known ones."""
    if yan is None:
        raise RuntimeError("YanAPI is not available here. Use --text, or run this on the Yanshee / with --ip.")
    starters = [n for n in ("start_voice_asr", "start_voice_asr_offline") if hasattr(yan, n)]
    getters = [n for n in ("get_voice_asr_result", "get_voice_asr", "get_voice_asr_state") if hasattr(yan, n)]
    sync = getattr(yan, "sync_do_voice_asr", None) or getattr(yan, "sync_voice_asr", None)
    if sync:
        return extract_text(sync())
    if not starters or not getters:
        raise RuntimeError("No ASR function found in YanAPI. Run: python3 q_yanshee.py --probe  and send me the output.")
    getattr(yan, starters[0])()
    for _ in range(100):  # wait up to ~10 s
        time.sleep(0.1)
        text = extract_text(getattr(yan, getters[0])())
        if text:
            return text
    return ""


def extract_text(result):
    """YanAPI returns dicts like {'code':0,'data':{'text':'...'}}; cope with several shapes."""
    if result is None:
        return ""
    if isinstance(result, str):
        return result.strip()
    if isinstance(result, dict):
        for key in ("text", "result", "asr", "content"):
            if result.get(key):
                return str(result[key]).strip()
        for v in result.values():
            t = extract_text(v)
            if t:
                return t
    return ""


def probe(yan):
    if yan is None:
        print("YanAPI not importable on this machine.")
        return
    names = [n for n in dir(yan) if any(w in n.lower() for w in ("voice", "tts", "asr", "speech", "audio"))]
    print("Voice-related functions in YanAPI:")
    for n in names:
        print("  ", n)
    print("\nSend this list to the developer if listening/speaking does not work.")


# ---------------------------------------------------------------- laptop microphone (not used on the robot)
STT_DIR = os.path.join(HERE, "stt")
DEFAULT_STT = "vosk-model-small-en-us-0.15"
MIC_RATE = 16000
MIC_TIMEOUT = 20  # seconds of nothing before we give up this round and listen again
SPOKEN_FIXES = (  # what the recogniser tends to write -> what the keywords expect
    ("twenty fifty", "2050"), ("two thousand fifty", "2050"), ("two thousand and fifty", "2050"),
    ("twenty thirty", "2030"), ("two thousand thirty", "2030"), ("two thousand and thirty", "2030"),
    ("for cares", "four cares"), ("4 cares", "four cares"), ("for care", "four cares"))
MIC_JUNK = {"huh", "the", "a", "uh", "um", "oh", "ah", "hmm", "mm", "yeah", "but", "and", "i", "it", "to"}  # noise-only "words"
_vosk = {}


def load_mic(model_name):
    """Load the Vosk offline recogniser from ./stt/<model_name>. Returns the name, or raises RuntimeError saying why not."""
    path = os.path.join(STT_DIR, model_name)
    if not os.path.isdir(path):
        raise RuntimeError("no model folder %s (download an English model from alphacephei.com/vosk/models and unzip it in ./stt)" % path)
    try:
        import vosk  # pip install vosk
    except ImportError:
        raise RuntimeError("Vosk is not installed for this Python: pip install vosk")
    vosk.SetLogLevel(-1)
    _vosk["model"] = vosk.Model(path)
    _vosk["Recognizer"] = vosk.KaldiRecognizer
    return model_name


def mic_listen(timeout=MIC_TIMEOUT):
    """Record from the default microphone until a phrase ends; return its text, or '' if nothing was said in time."""
    import json
    import subprocess
    rec = _vosk["Recognizer"](_vosk["model"], MIC_RATE)
    cmd = ["arecord", "-q", "-f", "S16_LE", "-r", str(MIC_RATE), "-c", "1", "-t", "raw", "-"]
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)  # opened fresh so Q never hears itself
    print("Listening...")
    text, deadline = "", time.time() + timeout
    try:
        while time.time() < deadline:
            data = proc.stdout.read(4000)  # 0.125 s of audio
            if not data:
                break
            if rec.AcceptWaveform(data):  # True when Vosk hears the end of a phrase
                text = json.loads(rec.Result()).get("text", "")
                if text and text not in MIC_JUNK:
                    break
                text = ""  # a lone noise word: keep listening
    finally:
        proc.kill()
        proc.wait()
    text = " " + text + " "
    for spoken, wanted in SPOKEN_FIXES:  # "cairo twenty fifty" -> "cairo 2050", "for cares" -> "four cares"
        text = text.replace(" " + spoken + " ", " " + wanted + " ")
    return text.strip()


# ---------------------------------------------------------------- tests and main
def is_arabic(rules, fallback):
    """Is this an Arabic brain? Judged by the answers (the keywords of the English brain carry كيو/كيوب too, since norm()
    maps a Latin q/cube to the Arabic spelling)."""
    return bool(AR.search(fallback or "") or any(AR.search(r["answer"]) for r in rules))


def selftest(rules, fallback):
    arabic = is_arabic(rules, fallback)
    cases = [
        ("ازيك يا كيو", "Greeting"),
        ("انت مين", "Who is Q?"),
        ("مين اللي اسس كيوب", "Who founded Cube?"),
        ("القاهرة ٢٠٥٠ دي ايه", "What is Cairo 2050?"),
        ("احكيلي عن الاهتمامات الاربعة", "The Four Cares"),
        ("عندكم كام استوديو", "How many studios?"),
        ("مكتبكم فين", "Where are you?"),
        ("رؤيتكم ايه للمستقبل", "Vision"),
        ("المشروع ده هيتكلف كام", "Projects / prices / safety"),
        ("المبنى ده آمن", "Projects / prices / safety"),
        ("شكرا يا كيو مع السلامة", "Closing"),
        ("الجو عامل ايه النهارده", "(fallback)"),
        # paraphrases: same questions, other words (stems, one-letter slips, question words)
        ("مين اللي عمل شركة كيوب", "Who founded Cube?"),
        ("مين مؤسس كيوب؟", "Who founded Cube?"),
        ("مين صاحب الشركة دي", "Who founded Cube?"),
        ("مين اللي أنشأ كيوب", "Who founded Cube?"),
        ("الدكتور اشرف مين", "Who founded Cube?"),
        ("كيوب اتأسست امتى", "Company history"),
        ("الشركة بدأت سنة كام", "Company history"),
        ("احكيلي قصة كيوب", "Company history"),
        ("مكاتبكم فين", "Where are you?"),
        ("مقركم فين بالظبط", "Where are you?"),
        ("اجيلكم ازاي", "Where are you?"),
        ("كيوب بتشتغل في ايه", "What is Cube?"),
        ("ايه مجال الشركة", "What is Cube?"),
        ("كيوب دي شركة ايه", "What is Cube?"),
        ("اهتماماتكم ايه", "The Four Cares"),
        ("ايه قيم كيوب", "The Four Cares"),
        ("رؤية كيوب ايه", "Vision"),
        ("حلمكم ايه", "Vision"),
        ("الاستوديوهات بتاعتكم ايه", "How many studios?"),
        ("عندكم كام استديو", "How many studios?"),
        ("عندكم شغل برا مصر", "Saudi / Gulf work"),
        ("القاهرة الفين وخمسين", "What is Cairo 2050?"),
        ("انت روبوت ولا ايه", "Who is Q?"),
        ("انت ذكاء اصطناعي", "Who is Q?"),
        ("اقدر اسألك عن ايه", "Capabilities"),
        ("صباح النور", "Greeting"),
        ("اشوفك بعدين", "Closing"),
        ("التصميم بيتكلف كام", "Projects / prices / safety"),
        ("مين عملاءكم", "Clients"),
        ("الشغل ده غالي", "Projects / prices / safety"),
        # room chatter: nothing the brain should answer (addressed_enough() answers any non-fallback match)
        ("هاتلي كوباية شاي لو سمحت", "(fallback)"),
        ("انا هروح اشتري حاجة واجي", "(fallback)"),
        ("الاجتماع هيبدأ الساعة كام", "(fallback)"),
        ("ايه رأيك في الماتش امبارح", "(fallback)"),
        ("ممكن تعلي الصوت شوية", "(fallback)"),
        ("اكيد", "(fallback)"),
        ("ماشي تمام", "(fallback)"),
        ("عايز اشرب حاجة", "(fallback)"),
        ("مين اللي جه النهارده", "(fallback)"),
        ("الطريق كان زحمة اوي", "(fallback)"),
        ("روح هات الورق من فوق", "(fallback)"),
        ("الشركة دي كبيرة", "(fallback)"),
        ("المحسن ده مين", "(fallback)"),
        ("قول تاني لو سمحت", "(fallback)"),
        ("انا تعبان شوية النهارده", "(fallback)"),
    ] if arabic else [
        ("hello there", "Greeting"),
        ("who are you", "Who is Q?"),
        ("what is cairo 2050", "What is Cairo 2050?"),
        ("tell me about the four cares", "The Four Cares"),
        ("who founded the company", "Who founded Cube?"),
        ("how many studios do you have", "How many studios?"),
        ("where is your office", "Where are you?"),
        ("what is your vision", "Vision"),
        ("how much does a project cost", "Projects / prices / safety"),
        ("is this building safe", "Projects / prices / safety"),
        ("thank you goodbye", "Closing"),
        ("what is the weather", "(fallback)"),
        # paraphrases
        ("who established cube", "Who founded Cube?"),
        ("who is the owner of the company", "Who founded Cube?"),
        ("tell me about your offices", "Where are you?"),
        ("what are your values", "The Four Cares"),
        ("how many teams do you have", "How many studios?"),
        ("do you work in saudi arabia", "Saudi / Gulf work"),
        ("since when does cube exist", "Company history"),
        ("what can you help me with", "Capabilities"),
        ("what does a design cost", "Projects / prices / safety"),
        # chatter
        ("can you pass me the coffee", "(fallback)"),
        ("let us go for lunch", "(fallback)"),
        ("the meeting starts at ten", "(fallback)"),
        ("sure", "(fallback)"),
        ("that was a long drive this morning", "(fallback)"),
    ]
    bad = 0
    for q, want in cases:
        got, ans = best_answer(q, rules, fallback)
        got = got.split(" · ")[0]
        ok = got == want and (has_markers(ans) or len(ans.split()) <= MAX_WORDS)
        bad += 0 if ok else 1
        print("%-4s %-38s -> %-28s (%d words)" % ("OK" if ok else "FAIL", q, got, len(ans.split())))
    print("\n%d/%d passed" % (len(cases) - bad, len(cases)))
    return bad == 0


# "Hey Q" / "يا كيو", including what the recognisers make of it ("ياكي و", "يا كيوب", "ياكيو", "ياكويو", "ياتيو", "يا تي",
# "يا قيو"; "هي كيو", "هيكيو", "هاي كو يو" for "هاي كيو"), and a bare "كيو" that is its own word (not "كيوب"). Works on the
# raw text, before norm(). "يا" must start a word (the end of "الإمكانيات" is not "يا ت"). After "يا": one consonant (ك, ق
# or ت), up to four vowel letters (spaces between them allowed: "كو يو"), an optional ب, and then no further Arabic letter
# ("يا كابتن", "يا كمان" fail). "هي" (also the pronoun) only before a plain كيو: "ايه هي كيوب" is a question about Cube.
# Since 5 Dec 2026 (stage rehearsal, FINDINGS 10f/README "The wake word") the trigger words also include a Latin "q" on its
# own ("q", "hey q", "يا q") and the robot's generic name: "روبوت", "يا روبوت", "الروبوت", "robot", "hey robot" (ROBOT). A
# trigger word counts anywhere in the sentence (start, middle or end: "عرفنا بنفسك يا كيو"); wake_split() cuts it out.
AR_LETTER = "[\u0621-\u063a\u0641-\u064a]"          # Arabic letters only (not ، ؟ or diacritics)
GREETINGS_EN = r"(?:hey|hay|he|hi|hello|ok|okay)[ ,.!?-]*"
ROBOT = re.compile(r"\b(?:%s)?robots?\b"
                   r"|(?<!%s)(?:(?:يا|هاي|اهلا|أهلا|ya)\s*)?[وف]?(?:ال)?رو?بوت(?!%s)" % (GREETINGS_EN, AR_LETTER, AR_LETTER), re.I)
WAKE = re.compile(r"\b%s(?:q|queue|cue|kew)\b"
                  r"|(?<!%s)(?:يا|ya)\s*q\b"
                  r"|\b(?:[a-z]{0,2}q[aeiou]?|kyu|kiu|kyo|kio|qiu|ikyu)\b"
                  r"|\b(?:ya|hey|hay|hi|hello)[ ,]*cube\b"
                  r"|\byoutube\b|(?<!%s)يوتيوب(?!%s)"
                  r"|^\s*(?:u|yo|you|yu|kyou|q)[ ,.!?-]"
                  r"|^\s*(?:يو|ايو|ياو|اكيو|اكي|يكو|كو)[ ,،؟]"
                  r"|(?<!%s)يكيوب?(?!%s)"
                  r"|(?<!%s)كايو(?!%s)"
                  r"|^\s*(?:كيف[ ]?[,،؟?!.]|كيف(?:يه|ية)?\s+(?!حال|ال|كان|كنت|[تنيأ])(?=\S)|كي[ ,،])"
                  r"|%s"
                  r"|(?<!%s)(?:يا|هاي|اهلا|أهلا|ya)\s*[كقت]ا?(?:\s*[يىو]){0,4}\s*ب?(?!%s)"
                  r"|(?<!%s)(?:يا|هاي|اهلا|أهلا|ya)\s*[كقت]ه(?!%s)"
                  r"|(?<!%s)هي\s*ك(?:\s*[يىو]){1,4}(?!%s)"
                  r"|(?<!%s)كيو(?!%s)" % ((GREETINGS_EN, AR_LETTER, AR_LETTER, AR_LETTER, AR_LETTER, AR_LETTER, AR_LETTER, AR_LETTER, ROBOT.pattern) + (AR_LETTER,) * 8), re.I)
WAKE_REPLY = {"ar": "أيوه، اتفضل.", "en": "Yes?"}
VOCATIVES = (u"يا", "ya", u"ال", u"الـ")          # left over next to a cut-out trigger ("كيو يا", "يا q"): not part of the question


GREETING_WAKE = re.compile(r"^\s*(hi|hello|هاي|هي|اهلا|أهلا)", re.I)
GREETING_HEARD = {u"هي": u"هاي"}     # a recogniser's spelling of a greeting -> the one the brain's rows carry


SPEECH_DROP = re.compile(u"[*_`#\u00ab\u00bb\"()\\[\\]<>|~^\u00b7\u2022]+")
SPEECH_STOP = re.compile(u"[!?\u061f\u00a1]+")


AUDIO_TAG = re.compile(r"\[[a-z][a-z ]{1,30}\]")      # an ElevenLabs audio tag in the text to say: [excited], [laughs], [whispers]


def for_speech(text, expressive=False):
    """The text as the voice should say it: question and exclamation marks (Latin and Arabic) become full stops,
    markdown and bracket characters go, repeated punctuation and spaces collapse. The voices (VoiceTut, Munsit, the
    robot's TTS) turned '!' and '?' into odd noises; the written reply on the page keeps its punctuation.
    expressive=True (ElevenLabs v3/v4): '!' and '?' stay, they carry the delivery, and audio tags ([excited], from
    [[emotion:excited]] markers, emotion_tags()) are kept whole."""
    if expressive:
        keep = []
        t = AUDIO_TAG.sub(lambda m: (keep.append(m.group(0)), u"\u0007%d\u0007" % (len(keep) - 1))[1], text)
        t = SPEECH_DROP.sub(" ", t)
        t = re.sub(u"\u0007(\d+)\u0007", lambda m: keep[int(m.group(1))], t)
    else:
        t = SPEECH_STOP.sub(".", text)
        t = SPEECH_DROP.sub(" ", t)
    t = re.sub(u"\\.(\\s*\\.)+", "..." if expressive else ".", t)   # v4 reads "..." as a pause; the other voices stumble on it
    t = re.sub(u"[ \\t]+", " ", t)
    t = re.sub(u" +([.,\u060c])", u"\\1", t)
    return t.strip()


# ---------------------------------------------------------------- markers inside one answer: slides, pauses, gestures
# An answer cell may carry markers, so one row becomes a short talk with pictures on the TV and gestures at the right words:
#   [[slide:alex/alex_p01.mp4]] أهلاً بكم في مشروع الإسكندرية. ⏸ المشروع ده بدأ سنة 2015. [[gesture:wave both]] ⏸⏸ وأنا كيو!
# [[slide:FILE]] casts FILE (a path under tv_media/, forward slashes); [[gesture:CELL]] starts a gesture (CELL as in the
# table's gesture column: wave both, bow, raise right, head left, Victory, talk, look, none; q_gestures.parse_cell) on top
# of the row's own gesture plan; both apply to the text that follows them, up to the next marker (a "segment"). ⏸ (U+23F8,
# the written script's pause sign) is a pause of PAUSE_S inside the voice, ⏸⏸ twice that. An answer with markers can be
# cut short by a stop phrase (STOP_PHRASES) said while it runs; Q then says STOP_ACK.
SLIDE = re.compile(r"\[\[\s*slide\s*:\s*([^\]]+?)\s*\]\]", re.I)
GESTURE = re.compile(r"\[\[\s*gesture\s*:\s*([^\]]+?)\s*\]\]", re.I)
MARKER = re.compile(r"\[\[\s*(slide|gesture)\s*:\s*([^\]]+?)\s*\]\]", re.I)
SOUND = re.compile(r"\[\[\s*sound\s*:\s*([^\]]+?)\s*\]\]", re.I)   # [[sound:applause]]: sounds/applause.wav played in the voice
EMOTION = re.compile(r"\[\[\s*(?:emotion|tone)\s*:\s*([^\]]+?)\s*\]\]", re.I)   # [[emotion:excited]]: how the next words are said


def emotion_tags(text, keep):
    """[[emotion:NAME]] markers -> ElevenLabs audio tags "[NAME]" (keep=True: an expressive engine, Eleven v3/v4) or
    nothing (any other voice: the marker is silent). The page and the logs never see them (strip_markers)."""
    return EMOTION.sub((lambda m: "[%s]" % m.group(1).strip().lower()) if keep else " ", text or "")
PAUSE = u"⏸"
PAUSE_RE = re.compile(u"⏸\ufe0f?")        # ⏸, with or without the emoji variation selector
PAUSE_TAIL = re.compile(u"(?:\\s*⏸\ufe0f?)+\\s*$")   # pauses at the end of a segment's text
PAUSE_S = 0.8                                   # seconds of silence for one ⏸ (⏸⏸ = 2 * PAUSE_S, and so on)
SLIDE_GAP_S = 0.5                               # seconds between the end of a segment's voice and the next slide
END_PUNCT = u".,;:!?،؛؟"         # . , ; : ! ? ، ؛ ؟
STOP_PHRASES = (u"كفايه", u"بس كده", u"وقف", u"استوب", u"ستوب", u"خلاص", "stop", "enough")
STOP_ACK = {"ar": u"تمام.", "en": "OK."}


def is_presentation(answer):
    """True when the answer has at least one [[slide:...]] marker (the page then shows "slide n of N")."""
    return bool(SLIDE.search(answer or ""))


def has_markers(answer):
    """True when the answer holds anything that is not plain text to say in one go: a slide or gesture marker, or a ⏸.
    Such an answer is spoken segment by segment (present_local() / live_arabic_web.present()); a plain one as before."""
    answer = answer or ""
    return bool(MARKER.search(answer) or SOUND.search(answer) or EMOTION.search(answer) or PAUSE_RE.search(answer))


def split_segments(answer):
    """Answer -> [(slide or None, gesture or None, text), ...] in order: what to cast, what gesture to start, and the text
    to say, for each stretch of the answer. Rules:
      - text before the first marker is a segment with no slide and no gesture (left out when empty);
      - a slide marker always starts a new segment (two slide markers in a row: a slide with nothing said);
      - a gesture marker starts a new segment when text stands between it and the previous marker, else it joins the
        segment being built ([[slide:a]] [[gesture:wave]] text is ONE segment; of two gesture markers in a row the later
        one counts);
      - ⏸ stay in the text (pause_pieces() takes them apart), but pauses right before a marker move to the start of the
        next segment's text, so "... ⏸ [[gesture:wave both]] punchline" and "... [[gesture:wave both]] ⏸ punchline" both
        start the gesture, keep the silence, then say the punchline (pause_pieces() drops pauses after the last piece).
    A plain answer gives [(None, None, answer)]."""
    segments, pos, slide, gesture = [], 0, None, None
    answer = answer or ""
    for m in MARKER.finditer(answer):
        text = answer[pos:m.start()].strip()
        kind, value = m.group(1).lower(), m.group(2).strip()
        if text or (kind == "slide" and slide is not None):
            segments.append((slide, gesture, text))
            slide, gesture = None, None
        if kind == "slide":
            slide = value.replace("\\", "/").strip("/")
        else:
            gesture = value
        pos = m.end()
    tail = answer[pos:].strip()
    if tail or slide is not None or gesture is not None:
        segments.append((slide, gesture, tail))
    for i in range(len(segments) - 1):               # pauses before a marker belong to the text after it
        m = PAUSE_TAIL.search(segments[i][2])
        if m:
            s, g, t = segments[i]
            s2, g2, t2 = segments[i + 1]
            segments[i] = (s, g, t[:m.start()].rstrip())
            segments[i + 1] = (s2, g2, (m.group(0).strip() + " " + t2).strip())
    return [seg for seg in segments if seg[0] is not None or seg[1] is not None or seg[2]]


def split_presentation(answer):
    """split_segments() without the gestures: [(slide or None, text), ...], for callers that only cast slides."""
    return [(slide, text) for slide, _, text in split_segments(answer)]


def pause_pieces(text):
    """Segment text -> [(pauses, piece), ...]: the pieces spoken one after another and how many ⏸ stand before each
    (0 when none, so pauses * PAUSE_S of silence first; ⏸⏸ gives 2). A ⏸ at the start of the text counts (silence before
    the first piece), "" pieces are dropped and their pauses carried on, pauses after the last piece are dropped."""
    out, n = [], 0
    for i, p in enumerate(PAUSE_RE.split(text or "")):
        if i:
            n += 1
        p = p.strip()
        if p:
            out.append((n, p))
            n = 0
    return out


def sound_pieces(piece):
    """One piece of a segment's text -> [("say", text) | ("sound", name), ...] in order: the text to voice and the sound
    clips ([[sound:NAME]] markers, kept in the text by split_segments(); NAME is sounds/NAME.wav) to play between the
    words, in the voice's own stream (live_arabic_web.present(): through the same speaker, with the busy gate)."""
    out, pos = [], 0
    for m in SOUND.finditer(piece or ""):
        text = piece[pos:m.start()].strip()
        if text:
            out.append(("say", text))
        out.append(("sound", m.group(1).strip()))
        pos = m.end()
    tail = (piece or "")[pos:].strip()
    if tail:
        out.append(("say", tail))
    return out


def split_pauses(text):
    """Segment text -> the pieces spoken one after another, without the pause counts (see pause_pieces())."""
    return [p for _, p in pause_pieces(text)]


def strip_markers(answer):
    """The plain text for the page and the logs: slide and gesture markers removed, each run of ⏸ a comma (Arabic ، after
    Arabic text) unless the text before it already ends in punctuation, spaces collapsed. for_speech() then reads it
    naturally."""
    pieces = [p.strip() for p in PAUSE_RE.split(EMOTION.sub(" ", SOUND.sub(" ", MARKER.sub(" ", answer or ""))))]
    out = []
    for i, p in enumerate(pieces):
        if not p:
            continue
        if i < len(pieces) - 1 and p[-1] not in END_PUNCT and any(x.strip() for x in pieces[i + 1:]):
            p += u"،" if AR.search(p[-20:]) else ","
        out.append(p)
    t = re.sub(u"[ \\t]+", " ", " ".join(out))
    return re.sub(u" +([.,،])", u"\\1", t).strip()


def is_stop_phrase(text):
    """Does the sentence contain one of STOP_PHRASES (by stems, so "كفاية يا كيو", "خلاص كده", "stop it" count)?
    Consulted while a presentation runs and, in the live pipeline, whenever Q is speaking (its busy gate)."""
    qs = stems(text)
    for phrase in STOP_PHRASES:
        ps = stems(phrase)
        n = len(ps)
        if n and any(qs[i:i + n] == ps for i in range(len(qs) - n + 1)):
            return True
    return False


def present_local(answer, yan, tv=None, pause=PAUSE_S, gap=SLIDE_GAP_S, gestures=None, title="", cell=""):
    """The robot loop, --text and --mic: say an answer with markers segment by segment. The plain text is printed once;
    each slide goes to the TV (when the TV layer is on) just before its text, each gesture marker is printed as
    "[gesture: wave both]" and, when a gesture layer is given (q_gestures.Gestures, the robot's REST API), started right
    there in the background with the row's title and gesture cell (q_gestures.plan); each ⏸ is a pause. Blocking, as
    speak() is; when the last segment has been said the gesture layer is told to stop (arms down). With --voice none
    (silent typed test) the pauses are skipped."""
    print("Q:", strip_markers(answer))
    silent = yan is None and _piper.get("mute")
    segments = split_segments(answer)
    for i, (slide, gesture, text) in enumerate(segments):
        if i and slide and not silent:
            time.sleep(gap)
        if slide and tv is not None:
            from q_tv import parse_action
            note = tv.act(parse_action(slide))
            if note:
                print(note)
        if gesture is not None:
            print("[gesture: %s]" % gesture)
            if gestures is not None:
                rest = strip_markers(" ".join(t for _, _, t in segments[i:]))   # what is still to be said paces a talk/look
                try:
                    note = gestures.act(title, rest, cell, marker=gesture)
                except Exception as e:                            # the voice must not stop for a gesture
                    note = "gesture marker failed: %s" % e
                if note:
                    print(note)
        for pauses, part in pause_pieces(text):
            if pauses and not silent:
                time.sleep(pause * pauses)
            for kind, piece in sound_pieces(part):
                if kind == "sound":
                    print("[sound: %s]" % piece)                      # the local loop has no player for it: noted only
                else:
                    speak(piece, yan, echo=False)
    if gestures is not None:
        gestures.stop()


def addressed_enough(addressed, question, rules, fallback):
    """The wake-word gate, softened: a sentence that matches one of the brain's own rows (not the fallback) is for Q
    even without "يا كيو" in it, so a visitor who asks a real question is answered; only sentences the brain has no
    row for need the wake word (or the follow-up window). strict mode keeps the plain wake-word rule."""
    if addressed:
        return True
    title, _ = best_answer(question, rules, fallback)
    return title != "(fallback)"


def has_trigger(text):
    """Does the sentence contain a trigger word (WAKE: "يا كيو", "كيو", "q", "روبوت", "robot", ...), anywhere in it?"""
    return WAKE.search(fix_letters(text)) is not None


def content_words(text, drop_wake=True):
    """The content words of a sentence: not question words (QWORDS), not function words (STOP, by stem) and, unless
    drop_wake is False, not the trigger word either. "يا كيو في شهر ابريل" -> ["شهر", "ابريل"]; "يا كيو مكتبكم فين" ->
    ["مكتبكم"]. The live pipeline's fragment rule and repeat guard count them (live_arabic_web.on_sentence)."""
    text = fix_letters(text)
    if drop_wake:
        text = WAKE.sub(" ", text)
    return [w for w in norm(text).split() if w not in STOP and w not in QWORDS and stem(w) not in STOP_STEMS]


def wake_split(text):
    """Was Q addressed? -> (True, the rest of the sentence) or (False, text). "يا كيو" alone gives (True, "").
    A wake word that is itself a greeting ("هاي كيو", "hello Q") keeps the greeting, so Q greets back (and the
    greeting's TV action runs) instead of only saying "yes?". When what remains is only question words ("مين كيو",
    "كيو مين", "يا كيو ايه") the whole sentence is kept: Q itself is what is asked about ("Who is Q?" row). The same
    for the robot's generic name ("انت روبوت", "are you a robot": the "Who is Q?" row has those keywords, so the whole
    sentence is matched). A vocative left next to the trigger ("كيو يا", "يا q") is not part of the question."""
    text = fix_letters(text)
    m = WAKE.search(text)
    if not m:
        return False, text
    words = (text[:m.start()] + " " + text[m.end():]).strip(" ,.!?-،؟").split()
    while words and words[0].strip(" ,.!?-،؟").lower() in VOCATIVES:
        words.pop(0)
    while words and words[-1].strip(" ,.!?-،؟").lower() in VOCATIVES:
        words.pop()
    rest = " ".join(words).strip(" ,.!?-،؟")
    g = GREETING_WAKE.match(m.group(0))
    if not rest and g:
        rest = GREETING_HEARD.get(g.group(1), g.group(1))
    elif rest and (ROBOT.match(m.group(0)) or all(w in QWORDS for w in norm(rest).split())):
        rest = text.strip(" ,.!?-،؟")
    return True, rest


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--md", default=os.path.join(HERE, "Q_Brain_Brief_Yanshee.md"))
    ap.add_argument("--text", action="store_true", help="keyboard mode, no audio")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--probe", action="store_true")
    ap.add_argument("--wake", action="store_true", help="only answer after 'Hey Q'")
    ap.add_argument("--internal", action="store_true", help="also answer Part 2 (private tests only)")
    ap.add_argument("--ip", default=None, help="Yanshee IP when running from a PC")
    ap.add_argument("--voice", default=DEFAULT_VOICE,
                    help="laptop voice: name of a .onnx in ./voices (default %(default)s), 'espeak', "
                         "or an Egyptian engine: voicetut[:Speaker] (local), munsit[:Voice] (cloud), or 'none' (print only, silent)")
    ap.add_argument("--mic", action="store_true", help="listen with the laptop microphone (offline Vosk)")
    ap.add_argument("--stt", default=DEFAULT_STT, help="Vosk model folder inside ./stt (default %(default)s)")
    ap.add_argument("--tv", default="auto", help="TV for the brain's TV column: auto (default: find one on the network at start, "
                    "keep looking if none), an IP, part of the TV's name, or off")
    ap.add_argument("--tv-rescan", type=float, default=30, help="seconds between searches while no TV is found (default %(default)s)")
    ap.add_argument("--tv-media", default=None, help="folder with the TV files (default: tv_media/ next to the --md file)")
    ap.add_argument("--tv-port", type=int, default=8809, help="port this machine serves the TV files on (default %(default)s)")
    ap.add_argument("--tv-wake", default="on", choices=["on", "off"], help="wake the TV from standby when a reply first needs it (default on)")
    ap.add_argument("--tv-off-after", type=float, default=90, help="switch the TV off after this many seconds with no TV action and nothing playing, "
                    "and at exit (power key, only when the TV is on); 0 = never (default %(default)s)")
    ap.add_argument("--gesture", default="auto", help="robot for the [[gesture:...]] markers inside answers (q_gestures.py, REST port 9090): "
                    "auto (default: the robot Q speaks through, --ip or this robot itself), an IP[:port], or off")
    a = ap.parse_args()

    if not os.path.exists(a.md):
        sys.exit("Cannot find the md file: %s  (copy Q_Brain_Brief_Yanshee.md next to this script)" % a.md)
    rules, fallback = load_brain(a.md, internal=a.internal)
    arabic = is_arabic(rules, fallback)
    print("Loaded %d answers from %s%s%s" % (len(rules), os.path.basename(a.md), " (+internal)" if a.internal else "", " [Arabic]" if arabic else ""))
    if arabic and a.voice == DEFAULT_VOICE and os.path.exists(os.path.join(VOICES_DIR, "ar_JO-kareem-medium.onnx")):
        a.voice = "ar_JO-kareem-medium"

    if a.selftest:
        sys.exit(0 if selftest(rules, fallback) else 1)

    yan = None if a.text or (a.mic and not a.ip) else load_yanapi(a.ip)
    if a.probe:
        probe(load_yanapi(a.ip))
        return

    if yan is None and a.voice == "none":
        _piper["mute"] = True
        print("Laptop voice: none (replies are only printed)")
    elif yan is None:
        loaded = None if a.voice == "espeak" else load_pc_voice(a.voice)
        why = "chosen with --voice espeak" if a.voice == "espeak" else _piper.get("why", "")
        print("Laptop voice:", ("" if _piper.get("engine") else "Piper ") + loaded if loaded else "espeak (%s)" % why)
    if a.mic:
        try:
            print("Laptop microphone: Vosk", load_mic(a.stt))
        except RuntimeError as e:
            sys.exit("Cannot use --mic: %s" % e)

    tv = None
    if a.tv.lower() != "off":              # boot: look for a TV in the background; Q runs with or without one
        from q_tv import TvCaster, parse_action
        try:
            tv = TvCaster(a.tv, a.tv_media or os.path.join(os.path.dirname(os.path.abspath(a.md)), "tv_media"),
                          port=a.tv_port, rescan=a.tv_rescan, wake=a.tv_wake == "on", off_after=a.tv_off_after).start()
            print("TV layer: looking for %s on the network (in the background; a TV in standby is woken at the first video)" % ("a TV" if a.tv == "auto" else a.tv))
        except OSError as e:
            print("WARNING: TV layer off, cannot serve files on port %d: %s. Q keeps running without the TV." % (a.tv_port, e))

    gestures = None
    gesture_at = (a.ip or "127.0.0.1") if a.gesture.lower() == "auto" else a.gesture
    if yan is not None and a.gesture.lower() != "off":   # gesture markers inside answers move the robot (q_gestures.py)
        from q_gestures import Gestures
        gestures = Gestures().start(gesture_at)
        print("Gesture layer: the robot at %s moves at the [[gesture:...]] markers (--gesture off to disable)" % gesture_at)

    speak("كيو جاهز. اسألني عن كيوب للاستشارات." if arabic else "Q is online. Ask me about Cube Consultants.", yan)
    while True:
        try:
            heard = (input("You> ") if a.text else mic_listen() if a.mic else listen(yan)).strip()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if not heard:
            continue
        if not a.text:
            print("Heard:", heard)
        addressed, rest = wake_split(heard)
        if a.wake and not addressed_enough(addressed, heard, rules, fallback):
            continue                       # not addressed to Q, and nothing the brain knows
        if addressed:                      # remove "Hey Q" so it is not mistaken for a greeting
            if not rest:
                speak(WAKE_REPLY["ar" if re.search("[\u0600-\u06ff]", fallback) else "en"], yan)
                continue
            heard = rest
        title, answer = best_answer(heard, rules, fallback)
        if a.text:
            top = explain(heard, rules)[:1]
            print("[matched: %s%s]" % (title, "  score %.2f" % top[0][0] if top and title != "(fallback)" and not title.startswith("Projects") and "المشاريع" not in title else ""))
        if tv is not None and not is_presentation(answer):   # the TV starts with the voice, not after it (a presentation's
            note = tv.act(parse_action(tv_cell(title, rules)))  # slides are its TV actions: the TV column is not used)
            if note:
                print(note)
        if has_markers(answer):            # slides, pauses or gestures inside the answer: segment by segment
            present_local(answer, yan, tv, gestures=gestures, title=title, cell=gesture_cell(title, rules))
        else:
            speak(answer, yan)


if __name__ == "__main__":
    main()
