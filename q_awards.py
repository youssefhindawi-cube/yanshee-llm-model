# -*- coding: utf-8 -*-
"""The awards ceremony (712 | The Cube Forum): Q calls the 52 recipients one by one, the TV shows each one's clip.

Data: tv_media/awards/awards.json (scripts/build_awards_media.py): {"version": 2, "tiers": [{"id", "en", "ar", "card"}, ...
the prize tiers in ceremony order: certificate, medal, trophy, big_trophy, stage], "awards": [{"id", "en", "ar", "category",
"card"}, ...], "recipients": [{"order", "sheet_no", "tier", "tier_en", "tier_ar", "award", "studio", "name_en", "name_ar",
"prize_en", "prize_ar", "note_en", "note_ar", "photo", "clip", "tbd"}, ... in call order: tier by tier, award by award
inside a tier]}, plus awards/intro.mp4 and awards/outro.mp4. A recipient clip is 30 s: 0-2.5 s a suspense title card with a
drum roll, at REVEAL_S the photo is revealed with applause from the TV. A version-1 file (no tiers) still works: no tier cards.

This module is the state machine (off -> armed -> running -> done) and the line composer; asr/live_arabic_web.py hooks it in
(hub.awards): a heard sentence goes through Ceremony.on_sentence() before the usual gates, the arrow keys and the page's
buttons through Ceremony.command(), the Esc key through on_panic(), and every line Q says is an ordinary answer with
markers ([[slide:...]], ⏸, [[gesture:...]]) handed to say_reply(), so present() does the casting, the speaking and the
gestures exactly as for a brain row. Nothing here talks to the TV or the robot directly. Python 3.8, stdlib + q_yanshee.

  Start:    a trigger phrase (TRIGGERS: "يلا نكرم الفريق", "نبدأ التكريم", ..., "start the awards"; never a question or a
            NOT_TRIGGER sentence; strict wake mode: with the wake word or inside the attention window), or → / "Next"
            while armed, or automatically: after the "712 Q17" answer the ceremony is ARMED (Q says nothing; the page says
            so). While armed a heard next-word / go-word / jump starts it ONLY with the wake word ("يا كيو التالي",
            "يا كيو يلا"), in every wake mode (not the attention window: lenient mode opens it after every answer): the
            MC's "يلا" to the hall does not.
  Next:     while running, a sentence that is only a next-word (NEXT_WORDS: التالي, اللي بعده, يلا التالي, next, ...; "يا كيو"
            before it is fine; the bare "يلا" / "كمل" are not next-words), the → key, the page button. Previous: PREV_WORDS,
            ←. Jumps: an award's name, a tier's name (TIER_WORDS: "الشهادات", "الميداليات", "الدروع", "الكؤوس": its first
            recipient), "رقم N" / "number N". A next heard while a call is spoken is queued (one) and runs when the voice ends.
  Stop:     the usual stop phrases / Esc end the current call (the pipeline's own stop); Esc twice within DOUBLE_ESC_S
            (while running) or an END_PHRASE ("اقفل التكريم"; not as a question) leaves the ceremony: outro clip, "مبروك
            لكل الفريق!" (after the panic cooldown when Esc ended it). From "done", → / Next / start resume at the first
            recipient not yet called (the last again when all were); "off" resets.
  Timing:   the name is said REVEAL_PAUSES * PAUSE_S after the award and studio words; the gap between the cast and the
            name's audio is measured from the hub's events and logged ("awards: call 3 ... name 2.4 s after the cast") so
            REVEAL_PAUSES can be tuned at rehearsal.
"""
import io
import json
import os
import sys
import threading
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import q_yanshee as q  # noqa: E402

DEFAULT_PATH = os.path.join("tv_media", "awards", "awards.json")
INTRO, OUTRO = "awards/intro.mp4", "awards/outro.mp4"
REVEAL_S = 2.5          # the photo is revealed this long after the clip starts (scripts/build_awards_media.py)
REVEAL_PAUSES = 1       # ⏸ between the award/prize/studio words and the name: tune at rehearsal with the "name ... after the cast" log line
ARM_ROW = "712 Q17"     # the ceremony arms itself when this row's answer has been spoken (--awards-auto-arm)
DOUBLE_ESC_S = 3.0      # Esc twice within this leaves the ceremony
CLAP = "clap"           # the gesture after the name (both arms, q_gestures.CLAP_*); "wave both" when the layer refuses it (an older q_gestures.py)
APPLAUSE = "applause"   # the sound after the name: [[sound:applause]] = sounds/applause.wav through Q's own speaker (with the clap)
CLAP_FALLBACK = "wave both"

TRIGGERS = (u"يلا نكرم الفريق", u"نكرم الفريق", u"نبدأ التكريم", u"نبدأ توزيع الجوائز", u"يلا نوزع الجوائز", u"نوزع الجوائز",
            u"نعلن الجوائز", u"يلا نعلن الأسماء", u"نعلن الأسماء", u"ابدأ التكريم", u"ابدأ الجوائز", u"ابدأ توزيع الجوائز",
            u"مراسم التكريم", u"يلا نبدأ الجوائز", "let's announce", "start the awards", "start the ceremony",
            "announce the awards", "announce the winners",
            # 7 Dec 2026: "ماشي يلا بينا نوزع الجايز" was dropped (Cohere wrote الجوايز as الجايز: AWARD_WORD below); more of the
            # MC's ways of saying it, all with two content words so that the hall's bare "يلا" never starts anything
            u"نبدأ التوزيع", u"ابدأ التوزيع", u"نبدأ تكريم الفريق", u"تكريم الفريق", u"نكرم الزملاء",
            u"نكرم الناس", u"نعلن الفايزين", u"نعلن اسماء الفايزين", u"نسلم الجوائز", u"ندي الجوائز", u"تسليم الجوائز",
            u"يلا توزيع الجوائز", u"توزيع الجوائز يلا", u"نوزع التكريم", u"نوزع الجوائز بقى", u"نوزع الشهادات",
            u"نبدأ الشهادات", u"نعلن النتايج", "let's start the awards", "let's give the awards", "start the prizes", "give out the awards")
# The recogniser's spellings of الجوائز / الجوايز (stem جوايز) and التكريم, folded before the phrases are looked for
AWARD_WORD = {u"جايز": u"جوايز", u"جوايظ": u"جوايز", u"جوائظ": u"جوايز", u"جواز": u"جوايز", u"جوازات": u"جوايز", u"تكريمات": u"تكريم"}
NOT_TRIGGER = (u"قبل", "before", u"مش", u"لسه", "not", u"بعد ما", "after")   # "قبل ما نبدأ توزيع الجوائز" is a question (712 Q16), not the start
QUESTION_STEMS = frozenset([q.stem(w) for w in q.QWORDS] + [u"هل", u"ولا"])   # "هل نبدأ التكريم؟", "خلصنا التكريم ولا لسه؟": questions, not commands
QUESTION_MARKS = (u"؟", "?")
# a sentence that is only one of these is "next" while the ceremony runs; the bare "يلا" / "كمل" are not here: the MC says them
# to the hall all evening (keep them in two-word forms only)
NEXT_WORDS = (u"التالي", u"اللي بعده", u"بعده", u"بعدين", u"يلا كمل", u"كمل التالي", u"كملي التالي", u"التاني", u"اللي بعد كده", u"يلا التالي",
              u"التالي يلا", u"اللي بعديه", u"الجاي", u"اللي بعدها", "next", "go on", "next one", "the next one", "continue")
GO_WORDS = (u"يلا", u"كمل", u"كملي", u"ابدأ", u"ابدا", "go", "start", "begin")   # with the wake word, while armed: "يا كيو يلا" starts it
PREV_WORDS = (u"السابق", u"اللي قبله", u"ارجع", u"رجع", u"قبله", u"اللي قبل", u"ارجع واحد", "back", "previous", "go back", "the previous one")
END_PHRASES = (u"اقفل التكريم", u"خلص التكريم", u"خلصنا التكريم", u"انهي التكريم", u"اقفل الجوائز", u"خلص الجوائز", u"كفاية تكريم",
               "end the awards", "end the ceremony", "close the ceremony", "close the awards")
NUMBER_WORDS = (u"رقم", u"نمره", u"نمرة", "number", "no")
# a sentence that is only one of these jumps to the first recipient of that prize tier (goto_tier)
TIER_WORDS = {"certificate": (u"الشهادات", u"شهادات التقدير", u"شهادات", "certificates", "the certificates"),
              "medal": (u"الميداليات", u"ميداليات", "medals", "the medals"),
              "trophy": (u"الدروع", u"دروع", "trophies", "the trophies"),
              "big_trophy": (u"الكؤوس", u"كؤوس", "big trophies", "the big trophies", "the cups"),
              "stage": (u"جوائز المسرح", u"اللي هيتعلن على المسرح", "announced on stage", "the stage awards")}

STUDIO_AR = {"cds": u"استوديو التصميم", "cts": u"الاستوديو التقني", "opet": u"أوبت", "management": u"الإدارة", "finance": u"قسم المالية",
             "site": u"فريق الموقع", "admin": u"الشؤون الإدارية", "it": u"تكنولوجيا المعلومات",
             "all departments": u"على مستوى الشركة كلها", "all": u"على مستوى الشركة كلها", "company": u"على مستوى الشركة كلها"}
CATEGORY_AR = {"individual": u"للأفراد", "managers": u"للمديرين", "best department achievement": u"لأفضل إنجاز قسم",
               "best department film": u"لأفضل فيلم قسم"}
OPENING = u"ودلوقتي نبدأ تكريم فريق كيوب. [[gesture:wave both]] يلا نبدأ!"
CLOSING = u"مبروك لكل الفريق! [[gesture:wave both]] شكراً لكم."
TBD_LINE = u"والفائز يُعلن على المسرح!"
HEADER_FIRST, HEADER_NEXT = u"الجائزة الأولى: %s، %s.", u"والجائزة التالية: %s، %s."
# the line on a tier's card when the tier changes (the tier's id; the JSON's tier_ar otherwise), first tier / a later one
TIER_SAY = {"certificate": u"شهادات التقدير", "medal": u"الميداليات", "trophy": u"الدروع", "big_trophy": u"الكؤوس",
            "stage": u"الجوائز اللي هتتعلن على المسرح"}
TIER_FIRST, TIER_NEXT = u"نبدأ ب%s.", u"وننتقل دلوقتي إلى %s."

STATES = ("off", "armed", "running", "done")


# ---------------------------------------------------------------- the data
def default_path(media_dir=None):
    """awards/awards.json under the brain's TV media (media_dir = the tv_media folder; the project's tv_media/ when None);
    None when it does not exist (awards mode disabled)."""
    p = os.path.join(media_dir, "awards", "awards.json") if media_dir else os.path.join(HERE, DEFAULT_PATH)
    return p if os.path.isfile(p) else None


def load(path):
    """awards.json -> {"awards": [...], "by_id": {id: award}, "tiers": [...], "by_tier": {id: tier}, "recipients": [... sorted
    by order], "path": path}. ValueError on anything the composer cannot work with."""
    with io.open(path, encoding="utf-8") as f:
        data = json.load(f)
    awards = list(data.get("awards") or [])
    tiers = list(data.get("tiers") or [])
    recipients = sorted((data.get("recipients") or []), key=lambda r: int(r.get("order", 0)))
    if not awards or not recipients:
        raise ValueError("%s: no awards or no recipients" % path)
    by_id = dict((a["id"], a) for a in awards)
    by_tier = dict((t["id"], t) for t in tiers)
    for r in recipients:
        if r.get("award") not in by_id:
            raise ValueError("%s: recipient %s has an unknown award %r" % (path, r.get("order"), r.get("award")))
        if r.get("tier") and r["tier"] not in by_tier:
            raise ValueError("%s: recipient %s has an unknown tier %r" % (path, r.get("order"), r.get("tier")))
        r["tbd"] = bool(r.get("tbd"))
    return {"awards": awards, "by_id": by_id, "tiers": tiers, "by_tier": by_tier, "recipients": recipients, "path": path,
            "version": data.get("version", 1)}


# ---------------------------------------------------------------- what is heard
def _fold(stems_):
    """The stems with the recogniser's spellings of the award words folded (AWARD_WORD): "نوزع الجايز" == "نوزع الجوايز". For the
    start cue only: "جايز" is also the stem of the singular "جائزة" of the tier names, which goto_tier matches as said."""
    return [AWARD_WORD.get(w, w) for w in stems_]


def _contains(text_stems, phrase):
    ps = q.stems(phrase)
    n = len(ps)
    return bool(n) and any(text_stems[i:i + n] == ps for i in range(len(text_stems) - n + 1))


def _strip_wake(text):
    """The sentence without "يا كيو" (q_yanshee.wake_split); also whether it had the wake word."""
    addressed, rest = q.wake_split(text or "")
    return addressed, (rest if rest.strip() else "")


def is_question(text):
    """A question mark, a question word (q_yanshee.QWORDS: مين, ايه, امتى, ...), "هل" or "ولا" in it: "هل نبدأ التكريم؟",
    "نكرم الفريق إمتى؟", "خلصنا التكريم ولا لسه" are questions, never a command."""
    _, rest = _strip_wake(text)
    if any(m in (text or "") for m in QUESTION_MARKS):
        return True
    return any(s in QUESTION_STEMS for s in q.stems(rest))


def _command_guard(text):
    """False when the sentence is a question (is_question) or has one of NOT_TRIGGER in it; the stems otherwise."""
    _, rest = _strip_wake(text)
    st = q.stems(rest)
    if is_question(text) or any(_contains(st, w) for w in NOT_TRIGGER):
        return None
    return st


def is_trigger(text):
    """Does the sentence start the ceremony? One of TRIGGERS, whole and in order (by stems, so "يلا نبدأ التكريم بقى"
    counts), with at least 2 content words in the sentence, none of NOT_TRIGGER in it and not a question: "الجوائز على
    الطاولة", "عايز حاجة قبل ما نبدأ توزيع الجوائز" (712 Q16) and "هل نبدأ التكريم؟" do not start it."""
    _, rest = _strip_wake(text)
    if len(q.content_words(rest)) < 2:
        return False
    st = _command_guard(text)
    return st is not None and any(_contains(_fold(st), t) for t in TRIGGERS)


def _only(text, phrases):
    """Is the sentence (without the wake word and vocatives) exactly one of the phrases, by stems? One function word around it
    ("طيب التالي", "التالي بقى") is allowed when the phrase has a content word of its own; a sentence is not."""
    _, rest = _strip_wake(text)
    st = q.stems(rest)
    core = [s for s in st if s not in q.STOP_STEMS]
    for p in phrases:
        ps = q.stems(p)
        pc = [s for s in ps if s not in q.STOP_STEMS]
        if st and (st == ps or (pc and core == pc and len(st) - len(ps) <= 1 and all(x in st for x in ps))):
            return True
    return False


def is_next(text):
    return _only(text, NEXT_WORDS)


def is_prev(text):
    return _only(text, PREV_WORDS)


def is_go(text):
    """Only a go-word (GO_WORDS: "يلا", "كمل", "start"): with the wake word it starts the armed ceremony."""
    return _only(text, GO_WORDS)


def is_end(text):
    """One of END_PHRASES in it, unless it is a question or has one of NOT_TRIGGER: "خلصنا التكريم ولا لسه؟" and
    "خلص التكريم؟" do not end it."""
    st = _command_guard(text)
    return st is not None and any(_contains(st, p) for p in END_PHRASES)


def wanted_number(text):
    """"رقم خمسة" / "number 12" -> 5 / 12 (q_yanshee.norm spells numbers as digits); None otherwise."""
    _, rest = _strip_wake(text)
    words = q.norm(rest).split()
    for i, w in enumerate(words[:-1]):
        if w in NUMBER_WORDS and words[i + 1].isdigit():
            return int(words[i + 1])
    return None


def wanted_award(text, data):
    """The award whose Arabic or English name is said (whole, in order), with at most one other content word around it
    ("يا كيو جائزة الإبداع", "the spark award"); None otherwise."""
    _, rest = _strip_wake(text)
    st = q.stems(rest)
    n_words = len(q.content_words(rest))
    for a in data["awards"]:
        for name in (a.get("ar"), a.get("en")):
            if name and _contains(st, name) and n_words <= len(q.content_words(name)) + 1 and len(st) <= len(q.stems(name)) + 2:
                return a
    return None


def wanted_tier(text, data):
    """The prize tier whose name is said alone ("الدروع", "يا كيو الميداليات", "the certificates"; TIER_WORDS, and the
    JSON's own en / ar); None otherwise, and always None for a file without tiers."""
    for t in data.get("tiers") or []:
        words = tuple(TIER_WORDS.get(t["id"], ())) + tuple(x for x in (t.get("ar"), t.get("en")) if x)
        if _only(text, words):
            return t
    return None


# ---------------------------------------------------------------- the lines
def studio_phrase(studio):
    s = (studio or "").strip()
    return STUDIO_AR.get(s.lower(), s)


def category_ar(category):
    c = (category or "").strip()
    return CATEGORY_AR.get(c.lower(), c)


def clap_cell():
    """The gesture marker for the name: CLAP when the gesture layer knows it, else CLAP_FALLBACK (never a refused marker,
    which would be logged and skipped)."""
    try:
        import q_gestures
        chosen = q_gestures.parse_cell(CLAP)
        if chosen is None or chosen.get("refused"):
            return CLAP_FALLBACK
    except Exception:
        return CLAP_FALLBACK
    return CLAP


def header(award, first=False):
    return (HEADER_FIRST if first else HEADER_NEXT) % (award.get("ar") or award.get("en") or award["id"], category_ar(award.get("category")))


def tier_header(tier, first=False):
    """The line said on the tier's card: "نبدأ بشهادات التقدير." for the first tier, "وننتقل دلوقتي إلى الدروع." later."""
    name = TIER_SAY.get(tier["id"]) or tier.get("ar") or tier.get("en") or tier["id"]
    return (TIER_FIRST if first else TIER_NEXT) % name


def compose(r, data, prev_award=None, first=False, pauses=REVEAL_PAUSES, prev_tier=None):
    """The answer (with markers) for recipient r: when the prize tier differs from prev_tier (a tier id, None at the start;
    only with a file that has tiers) a line on the tier's card first; when the award differs from prev_award (an award id)
    a header on the award's card; then the clip, the award, prize and studio words, REVEAL_PAUSES of silence, the name (and its
    note), then the clap with the applause ([[gesture:clap]] [[sound:applause]]: both arms, the clip from Q's speaker). A tbd row (the winner is announced on stage) shows its suspense clip (awards/51_tbd_*.mp4;
    after the card when the award changed) and says so; without a clip the card stays."""
    award = data["by_id"][r["award"]]
    award_ar = award.get("ar") or award.get("en") or award["id"]
    prize_ar = (r.get("prize_ar") or "").strip()
    award_prize = u"%s، %s" % (award_ar, prize_ar) if prize_ar else award_ar
    card = award.get("card")
    parts = []
    tier = data.get("by_tier", {}).get(r.get("tier") or "")
    if tier is not None and prev_tier != tier["id"]:
        parts.append(((u"[[slide:%s]] " % tier["card"]) if tier.get("card") else "") + tier_header(tier, first))
    changed = prev_award != award["id"]
    if changed:
        parts.append(((u"[[slide:%s]] " % card) if card else "") + header(award, first))
    if r.get("tbd"):
        clip = (r.get("clip") or "").strip()
        if clip:
            slide = u"[[slide:%s]] " % clip
        else:
            slide = (u"[[slide:%s]] " % card) if card and not changed else (u"⏸ " if changed else "")
        parts.append(u"%s%s… %s %s" % (slide, award_prize, q.PAUSE * pauses, TBD_LINE))
    else:
        line = u"[[slide:%s]] %s، من %s: %s %s!" % (r.get("clip") or "", award_prize, studio_phrase(r.get("studio")),
                                                    q.PAUSE * pauses, (r.get("name_ar") or r.get("name_en") or "").strip())
        note = (r.get("note_ar") or "").strip()
        if note:
            line += u" %s %s" % (q.PAUSE, note)
        line += u" [[gesture:%s]] [[sound:%s]]" % (clap_cell(), APPLAUSE)    # after the name (and its note): the clap with the applause
        parts.append(line)
    return " ".join(parts)


def opening(first_order=1):
    return u"[[slide:%s]] %s" % (INTRO, OPENING)


def closing():
    return u"[[slide:%s]] %s" % (OUTRO, CLOSING)


# ---------------------------------------------------------------- the state machine
class Ceremony(object):
    """hub: the live hub (publish, presentation, n_reply, subscribe); say(title, answer): live_arabic_web.say_reply bound
    to the brain and the voice; voice_ends(): when Q's voice will have ended (time.monotonic; live_arabic_web.voice_ends);
    wake_mode: "off" | "lenient" | "strict" (strict: a trigger phrase needs the wake word or the attention window);
    log(line): the console; logfile: the --log file or None. start_at: the order to resume from (--awards-start)."""

    def __init__(self, data, hub, say, voice_ends=None, wake_mode="lenient", log=print, logfile=None, auto_arm=True, start_at=None):
        self.data, self.hub, self.say, self.log, self.logfile = data, hub, say, log, logfile
        self.voice_ends = voice_ends or (lambda: float("-inf"))
        self.wake_mode, self.auto_arm = wake_mode, auto_arm
        self.recipients = data["recipients"]
        self.state, self.index, self.last_award, self.last_tier, self.first_call = "off", -1, None, None, True
        self.rid, self.item, self.pending, self.arm_after = None, None, None, None
        self.deferred = None                 # (title, answer, order) to say once the panic cooldown has passed (hub.panic_until)
        self.panics = []                     # times of the accepted Esc presses while running (DOUBLE_ESC_S)
        self.calls = {}                      # rid -> {"order", "cast", "clap", "name"} for the timing log
        self.lock = threading.RLock()
        self.closed = threading.Event()
        self.queue = None
        if start_at is not None:
            pos = self.position(start_at)
            if pos is None:
                raise ValueError("--awards-start %r: no recipient with that order (1..%d)" % (start_at, self.recipients[-1]["order"]))
            self.index = pos - 1
            self.first_call = pos == 0
        self.thread = threading.Thread(target=self._watch, name="awards", daemon=True)
        self.thread.start()
        if start_at is not None:
            self.arm("--awards-start %s" % start_at)

    # ------------------------------------------------------------ bookkeeping
    def close(self):
        self.closed.set()

    def position(self, order):
        for i, r in enumerate(self.recipients):
            if int(r.get("order", 0)) == int(order):
                return i
        return None

    def current(self):
        return self.recipients[self.index] if 0 <= self.index < len(self.recipients) else None

    def snapshot(self):
        """What the page shows: {"type": "awards", "state", "index" (order, 0 before the first), "name", "award", "tier"
        (tier_ar, "" without tiers), "total", "pending"}."""
        r = self.current()
        award = self.data["by_id"][r["award"]] if r else None
        return {"type": "awards", "state": self.state, "index": int(r["order"]) if r else 0, "total": len(self.recipients),
                "name": (r.get("name_ar") or r.get("name_en") or "") if r else "", "award": (award.get("ar") or "") if award else "",
                "tier": (r.get("tier_ar") or "") if r else "", "tbd": bool(r and r.get("tbd")), "pending": self.pending}

    def listing(self):
        """For the page's list: the recipients in order, with the award's Arabic name, the studio and the tier (tier_ar)."""
        return [{"order": int(r["order"]), "name": r.get("name_ar") or r.get("name_en") or "", "award": self.data["by_id"][r["award"]].get("ar") or "",
                 "studio": r.get("studio") or "", "tier": r.get("tier_ar") or "", "tbd": bool(r.get("tbd"))} for r in self.recipients]

    def publish(self):
        self.hub.publish(self.snapshot())

    def note(self, line):
        self.log("    awards: " + line)
        if self.logfile is not None:
            try:
                self.logfile.write("    awards: %s\n" % line)
                self.logfile.flush()
            except Exception:
                pass

    def speaking(self):
        """Is a line of the ceremony (or anything else) being spoken now, or waiting for the panic cooldown to end?"""
        if self.deferred is not None:
            return True
        pres = getattr(self.hub, "presentation", None)
        if pres is not None and not pres["stop"].is_set():
            return True
        return time.monotonic() < self.voice_ends()

    def cooling_down(self):
        """The panic cooldown (hub.panic_until, set by live_arabic_web.panic_stop): the voice is muted and what is heard is
        ignored until then, so a line said now would be lost."""
        return time.time() < getattr(self.hub, "panic_until", 0.0)

    def _say(self, title, answer, order=None):
        """Hand a line to say_reply() and remember its reply id and presentation item (set synchronously by say_reply).
        During the panic cooldown the line is kept (one; a later one replaces it) and said by _tick() when the cooldown
        has passed, instead of being cast with the voice muted."""
        if self.cooling_down():
            self.deferred = (title, answer, order)
            self.note("%s waits %.1f s for the panic cooldown" % (title, getattr(self.hub, "panic_until", 0.0) - time.time()))
            return None
        self.say(title, answer)
        self.rid = getattr(self.hub, "n_reply", None)
        self.item = getattr(self.hub, "presentation", None)
        if order is not None and self.rid is not None:
            self.calls[self.rid] = {"order": order, "cast": None, "clap": None, "name": None, "t": time.time()}
            if len(self.calls) > 8:
                del self.calls[min(self.calls)]
        return self.rid

    # ------------------------------------------------------------ transitions
    def arm(self, source="auto"):
        with self.lock:
            if self.state == "running":
                return False
            self.state, self.pending = "armed", None
            self.note(u"armed (%s): say يا كيو التالي / a trigger phrase, or press → / Next, to start%s" % (
                source, "" if self.index < 0 else " at %s" % self.recipients[self.index + 1]["order"] if self.index + 1 < len(self.recipients) else ""))
            self.publish()
            return True

    def start(self, source="voice"):
        """Cast the intro and say the opening line (from the beginning); when resuming (--awards-start N, or armed after a
        break) go straight to the next call. From "done" (an accidental Esc twice, or the outro already cast) it resumes at
        the first recipient not yet called, or calls the last one again when all were: never the intro again (reset() first
        for that)."""
        with self.lock:
            if self.state == "running":
                return False
            resume = self.state == "done" and self.index >= 0
            self.state, self.pending, self.panics = "running", None, []
            if resume:
                pos = self.index + 1 if self.index + 1 < len(self.recipients) else self.index
                self.note("resumed (%s) after the end: %s%s" % (source, self.recipients[pos]["order"], " again (all were called)" if pos == self.index else ""))
                return self._call(pos, source)
            if self.index < 0:
                self.note("started (%s): intro, then the first call on the next command" % source)
                self._say("Awards · opening", opening())
                self.publish()
                return True
            self.note("resumed (%s) at %s" % (source, self.recipients[self.index + 1]["order"] if self.index + 1 < len(self.recipients) else "the end"))
            return self._call(self.index + 1, source)

    def next(self, source="voice"):
        with self.lock:
            if self.state in ("armed", "done"):                  # armed: the intro (or the resume); done: resume after an accidental end
                return self.start(source)
            if self.state != "running":
                self.note("next (%s) ignored: the ceremony is %s" % (source, self.state))
                return False
            if self.speaking():
                return self._queue("next", source)
            if self.index + 1 >= len(self.recipients):
                return self.end(source)
            return self._call(self.index + 1, source)

    def prev(self, source="voice"):
        with self.lock:
            if self.state != "running":
                self.note("previous (%s) ignored: the ceremony is %s" % (source, self.state))
                return False
            if self.speaking():
                return self._queue("prev", source)
            return self._call(max(0, self.index - 1), source)

    def goto(self, order, source="voice"):
        with self.lock:
            pos = self.position(order)
            if pos is None:
                self.note("goto %s (%s) ignored: no such recipient" % (order, source))
                return False
            if self.state == "armed":
                self.state, self.pending, self.panics = "running", None, []
                self.note("started (%s) at %s" % (source, order))
            elif self.state != "running":
                self.note("goto %s (%s) ignored: the ceremony is %s" % (order, source, self.state))
                return False
            if self.speaking():
                return self._queue(("goto", pos), source)
            return self._call(pos, source)

    def goto_award(self, award, source="voice"):
        """The first recipient of that award in the call order (tier by tier: the Lighthouse award's first is in the
        certificates tier)."""
        for r in self.recipients:
            if r["award"] == award["id"]:
                return self.goto(r["order"], source)
        return False

    def goto_tier(self, tier, source="voice"):
        """The first recipient of that prize tier."""
        for r in self.recipients:
            if r.get("tier") == tier["id"]:
                return self.goto(r["order"], source)
        return False

    def end(self, source="voice"):
        """Leave the ceremony: the current call is cut, the outro is cast and Q congratulates the team."""
        with self.lock:
            if self.state not in ("running", "armed"):
                return False
            self._cut()
            self.state, self.pending = "done", None
            self.note("ended (%s) after %s" % (source, self.current()["order"] if self.current() else "no call"))
            self._say("Awards · outro", closing())
            self.publish()
            return True

    def reset(self, source="voice"):
        with self.lock:
            self._cut()
            self.state, self.index, self.last_award, self.last_tier, self.first_call, self.pending, self.deferred = "off", -1, None, None, True, None, None
            self.note("off (%s)" % source)
            self.publish()
            return True

    def _cut(self):
        """End the line being spoken now (the pipeline's stop event; present() stops between chunks, no acknowledgement)."""
        pres = getattr(self.hub, "presentation", None)
        if pres is not None and pres is self.item and not pres["stop"].is_set():
            pres["stop"].set()
            gestures = getattr(self.hub, "gestures", None)
            if gestures is not None:
                try:
                    gestures.stop()
                except Exception:
                    pass

    def _queue(self, cmd, source):
        if self.pending is not None:
            self.note("%s (%s) ignored: %s is already queued" % (cmd if isinstance(cmd, str) else "goto", source, self.pending if isinstance(self.pending, str) else "goto"))
            return False
        self.pending = cmd
        self.note("%s (%s) queued until the voice ends" % (cmd if isinstance(cmd, str) else "goto %s" % self.recipients[cmd[1]]["order"], source))
        self.publish()
        return True

    def _call(self, pos, source):
        r = self.recipients[pos]
        answer = compose(r, self.data, prev_award=self.last_award, first=self.first_call, prev_tier=self.last_tier)
        self.index, self.last_award, self.last_tier, self.first_call = pos, r["award"], r.get("tier"), False
        award = self.data["by_id"][r["award"]]
        title = u"Awards · %s · %s" % (r["order"], r.get("name_ar") or r.get("name_en") or "tbd")
        self.note(u"call %s/%s (%s): %s — %s%s" % (r["order"], len(self.recipients), source, award.get("ar") or award["id"],
                                                    r.get("name_ar") or r.get("name_en") or "", " (tbd)" if r.get("tbd") else ""))
        self._say(title, answer, order=r["order"])
        self.publish()
        return True

    # ------------------------------------------------------------ what the pipeline feeds in
    def note_reply(self, title, rid):
        """say_reply() told us a reply starts (hook): the ARM_ROW's answer arms the ceremony once it has been spoken."""
        if self.auto_arm and ARM_ROW in (title or "") and self.state in ("off", "done"):
            self.arm_after = rid
            self.note("%s is being answered: the ceremony arms itself when the voice ends" % ARM_ROW)

    def on_panic(self, source="panic key"):
        """An accepted panic (live_arabic_web.panic_stop returned True): the current call is already cut and its queued
        next is dropped; a second one within DOUBLE_ESC_S leaves the ceremony (the outro is said once the cooldown has
        passed, _say). Only while running: Esc while armed or done is the pipeline's stop and nothing of ours."""
        with self.lock:
            self.pending = None
            if self.state != "running":
                return False
            now = time.time()
            self.panics = [t for t in self.panics if now - t < DOUBLE_ESC_S] + [now]
            if len(self.panics) >= 2:
                self.panics = []
                self.end("Esc twice: %s" % source)
                return True
            self.note("call cut (%s); Esc again within %.0f s leaves the ceremony" % (source, DOUBLE_ESC_S))
            self.publish()
            return False

    def command(self, cmd, n=None, source="page"):
        """The page's buttons, POST /awards and the arrow keys: next | prev | start | end | goto (n = order) | arm | off.
        Returns the snapshot (with "ok")."""
        cmd = (cmd or "").lower()
        if cmd == "next":
            ok = self.next(source)
        elif cmd in ("prev", "previous"):
            ok = self.prev(source)
        elif cmd == "start":
            ok = self.start(source) if self.state != "running" else False
        elif cmd == "end":
            ok = self.end(source)
        elif cmd == "goto":
            ok = self.goto(n, source) if n is not None else False
        elif cmd == "arm":
            ok = self.arm(source)
        elif cmd in ("off", "reset"):
            ok = self.reset(source)
        else:
            ok = False
        snap = self.snapshot()
        snap["ok"] = bool(ok)
        return snap

    def on_sentence(self, text, ev, attention=None):
        """A recognised sentence, before the pipeline's gates (hook at the top of live_arabic_web.on_sentence). Returns
        True when the ceremony took it (the "final" event is published here, with the reason), False to let it go on to
        the usual gates (stop phrases while a call is spoken, questions for the brain, chatter)."""
        if self.state in ("running", "armed"):
            awake, _ = _strip_wake(text)         # the wake word itself; not the attention window, which lenient mode opens after every answer (712 Q17's)
            armed = self.state == "armed"
            what = None
            if is_end(text):
                what = ("end", lambda: self.end("voice: %s" % text))
            elif is_go(text) and not awake:
                # the MC's bare "يلا" / "كمل" to the hall: not ours and not the brain's (no fallback answer to it); Q stays silent
                return self._took(text, ev, u"the hall's %s, not for Q (يا كيو %s is)" % (text.strip(), text.strip()), ignored=True)
            elif is_next(text) or (awake and is_go(text)):            # "يا كيو يلا": start while armed, next while running
                what = ("next", lambda: self.next("voice: %s" % text))
            elif is_prev(text):
                what = ("previous", lambda: self.prev("voice: %s" % text))
            else:
                n = wanted_number(text)
                award = None if n is not None else wanted_award(text, self.data)
                tier = None if n is not None or award is not None else wanted_tier(text, self.data)
                if n is not None and self.position(n) is not None:
                    what = ("goto %s" % n, lambda: self.goto(n, "voice: %s" % text))
                elif award is not None:
                    what = ("award %s" % award["id"], lambda: self.goto_award(award, "voice: %s" % text))
                elif tier is not None:
                    what = ("tier %s" % tier["id"], lambda: self.goto_tier(tier, "voice: %s" % text))
            if what is not None and armed and what[0] != "end" and not awake:
                # the MC's "التالي" / "رقم خمسة" to the hall must not start the ceremony: only with the wake word, or → / Next;
                # taken (Q stays silent) so the brain does not answer it either
                return self._took(text, ev, u"armed: %s needs the wake word (يا كيو %s) or →" % (what[0], text.strip()), ignored=True)
            if what is not None:
                ok = what[1]()
                return self._took(text, ev, what[0] + ("" if ok else " (ignored)") + (" · queued" if self.pending is not None and ok and self.speaking() else ""))
        if self.state in ("off", "armed", "done") and is_trigger(text):
            if self.speaking():
                return False                                       # the busy gate logs it
            # The trigger phrases are the MC's cue ("يلا بينا نوزع الجوائز", "نكرم الفريق", ...): specific, multi-word,
            # awards-only (is_trigger refuses questions and NOT_TRIGGER sentences), so in strict wake mode too they start
            # the ceremony WITHOUT the wake word (6 Dec 2026: "يلا بينا نوزع الجوائز" was dropped as "not for Q" on stage).
            self.start("voice: %s" % text)
            return self._took(text, ev, "ceremony started")
        return False

    def _took(self, text, ev, why, ignored=False):
        ev["ignored"] = ignored
        ev["why"] = "awards: " + why
        self.hub.publish(ev)
        self.log("[%s] %s   (awards: %s)" % (ev.get("time", ""), text, why))
        if self.logfile is not None:
            try:
                self.logfile.write("[%s] %s   (awards: %s)\n" % (ev.get("time", ""), text, why))
                self.logfile.flush()
            except Exception:
                pass
        return True

    # ------------------------------------------------------------ the watcher: queued commands, auto-arm, timing
    def _watch(self):
        """One thread: reads the hub's events (hub.subscribe) for the timing log, runs the queued command when the call
        has been spoken, arms the ceremony when the ARM_ROW's answer has been spoken."""
        try:
            self.queue = self.hub.subscribe()
        except Exception:
            self.queue = None
        while not self.closed.is_set():
            ev = None
            if self.queue is not None:
                try:
                    line = self.queue.get(timeout=0.1)
                    if line.startswith("data: "):
                        ev = json.loads(line[6:])
                except Exception:
                    ev = None
            else:
                time.sleep(0.1)
            try:
                if ev is not None:
                    self._timing(ev)
                self._tick()
            except Exception as e:
                self.log("    awards: watcher error: %s" % e)
        try:
            if self.queue is not None:
                self.hub.unsubscribe(self.queue)
        except Exception:
            pass

    def _tick(self):
        with self.lock:
            if self.arm_after is not None and getattr(self.hub, "presentation", None) is None and time.monotonic() >= self.voice_ends():
                self.arm_after = None
                self.arm("after %s" % ARM_ROW)
            if self.deferred is not None and not self.cooling_down():      # the line kept during the panic cooldown (the outro after Esc twice)
                title, answer, order = self.deferred
                self.deferred = None
                self._say(title, answer, order)
                self.publish()
                return
            if self.pending is not None and self.state == "running" and not self.speaking():
                cmd, self.pending = self.pending, None
                item = self.item
                if item is not None and item["stop"].is_set():
                    self.note("queued %s dropped: the call was stopped" % (cmd if isinstance(cmd, str) else "goto"))
                    self.publish()
                    return
                if cmd == "next":
                    self.next("queued")
                elif cmd == "prev":
                    self.prev("queued")
                elif isinstance(cmd, tuple):
                    self._call(cmd[1], "queued")

    def _timing(self, ev):
        """From the hub's events: the cast (the "presentation" event of the clip), the first audio after it (the name)
        and the clap marker (the "gesture" event after the name) -> one log line per call, when the clap is seen."""
        rid = ev.get("id")
        call = self.calls.get(rid) if rid is not None else None
        if call is None:
            return
        kind = ev.get("type")
        if kind == "presentation" and ev.get("state") == "playing" and ev.get("slide") and not str(ev.get("slide")).startswith(("awards/card", "awards/tier")):
            call["cast"] = time.time()
        elif kind == "audio" and call["cast"] is not None and call["name"] is None:
            call["name"] = time.time()
        elif kind == "gesture" and call["cast"] is not None and call["name"] is not None and call["clap"] is None and "(marker)" in (ev.get("text") or ""):
            call["clap"] = time.time()
            gap = call["name"] - call["cast"]
            self.note("call %s: name sent %.1f s after the cast (clap %.1f s; the clip reveals at %.1f s; REVEAL_PAUSES = %d, PAUSE_S = %.1f%s)" % (
                call["order"], gap, call["clap"] - call["cast"], REVEAL_S, REVEAL_PAUSES, q.PAUSE_S,
                "; raise REVEAL_PAUSES" if gap < REVEAL_S - 0.5 else "; lower REVEAL_PAUSES" if gap > REVEAL_S + 1.5 else ""))
