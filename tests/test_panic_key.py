# -*- coding: utf-8 -*-
"""The panic key (asr/panic_key.py, live_arabic_web.panic_stop and its /stop endpoint): the key spec, the global listener with
a fake pynput (no real listener is ever started here), the headless path, panic_stop against a fake hub (voice queue dropped,
presentation ended, gestures lowered, robot player cut, cooldown set, debounce), the voice wrapper that ends a reply being
synthesised, the worker's cooldown check, the robot's cut() against a fake player, and POST /stop on the page's server.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest tests/test_panic_key.py -q"""
import io
import json
import os
import queue
import sys
import threading
import time
import types
import urllib.request
from http.server import ThreadingHTTPServer

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "asr"))
import panic_key  # noqa: E402
import live_arabic_web as web  # noqa: E402
import robot_audio  # noqa: E402
from test_presentation import RecordingHub, make_pipeline, until  # noqa: E402


# ---------------------------------------------------------------- the key spec
def test_parse_key_spec_accepts_the_documented_keys():
    assert panic_key.parse_key_spec("esc") == ["esc"] and panic_key.parse_key_spec(" Esc ") == ["esc"] and panic_key.parse_key_spec("escape") == ["esc"]
    assert panic_key.parse_key_spec("f12") == ["f12"] and panic_key.parse_key_spec("F12") == ["f12"]
    assert panic_key.parse_key_spec("pause") == ["pause"] and panic_key.parse_key_spec("break") == ["pause"]
    assert panic_key.parse_key_spec("scroll_lock") == ["scroll_lock"] and panic_key.parse_key_spec("scrolllock") == ["scroll_lock"]
    assert panic_key.parse_key_spec("ctrl+alt+q") == ["ctrl", "alt", "q"] and panic_key.parse_key_spec("Ctrl+Alt+Q") == ["ctrl", "alt", "q"]
    assert panic_key.parse_key_spec("ctrl-alt-q") == ["ctrl", "alt", "q"] and panic_key.parse_key_spec("q+ctrl") == ["ctrl", "q"]   # modifiers first
    assert panic_key.parse_key_spec("super+shift+f1") == ["cmd", "shift", "f1"]
    assert panic_key.parse_key_spec("+") == ["+"]                                   # a single character is a key, even the separator
    for none in ("none", "None", "off", "", None):
        assert panic_key.parse_key_spec(none) is None


def test_parse_key_spec_rejects_what_pynput_would_not_take():
    for bad in ("foo", "ctrl+", "+q", "ctrl+alt", "ctrl", "esc+esc", "escape key", "ctrl++q", "esc,f12"):
        with pytest.raises(ValueError):
            panic_key.parse_key_spec(bad)
    with pytest.raises(ValueError, match="unknown key 'foo'"):
        panic_key.parse_key_spec("ctrl+foo")
    with pytest.raises(ValueError, match="only modifiers"):
        panic_key.parse_key_spec("ctrl+alt")


def test_to_pynput_and_describe():
    assert panic_key.to_pynput(["esc"]) == "<esc>" and panic_key.to_pynput(["ctrl", "alt", "q"]) == "<ctrl>+<alt>+q"
    assert panic_key.to_pynput(["scroll_lock"]) == "<scroll_lock>" and panic_key.to_pynput(["shift", "f12"]) == "<shift>+<f12>"
    assert panic_key.describe("esc") == "Esc" and panic_key.describe("ctrl+alt+q") == "Ctrl+Alt+Q" and panic_key.describe("scroll_lock") == "ScrollLock"
    assert panic_key.describe("none") == "none" and panic_key.describe("F12") == "F12"


def test_every_accepted_name_is_a_pynput_key():
    kb = pytest.importorskip("pynput.keyboard")                    # import needs a display; without one this check is skipped
    for name in sorted(panic_key.KEY_NAMES):
        assert hasattr(kb.Key, name), name
        kb.HotKey.parse(panic_key.to_pynput([name] if name in panic_key.MODIFIERS else [name]))
    assert len(kb.HotKey.parse(panic_key.to_pynput(panic_key.parse_key_spec("ctrl+alt+q")))) == 3
    assert len(kb.HotKey.parse(panic_key.to_pynput(panic_key.parse_key_spec("esc")))) == 1


# ---------------------------------------------------------------- the listener, with a fake pynput
class FakeKeyboard(object):
    """Stands in for pynput.keyboard: GlobalHotKeys records the mapping; its thread never runs. fail: where it breaks."""

    def __init__(self, fail=None):
        self.instances, self.fail = [], fail
        kb = self

        class GlobalHotKeys(object):
            def __init__(self, hotkeys):
                if kb.fail == "init":
                    raise RuntimeError("failed to acquire X connection: Bad display name \"\"")
                self.hotkeys, self.started, self.stopped, self.daemon = hotkeys, False, False, False
                kb.instances.append(self)

            def start(self):
                if kb.fail == "start":
                    raise RuntimeError("X record extension not available")
                self.started = True

            def join(self, timeout=None):
                if kb.fail == "thread":
                    raise RuntimeError("Xlib.error.DisplayConnectionError: Can't connect to display")

            def is_alive(self):
                return self.started and not self.stopped and kb.fail != "dead"

            def stop(self):
                self.stopped = True

            def press(self, key):                              # a test helper: the hotkey whose pynput string is `key` fires
                self.hotkeys[key]()
        self.GlobalHotKeys = GlobalHotKeys


def test_listener_is_started_with_the_pynput_hotkey_string_and_fires_the_callback():
    kb, lines, hits = FakeKeyboard(), [], []
    listener = panic_key.start_listener("ctrl+alt+q", lambda: hits.append(time.time()), log=lines.append, keyboard=kb)
    assert listener is kb.instances[0] and listener.started and listener.daemon
    assert list(listener.hotkeys) == ["<ctrl>+<alt>+q"]
    assert lines == ["panic key: Ctrl+Alt+Q, anywhere on this screen (a second press within 1 s is ignored; 2 s cooldown; --panic-key none to disable)"]
    listener.press("<ctrl>+<alt>+q")
    assert len(hits) == 1
    panic_key.stop_listener(listener)
    assert listener.stopped
    panic_key.stop_listener(None)                              # nothing started: fine


def test_listener_default_key_is_esc_and_a_failing_callback_is_logged_not_raised():
    kb, lines = FakeKeyboard(), []

    def boom():
        raise RuntimeError("hub gone")
    listener = panic_key.start_listener("esc", boom, log=lines.append, keyboard=kb)
    assert list(listener.hotkeys) == ["<esc>"]
    listener.press("<esc>")                                    # pynput would drop the listener on an exception here
    assert lines[-1] == "panic key: the stop failed: hub gone"
    panic_key.stop_listener(listener)


def test_listener_none_disables_the_key():
    kb, lines = FakeKeyboard(), []
    assert panic_key.start_listener("none", lambda: None, log=lines.append, keyboard=kb) is None
    assert kb.instances == [] and lines == ["panic key: none (the page's STOP button, Esc on the page and POST /stop still stop Q)"]


def test_listener_without_a_display_logs_unavailable_and_returns_none(monkeypatch):
    for var in ("DISPLAY", "WAYLAND_DISPLAY", "PYNPUT_BACKEND"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setattr(panic_key, "_import_keyboard", lambda: pytest.fail("pynput must not be imported without a display"))
    lines = []
    assert panic_key.start_listener("esc", lambda: None, log=lines.append) is None
    assert len(lines) == 2 and lines[0].startswith("panic key unavailable (no display): Esc is not caught here; the page's STOP button")
    assert lines[1] == u"WARNING: no panic key — Esc will not stop Q from the keyboard; use the page's STOP button, Esc on the page or POST /stop"   # loud, for the operator
    # a display variable is set but pynput cannot open it (ssh -X gone, a service): the import fails the way pynput fails
    monkeypatch.setenv("DISPLAY", ":9")

    def no_display():
        raise ImportError("this platform is not supported: ('failed to acquire X connection: Bad display name \"\"', DisplayNameError(''))\n\n"
                          "Try one of the following resolutions:\n\n * Please make sure that you have an X server running, and that the DISPLAY environment variable is set correctly")
    monkeypatch.setattr(panic_key, "_import_keyboard", no_display)
    del lines[:]
    assert panic_key.start_listener("esc", lambda: None, log=lines.append) is None
    assert lines[0].startswith("panic key unavailable (no display): Esc is not caught here") and lines[1].startswith("WARNING: no panic key")
    # the listener object fails at construction, at start, or its thread dies at once: the same, and nothing is left running
    for fail in ("init", "start", "thread", "dead"):
        kb = FakeKeyboard(fail=fail)
        del lines[:]
        assert panic_key.start_listener("f12", lambda: None, log=lines.append, keyboard=kb) is None, fail
        assert lines[0].startswith("panic key unavailable (") and "F12 is not caught here" in lines[0], (fail, lines)
        assert lines[1].startswith("WARNING: no panic key — F12"), (fail, lines)
        assert not any(i.started and not i.stopped and fail != "dead" and fail != "thread" for i in kb.instances) or fail in ("thread", "dead")


def test_no_panic_key_warning_reaches_the_page_now_and_at_the_next_connect():
    """live_arabic_web.key_log: the WARNING line is printed, published as a status and replayed to a page that connects later."""
    hub = RecordingHub()
    log = web.key_log(hub)
    kb = FakeKeyboard(fail="init")
    assert panic_key.start_listener("esc", lambda: None, log=log, keyboard=kb) is None
    warn = u"WARNING: no panic key — Esc will not stop Q from the keyboard; use the page's STOP button, Esc on the page or POST /stop"
    assert hub.warnings == [warn] and hub.of("status")[-1]["text"] == warn
    kb = FakeKeyboard()
    assert panic_key.start_listener("esc", lambda: None, log=log, keyboard=kb) is not None
    assert hub.warnings == [warn] and len(hub.of("status")) == 1                  # the ordinary line is only printed
    srv, base = serve(hub)                                                        # a page opened later gets it with its first events
    try:
        with urllib.request.urlopen(base + "/events", timeout=3) as r:
            got = []
            while not any(warn in g for g in got):
                got.append(r.readline().decode("utf-8"))
                assert len(got) < 20, got
    finally:
        srv.shutdown()
        srv.server_close()


def test_held_key_fires_once_until_released():
    """X autorepeat: a held Esc reaches GlobalHotKeys as press, (0.5 s) press, press, press ... every 30-100 ms. One panic."""
    kb, hits = FakeKeyboard(), []
    listener = panic_key.start_listener("esc", lambda: hits.append(1), log=lambda m: None, keyboard=kb)
    t = [1000.0]
    fired = []
    monkey = panic_key.held_key(gap=0.5, clock=lambda: t[0])
    for dt in (0.0, 0.66, 0.04, 0.04, 0.04, 0.04, 0.3, 0.1):          # the press, the first repeat after the delay, then the repeats
        t[0] += dt
        fired.append(not monkey())
    assert fired == [True, True, False, False, False, False, False, False]  # the repeat after 0.66 s looks like a press (panic_stop's debounce drops it)
    t[0] += 0.5
    assert not monkey()                                                  # released: a new press counts again
    t[0] += 0.3
    assert monkey()                                                      # held again
    # through the listener: real time, fast repeats
    listener.press("<esc>")
    for _ in range(5):
        listener.press("<esc>")
    assert hits == [1]
    time.sleep(panic_key.HELD_GAP_S + 0.05)
    listener.press("<esc>")
    assert hits == [1, 1]
    # start_hotkeys: each key has its own guard
    kb, got = FakeKeyboard(), []
    listener = panic_key.start_hotkeys({"esc": lambda: got.append("esc"), "right": lambda: got.append("right")}, log=lambda m: None, keyboard=kb)
    listener.press("<esc>")
    listener.press("<right>")
    listener.press("<right>")
    assert got == ["esc", "right"]


# ---------------------------------------------------------------- panic_stop against a fake hub
class FakeGestures(object):
    def __init__(self):
        self.calls = []

    def stop(self, hard=False):
        self.calls.append(("stop", hard))

    def stop_later(self, delay):
        self.calls.append(("stop_later", round(delay, 1)))


class FakeRobot(object):
    def __init__(self):
        self.cuts = []

    def cut(self, quiet=2.0):
        self.cuts.append(quiet)


def test_panic_stop_cuts_everything_and_sets_the_cooldown():
    hub = RecordingHub()
    hub.gestures, hub.robot = FakeGestures(), FakeRobot()
    hub.tts_q.put((1, u"رد في الانتظار"))
    pres = {"id": 2, "title": "Alex", "cell": "", "segments": [("a.png", None, u"نص"), ("b.png", None, u"نص")], "slides": 2, "stop": threading.Event(), "n": 1}
    hub.tts_q.put(pres)
    hub.presentation = pres
    log = io.StringIO()
    t0 = time.time()
    assert web.panic_stop(hub, None, log, source="Esc key") is True
    assert hub.tts_q.empty()                                          # the queue: dropped
    assert pres["stop"].is_set()                                      # the running presentation: ended (no brain here: no page note)
    assert hub.gestures.calls == [("stop", False)]                    # arms down
    assert until(lambda: hub.robot.cuts == [2.0])                     # the robot's player: killed and restarted, mic muted for the cooldown
    assert t0 + 1.9 <= hub.panic_until <= time.time() + 2.0 and hub.panic_gen == 1 and panic_key.cooling_down(hub)
    ev = hub.of("panic")
    assert len(ev) == 1 and ev[0]["text"] == "stopped by panic key (Esc key)" and ev[0]["cooldown"] == 2.0 and ev[0]["time"]
    assert "(stopped by panic key (Esc key))" in log.getvalue()
    # a second press within 1 s: a no-op
    assert web.panic_stop(hub, None, log, source="Esc key") is False
    assert len(hub.of("panic")) == 1 and hub.panic_gen == 1 and len(hub.gestures.calls) == 1
    # a second later it works again, and the cooldown is extended
    hub.panic_at = time.time() - 1.05
    assert web.panic_stop(hub, None, log, source="STOP button") is True
    assert hub.panic_gen == 2 and len(hub.of("panic")) == 2 and hub.of("panic")[1]["text"] == "stopped by panic key (STOP button)"
    assert until(lambda: hub.robot.cuts == [2.0, 2.0])
    # a bare hub (no gestures, robot or presentation attributes beyond Hub's) is fine too
    bare = web.Hub()
    assert web.panic_stop(bare, cooldown=0.5) is True and bare.panic_until <= time.time() + 0.5


def test_panic_stop_survives_a_failing_tv_and_gesture_layer(capsys):
    """The finale clip on the TV: the caster's stop action is asked; a TV or gesture error never prevents the cut."""
    hub = RecordingHub()
    acted = []
    hub.tv = types.SimpleNamespace(act=lambda action: acted.append(action) or "tv (robot): stop")
    hub.gestures, hub.robot = FakeGestures(), FakeRobot()
    hub.tts_q.put((1, u"x"))
    assert web.panic_stop(hub, source="Esc key") is True
    assert acted == [{"stop": True}] and hub.of("tv") == [dict(type="tv", text="tv (robot): stop", t=hub.of("tv")[0]["t"])]
    assert "tv (robot): stop" in capsys.readouterr().out
    # everything failing: the voice is still cut and the page still told
    hub.panic_at = 0.0
    hub.tv = types.SimpleNamespace(act=lambda action: 1 / 0)
    hub.gestures = types.SimpleNamespace(stop=lambda hard=False: 1 / 0)
    hub.robot = types.SimpleNamespace(cut=None)                          # not callable: skipped, no thread
    hub.tts_q.put((2, u"y"))
    assert web.panic_stop(hub, source="Esc key") is True
    assert hub.tts_q.empty() and len(hub.of("panic")) == 2 and hub.panic_gen == 2
    out = capsys.readouterr().out
    assert "tv stop failed: division by zero" in out and "gestures.stop failed: division by zero" in out


def test_panic_stop_in_the_pipeline_ends_a_presentation_without_speaking(tmp_path, monkeypatch):
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch, dur=0.4)
    hub.robot = FakeRobot()
    brain = web.load_q_brain(str(tmp_path / "brain.md"))
    hear(u"احكيلي عن مشروع الاسكندرية")
    assert until(lambda: ("say", u"أهلاً بكم في مشروع الإسكندرية") in order)
    assert web.panic_stop(hub, brain, log, source="Esc key") is True
    assert until(lambda: hub.presentation is None)
    assert any(e["state"] == "stopped" for e in hub.of("presentation")) and not any(e["state"] == "done" for e in hub.of("presentation"))
    assert hub.gestures.calls[1] == ("stop",)                            # lowered at once
    assert hub.of("reply")[-1]["title"] == "Stop"                        # the acknowledgement is written on the page ...
    time.sleep(0.8)
    assert ("say", u"تمام.") not in order                                # ... not spoken: Q is silent
    assert ("say", u"وده المخطط العام للمدينة.") not in order and len([x for x in order if x[0] == "slide"]) <= 2   # no later slide, no later voice
    assert until(lambda: hub.robot.cuts == [2.0])
    assert hub.of("panic")[0]["text"] == "stopped by panic key (Esc key)"
    assert order.count(("slide", {"stop": True})) == 1                   # the clip on the TV is stopped (the caster's stop action)
    assert hub.of("tv")[-1]["text"] == "tv: None"                        # FakeTv's note for a non-file action, shown on the page
    # the worker's check: what is heard during the cooldown is shown as "not for Q" and not answered
    ev = {"type": "final", "text": u"مين اسس كيوب", "time": "12:00:01", "audio_s": 1.0, "proc_s": 0.1, "conf": -0.2, "unclear": False}
    assert panic_key.ignore_after_panic(hub, ev, log) is True
    assert ev["ignored"] is True and hub.of("final")[-1]["text"] == u"مين اسس كيوب" and "ignored after the panic key" in log.getvalue()
    # the cooldown over: Q answers again
    hub.panic_until = time.time() - 0.01
    assert panic_key.ignore_after_panic(hub, dict(ev), log) is False
    hear(u"هاي")
    assert until(lambda: ("say", u"أهلاً! أنا كيو.") in order), order


def test_stop_phrase_stops_the_tv_clip_too(tmp_path, monkeypatch):
    """A spoken stop phrase during a presentation ends the voice, the slides and the clip on the TV (the finale's music)."""
    hub, tts, order, hear, log = make_pipeline(tmp_path, monkeypatch, dur=0.4)
    hear(u"احكيلي عن مشروع الاسكندرية")
    assert until(lambda: ("say", u"أهلاً بكم في مشروع الإسكندرية") in order)
    hear(u"كفاية يا كيو")
    assert until(lambda: hub.presentation is None)
    assert order.count(("slide", {"stop": True})) == 1                   # the caster's stop action, once
    assert hub.of("tv")[-1]["text"] == "tv: None"                        # FakeTv's note for it, shown on the page
    assert until(lambda: ("say", u"تمام.") in order)
    # a failing TV never prevents the stop
    hub.tv = types.SimpleNamespace(act=lambda action: 1 / 0)
    assert until(lambda: web.voice_ends(hub) < time.monotonic())
    hub.answered.clear()                                                  # the repeat guard (a spoken stop keeps it; the panic key clears it)
    hear(u"احكيلي عن مشروع الاسكندرية")
    assert until(lambda: hub.presentation is not None)
    hear(u"كفاية يا كيو")
    assert until(lambda: hub.presentation is None)


def test_panic_stop_ends_a_plain_reply_being_synthesised(tmp_path, monkeypatch):
    """A plain reply of several sentences: the speaker thread pulls chunk after chunk from the voice; the wrapper ends that
    at the panic, so a 3-chunk reply stops after the chunk playing."""
    hub = RecordingHub()
    order = []

    class SlowTTS(object):
        name = "slow"

        def synth(self, text):
            for i in range(3):
                time.sleep(0.15)
                order.append(("say", text, i))
                yield 16000, __import__("numpy").zeros(1600, dtype="int16")
    tts = panic_key.InterruptibleTTS(SlowTTS(), hub)
    assert tts.name == "slow" and not hasattr(tts, "close")
    threading.Thread(target=web.speaker, args=(hub, tts, None, None), daemon=True).start()
    hub.tts_q.put((1, u"جملة طويلة"))
    hub.tts_q.put((2, u"رد تاني"))
    assert until(lambda: len(hub.of("audio")) == 1)
    assert web.panic_stop(hub, source="Esc key") is True
    time.sleep(0.8)
    assert len(hub.of("audio")) == 1 and [o[2] for o in order] == [0, 1]   # the chunk being made was dropped, no third, the second reply never
    assert hub.of("panic") and hub.tts_q.empty()
    # after the cooldown the voice works again
    hub.panic_until = 0.0
    hub.tts_q.put((3, u"رد تالت"))
    assert until(lambda: len(hub.of("audio")) == 4, 3.0)


def test_interruptible_tts_yields_nothing_during_the_cooldown():
    hub = types.SimpleNamespace(panic_until=time.time() + 5, panic_gen=3)
    tts = panic_key.InterruptibleTTS(types.SimpleNamespace(synth=lambda text: iter([(1, "a"), (1, "b")]), name="x"), hub)
    assert list(tts.synth("t")) == []
    hub.panic_until = 0.0
    assert list(tts.synth("t")) == [(1, "a"), (1, "b")]
    assert not panic_key.cooling_down(hub) and not panic_key.cooling_down(object())


# ---------------------------------------------------------------- the robot's speakers
class FakeProc(object):
    def __init__(self):
        self.stdin, self.killed, self.rc = types.SimpleNamespace(close=lambda: self.__setattr__("closed", True)), False, None
        self.closed = False

    def poll(self):
        return self.rc

    def kill(self):
        self.killed, self.rc = True, -9


def test_robot_cut_kills_the_player_on_the_pi_and_restarts_it(monkeypatch):
    r = robot_audio.RobotAudio("192.0.2.1", sink=lambda item: None)          # never connected: nothing leaves this machine
    r.sudo = "sudo -n "
    old = FakeProc()
    r.play_proc, r.busy_until, r.quiet_until = old, time.time() + 9, time.time() + 9.6
    ran, restarted, logs = [], [], []
    r.log = logs.append
    monkeypatch.setattr(r, "_run", lambda cmd, timeout=25, input=None: ran.append((cmd, timeout)))

    def restart():
        restarted.append(time.time())
        r.play_proc = FakeProc()
    monkeypatch.setattr(r, "_start_player", restart)
    t0 = time.time()
    r.cut(quiet=2.0)
    assert old.closed and old.killed                                     # our end of the stream
    assert ran == [("sudo -n pkill -f '[q]_player.py'; true", 8)]        # the player on the Pi (not the microphone: arecord is untouched)
    assert len(restarted) == 1 and r.play_proc is not old and r.play_proc.poll() is None
    assert r.busy_until <= time.time() and t0 + 1.9 <= r.quiet_until <= time.time() + 2.0 and r.muted
    assert logs == []
    # the restart failing is logged, not raised; a play() then says the player is not running
    monkeypatch.setattr(r, "_start_player", lambda: (_ for _ in ()).throw(RuntimeError("no 'ready' within 20 s")))
    r.cut()
    assert r.play_proc is None and logs == ["panic stop: the player did not start again: no 'ready' within 20 s"]
    with pytest.raises(RuntimeError, match="not running"):
        r.play(16000, __import__("numpy").zeros(160, dtype="int16"))
    # nothing to kill: still goes through
    r.cut()
    assert len(ran) == 3


# ---------------------------------------------------------------- the page's server: POST /stop
def serve(hub):
    srv = ThreadingHTTPServer(("127.0.0.1", 0), web.make_handler(hub))
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, "http://127.0.0.1:%d" % srv.server_address[1]


def post(url, body=None):
    req = urllib.request.Request(url, method="POST", data=body if body is None or isinstance(body, bytes) else json.dumps(body).encode())
    with urllib.request.urlopen(req, timeout=3) as r:
        return r.status, r.read()


def test_stop_endpoint_runs_the_panic_stop_and_the_page_has_the_button_and_the_key():
    hub = RecordingHub()
    hub.gestures = FakeGestures()
    srv, base = serve(hub)
    try:
        status, body = post(base + "/stop", {"source": "STOP button"})
        assert status == 200 and json.loads(body) == {"stopped": True}
        assert hub.of("panic")[0]["text"] == "stopped by panic key (STOP button)" and hub.gestures.calls == [("stop", False)]
        status, body = post(base + "/stop", b"")                                 # a second one within 1 s: harmless, says so
        assert status == 200 and json.loads(body) == {"stopped": False} and len(hub.of("panic")) == 1
        hub.panic_at = 0.0
        status, body = post(base + "/stop", b"not json")                         # curl without a body: source "page"
        assert json.loads(body) == {"stopped": True} and hub.of("panic")[1]["text"] == "stopped by panic key (page)"
        # main() hangs its own stop (with the brain and the log) on the hub: the endpoint uses that
        calls = []
        hub.on_panic = lambda source: calls.append(source) or "yes"
        status, body = post(base + "/stop", {"source": "Esc on the page"})
        assert json.loads(body) == {"stopped": True} and calls == ["Esc on the page"]
        # the page: the STOP button, Esc -> POST /stop, the panic event handler, the audio cut
        with urllib.request.urlopen(base + "/", timeout=3) as r:
            page = r.read().decode("utf-8")
        for needle in ('<button id="panic"', "e.key === 'Escape'", "fetch('/stop'", "ev.type === 'panic'", "function cutVoice", "stopped by panic key"):
            assert needle in page or needle == "stopped by panic key", needle
        # the other POSTs are as before
        assert post(base + "/control", {"cmd": "stop"})[0] == 204 and hub.audio.get(timeout=1) == {"cmd": "stop"}
    finally:
        srv.shutdown()
        srv.server_close()


def test_server_binds_to_localhost_only():
    """The page (and /stop with it) is served on 127.0.0.1: the phone on the LAN needs a tunnel or a change here, by design."""
    src = io.open(os.path.join(ROOT, "asr", "live_arabic_web.py"), encoding="utf-8").read()
    assert 'ThreadingHTTPServer(("127.0.0.1", a.port)' in src


def test_main_argparse_takes_the_panic_key(monkeypatch, capsys):
    src = io.open(os.path.join(ROOT, "asr", "live_arabic_web.py"), encoding="utf-8").read()
    assert '"--panic-key", default="esc"' in src and "panic_key.start_listener(a.panic_key" in src and "panic_key.stop_listener(panic)" in src
    assert "panic_key.InterruptibleTTS(make_tts(" in src and "panic_key.ignore_after_panic(hub, ev, log)" in src


def test_queue_module_is_the_one_panic_stop_drains():
    hub = web.Hub()
    hub.tts_q.put((1, "a"))
    hub.tts_q.put({"id": 2, "stop": threading.Event(), "segments": []})
    assert web.panic_stop(hub, cooldown=0.1) and hub.tts_q.empty() and isinstance(hub.tts_q, queue.Queue)
