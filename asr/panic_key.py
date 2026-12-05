# -*- coding: utf-8 -*-
"""The panic key: one key, pressed anywhere on the laptop, and Q stops talking (live_arabic_web.py --panic-key, default esc).
Also the show's other global keys (start_hotkeys: → / ← for the awards ceremony, q_awards.py), in the same listener.

  python3 asr/live_arabic_web.py ... --panic-key esc          # default: Esc, whatever window is focused (the TV casting window, a browser)
  python3 asr/live_arabic_web.py ... --panic-key ctrl+alt+q   # a combination, when Esc is needed by something else on the screen
  python3 asr/live_arabic_web.py ... --panic-key none         # no global key (the page's STOP button, Esc on the page and POST /stop stay)

The key is caught with pynput's global keyboard listener (GlobalHotKeys, an X11 record context on this laptop: it sees the key
in every window and does not stop the focused window from seeing it too). Without a display (ssh, a service without
DISPLAY) the listener cannot start: that is logged as "panic key unavailable (no display)" and the pipeline runs on; the
page's STOP button and Esc on the page still work. What a panic does is live_arabic_web.panic_stop(); this module holds the
parts that need no hub: the key spec, the listener, the voice wrapper that drops the chunks still being synthesised, and
the "ignore what was heard" cooldown check used by the worker.
"""
import os
import sys
import time

COOLDOWN_S = 2.0      # after a panic Q ignores what it hears this long (and the voice makes no sound), then listens again
DEBOUNCE_S = 1.0      # a second press within this time is a no-op
HELD_GAP_S = 0.5      # a key held down: X autorepeat delivers release+press pairs every 30-100 ms, which GlobalHotKeys fires on; a press
                      # this soon after the previous one is the key still held, not a new press, until a gap this long (= released)
UNAVAILABLE = "WARNING: no panic key — %s will not stop Q from the keyboard; use the page's STOP button, Esc on the page or POST /stop"

MODIFIERS = ("ctrl", "alt", "shift", "cmd")
# pynput.keyboard.Key names (pynput 1.7): accepted as written, case-insensitive
KEY_NAMES = frozenset(MODIFIERS + (
    "alt_r", "alt_gr", "ctrl_r", "shift_r", "cmd_r", "backspace", "caps_lock", "delete", "down", "end", "enter", "esc",
    "home", "insert", "left", "menu", "num_lock", "page_down", "page_up", "pause", "print_screen", "right", "scroll_lock",
    "space", "tab", "up", "media_play_pause", "media_volume_mute", "media_volume_down", "media_volume_up",
    "media_previous", "media_next") + tuple("f%d" % i for i in range(1, 21)))
ALIASES = {"escape": "esc", "control": "ctrl", "option": "alt", "super": "cmd", "win": "cmd", "windows": "cmd", "meta": "cmd",
           "command": "cmd", "scrolllock": "scroll_lock", "scroll": "scroll_lock", "break": "pause", "printscreen": "print_screen",
           "prtsc": "print_screen", "return": "enter", "del": "delete", "pgup": "page_up", "pgdn": "page_down", "numlock": "num_lock",
           "capslock": "caps_lock", "ins": "insert"}
NONE = ("none", "off", "")


def parse_key_spec(spec):
    """'esc', 'f12', 'pause', 'scroll_lock', 'ctrl+alt+q', ... -> the list of key names (pynput's), lower-case, modifiers first;
    'none'/'off' -> None (no key). Separators: + or - (so 'ctrl-alt-q' works too). ValueError for anything else: an unknown
    name, an empty part, the same key twice, only modifiers with nothing to press with them."""
    if spec is None:
        return None
    text = spec.strip().lower()
    if text in NONE:
        return None
    parts = [text] if len(text) == 1 else [p.strip() for p in text.replace("-", "+").split("+")]
    keys = []
    for p in parts:
        p = ALIASES.get(p, p)
        if p in KEY_NAMES or (len(p) == 1 and p.isprintable() and not p.isspace()):
            keys.append(p)
        else:
            raise ValueError("unknown key %r in --panic-key %r (use esc, f12, pause, scroll_lock, a letter, or a combination like ctrl+alt+q; none disables)" % (p, spec))
    if len(set(keys)) != len(keys):
        raise ValueError("a key is repeated in --panic-key %r" % spec)
    mods = [k for k in keys if k in MODIFIERS]
    rest = [k for k in keys if k not in MODIFIERS]
    if not rest:
        raise ValueError("--panic-key %r is only modifiers; add the key to press with them (e.g. ctrl+alt+q)" % spec)
    return mods + rest


def to_pynput(keys):
    """The key list -> the string pynput.keyboard.HotKey.parse understands: '<ctrl>+<alt>+q', '<esc>'."""
    return "+".join(k if len(k) == 1 else "<%s>" % k for k in keys)


def describe(spec):
    """'ctrl+alt+q' -> 'Ctrl+Alt+Q', 'esc' -> 'Esc', 'none' -> 'none'; for messages and the page."""
    keys = parse_key_spec(spec)
    if keys is None:
        return "none"
    return "+".join(k.upper() if len(k) == 1 else k.replace("_", " ").title().replace(" ", "") for k in keys)


def _import_keyboard():
    from pynput import keyboard          # raises ImportError without a display ("this platform is not supported ... DISPLAY")
    return keyboard


def start_listener(spec, on_panic, log=print, keyboard=None):
    """Start the global listener for the key spec (parse_key_spec); on_panic() is called in the listener's thread at each press
    (exceptions in it are logged, never kill the listener). Returns the listener (stop_listener() ends it) or None: spec none,
    or the listener cannot run here (no display, pynput missing or failing), which is logged as "panic key unavailable" and
    is not an error: the page's STOP button, Esc on the page and POST /stop still work. keyboard: the pynput.keyboard module
    (tests pass a fake); default: imported here, only when needed. Several keys at once: start_hotkeys()."""
    keys = parse_key_spec(spec)
    if keys is None:
        log("panic key: none (the page's STOP button, Esc on the page and POST /stop still stop Q)")
        return None
    label = describe(spec)
    listener = _start({to_pynput(keys): _safe(on_panic, log, "panic key: the stop failed")}, label, log, keyboard)
    if listener is not None:
        log("panic key: %s, anywhere on this screen (a second press within %.0f s is ignored; %.0f s cooldown; --panic-key none to disable)" % (label, DEBOUNCE_S, COOLDOWN_S))
    return listener


def start_hotkeys(hotkeys, log=print, keyboard=None, names=None):
    """Several global keys in one listener: hotkeys = {"esc": on_panic, "right": on_next, "left": on_prev, ...} (key specs as
    parse_key_spec takes them; a spec of none/None is skipped, so {"none": cb} alone starts nothing). Each callback runs in the
    listener's thread; an exception in it is logged, never raised. names: {spec: "what it does"} for the log line. Returns the
    listener (stop_listener() ends it) or None when nothing can be caught here (logged, as start_listener does: the page's
    buttons and routes still work). ValueError for a bad spec or the same key twice."""
    mapping, labels, seen = {}, [], set()
    for spec, cb in hotkeys.items():
        keys = parse_key_spec(spec)
        if keys is None:
            continue
        py = to_pynput(keys)
        if py in seen:
            raise ValueError("the key %s is registered twice" % describe(spec))
        seen.add(py)
        what = (names or {}).get(spec, "")
        label = describe(spec) + (" (%s)" % what if what else "")
        labels.append(label)
        mapping[py] = _safe(cb, log, "hotkey %s: the action failed" % describe(spec))
    if not mapping:
        log("hotkeys: none (the page's buttons and POST routes still work)")
        return None
    label = ", ".join(labels)
    listener = _start(mapping, label, log, keyboard)
    if listener is not None:
        log("hotkeys: %s, anywhere on this screen" % label)
    return listener


def _safe(cb, log, what):
    """cb wrapped for the listener: an exception is logged, never raised (the listener thread must live on); a held key fires
    once (held_key below)."""
    held = held_key()

    def fire():
        if held():
            return
        try:
            cb()
        except Exception as e:                 # the listener thread must live on
            log("%s: %s" % (what, e))
    return fire


def held_key(gap=HELD_GAP_S, clock=time.monotonic):
    """The hold guard: returns check(), True when this activation is the key still held down. pynput's GlobalHotKeys fires
    once per press and resets at the release; X autorepeat delivers release+press pairs while the key is held (every 30-100 ms
    after ~0.5 s), so a held Esc fired a panic a second (the debounce admits one per DEBOUNCE_S; two within 3 s end the awards
    ceremony). An activation less than `gap` s after the previous one (accepted or not) is the hold going on and is dropped;
    the key counts as released once `gap` s pass without one."""
    last = [None]

    def check():
        now = clock()
        held = last[0] is not None and now - last[0] < gap
        last[0] = now
        return held
    return check


def _start(mapping, label, log, keyboard):
    """One pynput GlobalHotKeys for mapping {pynput string: callback}; None (logged "panic key unavailable (...)" and then a
    loud "WARNING: no panic key — ..." line, which live_arabic_web shows on the page too) when it cannot run here: no
    display, pynput missing, or the listener failing at construction, start or in its first 0.3 s."""
    if keyboard is None and sys.platform.startswith("linux") and not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY") or os.environ.get("PYNPUT_BACKEND")):
        log("panic key unavailable (no display): %s is not caught here; the page's STOP button, Esc on the page and POST /stop still stop Q" % label)
        log(UNAVAILABLE % label)
        return None
    try:
        kb = keyboard or _import_keyboard()
        listener = kb.GlobalHotKeys(mapping)
        listener.daemon = True
        listener.start()
        if hasattr(listener, "join"):
            listener.join(0.3)                 # pynput re-raises here what killed the thread at start (no X record extension, ...)
        if hasattr(listener, "is_alive") and not listener.is_alive():
            raise RuntimeError("the listener thread ended at once")
    except Exception as e:
        why = str(e).split("\n")[0][:160]
        log("panic key unavailable (%s): %s is not caught here; the page's STOP button, Esc on the page and POST /stop still stop Q"
            % ("no display" if "DISPLAY" in str(e) or "display" in str(e).lower() else why, label))
        log(UNAVAILABLE % label)
        return None
    return listener


def stop_listener(listener):
    """End the listener started by start_listener() (None is fine)."""
    if listener is None:
        return
    try:
        listener.stop()
    except Exception:
        pass


def cooling_down(hub):
    """True while the cooldown after a panic runs (hub.panic_until, set by live_arabic_web.panic_stop)."""
    return time.time() < getattr(hub, "panic_until", 0.0)


def ignore_after_panic(hub, ev, log=None):
    """The worker, before a recognised sentence goes to on_sentence(): during the cooldown it is published as ignored
    ("not for Q" on the page), printed, logged, and True is returned so the caller skips it. False: not cooling down."""
    if not cooling_down(hub):
        return False
    ev["ignored"] = True
    hub.publish(ev)
    print("[%s] %s   (ignored: panic key, %.1f s ago)" % (ev.get("time", ""), ev.get("text", ""), time.time() - getattr(hub, "panic_at", time.time())), flush=True)
    if log:
        log.write("[%s] %s   (ignored after the panic key)\n" % (ev.get("time", ""), ev.get("text", "")))
        log.flush()
    return True


class InterruptibleTTS(object):
    """The voice engine as the speaker thread sees it: synth() stops yielding once a panic happened after it started
    (hub.panic_gen changed) or while the cooldown runs, so the reply being synthesised ends there instead of sounding chunk
    after chunk (the chunks already sent are cut by panic_stop: the page pauses its audio, the robot's player is killed).
    Everything else (name, close(), ...) is the engine's."""

    def __init__(self, engine, hub):
        self.engine, self.hub = engine, hub

    def __getattr__(self, name):
        return getattr(self.engine, name)

    def synth(self, text):
        gen = getattr(self.hub, "panic_gen", 0)
        if cooling_down(self.hub):
            return
        for chunk in self.engine.synth(text):
            if getattr(self.hub, "panic_gen", 0) != gen or cooling_down(self.hub):
                return
            yield chunk
