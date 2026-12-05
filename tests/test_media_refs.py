# -*- coding: utf-8 -*-
"""Every TV file the two brains refer to (TV column cells and [[slide:...]] markers) exists under tv_media/ in a folder
the robot sync copies (not under _all/ or another "_" / "." work folder), and the trimmed media set is what the robot
should get: MP4 pages only, no page stills, and nothing a brain does not use. tv_media/_all/ keeps the rest.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_media_refs.py"""
import io
import os
import re
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import q_yanshee  # noqa: E402

MEDIA = os.path.join(ROOT, "tv_media")
BRAINS = [os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md"), os.path.join(ROOT, "Q_Brain_Brief_Yanshee.md")]
MARKER = re.compile(r"\[\[slide:([^\]]+)\]\]")
PAGE = re.compile(r"^(alex|cube)_p\d\d\.(mp4|png)$")
ALWAYS = ["welcome.mp4", "founder.mp4"]      # the greeting and founder rows' clips (their .png stills are tracked too)


def referenced(paths=BRAINS):
    """{relative path under tv_media/: where it is used} from the TV cells and slide markers of the brains."""
    refs = {}
    for path in paths:
        rules, _ = q_yanshee.load_brain(path)
        for r in rules:
            tv = r.get("tv", "")
            if tv and tv not in ("stop", "off"):
                refs.setdefault(tv.split()[0], []).append((os.path.basename(path), r["title"]))   # "x.mp4 loop" -> x.mp4
            for m in MARKER.findall(r["answer"]):
                refs.setdefault(m.strip(), []).append((os.path.basename(path), r["title"]))
    return refs


def test_brains_reference_media():
    refs = referenced()
    assert len(refs) >= 80, len(refs)
    assert set(ALWAYS) <= set(refs)
    assert any(k.startswith("alex/") for k in refs) and any(k.startswith("cube/") for k in refs)


@pytest.mark.parametrize("rel", sorted(referenced()))
def test_referenced_file_exists_where_the_robot_sync_finds_it(rel):
    assert "\\" not in rel and not rel.startswith("/"), rel
    parts = rel.split("/")
    assert not any(p.startswith(("_", ".")) for p in parts), "work folder, not copied to the robot: " + rel
    assert os.path.splitext(rel)[1].lower() in (".mp4", ".png", ".jpg", ".jpeg"), rel
    assert os.path.isfile(os.path.join(MEDIA, rel)), "missing: tv_media/" + rel


def test_robot_media_set_is_trimmed():
    """alex/ and cube/ hold only the pages a brain uses (as .mp4) plus the key_* clips and the manifest."""
    refs = referenced()
    for sub in ("alex", "cube"):
        for name in os.listdir(os.path.join(MEDIA, sub)):
            if PAGE.match(name):
                assert name.endswith(".mp4"), "page still should live in tv_media/_all/: %s/%s" % (sub, name)
                assert sub + "/" + name in refs, "unreferenced page should live in tv_media/_all/: %s/%s" % (sub, name)
            else:
                assert name.startswith("key_") or name == "manifest.md", "%s/%s" % (sub, name)
    for name in os.listdir(MEDIA):
        assert name.startswith(("_", ".")) or os.path.isdir(os.path.join(MEDIA, name)) or name in (
            "welcome.mp4", "welcome.png", "founder.mp4", "founder.png", "founder_src.jpeg",
            "q_identity.mp4", "q_finale.mp4"), name


def test_gitignore_keeps_the_archive_and_stills_out():
    with io.open(os.path.join(ROOT, ".gitignore"), encoding="utf-8") as f:
        rules = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    assert "tv_media/_all/" in rules
    assert "tv_media/**/*.png" in rules
    assert "!tv_media/welcome.png" in rules and "!tv_media/founder.png" in rules


SHOW = {"welcome.mp4": (12.0, False), "q_identity.mp4": (60.0, False), "q_finale.mp4": (75.0, True)}   # secs, has music


def ffprobe(path):
    import json
    import shutil
    import subprocess
    if not shutil.which("ffprobe"):
        pytest.skip("ffprobe is not installed")
    out = subprocess.check_output(["ffprobe", "-v", "error", "-show_streams", "-show_format", "-of", "json", path])
    return json.loads(out.decode())


@pytest.mark.parametrize("name", sorted(SHOW))
def test_show_clips_are_tv_ready(name):
    """The 7 Dec ceremony clips (scripts/build_tv_media.py --scene all): H.264 1920x1080, the planned length, and the
    finale carries its music track (AAC)."""
    secs, music = SHOW[name]
    path = os.path.join(MEDIA, name)
    assert os.path.isfile(path), "missing: tv_media/%s (python3 scripts/build_tv_media.py --scene all)" % name
    info = ffprobe(path)
    video = [s for s in info["streams"] if s["codec_type"] == "video"]
    audio = [s for s in info["streams"] if s["codec_type"] == "audio"]
    assert video and video[0]["codec_name"] == "h264" and (video[0]["width"], video[0]["height"]) == (1920, 1080)
    assert abs(float(info["format"]["duration"]) - secs) < 0.5, info["format"]["duration"]
    assert bool(audio) == music, "audio streams: %d" % len(audio)
    if music:
        assert audio[0]["codec_name"] == "aac"


def test_finale_music_is_documented():
    """The music source and licence (free use at a public event, no attribution) are on record next to the file."""
    folder = os.path.join(MEDIA, "music")
    with io.open(os.path.join(folder, "README.md"), encoding="utf-8") as f:
        text = f.read()
    assert "Licence" in text and "https://" in text
    assert any(n.lower().endswith((".mp3", ".wav")) for n in os.listdir(folder)), os.listdir(folder)
