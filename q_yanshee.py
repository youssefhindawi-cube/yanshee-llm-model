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


def norm(text):
    """Make keywords and recognised speech comparable: lower-case, strip punctuation, drop an English plural 's',
    and for Arabic: remove diacritics and tatweel, unify hamza/alef forms, ة->ه, ى->ي, Eastern->Western digits,
    and strip a leading و/ف and the article ال from longer words ("والمكتب" -> "مكتب")."""
    text = text.lower()
    text = re.sub(r"[\u064b-\u0652\u0640]", "", text)
    text = re.sub("[أإآ]", "ا", text).replace("ة", "ه").replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي").replace("ء", "")
    for e, w in zip("٠١٢٣٤٥٦٧٨٩", "0123456789"):
        text = text.replace(e, w)
    text = re.sub(r"[^a-z0-9\u0600-\u06ff ]+", " ", text)
    words = []
    for w in text.split():
        if AR.match(w):
            if len(w) > 3 and w[0] in "وف":
                w = w[1:]
            if len(w) > 4 and w.startswith("ال") and w not in NO_STRIP:
                w = w[2:]
        elif len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        words.append(w)
    return " " + " ".join(words) + " "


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


def best_answer(question, rules, fallback):
    qs = stems(question)
    # safety first: price / safety / project questions always go to the human-hand-off answer
    for r in rules:
        if r["guard"] and guard_hit(r, qs):
            return r["title"], trim_words(r["answer"])
    best, best_key = None, None
    for r in rules:
        if r["guard"]:
            continue
        key = row_score(r, qs)                 # ties keep the earlier row
        if key[0] >= MIN_SCORE and (best is None or key > best_key):
            best, best_key = r, key
    if best:
        return best["title"], trim_words(best["answer"])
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


def speak(text, yan):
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
def selftest(rules, fallback):
    arabic = any(AR.search(k) for r in rules for k in r["kws"])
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
        ("مين عملاءكم", "Projects / prices / safety"),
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
        ok = got == want and len(ans.split()) <= MAX_WORDS
        bad += 0 if ok else 1
        print("%-4s %-38s -> %-28s (%d words)" % ("OK" if ok else "FAIL", q, got, len(ans.split())))
    print("\n%d/%d passed" % (len(cases) - bad, len(cases)))
    return bad == 0


# "Hey Q" / "يا كيو", including what the recognisers make of it ("ياكي و", "يا كيوب", "ياكيو", "ياكويو", "ياتيو", "يا قيو"),
# and a bare "كيو" that is its own word (not "كيوب"). Works on the raw text, before norm(). After "يا": one consonant
# (ك, ق or ت), up to four vowel letters, an optional ب, and then no further Arabic letter ("يا كابتن", "يا كمان" fail).
AR_LETTER = "[\u0621-\u063a\u0641-\u064a]"          # Arabic letters only (not ، ؟ or diacritics)
WAKE = re.compile(r"\b(?:hey|hay|he|hi|hello|ok|okay)[ ,.!?-]*(?:q|queue|cue|kew)\b"
                  r"|(?:يا|هاي|اهلا|أهلا|ya)\s*[كقت]\s*(?:[يىو]{1,4}ب?|ه)?(?!%s)"
                  r"|(?<!%s)كيو(?!%s)" % (AR_LETTER, AR_LETTER, AR_LETTER), re.I)
WAKE_REPLY = {"ar": "أيوه، اتفضل.", "en": "Yes?"}


GREETING_WAKE = re.compile(r"^\s*(hi|hello|هاي|اهلا|أهلا)", re.I)


SPEECH_DROP = re.compile(u"[*_`#\u00ab\u00bb\"()\\[\\]<>|~^\u00b7\u2022]+")
SPEECH_STOP = re.compile(u"[!?\u061f\u00a1]+")


def for_speech(text):
    """The text as the voice should say it: question and exclamation marks (Latin and Arabic) become full stops,
    markdown and bracket characters go, repeated punctuation and spaces collapse. The voices (VoiceTut, Munsit, the
    robot's TTS) turned '!' and '?' into odd noises; the written reply on the page keeps its punctuation."""
    t = SPEECH_STOP.sub(".", text)
    t = SPEECH_DROP.sub(" ", t)
    t = re.sub(u"\\.(\\s*\\.)+", ".", t)
    t = re.sub(u"[ \\t]+", " ", t)
    t = re.sub(u" +([.,\u060c])", u"\\1", t)
    return t.strip()


def addressed_enough(addressed, question, rules, fallback):
    """The wake-word gate, softened: a sentence that matches one of the brain's own rows (not the fallback) is for Q
    even without "يا كيو" in it, so a visitor who asks a real question is answered; only sentences the brain has no
    row for need the wake word (or the follow-up window). strict mode keeps the plain wake-word rule."""
    if addressed:
        return True
    title, _ = best_answer(question, rules, fallback)
    return title != "(fallback)"


def wake_split(text):
    """Was Q addressed? -> (True, the rest of the sentence) or (False, text). "يا كيو" alone gives (True, "").
    A wake word that is itself a greeting ("هاي كيو", "hello Q") keeps the greeting, so Q greets back (and the
    greeting's TV action runs) instead of only saying "yes?"."""
    m = WAKE.search(text)
    if not m:
        return False, text
    rest = (text[:m.start()] + " " + text[m.end():]).strip(" ,.!?-،؟")
    g = GREETING_WAKE.match(m.group(0))
    if not rest and g:
        rest = g.group(1)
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
    a = ap.parse_args()

    if not os.path.exists(a.md):
        sys.exit("Cannot find the md file: %s  (copy Q_Brain_Brief_Yanshee.md next to this script)" % a.md)
    rules, fallback = load_brain(a.md, internal=a.internal)
    arabic = any(AR.search(k) for r in rules for k in r["kws"])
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
        if tv is not None:                 # the TV starts with the voice, not after it
            note = tv.act(parse_action(tv_cell(title, rules)))
            if note:
                print(note)
        speak(answer, yan)


if __name__ == "__main__":
    main()
