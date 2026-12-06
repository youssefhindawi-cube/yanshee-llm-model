# -*- coding: utf-8 -*-
"""RobotAudio (asr/robot_audio.py) against a fake ssh/player: no network, Popen and _run are replaced (nothing leaves this
machine). The panic cut: two cut() calls 1-2 s apart used to race (the second landed while the first waited for the new
player's "ready" and set play_proc to None; the first died with AttributeError in _start_player). Now one cut at a time
(player_lock) and _start_player keeps its Popen local until it is ready.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest tests/test_robot_audio.py -q"""
import os
import sys
import threading
import time
import types

import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "asr"))
import robot_audio as ra  # noqa: E402


class FakeProc(object):
    """The ssh session running the player on the Pi: says "ready" after start_s (a Pi 3B starting python3 + aplay), or
    `says` lines and then ends. stdout is a real pipe (select() in _start_player needs a file descriptor)."""
    def __init__(self, procs, start_s=0.3, says=None):
        r, self.w = os.pipe()
        self.stdout = os.fdopen(r, "rb", buffering=0)
        self.written, self.killed, self.closed_in = [], False, False
        self.stdin = types.SimpleNamespace(write=self.written.append, flush=lambda: None, close=lambda: setattr(self, "closed_in", True))
        self.start_s, self.says = start_s, says
        procs.append(self)
        threading.Thread(target=self._talk, daemon=True).start()

    def _talk(self):
        time.sleep(self.start_s)
        if self.killed:
            return
        try:
            for line in (self.says if self.says is not None else [b"ready\n"]):
                os.write(self.w, line)
            if self.says is not None:
                os.close(self.w)
        except OSError:
            pass

    def kill(self):
        self.killed = True
        try:
            os.close(self.w)
        except OSError:
            pass
    terminate = kill

    def poll(self):
        return 1 if self.killed else None

    def wait(self, timeout=None):
        return 0


def make(monkeypatch, start_s=0.3, ssh_s=0.1, **proc_kw):
    procs, ran, logs = [], [], []
    monkeypatch.setattr(ra.subprocess, "Popen", lambda *a, **k: FakeProc(procs, start_s=start_s, **proc_kw))

    def fake_run(self, remote, timeout=25, input=None):
        ran.append(remote)
        time.sleep(ssh_s)                                             # one round trip on the multiplexed link
        return types.SimpleNamespace(returncode=0, stdout=b"", stderr=b"")
    monkeypatch.setattr(ra.RobotAudio, "_run", fake_run)
    r = ra.RobotAudio("192.0.2.1", sink=lambda item: None, log=logs.append)   # never connected (TEST-NET address, and ssh is faked)
    return r, procs, ran, logs


def test_start_player_keeps_the_popen_local_until_ready(monkeypatch):
    r, procs, ran, logs = make(monkeypatch, start_s=0.2)
    t0 = time.time()
    r._start_player()
    assert r.play_proc is procs[0] and procs[0].poll() is None and time.time() - t0 >= 0.2
    # a player that ends without "ready": killed, the error names what it said, self.play_proc untouched
    good = r.play_proc
    monkeypatch.setattr(ra.subprocess, "Popen", lambda *a, **k: FakeProc(procs, start_s=0.05, says=[b"Traceback: no aplay\n"]))
    try:
        r._start_player()
        assert False, "must raise"
    except RuntimeError as e:
        assert "did not start: Traceback: no aplay" in str(e)
    assert procs[1].killed and r.play_proc is good and not good.killed


def test_two_cuts_in_a_row_do_not_race(monkeypatch):
    """cut() twice, the second while the first waits for the new player's "ready" (the race seen by the 5 Dec review)."""
    r, procs, ran, logs = make(monkeypatch, start_s=0.4, ssh_s=0.1)
    r.sudo = "sudo -n "
    r._start_player()
    errors = []
    monkeypatch.setattr(threading, "excepthook", lambda a: errors.append("%s: %s" % (a.exc_type.__name__, a.exc_value)))
    t1 = threading.Thread(target=r.cut, kwargs={"quiet": 2.0}, daemon=True)
    t2 = threading.Thread(target=r.cut, kwargs={"quiet": 2.0}, daemon=True)
    t1.start()
    time.sleep(0.25)                                                   # the first cut is inside _start_player now
    assert r.play_proc is None and r.muted
    t2.start()
    t1.join(10)
    t2.join(10)
    assert not t1.is_alive() and not t2.is_alive()
    assert errors == [] and logs == []                                 # no AttributeError in thread 1, no "did not start again"
    alive = [p for p in procs if not p.killed]
    assert len(procs) == 3 and alive == [r.play_proc] and r.play_proc is procs[-1]   # the first player, the one cut 1 started (cut by cut 2), the last one
    assert ran.count("sudo -n pkill -f '[q]_player.py'; true") == 2
    r.quiet_until = 0.0
    assert r.play(24000, np.zeros(2400, dtype=np.int16)) >= time.time()       # the link works again
    assert len(r.play_proc.written) == 1


def test_cut_silences_at_once_even_while_another_cut_restarts(monkeypatch):
    r, procs, ran, logs = make(monkeypatch, start_s=0.4)
    r._start_player()
    r.busy_until = time.time() + 30
    t1 = threading.Thread(target=r.cut, daemon=True)
    t1.start()
    time.sleep(0.2)
    t0 = time.time()
    t2 = threading.Thread(target=r.cut, kwargs={"quiet": 5.0}, daemon=True)
    t2.start()
    time.sleep(0.05)
    assert r.busy_until <= time.time() and r.quiet_until >= t0 + 4.9      # the second cut's silence and mute, before its turn on the lock
    try:
        r.play(24000, np.zeros(240, dtype=np.int16))
        assert False, "a play() during the cut must fail, not sound"
    except RuntimeError as e:
        assert "not running" in str(e)
    t1.join(10)
    t2.join(10)
    assert logs == [] and r.play_proc is procs[-1] and r.play_proc.poll() is None


def test_bluetooth_output_device_reaches_the_player_and_adds_lag():
    assert ra.player_cmd() == ra.PLAYER_CMD and ra.player_cmd("default") == ra.PLAYER_CMD
    assert ra.player_cmd("anker") == ra.PLAYER_CMD + " anker"
    own = ra.RobotAudio("127.0.0.1", sink=lambda item: None)
    bt = ra.RobotAudio("127.0.0.1", sink=lambda item: None, out="anker")
    assert own.out == "default" and bt.out == "anker"
    assert abs((bt.lag - own.lag) - ra.BT_EXTRA_LAG_S) < 1e-9
    assert 'dev = sys.argv[3] if len(sys.argv) > 3 else "default"' in ra.PLAYER and '"-D", dev' in ra.PLAYER


def test_microphone_device_reaches_arecord_and_the_cleanup_patterns():
    assert ra.mic_cmd() == ra.MIC_CMD and "-D default " in ra.MIC_CMD
    assert "-D plughw:PowerConf " in ra.mic_cmd("plughw:PowerConf")
    assert ra.mic_cmd("plughw:PowerConf") in ra.mic_cleanup_cmd("plughw:PowerConf")
    assert ra.mic_cmd("plughw:PowerConf") in ra.cleanup_cmd("plughw:PowerConf") and "[q]_player.py" in ra.cleanup_cmd("plughw:PowerConf")
    r = ra.RobotAudio("127.0.0.1", sink=lambda item: None, mic="plughw:PowerConf")
    assert r.mic == "plughw:PowerConf" and "plughw:PowerConf" in r._cleanup_cmd()
