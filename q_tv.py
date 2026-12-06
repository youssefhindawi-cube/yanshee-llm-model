# -*- coding: utf-8 -*-
"""Q's TV layer: find a TV on the network by itself, and show a reply row's video or image on it while Q speaks.

Boot (TvCaster.start, in a background thread, so speech recognition and the voice load and run regardless):
  1. try the TV used last time (saved in ~/.cache/q_tv/last_tv.json): instant reconnect;
  2. otherwise scan every LAN interface (Wi-Fi/Ethernet; docker, VPN and loopback are skipped) three ways at once:
     - SSDP multicast search for DLNA MediaRenderers (the standard; works on most home networks),
     - SSDP unicast search to every host of the subnet (for networks that drop multicast between clients),
     - a probe of Samsung's renderer port 9197 on every host (Samsung TVs whose renderer does not answer SSDP at
       all, e.g. the Q80BA);
     then read each device's description and keep those with an AVTransport service (= something that can play a URL);
  3. no TV: print a WARNING once and keep scanning every --tv-rescan seconds; Q keeps running without the TV.
     A TV that stops answering is dropped and searched for again.
  4. a TV in network standby is woken only when a reply needs it (nothing is woken at start-up): Samsung TVs keep
     their remote-control API (ports 8001/8002) up in standby, so the TV is sent the POWER key over that API (the
     method the robot's caster yanshee_sim/tv_cast uses; it needs one pairing, `python3 q_tv.py --pair`, approved on
     the TV's screen, the token kept in ~/.cache/q_tv/), and a Wake-on-LAN packet to its MAC as a fallback (ignored by
     most Samsung sets). The office set takes 15-25 s to come on, so the first video starts late; the action waits.
  5. the TV is switched off again after --tv-off-after seconds without a TV action and nothing playing, and at exit
     (tv_off: the POWER key only when the TV's player port 9197 answers, because the key toggles).

Casting is the method proven in yanshee_sim/tv_cast (rcast.py, tvcast): this machine serves the file over HTTP and
tells the TV's renderer to play that URL (UPnP SetAVTransportURI + Play). Standard library only, Python 3.5-compatible,
so it runs on the laptop and on the Yanshee alike.

Two ways to run it from live_arabic_web.py (--tv-via):
  laptop  TvCaster: this machine finds the TV, serves the files and talks to the TV (the original).
  robot   RobotTvCaster (default with --robot): the ROBOT does all of that. At start this file and tv_media/ are copied
          to the Pi (/home/pi/q_tv.py, /home/pi/tv_media/, only when changed, over the audio link's multiplexed ssh);
          every TV action is then a command on the Pi: a cast is `sudo systemd-run --unit=q-tv-cast python3
          /home/pi/q_tv.py FILE ...` (a transient unit, because a plain background process dies with the ssh session;
          it serves the file until the TV has played it), stop/off are `python3 /home/pi/q_tv.py stop|off`. The robot
          wakes the TV with its own pairing (~/.tv-token, client "YansheeRobot"). No local server, no local scan.

TV actions (the "التلفزيون (TV)" column of the brain's quick-answer table):
    welcome.mp4          play the file once (files live in tv_media/ next to the brain .md, or --tv-media DIR)
    welcome.mp4 loop     play it and start it again whenever it ends, until another action replaces it
    stop                 stop whatever the TV is playing
    off                  switch the TV off (only if it is on)
    (empty or -)         leave the TV as it is

Choosing a TV: --tv auto (default: the last one used, else the first TV found), --tv off, --tv 192.168.1.6 (an IP),
or --tv "Q80" (part of the TV's name, when several are found).

Try it on its own:
    python3 q_tv.py --scan                               # list the TVs on the network
    python3 q_tv.py tv_media/welcome.mp4                 # find a TV (wake it if needed) and play the file once
    python3 q_tv.py --tv 192.168.1.6 stop
    python3 q_tv.py off                                  # switch the last TV used off (nothing if it is off already)
"""
from __future__ import print_function

import hashlib
import html
import ipaddress
import json
import os
import re
import shlex
import socket
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, HTTPServer
from socketserver import ThreadingMixIn

try:
    from urllib.parse import urljoin, urlparse
except ImportError:                       # pragma: no cover
    from urlparse import urljoin, urlparse

AVT = "urn:schemas-upnp-org:service:AVTransport:1"
DLNA_FLAGS = "DLNA.ORG_OP=01;DLNA.ORG_CI=0;DLNA.ORG_FLAGS=01700000000000000000000000000000"
MIME = {".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".mkv": "video/x-matroska",
        ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
DEFAULT_PORT = 8809          # the port tvcast's CLI casts from (verified through the laptop's firewall)
SSDP = ("239.255.255.250", 1900)
CACHE = os.path.join(os.path.expanduser("~"), ".cache", "q_tv", "last_tv.json")
KNOWN_RENDERERS = ((9197, "/dmr"),)      # description URLs of renderers that may not answer SSDP (Samsung)
SKIP_IF = ("lo", "docker", "br-", "veth", "virbr", "tailscale", "tun", "tap", "wg", "zt", "vmnet", "vboxnet")


def parse_action(cell):
    """Table cell -> None, {"stop": True}, {"off": True} or {"file": name, "loop": bool}. The file is a name in
    tv_media/ or a relative path inside it ("alex/alex_p05.mp4"; backslashes become slashes, see media_name())."""
    cell = (cell or "").strip().strip("`")
    if not cell or cell in ("-", "—", "–"):
        return None
    words = cell.split()
    if words[0].lower() == "stop":
        return {"stop": True}
    if words[0].lower() == "off":
        return {"off": True}
    return {"file": media_name(words[0]) or words[0], "loop": any(w.lower() == "loop" for w in words[1:])}


def media_name(file):
    """A cell's file -> its path relative to the media folder with forward slashes ("alex/alex_p05.mp4"), or None when
    it is empty or would leave the folder (absolute, or with ".." in it)."""
    file = (file or "").strip()
    if not file or file.startswith(("/", "\\")) or re.match(r"[A-Za-z]:", file):
        return None
    parts = [p for p in re.split(r"[\\/]+", file) if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        return None
    return "/".join(parts)


def media_path(media_dir, name):
    """The local file for a media_name() under media_dir (None for a bad name)."""
    name = media_name(name)
    return os.path.join(media_dir, *name.split("/")) if name else None


# ================================================================ discovery
def lan_interfaces():
    """[(name, own_ip, network)] for the real LAN interfaces (Wi-Fi, Ethernet)."""
    found = []
    try:
        out = subprocess.check_output(["ip", "-o", "-4", "addr", "show"], universal_newlines=True)
        for line in out.splitlines():
            parts = line.split()
            name, cidr = parts[1], parts[3]
            if name.startswith(SKIP_IF):
                continue
            iface = ipaddress.ip_interface(cidr)
            if iface.network.prefixlen >= 31 or not iface.ip.is_private:
                continue
            found.append((name, str(iface.ip), iface.network))
    except (OSError, subprocess.CalledProcessError, IndexError, ValueError):
        pass
    if not found:                          # no `ip` tool: the address of the default route, assume a /24
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
            s.close()
            found.append(("default", ip, ipaddress.ip_interface(ip + "/24").network))
        except OSError:
            pass
    return found


def sweep_hosts(own_ip, network, limit=1022):
    """Hosts to probe: the whole subnet up to /22, else the /24 around this machine."""
    if network.num_addresses - 2 > limit:
        network = ipaddress.ip_interface(own_ip + "/24").network
    return [str(h) for h in network.hosts() if str(h) != own_ip]


def _msearch(st, mx=2):
    return ("M-SEARCH * HTTP/1.1\r\nHOST: 239.255.255.250:1900\r\nMAN: \"ssdp:discover\"\r\nMX: %d\r\nST: %s\r\n\r\n"
            % (mx, st)).encode("ascii")


def ssdp_locations(own_ip, hosts, wait=3.0):
    """Description URLs from SSDP: multicast searches out of this interface, plus a unicast search to each host."""
    locs = set()
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
    try:
        s.bind((own_ip, 0))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(own_ip))
        s.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 2)
        s.settimeout(0.25)
        for st in ("urn:schemas-upnp-org:device:MediaRenderer:1", AVT):
            for _ in range(2):
                s.sendto(_msearch(st), SSDP)
        uni = _msearch("ssdp:all", 1)
        for h in hosts:
            try:
                s.sendto(uni, (h, 1900))
            except OSError:
                pass
        end = time.time() + wait
        while time.time() < end:
            try:
                data = s.recvfrom(8192)[0].decode("utf-8", "ignore")
            except socket.timeout:
                continue
            except OSError:
                break
            m = re.search(r"^location:\s*(\S+)", data, re.I | re.M)
            if m and not data.startswith("M-SEARCH"):
                locs.add(m.group(1))
    except OSError:
        pass
    finally:
        s.close()
    return locs


def port_sweep(hosts, workers=64):
    """Description URLs of known renderers (Samsung :9197/dmr) on hosts whose port answers."""
    def probe(h):
        out = []
        for port, path in KNOWN_RENDERERS:
            try:
                socket.create_connection((h, port), 0.6).close()
                out.append("http://%s:%d%s" % (h, port, path))
            except OSError:
                pass
        return out
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return set(u for urls in ex.map(probe, hosts) for u in urls)


def _strip_ns(root):
    for el in root.iter():
        if isinstance(el.tag, str) and "}" in el.tag:
            el.tag = el.tag.split("}", 1)[1]
    return root


def describe(location, timeout=3):
    """Read a UPnP description: a renderer dict {name, ip, model, maker, control, location}, or None."""
    try:
        xml = urllib.request.urlopen(location, timeout=timeout).read()
        root = _strip_ns(ET.fromstring(xml))
    except Exception:
        return None
    base = (root.findtext("URLBase") or "").strip() or location
    for dev in root.iter("device"):
        for svc in dev.iter("service"):
            if "AVTransport" in (svc.findtext("serviceType") or ""):
                ctl = (svc.findtext("controlURL") or "").strip()
                if not ctl:
                    continue
                return {"name": (dev.findtext("friendlyName") or "TV").strip(),
                        "model": (dev.findtext("modelName") or "").strip(),
                        "maker": (dev.findtext("manufacturer") or "").strip(),
                        "category": (dev.findtext("X_deviceCategory") or dev.findtext("deviceType") or "").strip(),
                        "ip": urlparse(location).hostname, "location": location, "control": urljoin(base, ctl)}
    return None


def discover(log=None, hosts_limit=1022):
    """Every DLNA renderer on the LAN, TVs first: [{name, ip, model, maker, control, location}, ...]."""
    log = log or (lambda m: None)
    ifaces = lan_interfaces()
    if not ifaces:
        log("    tv scan: no LAN interface with an IPv4 address (not connected to a network?)")
        return []
    locs = set()
    for name, ip, net in ifaces:
        hosts = sweep_hosts(ip, net, hosts_limit)
        log("    tv scan: %s %s, %d hosts (SSDP multicast + unicast, renderer ports)" % (name, net, len(hosts)))
        res = {}
        t1 = threading.Thread(target=lambda: res.__setitem__("ssdp", ssdp_locations(ip, hosts)))
        t1.start()
        res["ports"] = port_sweep(hosts)
        t1.join()
        locs |= res.get("ssdp", set()) | res["ports"]
    with ThreadPoolExecutor(max_workers=16) as ex:
        devs = [d for d in ex.map(describe, sorted(locs)) if d]
    seen, out = set(), []
    for d in devs:                         # one entry per control URL (a TV can answer on several description URLs)
        if d["control"] not in seen:
            seen.add(d["control"])
            out.append(d)
    out.sort(key=lambda d: (0 if re.search(r"\bTV\b|Display\.TV", d["name"] + " " + d["category"]) else 1, d["ip"]))
    return out



# ------------------------------------------------------------------ waking a Samsung TV from standby
# Ported from yanshee_sim/tv_cast/robot/rcast.py (the robot's caster), where it was proven on the office TV on
# 10 Nov 2026: Wake-on-LAN does nothing on these sets, the remote-control API's KEY_POWER does. Python 3.5, stdlib.
# A pairing token is valid only together with the client name it was issued to. Three pairings exist already:
# this laptop's tv_cast/laptop/tv-open as "ClaudeRemote" (~/.config/tv-open/<ip>.token, 9 Nov 2026), the robot's
# caster yanshee_sim/tv_cast/robot/rcast.py as "YansheeRobot" (~/.tv-token on the Pi), and Q's own (--pair) as
# WAKE_NAME. Each token file is read with its own name, so q_tv.py wakes the TV from the laptop or from the robot.
WAKE_NAME = "YansheeQ"
TOKEN_DIR = os.path.join(os.path.expanduser("~"), ".cache", "q_tv")
TOKEN_SOURCES = (  # (file for the TV's ip, client name) in the order tried
    (lambda ip: os.path.join(TOKEN_DIR, "%s.token" % ip), WAKE_NAME),
    (lambda ip: os.path.join(os.path.expanduser("~"), ".config", "tv-open", "%s.token" % ip), "ClaudeRemote"),
    (lambda ip: os.path.join(os.path.expanduser("~"), ".tv-token"), "YansheeRobot"))
WAKE_WAIT_S = 25.0  # how long to wait for the video player (port 9197) after the power key


def tcp_open(ip, port, timeout=0.8):
    s = socket.socket()
    s.settimeout(timeout)
    try:
        return s.connect_ex((ip, port)) == 0
    except Exception:
        return False
    finally:
        s.close()


def samsung_api(ip, timeout=3):
    """The TV's remote-control API description (port 8001), answered even in network standby, or None."""
    try:
        with urllib.request.urlopen("http://%s:8001/api/v2/" % ip, timeout=timeout) as r:
            return json.loads(r.read().decode("utf-8", "ignore"))
    except Exception:
        return None


def standby_tvs(hosts, workers=64):
    """Samsung TVs on these hosts that answer their remote-control API (port 8001): [(ip, name, power, mac)].
    A TV in network standby is found this way when the renderer scan sees nothing."""
    def probe(h):
        if not tcp_open(h, 8001, 0.5):
            return None
        d = (samsung_api(h) or {}).get("device") or {}
        if not d:
            return None
        return (h, html.unescape(d.get("name") or d.get("modelName") or "Samsung TV"), d.get("PowerState", "?"),
                (d.get("wifiMac") or "").lower())
    with ThreadPoolExecutor(max_workers=workers) as ex:
        return [t for t in ex.map(probe, [str(h) for h in hosts]) if t]


def mac_of(ip):
    """The MAC the laptop's neighbour table has for ip (after a connection it is there), or ''."""
    try:                                   # check_output, not run(capture_output=...): the robot's Python is 3.5
        out = subprocess.check_output(["ip", "neigh", "show", ip], stderr=subprocess.STDOUT, timeout=3).decode("utf-8", "ignore")
    except Exception:
        return ""
    m = re.search(r"lladdr ([0-9a-f:]{17})", out)
    return m.group(1) if m else ""


def send_wol(mac):
    """A Wake-on-LAN magic packet to the MAC, broadcast on ports 9 and 7."""
    mac = re.sub(r"[^0-9a-fA-F]", "", mac or "")
    if len(mac) != 12:
        return False
    packet = b"\xff" * 6 + bytes.fromhex(mac) * 16
    sent = False
    for dest in ("255.255.255.255", "<broadcast>"):
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            s.sendto(packet, (dest, 9))
            s.sendto(packet, (dest, 7))
            s.close()
            sent = True
        except Exception:
            pass
    return sent


def token_path(ip):
    return os.path.join(TOKEN_DIR, "%s.token" % ip)


def read_token(ip):
    """The first pairing token for this TV (see read_tokens), or ''."""
    toks = read_tokens(ip)
    return toks[0][0] if toks else ""


def read_tokens(ip):
    """Every candidate (token, client name) for the TV at ip: Q's own file, the laptop's tv-open pairing
    ("ClaudeRemote"), the robot caster's ~/.tv-token ("YansheeRobot"); the ones filed under this address first, then
    the same folders' tokens filed under other addresses, because a TV whose DHCP address changed keeps its pairing
    (the TV itself rejects a token that is not its own)."""
    out, seen = [], set()
    paths = [(f(ip), name) for f, name in TOKEN_SOURCES]
    for d, name in ((TOKEN_DIR, WAKE_NAME), (os.path.join(os.path.expanduser("~"), ".config", "tv-open"), "ClaudeRemote")):
        try:
            paths += [(os.path.join(d, n), name) for n in sorted(os.listdir(d)) if n.endswith(".token")]
        except Exception:
            pass
    for p, name in paths:
        try:
            if os.path.isfile(p):
                t = open(p).read().strip()
                if t and (t, name) not in seen:
                    seen.add((t, name))
                    out.append((t, name))
        except Exception:
            pass
    return out


def save_token(ip, token):
    os.makedirs(TOKEN_DIR, exist_ok=True)
    with open(token_path(ip), "w") as f:
        f.write(token + "\n")
    return token_path(ip)


# ------------------------------------------------------------------ named TVs
# Several identical sets report the same friendly name ("85\" Crystal UHD"), so a TV is given a
# label (e.g. "meeting room") that maps to its MAC, which is stable across DHCP address changes.
# --tv "meeting room" then finds that TV by its MAC wherever it is. Registry: ~/.cache/q_tv/tv_names.json
NAMES_FILE = os.path.join(TOKEN_DIR, "tv_names.json")


def _norm_name(name):
    return re.sub(r"\s+", " ", (name or "").strip().lower())


def load_names():
    try:
        with open(NAMES_FILE) as f:
            return json.load(f)
    except Exception:
        return {}


def save_name(label, mac, model=""):
    """Record label -> MAC (and model) so --tv <label> selects this TV. Returns the file path."""
    names = load_names()
    names[_norm_name(label)] = {"label": (label or "").strip(), "mac": (mac or "").lower(), "model": model or ""}
    try:
        os.makedirs(TOKEN_DIR, exist_ok=True)
        with open(NAMES_FILE, "w") as f:
            json.dump(names, f, indent=1)
    except Exception:
        pass
    return NAMES_FILE


def name_to_mac(target):
    """The MAC of the saved TV named `target` (lowercase), or '' when `target` is not a saved name."""
    rec = load_names().get(_norm_name(target))
    return (rec or {}).get("mac", "")


def tv_mac(ip, timeout=2):
    """The TV's MAC: from its remote API (wifiMac, answered even in standby), else the neighbour table."""
    d = (samsung_api(ip, timeout) or {}).get("device") or {}
    m = (d.get("wifiMac") or "").lower()
    return m or mac_of(ip)


def resolve_tv_ip(target):
    """The current IP for a --tv value: the IP itself, a saved label's TV (found by its MAC on the LAN), or ''."""
    if is_ip(target):
        return target
    mac = name_to_mac(target)
    if not mac:
        return ""
    last = load_last() or {}
    if (last.get("mac", "") or "").lower() == mac and last.get("ip") and \
            (tcp_open(last["ip"], 8001, 0.6) or tcp_open(last["ip"], 9197, 0.6)):
        return last["ip"]
    hosts = []
    for _n, own, net in lan_interfaces():
        hosts += sweep_hosts(own, net)
    for ip, _name, _power, m in standby_tvs(hosts):
        if (m or "").lower() == mac:
            return ip
    return ""


def _ws_frame(payload, opcode=0x1):
    """A masked client frame (RFC 6455): text by default, a control frame with another opcode."""
    hdr = bytearray([0x80 | opcode])
    n = len(payload)
    mask = os.urandom(4)
    if n < 126:
        hdr.append(0x80 | n)
    elif n < 65536:
        hdr.append(0x80 | 126)
        hdr += struct.pack(">H", n)
    else:
        hdr.append(0x80 | 127)
        hdr += struct.pack(">Q", n)
    hdr += mask
    return bytes(hdr) + bytes(payload[i] ^ mask[i % 4] for i in range(n))


def _ws_connect(ip, token, name, timeout=8):
    """Open the Samsung remote-control WebSocket (TLS, port 8002). Returns the socket after the HTTP 101."""
    import ssl as _ssl
    import base64 as _b64
    raw = socket.create_connection((ip, 8002), timeout=timeout)
    ctx = _ssl.SSLContext(_ssl.PROTOCOL_SSLv23)
    ctx.check_hostname = False
    ctx.verify_mode = _ssl.CERT_NONE
    sock = ctx.wrap_socket(raw, server_hostname=ip)
    path = "/api/v2/channels/samsung.remote.control?name=%s" % _b64.b64encode(name.encode()).decode()
    if token:
        path += "&token=%s" % token
    key = _b64.b64encode(os.urandom(16)).decode()
    sock.sendall((("GET %s HTTP/1.1\r\nHost: %s:8002\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
                   "Sec-WebSocket-Key: %s\r\nSec-WebSocket-Version: 13\r\n\r\n") % (path, ip, key)).encode())
    sock.settimeout(timeout)
    data = b""
    while b"\r\n\r\n" not in data:
        chunk = sock.recv(1024)
        if not chunk:
            raise IOError("ws: no handshake response")
        data += chunk
    if b"101" not in data.split(b"\r\n", 1)[0]:
        raise IOError("ws: upgrade refused")
    sock._ws_buf = data.split(b"\r\n\r\n", 1)[1]
    return sock


def _ws_frames(buf):
    """Split complete server frames off buf: -> ([(opcode, payload), ...], rest)."""
    out = []
    while len(buf) >= 2:
        op = buf[0] & 0x0f
        ln = buf[1] & 0x7f
        hl = 2
        if ln == 126:
            if len(buf) < 4:
                break
            ln = struct.unpack(">H", buf[2:4])[0]
            hl = 4
        elif ln == 127:
            if len(buf) < 10:
                break
            ln = struct.unpack(">Q", buf[2:10])[0]
            hl = 10
        if len(buf) < hl + ln:
            break
        out.append((op, buf[hl:hl + ln]))
        buf = buf[hl + ln:]
    return out, buf


def _ws_wait_connect(sock, timeout=12):
    """Wait for the TV's ms.channel.connect event; returns the token it hands back ('' if none)."""
    end = time.time() + timeout
    buf = getattr(sock, "_ws_buf", b"")
    while time.time() < end:
        sock.settimeout(max(0.5, end - time.time()))
        try:
            d = sock.recv(2048)
        except socket.timeout:
            continue
        if not d:
            raise IOError("closed")
        buf += d
        frames, buf = _ws_frames(buf)
        for op, payload in frames:
            if op == 0x9:
                sock.sendall(_ws_frame(payload, 0xA))
            elif op == 0x1:
                try:
                    msg = json.loads(payload.decode("utf-8", "ignore"))
                except Exception:
                    continue
                if msg.get("event") == "ms.channel.connect":
                    return (msg.get("data") or {}).get("token") or ""
                if msg.get("event") == "ms.channel.unauthorized":
                    raise IOError("unauthorized (pair again: python3 q_tv.py --pair)")
    raise IOError("no connect event")


def samsung_power_key(ip, token, name=WAKE_NAME, hold=12, until=None):
    """KEY_POWER over the remote-control WebSocket, the session held (pongs answered) until `until()` is true (default:
    the TV's player port 9197 answers, i.e. the set woke up; tv_off passes the opposite) or `hold` seconds passed.
    Returns True when the key was sent; False when the TV refused the token (ms.channel.unauthorized) or did not answer."""
    key = (b'{"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":"KEY_POWER","Option":"false",'
           b'"TypeOfRemote":"SendRemoteKey"}}')
    until = until or (lambda: tcp_open(ip, 9197))
    try:
        sock = _ws_connect(ip, token, name, timeout=8)
    except Exception:
        return False
    sent, buf, end = False, getattr(sock, "_ws_buf", b""), time.time() + hold
    try:
        while time.time() < end:
            sock.settimeout(1.5)
            try:
                buf += sock.recv(2048)
            except socket.timeout:
                pass
            frames, buf = _ws_frames(buf)
            for op, payload in frames:
                if op == 0x9:
                    sock.sendall(_ws_frame(payload, 0xA))
                elif op == 0x1 and not sent:
                    if b"ms.channel.unauthorized" in payload:   # this token is not the TV's: the key would be ignored
                        return False
                    sock.sendall(_ws_frame(key))
                    sent = True
            if not sent and time.time() > end - hold + 3:
                sock.sendall(_ws_frame(key))
                sent = True
            if until():          # before the key too: a TV that is on already must not be toggled off
                break
        return sent
    except Exception:
        return sent
    finally:
        try:
            sock.close()
        except Exception:
            pass


def samsung_pair(ip, name=WAKE_NAME, timeout=60):
    """Pair this machine with the TV (the TV on, the prompt on its screen approved); returns the token or ''."""
    try:
        sock = _ws_connect(ip, "", name, timeout=10)
        token = _ws_wait_connect(sock, timeout=timeout)
        sock.close()
        return token
    except Exception:
        return ""


def wake_tv(ip, mac="", log=None, wait_s=WAKE_WAIT_S):
    """Wake the TV at ip if it is in standby: the power key when paired (every token on file is tried, the TV takes
    only its own), Wake-on-LAN when a MAC is known. Returns True when its video player (port 9197) answers, False
    otherwise (off at the wall, no pairing, other network)."""
    log = log or (lambda m: None)
    if tcp_open(ip, 9197):
        return True
    api = samsung_api(ip)
    dev = (api or {}).get("device") or {}
    mac = mac or (dev.get("wifiMac") or "").lower()
    if api is None and not mac:
        return False  # not even the standby API: the set is off, or elsewhere
    tokens = read_tokens(ip) if api is not None else []
    how = []
    if tokens:
        how.append("power key" + (" (%d tokens on file)" % len(tokens) if len(tokens) > 1 else ""))
    elif api is not None:
        log("tv: %s is in standby but this machine is not paired with it (python3 q_tv.py --pair), so only Wake-on-LAN is tried" % ip)
    if mac:
        how.append("Wake-on-LAN")
    if not how:
        return False
    log("tv: %s (%s, %s) is in standby; waking it (%s) ..." % (ip, dev.get("name", "Samsung TV"), dev.get("PowerState", "?"), " + ".join(how)))
    if mac:
        send_wol(mac)
    for t, name in tokens:
        if samsung_power_key(ip, t, name):
            if name == WAKE_NAME:
                save_token(ip, t)  # Q's own token: file it under this address too
            break
    end = time.time() + wait_s
    while time.time() < end:
        if tcp_open(ip, 9197):
            log("tv: %s is on" % ip)
            return True
        time.sleep(2)
    log("tv: %s did not come on in %.0f s" % (ip, wait_s))
    return False


OFF_WAIT_S = 20.0  # how long to wait for the player port to close after the power key


def tv_off(ip, log=None, wait_s=OFF_WAIT_S):
    """Switch the TV at ip off with the power key, ONLY if it is on (its player port 9197 answers): KEY_POWER toggles,
    so a TV in standby is never sent it. Same tokens as the wake (read_tokens: on the robot ~/.tv-token as
    "YansheeRobot"). Returns "off" (the port closed), "already off", "not paired", "no answer" (no token accepted) or
    "still on" (key sent, port still open after wait_s)."""
    log = log or (lambda m: None)
    if not tcp_open(ip, 9197):
        return "already off"
    tokens = read_tokens(ip)
    if not tokens:
        log("tv: %s is on but this machine is not paired with it (python3 q_tv.py --pair); it stays on" % ip)
        return "not paired"
    gone = lambda: not tcp_open(ip, 9197)
    sent = False
    for t, name in tokens:
        if samsung_power_key(ip, t, name, hold=8, until=gone):
            sent = True
            if name == WAKE_NAME:
                save_token(ip, t)
            break
    if not sent:
        log("tv: %s took none of the %d pairing token(s) on file; it stays on" % (ip, len(tokens)))
        return "no answer"
    end = time.time() + wait_s
    while time.time() < end:
        if gone():
            log("tv: %s is off" % ip)
            return "off"
        time.sleep(1)
    log("tv: %s is still on %.0f s after the power key" % (ip, wait_s))
    return "still on"


def load_last():
    try:
        with open(CACHE) as f:
            return json.load(f)
    except Exception:
        return None


def save_last(dev):
    try:
        dev = dict(dev)
        dev["mac"] = mac_of(dev.get("ip", "")) or (load_last() or {}).get("mac", "")
        os.makedirs(os.path.dirname(CACHE), exist_ok=True)
        with open(CACHE, "w") as f:
            json.dump(dev, f, indent=1)
    except Exception:
        pass


def is_ip(text):
    try:
        ipaddress.ip_address(text)
        return True
    except ValueError:
        return False


def local_ip_towards(host):
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect((host, 9))
        return s.getsockname()[0]
    finally:
        s.close()


# ================================================================ serving the files
class _Server(ThreadingMixIn, HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


def _handler(media_dir):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_HEAD(self):
            self._serve(True)

        def do_GET(self):
            self._serve(False)

        def _serve(self, head):
            name = urllib.request.unquote(self.path.split("?")[0].lstrip("/"))
            path = media_path(media_dir, name)                          # only files inside media_dir (subfolders allowed, no "..")
            mime = MIME.get(os.path.splitext(path or "")[1].lower())
            if not path or not mime or not os.path.isfile(path):
                self.send_response(404)
                self.end_headers()
                return
            size = os.path.getsize(path)
            rng, a, b = self.headers.get("Range"), 0, size - 1
            m = re.match(r"bytes=(\d+)-(\d*)", rng or "")
            if m:
                a = int(m.group(1))
                b = int(m.group(2)) if m.group(2) else size - 1
            self.send_response(206 if m else 200)
            self.send_header("Content-Type", mime)
            self.send_header("contentFeatures.dlna.org", DLNA_FLAGS)
            self.send_header("transferMode.dlna.org", "Interactive" if mime.startswith("image/") else "Streaming")
            self.send_header("Accept-Ranges", "bytes")
            if m:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (a, b, size))
            self.send_header("Content-Length", str(b - a + 1))
            self.end_headers()
            if head:
                return
            with open(path, "rb") as f:
                f.seek(a)
                left = b - a + 1
                while left > 0:
                    chunk = f.read(min(262144, left))
                    if not chunk:
                        break
                    try:
                        self.wfile.write(chunk)
                    except Exception:
                        return
                    left -= len(chunk)
    return H


# ================================================================ the caster
class TvCaster(object):
    """Finds and keeps a TV in the background and casts the brain's TV actions to it. Nothing here blocks the caller:
    act() returns at once, and without a TV it only says so."""

    PENDING_S = 120.0  # an action asked while no TV was connected is run when one is found within this long
    want_mac = ""      # class default: no saved-label selection (what name_to_mac returns when --tv is not a label)

    def __init__(self, tv="auto", media_dir="tv_media", port=DEFAULT_PORT, cooldown=20.0, rescan=30.0, log=print,
                 on_state=None, wake=True, off_after=0.0, tick=5.0):
        self.target = (tv or "auto").strip()
        self.want_mac = name_to_mac(self.target)   # set when --tv is a saved TV label: select that TV by its MAC
        self.wake_tv = wake  # wake a TV in standby (the last one used, or --tv IP) when a reply needs it; never at start
        self.woke_at = 0.0
        self.media_dir = os.path.abspath(media_dir)
        self.port, self.cooldown, self.rescan, self.log = port, cooldown, rescan, log
        self.off_after, self.tick = off_after, tick   # switch the TV off after off_after s idle (0 = never); tick = idle check period
        self.on_state = on_state or (lambda connected, text: None)
        self.dev, self.ip = None, None
        self.status = "searching for a TV..."
        self.srv = _Server(("0.0.0.0", port), _handler(self.media_dir))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.lock = threading.Lock()
        self.current, self.loop, self.pushed_at = None, False, 0.0
        self.pending, self.pending_at = None, 0.0   # a file asked for while no TV was connected (the TV being woken/found)
        self.standby_ip = None                      # a TV seen in standby that is woken at the first video
        self.is_off, self.tv_used, self.last_action = False, False, time.time()
        self.closed, self.wake, self.found = threading.Event(), threading.Event(), threading.Event()

    def start(self):
        threading.Thread(target=self._connector, daemon=True).start()
        threading.Thread(target=self._looper, daemon=True).start()
        if self.off_after > 0:
            threading.Thread(target=self._idler, daemon=True).start()
        return self

    # ------------------------------------------------------------ finding the TV
    def _pick(self, devs):
        if not devs:
            return None
        if self.want_mac:                       # --tv is a saved label: the TV with that MAC, nothing else
            for d in devs:
                if tv_mac(d["ip"]) == self.want_mac:
                    return d
            return None
        if self.target not in ("auto", ""):
            for d in devs:
                if d["ip"] == self.target or self.target.lower() in d["name"].lower():
                    return d
            return None
        last = load_last() or {}
        for d in devs:
            if d["control"] == last.get("control"):
                return d
        return devs[0]

    def _find(self):
        """One boot/rescan attempt: the TV named/used before (quick), else a scan of the LAN."""
        quick = []
        if is_ip(self.target):
            quick = ["http://%s:%d%s" % (self.target, p, path) for p, path in KNOWN_RENDERERS]
        last = load_last()
        if last and self.want_mac:              # saved label: quick-reconnect only if the remembered TV is that one
            if (last.get("mac", "") or "").lower() == self.want_mac:
                quick.insert(0, last["location"])
        elif last and (self.target in ("auto", "", last.get("ip")) or self.target.lower() in last.get("name", "").lower()):
            quick.insert(0, last["location"])
        for loc in quick:
            d = describe(loc, timeout=2)
            if d and self._pick([d]):
                return d, [d]
        devs = discover(self.log)
        if is_ip(self.target) and not any(d["ip"] == self.target for d in devs):   # an IP given but nothing described
            return None, devs
        return self._pick(devs), devs

    def _wake_candidate(self):
        """(ip, mac) of the TV worth waking: the --tv IP, the TV used last time (if it fits --tv), else a Samsung TV
        in standby found on the LAN by its remote-control port (the TV's address may have changed); else None."""
        last = load_last() or {}
        if self.want_mac:                       # saved label: the standby TV whose MAC matches, wherever it is
            if (last.get("mac", "") or "").lower() == self.want_mac and (tcp_open(last["ip"], 8001, 0.6) or tcp_open(last["ip"], 9197, 0.6)):
                return last["ip"], last.get("mac", "")
            hosts = []
            for _name, own, net in lan_interfaces():
                hosts += sweep_hosts(own, net)
            for ip, name, power, mac in standby_tvs(hosts):
                if (mac or "").lower() == self.want_mac:
                    self.log("tv: '%s' (%s) found by MAC, power state %s" % (self.target, ip, power))
                    return ip, mac
            return None
        if is_ip(self.target):
            return self.target, (last.get("mac", "") if last.get("ip") == self.target else "")
        fits = lambda name: self.target in ("auto", "") or self.target.lower() in (name or "").lower()
        if last.get("ip") and fits(last.get("name")) and (tcp_open(last["ip"], 8001, 0.6) or tcp_open(last["ip"], 9197, 0.6)):
            return last["ip"], last.get("mac", "")
        hosts = []
        for _name, own, net in lan_interfaces():
            hosts += sweep_hosts(own, net)
        found = [t for t in standby_tvs(hosts) if fits(t[1])]
        if found:
            ip, name, power, mac = found[0]
            self.log("tv: %s (%s) found by its remote-control port, power state %s" % (name, ip, power))
            return ip, mac
        return None

    def pair(self, ip=None):
        """Pair with the TV (it must be on; approve the prompt on its screen); the token is kept for the wake."""
        cand = (ip, "") if ip else self._wake_candidate()
        if not cand:
            return "tv: no TV to pair with (give --tv IP, or connect once first)"
        ip = cand[0]
        token = samsung_pair(ip)
        if not token:
            return "tv: pairing with %s failed (TV on? approve '%s' on its screen within a minute)" % (ip, WAKE_NAME)
        saved = save_token(ip, token)
        # Make the TV you just paired the one Q uses from now on, so it no longer sticks to a
        # previously-used TV when several identical sets are on the network.
        dev = None
        for p, path in KNOWN_RENDERERS:
            dev = describe("http://%s:%d%s" % (ip, p, path), timeout=3)
            if dev:
                break
        if not dev:   # renderer port briefly closed: build a minimal record (Samsung's control URL is fixed)
            d = (samsung_api(ip) or {}).get("device") or {}
            dev = {"name": html.unescape(d.get("name") or d.get("modelName") or "Samsung TV"),
                   "model": d.get("modelName", ""), "maker": "Samsung Electronics", "category": "", "ip": ip,
                   "location": "http://%s:9197/dmr" % ip,
                   "control": "http://%s:9197/upnp/control/AVTransport1" % ip}
        save_last(dev)
        return "tv: paired with %s; token saved in %s; it is now the TV Q uses" % (ip, saved)

    def _connector(self):
        warned = False
        while not self.closed.is_set():
            if self.dev is None:
                t = time.time()
                dev, devs = self._find()
                if dev:
                    self.ip = local_ip_towards(dev["ip"])
                    self.dev, self.is_off, self.standby_ip = dev, False, None
                    save_last(dev)
                    others = [d["name"] + " (" + d["ip"] + ")" for d in devs if d is not dev and d["control"] != dev["control"]]
                    self.status = "%s (%s)" % (dev["name"], dev["ip"])
                    self.log("TV connected: %s, %s %s at %s  (found in %.1f s; serving tv_media from %s:%d)%s"
                             % (dev["name"], dev["maker"], dev["model"], dev["ip"], time.time() - t, self.ip, self.port,
                                ("\n    other TVs found: " + ", ".join(others) + "  (choose with --tv NAME or IP)") if others else ""))
                    self.on_state(True, self.status)
                    self.found.set()
                    warned = False
                    self._run_pending()
                else:
                    cand = self._wake_candidate() if self.wake_tv else None
                    if cand and self.pending and time.time() - self.woke_at > 60:   # a reply needs the TV: wake it now
                        self.woke_at = time.time()
                        if wake_tv(cand[0], cand[1], self.log):
                            continue  # on now: scan again at once
                    elif cand and self.standby_ip != cand[0]:
                        self.standby_ip = cand[0]
                        self.status = "in standby at %s; woken at the first video" % cand[0]
                        self.log("tv: %s is in standby; it is woken (power key) when a reply first needs it, which takes "
                                 "15-25 s on the office set, so that first video starts late" % cand[0])
                        self.on_state(False, self.status)
                    elif not cand and not warned:
                        what = "the TV '%s'" % self.target if self.target not in ("auto", "") else "a TV"
                        names = (" Renderers seen: " + ", ".join("%s (%s)" % (d["name"], d["ip"]) for d in devs) + ".") if devs else ""
                        self.status = "no TV found (still scanning every %.0f s)" % self.rescan
                        self.log("WARNING: could not find %s on the network.%s Q keeps running without the TV; "
                                 "scanning again every %.0f s. (TV on? Same Wi-Fi as this machine?)" % (what, names, self.rescan))
                        self.on_state(False, self.status)
                        warned = True
            self.wake.wait(self.rescan)
            self.wake.clear()

    def _run_pending(self):
        """The file asked for while the TV was being found/woken: cast it now (unless it is too old to make sense)."""
        with self.lock:
            name, self.pending = self.pending, None
            if name and (self.current != name or time.time() - self.pending_at > self.PENDING_S):
                name = None
        if name:
            threading.Thread(target=self._run, args=("push", name), daemon=True).start()

    def _lost(self, err):
        if self.dev is not None:
            self.log("WARNING: lost the TV %s (%s); searching again. Q keeps running." % (self.status, err))
            self.dev, self.found = None, threading.Event()
            self.status = "TV lost, searching..."
            self.on_state(False, self.status)
            self.wake.set()

    # ------------------------------------------------------------ UPnP calls
    def _soap(self, action, body, dev=None):
        dev = dev or self.dev
        env = ('<?xml version="1.0" encoding="utf-8"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
               's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body><u:%s xmlns:u="%s">%s</u:%s>'
               '</s:Body></s:Envelope>' % (action, AVT, body, action)).encode("utf-8")
        req = urllib.request.Request(dev["control"], data=env, headers={
            "Content-Type": 'text/xml; charset="utf-8"', "SOAPACTION": '"%s#%s"' % (AVT, action)})
        return urllib.request.urlopen(req, timeout=6).read().decode("utf-8", "ignore")

    def state(self):
        if self.dev is None:
            return "?"
        try:
            m = re.search(r"<CurrentTransportState>([^<]*)", self._soap("GetTransportInfo", "<InstanceID>0</InstanceID>"))
            return m.group(1) if m else "?"
        except Exception:
            return "?"

    def _push(self, name):
        mime = MIME[os.path.splitext(name)[1].lower()]
        url = "http://%s:%d/%s" % (self.ip, self.port, urllib.request.quote(name))
        kind = "imageItem" if mime.startswith("image/") else "videoItem"
        meta = html.escape(
            '<DIDL-Lite xmlns="urn:schemas-upnp-org:metadata-1-0/DIDL-Lite/" xmlns:dc="http://purl.org/dc/elements/1.1/" '
            'xmlns:upnp="urn:schemas-upnp-org:metadata-1-0/upnp/"><item id="0" parentID="-1" restricted="1">'
            '<dc:title>%s</dc:title><upnp:class>object.item.%s</upnp:class><res protocolInfo="http-get:*:%s:%s">%s</res>'
            '</item></DIDL-Lite>' % (html.escape(name), kind, mime, DLNA_FLAGS, html.escape(url)))
        body = ("<InstanceID>0</InstanceID><CurrentURI>%s</CurrentURI><CurrentURIMetaData>%s</CurrentURIMetaData>"
                % (html.escape(url), meta))
        try:
            self._soap("SetAVTransportURI", body)
        except urllib.request.HTTPError as e:
            if "705" not in e.read().decode("utf-8", "ignore"):
                raise
            # 705 "Transport is locked": the TV is still busy with the last item, or waiting for someone to allow this
            # device (Samsung asks once per new device). Stop, wait, try once more.
            try:
                self._soap("Stop", "<InstanceID>0</InstanceID>")
            except Exception:
                pass
            time.sleep(1.5)
            try:
                self._soap("SetAVTransportURI", body)
            except urllib.request.HTTPError:
                raise RuntimeError("the TV says its player is locked (UPnP 705). If the TV shows a prompt to allow this "
                                   "device, press Allow on the remote (asked once per new device), then greet Q again")
        try:
            self._soap("Play", "<InstanceID>0</InstanceID><Speed>1</Speed>")
        except Exception:
            if not mime.startswith("image/"):     # photos show on SetAVTransportURI; the TV answers Play with an error
                raise

    # ------------------------------------------------------------ what the brain calls
    def act(self, action):
        """Run a parsed TV action in the background. Returns a short line saying what was done (or skipped)."""
        if not action:
            return None
        self.last_action = time.time()
        if action.get("off"):
            with self.lock:
                self.current, self.loop, self.pending = None, False, None
            if self.dev is None or self.is_off:
                return "tv: off already (%s)" % self.status
            threading.Thread(target=self._switch_off, args=("asked by the brain",), daemon=True).start()
            return "tv: switching the TV off"
        if action.get("stop"):
            with self.lock:
                self.current, self.loop, self.pending = None, False, None
            if self.dev is None or self.is_off:
                return "tv: no TV connected (%s)" % self.status
            threading.Thread(target=self._run, args=("stop", None), daemon=True).start()
            return "tv: stop"
        name = media_name(action["file"])
        if not name:
            return "tv: bad file name %r (a name or a relative path inside %s)" % (action["file"], self.media_dir)
        if os.path.splitext(name)[1].lower() not in MIME:
            return "tv: unsupported file type %s" % name
        if not os.path.isfile(media_path(self.media_dir, name)):
            return "tv: missing %s in %s" % (name, self.media_dir)
        if self.dev is None:
            with self.lock:   # queued: the connector finds (and wakes, if a TV in standby is known) the TV and casts it
                self.current, self.loop, self.pushed_at = name, action.get("loop", False), time.time()
                self.pending, self.pending_at = name, time.time()
            self.wake.set()   # search right away rather than at the next rescan
            if self.standby_ip and self.wake_tv:
                return "tv: waking the TV at %s and casting %s (the set takes 15-25 s to come on, so the video starts late)" % (self.standby_ip, name)
            return "tv: no TV connected yet; %s is cast when one is found (%s)" % (name, self.status)
        with self.lock:
            if name == self.current and time.time() - self.pushed_at < self.cooldown and not self.is_off:
                return "tv: %s already on screen" % name        # "hi" twice in a row does not restart the video
            self.current, self.loop, self.pushed_at = name, action.get("loop", False), time.time()
        cold = self.is_off or not tcp_open(self.dev["ip"], 9197, 0.5)
        threading.Thread(target=self._run, args=("push", name), daemon=True).start()
        if cold:
            return "tv: waking the TV and casting %s (the set takes 15-25 s to come on, so the video starts late)" % name
        return "tv: %s%s on %s" % (name, " (loop)" if action.get("loop") else "", self.status)

    def _run(self, what, name):
        try:
            if what == "stop":
                self._soap("Stop", "<InstanceID>0</InstanceID>")
            else:
                if not tcp_open(self.dev["ip"], 9197, 0.5):   # the TV went to standby (or Q switched it off): wake it first
                    if not self.wake_tv:
                        raise RuntimeError("the TV is off and waking is disabled (--tv-wake off)")
                    last = load_last() or {}
                    if not wake_tv(self.dev["ip"], last.get("mac", "") if last.get("ip") == self.dev["ip"] else "", self.log):
                        raise RuntimeError("the TV did not come on, %s not shown" % name)
                self.is_off = False
                self._push(name)
                self.tv_used = True
            self.last_action = time.time()
            self.log("    tv: %s %s" % (what, name or ""))
        except Exception as e:
            with self.lock:
                self.current = None
            if isinstance(e, (OSError, socket.timeout)) and not hasattr(e, "code"):   # unreachable, not an HTTP error
                self._lost(e)
            else:
                self.log("    tv %s failed: %s" % (what, e))

    # ------------------------------------------------------------ switching the TV off when it is not needed
    def _playing(self):
        with self.lock:
            name, loop = self.current, self.loop
        return bool(name) and (loop or self.state() in ("PLAYING", "TRANSITIONING", "PAUSED_PLAYBACK"))

    def _idler(self):
        """After off_after seconds with no TV action and nothing playing, switch off the TV Q has used."""
        while not self.closed.wait(self.tick):
            if self.dev is None or self.is_off or not self.tv_used or time.time() - self.last_action < self.off_after:
                continue
            if self._playing():
                self.last_action = time.time()   # the idle time counts from the end of the video
                continue
            self._switch_off("after %.0f s idle" % self.off_after)

    def _switch_off(self, why):
        if self.dev is None:
            return "already off"
        with self.lock:
            self.current, self.loop, self.pending, self.is_off, self.tv_used = None, False, None, True, False
        res = tv_off(self.dev["ip"], self.log)
        if res == "off":
            self.log("tv: switched the TV off %s" % why)
        else:
            self.log("tv: %s %s: %s" % ("TV not switched off" if res != "already off" else "the TV was off already", why, res))
        self.is_off = res in ("off", "already off")
        self.status = "%s (%s), %s" % (self.dev["name"], self.dev["ip"], "off" if self.is_off else "still on")
        self.on_state(True, self.status)
        return res

    def _looper(self):
        """For "loop" actions: start the file again whenever the TV reports it has finished."""
        while not self.closed.wait(4):
            with self.lock:
                name = self.current if self.loop and time.time() - self.pushed_at > 8 else None
            if name and self.dev is not None and self.state() in ("STOPPED", "NO_MEDIA_PRESENT"):
                with self.lock:
                    if self.current != name:
                        continue
                    self.pushed_at = time.time()
                self._run("push", name)

    def close(self):
        self.closed.set()
        self.wake.set()
        if self.off_after > 0 and self.tv_used and self.dev is not None and not self.is_off:
            self.log("tv: switching the TV off (exit) ...")
            self._switch_off("at exit")
        self.srv.shutdown()
        self.srv.server_close()


# ================================================================ the TV layer run from the robot
class RobotTvCaster(object):
    """Q's TV layer with the ROBOT doing the TV work (live_arabic_web.py --robot IP, --tv-via robot):

    * start(): this file goes to /home/pi/q_tv.py and the media to /home/pi/tv_media/ (only files whose md5 differs),
      through `run`, a callable over the robot's ssh link (robot_audio.RobotAudio._run: the multiplexed connection the
      audio uses; a fresh ssh handshake per command would starve the Pi's audio). Nothing is scanned or woken.
    * a cast runs on the Pi as a transient systemd unit (a plain background process dies with the ssh session):
          sudo systemd-run --unit=q-tv-cast --uid=pi /bin/sh -c 'exec python3 -u /home/pi/q_tv.py FILE --tv-media
              /home/pi/tv_media --wait 90 [--tv X] > /home/pi/q_tv.log 2>&1'
      preceded by `systemctl stop q-tv-cast` (the previous cast). On the Pi, q_tv.py finds the TV, wakes it when it is
      in standby (its own pairing: ~/.tv-token as "YansheeRobot"), serves the file and exits when the TV has played it.
      The unit's state and log are polled every few seconds while it runs, so the laptop prints what happened.
    * stop = `systemctl stop q-tv-cast` + `python3 /home/pi/q_tv.py stop`; off = `python3 /home/pi/q_tv.py off`
      (power key only if the TV is on). The TV is switched off after off_after s with no action and nothing playing,
      and in close(); 0 = never.
    act() returns at once with a note; `run(command, input=None, timeout=25) -> (returncode, stdout, stderr)`."""

    UNIT = "q-tv-cast"

    def __init__(self, run, host="robot", tv="auto", media_dir="tv_media", cooldown=20.0, off_after=90.0, log=print,
                 on_state=None, user="pi", wake=True, wait_tv=90, poll_s=3.0, tick=5.0, local_script=None):
        self.run, self.host, self.target = run, host, (tv or "auto").strip()
        self.media_dir = os.path.abspath(media_dir)
        self.cooldown, self.off_after, self.log, self.wake_tv = cooldown, off_after, log, wake
        self.wait_tv, self.poll_s, self.tick = wait_tv, poll_s, tick
        self.on_state = on_state or (lambda connected, text: None)
        self.user = user
        self.home = "/root" if user == "root" else "/home/%s" % user
        self.script, self.media, self.logfile = self.home + "/q_tv.py", self.home + "/tv_media", self.home + "/q_tv.log"
        self.local_script = local_script or os.path.abspath(__file__)
        self.lock, self.closed = threading.Lock(), threading.Event()
        self.current, self.loop, self.pushed_at, self.last_action = None, False, 0.0, time.time()
        self.playing, self.tv_used, self.tv_ip, self.gen = False, False, None, 0
        self.status = "via the robot %s; the TV is woken at the first video" % host
        self.copied = []
        if is_ip(self.target):
            self.tv_ip = self.target
        else:
            self.tv_ip = (load_last() or {}).get("ip")   # the laptop's memory of the TV, only to say whether a wake is due

    # ------------------------------------------------------------ the link
    def _sh(self, cmd, input=None, timeout=25):
        rc, out, err = self.run(cmd, input, timeout)
        return rc, (out or b"").decode("utf-8", "ignore"), (err or b"").decode("utf-8", "ignore")

    def _tv_arg(self):
        return (" --tv " + shlex.quote(self.target)) if self.target not in ("auto", "") else ""

    def cast_cmd(self, name, loop=False):
        inner = "exec python3 -u %s %s --tv-media %s --wait %d%s%s > %s 2>&1" % (
            self.script, shlex.quote(name + (" loop" if loop else "")), self.media, self.wait_tv, self._tv_arg(),
            "" if self.wake_tv else " --no-wake", self.logfile)
        return ("sudo -n systemctl stop %s 2>/dev/null; sudo -n systemctl reset-failed %s 2>/dev/null; "
                "sudo -n systemd-run --unit=%s --uid=%s --setenv=HOME=%s /bin/sh -c %s"
                % (self.UNIT, self.UNIT, self.UNIT, self.user, self.home, shlex.quote(inner)))

    def stop_cmd(self):
        return "sudo -n systemctl stop %s 2>/dev/null; python3 %s stop --no-wake --wait 15 --tv-media %s%s" % (
            self.UNIT, self.script, self.media, self._tv_arg())

    def off_cmd(self):
        return "sudo -n systemctl stop %s 2>/dev/null; python3 %s off%s" % (self.UNIT, self.script, self._tv_arg())

    def poll_cmd(self):
        return "systemctl is-active %s 2>/dev/null; cat %s 2>/dev/null" % (self.UNIT, self.logfile)

    # ------------------------------------------------------------ start: copy what the robot needs
    def start(self):
        """Copy q_tv.py and the media to the robot (only what changed). Raises RuntimeError when the robot cannot be
        reached, so the caller can fall back to casting from the laptop."""
        last = None
        for attempt in range(3):                      # a freshly booted Pi answers its first ssh handshake slowly
            try:
                self._sync()
                last = None
                break
            except Exception as e:
                last = e
                if attempt < 2:
                    self.log("tv: the robot %s does not answer ssh yet (try %d/3), retrying" % (self.host, attempt + 1))
                    time.sleep(3)
        if last is not None:
            raise RuntimeError("cannot prepare the robot %s for the TV: %s" % (self.host, last))
        if self.off_after > 0:
            threading.Thread(target=self._idler, daemon=True).start()
        self.on_state(True, self.status)
        return self

    def _sync(self):
        files, subdirs = [(self.local_script, self.script)], []
        for folder, dirs, names in os.walk(self.media_dir):        # tv_media/ and its subfolders ("alex/alex_p05.mp4")
            dirs[:] = sorted(d for d in dirs if not d.startswith(("_", ".")))   # _extracted/, .cache/: work folders, not media
            rel = os.path.relpath(folder, self.media_dir).replace(os.sep, "/")
            rel = "" if rel == "." else rel + "/"
            if rel:
                subdirs.append(self.media + "/" + rel.rstrip("/"))
            for n in sorted(names):
                if os.path.splitext(n)[1].lower() in MIME and os.path.isfile(os.path.join(folder, n)):
                    files.append((os.path.join(folder, n), self.media + "/" + rel + n))
        rc, out, err = self._sh("mkdir -p %s %s/.cache/q_tv%s && md5sum %s %s/*%s 2>/dev/null; true"
                                % (self.media, self.home, "".join(" " + shlex.quote(d) for d in subdirs), self.script, self.media,
                                   "".join(" " + shlex.quote(d) + "/*" for d in subdirs)), timeout=120)   # 200 MB on a Pi 3: ~20 s
        if rc != 0:
            raise RuntimeError(err.strip()[-200:] or "ssh failed (%d)" % rc)
        have = {}
        for line in out.splitlines():
            parts = line.split(None, 1)
            if len(parts) == 2:
                have[parts[1].strip()] = parts[0]
        for local, remote in files:
            with open(local, "rb") as f:
                data = f.read()
            if have.get(remote) == hashlib.md5(data).hexdigest():
                continue
            rc, out, err = self._sh("cat > %s" % remote, input=data, timeout=180)
            if rc != 0:
                raise RuntimeError("copying %s: %s" % (os.path.basename(local), err.strip()[-200:] or rc))
            self.copied.append(os.path.basename(local))
        last = load_last()
        if last and last.get("ip"):   # keep the robot's memory of the TV in step with the laptop's, so it does
            self._sh("mkdir -p %s/.cache/q_tv && cat > %s/.cache/q_tv/last_tv.json" % (self.home, self.home),  # not stick to an old TV
                     input=json.dumps(last).encode("utf-8"))
        names = load_names()
        if names:                     # the TV-label registry, so --tv "meeting room" resolves on the robot as well
            self._sh("mkdir -p %s/.cache/q_tv && cat > %s/.cache/q_tv/tv_names.json" % (self.home, self.home),
                     input=json.dumps(names).encode("utf-8"))
        self.log("TV layer (robot): %s has q_tv.py and %d media file(s)%s" % (
            self.host, len(files) - 1, ("; copied " + ", ".join(self.copied)) if self.copied else " (unchanged)"))

    # ------------------------------------------------------------ what the brain calls
    def act(self, action):
        """Run a parsed TV action on the robot in the background. Returns a short note saying what happens."""
        if not action:
            return None
        self.last_action = time.time()
        if action.get("off"):
            with self.lock:
                self.current, self.loop, self.playing = None, False, False
            self.gen += 1
            threading.Thread(target=self._off, args=("asked by the brain",), daemon=True).start()
            return "tv (robot): switching the TV off"
        if action.get("stop"):
            with self.lock:
                self.current, self.loop, self.playing = None, False, False
            self.gen += 1
            threading.Thread(target=self._stop, daemon=True).start()
            return "tv (robot): stop"
        name = media_name(action["file"])
        if not name:
            return "tv (robot): bad file name %r (a name or a relative path inside %s)" % (action["file"], self.media_dir)
        if os.path.splitext(name)[1].lower() not in MIME:
            return "tv (robot): unsupported file type %s" % name
        if not os.path.isfile(media_path(self.media_dir, name)):
            return "tv (robot): missing %s in %s" % (name, self.media_dir)
        with self.lock:
            if name == self.current and time.time() - self.pushed_at < self.cooldown:
                return "tv (robot): %s already on screen" % name
            self.current, self.loop, self.pushed_at = name, bool(action.get("loop")), time.time()
            self.playing, self.tv_used = True, True
            self.gen += 1
            gen = self.gen
        cold = bool(self.tv_ip) and not tcp_open(self.tv_ip, 9197, 0.5)
        threading.Thread(target=self._cast, args=(name, self.loop, gen), daemon=True).start()
        if cold:
            return "tv (robot): waking the TV and casting %s (the set takes 15-25 s to come on, so the video starts late)" % name
        if not self.tv_ip:
            return "tv (robot): casting %s (the robot finds the TV and wakes it if it is in standby: the first video can start 15-45 s late)" % name
        return "tv (robot): casting %s%s" % (name, " (loop)" if action.get("loop") else "")

    def _cast(self, name, loop, gen):
        try:
            rc, out, err = self._sh(self.cast_cmd(name, loop), timeout=30)
            if rc != 0:
                raise RuntimeError(err.strip()[-200:] or out.strip()[-200:] or "exit %d" % rc)
        except Exception as e:
            self.log("    tv (robot): cast of %s failed: %s" % (name, e))
            with self.lock:
                self.playing, self.current = False, None
            self.on_state(False, "via the robot %s: cast failed (%s)" % (self.host, e))
            return
        self.on_state(True, "via the robot %s: %s" % (self.host, name))
        self._watch(name, gen)

    def _watch(self, name, gen):
        """Follow the cast unit on the robot: print its log lines as they appear, note when it has finished."""
        seen, wait, ended = 0, self.poll_s, False
        while not self.closed.wait(wait) and gen == self.gen:
            try:
                rc, out, err = self._sh(self.poll_cmd(), timeout=20)
            except Exception as e:
                self.log("    tv (robot): lost sight of the cast (%s)" % e)
                break
            lines = out.splitlines()
            state = lines[0].strip() if lines else "unknown"
            for line in lines[1 + seen:]:
                line = line.strip()
                if line:
                    self.log("    tv (robot): " + line)
                    m = re.search(r"TV connected: .* at (\d+\.\d+\.\d+\.\d+)", line)
                    if m:
                        self.tv_ip = m.group(1)
            seen = max(seen, len(lines) - 1)
            if state not in ("active", "activating", "reloading"):
                ended = state
                break
            wait = min(10.0, wait * 1.5)
        if gen == self.gen:
            with self.lock:
                self.playing = False
            self.last_action = time.time()   # the idle time counts from the end of the video
            if ended == "failed":
                self.log("    tv (robot): the cast of %s failed on the robot (see the lines above; /home/pi/q_tv.log)" % name)
                self.on_state(False, "via the robot %s: %s failed" % (self.host, name))
            elif ended:
                self.on_state(True, "via the robot %s: %s done" % (self.host, name))

    def _stop(self):
        try:
            rc, out, err = self._sh(self.stop_cmd(), timeout=40)
            self.log("    tv (robot): stop%s" % ((" (" + out.strip().splitlines()[-1] + ")") if out.strip() else ""))
        except Exception as e:
            self.log("    tv (robot): stop failed: %s" % e)

    def _off(self, why):
        with self.lock:
            self.current, self.loop, self.playing, self.tv_used = None, False, False, False
        try:
            rc, out, err = self._sh(self.off_cmd(), timeout=60)
            res = (out.strip().splitlines() or [""])[-1]
        except Exception as e:
            self.log("    tv (robot): switching the TV off failed: %s" % e)
            return "failed"
        if "already off" in res:
            self.log("    tv (robot): the TV was off already (%s)" % why)
        elif res.startswith("TV ") and res.endswith(" is off"):
            self.log("    tv (robot): switched off %s" % why)
        else:
            self.log("    tv (robot): TV not switched off %s: %s" % (why, res or err.strip()[-200:] or "no answer"))
        self.status = "via the robot %s: TV off (%s)" % (self.host, why)
        self.on_state(True, self.status)
        return res

    def _idler(self):
        while not self.closed.wait(self.tick):
            with self.lock:
                due = self.tv_used and not self.playing and time.time() - self.last_action >= self.off_after
            if due:
                self._off("after %.0f s idle" % self.off_after)

    def close(self):
        self.closed.set()
        self.gen += 1
        if self.tv_used and self.off_after > 0:
            self.log("tv (robot): switching the TV off (exit) ...")
            self._off("at exit")
        elif self.playing:                       # --tv-off-after 0: the TV stays as it is, but the cast must not outlive Q
            self._stop()


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Find TVs on the network, or cast one TV action the way Q does.")
    ap.add_argument("action", nargs="?", help="a file (path, or name inside --tv-media), optionally with 'loop' in quotes, 'stop', or 'off' "
                    "(switch the TV off, only if it is on)")
    ap.add_argument("--wait", type=float, default=40, help="seconds to wait for the TV to be found (and woken) before giving up (default 40)")
    ap.add_argument("--scan", action="store_true", help="only list the TVs (DLNA renderers) on the network")
    ap.add_argument("--pair", action="store_true", help="pair this machine with the TV (--tv IP, or the last TV used; the TV on, approve "
                    "the prompt on its screen): afterwards Q wakes it from standby")
    ap.add_argument("--wake", action="store_true", help="only wake the TV (--tv IP, or the last TV used) and report")
    ap.add_argument("--no-wake", action="store_true", help="never try to wake a TV in standby")
    ap.add_argument("--tv", default="auto", help="auto (default), an IP, a saved label (--name), or part of the TV's name")
    ap.add_argument("--name", default="", help='label for this TV, e.g. "meeting room"; with --pair it is saved, so later --tv "meeting room" picks it')
    ap.add_argument("--names", action="store_true", help="list the saved TV labels")
    ap.add_argument("--tv-media", default=None, help="folder with the media (default: the file's own folder, else ./tv_media)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    a = ap.parse_args()
    if a.names:
        names = load_names()
        if not names:
            print('no TV labels yet. Give one when pairing: --pair --tv IP --name "meeting room"')
        for rec in sorted(names.values(), key=lambda r: r.get("label", "").lower()):
            print("  %-22s %s  %s" % (rec.get("label", "?"), rec.get("mac", "?"), rec.get("model", "")))
        return
    if a.pair or a.wake or (a.name and not a.action):
        last = load_last() or {}
        ip = resolve_tv_ip(a.tv) or (last.get("ip") if a.tv in ("auto", "") else "")
        if not ip:
            print("no TV found for --tv %r: give --tv IP, label it, or run once with the TV on" % a.tv)
            return
        if a.pair:
            token = samsung_pair(ip)
            if not token:
                print("pairing with %s failed: TV on? approve '%s' on its screen within a minute" % (ip, WAKE_NAME))
                return
            msg = "paired with %s; token saved in %s" % (ip, save_token(ip, token))
            if a.name:
                d = (samsung_api(ip) or {}).get("device") or {}
                save_name(a.name, tv_mac(ip), d.get("modelName", ""))
                msg += '; labelled "%s" (now: --tv "%s")' % (a.name, a.name)
            print(msg)
        elif a.wake:
            ok = wake_tv(ip, last.get("mac", "") if last.get("ip") == ip else "", print)
            print("TV %s is %s" % (ip, "on" if ok else "not answering (off at the wall, not paired, or another network)"))
        else:   # --name alone: label an existing TV without re-pairing
            d = (samsung_api(ip) or {}).get("device") or {}
            save_name(a.name, tv_mac(ip), d.get("modelName", ""))
            print('labelled %s as "%s" (now: --tv "%s")' % (ip, a.name, a.name))
        return
    if a.scan or not a.action:
        t = time.time()
        devs = discover(print)
        labels = {}
        for rec in load_names().values():
            labels[(rec.get("mac") or "").lower()] = rec.get("label", "")
        # Also ask Samsung's remote API (port 8001). This finds TVs that have no live DLNA
        # renderer right now (in standby, so port 9197 is closed) and is a second, independent
        # chance to see a TV whose renderer probe was dropped in the port-sweep burst.
        live_ips = set(d["ip"] for d in devs)
        hosts = []
        for _n, own, net in lan_interfaces():
            hosts += sweep_hosts(own, net)
        extra = [e for e in standby_tvs(hosts) if e[0] not in live_ips]
        print("%d renderer(s)%s in %.1f s:" % (
            len(devs), (" + %d more Samsung TV(s)" % len(extra)) if extra else "", time.time() - t))
        for d in devs:
            label = labels.get(tv_mac(d["ip"]), "")
            print("  %-22s %-15s %s %s%s" % (d["name"], d["ip"], d["maker"], d["model"],
                                             ('   label: "%s"' % label) if label else ""))
        for ip, name, power, mac in extra:
            label = labels.get(mac, "") or labels.get(tv_mac(ip), "")
            state = "standby" if str(power).lower() != "on" else "on, no DLNA"
            print("  %-22s %-15s Samsung TV (%s)%s" % (name, ip, state,
                                                       ('   label: "%s"' % label) if label else ""))
        standbys = [e for e in extra if str(e[2]).lower() != "on"]
        if standbys:
            print("  (%d TV(s) in standby — cast to one by name or IP and it is woken automatically)" % len(standbys))
        return
    act = parse_action(a.action)
    last = load_last() or {}
    known_ip = a.tv if is_ip(a.tv) else last.get("ip")   # the TV this machine knows, for the actions that must not wake it
    if act and act.get("off"):                   # off: the power key only if the TV is on (its player answers); never a scan or a wake
        if not known_ip:
            print("no TV known: nothing switched off (give --tv IP, or cast once so the TV is remembered)")
            return
        res = tv_off(known_ip, print)
        print("TV %s is %s" % (known_ip, {"off": "off", "already off": "already off", "still on": "still on"}.get(res, "not switched off (%s)" % res)))
        return
    if act and act.get("stop") and known_ip and not tcp_open(known_ip, 9197, 1.0):
        print("TV %s is off; nothing to stop" % known_ip)
        return
    media = a.tv_media
    if act and act.get("file") and not media and os.path.dirname(a.action.split()[0]):
        media = os.path.dirname(os.path.abspath(a.action.split()[0]))   # a path on this machine: serve it from its own folder
        act["file"] = os.path.basename(act["file"])
    # with --tv-media (the robot's casts) the name may be a relative path inside it, "alex/alex_p05.mp4": kept as it is
    media = media or os.path.join(os.path.dirname(os.path.abspath(__file__)), "tv_media")
    is_file = bool(act and act.get("file"))
    c = TvCaster(a.tv, media, port=a.port, cooldown=0, rescan=5, wake=not a.no_wake and is_file, off_after=0).start()
    if is_file:                                  # queued: the TV is found (and woken, if it is in standby) and the file cast as soon as it is on
        print(c.act(act))
    if not c.found.wait(a.wait):
        print("no TV found in %.0f s" % a.wait)
        c.close()
        sys.exit(1)
    if not is_file:
        print(c.act(act))
    if is_file:                                  # keep serving until the TV has played it (or Ctrl-C / systemctl stop)
        try:
            t0, began = time.time(), False
            while True:
                time.sleep(3)
                st = c.state()
                began = began or st in ("PLAYING", "TRANSITIONING", "PAUSED_PLAYBACK")
                if (began and st in ("STOPPED", "NO_MEDIA_PRESENT") and not act["loop"]) or (not began and time.time() - t0 > 45):
                    print("TV state %s; done" % st)
                    break
        except KeyboardInterrupt:
            pass
    else:
        time.sleep(2)
    c.close()


if __name__ == "__main__":
    main()
