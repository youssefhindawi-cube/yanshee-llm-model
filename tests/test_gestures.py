# -*- coding: utf-8 -*-
"""The gesture layer against the fake Yanshee REST server (yanshee_sim/tests/fake_robot.py), never a real robot.

    python3 -m pytest tests/test_gestures.py -v

The fake robot is started as a subprocess on a free port. It is looked for next to this repo
(../yanshee_sim/tests/fake_robot.py); FAKE_ROBOT=/path/to/fake_robot.py overrides. Without it the server tests are skipped.
"""
import json
import os
import socket
import subprocess
import sys
import time
import urllib.request

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import q_gestures  # noqa: E402
from q_gestures import (ALLOWED, ARMS, CLAP_APART, CLAP_DOWN, CLAP_LOWERING, CLAP_MS, CLAP_RAISE_MS, CLAP_RAISED,  # noqa: E402
                        CLAP_TOGETHER, CLAPS_PER_BURST, REST_MS, REST_POSE, Gestures, parse_cell, plan, row_kind)

def _find_fake():
    """../yanshee_sim/tests/fake_robot.py from this repo (or from a worktree inside it), unless FAKE_ROBOT says where."""
    if os.environ.get("FAKE_ROBOT"):
        return os.environ["FAKE_ROBOT"]
    d = ROOT
    for _ in range(6):
        d = os.path.dirname(d)
        p = os.path.join(d, "yanshee_sim", "tests", "fake_robot.py")
        if os.path.isfile(p):
            return p
    return os.path.join(os.path.dirname(ROOT), "yanshee_sim", "tests", "fake_robot.py")


FAKE = _find_fake()
MOTION_LIST = os.path.join(os.path.dirname(FAKE), "data", "motion_list_real.json")
GREETING, CLOSING, TALK, WAKE = "Greeting · تحية", "Closing · ختام", "Vision · الرؤية", "Wake · يا كيو"
SHORT = "إحنا شايفين المباني بتتكلم مع الناس"                                   # 6 words: ~2.7 s of gesture
LONG = " ".join(["كلمة"] * 40)                                                   # 40 words: ~18 s
LEGS = ("RightHipLR", "RightHipFB", "RightKneeFlex", "RightAnkleFB", "RightAnkleUD",
        "LeftHipLR", "LeftHipFB", "LeftKneeFlex", "LeftAnkleFB", "LeftAnkleUD")
REST = [REST_POSE[n] for n in ARMS + ("NeckLR",)]                                # [90, 140, 165, 90, 40, 15, 90]
RAISED = {"RightShoulderFlex": 60, "RightElbowFlex": 90, "LeftShoulderFlex": 120, "LeftElbowFlex": 90, "NeckLR": 120}


def free_port():
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def rest(addr, method, path, body=None):
    req = urllib.request.Request("http://%s/v1/%s" % (addr, path), method=method,
                                 data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=3) as r:
        return json.loads(r.read().decode())


def motion(addr):
    return rest(addr, "GET", "motions")["data"]


def angles(addr, *names):
    d = rest(addr, "GET", "servos/angles?" + "&".join("names=" + n for n in names))["data"]
    return [d[n] for n in names]


def raise_arms(addr):
    """Put the fake robot's arms up and the head aside, as a gesture interrupted half-way leaves them (checked on servos the
    fake does not wiggle while a motion plays: it adds a sine to the two ShoulderFlex servos to show activity)."""
    assert rest(addr, "PUT", "servos/angles", {"angles": RAISED, "runtime": 200})["code"] == 0
    time.sleep(0.3)
    assert angles(addr, "RightElbowFlex", "NeckLR") == [90, 120]


def pose(addr):
    return angles(addr, *(ARMS + ("NeckLR",)))


def until(cond, timeout, step=0.05):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(step)
    return cond()


@pytest.fixture(scope="module")
def fake():
    if not os.path.isfile(FAKE):
        pytest.skip("fake robot not found at %s (set FAKE_ROBOT)" % FAKE)
    port = free_port()
    proc = subprocess.Popen([sys.executable, FAKE, "--port", str(port), "--motion-seconds", "3"],
                            cwd=os.path.dirname(os.path.dirname(FAKE)), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    addr = "127.0.0.1:%d" % port
    try:
        def up():
            try:
                return rest(addr, "GET", "motions")["code"] == 0
            except Exception:
                return False
        assert until(up, 10, 0.1), "fake robot did not start"
        yield addr
    finally:
        proc.terminate()
        proc.wait(5)


@pytest.fixture
def g(fake):
    lines = []
    gest = Gestures(log=lines.append).start(fake)
    gest.lines = lines
    assert until(lambda: motion(fake)["status"] == "idle", 6)      # the previous test's motion has ended
    yield gest
    gest.stop(hard=True)
    gest.wait(10)


# ---------------------------------------------------------------- choosing (no robot needed)
def test_kinds_and_defaults():
    assert row_kind(GREETING) == "greeting" and row_kind(CLOSING) == "goodbye"
    assert row_kind(WAKE) == "wake" and row_kind(TALK) == "talk" and row_kind("Fallback · رد افتراضي") == "talk"
    assert plan(GREETING, "hi")[1] == [("motion", "wave", "both", 1)]
    assert plan(CLOSING, "bye")[1] == [("motion", "bow", "", 1)]
    assert plan(WAKE, "")[1][0][0] == "look"
    label, steps, note = plan(TALK, LONG)
    assert label == "talk" and steps[0][0] == "talk" and 15 <= steps[0][1] <= 20 and note.startswith("gesture: head turns")
    assert plan(TALK, "")[1][0][1] == q_gestures.TALK_MIN_S


def test_cell_grammar():
    assert parse_cell("") is None and parse_cell("-") is None
    assert parse_cell("none") == {"none": True} and parse_cell("لا") == {"none": True}
    assert parse_cell("wave") == {"motion": "wave", "direction": "both", "repeat": 1}
    assert parse_cell("wave right") == {"motion": "wave", "direction": "right", "repeat": 1}
    assert parse_cell("bow") == {"motion": "bow", "direction": "", "repeat": 1}
    assert parse_cell("hug") == {"motion": "Hug", "direction": "", "repeat": 1}
    assert parse_cell("RaiseRightHand") == {"motion": "RaiseRightHand", "direction": "", "repeat": 1}
    assert parse_cell("h_wave_r x2") == {"motion": "H_Wave_R", "direction": "", "repeat": 2}
    assert parse_cell("head left") == {"motion": "head", "direction": "left", "repeat": 1}
    assert parse_cell("look") == {"plan": "look"} and parse_cell("talk") == {"plan": "talk"}
    assert plan(GREETING, "", "none")[1] == []
    assert plan(TALK, "x", "bow")[1] == [("motion", "bow", "", 1)]


def test_leg_motions_are_refused_whatever_the_cell_says():
    for cell in ("TurnLeft", "walk", "walk forward", "Forward", "OneStepForward", "crouch", "bend left", "turn around",
                 "WakaWaka", "PushUp", "GetUp", "Football_LKick", "Shutdown", "F_MoveF_A", "Track_TurnR"):
        assert parse_cell(cell) == {"refused": cell.split(" x")[0] if not cell.endswith(("left", "forward")) else cell.rsplit(" ", 1)[0]}, cell
        label, steps, note = plan(GREETING, "hi", cell)
        assert steps == [("motion", "wave", "both", 1)] and "refused" in note, cell
    if os.path.isfile(MOTION_LIST):           # every motion of the real robot that is not an upper-body one is refused
        with open(MOTION_LIST, encoding="utf-8") as f:
            names = json.load(f)
        refused = [n for n in names if n.lower() not in ALLOWED]
        assert all(parse_cell(n).get("refused") for n in refused)         # ("knee right" is refused as "knee")
        assert len(refused) > 100 and "TurnLeft" in refused and "RaiseRightHand" not in refused


def test_servo_moves_never_touch_the_legs():
    sent = []
    gest = Gestures(log=lambda m: None)
    gest._rest = lambda method, path, body=None, params=None: sent.append((method, path, body)) or {"code": 0, "data": {}}
    gest._angles({"NeckLR": 200, "RightKneeFlex": 0, "LeftHipFB": 10, "RightElbowFlex": -5}, 100)
    assert sent == [("PUT", "servos/angles", {"angles": {"NeckLR": 135, "RightElbowFlex": 0}, "runtime": 200})]
    assert gest._angles({"RightKneeFlex": 0}, 500) is None and len(sent) == 1
    assert gest._motion("start", "TurnLeft") is None and len(sent) == 1


def test_motion_body_has_no_empty_direction():
    """The real robot answers HTTP 400 to "direction": "" (its goodbye bow failed that way); the key is sent only when set."""
    sent = []
    gest = Gestures(log=lambda m: None)
    gest._rest = lambda method, path, body=None, params=None: sent.append(body) or {"code": 0, "data": {}}
    gest._motion("start", "bow", "", 1)
    gest._motion("start", "wave", "both", 2)
    gest._motion("start", "Hug")
    gest._motion("stop", "bow", "", 1)
    assert sent[0]["motion"] == {"name": "bow", "speed": "normal", "repeat": 1} and sent[0]["version"] == "v1"
    assert sent[1]["motion"] == {"name": "wave", "speed": "normal", "repeat": 2, "direction": "both"}
    assert sent[2]["motion"] == {"name": "Hug", "speed": "normal", "repeat": 1}
    assert sent[3]["operation"] == "stop" and "direction" not in sent[3]["motion"]
    assert all("direction" not in b["motion"] or b["motion"]["direction"] for b in sent)


# ---------------------------------------------------------------- the clap (awards ceremony)
CLAP_FRAMES = (CLAP_RAISED, CLAP_TOGETHER, CLAP_APART, CLAP_RAISED, CLAP_LOWERING)
ARM_REST = {n: REST_POSE[n] for n in ARMS}


def test_clap_cell_grammar_and_plan():
    for cell in ("clap", "Clap", "applaud", "تصفيق", "`clap`"):
        assert parse_cell(cell) == {"plan": "clap", "repeat": 1}, cell
    assert parse_cell("clap x2") == {"plan": "clap", "repeat": 2} and parse_cell("تصفيق x3") == {"plan": "clap", "repeat": 3}
    assert parse_cell("clap x9") == {"plan": "clap", "repeat": 5}                     # capped like the built-ins
    assert parse_cell("look") == {"plan": "look"} and parse_cell("talk") == {"plan": "talk"}  # unchanged shape
    label, steps, note = plan(TALK, "the recipient's name", "clap")
    assert (label, steps) == ("clap", [("clap", 1)]) and note == "gesture: clap, 6 claps for ~4 s (talk)"
    label, steps, note = plan(GREETING, "x", "clap x2")
    assert (label, steps) == ("clap x2", [("clap", 2)]) and "12 claps for ~8 s" in note
    # the marker inside a reply: the clap now, then the row's own head turns for the rest of the text
    label, steps, note = plan(TALK, LONG, "", marker="clap")
    assert label == "clap" and steps[0] == ("clap", 1) and steps[1][0] == "talk" and note.endswith("then the row's head turns")
    label, steps, note = plan(CLOSING, "bye", "", marker="applaud x2")
    assert (label, steps) == ("clap x2", [("clap", 2)])                                # a bow row: nothing to go on with
    # refused cells and markers stay refused
    for cell in ("clapp", "clap hands", "walk", "TurnLeft"):
        assert parse_cell(cell) == {"refused": cell}, cell
        label, steps, note = plan(TALK, "x", cell)
        assert label == "talk" and steps[0][0] == "talk" and "refused" in note
        assert plan(TALK, "x", "", marker=cell) == (None, [], "gesture marker [[gesture:%s]] refused: not an upper-body motion; ignored" % cell)
    gest = Gestures(log=lambda m: None)
    gest._rest = lambda *a, **k: pytest.fail("a plan word must never be sent as a motion name")
    assert gest._motion("start", "clap") is None and gest._motion("start", "talk") is None


def test_clap_frames_stay_within_limits_and_speed():
    """Every clap frame moves only the six arm servos, inside the app's own 10..170 range, slower than 150 deg/s."""
    for fr in CLAP_FRAMES:
        assert set(fr) == set(ARMS), fr
        assert all(10 <= v <= 170 for v in fr.values()), fr
    for right, left in (("RightShoulderRoll", "LeftShoulderRoll"), ("RightShoulderFlex", "LeftShoulderFlex"), ("RightElbowFlex", "LeftElbowFlex")):
        assert all(fr[left] == 180 - fr[right] for fr in CLAP_FRAMES)                  # the robot's mirror rule
    assert dict(CLAP_TOGETHER, RightShoulderFlex=0, LeftShoulderFlex=0) == dict(CLAP_APART, RightShoulderFlex=0, LeftShoulderFlex=0)
    assert CLAP_TOGETHER["RightShoulderFlex"] - CLAP_APART["RightShoulderFlex"] == 15  # the clap is 15 deg of ShoulderFlex
    assert CLAP_TOGETHER["RightElbowFlex"] == REST_POSE["RightElbowFlex"]              # the elbows never bend inward
    moves = [(ARM_REST, CLAP_RAISED, CLAP_RAISE_MS), (CLAP_RAISED, CLAP_TOGETHER, CLAP_MS), (CLAP_TOGETHER, CLAP_APART, CLAP_MS)]
    prev = CLAP_APART
    for pose, ms in CLAP_DOWN:
        moves.append((prev, pose, ms))
        prev = pose
    assert prev == ARM_REST and CLAP_LOWERING["RightShoulderFlex"] == REST_POSE["RightShoulderFlex"]
    for a, b, ms in moves:
        assert 200 <= ms <= 4000
        assert max(abs(a[n] - b[n]) for n in ARMS) / (ms / 1000.0) < 150, (a, b, ms)
    # the way down never lowers the arms (ShoulderRoll toward 90) while they are still adducted (ShoulderFlex above rest)
    for a, b, ms in moves[3:]:
        if b["RightShoulderRoll"] != a["RightShoulderRoll"]:
            assert a["RightShoulderFlex"] <= REST_POSE["RightShoulderFlex"] and b["RightShoulderFlex"] <= REST_POSE["RightShoulderFlex"]


def test_clap_frames_clear_the_torso_in_the_model():
    """The MuJoCo model (yanshee_sim): no part of the robot touches another in any clap frame or on the way between them."""
    mujoco = pytest.importorskip("mujoco")
    sim_root = os.path.dirname(os.path.dirname(FAKE))
    if not os.path.isfile(os.path.join(sim_root, "model", "yanshee.xml")):
        pytest.skip("yanshee_sim model not found")
    sys.path.insert(0, sim_root)
    from yanshee_sim.motion import CollisionChecker
    checker = CollisionChecker()
    path = [ARM_REST, CLAP_RAISED] + [CLAP_TOGETHER, CLAP_APART] * 2 + [CLAP_RAISED, CLAP_LOWERING, ARM_REST]
    for a, b in zip(path, path[1:]):
        for i in range(11):
            t = i / 10.0
            pose = {n: a[n] + t * (b[n] - a[n]) for n in ARMS}
            assert checker.contacts(pose) == set(), (a, b, t)
    # the hands stop short of each other: 2-3 cm in the model (a soft touch on the real robot at most)
    m, d = checker.model, checker.data
    mujoco.mj_resetDataKeyframe(m, d, m.key("reset").id)
    for n, deg in CLAP_TOGETHER.items():
        d.qpos[m.jnt_qposadr[m.joint(n).id]] = deg * 3.141592653589793 / 180
    mujoco.mj_forward(m, d)
    right, left = d.body("RightElbowFlex").xpos, d.body("LeftElbowFlex").xpos
    assert 0.1 < right[0] - left[0] < 0.25 and abs(right[2] - left[2]) < 0.01          # elbows level, 10-25 cm apart


def test_clap_sends_alternating_frames(monkeypatch):
    """The exact REST sequence of one burst (no robot: _rest stubbed; a faster beat so the test takes a second)."""
    monkeypatch.setattr(q_gestures, "CLAP_HALF_S", 0.06)
    sent, beats = [], []
    gest = Gestures(log=lambda m: None)

    def fake_rest(method, path, body=None, params=None):
        sent.append((method, path, body))
        if path == "servos/angles" and body["runtime"] == CLAP_MS:
            beats.append(time.time())
        return {"code": 0, "data": {"status": "idle"} if path == "motions" else {}}
    gest._rest = fake_rest
    gest.start("127.0.0.1:1")
    assert gest.act(TALK, "name", "clap").startswith("gesture: clap, 6 claps for ~")   # (the beat is patched: not "~4 s")
    assert gest.wait(10) and gest.current is None
    puts = [b for m_, p, b in sent if (m_, p) == ("PUT", "servos/angles")]
    assert puts[0] == {"angles": CLAP_RAISED, "runtime": CLAP_RAISE_MS}
    claps = puts[1:1 + 2 * CLAPS_PER_BURST]
    assert claps == [{"angles": CLAP_TOGETHER if i % 2 == 0 else CLAP_APART, "runtime": CLAP_MS} for i in range(2 * CLAPS_PER_BURST)]
    assert puts[1 + 2 * CLAPS_PER_BURST:] == [{"angles": CLAP_RAISED, "runtime": 400}, {"angles": CLAP_LOWERING, "runtime": 500},
                                             {"angles": ARM_REST, "runtime": REST_MS},        # apart already: not sent twice
                                             {"angles": REST_POSE, "runtime": REST_MS}]       # _settle(), head included
    assert [p for m_, p, b in sent if m_ == "PUT" and p == "motions"] == []                     # no built-in involved
    gaps = [b - a for a, b in zip(beats, beats[1:])]
    assert all(0.05 <= g_ <= 0.1 for g_ in gaps), gaps                                          # the beat is kept
    assert gest.stats["sent"] == len(puts) and gest.stats["failed"] == 0


def test_clap_on_the_fake_robot_ends_in_rest(fake, g):
    legs = angles(fake, *LEGS)
    note = g.act(TALK, "Professor X", "clap")
    assert note == "gesture: clap, 6 claps for ~4 s (talk)" and g.current == "clap"
    assert until(lambda: angles(fake, "RightShoulderRoll")[0] <= 20, 2.5), "arms not raised forward"
    seen = set()
    end = time.time() + 5
    while time.time() < end and not {"in", "out"} <= seen:
        sf, lsf = angles(fake, "RightShoulderFlex", "LeftShoulderFlex")
        assert lsf == 180 - sf or abs(lsf - (180 - sf)) <= 1
        if sf >= 168:
            seen.add("in")
        elif sf <= 157 and "in" in seen:
            seen.add("out")
        time.sleep(0.02)
    assert seen == {"in", "out"}, "the hands did not alternate"
    assert angles(fake, "RightElbowFlex", "NeckLR") == [165, 90]                               # elbows and head untouched
    assert g.wait(10)
    time.sleep(0.8)
    assert pose(fake) == REST, pose(fake)
    assert angles(fake, *LEGS) == legs and motion(fake)["status"] == "idle"
    assert g.stats["failed"] == 0 and g.stats["skipped"] == 0 and g.stats["sent"] == 2 * CLAPS_PER_BURST + 5


def test_stop_mid_clap_lowers_safely(fake, g):
    """stop() while the hands are together: arms apart, out to the side, lowered, then the rest pose; the arms never come
    down while still adducted (that sweep is what stall-locks a shoulder on the real robot)."""
    g.act(TALK, "name", "clap x3")
    assert until(lambda: angles(fake, "RightShoulderRoll")[0] <= 20 and angles(fake, "RightShoulderFlex")[0] >= 165, 4), "not clapping"
    t = time.time()
    g.stop()
    samples = []
    while g.busy() and time.time() - t < 6:
        samples.append(angles(fake, "RightShoulderRoll", "RightShoulderFlex", "LeftShoulderRoll", "LeftShoulderFlex"))
        time.sleep(0.02)
    took = time.time() - t
    assert not g.busy() and took < 4.5, took                                                  # 0.35 + 0.3 + 0.4 + 0.5 + 0.7 + 0.7 s
    assert any(sf >= 160 for _, sf, _, _ in samples) and any(sr >= 50 for sr, _, _, _ in samples), samples[:3]
    for sr, sf, lsr, lsf in samples:
        assert sr <= 17 or sf <= 141, (sr, sf)                                               # arms down only after arms out
        assert lsr >= 163 or lsf >= 39, (lsr, lsf)
    time.sleep(0.8)
    assert pose(fake) == REST, pose(fake)
    assert g.current is None and g.stats["failed"] == 0


def test_clap_marker_replaces_the_talk_then_head_turns_go_on(fake, g):
    g.act(TALK, LONG)
    assert until(lambda: angles(fake, "NeckLR")[0] != 90, 2.5)
    note = g.act(TALK, LONG, marker="clap")
    assert note.startswith("gesture: clap, 6 claps for ~4 s (talk, marker), then the row's head turns") and g.current == "clap"
    assert until(lambda: angles(fake, "RightShoulderRoll")[0] <= 20, 5), "the clap did not start after the talk wound down"
    assert until(lambda: angles(fake, "RightShoulderRoll")[0] == 90, 12), "arms not back after the clap"   # (talk never moves it)
    assert until(lambda: angles(fake, "NeckLR")[0] != 90, 4), "head turns did not go on"
    assert g.current == "clap" and g.busy()
    assert g.act(TALK, "x", "", marker="walk").endswith("ignored") and g.current == "clap"  # a refused marker changes nothing
    g.stop()
    assert g.wait(6)
    time.sleep(0.8)
    assert pose(fake) == REST


# ---------------------------------------------------------------- against the fake robot
def test_greeting_plays_wave(fake, g):
    note = g.act(GREETING, "أهلاً وسهلاً! أنا كيو")
    assert note == "gesture: wave both (greeting)"
    assert until(lambda: motion(fake) == dict(motion(fake), name="wave", status="run"), 2), motion(fake)
    assert g.busy() and g.current == "wave both"
    assert g.wait(6) and g.stats == {"sent": 2, "skipped": 0, "failed": 0}     # the wave, then the rest pose
    assert motion(fake)["status"] == "idle"


def test_greeting_ends_in_the_rest_pose(fake, g):
    raise_arms(fake)                                                          # the fake's wave does not move its servos
    legs = angles(fake, *LEGS)
    g.act(GREETING, "أهلاً")
    assert until(lambda: motion(fake)["status"] == "run", 2)
    time.sleep(1.0)
    assert motion(fake)["status"] == "run" and angles(fake, "RightElbowFlex") == [90]      # nothing sent during the built-in
    assert g.wait(8)
    time.sleep(0.8)
    assert pose(fake) == REST and angles(fake, "NeckLR") == [90], pose(fake)
    assert angles(fake, *LEGS) == legs and g.stats == {"sent": 2, "skipped": 0, "failed": 0}


def test_goodbye_bows(fake, g):
    assert g.act(CLOSING, "العفو!") == "gesture: bow (goodbye)"
    assert until(lambda: motion(fake)["name"] == "bow" and motion(fake)["status"] == "run", 2), motion(fake)
    assert g.wait(8) and g.stats == {"sent": 2, "skipped": 0, "failed": 0}     # the bow was accepted, then the rest pose
    time.sleep(0.8)
    assert pose(fake) == REST


def test_default_reply_turns_the_head_and_comes_back(fake, g):
    legs = angles(fake, *LEGS)
    note = g.act(TALK, SHORT)
    assert note.startswith("gesture: head turns + hands for ~3 s (talk)")
    assert until(lambda: angles(fake, "NeckLR")[0] != 90, 2.5), "the head did not turn"
    neck, elbow = angles(fake, "NeckLR", "RightElbowFlex")
    assert 45 <= neck <= 135 and neck != 90 and elbow != 165, (neck, elbow)   # a small turn, forearms lifted a little
    assert g.wait(12)
    time.sleep(0.8)                                                           # the last servo move's runtime
    assert angles(fake, "NeckLR", "RightElbowFlex", "LeftElbowFlex") == [90, 165, 15], "not back home"
    assert angles(fake, *LEGS) == legs and motion(fake)["status"] == "idle"   # no leg moved, no motion played
    assert g.stats["failed"] == 0 and g.stats["skipped"] == 0


def test_nothing_is_sent_while_a_motion_plays(fake, g):
    assert rest(fake, "PUT", "motions", {"operation": "start", "motion": {"name": "WakaWaka", "speed": "normal", "repeat": 1},
                                         "timestamp": 1, "version": "v1"})["code"] == 0
    assert g.act(GREETING, "hi") == "gesture: wave both (greeting)"
    assert g.wait(5)
    assert motion(fake)["name"] == "WakaWaka" and angles(fake, "NeckLR") == [90]
    assert g.stats == {"sent": 0, "skipped": 1, "failed": 0}
    assert any("skipped: the robot is playing WakaWaka" in l for l in g.lines)
    assert g.act(TALK, SHORT) and g.wait(5) and g.stats["sent"] == 0 and g.stats["skipped"] == 2
    rest(fake, "PUT", "motions", {"operation": "stop", "motion": {"name": "WakaWaka"}, "timestamp": 1, "version": "v1"})


def test_stop_ends_the_head_turns(fake, g):
    g.act(TALK, LONG)
    assert until(lambda: angles(fake, "NeckLR")[0] != 90, 2.5)
    t = time.time()
    g.stop()
    assert g.wait(5) and time.time() - t < 3, "stop() did not end the gesture promptly"
    time.sleep(0.8)
    assert angles(fake, "NeckLR")[0] == 90 and g.current is None
    assert pose(fake) == REST, pose(fake)                                      # arms down too
    g.stop()                                                                  # a second stop is harmless


def test_interrupted_talk_ends_in_the_rest_pose(fake, g):
    """A talk gesture replaced while its forearms are up (and again while they are coming down) must not hand the raised
    arms on: whatever the arms were doing, every gesture ends in the rest pose."""
    raise_arms(fake)                                                          # ... even when they start raised
    g.act(TALK, LONG)
    assert until(lambda: angles(fake, "RightElbowFlex")[0] not in (90, 165), 2.5), "forearms did not move"
    g.act(TALK, LONG)                                                         # a new reply replaces the gesture at once
    time.sleep(0.2)
    g.act(TALK, LONG)                                                         # ... and another one, arms half-way down
    assert until(lambda: g.current == "talk" and angles(fake, "NeckLR")[0] != 90, 6)
    g.stop()                                                                  # the voice ended
    assert g.wait(6)
    time.sleep(0.8)
    assert pose(fake) == REST, pose(fake)
    assert g.stats["failed"] == 0 and g.stats["skipped"] == 0 and g.current is None


def test_stop_during_a_built_in_waits_for_it_then_lowers_the_arms(fake, g):
    raise_arms(fake)
    g.act(GREETING, "hi")
    assert until(lambda: motion(fake)["status"] == "run", 2)
    g.stop()                                                                  # soft: the wave plays to its end
    time.sleep(1.0)
    assert motion(fake)["status"] == "run" and angles(fake, "RightElbowFlex", "NeckLR") == [90, 120], "lowered during the motion"
    assert g.busy() and g.current is None
    assert g.wait(8) and motion(fake)["status"] == "idle"
    time.sleep(0.8)
    assert pose(fake) == REST, pose(fake)
    assert g.stats == {"sent": 2, "skipped": 0, "failed": 0}                 # the wave, then one rest-pose command; no "stop"


def test_hard_stop_stops_a_running_motion(fake, g):
    g.act(GREETING, "hi")
    assert until(lambda: motion(fake)["status"] == "run", 2)
    g.stop(hard=True)
    assert until(lambda: motion(fake)["status"] == "idle", 2) and g.wait(3)
    assert g.stats["sent"] == 3                                               # start + stop + the rest pose
    time.sleep(0.8)
    assert pose(fake) == REST


def test_a_new_reply_replaces_the_gesture(fake, g):
    g.act(TALK, LONG)
    assert until(lambda: angles(fake, "NeckLR")[0] != 90, 2.5)
    assert g.act(GREETING, "hi") == "gesture: wave both (greeting)"
    assert until(lambda: motion(fake)["name"] == "wave" and motion(fake)["status"] == "run", 5)
    assert g.current == "wave both"


def test_stop_later_only_stops_that_gesture(fake, g):
    g.act(TALK, LONG)
    g.stop_later(0.2)                                                         # the voice of this reply ends soon
    g.act(TALK, LONG)                                                         # ... but a new reply started meanwhile
    time.sleep(1.5)
    assert g.busy() and g.current == "talk"


def test_failures_do_not_raise():
    port = free_port()                                                        # nothing listens here
    lines = []
    gest = Gestures(log=lines.append).start("127.0.0.1:%d" % port)
    assert gest.act(GREETING, "hi") == "gesture: wave both (greeting)"
    assert gest.wait(10) and gest.stats["sent"] == 0 and gest.stats["failed"] >= 1
    assert gest.act(TALK, LONG) and gest.wait(10)
    gest.stop()
    gest.stop(hard=True)
    gest.close()
    warnings = [l for l in lines if "Q keeps running without gestures" in l]
    assert len(warnings) == 1, lines                                          # logged once, not on every call (+ the boot WARNING)
    assert len(lines) == 2 and lines[1].startswith("WARNING: gestures: no answer"), lines


def test_off_is_a_no_op():
    gest = Gestures().start("", enabled=True)
    assert gest.act(GREETING, "hi") is None and gest.stop() is None and not gest.enabled
    gest = Gestures().start("127.0.0.1:1", enabled=False)
    assert gest.act(GREETING, "hi") is None and not gest.enabled


def test_refuse_plan_shakes_the_head_with_the_arms_forward():
    """712 Q06 ("will you take Dr Ashraf's place?"): [[gesture:refuse]] = a firm no, arms forward (the clap's checked
    "apart" frame), head shaking wide and quick; neck stays inside its limits; the marker is in the Arabic brain."""
    import io
    for cell in ("refuse", "shake head", "stay away", u"رفض"):
        assert q_gestures.parse_cell(cell) == {"plan": "refuse"}, cell
    label, steps, note = q_gestures.plan("712 Q06 · تاخد مكان د. أشرف", u"لكن بعد ما درست", "", "refuse")
    assert label == "refuse" and steps[0] == ("refuse", 1) and "head shakes" in note   # the row's own plan follows for the rest
    assert q_gestures.REFUSE_ARMS is q_gestures.CLAP_APART
    assert q_gestures.NECK_MIN <= q_gestures.CENTRE - q_gestures.REFUSE_DEG and q_gestures.CENTRE + q_gestures.REFUSE_DEG <= q_gestures.NECK_MAX
    assert 2.0 <= q_gestures.refuse_seconds() <= 4.0   # plus ~0.9 s raise and ~1.9 s down
    assert q_gestures.parse_cell("no") == {"none": True}          # "no"/"لا" still mean "no gesture"
    brain = io.open(os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md"), encoding="utf-8").read()
    row = [l for l in brain.splitlines() if "712 Q06" in l][0]
    assert "[[gesture:refuse]]" in row


def test_scared_plan_is_slow_and_stays_within_limits():
    """712 Q15 ("what do you think of Dr Ashraf?"): [[gesture:scared]] = hesitant, arms half up (a frame of the clap's
    checked way down), the head slowly away and trembling, a slow no; every neck angle inside the limits; about 7 s."""
    import io
    for cell in ("scared", "afraid", "hesitate", u"خايف"):
        assert q_gestures.parse_cell(cell) == {"plan": "scared"}, cell
    label, steps, note = q_gestures.plan("712 Q15 · رأيك في د. أشرف", u"عندي تحليل", "", "scared")
    assert label == "scared" and steps[0] == ("scared", 1) and "slowly" in note
    assert q_gestures.SCARED_ARMS is q_gestures.CLAP_LOWERING
    c, a, t, n = q_gestures.CENTRE, q_gestures.SCARED_AWAY, q_gestures.SCARED_TREMBLE_DEG, q_gestures.SCARED_NO_DEG
    for angle in (c - a - t, c - a + t, c + n, c - n):
        assert q_gestures.NECK_MIN <= angle <= q_gestures.NECK_MAX, angle
    assert q_gestures.SCARED_RAISE_MS >= 1000 and q_gestures.SCARED_TURN_MS >= 900 and q_gestures.SCARED_NO_MS >= 600   # slow
    assert 5.0 <= q_gestures.scared_seconds() <= 9.0
    brain = io.open(os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md"), encoding="utf-8").read()
    row = [l for l in brain.splitlines() if "712 Q15" in l][0]
    assert "[[gesture:scared]]" in row and "[[gesture:raise right]]" not in row
