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
Every gesture ends the same way (voice finished, STOP, a new reply replacing it): once a built-in still playing has ended
(the motion state is polled, bounded), the six arm servos and the head go back to the standing rest pose (REST_POSE below,
the robot's reset pose) in one smooth servo command of about 0.7 s. The legs are never part of it.

Gesture cells:  wave | wave right | bow | raise | stretch | beckon | hug | victory | look | talk | none,
or the exact name of an upper-body built-in from the robot's motion list (RaiseRightHand, H_Wave_R, Hd_SwivelH, ...),
optionally with a direction (left/right/both; forward/left/right for "head") and a repeat count (x2).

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
ALLOWED = {n.lower(): n for n in list(PARAMETRIC) + sorted(HTS) + sorted(LAYERS)}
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


def parse_cell(cell):
    """Gesture cell -> None (empty: use the default), {"none": True}, {"plan": "look"|"talk"}, or
    {"motion": NAME, "direction": D, "repeat": N}; refused names -> {"refused": NAME}."""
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
    if low in ("look", "talk", "head turns", "نظرة", "كلام"):
        return {"plan": "look" if low in ("look", "نظرة") else "talk"}
    if low in ALIASES:
        motion, d = ALIASES[low]
        return {"motion": motion, "direction": direction or d, "repeat": repeat}
    if low not in ALLOWED:
        return {"refused": name}
    motion = ALLOWED[low]
    if motion in PARAMETRIC and PARAMETRIC[motion] and direction not in PARAMETRIC[motion]:
        direction = PARAMETRIC[motion][-1]          # "both" for the hand motions, "right" for head
    return {"motion": motion, "direction": direction, "repeat": repeat}


def plan(title, text, cell=""):
    """What to do for this reply: (label, steps, note). Steps: ("motion", name, direction, repeat) |
    ("look", seconds) | ("talk", seconds) | nothing. The note says what was chosen (and why a cell was refused)."""
    kind = row_kind(title)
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
    if chosen.get("none"):
        return "none", [], "gesture: none (%s)%s" % (kind, why)
    if chosen.get("plan") == "look":
        return "look", [("look", 2.0)], "gesture: a look toward the listener (%s)%s" % (kind, why)
    if chosen.get("plan") == "talk":
        secs = talk_seconds(text)
        return "talk", [("talk", secs)], "gesture: head turns + hands for ~%.0f s (%s)%s" % (secs, kind, why)
    label = chosen["motion"] + (" " + chosen["direction"] if chosen["direction"] else "") + (" x%d" % chosen["repeat"] if chosen["repeat"] > 1 else "")
    return label, [("motion", chosen["motion"], chosen["direction"], chosen["repeat"])], "gesture: %s (%s)%s" % (label, kind, why)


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
    def act(self, title, text, cell=""):
        """A reply starts: choose the gesture and run it in the background. Returns a short note (None when off)."""
        if not self.enabled:
            return None
        try:
            label, steps, note = plan(title, text, cell)
        except Exception as e:                                # never into the pipeline
            self.log("    gesture choice failed: %s" % e)
            return None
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
        if operation == "start" and name.lower() not in ALLOWED:   # the safety rule, whatever called us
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
    ap.add_argument("cell", nargs="?", default="", help="a gesture cell: wave, bow, 'wave right', RaiseRightHand, look, talk, none")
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
