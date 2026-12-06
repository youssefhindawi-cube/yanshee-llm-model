"""The awards-ceremony data: tv_media/awards/awards.json (what q_yanshee.py codes against), the clips it points to,
the names_ar.tsv override and the prize mapping of scripts/build_awards_media.py. No rendering here.

    PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_awards_data.py
"""
import json
import os
import re
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_awards_media as B  # noqa: E402

MEDIA = os.path.join(ROOT, "tv_media")
JSON_PATH = os.path.join(MEDIA, "awards", "awards.json")
XLSX = B.DEFAULT_XLSX

AWARD_ORDER = ["spark", "pillar", "compass", "rising_line", "first_light", "lighthouse", "keystone", "frame"]
COUNTS = {"spark": 8, "pillar": 12, "compass": 8, "rising_line": 16, "first_light": 6, "lighthouse": 11,
          "keystone": 1, "frame": 1}
TIER_ORDER = ["certificate", "medal", "trophy", "big_trophy", "stage"]
TIER_COUNTS = {"certificate": 19, "medal": 13, "trophy": 23, "big_trophy": 6, "stage": 2}
TIER_NAMES = {"certificate": ("Certificates", "شهادات التقدير"), "medal": ("Medals", "الميداليات"), "trophy": ("Trophies", "الدروع"),
              "big_trophy": ("Big trophies", "الكؤوس"), "stage": ("Announced on stage", "يُعلن على المسرح")}
STUDIOS = ["CDS", "CTS", "OPET", "Management", "Finance", "Site", "Admin", "IT", "All departments"]
RECIPIENT_KEYS = {"order", "sheet_no", "tier", "tier_en", "tier_ar", "award", "studio", "name_en", "name_ar", "prize_en",
                  "prize_ar", "note_en", "note_ar", "photo", "clip", "tbd"}
ARABIC = re.compile(r"^[ء-يً-ْٰ ]+$")   # letters, harakat, spaces


@pytest.fixture(scope="module")
def data():
    if not os.path.exists(JSON_PATH):
        pytest.skip("tv_media/awards/awards.json not built (python3 scripts/build_awards_media.py --data-only)")
    with open(JSON_PATH, encoding="utf-8") as f:
        return json.load(f)


# ----------------------------------------------------------------------------------------------- the JSON

def test_schema_top_level(data):
    assert data["version"] == 2
    assert set(data) == {"version", "tiers", "awards", "recipients"}


def test_five_tiers_in_order(data):
    assert [t["id"] for t in data["tiers"]] == TIER_ORDER
    for t in data["tiers"]:
        assert set(t) == {"id", "en", "ar", "card"}
        assert (t["en"], t["ar"]) == TIER_NAMES[t["id"]]
        assert t["card"] == "awards/tier_%s.mp4" % t["id"]


def test_eight_awards_in_order(data):
    assert [a["id"] for a in data["awards"]] == AWARD_ORDER
    for a in data["awards"]:
        assert set(a) == {"id", "en", "ar", "category", "card"}
        assert a["en"].startswith("The ") and a["en"].endswith(" Award")
        assert a["ar"].startswith("جائزة ")
        assert a["category"] in ("Individual", "Managers", "Best department achievement", "Best department film")
        assert a["card"] == "awards/card_%s.mp4" % a["id"]


def test_63_recipients_with_the_keys(data):
    rs = data["recipients"]
    assert len(rs) == 63                                      # 52 + two Finance (6 Dec) + four Site, four Admin, one IT (7 Dec 2026)
    assert [r["order"] for r in rs] == list(range(1, 64))
    for r in rs:
        assert set(r) == RECIPIENT_KEYS, r
        assert r["award"] in AWARD_ORDER and r["studio"] in STUDIOS
        assert r["tier"] in TIER_ORDER and (r["tier_en"], r["tier_ar"]) == TIER_NAMES[r["tier"]]
        assert r["tier"] == ("stage" if r["tbd"] else B.TIER_BY_PRIZE[r["prize_en"]])
        assert isinstance(r["tbd"], bool)
        assert r["sheet_no"] is None or isinstance(r["sheet_no"], int)
        assert r["prize_en"] in B.PRIZE_AR and r["prize_ar"] == B.PRIZE_AR[r["prize_en"]]
        assert r["clip"].startswith("awards/%02d_" % r["order"]) and r["clip"].endswith(".mp4")


def test_counts_per_award_and_tier(data):
    got, tiers = {}, {}
    for r in data["recipients"]:
        got[r["award"]] = got.get(r["award"], 0) + 1
        tiers[r["tier"]] = tiers.get(r["tier"], 0) + 1
    assert got == COUNTS and tiers == TIER_COUNTS


def test_order_is_tier_then_award_then_studio_then_sheet(data):
    keys = [(TIER_ORDER.index(r["tier"]), AWARD_ORDER.index(r["award"]), STUDIOS.index(r["studio"])) for r in data["recipients"]]
    assert keys == sorted(keys)
    # the tiers in the ceremony: certificates (first_light, then the two Lighthouse certificates), medals (compass, rising_line),
    # trophies (spark, pillar, the three Lighthouse trophies), the six Lighthouse big trophies, the two announced on stage
    groups = []
    for r in data["recipients"]:
        if not groups or groups[-1][0] != (r["tier"], r["award"]):
            groups.append([(r["tier"], r["award"]), 0])
        groups[-1][1] += 1
    assert groups == [[("certificate", "rising_line"), 11], [("certificate", "first_light"), 6], [("certificate", "lighthouse"), 2], [("medal", "compass"), 8],
                      [("medal", "rising_line"), 5], [("trophy", "spark"), 8], [("trophy", "pillar"), 12], [("trophy", "lighthouse"), 3],
                      [("big_trophy", "lighthouse"), 6], [("stage", "keystone"), 1], [("stage", "frame"), 1]]
    # inside one (tier, award, studio) group the numbered sheet rows keep their order; unnumbered rows come last
    groups = {}
    for r in data["recipients"]:
        groups.setdefault((r["tier"], r["award"], r["studio"]), []).append(r["sheet_no"])
    for nos in groups.values():
        numbered = [n for n in nos if n is not None]
        assert numbered == sorted(numbered)
        assert nos == numbered + [None] * (len(nos) - len(numbered))


def test_tbd_rows_are_last(data):
    rs = data["recipients"]
    assert [r["award"] for r in rs if r["tbd"]] == ["keystone", "frame"]
    assert [r["order"] for r in rs if r["tbd"]] == [62, 63]
    for r in rs:
        if r["tbd"]:
            assert r["name_en"] == "Winner to be announced"
            assert r["name_ar"] == "الفائز يُعلن على المسرح"
            assert r["photo"] == ""
            assert r["note_ar"]
        else:
            assert r["photo"] == "awards/photos/%02d.jpg" % r["order"]


def test_arabic_names_are_arabic(data):
    for r in data["recipients"]:
        assert ARABIC.match(r["name_ar"]), (r["name_en"], r["name_ar"])
        assert r["name_ar"] != r["name_en"]


def test_notes_translated(data):
    noted = [r for r in data["recipients"] if r["note_en"]]
    assert len(noted) == 10                       # 8 OPET people + the 2 company-wide awards
    for r in noted:
        assert r["note_ar"] and re.search(r"[ء-ي]", r["note_ar"]), r["name_en"]
        assert r["studio"] in ("OPET", "All departments")


def test_photos_and_clips_exist(data):
    for r in data["recipients"]:
        clip = os.path.join(MEDIA, r["clip"])
        assert os.path.isfile(clip), clip
        if not r["tbd"]:
            assert os.path.isfile(os.path.join(MEDIA, r["photo"])), r["photo"]
    for a in data["awards"] + data["tiers"]:
        assert os.path.isfile(os.path.join(MEDIA, a["card"])), a["card"]
    for extra in ("intro.mp4", "outro.mp4", "sounds/README.md", "names_ar.tsv"):
        assert os.path.isfile(os.path.join(MEDIA, "awards", extra)), extra


def test_photos_are_square_srgb_and_small(data):
    PIL = pytest.importorskip("PIL.Image")
    for r in data["recipients"]:
        if r["tbd"]:
            continue
        im = PIL.open(os.path.join(MEDIA, r["photo"]))
        assert im.width == im.height <= 1080, r["photo"]
        assert im.mode == "RGB" and not im.info.get("icc_profile"), r["photo"]


def test_total_size_fits_the_robot():
    out = os.path.join(MEDIA, "awards")
    if not os.path.isdir(out):
        pytest.skip("not built")
    total = 0
    for dp, dn, fn in os.walk(out):
        dn[:] = [d for d in dn if not d.startswith(("_", "."))]     # q_tv.py _sync skips these
        total += sum(os.path.getsize(os.path.join(dp, f)) for f in fn)
    assert total <= 150e6, "%.1f MB" % (total / 1e6)


# ----------------------------------------------------------------------------------------------- the build logic

def test_prize_mapping():
    assert B.PRIZE_AR == {
        "Trophy + Certificate": "درع وشهادة",
        "Medal + Certificate": "ميدالية وشهادة",
        "Certificate": "شهادة تقدير",
        "Big trophy (كأس) + Certificate": "كأس وشهادة",
        "Big trophy (كأس) + Board mega certificate": "كأس وشهادة كبرى",
    }
    assert set(B.PRIZE_EN_SHORT) == set(B.PRIZE_AR) == set(B.PRIZE_ICON) == set(B.TIER_BY_PRIZE)
    assert B.TIER_IDS == TIER_ORDER and B.TIER_BY_PRIZE["Certificate"] == "certificate" and B.TIER_BY_PRIZE["Big trophy (كأس) + Certificate"] == "big_trophy"
    assert set(B.DEPARTMENTS) == set(STUDIOS)


def _rows():
    return [
        {"#": 1, "Studio / Group": "CTS", "Award": "The Pillar Award", "Name": " Sara Samir Ahmed ",
         "Prize": "Trophy + Certificate", "Notes": None},
        {"#": 2, "Studio / Group": "CDS", "Award": "The Spark Award", "Name": "Mariam Shrief Ramadan",
         "Prize": "Medal + Certificate", "Notes": None},
        {"#": 3, "Studio / Group": "OPET", "Award": "The Spark Award", "Name": "Karim Mohamed Mohamed ",
         "Prize": "Certificate", "Notes": "leads Red Hills and delivered it a week early."},
        {"#": None, "Studio / Group": "All departments", "Award": "The Frame Award", "Name": "Winner to be announced",
         "Prize": "Big trophy (كأس) + Board mega certificate", "Notes": "One award for the whole company"},
    ]


def test_build_recipients_orders_and_translates():
    rs = B.build_recipients(_rows())
    # tier first (certificate, medal, trophy, stage), the award and the studio inside it
    assert [r["name_en"] for r in rs] == ["Karim Mohamed Mohamed", "Mariam Shrief Ramadan", "Sara Samir Ahmed",
                                          "Winner to be announced"]
    assert [r["tier"] for r in rs] == ["certificate", "medal", "trophy", "stage"]
    assert [r["order"] for r in rs] == [1, 2, 3, 4]
    assert rs[1]["name_ar"] == "مريم شريف رمضان" and rs[1]["prize_ar"] == "ميدالية وشهادة" and rs[1]["tier_ar"] == "الميداليات"
    assert rs[0]["note_ar"].startswith("محمود")          # the sheet's note text decides, not the name
    assert rs[2]["sheet_no"] == 1 and rs[2]["clip"] == "awards/03_sara_samir_ahmed.mp4" and rs[2]["tier_en"] == "Trophies"
    assert rs[3]["tbd"] and rs[3]["sheet_no"] is None and rs[3]["photo"] == "" and rs[3]["clip"] == "awards/04_tbd_frame.mp4"
    assert B.awards_json(rs)["recipients"][0]["photo"] == "awards/photos/01.jpg"
    assert [t["id"] for t in B.awards_json(rs)["tiers"]] == TIER_ORDER
    # two awards in one tier keep the AWARDS order; the same award in two tiers is split (the Lighthouse case)
    rows = _rows() + [{"#": 5, "Studio / Group": "CDS", "Award": "The Spark Award", "Name": "Youssef Emad", "Prize": "Trophy + Certificate", "Notes": None}]
    assert [(r["tier"], r["award"]) for r in B.build_recipients(rows)] == [("certificate", "spark"), ("medal", "spark"), ("trophy", "spark"),
                                                                           ("trophy", "pillar"), ("stage", "frame")]


def test_tsv_override_wins(tmp_path):
    tsv = tmp_path / "names_ar.tsv"
    tsv.write_text("name_en\tname_ar\tnote_ar\n"
                   "Sara Samir Ahmed\tسارا سمير أحمد\t\n"
                   "Karim Mohamed Mohamed\t\tكريم بطل ريد هيلز.\n"
                   "# a comment line\n", encoding="utf-8")
    table = B.read_tsv(str(tsv))
    assert table == {"Sara Samir Ahmed": ("سارا سمير أحمد", ""), "Karim Mohamed Mohamed": ("", "كريم بطل ريد هيلز.")}
    rs = {r["name_en"]: r for r in B.build_recipients(_rows(), table)}
    assert rs["Sara Samir Ahmed"]["name_ar"] == "سارا سمير أحمد"                 # TSV name wins
    assert rs["Karim Mohamed Mohamed"]["name_ar"] == "كريم محمد محمد"            # empty TSV cell: built-in table
    assert rs["Karim Mohamed Mohamed"]["note_ar"] == "كريم بطل ريد هيلز."        # TSV note wins
    assert rs["Mariam Shrief Ramadan"]["name_ar"] == "مريم شريف رمضان"          # not in the TSV: built-in table
    assert B.read_tsv(str(tmp_path / "missing.tsv")) == {}


def test_write_tsv_round_trip(tmp_path):
    rs = B.build_recipients(_rows())
    p = tmp_path / "names_ar.tsv"
    B.write_tsv(str(p), rs)
    table = B.read_tsv(str(p))
    assert set(table) == {r["name_en"] for r in rs}
    assert table["Karim Mohamed Mohamed"] == ("كريم محمد محمد", rs[0]["note_ar"])


@pytest.mark.skipif(not os.path.exists(XLSX), reason="the recipients spreadsheet is not on this machine")
def test_sheet_matches_the_json(data):
    rows = B.read_sheet(XLSX)
    assert len(rows) == 63
    fresh = B.awards_json(B.build_recipients(rows, B.read_tsv(os.path.join(MEDIA, "awards", "names_ar.tsv"))))
    assert fresh["recipients"] == data["recipients"]
    assert fresh["awards"] == data["awards"]
    for name in B.NAMES_AR:
        assert ARABIC.match(B.NAMES_AR[name]), name
