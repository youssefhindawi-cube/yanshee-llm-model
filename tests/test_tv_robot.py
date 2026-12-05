"""Q's TV layer run from the robot (q_tv.RobotTvCaster) against a fake command runner that records the ssh commands
instead of running them, the `off` action's guard, and the laptop layer's idle switch-off. No robot, no TV.
Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest tests/test_tv_robot.py -q"""
import hashlib
import os
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import q_tv  # noqa: E402


def until(cond, timeout=3.0):
    end = time.time() + timeout
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.01)
    return cond()


class FakePi(object):
    """Answers the commands RobotTvCaster sends the way the Pi would: md5sum of what it holds, `cat >` stores a file,
    systemd-run starts the unit, is-active reports it, q_tv.py off answers like the CLI."""

    def __init__(self):
        self.cmds, self.files, self.unit, self.log, self.tv_on = [], {}, "inactive", "", True

    def __call__(self, cmd, input=None, timeout=25):
        self.cmds.append(cmd)
        if "md5sum" in cmd:
            out = "".join("%s  %s\n" % (hashlib.md5(d).hexdigest(), p) for p, d in sorted(self.files.items()))
            return 0, out.encode(), b""
        if "cat > " in cmd:                     # "cat > file", or "mkdir -p dir && cat > file" for the cache files
            self.files[cmd.split("cat > ", 1)[1].strip()] = input
            return 0, b"", b""
        if "systemd-run" in cmd:
            self.unit = "active"
            return 0, b"Running as unit: q-tv-cast.service\n", b""
        if cmd.startswith("systemctl is-active"):
            return 0, ("%s\n%s" % (self.unit, self.log)).encode(), b""
        if "q_tv.py off" in cmd:
            self.unit = "inactive"
            if not self.tv_on:
                return 0, b"TV 192.168.89.9 is already off\n", b""
            self.tv_on = False
            return 0, b"tv: 192.168.89.9 is off\nTV 192.168.89.9 is off\n", b""
        if "q_tv.py stop" in cmd:
            self.unit = "inactive"
            return 0, b"tv: stop\n", b""
        return 0, b"", b""

    def of(self, what):
        return [c for c in self.cmds if what in c]


def make(tmp_path, monkeypatch, pi, **kw):
    media = tmp_path / "tv_media"
    media.mkdir(exist_ok=True)
    (media / "welcome.mp4").write_bytes(b"video-bytes")
    (media / "notes.txt").write_text("not media")
    monkeypatch.setattr(q_tv, "CACHE", str(tmp_path / "no_last_tv.json"))   # the laptop knows no TV address
    monkeypatch.setattr(q_tv, "NAMES_FILE", str(tmp_path / "tv_names.json"))  # and, unless a test writes it, no TV labels
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: False)
    logs = []
    args = dict(host="192.168.89.49", media_dir=str(media), cooldown=20.0, off_after=0, log=logs.append, poll_s=0.02, tick=0.02,
                local_script=str(tmp_path / "q_tv_copy.py"))
    (tmp_path / "q_tv_copy.py").write_text("# q_tv\n")
    args.update(kw)
    return q_tv.RobotTvCaster(pi, **args), logs


def test_files_are_copied_once(tmp_path, monkeypatch):
    pi = FakePi()
    c, logs = make(tmp_path, monkeypatch, pi)
    c.start()
    assert pi.cmds[0].startswith("mkdir -p /home/pi/tv_media /home/pi/.cache/q_tv && md5sum /home/pi/q_tv.py /home/pi/tv_media/*")
    assert pi.of("cat > ") == ["cat > /home/pi/q_tv.py", "cat > /home/pi/tv_media/welcome.mp4"]   # notes.txt is not media;
    assert pi.of("tv_names.json") == []                                                            # no label registry, none pushed
    assert pi.files["/home/pi/tv_media/welcome.mp4"] == b"video-bytes" and c.copied == ["q_tv_copy.py", "welcome.mp4"]
    assert any("copied q_tv_copy.py, welcome.mp4" in m for m in logs)
    # a second start (next run of Q) finds the same md5s on the robot and copies nothing
    pi.cmds = []
    c2, logs2 = make(tmp_path, monkeypatch, pi)
    c2.start()
    assert pi.of("cat > ") == [] and c2.copied == [] and any("unchanged" in m for m in logs2)
    # a changed file is copied again
    c3, _ = make(tmp_path, monkeypatch, pi)
    (tmp_path / "tv_media" / "welcome.mp4").write_bytes(b"new-video")
    c3.start()
    assert pi.of("cat > ") == ["cat > /home/pi/tv_media/welcome.mp4"]
    # the TV-label registry, once the laptop has one, is pushed on every start (like last_tv.json: the robot's copy must
    # follow the laptop's, so it is not md5-skipped); the script and media are still left alone when unchanged
    pi.cmds = []
    c4, _ = make(tmp_path, monkeypatch, pi)         # make() restores welcome.mp4, so that one file is copied again
    q_tv.save_name("Meeting Room", "20:15:DE:2C:84:86", "UN85CU7000")
    c4.start()
    names_push = "mkdir -p /home/pi/.cache/q_tv && cat > /home/pi/.cache/q_tv/tv_names.json"
    assert pi.of("cat > ") == ["cat > /home/pi/tv_media/welcome.mp4", names_push] and c4.copied == ["welcome.mp4"]
    assert q_tv.json.loads(pi.files["/home/pi/.cache/q_tv/tv_names.json"].decode()) == q_tv.load_names()
    assert q_tv.load_names()["meeting room"]["mac"] == "20:15:de:2c:84:86"
    pi.cmds = []
    c5, logs5 = make(tmp_path, monkeypatch, pi)
    c5.start()
    assert pi.of("cat > ") == [names_push] and c5.copied == [] and any("unchanged" in m for m in logs5)


def test_start_fails_cleanly_when_the_robot_is_unreachable(tmp_path, monkeypatch):
    def down(cmd, input=None, timeout=25):
        return 255, b"", b"ssh: connect to host 192.168.89.49 port 22: No route to host"
    c, logs = make(tmp_path, monkeypatch, down)
    try:
        c.start()
    except RuntimeError as e:
        assert "No route to host" in str(e) and "192.168.89.49" in str(e)
    else:
        raise AssertionError("start() should raise so the caller falls back to the laptop")


def test_cast_runs_the_systemd_unit_with_the_file(tmp_path, monkeypatch):
    pi = FakePi()
    c, logs = make(tmp_path, monkeypatch, pi, tv="192.168.89.9")
    c.start()
    assert c.act(q_tv.parse_action("nothing.avi")) == "tv (robot): unsupported file type nothing.avi"
    assert c.act(q_tv.parse_action("missing.mp4")).startswith("tv (robot): missing missing.mp4")
    note = c.act(q_tv.parse_action("welcome.mp4"))
    assert note.startswith("tv (robot): waking the TV and casting welcome.mp4")   # the TV's port 9197 is closed (tcp_open False)
    assert until(lambda: pi.of("systemd-run"))
    cmd = pi.of("systemd-run")[0]
    assert cmd.startswith("sudo -n systemctl stop q-tv-cast 2>/dev/null; sudo -n systemctl reset-failed q-tv-cast 2>/dev/null; "
                          "sudo -n systemd-run --unit=q-tv-cast --uid=pi --setenv=HOME=/home/pi /bin/sh -c ")
    assert "exec python3 -u /home/pi/q_tv.py welcome.mp4 --tv-media /home/pi/tv_media --wait 90 --tv 192.168.89.9 > /home/pi/q_tv.log 2>&1" in cmd
    assert "--no-wake" not in cmd
    assert c.playing and c.tv_used
    # the same file again within the cooldown is skipped: "hi" twice does not restart the video
    assert c.act(q_tv.parse_action("welcome.mp4")) == "tv (robot): welcome.mp4 already on screen"
    time.sleep(0.1)
    assert len(pi.of("systemd-run")) == 1
    # the robot's log lines are relayed while the unit runs, and the TV's address learnt from them
    pi.log = "tv: 192.168.89.9 is in standby; waking it (power key) ...\nTV connected: [TV] Samsung, Samsung UA85 at 192.168.89.9  (found in 1.0 s)\n"
    assert until(lambda: any("tv (robot): TV connected" in m for m in logs))
    assert c.tv_ip == "192.168.89.9"
    # the unit ends (the TV has played the file): no longer playing, no more polling
    pi.unit = "inactive"
    assert until(lambda: not c.playing)
    n = len(pi.of("is-active"))
    time.sleep(0.1)
    assert len(pi.of("is-active")) == n
    # a loop cast, the TV on now (its player port answers): no wake in the note
    c.cooldown = 0
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: port == 9197)
    assert c.act(q_tv.parse_action("welcome.mp4 loop")) == "tv (robot): casting welcome.mp4 (loop)"
    assert until(lambda: len(pi.of("systemd-run")) == 2) and "'welcome.mp4 loop'" in pi.of("systemd-run")[1]


def test_cast_note_without_a_known_tv_and_with_wake_off(tmp_path, monkeypatch):
    pi = FakePi()
    c, logs = make(tmp_path, monkeypatch, pi, wake=False)
    c.start()
    note = c.act(q_tv.parse_action("welcome.mp4"))
    assert note.startswith("tv (robot): casting welcome.mp4 (the robot finds the TV")
    assert until(lambda: pi.of("systemd-run")) and " --no-wake " in pi.of("systemd-run")[0]


def test_stop_and_off_send_the_right_commands(tmp_path, monkeypatch):
    pi = FakePi()
    c, logs = make(tmp_path, monkeypatch, pi)
    c.start()
    assert c.act(q_tv.parse_action("stop")) == "tv (robot): stop"
    assert until(lambda: pi.of("q_tv.py stop"))
    assert pi.of("q_tv.py stop")[0] == "sudo -n systemctl stop q-tv-cast 2>/dev/null; python3 /home/pi/q_tv.py stop --no-wake --wait 15 --tv-media /home/pi/tv_media"
    assert c.act(q_tv.parse_action("off")) == "tv (robot): switching the TV off"
    assert until(lambda: pi.of("q_tv.py off"))
    assert pi.of("q_tv.py off")[0] == "sudo -n systemctl stop q-tv-cast 2>/dev/null; python3 /home/pi/q_tv.py off"
    assert until(lambda: any("tv (robot): switched off asked by the brain" in m for m in logs))
    # a second off: the robot answers "already off" and the note says so
    assert c.act(q_tv.parse_action("off"))
    assert until(lambda: any("was off already" in m for m in logs))
    # with --tv given, the robot-side commands carry it
    c2, _ = make(tmp_path, monkeypatch, pi, tv="Samsung")
    assert c2.stop_cmd().endswith(" --tv Samsung") and c2.off_cmd().endswith("q_tv.py off --tv Samsung")


def test_idle_timer_switches_off_after_the_timeout_but_not_while_playing(tmp_path, monkeypatch):
    pi = FakePi()
    c, logs = make(tmp_path, monkeypatch, pi, off_after=0.3)
    c.start()
    time.sleep(0.5)
    assert pi.of("q_tv.py off") == []                       # never used the TV: nothing to switch off
    c.act(q_tv.parse_action("welcome.mp4"))
    assert until(lambda: pi.of("systemd-run"))
    time.sleep(0.6)
    assert pi.of("q_tv.py off") == [] and c.playing          # the video plays (the unit is active): no switch-off
    pi.unit = "inactive"                                     # the TV has played it
    assert until(lambda: not c.playing)
    assert pi.of("q_tv.py off") == []                        # the idle time starts now
    assert until(lambda: pi.of("q_tv.py off"), 2.0)
    assert until(lambda: any(m.strip() == "tv (robot): switched off after 0 s idle" for m in logs))
    assert not c.tv_used and c.status.startswith("via the robot 192.168.89.49: TV off")
    time.sleep(0.5)
    assert len(pi.of("q_tv.py off")) == 1                    # off once, not again and again
    c.close()
    assert len(pi.of("q_tv.py off")) == 1                    # already off: close() does not send it again


def test_close_switches_the_tv_off(tmp_path, monkeypatch):
    pi = FakePi()
    c, logs = make(tmp_path, monkeypatch, pi, off_after=90)
    c.start()
    c.close()
    assert pi.of("q_tv.py off") == []                        # the TV was never used
    c, logs = make(tmp_path, monkeypatch, pi, off_after=90)
    c.start()
    c.act(q_tv.parse_action("welcome.mp4"))
    assert until(lambda: pi.of("systemd-run"))
    c.close()
    assert len(pi.of("q_tv.py off")) == 1 and any("switched off at exit" in m for m in logs)
    # --tv-off-after 0: the TV is left as it is, but a running cast is stopped
    pi = FakePi()
    c, logs = make(tmp_path, monkeypatch, pi, off_after=0)
    c.start()
    c.act(q_tv.parse_action("welcome.mp4 loop"))
    assert until(lambda: pi.of("systemd-run"))
    c.close()
    assert pi.of("q_tv.py off") == [] and len(pi.of("q_tv.py stop")) == 1


def test_off_action_sends_the_power_key_only_when_the_tv_is_on(monkeypatch):
    assert q_tv.parse_action("off") == {"off": True} and q_tv.parse_action("Off ") == {"off": True}
    keys, logs = [], []
    monkeypatch.setattr(q_tv, "read_tokens", lambda ip: [("tok", "YansheeRobot")])
    monkeypatch.setattr(q_tv, "samsung_power_key", lambda ip, token, name=q_tv.WAKE_NAME, hold=12, until=None: keys.append((ip, token, name)) or True)
    # the player port is closed (standby): KEY_POWER would switch the TV ON, so it is never sent
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: False)
    assert q_tv.tv_off("192.168.89.9", logs.append, wait_s=0.0) == "already off" and keys == []
    # the TV is on: the key goes out with the robot's own pairing, then the port closes
    state = {"on": True}
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: state["on"] and port == 9197)

    def power(ip, token, name=q_tv.WAKE_NAME, hold=12, until=None):
        keys.append((ip, token, name))
        state["on"] = False
        return True
    monkeypatch.setattr(q_tv, "samsung_power_key", power)
    assert q_tv.tv_off("192.168.89.9", logs.append, wait_s=2.0) == "off" and keys == [("192.168.89.9", "tok", "YansheeRobot")]
    # on but not paired: nothing is sent
    state["on"] = True
    monkeypatch.setattr(q_tv, "read_tokens", lambda ip: [])
    assert q_tv.tv_off("192.168.89.9", logs.append, wait_s=0.0) == "not paired" and len(keys) == 1 and any("not paired" in m for m in logs)


def test_laptop_layer_idle_switch_off_and_queued_cast(tmp_path, monkeypatch):
    monkeypatch.setattr(q_tv, "CACHE", str(tmp_path / "last_tv.json"))
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: port == 9197)
    offs, logs = [], []
    monkeypatch.setattr(q_tv, "tv_off", lambda ip, log=None, wait_s=20.0: offs.append(ip) or "off")
    c = q_tv.TvCaster("auto", str(tmp_path), port=0, off_after=0.3, tick=0.02, log=logs.append)   # port 0: any free port, no scan started
    (tmp_path / "welcome.mp4").write_bytes(b"v")
    # no TV yet, one seen in standby: a video is queued and the note says the TV is being woken
    c.standby_ip = "192.168.89.9"
    note = c.act(q_tv.parse_action("welcome.mp4"))
    assert note.startswith("tv: waking the TV at 192.168.89.9 and casting welcome.mp4") and c.pending == "welcome.mp4" and c.wake.is_set()
    # connected: the idle timer only touches a TV Q has used, counts from the end of the video, and switches it off once
    c.dev = {"name": "[TV] Samsung", "ip": "192.168.89.9", "control": "http://192.168.89.9:9197/upnp/control/AVTransport1"}
    c.pending, c.current = None, None
    states = {"s": "PLAYING"}
    monkeypatch.setattr(c, "state", lambda: states["s"])
    import threading
    threading.Thread(target=c._idler, daemon=True).start()
    time.sleep(0.5)
    assert offs == []                              # never used
    c.tv_used, c.current, c.last_action = True, "welcome.mp4", time.time()
    time.sleep(0.5)
    assert offs == []                              # playing
    states["s"] = "STOPPED"
    assert until(lambda: offs == ["192.168.89.9"], 2.0)
    assert c.is_off and not c.tv_used and any("switched the TV off after 0 s idle" in m for m in logs)
    time.sleep(0.4)
    assert offs == ["192.168.89.9"]
    assert c.act(q_tv.parse_action("off")).startswith("tv: off already")
    c.close()
