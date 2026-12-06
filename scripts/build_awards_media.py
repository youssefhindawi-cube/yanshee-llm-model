#!/usr/bin/env python3
"""Build the awards-ceremony media for Q's TV layer (laptop only: needs Pillow with raqm, openpyxl and ffmpeg).

At the 7 Dec 2026 Cube ceremony Q calls the award recipients one by one while the TV shows each person's photo.
This script turns the recipients spreadsheet and the photo folder into tv_media/awards/:

    awards.json                 the call order, every name in Arabic and English, the prizes and notes (schema below)
    names_ar.tsv                name_en TAB name_ar TAB note_ar: correct the Arabic by hand, the TSV wins on rebuild
    photos/NN.jpg               the photos, square, <= 1080 px, sRGB, framed on the face (OpenCV Haar; crops.tsv overrides)
    crops.tsv                   optional hand crops: name_en (or order) TAB cx TAB cy TAB size (fractions; see read_crops)
    NN_slug.mp4                 30 s per recipient: 2.5 s award title card + drum roll, then the photo reveal + applause,
                                the prize badge (icon + "TROPHY + CERTIFICATE · درع وشهادة") and the department's identity
                                (its name, a huge faint abbreviation or the OPET logo, its own tint) in the background
    card_<award>.mp4            10 s award title card with a tension bed (for the robot to show while it builds suspense)
    tier_<tier>.mp4             7 s prize-tier card ("Trophies · الدروع") with a drum roll, shown when the tier changes
    intro.mp4 / outro.mp4       15 s "CUBE Awards 2026" opener, 10 s "mabrouk" closer
    sounds/                     the royalty-free samples and sounds/README.md with their licences

    python3 scripts/build_awards_media.py [--xlsx ...] [--photos ...] [--out tv_media/awards] [--only 1,5-7,cards,tiers] [--force]

Idempotent: outputs whose inputs (data, photo, sounds, this script) have not changed are skipped; --force rebuilds.

Call order: by prize tier (TIERS: certificates, medals, trophies, big trophies, then the two awards announced on stage),
inside a tier award by award (AWARDS order), inside an award CDS, CTS, OPET, Management, Finance, then sheet order.

awards.json (version 2; q_awards.py and the tests code against it):
    {"version": 2,
     "tiers": [{"id": "certificate", "en": "Certificates", "ar": "شهادات التقدير",
                "card": "awards/tier_certificate.mp4"}, ...],         # 5 tiers, ceremony order
     "awards": [{"id": "spark", "en": "The Spark Award", "ar": "جائزة الإبداع", "category": "Individual",
                 "card": "awards/card_spark.mp4"}, ...],            # 8 awards, their order inside a tier
     "recipients": [{"order": 1, "sheet_no": 18, "tier": "certificate", "tier_en": "Certificates",
                     "tier_ar": "شهادات التقدير", "award": "first_light", "studio": "CDS",
                     "name_en": "Mariam Mohamed Mohamed", "name_ar": "مريم محمد محمد",
                     "prize_en": "Certificate", "prize_ar": "شهادة تقدير",
                     "note_en": "", "note_ar": "", "photo": "awards/photos/01.jpg",
                     "clip": "awards/01_mariam_mohamed_mohamed.mp4", "tbd": false}, ...]}   # 63, call order
"""
import argparse
import hashlib
import io
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import urllib.request
from multiprocessing import Pool

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEDIA = os.path.join(ROOT, "tv_media")
DEFAULT_OUT = os.path.join(MEDIA, "awards")
DEFAULT_XLSX = os.path.join(os.path.dirname(ROOT), "awards", "Cube_Awards_50_Photos.xlsx")
DEFAULT_PHOTOS = os.path.join(os.path.dirname(ROOT), "awards", "CUBE Awards 2026 Photos")
W, H, FPS = 1920, 1080, 30
CLIP_SECS, CARD_SECS, TIER_SECS, INTRO_SECS, OUTRO_SECS = 30.0, 10.0, 7.0, 15.0, 10.0
REVEAL_AT = 2.5
BUILD_VERSION = 6          # bump when the look changes, so unchanged data still re-renders
# the OPET STUDIOS logo: page 11 of the brochure ("7. OPET Studios services"); the PDF is vector, the still is 1920 px
BROCHURE_PDF = os.path.join(os.path.dirname(ROOT), "alex project", "Cube Company Profile 2026.pdf")
BROCHURE_STILL = os.path.join(MEDIA, "_all", "cube", "cube_p11.png")

# the brochure's palette ("Cube Company Profile 2026.pdf": the logo red, the charcoal service spreads)
RED = (228, 49, 42)
DARK = (43, 39, 39)
DARKER = (26, 24, 24)
WHITE = (255, 255, 255)
GREY = (190, 186, 186)

# ----------------------------------------------------------------------------------------------- the data

# the call order's first key: the prize tier, ascending; (id, English, Arabic, the sheet's Prize cells in it). The two
# awards announced on stage (tbd rows) are their own last tier whatever their prize cell says.
TIERS = [
    ("certificate", "Certificates", "شهادات التقدير", ("Certificate",)),
    ("medal", "Medals", "الميداليات", ("Medal + Certificate",)),
    ("trophy", "Trophies", "الدروع", ("Trophy + Certificate",)),
    ("big_trophy", "Big trophies", "الكؤوس", ("Big trophy (كأس) + Certificate",)),
    ("stage", "Announced on stage", "يُعلن على المسرح", ("Big trophy (كأس) + Board mega certificate",)),
]
TIER_IDS = [t[0] for t in TIERS]
TIER_BY_PRIZE = {p: t[0] for t in TIERS for p in t[3]}
TIER_ICON = {"certificate": "certificate", "medal": "medal", "trophy": "trophy", "big_trophy": "big_trophy", "stage": "big_trophy"}

# the order of the awards inside a tier; (id, English, Arabic as in the sheet, category)
AWARDS = [
    ("spark", "The Spark Award", "جائزة الإبداع", "Individual"),
    ("pillar", "The Pillar Award", "جائزة الركيزة", "Individual"),
    ("compass", "The Compass Award", "جائزة البوصلة", "Individual"),
    ("rising_line", "The Rising Line Award", "جائزة الخط الصاعد", "Individual"),
    ("first_light", "The First Light Award", "جائزة الضوء الأول", "Individual"),
    ("lighthouse", "The Lighthouse Award", "جائزة المنارة", "Managers"),
    ("keystone", "The Keystone Award", "جائزة حجر الزاوية", "Best department achievement"),
    ("frame", "The Frame Award", "جائزة الإطار", "Best department film"),
]
AWARD_IDS = [a[0] for a in AWARDS]
AWARD_BY_EN = {a[1].lower(): a[0] for a in AWARDS}
STUDIO_ORDER = ["CDS", "CTS", "OPET", "Management", "Finance", "Site", "Admin", "IT", "All departments"]
STUDIO_AR = {"CDS": "CDS", "CTS": "CTS", "OPET": "OPET", "Management": "الإدارة", "Finance": "المالية", "Site": "الموقع",
             "Admin": "الشؤون الإدارية", "IT": "تكنولوجيا المعلومات", "All departments": "كل الأقسام"}
STUDIO_CANON = {s.lower(): s for s in STUDIO_ORDER}   # the sheet writes "finance", "site", "admin" in lower case

PRIZE_AR = {
    "Trophy + Certificate": "درع وشهادة",
    "Medal + Certificate": "ميدالية وشهادة",
    "Certificate": "شهادة تقدير",
    "Big trophy (كأس) + Certificate": "كأس وشهادة",
    "Big trophy (كأس) + Board mega certificate": "كأس وشهادة كبرى",
}
PRIZE_EN_SHORT = {   # what the TV prints in the prize badge under the name
    "Trophy + Certificate": "TROPHY + CERTIFICATE",
    "Medal + Certificate": "MEDAL + CERTIFICATE",
    "Certificate": "CERTIFICATE",
    "Big trophy (كأس) + Certificate": "BIG TROPHY + CERTIFICATE",
    "Big trophy (كأس) + Board mega certificate": "BIG TROPHY + BOARD MEGA CERTIFICATE",
}
PRIZE_ICON = {   # the pictogram in the badge (prize_icon)
    "Trophy + Certificate": "trophy",
    "Medal + Certificate": "medal",
    "Certificate": "certificate",
    "Big trophy (كأس) + Certificate": "big_trophy",
    "Big trophy (كأس) + Board mega certificate": "big_trophy",
}

# the department's identity behind a recipient frame: (full name along the top, the huge faint watermark, the accent
# tint of the charcoal background). OPET's watermark is its logo from the brochure when it can be extracted (opet_logo).
# The ring, the badge and the studio tag stay Cube red on every frame.
DEPARTMENTS = {
    "CDS": ("CUBE DESIGN STUDIOS", "CDS", (38, 84, 150)),
    "CTS": ("CUBE TECHNICAL STUDIOS", "CTS", (22, 118, 86)),
    "OPET": ("OPET STUDIOS", "OPET", (118, 52, 140)),
    "Management": ("CUBE MANAGEMENT", "MANAGEMENT", (150, 104, 26)),
    "Finance": ("CUBE FINANCE", "FINANCE", (128, 44, 64)),
    "Site": ("CUBE SITE TEAM", "SITE", (156, 72, 36)),
    "Admin": ("CUBE ADMINISTRATION", "ADMIN", (70, 84, 142)),
    "IT": ("CUBE IT", "IT", (24, 116, 130)),
    "All departments": ("ALL DEPARTMENTS", "CUBE", (104, 92, 92)),
}

TBD_EN = "Winner to be announced"
TBD_AR = "الفائز يُعلن على المسرح"

# How an Egyptian MC says each name. names_ar.tsv next to awards.json overrides this table.
NAMES_AR = {
    "Mariam Shrief Ramadan": "مريم شريف رمضان",
    "Mai Ahmed Abdel-Hameed": "مي أحمد عبد الحميد",
    "Zyad Tarek Abdel-Hameed": "زياد طارق عبد الحميد",
    "Amany Osama Barakat": "أماني أسامة بركات",
    "Ahmed Mohamed Elsayed": "أحمد محمد السيد",
    "Nour Mahmoud Mohamed": "نور محمود محمد",
    "Ali Ahmed Elsayed": "علي أحمد السيد",
    "Sara Khaled Ahmed": "سارة خالد أحمد",
    "Nader Ahmed Ahmed": "نادر أحمد أحمد",
    "Omar Khaled Omar": "عمر خالد عمر",
    "Karim Ashraf Hatem Al-Tai Abdelrahman": "كريم أشرف حاتم الطائي عبد الرحمن",
    "Rowida Tarek Khamees": "رويدا طارق خميس",
    "Shawkat Mussa Abo-Khier": "شوكت موسى أبو خير",
    "Fatma Mohamed Abdel-Aziz": "فاطمة محمد عبد العزيز",
    "Ahmed Mohamed Hussien Mohamed": "أحمد محمد حسين محمد",
    "Adham Mohamed Mahmoud": "أدهم محمد محمود",
    "Raneem Ahmed Mohamed": "رنيم أحمد محمد",
    "Mariam Mohamed Mohamed": "مريم محمد محمد",
    "Mazen Osama Bayoumi": "مازن أسامة بيومي",
    "Laila Mohamed Abdoul": "ليلى محمد عبدول",
    "Fatma Wael Mohamed": "فاطمة وائل محمد",
    "Mariam Nabil Abdel-Kader": "مريم نبيل عبد القادر",
    "Habiba Mohamed Mohamed": "حبيبة محمد محمد",
    "Haya Mostafa Kamal": "هيا مصطفى كمال",
    "Sara Samir Ahmed": "سارة سمير أحمد",
    "Reem Abdel-Wahab Ibrahim Mohamed": "ريم عبد الوهاب إبراهيم محمد",
    "Mina Samir Gerges": "مينا سمير جرجس",
    "Alaa Khaled Ahmed kamal Moussa": "آلاء خالد أحمد كمال موسى",      # a woman in the photo, so آلاء not علاء
    "Merel Sameh Samir": "ميريل سامح سمير",
    "Mostafa Elsayed Mohamed": "مصطفى السيد محمد",
    "Youssef Emad": "يوسف عماد",
    "Karim Mohamed Mohamed": "كريم محمد محمد",
    "Yasmin Mohamed Ahmed": "ياسمين محمد أحمد",
    "Mahmoud Abou El Wafa Mohamed": "محمود أبو الوفا محمد",
    "Adel khalid Hassan": "عادل خالد حسن",
    "Toqa Hisham Mohamed": "تقى هشام محمد",
    "Nourhan Hassan Ismail Marzouk": "نورهان حسن إسماعيل مرزوق",
    "Abdel-Rahman Yahia Sayed Hassan": "عبد الرحمن يحيى سيد حسن",
    "Lamiaa Elsayed Abdel-Aziz": "لمياء السيد عبد العزيز",
    "Ahmed Adel Abdel-Aziz": "أحمد عادل عبد العزيز",
    "Ahmed Mohamed Ibrahim": "أحمد محمد إبراهيم",
    "Abdel-Rahman Hashim Soliman": "عبد الرحمن هاشم سليمان",
    "Abdel-Rahman Mostafa Mahmoud": "عبد الرحمن مصطفى محمود",
    "Mohamed Gamal-Eldin Mahmoud": "محمد جمال الدين محمود",
    "Mohamed El Hagracy": "محمد الهجرسي",
    "Mostafa Kamel": "مصطفى كامل",
    "Mohamed Mahmoud Ahmed": "محمد محمود أحمد",
    "Heba-Allah Emam Abdel-Moteleb": "هبة الله إمام عبد المطلب",
    "Dina Mohamed Sabry": "دينا محمد صبري",
    "Islam Mohamed Ibrahim Hassan": "إسلام محمد إبراهيم حسن",
    TBD_EN: TBD_AR,
}

# The sheet's English notes in warm Egyptian Arabic (Q says them right after the name). Keyed by the English note.
NOTES_AR = {
    "the engine behind OPET's interactive experiences. He brings original technical ideas and built most of the "
    "West Gate features himself.":
        "كريم هو المحرك ورا كل تجارب أوبت التفاعلية. بيجيب أفكار تقنية أصيلة، وبنى معظم مميزات مشروع ويست جيت بنفسه.",
    "carried the film track and rescued the Central Gate movie under pressure.":
        "ياسمين شالت مسار الأفلام كله على كتفها، وأنقذت فيلم سنترال جيت تحت ضغط الوقت.",
    "leads Red Hills and delivered it a week early.":
        "محمود بيقود مشروع ريد هيلز، وسلّمه قبل معاده بأسبوع كامل.",
    "ships features quickly and takes on every request with full responsibility.":
        "عادل بينجز المميزات بسرعة، وبياخد كل طلب بمسؤولية كاملة.",
    "delivers first-time-right work with no delays.":
        "تقى شغلها بيطلع صح من أول مرة، ومن غير أي تأخير.",
    "carries the UX/UI of every OPET project and delivers on time.":
        "نورهان شايلة تصميم تجربة المستخدم والواجهات في كل مشاريع أوبت، وبتسلّم في معادها.",
    "the strongest growth this year. A deep learner who keeps improving his work from one project to the next.":
        "عبد الرحمن صاحب أقوى تطوّر السنة دي. بيتعلم بعمق، وشغله بيتحسن من مشروع للي بعده.",
    "still at the start of her career, but her talent is clearly beginning to show. Her work improves step by "
    "step, and this award recognises that early effort and encourages her to keep going.":
        "لمياء لسه في بداية طريقها، بس موهبتها بدأت تبان بوضوح. شغلها بيتحسن خطوة بخطوة، "
        "والجايزة دي تقدير لمجهودها من البداية وتشجيع ليها تكمّل.",
    "One award for the whole company":
        "جايزة واحدة على مستوى الشركة كلها.",
}


def clean(s):
    """A cell as text: stripped, inner whitespace collapsed, None -> ''."""
    return re.sub(r"\s+", " ", str(s)).strip() if s is not None else ""


def read_sheet(xlsx):
    """The 'Recipients' sheet as a list of dicts with the header's column names (cleaned)."""
    import openpyxl
    wb = openpyxl.load_workbook(xlsx, read_only=True, data_only=True)
    ws = wb["Recipients"]
    rows = ws.iter_rows(values_only=True)
    header = [clean(c) for c in next(rows)]
    out = []
    for r in rows:
        if r is None or all(c is None for c in r):
            continue
        d = dict(zip(header, r))
        if not clean(d.get("Name")):
            continue
        out.append(d)
    return out


def read_tsv(path):
    """names_ar.tsv -> {name_en: (name_ar, note_ar)}; a missing file is an empty table."""
    table = {}
    if not path or not os.path.exists(path):
        return table
    with open(path, encoding="utf-8") as f:
        for i, line in enumerate(f):
            line = line.rstrip("\n")
            if not line.strip() or line.startswith("#"):
                continue
            cells = line.split("\t")
            if i == 0 and cells[0].strip().lower() == "name_en":
                continue
            name_en = clean(cells[0])
            name_ar = clean(cells[1]) if len(cells) > 1 else ""
            note_ar = clean(cells[2]) if len(cells) > 2 else ""
            if name_en:
                table[name_en] = (name_ar, note_ar)
    return table


def write_tsv(path, recipients):
    """The hand-correction file (one line per distinct name, call order)."""
    seen = set()
    with open(path, "w", encoding="utf-8") as f:
        f.write("name_en\tname_ar\tnote_ar\n")
        for r in recipients:
            if r["name_en"] in seen:
                continue
            seen.add(r["name_en"])
            f.write("%s\t%s\t%s\n" % (r["name_en"], r["name_ar"], r["note_ar"]))


def slugify(name):
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-z0-9]+", "_", s.lower()).strip("_")
    return s or "winner"


def find_photo(name, photos_dir):
    """The photo whose file name is the Name cell (whitespace trimmed, case-insensitive, jpg or jpeg)."""
    if not photos_dir or not os.path.isdir(photos_dir):
        return None
    want = clean(name).lower()
    for fn in sorted(os.listdir(photos_dir)):
        stem, ext = os.path.splitext(fn)
        if ext.lower() in (".jpg", ".jpeg", ".png") and clean(stem).lower() == want:
            return os.path.join(photos_dir, fn)
    return None


def build_recipients(rows, tsv_table=None, photos_dir=None):
    """The 63 calls in ceremony order: by prize tier (TIERS order: certificates, medals, trophies, big trophies, the two
    announced on stage), inside a tier award by award (AWARDS order), inside an award CDS, CTS, OPET, Management, Finance,
    Site, Admin, IT, All departments, then sheet order. The TSV table wins over NAMES_AR / NOTES_AR."""
    tsv_table = tsv_table or {}
    items = []
    for i, d in enumerate(rows):
        name_en = clean(d.get("Name"))
        award_en = clean(d.get("Award"))
        award = AWARD_BY_EN.get(award_en.lower())
        if award is None:
            raise SystemExit("unknown award %r in the sheet (row %d)" % (award_en, i + 2))
        studio = STUDIO_CANON.get(clean(d.get("Studio / Group")).lower(), clean(d.get("Studio / Group")))
        if studio not in STUDIO_ORDER:
            raise SystemExit("unknown studio %r in the sheet (row %d)" % (studio, i + 2))
        prize_en = clean(d.get("Prize"))
        if prize_en not in PRIZE_AR:
            raise SystemExit("unknown prize %r in the sheet (row %d)" % (prize_en, i + 2))
        note_en = clean(d.get("Notes"))
        tbd = name_en.lower() == TBD_EN.lower()
        name_ar = NAMES_AR.get(name_en, "")
        note_ar = NOTES_AR.get(note_en, "") if note_en else ""
        o_name, o_note = tsv_table.get(name_en, ("", ""))
        if o_name:
            name_ar = o_name
        if o_note:
            note_ar = o_note
        if not name_ar:
            print("WARNING: no Arabic for %r: add it to names_ar.tsv" % name_en, file=sys.stderr)
            name_ar = name_en
        if note_en and not note_ar:
            print("WARNING: no Arabic note for %r: add it to names_ar.tsv" % name_en, file=sys.stderr)
        no = d.get("#")
        tier = "stage" if tbd else TIER_BY_PRIZE[prize_en]
        _, tier_en, tier_ar, _ = next(t for t in TIERS if t[0] == tier)
        items.append({
            "sheet_no": int(no) if isinstance(no, (int, float)) else None,
            "tier": tier, "tier_en": tier_en, "tier_ar": tier_ar,
            "award": award, "studio": studio, "name_en": name_en, "name_ar": name_ar,
            "prize_en": prize_en, "prize_ar": PRIZE_AR[prize_en], "note_en": note_en, "note_ar": note_ar,
            "tbd": tbd, "_row": i, "_src": None if tbd else find_photo(name_en, photos_dir),
        })
    items.sort(key=lambda r: (TIER_IDS.index(r["tier"]), AWARD_IDS.index(r["award"]), STUDIO_ORDER.index(r["studio"]), r["_row"]))
    for n, r in enumerate(items, 1):
        r["order"] = n
        r["photo"] = "" if r["tbd"] else "awards/photos/%02d.jpg" % n
        r["clip"] = "awards/%02d_%s.mp4" % (n, slugify(r["name_en"]) if not r["tbd"] else "tbd_" + r["award"])
    return items


def awards_json(recipients):
    keys = ["order", "sheet_no", "tier", "tier_en", "tier_ar", "award", "studio", "name_en", "name_ar", "prize_en",
            "prize_ar", "note_en", "note_ar", "photo", "clip", "tbd"]
    return {
        "version": 2,
        "tiers": [{"id": t, "en": en, "ar": ar, "card": "awards/tier_%s.mp4" % t} for t, en, ar, _ in TIERS],
        "awards": [{"id": a, "en": en, "ar": ar, "category": cat, "card": "awards/card_%s.mp4" % a}
                   for a, en, ar, cat in AWARDS],
        "recipients": [{k: r[k] for k in keys} for r in recipients],
    }


# ----------------------------------------------------------------------------------------------- fonts & sounds

FONT_DIRS = [os.path.join(MEDIA, "_fonts"), os.path.join(DEFAULT_OUT, "_fonts")]
FONT_FILES = {   # Google Fonts, SIL OFL 1.1 (Tajawal: Boutros International; Bebas Neue: Dharma Type)
    "Tajawal-Bold.ttf": "https://github.com/google/fonts/raw/main/ofl/tajawal/Tajawal-Bold.ttf",
    "Tajawal-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/tajawal/Tajawal-Regular.ttf",
    "BebasNeue-Regular.ttf": "https://github.com/google/fonts/raw/main/ofl/bebasneue/BebasNeue-Regular.ttf",
}
FONT_LICENCES = {
    "OFL_tajawal.txt": "https://github.com/google/fonts/raw/main/ofl/tajawal/OFL.txt",
    "OFL_bebasneue.txt": "https://github.com/google/fonts/raw/main/ofl/bebasneue/OFL.txt",
}
FALLBACK_FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"

# Mixkit sound effects (Mixkit Sound Effects Free License: commercial use, public performance, no attribution)
SOUNDS = {
    "drumroll": ("mixkit-drum-roll-566.mp3", "Drum Roll", 566, "https://mixkit.co/free-sound-effects/drum/"),
    "applause": ("mixkit-medium-size-crowd-applause-485.mp3", "Medium size crowd applause", 485,
                 "https://mixkit.co/free-sound-effects/applause/"),
    "applause_long": ("mixkit-ending-show-audience-clapping-478.mp3", "Ending show audience clapping", 478,
                      "https://mixkit.co/free-sound-effects/applause/"),
    "tension": ("mixkit-game-show-suspense-waiting-667.mp3", "Game show suspense waiting", 667,
                "https://mixkit.co/free-sound-effects/suspense-music/"),
}
SOUNDS_README = """# Sounds used by the awards media

All four samples are Mixkit sound effects (https://mixkit.co, by Envato), downloaded by
scripts/build_awards_media.py from https://assets.mixkit.co/active_storage/sfx/<id>/<id>-preview.mp3.

| file | title | Mixkit id | page | used for |
|---|---|---|---|---|
| mixkit-drum-roll-566.mp3 | Drum Roll | 566 | https://mixkit.co/free-sound-effects/drum/ | 0-2.5 s suspense roll of every recipient clip (the crash lands on the reveal) |
| mixkit-medium-size-crowd-applause-485.mp3 | Medium size crowd applause | 485 | https://mixkit.co/free-sound-effects/applause/ | applause under the photo reveal (4 s, then a fade) |
| mixkit-ending-show-audience-clapping-478.mp3 | Ending show audience clapping | 478 | https://mixkit.co/free-sound-effects/applause/ | outro.mp4 |
| mixkit-game-show-suspense-waiting-667.mp3 | Game show suspense waiting | 667 | https://mixkit.co/free-sound-effects/suspense-music/ | tension bed of card_*.mp4, intro.mp4 and the two "winner to be announced" clips (not the real "Millionaire" theme) |

## Licence: Mixkit Sound Effects Free License (https://mixkit.co/license/#sfxFree, fetched 2026-12-05)

> Items under the Mixkit Sound Effects Free License can be used in your commercial and non-commercial projects
> for free. You are licensed to use the Item to create an End Product that incorporates the Item as well as other
> things, so that it is larger in scope and different in nature than the Item. You're permitted to download, copy,
> modify, distribute and publicly perform the Sound Effect Items on any web or social media platform, in podcasts
> and in video games, as well as in films and presentations distributed on CDs, DVDs, via TV or radio broadcast or
> internet based video on demand services. You can't redistribute the Item on its own, as stock, in a tool or
> template, or with source files. You're also not allowed to claim them as your own or register them on any rights
> management service. There are some important limits to these rights, described in our User Terms.

Allowed uses listed on the licence page: YouTube videos, social media video posts, online marketing ads,
educational purposes, music videos, commercial projects, filmmaking, video games, TV & radio broadcasts, CDs & DVDs.
No attribution is required (Mixkit: "No attribution required" for the Free License). Playing the clips on the
ceremony TV is a public performance inside an End Product (the clip), which the licence permits. The samples are
kept here only as the build's source files; they must not be redistributed on their own.

The Arabic/English fonts are Tajawal and Bebas Neue (SIL Open Font License 1.1, from Google Fonts; see tv_media/_fonts/).
"""


def http_get(url, dst):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (awards media build)"})
    with urllib.request.urlopen(req, timeout=60) as r, open(dst + ".part", "wb") as f:
        shutil.copyfileobj(r, f)
    os.replace(dst + ".part", dst)


def ensure_fonts():
    """Tajawal + Bebas Neue from tv_media/_fonts (the show visuals' copy) or downloaded into awards/_fonts."""
    for d in FONT_DIRS:
        if all(os.path.exists(os.path.join(d, f)) for f in FONT_FILES):
            return d
    d = FONT_DIRS[-1]
    os.makedirs(d, exist_ok=True)
    for name, url in list(FONT_FILES.items()) + list(FONT_LICENCES.items()):
        p = os.path.join(d, name)
        if not os.path.exists(p):
            print("downloading %s" % name)
            try:
                http_get(url, p)
            except Exception as e:  # noqa: BLE001 - offline: DejaVu Sans Bold (no Arabic shaping quality, but works)
                print("WARNING: could not download %s (%s); falling back to DejaVu" % (name, e), file=sys.stderr)
                return None
    return d


def ensure_sounds(out):
    d = os.path.join(out, "sounds")
    os.makedirs(d, exist_ok=True)
    paths = {}
    for key, (fn, title, mid, page) in SOUNDS.items():
        p = os.path.join(d, fn)
        if not os.path.exists(p):
            print("downloading %s (%s)" % (fn, title))
            http_get("https://assets.mixkit.co/active_storage/sfx/%d/%d-preview.mp3" % (mid, mid), p)
        paths[key] = p
    readme = os.path.join(d, "README.md")
    if not os.path.exists(readme) or open(readme, encoding="utf-8").read() != SOUNDS_README:
        with open(readme, "w", encoding="utf-8") as f:
            f.write(SOUNDS_README)
    return paths


# ----------------------------------------------------------------------------------------------- drawing

try:
    from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps, features
    HAVE_RAQM = features.check("raqm")
except ImportError:   # the data half (awards.json, the tests) works without Pillow
    Image = None
    HAVE_RAQM = False

_FONT_DIR = None
_fonts = {}


def font(name, size):
    key = (name, size)
    if key not in _fonts:
        p = os.path.join(_FONT_DIR, name) if _FONT_DIR else FALLBACK_FONT
        if not os.path.exists(p):
            p = FALLBACK_FONT
        _fonts[key] = ImageFont.truetype(p, size)
    return _fonts[key]


def ar_kwargs():
    return {"direction": "rtl", "language": "ar"} if HAVE_RAQM else {}


def shape_ar(text):
    """Arabic as Pillow must receive it: raqm shapes it itself; without raqm, arabic_reshaper + python-bidi."""
    if HAVE_RAQM:
        return text
    try:
        import arabic_reshaper
        from bidi.algorithm import get_display
        return get_display(arabic_reshaper.reshape(text))
    except ImportError:
        return text


def text_layer(text, fnt, fill, arabic=False):
    """An RGBA layer tightly around one line of text (Arabic shaped and right-to-left through raqm)."""
    kw = ar_kwargs() if arabic else {}
    if arabic:
        text = shape_ar(text)
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    l, t, r, b = d.textbbox((0, 0), text, font=fnt, **kw)
    im = Image.new("RGBA", (max(1, r - l + 8), max(1, b - t + 8)), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4 - l, 4 - t), text, font=fnt, fill=tuple(fill) + (255,), **kw)
    return im


def fit_text(text, font_name, size, max_w, fill, arabic=False, min_size=40):
    """text_layer with the font shrunk until the line fits max_w."""
    while True:
        layer = text_layer(text, font(font_name, size), fill, arabic)
        if layer.width <= max_w or size <= min_size:
            return layer
        size = max(min_size, int(size * min(0.92, max_w / float(layer.width))))


def vstack(layers, gap=0, align="r"):
    """Layers stacked top to bottom, right- (or centre-/left-) aligned."""
    w = max(l.width for l in layers)
    h = sum(l.height for l in layers) + gap * (len(layers) - 1)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    y = 0
    for l in layers:
        x = w - l.width if align == "r" else ((w - l.width) // 2 if align == "c" else 0)
        im.alpha_composite(l, (x, y))
        y += l.height + gap
    return im


def wrap_fit(text, font_name, size, max_w, fill, arabic=False, min_single=96, min_size=72):
    """One line shrunk down to min_single; if it still does not fit, two balanced lines (shrunk down to min_size)."""
    layer = fit_text(text, font_name, size, max_w, fill, arabic, min_size=min_single)
    if layer.width <= max_w:
        return layer
    words = text.split()
    if len(words) < 2:
        return fit_text(text, font_name, size, max_w, fill, arabic, min_size=min_size)
    best = min(range(1, len(words)), key=lambda i: abs(len(" ".join(words[:i])) - len(" ".join(words[i:]))))
    lines = [" ".join(words[:best]), " ".join(words[best:])]
    sz = int(size * 0.8)
    while True:
        ls = [text_layer(l, font(font_name, sz), fill, arabic) for l in lines]
        if max(l.width for l in ls) <= max_w or sz <= min_size:
            return vstack(ls, gap=int(sz * 0.04))
        sz = max(min_size, int(sz * 0.92))


def with_alpha(layer, k):
    if k >= 1.0:
        return layer
    out = layer.copy()
    out.putalpha(layer.split()[3].point(lambda v: int(v * k)))
    return out


def hjoin(layers, gap=24):
    """Layers side by side (left to right), vertically centred."""
    w = sum(l.width for l in layers) + gap * (len(layers) - 1)
    h = max(l.height for l in layers)
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    x = 0
    for l in layers:
        im.alpha_composite(l, (x, (h - l.height) // 2))
        x += l.width + gap
    return im


def paste(base, layer, x, y, anchor="lt"):
    """Alpha-composite a layer on an RGBA base; anchor: l/c/r horizontally, t/m/b vertically."""
    ax, ay = anchor
    if ax == "c":
        x -= layer.width // 2
    elif ax == "r":
        x -= layer.width
    if ay == "m":
        y -= layer.height // 2
    elif ay == "b":
        y -= layer.height
    base.alpha_composite(layer, (int(x), int(y)))


def smoothstep(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def ease_out_back(t, s=1.4):
    t = min(1.0, max(0.0, t)) - 1.0
    return 1.0 + t * t * ((s + 1) * t + s)


def mix(a, b, k):
    """Colour a moved towards colour b by k (0..1)."""
    return tuple(int(round(a[i] * (1 - k) + b[i] * k)) for i in range(3))


def gradient_bg(tint=None, k=0.32):
    """Charcoal vertical gradient with the brochure's thin diagonal-line graphic, as an RGBA layer; with `tint` (a
    department's accent, DEPARTMENTS) the charcoal leans towards it: k at the top, half as much at the bottom."""
    top = mix(DARK, tint, k) if tint else DARK
    bottom = mix(DARKER, tint, k * 0.5) if tint else DARKER
    bg = Image.new("RGB", (W, H), top)
    d = ImageDraw.Draw(bg)
    for y in range(H):
        t = y / float(H - 1)
        d.line((0, y, W, y), fill=mix(top, bottom, t))
    lines = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(lines)
    for k in range(7):                                      # the cover's parallel diagonals, top-left
        x0 = -420 + k * 74
        ld.line((x0, -20, x0 + 760, 740), fill=WHITE + (20,), width=2)
    pts = [(1180, 1120), (1420, 700), (1600, 960), (1860, 520), (2000, 760)]   # a zigzag bottom-right
    ld.line(pts, fill=WHITE + (26,), width=2)
    ld.line([(p[0] + 90, p[1] + 60) for p in pts], fill=WHITE + (14,), width=2)
    bg = bg.convert("RGBA")
    bg.alpha_composite(lines)
    return bg


def cube_mark(size, square=RED, tri=WHITE):
    """The Cube mark: a red square with a white triangle outline (brochure cover, bottom right). 4x oversampled."""
    s = size * 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, s - 1, s - 1), fill=square + (255,))
    apex = (s * 0.5, s * 0.42)
    base_y = s * 0.735
    half = s * 0.285
    stroke = s * 0.045
    d.polygon([apex, (s * 0.5 - half, base_y), (s * 0.5 + half, base_y)], fill=tri + (255,))
    inner_half = half - stroke * 1.9
    d.polygon([(s * 0.5, apex[1] + stroke * 2.1), (s * 0.5 - inner_half, base_y - stroke),
               (s * 0.5 + inner_half, base_y - stroke)], fill=square + (255,))
    return im.resize((size, size), Image.LANCZOS)


def logo_lockup(h):
    """Mark + CUBE CONSULTANTS wordmark, for the corner of every frame."""
    return hjoin([cube_mark(h), text_layer("CUBE CONSULTANTS", font("BebasNeue-Regular.ttf", int(h * 0.92)), WHITE)],
                 gap=int(h * 0.4))


def pill(text_layers, pad=(26, 10), fill=RED, outline=None):
    inner = hjoin(text_layers, gap=20)
    im = Image.new("RGBA", (inner.width + 2 * pad[0], inner.height + 2 * pad[1]), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((0, 0, im.width - 1, im.height - 1), fill=(fill + (255,)) if fill else None,
                outline=(outline + (255,)) if outline else None, width=3)
    im.alpha_composite(inner, (pad[0], pad[1]))
    return im


def studio_pill(studio, size=44):
    en = text_layer(studio.upper(), font("BebasNeue-Regular.ttf", size), WHITE)
    if STUDIO_AR.get(studio, studio) != studio:
        ar = text_layer(STUDIO_AR[studio], font("Tajawal-Bold.ttf", int(size * 0.8)), WHITE, arabic=True)
        dot = text_layer("·", font("BebasNeue-Regular.ttf", size), WHITE)
        return pill([en, dot, ar])
    return pill([en])


def opet_logo(out):
    """The OPET STUDIOS logo (brochure page 11) as a white-on-transparent RGBA layer, cached in out/_build/opet_logo.png:
    rendered from the vector PDF with pdftoppm (600 dpi, the logo's box) when the brochure is next to the project, else cut
    from the 1920 px page still (soft, but it is a faint watermark); None when neither is here (the text "OPET" is drawn)."""
    cache = os.path.join(out, "_build", "opet_logo.png")
    if os.path.exists(cache):
        return Image.open(cache).convert("RGBA")
    src = None
    if os.path.exists(BROCHURE_PDF) and shutil.which("pdftoppm"):
        with tempfile.TemporaryDirectory() as td:
            subprocess.run(["pdftoppm", "-f", "11", "-l", "11", "-r", "600", "-x", "392", "-y", "712", "-W", "1380", "-H", "492",
                            "-png", BROCHURE_PDF, os.path.join(td, "logo")], check=True, stdout=subprocess.DEVNULL)
            files = sorted(f for f in os.listdir(td) if f.endswith(".png"))
            if files:
                src = Image.open(os.path.join(td, files[0])).convert("L")
    if src is None and os.path.exists(BROCHURE_STILL):
        src = Image.open(BROCHURE_STILL).convert("L").crop((80, 205, 360, 305))
    if src is None:
        return None
    alpha = src.point(lambda v: 255 - v)                    # black ink on white -> opaque on transparent
    bbox = alpha.point(lambda v: 255 if v > 40 else 0).getbbox()
    if not bbox:
        return None
    alpha = alpha.crop(bbox)
    im = Image.new("RGBA", alpha.size, WHITE + (0,))
    im.putalpha(alpha)
    os.makedirs(os.path.dirname(cache), exist_ok=True)
    im.save(cache)
    return im


def prize_icon(kind, size, colour=WHITE):
    """A simple pictogram of the prize, drawn 4x oversampled: certificate (a sheet with text lines and a ribbon seal),
    medal (a disc with a star on a V ribbon), trophy (a cup with two handles on a stem), big_trophy (a wider, taller cup
    on a two-step base)."""
    s = size * 4
    im = Image.new("RGBA", (s, s), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    c = colour + (255,)
    hole = (0, 0, 0, 0)
    if kind == "certificate":
        d.rounded_rectangle((s * 0.10, s * 0.12, s * 0.90, s * 0.80), radius=s * 0.05, outline=c, width=int(s * 0.055))
        for i, (x0, x1) in enumerate(((0.26, 0.74), (0.26, 0.74), (0.26, 0.56))):
            y = s * (0.31 + i * 0.13)
            d.line((s * x0, y, s * x1, y), fill=c, width=int(s * 0.045))
        cx, cy, r = s * 0.74, s * 0.76, s * 0.12                 # the seal, bottom right, two tails
        d.polygon([(cx - r * 0.55, cy + r * 0.3), (cx - r * 0.95, s * 0.99), (cx - r * 0.1, s * 0.93)], fill=c)
        d.polygon([(cx + r * 0.55, cy + r * 0.3), (cx + r * 0.95, s * 0.99), (cx + r * 0.1, s * 0.93)], fill=c)
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=c)
        d.ellipse((cx - r * 0.45, cy - r * 0.45, cx + r * 0.45, cy + r * 0.45), fill=hole)
    elif kind == "medal":
        top = s * 0.03
        d.polygon([(s * 0.28, top), (s * 0.45, top), (s * 0.56, s * 0.52), (s * 0.40, s * 0.52)], fill=c)
        d.polygon([(s * 0.55, top), (s * 0.72, top), (s * 0.60, s * 0.52), (s * 0.44, s * 0.52)], fill=c)
        cx, cy, r = s * 0.5, s * 0.69, s * 0.27
        d.ellipse((cx - r, cy - r, cx + r, cy + r), fill=c)
        w = s * 0.06
        d.ellipse((cx - r + w, cy - r + w, cx + r - w, cy + r - w), fill=hole)
        pts = []
        for i in range(10):
            ang = math.radians(-90 + i * 36)
            rr = r * 0.6 if i % 2 == 0 else r * 0.27
            pts.append((cx + rr * math.cos(ang), cy + rr * math.sin(ang)))
        d.polygon(pts, fill=c)
    else:                                                        # trophy / big_trophy
        big = kind == "big_trophy"
        bw = s * (0.36 if big else 0.28)                         # half width of the rim
        top = s * (0.06 if big else 0.14)
        bot = s * 0.60
        d.polygon([(s * 0.5 - bw, top), (s * 0.5 + bw, top), (s * 0.5 + bw * 0.5, bot), (s * 0.5 - bw * 0.5, bot)], fill=c)
        d.ellipse((s * 0.5 - bw * 0.5, bot - s * 0.10, s * 0.5 + bw * 0.5, bot + s * 0.08), fill=c)
        hw = int(s * 0.055)
        d.arc((s * 0.5 - bw - s * 0.17, top + s * 0.03, s * 0.5 - bw + s * 0.09, top + s * 0.34), 90, 270, fill=c, width=hw)
        d.arc((s * 0.5 + bw - s * 0.09, top + s * 0.03, s * 0.5 + bw + s * 0.17, top + s * 0.34), 270, 90, fill=c, width=hw)
        d.rectangle((s * 0.455, bot, s * 0.545, s * 0.78), fill=c)
        d.rectangle((s * 0.32, s * 0.78, s * 0.68, s * 0.86), fill=c)
        if big:
            d.rectangle((s * 0.22, s * 0.86, s * 0.78, s * 0.96), fill=c)
        else:
            d.rectangle((s * 0.28, s * 0.86, s * 0.72, s * 0.92), fill=c)
    return im.resize((size, size), Image.LANCZOS)


def prize_badge(prize_en, prize_ar, max_w, size=50):
    """The prize badge under the name: the pictogram, "TROPHY + CERTIFICATE", a dot and the Arabic, in a charcoal pill
    with a red outline; shrunk until it fits max_w."""
    while True:
        layers = [prize_icon(PRIZE_ICON[prize_en], int(size * 1.5)),
                  text_layer(PRIZE_EN_SHORT[prize_en], font("BebasNeue-Regular.ttf", size), WHITE),
                  text_layer("·", font("BebasNeue-Regular.ttf", size), GREY),
                  text_layer(prize_ar, font("Tajawal-Bold.ttf", int(size * 0.84)), WHITE, arabic=True)]
        badge = pill(layers, pad=(26, 12), fill=DARKER, outline=RED)
        if badge.width <= max_w or size <= 30:
            return badge
        size = max(30, int(size * min(0.92, max_w / float(badge.width))))


def department_layer(studio, logo=None):
    """The department's identity behind a recipient frame: its full name letter-spaced along the top (OPET: the
    brochure's OPET STUDIOS logo, when `logo` is here) and its abbreviation huge and faint behind the photo disc, both in
    a pale version of its tint."""
    name, abbr, tint = DEPARTMENTS.get(studio, DEPARTMENTS["All departments"])
    pale = mix(tint, WHITE, 0.55)
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    if studio == "OPET" and logo is not None:
        title = logo.resize((int(logo.width * 100 / float(logo.height)), 100), Image.LANCZOS)
        tinted = Image.new("RGBA", title.size, pale + (0,))
        tinted.putalpha(title.split()[3])
        paste(layer, with_alpha(tinted, 0.6), 70, 80, "lm")
    else:
        title = text_layer("  ".join(name), font("BebasNeue-Regular.ttf", 60), pale)
        paste(layer, with_alpha(title, 0.42), 70, 78, "lm")
    big = fit_text(abbr, "BebasNeue-Regular.ttf", 900, 1200, pale)
    paste(layer, with_alpha(big, 0.12), 560, 540, "cm")
    return layer


def footer(base, alpha=0.75):
    """The small brand line bottom-left and the logo bottom-right on every frame."""
    tag = hjoin([text_layer("CUBE AWARDS 2026", font("BebasNeue-Regular.ttf", 40), GREY),
                 text_layer("·", font("BebasNeue-Regular.ttf", 40), GREY),
                 text_layer("تكريم فريق كيوب", font("Tajawal-Regular.ttf", 34), GREY, arabic=True)], gap=18)
    paste(base, with_alpha(tag, alpha), 70, 1012, "lm")
    paste(base, with_alpha(logo_lockup(46), alpha), W - 70, 1012, "rm")


# ----------------------------------------------------------------------------------------------- the scenes

class Scenes:
    """Pre-rendered static layers shared by every clip of one build (built once, inherited by the worker processes)."""

    def __init__(self, out=None):
        self.bg = gradient_bg()
        logo = opet_logo(out) if out else None
        # one tinted background with the department's identity per studio (the recipient clips)
        self.dept_bg = {}
        for studio, (_, _, tint) in DEPARTMENTS.items():
            bg = gradient_bg(tint)
            bg.alpha_composite(department_layer(studio, logo))
            self.dept_bg[studio] = bg
        self.disc_d = 620            # photo diameter
        self.ring_w = 10
        self.disc = self._disc_layers()

    def _disc_layers(self):
        D, rw = self.disc_d, self.ring_w
        ss = 4
        full = D + 2 * rw + 40
        mask = Image.new("L", (D * ss, D * ss), 0)
        ImageDraw.Draw(mask).ellipse((0, 0, D * ss - 1, D * ss - 1), fill=255)
        mask = mask.resize((D, D), Image.LANCZOS)
        ring = Image.new("RGBA", (full * ss, full * ss), (0, 0, 0, 0))
        d = ImageDraw.Draw(ring)
        c = full * ss / 2.0
        r = (D / 2.0 + rw) * ss
        d.ellipse((c - r, c - r, c + r, c + r), fill=RED + (255,))
        r2 = (D / 2.0) * ss
        d.ellipse((c - r2, c - r2, c + r2, c + r2), fill=(0, 0, 0, 0))
        ring = ring.resize((full, full), Image.LANCZOS)
        glow = Image.new("RGBA", (full, full), (0, 0, 0, 0))
        gd = ImageDraw.Draw(glow)
        r3 = D / 2.0 + rw + 6
        gd.ellipse((full / 2 - r3, full / 2 - r3, full / 2 + r3, full / 2 + r3), fill=WHITE + (70,))
        glow = glow.filter(ImageFilter.GaussianBlur(18))
        return {"mask": mask, "ring": ring, "glow": glow, "full": full}

    # ---- the award title card (clip phase 1 and card_*.mp4)
    def _card(self, ar, en, bg=None):
        """The common title card: the brand lines, the red band with the Arabic, the English under it."""
        im = (bg if bg is not None else self.bg).copy()
        d = ImageDraw.Draw(im)
        d.rectangle((0, 372, W, 708), fill=RED + (255,))
        paste(im, text_layer("تكريم فريق كيوب", font("Tajawal-Regular.ttf", 46), GREY, arabic=True), 960, 170, "cm")
        paste(im, text_layer("CUBE AWARDS 2026", font("BebasNeue-Regular.ttf", 84), WHITE), 960, 262, "cm")
        paste(im, fit_text(ar, "Tajawal-Bold.ttf", 190, 1700, WHITE, arabic=True), 960, 540, "cm")
        paste(im, fit_text(en.upper(), "BebasNeue-Regular.ttf", 110, 1700, WHITE), 960, 800, "cm")
        return im

    def title_card(self, award_id, studio=None, category=True, tinted=False):
        """The award card; with a studio and `tinted` (the first 2.5 s of a recipient clip) on the department's background."""
        a = dict(zip(("id", "en", "ar", "category"), next(x for x in AWARDS if x[0] == award_id)))
        im = self._card(a["ar"], a["en"], self.dept_bg.get(studio) if tinted else None)
        y = 900
        if category:
            paste(im, text_layer(a["category"].upper(), font("BebasNeue-Regular.ttf", 44), GREY), 960, y, "cm")
            y += 60
        if studio:
            paste(im, studio_pill(studio), 960, y + 10, "ct")
        footer(im)
        return im

    def tier_card(self, tier_id):
        """The prize-tier card ("Trophies · الدروع") with the tier's pictogram under the English name."""
        _, en, ar, _ = next(t for t in TIERS if t[0] == tier_id)
        im = self._card(ar, en)
        paste(im, prize_icon(TIER_ICON[tier_id], 110), 960, 920, "cm")
        footer(im)
        return im

    def title_frame(self, card, t, roll_secs=REVEAL_AT, loop=False):
        """The title card with the suspense roll: a white line racing along the band's lower edge."""
        im = card.copy()
        d = ImageDraw.Draw(im)
        if loop:                                            # cards: a sweep that keeps coming (period roll_secs)
            k = (t % roll_secs) / roll_secs
            x1 = int(W * smoothstep(k) * 1.25)
            x0 = max(0, x1 - 520)
            d.line((x0, 712, min(W, x1), 712), fill=WHITE + (235,), width=6)
        else:
            k = min(1.0, t / roll_secs)
            x1 = int(W * (k * k))
            d.line((0, 712, x1, 712), fill=WHITE + (235,), width=6)
            # three dots that fill up with the roll
            for i in range(3):
                on = k > (i + 1) / 4.0
                cx = 960 + (i - 1) * 46
                d.ellipse((cx - 9, 335, cx + 9, 353), fill=(WHITE + (255,)) if on else (WHITE + (60,)))
        return im

    # ---- the reveal (clip phase 2)
    def reveal_base(self, r):
        """The frame behind the photo: the department's tinted background and identity, the right column (studio tag,
        award, the name in Arabic and English, the prize badge, a rule, the award in Arabic) and the disc's glow."""
        im = self.dept_bg.get(r["studio"], self.bg).copy()
        rx, col_w = 1850, 900
        a = next(x for x in AWARDS if x[0] == r["award"])
        rule = Image.new("RGBA", (170, 5), RED + (255,))
        items = [  # (layer, gap below)
            (studio_pill(r["studio"]), 40),
            (text_layer(a[1].upper(), font("BebasNeue-Regular.ttf", 72), RED), 22),
            (wrap_fit(r["name_ar"], "Tajawal-Bold.ttf", 150, col_w, WHITE, arabic=True, min_single=100, min_size=80), 8),
            (fit_text(r["name_en"].upper(), "BebasNeue-Regular.ttf", 86, col_w, GREY, min_size=48), 30),
            (prize_badge(r["prize_en"], r["prize_ar"], col_w), 30),
            (rule, 26),
            (text_layer(a[2], font("Tajawal-Regular.ttf", 62), WHITE, arabic=True), 0),
        ]
        total = sum(l.height + g for l, g in items)
        y = max(100, 540 - total // 2)
        for layer, gap in items:
            paste(im, layer, rx, y, "rt")
            y += layer.height + gap
        # the glow behind the photo sits in the base (static)
        full = self.disc["full"]
        im.alpha_composite(self.disc["glow"], (560 - full // 2, 540 - full // 2))
        footer(im)
        return im

    def disc_frame(self, photo, zoom, alpha=1.0, scale=1.0):
        """The photo (RGB square) inside the ring at `zoom` (crop in), as RGBA; scaled by `scale` for the pop-in."""
        D, full = self.disc_d, self.disc["full"]
        side = int(photo.width / zoom)
        o = (photo.width - side) // 2
        ph = photo.crop((o, o, o + side, o + side)).resize((D, D), Image.BILINEAR)
        im = Image.new("RGBA", (full, full), (0, 0, 0, 0))
        im.paste(ph, ((full - D) // 2, (full - D) // 2), self.disc["mask"])
        im.alpha_composite(self.disc["ring"])
        if scale != 1.0:
            s = max(2, int(full * scale))
            im = im.resize((s, s), Image.BILINEAR)
        return with_alpha(im, alpha)

    def tbd_photo(self):
        """A charcoal disc with a big question mark, in place of the photo."""
        im = Image.new("RGB", (1080, 1080), DARKER)
        q = text_layer("?", font("BebasNeue-Regular.ttf", 760), WHITE)
        im.paste(q, (540 - q.width // 2, 540 - q.height // 2 + 10), q)
        return im

    # ---- intro / outro
    def intro_card(self):
        im = self.bg.copy()
        d = ImageDraw.Draw(im)
        d.rectangle((0, 300, W, 790), fill=RED + (255,))
        paste(im, logo_lockup(70), 960, 170, "cm")
        paste(im, text_layer("تكريم فريق كيوب", font("Tajawal-Bold.ttf", 210), WHITE, arabic=True), 960, 470, "cm")
        paste(im, text_layer("CUBE AWARDS 2026", font("BebasNeue-Regular.ttf", 150), WHITE), 960, 670, "cm")
        paste(im, text_layer("7 DECEMBER 2026  ·  CUBE CONSULTANTS", font("BebasNeue-Regular.ttf", 50), GREY), 960, 880, "cm")
        return im

    def outro_card(self):
        im = self.bg.copy()
        d = ImageDraw.Draw(im)
        d.rectangle((0, 330, W, 760), fill=RED + (255,))
        paste(im, text_layer("مبروك لكل الفريق", font("Tajawal-Bold.ttf", 230), WHITE, arabic=True), 960, 540, "cm")
        paste(im, text_layer("CONGRATULATIONS TO THE WHOLE TEAM", font("BebasNeue-Regular.ttf", 96), WHITE), 960, 860, "cm")
        paste(im, logo_lockup(70), 960, 170, "cm")
        footer(im)
        return im


def fade(im_rgb, k):
    """Frame dimmed towards black by (1-k)."""
    if k >= 1.0:
        return im_rgb
    return Image.blend(Image.new("RGB", im_rgb.size, (0, 0, 0)), im_rgb, k)


# ----------------------------------------------------------------------------------------------- audio & encoding

def mix_audio(parts, secs, out_wav, lufs=-16.0):
    """Mix sound parts into one normalised WAV (48 kHz stereo, ~lufs integrated, true peak <= -1.5 dBTP).
    parts: [(file, start_in_file, duration, delay_secs, fade_in, fade_out, gain_db), ...]"""
    cmd = ["ffmpeg", "-y", "-loglevel", "error"]
    fc = []
    for i, (f, start, dur, delay, fi, fo, gain) in enumerate(parts):
        cmd += ["-i", f]
        chain = "[%d:a]atrim=%.3f:%.3f,asetpts=PTS-STARTPTS,aformat=sample_rates=48000:channel_layouts=stereo" % (
            i, start, start + dur)
        if fi > 0:
            chain += ",afade=t=in:st=0:d=%.3f" % fi
        if fo > 0:
            chain += ",afade=t=out:st=%.3f:d=%.3f" % (dur - fo, fo)
        if gain:
            chain += ",volume=%.1fdB" % gain
        chain += ",adelay=%d|%d[a%d]" % (int(delay * 1000), int(delay * 1000), i)
        fc.append(chain)
    fc.append("".join("[a%d]" % i for i in range(len(parts))) +
              "amix=inputs=%d:normalize=0:duration=longest,apad,atrim=0:%.3f[mix]" % (len(parts), secs))
    with tempfile.TemporaryDirectory() as td:
        raw = os.path.join(td, "mix.wav")
        subprocess.run(cmd + ["-filter_complex", ";".join(fc), "-map", "[mix]", "-ar", "48000", "-ac", "2", raw],
                       check=True)
        meas = measure_loudness(raw, lufs)
        af = ("loudnorm=I=%.1f:TP=-1.5:LRA=20:measured_I=%s:measured_TP=%s:measured_LRA=%s:measured_thresh=%s:"
              "offset=%s:linear=true" % (lufs, meas["input_i"], meas["input_tp"], meas["input_lra"],
                                         meas["input_thresh"], meas["target_offset"]))
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", raw, "-af", af, "-ar", "48000", "-ac", "2",
                        out_wav], check=True)


def measure_loudness(path, lufs=-16.0):
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", path, "-af",
           "loudnorm=I=%.1f:TP=-1.5:LRA=20:print_format=json" % lufs, "-f", "null", "-"]
    out = subprocess.run(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True).stderr
    return json.loads(out[out.rfind("{"):out.rfind("}") + 1])


def encode(frames, out, audio_wav, crf=27):
    """Pipe RGB frames to ffmpeg -> H.264 yuv420p + AAC 96k MP4."""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    tmp = out + ".part.mp4"
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(FPS), "-i", "-", "-i", audio_wav,
           "-c:v", "libx264", "-preset", "medium", "-crf", str(crf), "-profile:v", "high", "-level", "4.1",
           "-pix_fmt", "yuv420p", "-threads", "4", "-movflags", "+faststart",
           "-c:a", "aac", "-b:a", "96k", "-ar", "48000", "-ac", "2", "-shortest", tmp]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    try:
        for fr in frames:
            p.stdin.write(fr.tobytes())
        p.stdin.close()
        if p.wait() != 0:
            raise RuntimeError("ffmpeg failed for %s" % out)
        os.replace(tmp, out)
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


# ----------------------------------------------------------------------------------------------- the jobs

SCENES = None       # built in the parent, inherited by forked workers


def photo_for(r, out):
    return os.path.join(out, "photos", os.path.basename(r["photo"]))


FACE_FRAC = 0.42          # the face's share of the crop height when the photo is big enough to zoom in
CROP_MIN = 420            # never crop below this many px (the disc is 620 px) nor below 60 % of the short side
CROP_PAD = 0.2            # a crops.tsv window may run past the image by this share of the short side (edge fill)
_CASCADES = None


def detect_face(im):
    """(x, y, w, h) of the main face in an RGB image, via OpenCV's Haar cascades (frontal alt2, then the default one,
    then profile), or None when cv2 is missing or nothing credible is found (tiny hits are false positives)."""
    global _CASCADES
    try:
        import cv2
        import numpy as np
    except ImportError:
        return None
    if _CASCADES is None:
        _CASCADES = []
        for f, min_frac in (("haarcascade_frontalface_alt2.xml", 0.10), ("haarcascade_frontalface_default.xml", 0.15),
                            ("haarcascade_profileface.xml", 0.15)):
            c = cv2.CascadeClassifier(os.path.join(cv2.data.haarcascades, f))
            if not c.empty():
                _CASCADES.append((c, min_frac))
    m = min(im.size)
    grey = cv2.equalizeHist(cv2.cvtColor(np.asarray(im), cv2.COLOR_RGB2GRAY))
    for c, min_frac in _CASCADES:
        faces = c.detectMultiScale(grey, scaleFactor=1.08, minNeighbors=5, minSize=(int(m * min_frac),) * 2)
        if len(faces):
            return tuple(int(v) for v in max(faces, key=lambda f: f[2] * f[3]))
    return None


def plain_window(size):
    """The old fixed crop: centre of a landscape, 12 % below the top of a portrait."""
    w, h = size
    side = min(w, h)
    return (w - side) // 2, int((h - side) * 0.12) if h > w else 0, side


def face_window(size, face):
    """The square crop (left, top, side) around a Haar face box in a w x h image, inside the image: the head (hair sits
    above the face box) in the middle, the side about fh / FACE_FRAC but never below CROP_MIN px / 60 % of the short
    side (the 620 px disc would be upscaled too much) nor above the short side."""
    w, h = size
    m = min(w, h)
    fx, fy, fw, fh = face
    cx, cy = fx + fw / 2.0, fy + 0.4 * fh
    side = min(m, max(int(round(fh / FACE_FRAC)), min(m, max(int(0.6 * m), CROP_MIN))))
    left = int(round(min(max(cx - side / 2.0, 0), w - side)))
    top = int(round(min(max(cy - side / 2.0, 0), h - side)))
    return left, top, side


def read_crops(out):
    """{name_en or order: (cx, cy, size)} from out/crops.tsv: hand-set crop windows that beat the face detector. The
    first column is the Name cell (survives a change of the call order) or the current order number. Fractions:
    centre x of the width, centre y of the height, side of the short side (<= 1; it may run CROP_PAD past the edges)."""
    path = os.path.join(out, "crops.tsv")
    crops = {}
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            for i, line in enumerate(f):
                parts = [p.strip() for p in line.rstrip("\n").split("\t")]
                if len(parts) < 4 or not parts[0] or parts[0].startswith("#") or (i == 0 and parts[0].lower() in ("order", "name_en", "name")):
                    continue
                try:
                    window = tuple(float(x) for x in parts[1:4])
                except ValueError:
                    continue
                crops[int(parts[0]) if parts[0].isdigit() else clean(parts[0]).lower()] = window
    return crops


def crop_for(crops, r):
    """The hand crop of recipient r (by name first, then by order), or None."""
    return crops.get(r["name_en"].lower()) or crops.get(r["order"])


def prep_photo(src, dst, crop=None):
    """Square, <= 1080 px, sRGB JPEG, framed on the face: `crop` = (cx, cy, size) fractions from crops.tsv wins, else
    the Haar face (face_window), else the old fixed crop. A hand window past the image edge (a head cut at the edge
    of a square source) is filled with a blurred, darkened extension of the edge. The file is only rewritten when the pixels change (the clip signatures use its
    mtime). Returns (w, h)."""
    im = Image.open(src)
    im = ImageOps.exif_transpose(im)
    icc = im.info.get("icc_profile")
    if icc:
        try:
            from PIL import ImageCms
            im = ImageCms.profileToProfile(im, ImageCms.ImageCmsProfile(io.BytesIO(icc)), ImageCms.createProfile("sRGB"),
                                           outputMode="RGB")
        except Exception:   # noqa: BLE001 - unusual profile: keep the pixels as they are
            im = im.convert("RGB")
    im = im.convert("RGB")
    w, h = im.size
    m = min(w, h)
    if crop:
        cx, cy, size = crop
        side = max(1, min(m, int(round(size * m))))
        pad = int(CROP_PAD * m)
        left = int(round(min(max(cx * w - side / 2.0, -pad), w - side + pad)))
        top = int(round(min(max(cy * h - side / 2.0, -pad), h - side + pad)))
    else:
        face = detect_face(im)
        left, top, side = face_window(im.size, face) if face else plain_window(im.size)
    if left < 0 or top < 0 or left + side > w or top + side > h:
        import numpy as np
        pl, pt = max(0, -left), max(0, -top)
        pr, pb = max(0, left + side - w), max(0, top + side - h)
        ext = Image.fromarray(np.pad(np.asarray(im), ((pt, pb), (pl, pr), (0, 0)), mode="edge"))
        ext = ext.crop((left + pl, top + pt, left + pl + side, top + pt + side))
        fill = ext.filter(ImageFilter.GaussianBlur(max(2, side // 24))).point(lambda v: int(v * 0.6))
        fill.paste(im.crop((max(0, left), max(0, top), min(w, left + side), min(h, top + side))), (pl, pt))
        im = fill
    else:
        im = im.crop((left, top, left + side, top + side))
    if side > 1080:
        im = im.resize((1080, 1080), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=90, optimize=True)
    data = buf.getvalue()
    if not (os.path.exists(dst) and open(dst, "rb").read() == data):
        with open(dst, "wb") as f:
            f.write(data)
    return im.size


def recipient_frames(r, out, sc):
    card = sc.title_card(r["award"], r["studio"], tinted=True)
    base = sc.reveal_base(r)
    photo = sc.tbd_photo() if r["tbd"] else Image.open(photo_for(r, out)).convert("RGB")
    if photo.width != photo.height:
        s = min(photo.size)
        photo = photo.crop((0, 0, s, s))
    card_rgb = card.convert("RGB")
    base_rgb = base.convert("RGB")
    n = int(CLIP_SECS * FPS)
    hold = CLIP_SECS - REVEAL_AT
    for i in range(n):
        t = i / float(FPS)
        if t < REVEAL_AT:
            fr = sc.title_frame(card, t).convert("RGB")
            yield fade(fr, t / 0.3) if t < 0.3 else fr
            continue
        u = t - REVEAL_AT
        fr = base_rgb if u >= 0.2 else Image.blend(card_rgb, base_rgb, u / 0.2)
        fr = fr.copy()
        zoom = 1.0 + 0.07 * (u / hold)
        k = smoothstep(u / 0.35)
        scale = 0.55 + 0.45 * ease_out_back(u / 0.55) if u < 0.55 else 1.0
        disc = sc.disc_frame(photo, zoom, alpha=k, scale=scale)
        fr.paste(disc, (560 - disc.width // 2, 540 - disc.height // 2), disc)
        yield fr


def render_recipient(args):
    r, out, sounds = args
    sc = SCENES
    dst = os.path.join(out, os.path.basename(r["clip"]))
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "a.wav")
        parts = [(sounds["drumroll"], 0.5, 5.4, 0.0, 0.1, 0.8, 0.0)]           # the crash lands at 2.5 s
        if r["tbd"]:
            parts.append((sounds["tension"], 1.0, 11.0, REVEAL_AT, 0.4, 4.0, -4.0))
        else:
            parts.append((sounds["applause"], 0.0, 6.0, REVEAL_AT, 0.1, 2.0, 0.0))
        mix_audio(parts, CLIP_SECS, wav)
        encode(recipient_frames(r, out, sc), dst, wav)
    return dst


def render_card(args):
    award_id, out, sounds = args
    sc = SCENES
    dst = os.path.join(out, "card_%s.mp4" % award_id)
    card = sc.title_card(award_id)
    n = int(CARD_SECS * FPS)

    def frames():
        for i in range(n):
            t = i / float(FPS)
            fr = sc.title_frame(card, t, loop=True).convert("RGB")
            k = min(t / 0.4, (CARD_SECS - t) / 0.6, 1.0)
            yield fade(fr, k)
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "a.wav")
        mix_audio([(sounds["tension"], 1.0, CARD_SECS, 0.0, 0.3, 2.5, 0.0)], CARD_SECS, wav)
        encode(frames(), dst, wav)
    return dst


def render_tier(args):
    """tier_<tier>.mp4: the tier card with the looping sweep, a drum roll (the crash at REVEAL_AT) and the tension bed."""
    tier_id, out, sounds = args
    sc = SCENES
    dst = os.path.join(out, "tier_%s.mp4" % tier_id)
    card = sc.tier_card(tier_id)
    n = int(TIER_SECS * FPS)

    def frames():
        for i in range(n):
            t = i / float(FPS)
            fr = sc.title_frame(card, t, loop=True).convert("RGB")
            k = min(t / 0.4, (TIER_SECS - t) / 0.6, 1.0)
            yield fade(fr, k)
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "a.wav")
        mix_audio([(sounds["drumroll"], 0.5, 5.4, 0.0, 0.1, 0.8, 0.0),
                   (sounds["tension"], 1.0, TIER_SECS - REVEAL_AT, REVEAL_AT, 0.5, 2.0, -5.0)], TIER_SECS, wav)
        encode(frames(), dst, wav)
    return dst


def render_intro_outro(args):
    which, out, sounds = args
    sc = SCENES
    dst = os.path.join(out, "%s.mp4" % which)
    secs = INTRO_SECS if which == "intro" else OUTRO_SECS
    card = (sc.intro_card() if which == "intro" else sc.outro_card()).convert("RGB")
    n = int(secs * FPS)

    def frames():
        for i in range(n):
            t = i / float(FPS)
            k = min(t / 1.0, (secs - t) / 1.0, 1.0)
            fr = card
            if which == "intro":                                   # a slow drift of a white sweep on the band
                fr = card.copy()
                d = ImageDraw.Draw(fr)
                x = int(((t / 3.0) % 1.0) * (W + 600)) - 600
                d.line((x, 794, x + 520, 794), fill=WHITE, width=6)
            yield fade(fr, k)
    with tempfile.TemporaryDirectory() as td:
        wav = os.path.join(td, "a.wav")
        if which == "intro":
            mix_audio([(sounds["tension"], 0.0, secs, 0.0, 0.5, 3.0, 0.0)], secs, wav)
        else:
            mix_audio([(sounds["applause_long"], 0.0, secs, 0.0, 0.2, 3.0, 0.0)], secs, wav)
        encode(frames(), dst, wav)
    return dst


def signature(*parts):
    h = hashlib.sha1()
    for p in parts:
        if isinstance(p, str) and os.path.exists(p):
            st = os.stat(p)
            h.update(("%s:%d:%d" % (p, st.st_size, int(st.st_mtime))).encode())
        else:
            h.update(json.dumps(p, sort_keys=True, ensure_ascii=False).encode())
    return h.hexdigest()


def up_to_date(out, name, sig, force):
    sigfile = os.path.join(out, "_build", name + ".sig")
    dst = os.path.join(out, name)
    if not force and os.path.exists(dst) and os.path.exists(sigfile) and open(sigfile).read().strip() == sig:
        return True
    return False


def mark_done(out, name, sig):
    os.makedirs(os.path.join(out, "_build"), exist_ok=True)
    with open(os.path.join(out, "_build", name + ".sig"), "w") as f:
        f.write(sig)


def parse_only(s):
    """'1,5-7,cards,tiers,intro' -> (set of orders or None, set of extras)."""
    if not s:
        return None, {"cards", "tiers", "intro", "outro"}
    orders, extras = set(), set()
    for tok in s.split(","):
        tok = tok.strip().lower()
        if not tok:
            continue
        if tok in ("cards", "tiers", "intro", "outro"):
            extras.add(tok)
        elif "-" in tok:
            a, b = tok.split("-", 1)
            orders.update(range(int(a), int(b) + 1))
        else:
            orders.add(int(tok))
    return orders, extras


def main():
    global SCENES, _FONT_DIR
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--xlsx", default=DEFAULT_XLSX)
    ap.add_argument("--photos", default=DEFAULT_PHOTOS)
    ap.add_argument("--out", default=DEFAULT_OUT)
    ap.add_argument("--only", default=None, help="recipient orders and/or cards,tiers,intro,outro: e.g. 1,5-7 or cards")
    ap.add_argument("--force", action="store_true", help="re-render everything")
    ap.add_argument("--jobs", type=int, default=max(1, min(6, (os.cpu_count() or 2) // 4)))
    ap.add_argument("--data-only", action="store_true", help="only awards.json, names_ar.tsv and the photos")
    a = ap.parse_args()

    out = os.path.abspath(a.out)
    os.makedirs(os.path.join(out, "photos"), exist_ok=True)
    rows = read_sheet(a.xlsx)
    tsv = os.path.join(out, "names_ar.tsv")
    recipients = build_recipients(rows, read_tsv(tsv), a.photos)
    if not os.path.exists(tsv):
        write_tsv(tsv, recipients)
        print("wrote %s (correct the Arabic there; it wins over the built-in table)" % tsv)
    data = awards_json(recipients)
    with open(os.path.join(out, "awards.json"), "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
        f.write("\n")
    print("awards.json: %d awards, %d recipients" % (len(data["awards"]), len(data["recipients"])))

    if Image is None:
        sys.exit("Pillow is needed for the photos and the clips (pip install pillow)")
    missing = [r["name_en"] for r in recipients if not r["tbd"] and not r["_src"]]
    if missing:
        sys.exit("no photo for: " + ", ".join(missing))
    orders, extras = parse_only(a.only)
    crops = read_crops(out)
    me = os.path.abspath(__file__)
    crops_path = os.path.join(out, "crops.tsv")
    crops_mtime = os.stat(crops_path).st_mtime if os.path.exists(crops_path) else 0   # an edited hand crop re-cuts its photo
    for r in recipients:
        if r["tbd"] or (orders is not None and r["order"] not in orders):
            continue
        dst = photo_for(r, out)
        crop = crop_for(crops, r)
        newer_than = max(os.stat(r["_src"]).st_mtime, os.stat(me).st_mtime, crops_mtime if crop else 0)
        if a.force or not os.path.exists(dst) or os.stat(dst).st_mtime < newer_than:
            size = prep_photo(r["_src"], dst, crop)
            print("photo %02d %s <- %s (%dx%d)%s" % (r["order"], os.path.basename(dst), os.path.basename(r["_src"]), *size,
                                                      " [crops.tsv]" if crop else ""))
    if a.data_only:
        return

    _FONT_DIR = ensure_fonts()
    if not HAVE_RAQM:
        print("WARNING: Pillow has no raqm: Arabic will be shaped by arabic_reshaper if installed", file=sys.stderr)
    sounds = ensure_sounds(out)
    SCENES = Scenes(out)
    jobs = []
    for r in recipients:
        if orders is not None and r["order"] not in orders:
            continue
        name = os.path.basename(r["clip"])
        sig = signature(BUILD_VERSION, {k: v for k, v in r.items() if not k.startswith("_")},
                        photo_for(r, out) if not r["tbd"] else "", *sorted(sounds.values()))
        if up_to_date(out, name, sig, a.force):
            continue
        jobs.append((render_recipient, (r, out, sounds), name, sig))
    if "cards" in extras:
        for aw in AWARD_IDS:
            name = "card_%s.mp4" % aw
            sig = signature(BUILD_VERSION, aw, CARD_SECS, *sorted(sounds.values()))
            if not up_to_date(out, name, sig, a.force):
                jobs.append((render_card, (aw, out, sounds), name, sig))
    if "tiers" in extras:
        for tier in TIER_IDS:
            name = "tier_%s.mp4" % tier
            sig = signature(BUILD_VERSION, tier, TIER_SECS, *sorted(sounds.values()))
            if not up_to_date(out, name, sig, a.force):
                jobs.append((render_tier, (tier, out, sounds), name, sig))
    for which in ("intro", "outro"):
        if which in extras:
            name = which + ".mp4"
            sig = signature(BUILD_VERSION, which, INTRO_SECS, OUTRO_SECS, *sorted(sounds.values()))
            if not up_to_date(out, name, sig, a.force):
                jobs.append((render_intro_outro, (which, out, sounds), name, sig))
    print("%d clip(s) to render with %d worker(s)" % (len(jobs), a.jobs))
    if jobs:
        with Pool(a.jobs) as pool:
            for (fn, args, name, sig), dst in zip(jobs, pool.imap(_run, [(fn, args) for fn, args, _, _ in jobs])):
                mark_done(out, name, sig)
                print("  %s  %.1f MB" % (os.path.basename(dst), os.path.getsize(dst) / 1e6))
    total = 0
    for dp, dn, fn in os.walk(out):
        dn[:] = [d for d in dn if not d.startswith(("_", "."))]        # q_tv.py _sync skips _build/, _fonts/
        total += sum(os.path.getsize(os.path.join(dp, f)) for f in fn)
    print("tv_media/awards total (what the robot syncs): %.1f MB" % (total / 1e6))


def _run(job):
    fn, args = job
    return fn(args)


if __name__ == "__main__":
    main()
