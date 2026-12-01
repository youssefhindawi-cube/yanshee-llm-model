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
  4. a TV in network standby is woken: Samsung TVs keep their remote-control API (ports 8001/8002) up in standby,
     so the last TV used is sent the POWER key over that API (the method the robot's caster yanshee_sim/tv_cast
     uses; it needs one pairing, `python3 q_tv.py --pair`, approved on the TV's screen, the token kept in
     ~/.cache/q_tv/), and a Wake-on-LAN packet to its MAC as a fallback (ignored by most Samsung sets).

Casting is the method proven in yanshee_sim/tv_cast (rcast.py, tvcast): this machine serves the file over HTTP and
tells the TV's renderer to play that URL (UPnP SetAVTransportURI + Play). Standard library only, Python 3.5-compatible,
so it runs on the laptop and on the Yanshee alike.

TV actions (the "التلفزيون (TV)" column of the brain's quick-answer table):
    welcome.mp4          play the file once (files live in tv_media/ next to the brain .md, or --tv-media DIR)
    welcome.mp4 loop     play it and start it again whenever it ends, until another action replaces it
    stop                 stop whatever the TV is playing
    (empty or -)         leave the TV as it is

Choosing a TV: --tv auto (default: the last one used, else the first TV found), --tv off, --tv 192.168.1.6 (an IP),
or --tv "Q80" (part of the TV's name, when several are found).

Try it on its own:
    python3 q_tv.py --scan                               # list the TVs on the network
    python3 q_tv.py tv_media/welcome.mp4                 # find a TV and play the file once
    python3 q_tv.py --tv 192.168.1.6 stop
"""
from __future__ import print_function

import html
import ipaddress
import json
import os
import re
import socket
import struct
import subprocess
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
    """Table cell -> None, {"stop": True} or {"file": name, "loop": bool}."""
    cell = (cell or "").strip().strip("`")
    if not cell or cell in ("-", "—", "–"):
        return None
    words = cell.split()
    if words[0].lower() == "stop":
        return {"stop": True}
    return {"file": words[0], "loop": any(w.lower() == "loop" for w in words[1:])}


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
    try:
        out = subprocess.run(["ip", "neigh", "show", ip], capture_output=True, text=True, timeout=3).stdout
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


def samsung_power_key(ip, token, name=WAKE_NAME, hold=12):
    """KEY_POWER over the remote-control WebSocket, the session held (pongs answered) until the TV's player comes up.
    Returns True when the key was sent."""
    key = (b'{"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":"KEY_POWER","Option":"false",'
           b'"TypeOfRemote":"SendRemoteKey"}}')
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
                    sock.sendall(_ws_frame(key))
                    sent = True
            if not sent and time.time() > end - hold + 3:
                sock.sendall(_ws_frame(key))
                sent = True
            if tcp_open(ip, 9197):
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
            path = os.path.join(media_dir, os.path.basename(name))      # only files directly inside media_dir
            mime = MIME.get(os.path.splitext(path)[1].lower())
            if not mime or not os.path.isfile(path):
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

    def __init__(self, tv="auto", media_dir="tv_media", port=DEFAULT_PORT, cooldown=20.0, rescan=30.0, log=print,
                 on_state=None, wake=True):
        self.target = (tv or "auto").strip()
        self.wake_tv = wake  # wake a TV in standby (the last one used, or --tv IP) before giving up on a scan
        self.woke_at = 0.0
        self.media_dir = os.path.abspath(media_dir)
        self.port, self.cooldown, self.rescan, self.log = port, cooldown, rescan, log
        self.on_state = on_state or (lambda connected, text: None)
        self.dev, self.ip = None, None
        self.status = "searching for a TV..."
        self.srv = _Server(("0.0.0.0", port), _handler(self.media_dir))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.lock = threading.Lock()
        self.current, self.loop, self.pushed_at = None, False, 0.0
        self.closed, self.wake, self.found = threading.Event(), threading.Event(), threading.Event()

    def start(self):
        threading.Thread(target=self._connector, daemon=True).start()
        threading.Thread(target=self._looper, daemon=True).start()
        return self

    # ------------------------------------------------------------ finding the TV
    def _pick(self, devs):
        if not devs:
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
        if last and (self.target in ("auto", "", last.get("ip")) or self.target.lower() in last.get("name", "").lower()):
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
        return "tv: paired with %s; token saved in %s (Q can now wake it from standby)" % (ip, save_token(ip, token))

    def _connector(self):
        warned = False
        while not self.closed.is_set():
            if self.dev is None:
                t = time.time()
                dev, devs = self._find()
                if dev:
                    self.ip = local_ip_towards(dev["ip"])
                    self.dev = dev
                    save_last(dev)
                    others = [d["name"] + " (" + d["ip"] + ")" for d in devs if d is not dev and d["control"] != dev["control"]]
                    self.status = "%s (%s)" % (dev["name"], dev["ip"])
                    self.log("TV connected: %s, %s %s at %s  (found in %.1f s; serving tv_media from %s:%d)%s"
                             % (dev["name"], dev["maker"], dev["model"], dev["ip"], time.time() - t, self.ip, self.port,
                                ("\n    other TVs found: " + ", ".join(others) + "  (choose with --tv NAME or IP)") if others else ""))
                    self.on_state(True, self.status)
                    self.found.set()
                    warned = False
                elif self.wake_tv and self._wake_candidate() and time.time() - self.woke_at > 60:
                    self.woke_at = time.time()
                    ip, mac = self._wake_candidate()
                    if wake_tv(ip, mac, self.log):
                        continue  # on now: scan again at once
                elif not warned:
                    what = "the TV '%s'" % self.target if self.target not in ("auto", "") else "a TV"
                    names = (" Renderers seen: " + ", ".join("%s (%s)" % (d["name"], d["ip"]) for d in devs) + ".") if devs else ""
                    self.status = "no TV found (still scanning every %.0f s)" % self.rescan
                    self.log("WARNING: could not find %s on the network.%s Q keeps running without the TV; "
                             "scanning again every %.0f s. (TV on? Same Wi-Fi as this machine?)" % (what, names, self.rescan))
                    self.on_state(False, self.status)
                    warned = True
            self.wake.wait(self.rescan)
            self.wake.clear()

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
        if action.get("stop"):
            if self.dev is None:
                return "tv: no TV connected (%s)" % self.status
            with self.lock:
                self.current, self.loop = None, False
            threading.Thread(target=self._run, args=("stop", None), daemon=True).start()
            return "tv: stop"
        name = os.path.basename(action["file"])
        if os.path.splitext(name)[1].lower() not in MIME:
            return "tv: unsupported file type %s" % name
        if not os.path.isfile(os.path.join(self.media_dir, name)):
            return "tv: missing %s in %s" % (name, self.media_dir)
        if self.dev is None:
            self.wake.set()  # a new search (and a wake, if a TV is known) right away rather than at the next rescan
            return "tv: no TV connected, %s not shown (%s)" % (name, self.status)
        with self.lock:
            if name == self.current and time.time() - self.pushed_at < self.cooldown:
                return "tv: %s already on screen" % name        # "hi" twice in a row does not restart the video
            self.current, self.loop, self.pushed_at = name, action.get("loop", False), time.time()
        threading.Thread(target=self._run, args=("push", name), daemon=True).start()
        return "tv: %s%s on %s" % (name, " (loop)" if action.get("loop") else "", self.status)

    def _run(self, what, name):
        try:
            if what == "stop":
                self._soap("Stop", "<InstanceID>0</InstanceID>")
            else:
                self._push(name)
            self.log("    tv: %s %s" % (what, name or ""))
        except Exception as e:
            with self.lock:
                self.current = None
            if isinstance(e, (OSError, socket.timeout)) and not hasattr(e, "code"):   # unreachable, not an HTTP error
                self._lost(e)
            else:
                self.log("    tv %s failed: %s" % (what, e))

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
        self.srv.shutdown()
        self.srv.server_close()


def main():
    import argparse
    ap = argparse.ArgumentParser(description="Find TVs on the network, or cast one TV action the way Q does.")
    ap.add_argument("action", nargs="?", help="a file (path, or name inside --tv-media), optionally with 'loop' in quotes, or 'stop'")
    ap.add_argument("--scan", action="store_true", help="only list the TVs (DLNA renderers) on the network")
    ap.add_argument("--pair", action="store_true", help="pair this machine with the TV (--tv IP, or the last TV used; the TV on, approve "
                    "the prompt on its screen): afterwards Q wakes it from standby")
    ap.add_argument("--wake", action="store_true", help="only wake the TV (--tv IP, or the last TV used) and report")
    ap.add_argument("--no-wake", action="store_true", help="never try to wake a TV in standby")
    ap.add_argument("--tv", default="auto", help="auto (default), an IP, or part of the TV's name")
    ap.add_argument("--tv-media", default=None, help="folder with the media (default: the file's own folder, else ./tv_media)")
    ap.add_argument("--port", type=int, default=DEFAULT_PORT)
    a = ap.parse_args()
    if a.pair or a.wake:
        last = load_last() or {}
        ip = a.tv if is_ip(a.tv) else last.get("ip")
        if not ip:
            print("no TV known yet: give --tv IP, or run once with the TV on so it is remembered")
            return
        if a.pair:
            token = samsung_pair(ip)
            print("paired with %s; token saved in %s" % (ip, save_token(ip, token)) if token else
                  "pairing with %s failed: TV on? approve '%s' on its screen within a minute" % (ip, WAKE_NAME))
        else:
            ok = wake_tv(ip, last.get("mac", "") if last.get("ip") == ip else "", print)
            print("TV %s is %s" % (ip, "on" if ok else "not answering (off at the wall, not paired, or another network)"))
        return
    if a.scan or not a.action:
        t = time.time()
        devs = discover(print)
        print("%d renderer(s) in %.1f s:" % (len(devs), time.time() - t))
        for d in devs:
            print("  %-28s %-15s %s %s   %s" % (d["name"], d["ip"], d["maker"], d["model"], d["control"]))
        return
    act = parse_action(a.action)
    media = a.tv_media
    if act and act.get("file"):
        if os.path.dirname(act["file"]) and not media:
            media = os.path.dirname(os.path.abspath(act["file"]))
        act["file"] = os.path.basename(act["file"])
    media = media or os.path.join(os.path.dirname(os.path.abspath(__file__)), "tv_media")
    c = TvCaster(a.tv, media, port=a.port, cooldown=0, rescan=1e9, wake=not a.no_wake).start()
    if not c.found.wait(40):
        print("no TV found")
        return c.close()
    print(c.act(act))
    if act and act.get("file"):                  # keep serving until the TV has played it (or Ctrl-C)
        try:
            t0, began = time.time(), False
            while True:
                time.sleep(3)
                st = c.state()
                began = began or st in ("PLAYING", "TRANSITIONING", "PAUSED_PLAYBACK")
                if (began and st in ("STOPPED", "NO_MEDIA_PRESENT") and not act["loop"]) or (not began and time.time() - t0 > 30):
                    print("TV state %s; done" % st)
                    break
        except KeyboardInterrupt:
            pass
    else:
        time.sleep(2)
    c.close()


if __name__ == "__main__":
    main()
