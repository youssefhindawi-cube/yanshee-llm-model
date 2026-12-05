"""Q's TV layer, the wake-from-standby part, without a TV: the WebSocket frames, the Wake-on-LAN packet, the pairing
token files, which TV the caster would wake. Run: PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest tests/test_tv_wake.py -q"""
import json
import os
import socket
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(HERE))
import q_tv  # noqa: E402


def test_websocket_frames_round_trip():
    f = q_tv._ws_frame(b'{"a":1}')
    assert f[0] == 0x81 and f[1] == 0x80 | 7 and len(f) == 2 + 4 + 7  # text, masked, 7 bytes
    mask = f[2:6]
    assert bytes(f[6 + i] ^ mask[i % 4] for i in range(7)) == b'{"a":1}'
    assert q_tv._ws_frame(b"", 0xA)[0] == 0x8A  # a pong
    frames, rest = q_tv._ws_frames(b"\x89\x02hi" + b"\x81\x03abc" + b"\x81\x05ab")
    assert frames == [(9, b"hi"), (1, b"abc")] and rest == b"\x81\x05ab"  # ping, text, an incomplete frame kept


def test_wake_on_lan_packet(monkeypatch):
    sent = []

    class Sock:
        def __init__(self, *a):
            pass

        def setsockopt(self, *a):
            pass

        def sendto(self, data, dest):
            sent.append((data, dest))

        def close(self):
            pass
    monkeypatch.setattr(q_tv.socket, "socket", Sock)
    assert q_tv.send_wol("20:15:DE:2c:84:86") is True
    data, dest = sent[0]
    assert data == b"\xff" * 6 + bytes.fromhex("2015de2c8486") * 16 and dest[1] in (9, 7)
    assert q_tv.send_wol("not a mac") is False and len(sent) == 4


def test_tokens_and_wake_candidate(tmp_path, monkeypatch):
    monkeypatch.setattr(q_tv, "TOKEN_DIR", str(tmp_path / "tok"))
    monkeypatch.setattr(q_tv, "CACHE", str(tmp_path / "last_tv.json"))
    monkeypatch.setattr(q_tv, "NAMES_FILE", str(tmp_path / "tok" / "tv_names.json"))
    monkeypatch.setattr(q_tv.os.path, "expanduser", lambda p: str(tmp_path) if p == "~" else p)
    assert q_tv.read_token("192.168.89.9") == ""
    path = q_tv.save_token("192.168.89.9", "abc123")
    assert path.endswith("192.168.89.9.token") and q_tv.read_token("192.168.89.9") == "abc123"
    # the robot caster's pairing and the laptop's tv-open pairing come with their own client names
    (tmp_path / ".tv-token").write_text("robot-tok\n")
    (tmp_path / ".config" / "tv-open").mkdir(parents=True)
    (tmp_path / ".config" / "tv-open" / "192.168.89.46.token").write_text("laptop-tok\n")
    toks = q_tv.read_tokens("192.168.89.9")
    assert toks[0] == ("abc123", q_tv.WAKE_NAME) and ("robot-tok", "YansheeRobot") in toks and ("laptop-tok", "ClaudeRemote") in toks
    assert toks.index(("robot-tok", "YansheeRobot")) < toks.index(("laptop-tok", "ClaudeRemote"))  # this address first, other addresses after
    monkeypatch.setattr(q_tv, "lan_interfaces", lambda: [])  # no network sweep in a unit test
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: ip == "192.168.89.9" and port == 8001)  # the last TV in standby
    c = q_tv.TvCaster.__new__(q_tv.TvCaster)   # no __init__: no server thread; the class default says "--tv is no label"
    c.target = "auto"
    c.log = lambda m: None
    assert c.want_mac == "" and c._wake_candidate() is None  # nothing remembered yet
    q_tv.save_last({"ip": "192.168.89.9", "name": "[TV] Samsung", "control": "http://192.168.89.9:9197/upnp/control/AVTransport1"})
    last = json.load(open(str(tmp_path / "last_tv.json")))
    assert "mac" in last  # the MAC is looked up (empty on a machine that never spoke to that IP)
    assert c._wake_candidate()[0] == "192.168.89.9"
    c.target = "192.168.1.6"
    assert c._wake_candidate() == ("192.168.1.6", "")
    c.target = "LG"
    assert c._wake_candidate() is None
    # a standby TV found by its remote-control port on the LAN, when the remembered one is gone
    c.target = "auto"
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: False)
    monkeypatch.setattr(q_tv, "lan_interfaces", lambda: [("wlo1", "192.168.89.253", q_tv.ipaddress.ip_network("192.168.89.0/24"))])
    monkeypatch.setattr(q_tv, "standby_tvs", lambda hosts, workers=64: [("192.168.89.46", "85\" Crystal UHD", "standby", "20:15:de:2c:84:86")])
    assert c._wake_candidate() == ("192.168.89.46", "20:15:de:2c:84:86")
    # --tv is a saved label: the TV is picked by its MAC. The remembered TV, in standby, is woken only if it is that TV
    c.target, c.want_mac = "meeting room", "20:15:de:2c:84:86"
    monkeypatch.setattr(q_tv, "lan_interfaces", lambda: [])
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: ip == "192.168.89.9" and port == 8001)
    with open(str(tmp_path / "last_tv.json"), "w") as f:   # written directly: save_last would replace the MAC from the neighbour table
        json.dump({"ip": "192.168.89.9", "name": "[TV] Samsung", "control": "http://192.168.89.9:9197/x", "mac": "20:15:DE:2C:84:86"}, f)
    assert c._wake_candidate() == ("192.168.89.9", "20:15:DE:2C:84:86")
    with open(str(tmp_path / "last_tv.json"), "w") as f:
        json.dump({"ip": "192.168.89.9", "name": "[TV] Samsung", "control": "http://192.168.89.9:9197/x", "mac": "aa:bb:cc:dd:ee:ff"}, f)
    monkeypatch.setattr(q_tv, "lan_interfaces", lambda: [("wlo1", "192.168.89.253", q_tv.ipaddress.ip_network("192.168.89.0/24"))])
    monkeypatch.setattr(q_tv, "standby_tvs", lambda hosts, workers=64: [("192.168.89.9", "[TV] Samsung", "standby", "aa:bb:cc:dd:ee:ff")])
    assert c._wake_candidate() is None   # another set at that address, and the sweep shows no TV with the label's MAC
    monkeypatch.setattr(q_tv, "standby_tvs", lambda hosts, workers=64: [("192.168.89.9", "[TV] Samsung", "standby", "aa:bb:cc:dd:ee:ff"),
                                                                     ("192.168.89.46", "85\" Crystal UHD", "standby", "20:15:DE:2C:84:86")])
    assert c._wake_candidate() == ("192.168.89.46", "20:15:DE:2C:84:86")   # the labelled TV found by MAC at its new address
    assert q_tv.name_to_mac("meeting room") == ""   # no registry here: a real TvCaster("meeting room") would get want_mac ""


def test_wake_tv_gives_up_quietly_when_the_set_is_off(monkeypatch):
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: False)
    monkeypatch.setattr(q_tv, "samsung_api", lambda ip, timeout=3: None)
    monkeypatch.setattr(q_tv, "read_tokens", lambda ip: [])  # not paired
    logs = []
    assert q_tv.wake_tv("192.0.2.1", "", logs.append, wait_s=0.0) is False and logs == []
    # standby API up, not paired: only Wake-on-LAN, with a hint about pairing
    monkeypatch.setattr(q_tv, "samsung_api", lambda ip, timeout=3: {"device": {"modelName": "X"}})
    monkeypatch.setattr(q_tv, "send_wol", lambda mac: True)
    assert q_tv.wake_tv("192.0.2.1", "20:15:de:2c:84:86", logs.append, wait_s=0.0) is False
    assert any("not paired" in m for m in logs) and any("Wake-on-LAN" in m for m in logs)
    # paired: the power key is sent (the TV takes its own token out of those on file) and the set comes up
    monkeypatch.setattr(q_tv, "read_tokens", lambda ip: [("old", q_tv.WAKE_NAME), ("tok", "YansheeRobot")])
    monkeypatch.setattr(q_tv, "save_token", lambda ip, token: None)
    keys = []
    monkeypatch.setattr(q_tv, "samsung_power_key", lambda ip, token, name=q_tv.WAKE_NAME, hold=12: (keys.append((ip, name)) or True) if token == "tok" else False)
    monkeypatch.setattr(q_tv, "tcp_open", lambda ip, port, timeout=0.8: bool(keys))
    assert q_tv.wake_tv("192.0.2.1", "", logs.append, wait_s=1.0) is True and keys == [("192.0.2.1", "YansheeRobot")]  # the first token was refused, the robot's worked with its own name
