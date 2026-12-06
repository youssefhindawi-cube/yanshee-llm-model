# -*- coding: utf-8 -*-
"""Q's gesture layer: the Yanshee moves while Q speaks, the way the TV layer shows a video while Q speaks.

Like q_tv.py: a class started once from the live pipeline, one act() call when a reply starts, stop() when the voice ends
or on STOP. Standard library only (urllib), Python 3.5-compatible, so it runs on the laptop and on the Yanshee alike.
Nothing here blocks the caller: act() returns a one-line note at once and the REST calls run in a background thread.

What the robot does (the "الحركة (Gesture)" column of the brain's quick-answer table, else a default by row kind):
    greeting rows            -> the robot's own "wave" built-in (both hands)
    thanks / goodbye rows    -> the "bow" built-in
    the wake reply ("yes?")  -> a short look toward the listener (one head turn and back)
    everything else ("talk") -> small head turns as if scanning the audience, plus a subtle lift of both forearms;
                                as many turns as the reply is long (0.45 s per word, 2.5-20 s)
    "clap" (cell or marker)  -> the awards ceremony: arms forward to chest height, the hands clap 6 times in ~4 s
                                ("clap x2": 12), then the arms come down the safe way (see CLAP_* below)
Every gesture ends the same way (voice finished, STOP, a new reply replacing it): once a built-in still playing has ended
(the motion state is polled, bounded), the six arm servos and the head go back to the standing rest pose (REST_POSE below,
the robot's reset pose) in one smooth servo command of about 0.7 s. The legs are never part of it.

Gesture cells:  wave | wave right | bow | raise | stretch | beckon | hug | victory | clap | look | talk | none,
or the exact name of an upper-body built-in from the robot's motion list (RaiseRightHand, H_Wave_R, Hd_SwivelH, ...),
optionally with a direction (left/right/both; forward/left/right for "head") and a repeat count (x2).
The same cells sit inside an answer as [[gesture:CELL]] markers (q_yanshee.split_segments): act(..., marker=CELL) when the
voice reaches that point of the text. A marker gesture runs on top of the row's plan in the only way the servos allow, one
after the other: the built-in plays, then the row's head turns go on for the rest of the text. A marker while a built-in
plays does not pile up: the running built-in ends, the arms settle, the newest marker plays; markers that arrived in between
are dropped (the latest wins). A "talk"/"look" plan is cut at once by the next marker. A refused marker changes nothing.

Safety rule (ALLOWED below): only built-ins that keep the feet planted (hand/arm/head motions; "bow" leans the torso at the
hips and comes back), and servo moves of the head (NeckLR 45-135) and arms only. Walking, turning, stepping, football,
fight, get-up, push-up, crouch, dances and system motions are refused whatever the table says. Nothing is sent while the
robot is already playing a motion (GET /v1/motions says run). Every REST call has a 2 s timeout; a failure is logged once
and never raises into the pipeline; without a reachable robot Q keeps talking.

REST (YanAPI, port 9090 on the robot; the same paths and bodies as yanshee_sim/yanshee_sim/rest.py):
    PUT  /v1/motions        {"operation": "start"|"stop", "motion": {"name", "speed", "repeat"[, "direction"]}, "timestamp", "version"}
                            ("direction" only when the motion takes one: the robot answers HTTP 400 to "direction": "")
    GET  /v1/motions        data: {"name", "status": "run"|"idle", "timestamp"}
    PUT  /v1/servos/angles  {"angles": {"NeckLR": 60}, "runtime": 500}      GET /v1/servos/angles?names=NeckLR&names=...

Try it on its own (a fake robot: cd yanshee_sim && python3 tests/fake_robot.py --port 9191):
    python3 q_gestures.py --robot 127.0.0.1:9191 wave            # one gesture cell
    python3 q_gestures.py --robot 127.0.0.1:9191 "clap x2"       # the ceremony clap, two bursts
    python3 q_gestures.py --robot 127.0.0.1:9191 --title "Greeting · تحية"
    python3 q_gestures.py --robot 127.0.0.1:9191 --text "a reply of about ten words to talk through"
"""
from __future__ import print_function

import json
import random
import threading
import time
import urllib.error
import urllib.request

try:
    from urllib.parse import urlencode
except ImportError:                       # pragma: no cover
    from urllib import urlencode

REST_PORT = 9090
TIMEOUT = 2.0                              # seconds per REST call
NECK, NECK_MIN, NECK_MAX = "NeckLR", 45, 135
CENTRE = 90
ARMS = ("RightShoulderRoll", "RightShoulderFlex", "RightElbowFlex", "LeftShoulderRoll", "LeftShoulderFlex", "LeftElbowFlex")
SERVOS = ARMS + (NECK,)                    # the only servos this layer ever moves
# The standing rest pose of the servos this layer moves, in servo degrees: copied from RESET_POSE in
# yanshee_sim/yanshee_sim/servos.py (UBTECH's BehaviorEditor "init" pose and the first/last frame of app-made .hts motions;
# the legs of that pose are left out on purpose). Every gesture ends by moving the arms and the head here. If this robot's
# reset pose differs (GET /v1/servos/angles after its "reset" built-in), change the numbers in both files.
REST_POSE = {"RightShoulderRoll": 90, "RightShoulderFlex": 140, "RightElbowFlex": 165,
             "LeftShoulderRoll": 90, "LeftShoulderFlex": 40, "LeftElbowFlex": 15, NECK: CENTRE}
REST_MS = 700                              # the smooth move back to the rest pose (ms)
REST_WAIT_S = 20.0                         # the longest wait for a built-in still playing before the arms are lowered
# A subtle "talking with the hands" lift from the rest pose: forearms up a little (the robot's own raise/wave built-ins
# move RightShoulderFlex down from 140 and RightElbowFlex down from 165; the left side mirrors, 180-x). Absolute targets,
# never relative to a pose read from the robot: a gesture interrupted half-way must not hand raised arms on to the next.
HANDS_UP = {"RightShoulderFlex": -22, "RightElbowFlex": -30, "LeftShoulderFlex": 22, "LeftElbowFlex": 30}
HANDS_LIFTED = dict((k, REST_POSE[k] + v) for k, v in HANDS_UP.items())
HANDS_HOME = dict((k, REST_POSE[k]) for k in HANDS_UP)
SEC_PER_WORD, TALK_MIN_S, TALK_MAX_S = 0.45, 2.5, 20.0

# "clap" (the awards ceremony: Q calls a name, the robot claps): a servo plan, no built-in does it. Both arms swing
# forward to chest height (ShoulderRoll 90 -> 15 right / 165 left: the arm 75 deg forward), then both arms swing in toward
# the midline and out again (ShoulderFlex, +-15 deg about the "together" value) every CLAP_HALF_S: the hands meet in front
# of the chest. On this robot the elbow bends the forearm OUTWARD (RightElbowFlex below its rest 165 moves the hand away
# from the body) and the forearm already kinks inward, so the elbows keep their rest value and the ShoulderFlex claps.
# Checked in the MuJoCo model (yanshee_sim/model/yanshee.xml, convex collision hulls): CLAP_TOGETHER leaves the hands
# 28 mm apart (a soft touch on the real robot at most, never a push), forearm-torso 16 mm, and nothing comes closer along
# the moves between these frames. Every value is inside the app's own 10..170 range. The way back is never a straight
# line to the rest pose: the robot's reset built-in is one 1 s frame, and from the raised, adducted pose it would sweep
# the forearm across the torso (the stall-lock hazard of the hardware notes), so the clap ends apart -> raised (arms out
# again) -> lowering (arms 30 deg forward) -> the arms' rest pose (CLAP_DOWN; a step after the clap, the row's head turns,
# then starts from the rest pose), and _settle()'s rest pose at the very end; stop() mid-clap takes the same way.
CLAP_RAISED = {"RightShoulderRoll": 15, "RightShoulderFlex": 140, "RightElbowFlex": 165,
               "LeftShoulderRoll": 165, "LeftShoulderFlex": 40, "LeftElbowFlex": 15}
CLAP_APART = dict(CLAP_RAISED, RightShoulderFlex=155, LeftShoulderFlex=25)
CLAP_TOGETHER = dict(CLAP_RAISED, RightShoulderFlex=170, LeftShoulderFlex=10)
CLAP_LOWERING = dict(CLAP_RAISED, RightShoulderRoll=60, LeftShoulderRoll=120)
CLAP_RAISE_MS, CLAP_MS, CLAP_HALF_S, CLAPS_PER_BURST = 900, 300, 0.35, 6     # 6 claps in 4.2 s per burst
CLAP_ARMS_HOME = dict((k, REST_POSE[k]) for k in CLAP_RAISED)
CLAP_DOWN = ((CLAP_APART, 300), (CLAP_RAISED, 400), (CLAP_LOWERING, 500), (CLAP_ARMS_HOME, REST_MS))
# "refuse" (712 Q06, "will you take Dr Ashraf's place?"): a firm "no": both arms forward at chest height, hands apart
# (CLAP_APART: the same checked frame the clap starts from, palms toward the listener: "stay away"), while the head shakes
# left-right REFUSE_SHAKES times, wide (NECK +-REFUSE_DEG) and quick; the arms hold a moment, then come down the clap's
# safe way (CLAP_DOWN). About 4 s in all.
REFUSE_ARMS = CLAP_APART
REFUSE_DEG, REFUSE_SHAKES, REFUSE_MS, REFUSE_HOLD_S = 28, 3, 260, 0.8
# "scared" (712 Q15, "what do you think of Dr Ashraf?"): Q does not want to answer. Slow, hesitant: the arms come up only
# half way, guarding (CLAP_LOWERING: 30 deg forward, a frame of the clap's checked way down), the head turns slowly away
# (SCARED_AWAY deg), trembles there (small quick swings), shakes a slow reluctant "no", comes back slowly, then the arms
# go home. Nothing in it is quick but the tremble. About 7 s.
SCARED_ARMS = CLAP_LOWERING
SCARED_AWAY, SCARED_TREMBLE_DEG, SCARED_TREMBLES, SCARED_TREMBLE_MS = 30, 7, 6, 150
SCARED_RAISE_MS, SCARED_TURN_MS, SCARED_NO_DEG, SCARED_NO_MS, SCARED_HOLD_S = 1200, 1000, 20, 700, 0.5

# The robot's parametric built-ins that keep the feet planted (name -> directions it takes; YanAPI start_play_motion).
# Not here, so refused: walk, turn around, crouch, bend.
PARAMETRIC = {"wave": ("left", "right", "both"), "raise": ("left", "right", "both"), "stretch": ("left", "right", "both"),
              "come on": ("left", "right", "both"), "head": ("forward", "left", "right"), "bow": (), "reset": ()}
# Upper-body motions of this robot's own list (yanshee_sim/tests/data/motion_list_real.json): .hts ones, and the v2
# layered hand (H_) and head (Hd_) ones. Everything else in that list walks, turns, steps, kicks, fights, gets up, dances
# or is a system motion, and is refused.
HTS = {"RaiseRightHand", "Hug", "Victory", "Reset", "reset_without_head"}
LAYERS = {"H_Wave_R", "H_Wave_L", "H_Wave_B", "H_HWave_C", "H_HWave_L", "H_WaveRH", "H_Rise_L", "H_Rise_R", "H_Rise_B",
          "H_Str_L", "H_Str_R", "H_Str_B", "H_Bec_L", "H_Bec_R", "H_Bec_B", "H_Reset_S", "Hd_Wacth_F", "Hd_Wacth_L",
          "Hd_Wacth_R", "Hd_SwivelH", "Hd_Reset_S"}
# Servo plans of this layer (cell word -> plan); allowed cells too, but never sent as a motion name (_motion refuses them).
PLANS = {"look": "look", "نظرة": "look", "talk": "talk", "head turns": "talk", "كلام": "talk",
         "clap": "clap", "applaud": "clap", "تصفيق": "clap",
         "refuse": "refuse", "shake head": "refuse", "stay away": "refuse", "رفض": "refuse", "هز الراس": "refuse",
         "scared": "scared", "afraid": "scared", "hesitate": "scared", "خايف": "scared", "خوف": "scared", "تردد": "scared"}
ALLOWED = {n.lower(): n for n in list(PARAMETRIC) + sorted(HTS) + sorted(LAYERS)}
ALLOWED.update(PLANS)
# Short words for the table (cell -> built-in name and direction); "look", "talk" and "none" are servo plans, see plan().
ALIASES = {"wave": ("wave", "both"), "bow": ("bow", ""), "raise": ("raise", "both"), "stretch": ("stretch", "both"),
           "beckon": ("come on", "both"), "come": ("come on", "both"), "hug": ("Hug", ""), "victory": ("Victory", ""),
           "تلويح": ("wave", "both"), "انحناء": ("bow", ""), "حضن": ("Hug", "")}
DIRECTIONS = ("left", "right", "both", "forward")
NONE_WORDS = ("none", "off", "no", "لا", "بدون")


# ================================================================ choosing the gesture
def row_kind(title):
    """greeting | goodbye | wake | talk, from the row title best_answer() returns (e.g. "Greeting · تحية")."""
    t = (title or "").lower()
    if t.startswith("wake") or "يا كيو" in t:
        return "wake"
    if any(w in t for w in ("greeting", "hello", "welcome", "تحية", "ترحيب")):
        return "greeting"
    if any(w in t for w in ("closing", "goodbye", "bye", "farewell", "thank", "ختام", "شكر", "وداع", "سلام")):
        return "goodbye"
    return "talk"


def talk_seconds(text):
    """How long Q will roughly speak this text: what the default gesture is paced to."""
    words = len((text or "").split())
    return max(TALK_MIN_S, min(TALK_MAX_S, SEC_PER_WORD * words))


def clap_seconds(bursts=1):
    """How long the hands clap for `bursts` bursts (the raise before and the way down after are extra: ~0.9 + 1.9 s)."""
    return 2 * CLAP_HALF_S * CLAPS_PER_BURST * max(1, bursts)


def refuse_seconds():
    """How long the refuse gesture holds the arms up (the raise before and the way down after are extra: ~0.9 + 1.9 s)."""
    return 2 * REFUSE_SHAKES * REFUSE_MS / 1000.0 + REFUSE_HOLD_S


def scared_seconds():
    """How long the scared gesture takes from the first move to the arms home."""
    return (SCARED_RAISE_MS + SCARED_TURN_MS + SCARED_TREMBLES * SCARED_TREMBLE_MS + 2 * SCARED_NO_MS + SCARED_TURN_MS + REST_MS) / 1000.0 + 2 * SCARED_HOLD_S


def parse_cell(cell):
    """Gesture cell -> None (empty: use the default), {"none": True}, {"plan": "look"|"talk"}, {"plan": "clap", "repeat": N}
    or {"motion": NAME, "direction": D, "repeat": N}; refused names -> {"refused": NAME}."""
    words = (cell or "").strip().strip("`").split()
    if not words or words[0] in ("-", "—", "–"):
        return None                                           # no cell: the default for the row's kind
    if " ".join(words).lower() in NONE_WORDS:
        return {"none": True}                                 # the row asks for no gesture at all
    repeat = 1
    if len(words) > 1 and words[-1].lower().startswith("x") and words[-1][1:].isdigit():
        repeat = max(1, min(5, int(words[-1][1:])))
        words = words[:-1]
    direction = ""
    if len(words) > 1 and words[-1].lower() in DIRECTIONS:
        direction = words.pop().lower()
    name = " ".join(words)
    low = name.lower()
    if low in PLANS:
        if PLANS[low] == "clap":
            return {"plan": "clap", "repeat": repeat}             # "clap x2": two bursts
        return {"plan": PLANS[low]}
    if low in ALIASES:
        motion, d = ALIASES[low]
        return {"motion": motion, "direction": direction or d, "repeat": repeat}
    if low not in ALLOWED:
        return {"refused": name}
    motion = ALLOWED[low]
    if motion in PARAMETRIC and PARAMETRIC[motion] and direction not in PARAMETRIC[motion]:
        direction = PARAMETRIC[motion][-1]          # "both" for the hand motions, "right" for head
    return {"motion": motion, "direction": direction, "repeat": repeat}


def plan(title, text, cell="", marker=None):
    """What to do for this reply: (label, steps, note). Steps: ("motion", name, direction, repeat) |
    ("look", seconds) | ("talk", seconds) | ("clap", bursts) | nothing. The note says what was chosen (and why a cell was refused).
    marker: a [[gesture:CELL]] reached inside the reply (text = what is still to be said): that gesture now; after a
    built-in the row's own plan goes on for the rest of the text when it is head turns or a look (a built-in and servo
    moves cannot play together, so they follow each other). An empty or refused marker gives label None and no steps:
    the caller logs the note and the gesture running now goes on."""
    kind = row_kind(title)
    if marker is not None:
        chosen = parse_cell(marker)
        if chosen is None:
            return None, [], "gesture marker [[gesture:%s]] is empty; ignored" % marker
        if chosen.get("refused"):
            return None, [], "gesture marker [[gesture:%s]] refused: not an upper-body motion; ignored" % chosen["refused"]
        label, steps, note = _steps(chosen, text, kind, "", ", marker")
        if chosen.get("motion") or chosen.get("plan") in ("clap", "refuse", "scared"):
            _, after, _ = plan(title, text, cell)
            if after and after[0][0] in ("talk", "look"):
                steps, note = steps + after, note + ", then the row's %s" % ("head turns" if after[0][0] == "talk" else "look")
        return label, steps, note
    chosen = parse_cell(cell)
    why = ""
    if chosen and chosen.get("refused"):
        why = " ('%s' refused: not an upper-body motion; default used)" % chosen["refused"]
        chosen = None
    if chosen is None:
        if kind == "greeting":
            chosen = {"motion": "wave", "direction": "both", "repeat": 1}
        elif kind == "goodbye":
            chosen = {"motion": "bow", "direction": "", "repeat": 1}
        elif kind == "wake":
            chosen = {"plan": "look"}
        else:
            chosen = {"plan": "talk"}
    return _steps(chosen, text, kind, why)


def _steps(chosen, text, kind, why, tag=""):
    """A parsed cell (never None or refused) -> (label, steps, note)."""
    if chosen.get("none"):
        return "none", [], "gesture: none (%s%s)%s" % (kind, tag, why)
    if chosen.get("plan") == "look":
        return "look", [("look", 2.0)], "gesture: a look toward the listener (%s%s)%s" % (kind, tag, why)
    if chosen.get("plan") == "talk":
        secs = talk_seconds(text)
        return "talk", [("talk", secs)], "gesture: head turns + hands for ~%.0f s (%s%s)%s" % (secs, kind, tag, why)
    if chosen.get("plan") == "scared":
        return "scared", [("scared", 1)], "gesture: scared, arms half up, head slowly away, trembling, a slow no, for ~%.0f s (%s%s)%s" % (
            scared_seconds(), kind, tag, why)
    if chosen.get("plan") == "refuse":
        return "refuse", [("refuse", 1)], "gesture: refuse, head shakes %d times with the arms forward for ~%.0f s (%s%s)%s" % (
            REFUSE_SHAKES, refuse_seconds(), kind, tag, why)
    if chosen.get("plan") == "clap":
        n = max(1, min(5, int(chosen.get("repeat", 1))))
        label = "clap" + (" x%d" % n if n > 1 else "")
        return label, [("clap", n)], "gesture: %s, %d claps for ~%.0f s (%s%s)%s" % (label, CLAPS_PER_BURST * n, clap_seconds(n), kind, tag, why)
    label = chosen["motion"] + (" " + chosen["direction"] if chosen["direction"] else "") + (" x%d" % chosen["repeat"] if chosen["repeat"] > 1 else "")
    return label, [("motion", chosen["motion"], chosen["direction"], chosen["repeat"])], "gesture: %s (%s%s)%s" % (label, kind, tag, why)


# ================================================================ the layer
class Gestures(object):
    """Moves the robot while Q speaks. start(robot_ip, enabled) once; act(title, text, cell) when a reply starts, stop() when
    the voice ends. Without a robot (or enabled=False) every call is a no-op that returns None."""

    def __init__(self, log=print, timeout=TIMEOUT):
        self.log, self.timeout = log, timeout
        self.ip, self.port, self.enabled = None, REST_PORT, False
        self.lock = threading.Lock()
        self.thread, self.cancel, self.hard = None, threading.Event(), threading.Event()
        self.current = None                                   # label of the gesture running now
        self.stats = {"sent": 0, "skipped": 0, "failed": 0}  # REST commands sent, gestures skipped (robot busy), failed calls
        self._warned = set()

    def start(self, robot_ip, enabled=True):
        """robot_ip: 'IP' or 'IP:PORT' (REST port 9090 by default). Checks the robot in the background; never blocks."""
        self.enabled = bool(enabled and robot_ip)
        if not self.enabled:
            return self
        host = str(robot_ip).strip()
        for p in ("http://", "https://"):
            if host.startswith(p):
                host = host[len(p):]
        host = host.split("/")[0]
        if host.count(":") == 1 and host.rsplit(":", 1)[1].isdigit():
            self.ip, self.port = host.rsplit(":", 1)[0], int(host.rsplit(":", 1)[1])
        else:
            self.ip = host
        threading.Thread(target=self._hello, daemon=True).start()
        return self

    def _hello(self):
        res = self._rest("GET", "motions")
        if res is None:
            self.log("WARNING: gestures: no answer from the robot's REST API at %s:%d; Q keeps running, gestures retried on each reply"
                     % (self.ip, self.port))
        else:
            d = res.get("data") or {}
            self.log("gestures: robot at %s:%d answers (motion state: %s %s)" % (self.ip, self.port, d.get("name") or "-", d.get("status", "?")))

    # ------------------------------------------------------------ what the pipeline calls
    def act(self, title, text, cell="", marker=None):
        """A reply starts (marker None): choose the gesture from the row's cell / kind and run it in the background. A
        [[gesture:CELL]] marker reached inside the reply (marker=CELL, text = what is still to be said): that gesture now.
        Returns a short note (None when off). Never blocks: the REST calls run in a thread.
        Replacing: the gesture running now is told to wind down (cancel); a "talk"/"look" plan stops at its next step, a
        built-in plays to its end (stopping a bow half-way would leave the robot leaning), then the arms settle, then the
        new gesture starts. Each new act() cancels the one before, so of several markers in quick succession only the
        latest runs after the current motion: nothing piles up. A refused or empty marker changes nothing (note says so)."""
        if not self.enabled:
            return None
        try:
            label, steps, note = plan(title, text, cell, marker)
        except Exception as e:                                # never into the pipeline
            self.log("    gesture choice failed: %s" % e)
            return None
        if label is None:                                     # an empty or refused marker: the running gesture goes on
            return note
        with self.lock:
            self.cancel.set()                                 # the previous gesture winds down (arms down, head to centre)
            prev, self.cancel, self.hard = self.thread, threading.Event(), threading.Event()
            self.current = label if steps else None
            if steps:
                self.thread = threading.Thread(target=self._run, args=(label, steps, self.cancel, self.hard, prev), daemon=True)
                self.thread.start()
        return note

    def stop(self, hard=False):
        """The voice ended (or STOP): no further steps, then the arms down to the rest pose and the head back to centre. A
        built-in motion that has started plays to its end first (a few seconds, ending in the standing pose: stopping a bow
        half-way would leave the robot leaning) unless hard=True, which stops it where it is. Returns at once."""
        if not self.enabled:
            return
        with self.lock:
            self.cancel.set()
            if hard:
                self.hard.set()
            self.current = None

    def stop_later(self, delay):
        """stop() in delay seconds, for the gesture running now only (a reply that starts meanwhile keeps its own)."""
        if not self.enabled:
            return
        with self.lock:
            ev = self.cancel
        t = threading.Timer(max(0.0, delay), ev.set)
        t.daemon = True
        t.start()

    def busy(self):
        t = self.thread
        return t is not None and t.is_alive()

    def wait(self, timeout=10):
        """Tests and the CLI: wait for the running gesture to finish."""
        t = self.thread
        if t is not None:
            t.join(timeout)
        return not self.busy()

    def close(self):
        self.stop()
        self.wait(3)

    # ------------------------------------------------------------ running a gesture
    def _run(self, label, steps, cancel, hard, prev):
        started = False                                       # something was sent: end in the rest pose whatever happens
        try:
            if prev is not None:
                prev.join(31)                                 # one gesture at a time: the previous one ends first
            if cancel.is_set():
                return
            state = self._motion_state()
            if state is None:
                return                                        # unreachable: already logged
            if state.get("status") == "run":                  # the robot is busy (the app, a dance, our own last motion)
                self.stats["skipped"] += 1
                self.log("    gesture %s skipped: the robot is playing %s" % (label, state.get("name") or "a motion"))
                return
            started = True
            for step in steps:
                if cancel.is_set():
                    break
                if step[0] == "motion":
                    self._play(step[1], step[2], step[3], hard)
                elif step[0] == "look":
                    self._look(step[1], cancel)
                elif step[0] == "talk":
                    self._talk(step[1], cancel)
                elif step[0] == "clap":
                    self._clap(step[1], cancel)
                elif step[0] == "refuse":
                    self._refuse(cancel)
                elif step[0] == "scared":
                    self._scared(cancel)
        except Exception as e:                                # pragma: no cover - belt and braces
            self._warn("run", "    gesture %s failed: %s" % (label, e))
        finally:
            if started:
                try:
                    self._settle(label)
                except Exception as e:                        # pragma: no cover
                    self._warn("settle", "    gesture %s: arms not lowered: %s" % (label, e))
            with self.lock:
                if self.thread is threading.current_thread():
                    self.current = None

    def _play(self, name, direction, repeat, hard):
        res = self._motion("start", name, direction, repeat)
        if res is None:
            return
        total = ((res.get("data") or {}).get("total_time") or 3000) / 1000.0
        if hard.wait(min(total + 0.5, 30)):                   # stop(hard=True): freeze it where it is
            self._motion("stop", name, direction, repeat)

    def _look(self, secs, cancel):
        """One small head turn toward the listener; _settle() brings it back to centre."""
        side = random.choice((-1, 1))
        self._angles({NECK: CENTRE + side * 18}, 600)
        cancel.wait(min(secs, 1.4))

    def _talk(self, secs, cancel):
        """Scan the audience with small head turns and lift the forearms a little, for about secs. The arms and the head go
        back to the rest pose in _settle() when the gesture ends, never to a pose read from the robot (an earlier version did,
        and a gesture interrupted while its arms were still coming down handed the raised pose on to the next one)."""
        t0, side, n = time.time(), random.choice((-1, 1)), 0
        self._angles(HANDS_LIFTED, 900)
        while not cancel.is_set() and time.time() - t0 < secs - 0.8:
            self._angles({NECK: CENTRE + side * random.choice((14, 18, 22))}, 700)
            if cancel.wait(random.uniform(1.4, 2.2)):
                break
            side, n = -side, n + 1
            if n in (2, 6):                                   # hands settle, and lift again on a long reply
                self._angles(HANDS_HOME if n == 2 else HANDS_LIFTED, 900)

    def _clap(self, bursts, cancel):
        """Arms forward, then CLAPS_PER_BURST * bursts claps (hands together / apart every CLAP_HALF_S, one servo command
        each, paced by a deadline so the REST latency does not slow the beat), then the safe way down (CLAP_DOWN: apart,
        arms out, arms lowered, arms home; not cancellable, like _settle(), which sends the rest pose at the end of the
        gesture). A cancel (stop(), a new reply) is seen at the next half-beat: the hands are never left up."""
        last = None
        if self._angles(CLAP_RAISED, CLAP_RAISE_MS) is None:
            return                                            # refused or gone: nothing to bring down
        last = CLAP_RAISED
        if not cancel.wait(CLAP_RAISE_MS / 1000.0):
            deadline = time.time()
            for i in range(2 * CLAPS_PER_BURST * max(1, int(bursts))):
                last = CLAP_TOGETHER if i % 2 == 0 else CLAP_APART
                self._angles(last, CLAP_MS)
                deadline += CLAP_HALF_S
                if cancel.wait(max(0.0, deadline - time.time())):
                    break
        for pose, ms in CLAP_DOWN:
            if pose is last:
                continue                                      # already there (the loop ended on "apart", or never clapped)
            self._angles(pose, ms)
            time.sleep(ms / 1000.0)
            last = pose

    def _refuse(self, cancel):
        """The "no": arms forward (REFUSE_ARMS, the clap's apart frame) and the head shaking left-right REFUSE_SHAKES times,
        REFUSE_DEG either side of centre, one servo command per swing; the arms hold REFUSE_HOLD_S, the head returns to
        centre, then the arms come down the clap's safe way (CLAP_DOWN, not cancellable). A cancel is seen at every swing."""
        if self._angles(dict(REFUSE_ARMS, **{NECK: CENTRE}), CLAP_RAISE_MS) is None:
            return
        last = REFUSE_ARMS
        if not cancel.wait(CLAP_RAISE_MS / 1000.0):
            for i in range(2 * REFUSE_SHAKES):
                angle = CENTRE + (REFUSE_DEG if i % 2 == 0 else -REFUSE_DEG)
                self._angles({NECK: max(NECK_MIN, min(NECK_MAX, angle))}, REFUSE_MS)
                if cancel.wait(REFUSE_MS / 1000.0):
                    break
            else:
                self._angles({NECK: CENTRE}, REFUSE_MS)
                cancel.wait(REFUSE_HOLD_S)
        for pose, ms in CLAP_DOWN:
            if pose is last:
                continue
            self._angles(pose, ms)
            time.sleep(ms / 1000.0)
            last = pose

    def _scared(self, cancel):
        """The hesitant "I would rather not": arms half up (SCARED_ARMS) slowly, head slowly away, a tremble there, a slow
        "no", head slowly back, arms home. A cancel is seen between moves; the arms always come home (not cancellable)."""
        if self._angles(dict(SCARED_ARMS, **{NECK: CENTRE}), SCARED_RAISE_MS) is None:
            return
        away = max(NECK_MIN, min(NECK_MAX, CENTRE - SCARED_AWAY))
        if not cancel.wait(SCARED_RAISE_MS / 1000.0):
            self._angles({NECK: away}, SCARED_TURN_MS)
            if not cancel.wait(SCARED_TURN_MS / 1000.0 + SCARED_HOLD_S):
                for i in range(SCARED_TREMBLES):                       # trembling: small quick swings around "away"
                    self._angles({NECK: away + (SCARED_TREMBLE_DEG if i % 2 == 0 else -SCARED_TREMBLE_DEG)}, SCARED_TREMBLE_MS)
                    if cancel.wait(SCARED_TREMBLE_MS / 1000.0):
                        break
                else:
                    for angle in (CENTRE + SCARED_NO_DEG, CENTRE - SCARED_NO_DEG):   # a slow, reluctant no
                        self._angles({NECK: angle}, SCARED_NO_MS)
                        if cancel.wait(SCARED_NO_MS / 1000.0):
                            break
                    else:
                        self._angles({NECK: CENTRE}, SCARED_TURN_MS)
                        cancel.wait(SCARED_TURN_MS / 1000.0 + SCARED_HOLD_S)
        self._angles(dict(CLAP_ARMS_HOME, **{NECK: CENTRE}), REST_MS)
        time.sleep(REST_MS / 1000.0)

    def _settle(self, label):
        """The end of every gesture: the arms down to the standing rest pose and the head to centre, in one smooth servo
        command (REST_MS), after any built-in still playing has ended (a servo command during a motion would fight it, so the
        motion state is polled, at most REST_WAIT_S). The wait for the move to land is not cancellable: the next gesture
        starts from the rest pose, not from arms half-way down."""
        end = time.time() + REST_WAIT_S
        while True:
            state = self._motion_state()
            if state is None:
                return                                        # unreachable: already logged
            if state.get("status") != "run":
                break
            if time.time() >= end:
                self.log("    gesture %s: arms not lowered, the robot is still playing %s" % (label, state.get("name") or "a motion"))
                return
            time.sleep(0.25)
        res = self._angles(REST_POSE, REST_MS)
        if res is None:
            return                                            # refused or gone: already logged
        data = res.get("data")
        stuck = sorted(n for n in REST_POSE if isinstance(data, dict) and data.get(n) is False)
        if stuck:
            self._warn("rest", "    gestures: the robot did not move %s to the rest pose (servo not in work mode?)" % ", ".join(stuck))
        time.sleep(REST_MS / 1000.0)

    # ------------------------------------------------------------ REST
    def _rest(self, method, path, body=None, params=None):
        """One call to the robot; the JSON dict, or None (logged once per kind of failure)."""
        url = "http://%s:%d/v1/%s" % (self.ip, self.port, path)
        if params:
            url += "?" + urlencode(params, doseq=True)
        data = json.dumps(body).encode("utf-8") if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            r = urllib.request.urlopen(req, timeout=self.timeout)
            try:
                res = json.loads(r.read().decode("utf-8", "ignore"))
            finally:
                r.close()
        except urllib.error.HTTPError as e:
            self.stats["failed"] += 1
            self._warn("http", "    gestures: HTTP %s from the robot for %s %s" % (e.code, method, path))
            return None
        except Exception as e:                                # refused, timeout, no route, garbage
            self.stats["failed"] += 1
            self._warn("link", "    gestures: no answer from the robot at %s:%d (%s); Q keeps running without gestures"
                       % (self.ip, self.port, getattr(e, "reason", None) or e))
            return None
        if not isinstance(res, dict):
            self.stats["failed"] += 1
            self._warn("json", "    gestures: unexpected reply for %s %s: %r" % (method, path, res))
            return None
        if res.get("code", 0) != 0:
            self.stats["failed"] += 1
            self._warn("code:" + path, "    gestures: the robot refused %s %s %s: code %s %s" % (method, path, json.dumps(body) if body else "", res.get("code"), res.get("msg", "")))
            return None
        self._warned.clear()                                  # a success: the next failure is worth a line again
        return res

    def _warn(self, key, msg):
        if key not in self._warned:
            self._warned.add(key)
            self.log(msg)

    def _motion_state(self):
        res = self._rest("GET", "motions")
        return (res.get("data") or {}) if res is not None else None

    def _motion(self, operation, name="", direction="", repeat=1):
        if operation == "start" and (name.lower() not in ALLOWED or name.lower() in PLANS):   # the safety rule, whatever called us
            self.log("    gesture refused: %s is not an upper-body motion" % name)
            return None
        motion = {"name": name, "speed": "normal", "repeat": int(repeat)}
        if direction:                                         # the robot's REST schema rejects "direction": "" (HTTP 400 on
            motion["direction"] = direction                   # the real robot's bow); send the key only when there is one
        body = {"operation": operation, "motion": motion, "timestamp": int(time.time() * 1000),
                "version": "v2" if name in LAYERS else "v1"}
        res = self._rest("PUT", "motions", body)
        if res is not None:
            self.stats["sent"] += 1
        return res

    def _angles(self, angles, runtime):
        clean = {}
        for n, d in angles.items():
            if n not in SERVOS:
                continue                                      # legs: never
            lo, hi = (NECK_MIN, NECK_MAX) if n == NECK else (0, 180)
            clean[n] = int(round(min(max(d, lo), hi)))
        if not clean:
            return None
        res = self._rest("PUT", "servos/angles", {"angles": clean, "runtime": int(max(200, min(4000, runtime)))})
        if res is not None:
            self.stats["sent"] += 1
        return res


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Run one gesture the way Q does (use a fake robot to try: yanshee_sim/tests/fake_robot.py).")
    ap.add_argument("cell", nargs="?", default="", help="a gesture cell: wave, bow, 'wave right', RaiseRightHand, clap, 'clap x2', look, talk, none")
    ap.add_argument("--robot", required=True, help="the robot's IP (REST port 9090), or IP:PORT")
    ap.add_argument("--title", default="Talk", help="row title, for the default by kind (e.g. 'Greeting · تحية')")
    ap.add_argument("--text", default="", help="the reply text (the default gesture is paced to its length)")
    a = ap.parse_args()
    g = Gestures().start(a.robot)
    time.sleep(0.3)
    print(g.act(a.title, a.text, a.cell))
    g.wait(40)
    print("done: %s" % g.stats)


if __name__ == "__main__":
    main()
