#!/usr/bin/env python3
"""Live Arabic speech-to-text with the browser as microphone and display (Whisper large-v3 + Egyptian adapter).

  python3 asr/live_arabic_web.py              # then open http://127.0.0.1:8765 in Edge or Chrome and press Start
  python3 asr/live_arabic_web.py --no-adapter --language auto --log out.txt --port 8765
  python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md   # talk to Q in Egyptian; replies as text
  python3 asr/live_arabic_web.py --model munsit --brain Q_Brain_Brief_Yanshee_ar.md   # same, cloud recogniser
  python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan    # spoken replies (local Egyptian voice)
  python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak munsit:Fares       # spoken replies (cloud voice)
  python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan --robot 192.168.89.99   # the robot's microphone and speakers (see robot_audio.py)
  # with --brain the TV layer is on: rows with a TV column (e.g. the greeting -> tv_media/welcome.mp4) play on a TV while Q speaks.
  # With --robot the ROBOT drives the TV (--tv-via robot, the default then): q_tv.py and tv_media/ are copied to the Pi once, each
  # TV action is a command on it, the robot wakes the TV from standby with its own pairing at the first video (15-25 s on the
  # office set) and switches it off after --tv-off-after s idle (default 90) and at exit. Without --robot (or --tv-via laptop) this
  # PC finds the TV on the network at start (--tv off / IP / name) and serves the files itself. No TV: a warning, all else runs (q_tv.py)
  # with --robot the gesture layer is on too (--gesture off to disable): the robot waves at a greeting, bows at a goodbye and turns
  # its head / lifts its hands while it talks, through its REST API; upper body only, never the legs (see q_gestures.py)
  # markers inside an answer: [[slide:alex/alex_p01.mp4]] casts a slide, ⏸ is a short silence (⏸⏸ a longer one), [[gesture:wave both]]
  # starts a gesture when the voice reaches that point; such an answer is run segment by segment (present()): each slide is
  # cast / gesture started, the text spoken with the pauses, the next segment follows when that audio has ended; "كفاية" /
  # "خلاص" / "stop" heard meanwhile ends it (Q says "تمام."), any other sentence is ignored. A plain answer is spoken in one go.
  # README, section "Presentations, pauses and gestures in an answer".

The web page captures the microphone with the browser's own audio stack (device picker, optional noise
suppression and gain control), streams 16 kHz PCM to this script, and shows the live transcript with proper
right-to-left Arabic rendering. Nothing leaves the laptop: the page and the model both run here.
Phrase detection is Silero VAD (see live_arabic.py, which this script shares its parts with).
"""
import argparse
import collections
import io
import json
import os
import queue
import signal
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

HERE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE_DIR)
from live_arabic import FIRM_CUT_S, FRAME, FRAME_MS, MAX_PHRASE_S, MIN_VOICED_MS, RATE, SOFT_CUT_S, SpeechDetector, Transcriber, is_hallucination  # noqa: E402
from denoise import Highpass, SpectralGate  # noqa: E402
from backends import make_backend  # noqa: E402
from tts_backends import make_tts, wav_bytes  # noqa: E402
import panic_key  # noqa: E402

HTML = r"""<!doctype html>
<html lang="ar"><head><meta charset="utf-8"><title>Live Arabic transcription</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
  :root { color-scheme: light dark; }
  body { font-family: "Segoe UI", system-ui, sans-serif; margin: 0; padding: 24px; max-width: 1100px; margin-inline: auto; }
  h1 { font-size: 20px; margin: 0 0 12px; }
  .bar { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; margin-bottom: 10px; }
  button { font-size: 16px; padding: 8px 18px; border-radius: 8px; border: 1px solid #8884; cursor: pointer; }
  #start { background: #1a7f37; color: white; } #stop { background: #b42318; color: white; } button:disabled { opacity: .5; cursor: default; }
  select, label { font-size: 15px; }
  #meter { height: 14px; width: 260px; background: #8883; border-radius: 7px; overflow: hidden; }
  #level { height: 100%; width: 0; background: #1a7f37; transition: width .1s; }
  #status { font-size: 14px; opacity: .8; min-height: 1.2em; }
  .ar { direction: rtl; text-align: right; font-family: "Noto Naskh Arabic", "Noto Sans Arabic", "Amiri", "Scheherazade New", "Segoe UI", sans-serif; }
  #partial { font-size: 30px; line-height: 1.7; min-height: 2.2em; opacity: .55; padding: 10px 14px; border: 1px dashed #8886; border-radius: 10px; margin: 14px 0; }
  .reply { font-size: 28px; line-height: 1.7; padding: 10px 16px 10px 14px; margin: 0 0 6px 40px; border-right: 4px solid #1a7f37; background: #1a7f3712; border-radius: 8px; }
  .reply .who { font-size: 13px; opacity: .6; direction: ltr; display: block; }
  .final { font-size: 30px; line-height: 1.7; padding: 8px 14px; border-bottom: 1px solid #8883; display: flex; gap: 16px; align-items: baseline; }
  .final .meta { direction: ltr; font-size: 12px; opacity: .55; font-family: monospace; white-space: nowrap; margin-left: auto; }
  .final.unclear { opacity: .5; }
  .final.ignored { opacity: .45; }
  #panic { background: #b42318; color: white; font-weight: bold; letter-spacing: .5px; padding: 8px 22px; }
  .panicline { direction: ltr; font-size: 15px; padding: 8px 14px; border-bottom: 1px solid #8883; color: #b42318; font-weight: bold; }
  #awards { border: 1px solid #8884; border-radius: 10px; padding: 10px 14px; margin: 10px 0; }           /* the awards ceremony (q_awards.py) */
  #awards .abar { display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }
  #awards .cur { font-size: 22px; margin-left: auto; }
  #astate { font-size: 14px; opacity: .8; }
  #alist { max-height: 170px; overflow: auto; font-size: 15px; columns: 2; margin-top: 8px; }
  #alist div { padding: 2px 6px; border-radius: 4px; cursor: pointer; } #alist .now { background: #1a7f3733; font-weight: bold; } #alist .tbd { opacity: .6; }
</style></head>
<body>
<h1>Live Arabic transcription · Whisper large-v3 <span id="model"></span></h1>
<div class="bar">
  <button id="start">Start</button><button id="stop" disabled>Stop</button>
  <select id="mic"><option value="">default microphone</option></select>
  <label><input type="checkbox" id="proc" checked> browser noise suppression + auto gain</label>
  <label id="voicebox" hidden><input type="checkbox" id="voice" checked> play Q's voice</label>
  <label id="volbox" hidden>robot volume <input type="range" id="vol" min="0" max="100" step="5" style="vertical-align: middle"> <span id="volv"></span></label>
  <div id="meter"><div id="level"></div></div>
  <span id="tv" hidden></span>
  <span id="gest" hidden></span>
  <span id="pres" hidden></span>
  <button id="clear" style="margin-left:auto">Clear</button>
  <button id="panic" title="Q stops talking now (Esc on this page does the same)">STOP</button>
</div>
<div id="status">Press Start, then allow the microphone if asked. Best results with a headset or a microphone close to your mouth; grey lines with ؟ are low-confidence guesses.</div>
<div id="awards" hidden>
  <div class="abar"><b>Awards</b> <span id="astate"></span>
    <button id="aprev" title="the previous recipient (← anywhere on the laptop)">◀ Prev</button><button id="anext" title="the next recipient, or start when armed (→ anywhere on the laptop)">Next ▶</button>
    <button id="astop" title="stop the current call (Esc; twice within 3 s leaves the ceremony)">Stop</button><button id="aend" title="leave the ceremony: the outro clip">End</button>
    <span id="acur" class="ar cur"></span></div>
  <div id="alist" class="ar"></div>
</div>
<div id="partial" class="ar"></div>
<div id="finals"></div>
<script>
const $ = id => document.getElementById(id);
let ctx, stream, node, running = false, es;
let aq = [], playing = false, speaking = false, cur = null, panicUntil = 0;   // Q's voice: play chunks in order, mute the mic meanwhile
function playNext() {
  if (playing || !aq.length) return;
  playing = true; speaking = true;
  const a = cur = new Audio(aq.shift());
  const done = () => { if (cur === a) cur = null; playing = false; if (aq.length) playNext(); else setTimeout(() => { if (!playing) speaking = false; }, 400); };
  a.onended = done; a.onerror = done;
  a.play().catch(done);
}
function cutVoice(ms) {                                  // the panic key: the chunk sounding now stops, the queued ones go, the mic stays muted for the cooldown
  aq = []; panicUntil = Date.now() + ms;
  if (cur) { try { cur.onended = cur.onerror = null; cur.pause(); } catch (e) {} cur = null; }
  playing = false; speaking = true;
  setTimeout(() => { if (!playing) speaking = false; }, ms);
}
function panic(source) {                                 // the STOP button or Esc on this page: cut here at once, then tell the script (it tells every page)
  cutVoice(2000);
  fetch('/stop', { method: 'POST', body: JSON.stringify({ source: source }) }).catch(() => {});
}
document.addEventListener('keydown', e => { if (e.key === 'Escape' && !e.repeat) { e.preventDefault(); panic('Esc on the page'); } });
let alist = null, astate = 'off';                        // the awards ceremony's box (q_awards.py): → / ← are caught on the whole laptop by the script, not here (no double "next")
function awardsCmd(cmd, n) { fetch('/awards', { method: 'POST', body: JSON.stringify({ cmd: cmd, n: n }) }).catch(() => {}); }
function showAwards(ev) {
  $('awards').hidden = false; astate = ev.state;
  $('anext').textContent = (ev.state === 'off' || ev.state === 'done') ? 'Start ▶' : ev.state === 'armed' ? 'Start ▶ (→)' : 'Next ▶';
  $('astate').textContent = ev.state === 'armed' ? 'Awards armed: say يا كيو التالي or press →' : ev.state + (ev.pending ? ' · ' + (typeof ev.pending === 'string' ? ev.pending : 'goto') + ' queued' : '');
  $('acur').textContent = ev.index ? ev.index + ' / ' + ev.total + ' · ' + ev.award + ' · ' + (ev.name || 'TBD') : '';
  if (!alist) { alist = []; fetch('/awards').then(r => r.json()).then(d => { alist = d.recipients || []; renderAwards(ev.index); }).catch(() => { alist = null; }); } else renderAwards(ev.index);
}
function renderAwards(index) {
  $('alist').innerHTML = '';
  (alist || []).forEach(r => { const d = document.createElement('div'); d.className = (r.order === index ? 'now' : '') + (r.tbd ? ' tbd' : ''); d.textContent = r.order + ' · ' + r.award + ' · ' + (r.name || 'TBD'); d.onclick = () => awardsCmd('goto', r.order); $('alist').appendChild(d); });
  const now = $('alist').querySelector('.now'); if (now) now.scrollIntoView({ block: 'nearest' });
}
function setStatus(t) { $('status').textContent = t; }
function showVolume(v) { $('vol').value = v; $('volv').textContent = v; }
async function listMics() {
  try {
    const devs = await navigator.mediaDevices.enumerateDevices();
    const sel = $('mic'); const cur = sel.value; sel.innerHTML = '<option value="">default microphone</option>';
    devs.filter(d => d.kind === 'audioinput' && d.deviceId !== 'default').forEach(d => { const o = document.createElement('option'); o.value = d.deviceId; o.textContent = d.label || ('microphone ' + d.deviceId.slice(0, 6)); sel.appendChild(o); });
    sel.value = cur;
  } catch (e) {}
}
function connectEvents() {
  es = new EventSource('/events');
  es.onmessage = m => {
    const ev = JSON.parse(m.data);
    if (ev.type === 'level') { $('level').style.width = Math.min(100, ev.level / Math.max(ev.thr, 1) * 35) + '%'; $('level').style.background = ev.level > ev.thr ? '#1a7f37' : '#888'; }
    else if (ev.type === 'partial') { $('partial').textContent = ev.text; }
    else if (ev.type === 'final') {
      $('partial').textContent = '';
      const d = document.createElement('div'); d.className = 'final ar' + (ev.unclear ? ' unclear' : '') + (ev.ignored ? ' ignored' : '');
      d.innerHTML = '<span class="text"></span><span class="meta"></span>';
      d.querySelector('.text').textContent = (ev.unclear ? '؟ ' : '') + ev.text;
      d.querySelector('.meta').textContent = ev.time + ' · ' + ev.audio_s.toFixed(1) + 's audio · ' + ev.proc_s.toFixed(2) + 's · conf ' + (ev.conf === undefined ? '-' : ev.conf.toFixed(2)) + (ev.unclear ? ' (unclear)' : '') + (ev.ignored ? '  ·  ' + (ev.why || 'not for Q') : '');
      $('finals').prepend(d);
    }
    else if (ev.type === 'reply') {
      const d = document.createElement('div'); d.className = 'reply ar';
      d.innerHTML = '<span class="who"></span><span class="text"></span>';
      d.querySelector('.who').textContent = 'Q  ·  ' + (ev.title || ''); d.querySelector('.text').textContent = ev.text; d.dataset.id = ev.id;
      const first = $('finals').firstChild; if (first) first.insertAdjacentElement('afterend', d); else $('finals').prepend(d);
    }
    else if (ev.type === 'audio') {
      if (ev.url && $('voice').checked && Date.now() >= panicUntil) { aq.push(ev.url); playNext(); }
      const who = document.querySelector('.reply[data-id="' + ev.id + '"] .who');
      if (who && !who.textContent.includes('🔊')) who.textContent += '   🔊 ' + ev.gen_s.toFixed(1) + 's';
    }
    else if (ev.type === 'status') {
      setStatus(ev.text); if (ev.model) $('model').textContent = ev.model; if (ev.voice && !ev.robot) $('voicebox').hidden = false;
      if (ev.robot) {                                      // the robot is the microphone and the speakers: nothing to press here
        ['start', 'stop', 'mic'].forEach(id => $(id).hidden = true); $('proc').parentElement.hidden = true; $('voicebox').hidden = true;
        setStatus('microphone and speakers: the Yanshee at ' + ev.robot + '  ·  this page only shows what it hears and says');
        if (ev.volume !== undefined && ev.volume !== null) { $('volbox').hidden = false; showVolume(ev.volume); }
      }
      if (ev.gestures) { $('gest').hidden = false; $('gest').textContent = '🤖 ' + ev.gestures; }
    }
    else if (ev.type === 'gesture') { $('gest').hidden = false; $('gest').textContent = '🤖 ' + ev.text; }
    else if (ev.type === 'presentation') {                 // a presentation reply: slide n of N, and its text as it is spoken
      $('pres').hidden = false;
      $('pres').textContent = '📽 ' + (ev.state === 'playing' ? 'slide ' + ev.n + '/' + ev.total + (ev.slide ? ' · ' + ev.slide : '') : ev.state + ' (' + ev.n + '/' + ev.total + ')');
      const t = document.querySelector('.reply[data-id="' + ev.id + '"] .text');
      if (t && ev.state === 'playing' && ev.text) t.textContent += (t.textContent ? ' ' : '') + ev.text;
    }
    else if (ev.type === 'awards') showAwards(ev);        // the ceremony's state: off | armed | running | done, the current recipient
    else if (ev.type === 'tvstate') { $('tv').hidden = false; $('tv').textContent = (ev.connected ? '📺 TV: ' : '⚠️ ') + ev.text; $('tv').style.color = ev.connected ? '' : '#b42318'; }
    else if (ev.type === 'tv') { $('tv').hidden = false; $('tv').title = ev.text; }
    else if (ev.type === 'volume') { showVolume(ev.value); if (ev.error) setStatus('robot volume: ' + ev.error); }
    else if (ev.type === 'panic') {                        // the panic key (anywhere, or this/another page's STOP): cut the voice here, show the line
      cutVoice(Math.round((ev.cooldown || 2) * 1000)); $('partial').textContent = ''; $('pres').hidden = true;
      const d = document.createElement('div'); d.className = 'panicline'; d.textContent = '⛔ ' + ev.text + (ev.time ? '  ·  ' + ev.time : '');
      $('finals').prepend(d); setStatus(ev.text + '  ·  listening again in ' + (ev.cooldown || 2) + ' s');
    }
  };
  es.onerror = () => setStatus('lost connection to the Python script (is it still running?)');
}
async function start() {
  const proc = $('proc').checked, dev = $('mic').value;
  const audio = { echoCancellation: proc, noiseSuppression: proc, autoGainControl: proc, voiceIsolation: proc, channelCount: 1 };
  if (dev) audio.deviceId = { exact: dev };
  try { stream = await navigator.mediaDevices.getUserMedia({ audio }); }
  catch (e) { setStatus('microphone error: ' + e.name + ' ' + e.message); return; }
  await listMics();
  ctx = new AudioContext({ sampleRate: 16000 });
  const src = ctx.createMediaStreamSource(stream);
  node = ctx.createScriptProcessor(4096, 1, 1);          // 256 ms blocks at 16 kHz
  const mute = ctx.createGain(); mute.gain.value = 0;
  src.connect(node); node.connect(mute); mute.connect(ctx.destination);
  const label = stream.getAudioTracks()[0].label;
  await fetch('/control', { method: 'POST', body: JSON.stringify({ cmd: 'start', device: label, rate: ctx.sampleRate }) });
  node.onaudioprocess = e => {
    if (!running || speaking) return;                 // drop the mic while Q's reply plays (no self-listening)
    const f = e.inputBuffer.getChannelData(0), pcm = new Int16Array(f.length);
    for (let i = 0; i < f.length; i++) { const v = Math.max(-1, Math.min(1, f[i])); pcm[i] = v < 0 ? v * 32768 : v * 32767; }
    fetch('/audio', { method: 'POST', body: pcm.buffer, headers: { 'Content-Type': 'application/octet-stream' } }).catch(() => {});
  };
  running = true; $('start').disabled = true; $('stop').disabled = false;
  setStatus('listening on: ' + label + (proc ? '  (browser processing on)' : '  (raw)') + '  · context rate ' + ctx.sampleRate + ' Hz');
}
async function stop() {
  running = false; $('start').disabled = false; $('stop').disabled = true;
  try { node && node.disconnect(); stream && stream.getTracks().forEach(t => t.stop()); ctx && await ctx.close(); } catch (e) {}
  await fetch('/control', { method: 'POST', body: JSON.stringify({ cmd: 'stop' }) });
  setStatus('stopped');
}
$('start').onclick = start; $('stop').onclick = stop; $('clear').onclick = () => { $('finals').innerHTML = ''; $('partial').textContent = ''; };
$('panic').onclick = () => panic('STOP button');
$('aprev').onclick = () => awardsCmd('prev'); $('anext').onclick = () => awardsCmd(astate === 'off' || astate === 'done' ? 'start' : 'next'); $('astop').onclick = () => panic('awards Stop button'); $('aend').onclick = () => awardsCmd('end');
$('vol').oninput = () => { $('volv').textContent = $('vol').value; };          // live number while dragging
$('vol').onchange = () => fetch('/control', { method: 'POST', body: JSON.stringify({ cmd: 'volume', value: +$('vol').value }) });   // on release: set it on the robot
connectEvents(); listMics();
</script></body></html>
"""


class Hub:
    """Audio frames in (from the browser), events out (to every open page)."""
    def __init__(self):
        self.audio = queue.Queue()
        self.clients, self.history, self.lock = [], [], threading.Lock()
        self.model_label, self.voice_label, self.robot_label = "", "", ""
        self.robot, self.volume = None, None
        self.tts_q, self.sounds, self.n_reply, self.n_sound = queue.Queue(), collections.OrderedDict(), 0, 0
        self.presentation = None          # the presentation item running (or queued) now, see say_reply() / present()
        self.speaking_until, self.spoke_at = 0.0, 0.0   # busy gate: when the audio sent will have sounded (time.monotonic), the last send (time.time)
        self.answered, self.fallback_at = {}, None       # repeat guard: row title -> when it was last answered (time.monotonic); the fallback's

    def add_sound(self, data):
        with self.lock:
            self.n_sound += 1
            self.sounds[self.n_sound] = data
            while len(self.sounds) > 30:
                self.sounds.popitem(last=False)
            return self.n_sound

    def publish(self, ev):
        if ev["type"] == "final":
            self.history = (self.history + [ev])[-200:]
        elif ev["type"] == "audio":       # the busy gate's clock (voice_ends): the chunks sound back to back from the moment they are sent
            self.spoke_at = time.time()
            self.speaking_until = max(self.speaking_until, time.monotonic()) + float(ev.get("audio_s") or 0.0)
        line = "data: " + json.dumps(ev, ensure_ascii=False) + "\n\n"
        with self.lock:
            for q in list(self.clients):
                q.put(line)

    def subscribe(self):
        q = queue.Queue()
        with self.lock:
            self.clients.append(q)
        return q

    def unsubscribe(self, q):
        with self.lock:
            if q in self.clients:
                self.clients.remove(q)


def make_handler(hub):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            if self.path.startswith("/events"):
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache")
                self.end_headers()
                q = hub.subscribe()
                try:
                    self.wfile.write(("data: " + json.dumps({"type": "status", "text": "connected", "model": hub.model_label, "voice": hub.voice_label, "robot": hub.robot_label, "volume": hub.volume, "gestures": getattr(hub, "gesture_label", "")}, ensure_ascii=False) + "\n\n").encode("utf-8"))
                    if getattr(hub, "tv_state", None):
                        self.wfile.write(("data: " + json.dumps(dict(type="tvstate", **hub.tv_state), ensure_ascii=False) + "\n\n").encode("utf-8"))
                    for text in list(getattr(hub, "warnings", [])):          # startup warnings (no panic key, ...): the operator must see them on a page opened later too
                        self.wfile.write(("data: " + json.dumps({"type": "status", "text": text}, ensure_ascii=False) + "\n\n").encode("utf-8"))
                    if getattr(hub, "awards", None) is not None:          # the awards ceremony's state (q_awards.py)
                        self.wfile.write(("data: " + json.dumps(hub.awards.snapshot(), ensure_ascii=False) + "\n\n").encode("utf-8"))
                    for ev in hub.history:
                        self.wfile.write(("data: " + json.dumps(ev, ensure_ascii=False) + "\n\n").encode("utf-8"))
                    self.wfile.flush()
                    while True:
                        try:
                            line = q.get(timeout=15)
                        except queue.Empty:
                            line = ": keepalive\n\n"
                        self.wfile.write(line.encode("utf-8"))
                        self.wfile.flush()
                except (BrokenPipeError, ConnectionResetError):
                    pass
                finally:
                    hub.unsubscribe(q)
                return
            if self.path.startswith("/awards"):          # the awards ceremony (q_awards.py): its state and the recipients, for the page's box
                awards = getattr(hub, "awards", None)
                body = json.dumps(dict(awards.snapshot(), recipients=awards.listing()) if awards is not None else {"state": "off", "recipients": []}, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            if self.path.startswith("/reply_audio/"):
                try:
                    data = hub.sounds[int(self.path.split("/")[-1].split(".")[0])]
                except (ValueError, KeyError):
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            body = HTML.encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_POST(self):
            n = int(self.headers.get("Content-Length") or 0)
            data = self.rfile.read(n)
            if self.path == "/audio":
                if n >= 2:
                    hub.audio.put(np.frombuffer(data[: n - (n % 2)], dtype=np.int16))
            elif self.path == "/control":
                try:
                    msg = json.loads(data.decode("utf-8"))
                except ValueError:
                    msg = {}
                if msg.get("cmd") == "volume":
                    if hub.robot is not None:
                        threading.Thread(target=set_robot_volume, args=(hub, msg.get("value")), daemon=True).start()
                else:
                    hub.audio.put(msg)
            elif self.path == "/stop":                   # the page's STOP button / Esc on the page (and curl): the panic stop, see panic_stop()
                try:
                    source = str(json.loads(data.decode("utf-8")).get("source") or "page")[:40]
                except (ValueError, AttributeError):
                    source = "page"
                on_panic = getattr(hub, "on_panic", None) or (lambda source: panic_stop(hub, source=source))
                body = json.dumps({"stopped": bool(on_panic(source=source))}).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            elif self.path == "/awards":                 # the page's Prev / Next / End buttons (and curl): the ceremony's commands, q_awards.Ceremony.command
                awards = getattr(hub, "awards", None)
                try:
                    msg = json.loads(data.decode("utf-8"))
                except ValueError:
                    msg = {}
                res = awards.command(str(msg.get("cmd") or "")[:16], msg.get("n"), source="page") if awards is not None else {"ok": False, "state": "off"}
                body = json.dumps(res, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            self.send_response(204)
            self.end_headers()
    return Handler


def frames(hub):
    """Re-chunk whatever the browser sends into fixed frames; pass control messages through."""
    rest = np.zeros(0, dtype=np.int16)
    while True:
        item = hub.audio.get()
        if isinstance(item, dict):
            yield item
            continue
        rest = np.concatenate([rest, item]) if len(rest) else item
        while len(rest) >= FRAME:
            yield rest[:FRAME]
            rest = rest[FRAME:]


def save_wav(path, audio_int16):
    import wave
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes(np.ascontiguousarray(audio_int16).tobytes())


def load_q_brain(path, internal=False):
    """The keyword brain from q_yanshee.py (project root), with its Arabic-aware normalisation and wake word."""
    import re
    root = os.path.dirname(HERE_DIR)
    sys.path.insert(0, root)
    import q_yanshee
    rules, fallback = q_yanshee.load_brain(path, internal=internal)
    lang = "ar" if re.search("[\u0600-\u06ff]", fallback) else "en"
    return {"rules": rules, "fallback": fallback, "best_answer": q_yanshee.best_answer, "n": len(rules),
            "wake_split": q_yanshee.wake_split, "tv_cell": q_yanshee.tv_cell, "addressed_enough": q_yanshee.addressed_enough, "wake_reply": q_yanshee.WAKE_REPLY[lang], "wake_title": "Wake · يا كيو" if lang == "ar" else "Wake · Hey Q",
            "gesture_cell": getattr(q_yanshee, "gesture_cell", lambda title, rules: ""),
            # markers inside an answer: slides, pauses, gestures (q_yanshee.split_segments and friends)
            "has_markers": q_yanshee.has_markers, "split_segments": q_yanshee.split_segments,
            "is_presentation": q_yanshee.is_presentation, "split_presentation": q_yanshee.split_presentation,
            "strip_markers": q_yanshee.strip_markers, "is_stop_phrase": q_yanshee.is_stop_phrase, "stop_ack": q_yanshee.STOP_ACK[lang],
            # the gates in front of the brain (on_sentence): the row scores, the content words of a sentence, the trigger word
            "explain": q_yanshee.explain, "content_words": q_yanshee.content_words, "has_trigger": q_yanshee.has_trigger}


def set_robot_volume(hub, value):
    """The page's slider: set the robot's speaker volume (its REST API; the robot plays a short tip sound) and tell every page."""
    try:
        hub.volume = hub.robot.set_volume(max(0, min(100, int(value))))
        print("    robot volume: %s" % hub.volume, flush=True)
        hub.publish({"type": "volume", "value": hub.volume})
    except Exception as e:
        print("    robot volume failed: %s" % e, flush=True)
        hub.publish({"type": "volume", "value": hub.volume, "error": str(e)})


FALLBACK_NOTE_S = 10.0   # "robot speaker failed -> laptop" is printed at most once per this many seconds (a reply has many chunks)


def play_chunk(hub, robot, rid, sr, pcm, t0, ends):
    """One synthesised chunk to the robot's speakers or to the page; returns when its audio will have ended. When the
    robot's speaker fails (its player died, the link is down, a cut is under way) the chunk goes to the page instead, so
    the browser plays it and the show goes on; one line "robot speaker failed -> laptop" is printed and shown on the page."""
    ev = {"type": "audio", "id": rid, "audio_s": round(len(pcm) / sr, 2), "gen_s": round(time.time() - t0, 2)}
    if robot is not None:
        try:
            ends = robot.play(sr, pcm) + len(pcm) / sr    # when this chunk has sounded on the robot
            ev["where"] = "robot"
        except Exception as e:
            robot = None
            ev["where"] = "laptop (robot speaker failed)"
            if time.time() - getattr(hub, "fallback_note_at", 0.0) >= FALLBACK_NOTE_S:
                hub.fallback_note_at = time.time()
                line = "robot speaker failed -> laptop: %s" % e
                print("    " + line, flush=True)
                hub.publish({"type": "status", "text": line})
    if robot is None:
        ev["url"] = "/reply_audio/%d.wav" % hub.add_sound(wav_bytes(sr, pcm))
        ends = max(ends, time.time()) + len(pcm) / sr      # the page plays the chunks back to back
    hub.publish(ev)
    return ends


def speaker(hub, tts, log, robot=None):
    """Voice thread: synthesise each reply (sentence by sentence when the engine can) and send the chunks to the page, or
    to the robot's speakers (robot = RobotAudio), which also gates the robot's microphone while it talks. A presentation
    item (a dict from say_reply()) is run by present(): slide by slide, with its pauses."""
    gestures = getattr(hub, "gestures", None)
    while True:
        item = hub.tts_q.get()
        if isinstance(item, dict):
            present(hub, tts, log, robot, item)
            continue
        rid, text = item
        t, n, secs, first, ends = time.time(), 0, 0.0, None, time.time()
        try:
            for sr, pcm in tts.synth(text):
                n += 1
                secs += len(pcm) / sr
                first = first or (time.time() - t)
                ends = play_chunk(hub, robot, rid, sr, pcm, t, ends)
            line = "voice: %.1f s of audio in %.2f s, %d chunk(s), first chunk after %.2f s%s" % (secs, time.time() - t, n, first or 0, ", on the robot" if robot is not None else "")
            print("    " + line, flush=True)
            if log:
                log.write("    %s\n" % line)
                log.flush()
            if gestures is not None:                     # the gesture ends with the voice (this reply's gesture only)
                gestures.stop_later(ends - time.time())
        except Exception as e:
            print("    voice failed: %s" % e, flush=True)
            hub.publish({"type": "status", "text": "voice failed: %s" % e})
            if gestures is not None:
                gestures.stop()


PAUSE_S = 0.8            # a ⏸ inside an answer: silence inside the voice, ⏸⏸ twice that (q_yanshee.PAUSE_S)
SLIDE_GAP_S = 0.5        # between the end of a segment's voice and the cast of the next slide (no gap before a gesture)
READ_S_PER_WORD = 0.4    # without a voice (--brain alone) a segment lasts this long per word, so the slides still turn


class _Stopped(Exception):
    pass


def wait_until(t, stop):
    """Sleep until time t (nothing when it has passed) unless the stop event is set meanwhile: then raise _Stopped."""
    while True:
        left = t - time.time()
        if left <= 0:
            if stop.is_set():
                raise _Stopped()
            return
        if stop.wait(min(left, 0.2)):
            raise _Stopped()


SOUNDS_DIR = os.path.join(os.path.dirname(HERE_DIR), "sounds")   # [[sound:NAME]] -> sounds/NAME.wav (16-bit mono or stereo)
_sounds = {}


def load_sound(name):
    """sounds/NAME.wav -> (sr, int16 mono pcm), cached; None when there is no such file (a bad name never leaves the folder)."""
    key = os.path.basename((name or "").strip()).lower()
    if not key:
        return None
    if key not in _sounds:
        path = os.path.join(SOUNDS_DIR, key + ("" if key.endswith(".wav") else ".wav"))
        try:
            from tts_backends import read_wav
            _sounds[key] = read_wav(path)
        except Exception:
            _sounds[key] = None
    return _sounds[key]


def sound_chunks(hub, name, log):
    """The chunks to play for a [[sound:NAME]] marker: [(sr, pcm)] (one clip, logged and shown on the page as a "sound"
    event) or [] when sounds/NAME.wav is missing: the marker is noted and ignored, the voice goes on."""
    clip = load_sound(name)
    if clip is None:
        line = "sound marker [[sound:%s]]: no %s; ignored" % (name, os.path.join("sounds", os.path.basename(name) + ".wav"))
    else:
        line = "sound: %s (%.1f s)" % (name, len(clip[1]) / float(clip[0]))
    print("    " + line, flush=True)
    hub.publish({"type": "sound", "text": line})
    if log:
        log.write("    %s\n" % line)
        log.flush()
    return [clip] if clip is not None else []


def start_marker_gesture(hub, item, i, log):
    """Segment i (1-based) of item carries a [[gesture:CELL]]: start it now, on top of the row's plan (q_gestures.plan; the
    text still to be said paces a "talk"/"look"). The allow-list is honoured here as well as in the layer: a name that is
    not an upper-body motion is logged and ignored, the gesture running now goes on. Never raises into the voice."""
    gestures = getattr(hub, "gestures", None)
    cell = item["segments"][i - 1][1]
    if cell is None or gestures is None:
        return
    try:
        import q_gestures
        import q_yanshee
        chosen = q_gestures.parse_cell(cell)
        if chosen is None or chosen.get("refused"):
            note = "gesture marker [[gesture:%s]] %s; ignored" % (cell, "is empty" if chosen is None else "refused: not an upper-body motion")
        else:
            rest = " ".join(q_yanshee.strip_markers(t) for _, _, t in item["segments"][i - 1:])
            note = gestures.act(item["title"], rest, item.get("cell", ""), marker=cell)
    except Exception as e:                                           # the voice must not stop for a gesture
        note = "gesture marker [[gesture:%s]] failed: %s" % (cell, e)
    if note:
        print("    " + note, flush=True)
        hub.publish({"type": "gesture", "text": note, "id": item["id"], "n": i})
        if log:
            log.write("    %s\n" % note)
            log.flush()


def present(hub, tts, log, robot, item):
    """An answer with markers (item from say_reply(): id, title, cell, segments [(slide, gesture, text)], slides (how many),
    stop event). For each segment: cast its slide if it has one (hub.tv.act, not waiting for the TV: in robot mode a cast
    takes a few seconds and the voice starts meanwhile; SLIDE_GAP_S after the previous voice), start its gesture if it has
    one (when the previous segment's voice has ended, so the robot moves at the words the author put the marker before;
    the voice is never held back for it), speak its text with PAUSE_S of silence per ⏸, wait for that audio to end, next
    segment. With slides the page gets a "presentation" event per segment (slide n of N, the segment's text); without
    them the reply's text was published whole by say_reply(). The stop event (a stop phrase heard by the worker) ends it
    between chunks; the TV keeps the last slide. The row's gesture plan runs across the segments (marker gestures replace
    it as they come) and is lowered when the voice ends. Without a voice (tts None) a segment lasts READ_S_PER_WORD per word."""
    import q_yanshee
    rid, segments, stop = item["id"], item["segments"], item["stop"]
    gestures = getattr(hub, "gestures", None)
    with_slides = bool(item.get("slides", any(s for s, _, _ in segments)))
    total, t0, ends, n_chunks, secs, stopped = len(segments), time.time(), time.time(), 0, 0.0, False
    try:
        for i, (slide, gesture, text) in enumerate(segments, 1):
            if i > 1 and slide:
                wait_until(ends + SLIDE_GAP_S, stop)          # the previous segment's voice has ended, and a breath
            elif stop.is_set():
                raise _Stopped()
            item["n"] = i
            plain = q_yanshee.strip_markers(text)
            note = None
            if slide and getattr(hub, "tv", None) is not None:
                from q_tv import parse_action
                note = hub.tv.act(parse_action(slide))
            if with_slides:
                hub.publish({"type": "presentation", "id": rid, "n": i, "total": total, "slide": slide, "text": plain, "state": "playing", "tv": note})
                print("    slide %d/%d%s: %s%s" % (i, total, " " + slide if slide else "", plain, "   (%s)" % note if note else ""), flush=True)
                if log:
                    log.write("    slide %d/%d%s: %s\n" % (i, total, " " + slide if slide else "", plain))
                    log.flush()
            fired = gesture is None                              # the gesture starts when the voice reaches this segment
            for pauses, part in q_yanshee.pause_pieces(text):
                not_before = ends + PAUSE_S * pauses if pauses else 0.0   # ⏸ before this piece: silence first
                for kind, piece in q_yanshee.sound_pieces(part):     # the words, and [[sound:NAME]] clips between them
                    if kind == "sound" and tts is not None:
                        chunks = sound_chunks(hub, piece, log)       # [] when the file is missing (noted, the voice goes on)
                    elif kind == "sound":
                        continue                                     # no voice: no sounds either (the slides still turn)
                    elif tts is None:
                        if not fired:
                            wait_until(ends, stop)
                            start_marker_gesture(hub, item, i, log)
                            fired = True
                        wait_until(not_before, stop)
                        ends = max(time.time(), not_before) + READ_S_PER_WORD * len(piece.split())
                        not_before = 0.0
                        continue
                    else:
                        chunks = tts.synth(piece)                    # synthesised while the previous voice still sounds
                    for sr, pcm in chunks:
                        if not fired:
                            wait_until(ends, stop)                   # ... then the gesture, at the end of the previous voice
                            start_marker_gesture(hub, item, i, log)
                            fired = True
                        wait_until(not_before, stop)
                        not_before = 0.0
                        n_chunks += 1
                        secs += len(pcm) / sr
                        ends = play_chunk(hub, robot, rid, sr, pcm, t0, ends)
            if not fired:                                        # a gesture with nothing said after it: at the end of the voice
                wait_until(ends, stop)
                start_marker_gesture(hub, item, i, log)
        wait_until(ends, stop)                                   # the last segment's voice has ended
        if with_slides:
            line = "presentation: %d slide(s), %.1f s of audio in %d chunk(s), %.1f s in all%s" % (total, secs, n_chunks, time.time() - t0, ", on the robot" if robot is not None else "")
            hub.publish({"type": "presentation", "id": rid, "n": total, "total": total, "slide": None, "text": "", "state": "done"})
        else:
            line = "voice: %d segment(s), %.1f s of audio in %d chunk(s), %.1f s in all%s" % (total, secs, n_chunks, time.time() - t0, ", on the robot" if robot is not None else "")
    except _Stopped:
        stopped = True
        line = "%s stopped at segment %d/%d after %.1f s" % ("presentation" if with_slides else "answer", item.get("n", 0), total, time.time() - t0)
    except Exception as e:
        stopped = True
        line = "%s failed: %s" % ("presentation" if with_slides else "voice", e)
        hub.publish({"type": "status", "text": line})
    finally:
        if hub.presentation is item:
            hub.presentation = None
    print("    " + line, flush=True)
    if log:
        log.write("    %s\n" % line)
        log.flush()
    if gestures is not None:                                     # the gesture ends with the voice
        if stopped:
            gestures.stop()
        else:
            gestures.stop_later(max(0.0, ends - time.time()))


def stop_presentation(hub, brain, pres, tts, log, tv=True):
    """A stop phrase was heard while an answer with markers runs: end it (between chunks; audio already sent still
    sounds), lower the gesture, stop the clip on the TV (the caster's own stop action, as panic_stop does; tv=False when
    the caller stops it itself), tell the page, and acknowledge briefly (brain["stop_ack"], e.g. "تمام.")."""
    pres["stop"].set()
    if getattr(hub, "gestures", None) is not None:
        hub.gestures.stop()
    if tv and getattr(hub, "tv", None) is not None:
        try:                                                     # the finale's 75 s clip with music must not play on after "كفاية"
            note = hub.tv.act({"stop": True})
            if note:
                hub.publish({"type": "tv", "text": note})
        except Exception as e:
            print("    stop: tv stop failed: %s" % e, flush=True)
    if pres.get("slides"):
        hub.publish({"type": "presentation", "id": pres["id"], "n": pres.get("n", 0), "total": len(pres["segments"]), "slide": None, "text": "", "state": "stopped"})
    print("    %s stopped by voice (segment %d of %d)" % ("presentation" if pres.get("slides") else "answer", pres.get("n", 0), len(pres["segments"])), flush=True)
    hub.n_reply += 1
    hub.publish({"type": "reply", "id": hub.n_reply, "title": "Stop", "text": brain["stop_ack"]})
    if tts is not None:
        hub.tts_q.put((hub.n_reply, brain["stop_ack"]))
    if log:
        log.write("    (presentation stopped by voice)\n    Q: %s\n" % brain["stop_ack"])
        log.flush()


def panic_stop(hub, brain=None, log=None, source="panic key", cooldown=panic_key.COOLDOWN_S):
    """The panic key (--panic-key, Esc anywhere; the page's STOP button / Esc on the page; POST /stop): Q stops now.
    The replies waiting in the voice queue are dropped; the voice being synthesised ends at its next chunk (panic_key.
    InterruptibleTTS sees hub.panic_gen change); a running presentation or marked answer is ended through
    stop_presentation() (no spoken acknowledgement; no new slide comes) and the clip playing on the TV is stopped with the
    caster's own stop action (hub.tv.act({"stop": True}): the TV stays on, showing its own idle screen); the gesture is lowered
    (arms down, head centred); the robot's player is killed and restarted so the chunk sounding there stops (RobotAudio.cut,
    in a thread: about a second over ssh) and its microphone stays muted; the page pauses its audio and shows the line (the
    "panic" event). For `cooldown` s (hub.panic_until) the worker ignores what it hears (panic_key.ignore_after_panic), then
    Q listens again. A second call within panic_key.DEBOUNCE_S is a no-op (returns False)."""
    now = time.time()
    if now - getattr(hub, "panic_at", 0.0) < panic_key.DEBOUNCE_S:
        return False
    hub.panic_at, hub.panic_until, hub.panic_gen = now, now + cooldown, getattr(hub, "panic_gen", 0) + 1
    dropped = 0
    while True:                                                  # the queue: replies and presentations not started yet
        try:
            hub.tts_q.get_nowait()
            dropped += 1
        except queue.Empty:
            break
    pres = getattr(hub, "presentation", None)
    if pres is not None and not pres["stop"].is_set():
        if brain is not None:
            stop_presentation(hub, brain, pres, None, log, tv=False)   # tts None: the ack is written on the page, not said; the TV is stopped below
        else:
            pres["stop"].set()
    hub.speaking_until = 0.0                                     # the busy gate's clock: Q is silent now (Hub.publish would otherwise add the next reply to the stale end)
    cut_title = pres.get("title") if pres is not None else getattr(hub, "last_reply", (None, None))[1]
    if cut_title is not None and hasattr(hub, "answered"):       # the reply cut short may be asked again at once (the repeat guard forgets it)
        hub.answered.pop(cut_title, None)
    try:                                                         # arms down, head centred (never in the way of the cut below)
        if getattr(hub, "gestures", None) is not None:
            hub.gestures.stop()
    except Exception as e:
        print("    panic: gestures.stop failed: %s" % e, flush=True)
    robot = getattr(hub, "robot", None)
    try:
        if robot is not None and hasattr(robot, "cut"):
            threading.Thread(target=robot.cut, kwargs={"quiet": cooldown}, daemon=True).start()
    except Exception as e:
        print("    panic: robot cut failed: %s" % e, flush=True)
    tv_note = None
    try:                                                         # the clip on the TV (the finale's 75 s with music): stop it, the TV stays on (the caster's own stop action, in its thread)
        if getattr(hub, "tv", None) is not None:
            tv_note = hub.tv.act({"stop": True})
            if tv_note:
                hub.publish({"type": "tv", "text": tv_note})
    except Exception as e:
        tv_note = "tv stop failed: %s" % e
    text = "stopped by panic key (%s)" % source
    hub.publish({"type": "panic", "text": text, "cooldown": cooldown, "time": time.strftime("%H:%M:%S")})
    print("    %s: voice cut, %d queued reply(s) dropped%s%s%s; listening again in %.0f s" % (text, dropped, ", presentation ended" if pres is not None else "",
                                                                                             ", robot player restarted" if robot is not None else "", ", %s" % tv_note if tv_note else "", cooldown), flush=True)
    if log:
        log.write("    (%s)\n" % text)
        log.flush()
    return True


def say_reply(hub, brain, a, log, tts, title, answer):
    """Publish and voice one reply of the brain: the row's TV action and gesture start with the voice. An answer with
    markers (slides, ⏸ pauses, gestures) is handed to present() instead, segment by segment. With slides the slides are
    its TV actions (the TV column is not used) and the page gets the text as it is spoken; with pauses or gestures only,
    the row's TV column plays and the page gets the plain text at once, as for a plain reply."""
    hub.n_reply += 1
    rid = hub.n_reply
    marked = brain["has_markers"](answer)
    segments = brain["split_segments"](answer) if marked else []
    slides = sum(1 for s, _, _ in segments if s)
    plain = brain["strip_markers"](answer) if marked else answer
    cell = brain["gesture_cell"](title, brain["rules"])
    hub.last_reply = (rid, title)                     # panic_stop: the reply cut is forgotten by the repeat guard
    if slides:
        hub.publish({"type": "reply", "id": rid, "title": title.split(" · ")[0], "text": "", "presentation": len(segments)})
        print("    Q [%s] presentation, %d segment(s), %d slide(s): %s" % (title, len(segments), slides, plain), flush=True)
    else:
        hub.publish({"type": "reply", "id": rid, "title": title.split(" · ")[0], "text": plain})
        print("    Q [%s]: %s" % (title, plain), flush=True)
        if getattr(hub, "tv", None) is not None:     # the TV layer: this row's video/image on the TV, with the voice
            from q_tv import parse_action
            note = hub.tv.act(parse_action(brain["tv_cell"](title, brain["rules"])))
            if note:
                print("    " + note, flush=True)
                hub.publish({"type": "tv", "text": note})
    if getattr(hub, "gestures", None) is not None:   # the gesture layer: the row's plan across the whole reply (q_gestures.py)
        note = hub.gestures.act(title, plain, cell)
        if note:
            print("    " + note, flush=True)
            hub.publish({"type": "gesture", "text": note})
    if marked:
        item = {"id": rid, "title": title, "cell": cell, "segments": segments, "slides": slides, "stop": threading.Event(), "n": 0}
        hub.presentation = item                           # from now on only a stop phrase is listened to
        if tts is not None:
            hub.tts_q.put(item)
        else:                                             # no voice: the slides still turn and the gestures fire, paced by the text
            threading.Thread(target=present, args=(hub, None, log, None, item), daemon=True).start()
    elif tts is not None:
        hub.tts_q.put((rid, answer))
    if getattr(hub, "awards", None) is not None:      # the awards ceremony arms itself once the 712 Q17 answer has been spoken (q_awards.Ceremony.note_reply)
        hub.awards.note_reply(title, rid)
    if log:
        log.write("    Q%s: %s\n" % (" (presentation, %d slides)" % slides if slides else " (with markers, %d segments)" % len(segments) if marked else "", plain))
        log.flush()


# ---------------------------------------------------------------- the gates in front of the brain (on_sentence)
BUSY_GRACE_S = 1.5        # busy gate: Q counts as speaking until its last chunk has sounded plus this (--busy-grace)
REPEAT_S = 60.0           # repeat guard: a row answered this recently is not answered again (--repeat-after)
FALLBACK_EVERY_S = 20.0   # the fallback line ("I don't have that") at most once per this (--fallback-after)
FULL_MATCH = 0.95         # a row score this high is a full match (a keyword phrase covered whole): lets a short sentence or a repeat through
SHORT_WORDS = {True: 2, False: 3}   # strict mode: fewer content words than this (with / without the trigger word) is a fragment unless a full match
REPEAT_WORDS = 3          # a repeat is honoured only with the trigger word, a full match and at least this many content words
SCRIPT_WORDS = 2          # strict mode: a scripted (712) question this long, matched whole, is answered even when the trigger word
SCRIPT_SCORE = 0.8        # ... and matched at least this well (a mis-heard word in a long scripted question still passes)
SCRIPT_PHRASE_WORDS = 3   # ... or is one of the row's listed phrases whole (score 1.0) and this many words long: "انت عندك كام سنه"
                          # (712 Q09) has one content word, "كام" and "عندك" being function words, but is no fragment
SCRIPT_PREFIX = "712 Q"   # was not heard ("EQ ايه هو المشروع المعماري الناجح" on 6 Dec 2026: Cohere wrote the call as "EQ")
STOP_COOLDOWN_S = 0.05    # the stop phrase cuts the voice through panic_stop with (nearly) no cooldown, so the acknowledgement can be said


def wake_mode(a):
    """The wake gate's mode from the arguments: "off" (--no-wake: answer everything heard), "strict" (--wake strict or
    --strict-wake: a trigger word or the attention window) or "lenient" (the default: also any sentence that matches a
    row of the brain). Arguments made elsewhere (tests) may lack the newer names."""
    if getattr(a, "no_wake", False):
        return "off"
    mode = getattr(a, "wake", None)
    if mode in ("strict", "lenient"):
        return mode
    return "strict" if getattr(a, "strict_wake", False) else "lenient"


def voice_ends(hub):
    """When (time.monotonic()) Q's voice will have ended, or had: the busy gate's clock. The page never reports that its
    playback ended, so the hub estimates it from what it sent (Hub.publish: each "audio" event's duration, the chunks
    played back to back from the moment they are sent); on the robot path the link knows better (RobotAudio.busy_until:
    send time + the measured send-to-speaker lag + duration) and the later of the two counts. A panic (the panic key, or
    the stop phrase through hush()) after the last chunk was sent cut the voice: Q has been silent since."""
    now = time.monotonic()
    if getattr(hub, "spoke_at", 0.0) <= getattr(hub, "panic_at", 0.0):
        return float("-inf")                                 # nothing sent yet, or cut since: silent
    until = getattr(hub, "speaking_until", 0.0)
    robot = getattr(hub, "robot", None)
    if robot is not None:
        until = max(until, now + getattr(robot, "busy_until", 0.0) - time.time())
    return until


def score_of(brain, question, title):
    """The score of the row `title` for this question (q_yanshee.explain); 1.0 for a row that is not scored (a guard row)."""
    for sc, _, t in brain["explain"](question, brain["rules"]):
        if t == title:
            return sc
    return 1.0


def scripted_question(brain, question):
    """Strict mode's second door: the sentence (trigger word or not) matches one of the show's scripted rows (title
    SCRIPT_PREFIX) nearly whole (score >= SCRIPT_SCORE) and has at least SCRIPT_WORDS content words, or is a listed phrase of the
    row whole and SCRIPT_PHRASE_WORDS words long (712 Q09: "انت عندك كام سنه"). The 17 questions are long and
    specific, and tests/test_brain_fragments.py keeps their heads and tails silent, so a mis-heard or missing "يا كيو"
    does not lose the question. Returns the title or None."""
    title, _ = brain["best_answer"](question, brain["rules"], brain["fallback"])
    if SCRIPT_PREFIX not in (title or ""):             # "in", not startswith: question 1 is the "Who is Q? · 712 Q01" row
        return None
    score = score_of(brain, question, title)
    if score < SCRIPT_SCORE:
        return None
    if len(brain["content_words"](question)) < SCRIPT_WORDS and not (score >= 1.0 and len(question.split()) >= SCRIPT_PHRASE_WORDS):
        return None
    return title


def gate_reason(hub, brain, a, mode, title, question, addressed, now):
    """Why a sentence that passed the wake gate is still not answered, or None: the fallback rate limit, the fragment rule
    (strict mode), the repeat guard. `question` is the sentence without the trigger word, `addressed` says it had one."""
    if title == "(fallback)":
        last = getattr(hub, "fallback_at", None)
        every = getattr(a, "fallback_after", FALLBACK_EVERY_S)
        if last is not None and now - last < every:
            return "fallback ignored (said %.0f s ago, at most once per %.0f s)" % (now - last, every)
        return None
    score = score_of(brain, question, title)
    words = len(brain["content_words"](question))
    if mode == "strict" and words < SHORT_WORDS[bool(addressed)] and score < FULL_MATCH:
        return "ignored (%d content word%s, score %.2f < %.2f: a fragment?) %s" % (words, "" if words == 1 else "s", score, FULL_MATCH, title)
    last = getattr(hub, "answered", {}).get(title)
    repeat_after = getattr(a, "repeat_after", REPEAT_S)
    if last is not None and now - last < repeat_after and not (addressed and score >= FULL_MATCH and words >= REPEAT_WORDS):
        return "repeat of %s ignored (asked again within %.0f s; say it with %s to repeat)" % (title, repeat_after, brain["wake_title"].split(" · ")[-1])
    return None


def hush(hub, brain, tts, log, text=""):
    """A stop phrase heard while a plain reply is being spoken (the busy gate; an answer with markers has
    stop_presentation()): the reply is cut as the panic key cuts it (panic_stop: the queue dropped, the voice ends at its
    next chunk, the page pauses its audio, the robot's player is restarted, the gesture lowered, the TV clip stopped), with
    (nearly) no cooldown so Q can acknowledge briefly (brain["stop_ack"]): by voice on the browser path; on the robot path
    only on the page, since its player is being restarted at that moment."""
    panic_stop(hub, brain, log, source="stop phrase: %s" % text, cooldown=STOP_COOLDOWN_S)
    hub.n_reply += 1
    hub.publish({"type": "reply", "id": hub.n_reply, "title": "Stop", "text": brain["stop_ack"]})
    if tts is not None and getattr(hub, "robot", None) is None:
        hub.tts_q.put((hub.n_reply, brain["stop_ack"]))
    if log:
        log.write("    (answer stopped by voice)\n    Q: %s\n" % brain["stop_ack"])
        log.flush()


def on_sentence(hub, brain, a, log, tts, text, ev, attention):
    """One recognised sentence (text; ev: its "final" event, published here) through the gates, then the brain's reply
    through say_reply(). In order:
    1. While an answer with markers runs (a presentation, or one with pauses / gestures) only a stop phrase is acted on
       (stop_presentation()); everything else is logged as ignored.
    2. The busy gate, in every mode: while Q is speaking (voice_ends(): from the first chunk sent until the last has
       sounded, plus --busy-grace s) a sentence is dropped and logged "ignored (Q is speaking)"; a stop phrase cuts the
       reply (hush()) and Q says "تمام.". Needed because on the robot path the microphone is the robot's own (its mute is
       lifted while the recogniser still holds a phrase that began before the voice), and on the browser path the page
       mutes the mic but a sentence that started before the voice did is still delivered.
    3. The wake gate (wake_mode()): off (--no-wake) answers everything; strict (--wake strict, the show mode) answers a
       sentence with a trigger word (q_yanshee.WAKE: "يا كيو", "كيو", "q", "روبوت", "robot", ... anywhere in it) or one
       inside the attention window (--wake-window s after a bare trigger, which gets the short wake reply); lenient (the
       default) also answers a sentence that matches a row of the brain, and opens the window after every answer.
    4. The fragment rule (strict): fewer content words than SHORT_WORDS once the trigger is removed (2 with it, 3 without)
       -> answered only at a full match (score >= FULL_MATCH); the score is in the log line.
    5. The repeat guard: the row answered within --repeat-after s is not answered again unless the sentence carries the
       trigger word, is a full match and has REPEAT_WORDS content words; the fallback row at most once per --fallback-after s.
    What is not answered is still shown on the page (dimmed, with the reason) and in the log."""
    awards = getattr(hub, "awards", None)                   # 0. the awards ceremony (q_awards.py): its trigger phrase and, while it runs, next / previous / jumps
    if awards is not None and brain is not None and awards.on_sentence(text, ev, attention):
        return
    now = time.monotonic()
    pres = getattr(hub, "presentation", None)
    if brain is not None and pres is not None and not pres["stop"].is_set():
        stopping = brain["is_stop_phrase"](text)
        what = "presentation" if pres.get("slides") else "answer"
        ev["ignored"] = not stopping
        if not stopping:
            ev["why"] = "Q is speaking (%s)" % what
        hub.publish(ev)
        print("[%s] %s   (%s)" % (ev["time"], text, "stop phrase: the %s ends" % what if stopping else "ignored: %s is running" % ("an answer" if what == "answer" else "a presentation")), flush=True)
        if log:
            log.write("[%s] %s   (%s)\n" % (ev["time"], text, "stop" if stopping else "ignored during the %s" % what))
            log.flush()
        if stopping:
            stop_presentation(hub, brain, pres, tts, log)
        return
    if brain is not None and now < voice_ends(hub) + getattr(a, "busy_grace", BUSY_GRACE_S):   # the busy gate
        stopping = brain["is_stop_phrase"](text)
        ev["ignored"] = not stopping
        if not stopping:
            ev["why"] = "Q is speaking"
        hub.publish(ev)
        line = "stop phrase: Q stops" if stopping else "ignored (Q is speaking)"
        print("[%s] %s: %s" % (ev["time"], line, text), flush=True)
        if log:
            log.write("[%s] %s: %s\n" % (ev["time"], line, text))
            log.flush()
        if stopping:
            hush(hub, brain, tts, log, text)
        return
    mode = wake_mode(a) if brain is not None else "off"
    question, addressed, why, title, answer = text, False, None, None, None
    if mode != "off":                                      # the wake gate
        addressed, question = brain["wake_split"](text)
        known = mode == "lenient" and brain["addressed_enough"](False, question, brain["rules"], brain["fallback"])
        script = None
        if mode == "strict" and not addressed and now >= attention["until"]:
            script = scripted_question(brain, question)
            if script:
                print("    strict: %s heard whole without the trigger word, answered" % script, flush=True)
        if not (addressed or known or script or now < attention["until"]):
            why = "not for Q"
    if brain is not None and why is None:
        if mode != "off" and not question.strip():         # a bare trigger ("يا كيو", "روبوت"): the wake reply opens the window
            title, answer = brain["wake_title"], brain["wake_reply"]
        else:
            title, answer = brain["best_answer"](question, brain["rules"], brain["fallback"])
            why = gate_reason(hub, brain, a, mode, title, question, addressed, now)
    if brain is not None:
        ev["ignored"] = why is not None
        if why is not None and why != "not for Q":
            ev["why"] = why
    hub.publish(ev)
    print("[%s] %s   (%.1f s audio, %.2f s, conf %.2f%s%s)" % (ev["time"], text, ev["audio_s"], ev["proc_s"], ev["conf"], ", unclear" if ev["unclear"] else "",
                                                           ", " + why if why else ""), flush=True)
    if log:
        log.write("[%s] %s%s\n" % (ev["time"], text, "   (%s)" % why if why else ""))
        log.flush()
    if brain is None or why is not None:
        return
    wake = title == brain["wake_title"]
    if wake or mode != "strict":                           # the attention window: after a bare trigger (strict), after every answer (lenient)
        attention["until"] = now + getattr(a, "wake_window", 10.0)
    if title == "(fallback)":
        hub.fallback_at = now
    elif not wake:
        hub.answered[title] = now
    say_reply(hub, brain, a, log, tts, title, answer)


def worker(hub, asr, det, a, log, brain=None, tts=None):
    hp = Highpass(a.highpass) if a.highpass > 0 else None
    clean = (lambda x: x) if a.no_denoise else SpectralGate()
    pre = collections.deque(maxlen=300 // FRAME_MS)
    talking, buf, above, below, unsure, last_partial, voiced, status_t = False, [], 0, 0, 0, 0.0, 0, 0.0
    ambient, ambient_left = [], 0            # --dump: the first 10 s after Start, VAD or not
    attention = {"until": 0.0}               # the attention window (time.monotonic): after a bare trigger (lenient: after any answer) Q answers without it
    if a.dump:
        os.makedirs(a.dump, exist_ok=True)

    def finish(buf, below):
        keep = len(buf) - max(0, below - 200 // FRAME_MS)
        audio = np.concatenate(buf[:keep]) if keep > 0 else np.zeros(0, dtype=np.int16)
        if len(audio) / RATE < 0.4:
            return
        t = time.time()
        enhanced = clean(audio)
        text = asr(enhanced, a.language, beams=a.beams_final)
        if is_hallucination(text):
            print("(dropped, noise: %s)" % text, flush=True)
            hub.publish({"type": "partial", "text": ""})
            return
        ev = {"type": "final", "text": text, "time": time.strftime("%H:%M:%S"), "audio_s": len(audio) / RATE, "proc_s": time.time() - t,
              "conf": round(asr.last_conf, 3), "unclear": asr.last_conf < a.min_conf}
        if a.dump:
            stamp = time.strftime("%H%M%S")
            save_wav(os.path.join(a.dump, "phrase_%s_raw.wav" % stamp), audio)
            save_wav(os.path.join(a.dump, "phrase_%s_clean.wav" % stamp), enhanced)
        if panic_key.ignore_after_panic(hub, ev, log):   # the panic key less than 2 s ago: shown as "not for Q", not answered
            return
        on_sentence(hub, brain, a, log, tts, text, ev, attention)   # the wake gate, the brain's reply (or a presentation's stop phrase)

    for item in frames(hub):
        try:
            if isinstance(item, dict):
                if item.get("cmd") == "start":
                    talking, buf, above, below, voiced = False, [], 0, 0, 0
                    det.reset()
                    if a.dump:
                        ambient, ambient_left = [], 10 * RATE
                    hub.publish({"type": "status", "text": "listening on: %s  ·  %s" % (item.get("device", "?"), det.name)})
                    print("audio in: %s @ %s Hz" % (item.get("device"), item.get("rate")), flush=True)
                elif item.get("cmd") == "stop":
                    if talking and buf and voiced * FRAME_MS >= MIN_VOICED_MS:
                        finish(buf, below)
                    talking, buf = False, []
                    det.reset()
                    if getattr(hub, "gestures", None) is not None:
                        hub.gestures.stop()
                    hub.publish({"type": "partial", "text": ""})
                    hub.publish({"type": "level", "level": 0, "thr": 50})
                continue
            frame = item
            if hp is not None:
                frame = hp(frame)
            if ambient_left > 0:
                ambient.append(frame)
                ambient_left -= FRAME
                if ambient_left <= 0:
                    p = os.path.join(a.dump, "ambient_%s.wav" % time.strftime("%H%M%S"))
                    save_wav(p, np.concatenate(ambient))
                    print("saved 10 s of ambient audio to", p, flush=True)
            speech, quiet, meter = det.update(frame, talking)
            if not det.ready:
                continue
            if time.time() - status_t > 0.15:
                status_t = time.time()
                hub.publish({"type": "level", "level": meter, "thr": 50})
            if not talking:
                pre.append(frame)
                above = above + 1 if speech else 0
                if above >= 3:
                    talking, buf, below, unsure, last_partial, voiced = True, list(pre), 0, 0, 0.0, above
                continue
            buf.append(frame)
            voiced += 1 if speech else 0
            below = below + 1 if quiet else 0              # frames clearly without voice
            unsure = unsure + 1 if not speech else 0        # frames without clear voice (noise can sit here)
            dur = len(buf) * FRAME_MS / 1000.0
            ended = (below * FRAME_MS >= a.silence or unsure * FRAME_MS >= 1.5 * a.silence or dur >= MAX_PHRASE_S
                     or (dur >= SOFT_CUT_S and below * FRAME_MS >= 250) or (dur >= FIRM_CUT_S and unsure * FRAME_MS >= 100))
            real = voiced * FRAME_MS >= MIN_VOICED_MS
            if real and not ended and dur >= 1.0 and dur - last_partial >= a.partial_every:
                last_partial = dur
                hub.publish({"type": "partial", "text": asr(clean(np.concatenate(buf)), a.language)})
            if ended:
                talking, above = False, 0
                det.reset()
                if real:
                    finish(buf, below)
                else:
                    hub.publish({"type": "partial", "text": ""})
                buf = []
        except Exception as e:                            # a recogniser / brain / voice error must not end the worker (the meter would freeze and Q go deaf)
            traceback.print_exc()
            line = "recogniser error: %s: %s" % (type(e).__name__, str(e).split("\n")[0][:200])
            print("    " + line + " (listening again)", flush=True)
            hub.publish({"type": "status", "text": line})
            hub.publish({"type": "partial", "text": ""})
            if log:
                log.write("    (%s)\n" % line)
                log.flush()
            talking, buf, above, below, voiced = False, [], 0, 0, 0
            try:
                det.reset()
            except Exception:
                pass


def key_log(hub):
    """The global keys' log line (panic_key.start_listener / start_hotkeys): printed; a WARNING (no panic key: pynput missing,
    no display) is also kept in hub.warnings and shown as a status on every page, open now or opened later, so the operator
    sees before the show that Esc will not stop Q."""
    def log(m):
        print(m, flush=True)
        if m.startswith("WARNING"):
            hub.warnings = getattr(hub, "warnings", []) + [m]
            hub.publish({"type": "status", "text": m})
    return log


def setup_awards(hub, brain, a, log, tts):
    """--awards: the awards ceremony (q_awards.Ceremony) hung on the hub, or None: no brain, --awards off, or no
    tv_media/awards/awards.json (scripts/build_awards_media.py makes it). Its lines go through say_reply() like a row's."""
    spec = str(getattr(a, "awards", None) or "auto")
    if brain is None or spec.lower() == "off":
        return None
    sys.path.insert(0, os.path.dirname(HERE_DIR))
    import q_awards
    media = getattr(a, "tv_media", None) or (os.path.join(os.path.dirname(os.path.abspath(a.brain)), "tv_media") if getattr(a, "brain", None) else None)
    path = q_awards.default_path(media) if spec == "auto" else spec
    if not path:
        print("awards mode: off (no tv_media/awards/awards.json; scripts/build_awards_media.py makes it, --awards PATH names another)", flush=True)
        return None
    try:
        data = q_awards.load(path)
        ceremony = q_awards.Ceremony(data, hub, say=lambda title, answer: say_reply(hub, brain, a, log, tts, title, answer), voice_ends=lambda: voice_ends(hub),
                                     wake_mode=wake_mode(a), log=lambda m: print(m, flush=True), logfile=log, auto_arm=getattr(a, "awards_auto_arm", True),
                                     start_at=getattr(a, "awards_start", None))
    except (OSError, ValueError) as e:
        print("WARNING: awards mode off: %s" % e, flush=True)
        return None
    print("awards mode: %d recipients, %d awards from %s; starts on a trigger phrase (\"يلا نكرم الفريق\", \"نبدأ التكريم\", ...)%s, or → / the page's Next when armed; "
          "→ / التالي next, ← / السابق previous, Esc twice or \"اقفل التكريم\" leaves it%s" % (
              len(data["recipients"]), len(data["awards"]), os.path.relpath(path), ", armed by itself after the %s answer" % q_awards.ARM_ROW if ceremony.auto_arm else "",
              "; resuming at %s" % a.awards_start if getattr(a, "awards_start", None) else ""), flush=True)
    return ceremony


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--model", default="whisper", choices=["whisper", "cohere", "munsit"], help="recogniser: whisper (default), cohere (local, best on noisy dialect), munsit (cloud)")
    ap.add_argument("--brain", help="Q brain Markdown (e.g. Q_Brain_Brief_Yanshee_ar.md): each final transcript is answered by Q as text")
    ap.add_argument("--internal", action="store_true", help="with --brain: also load the internal Part 2 answers (private tests only)")
    ap.add_argument("--no-wake", action="store_true", help="with --brain: answer everything heard. Default: only sentences with the wake word (يا كيو / Hey Q), plus follow-ups within --wake-window")
    ap.add_argument("--wake", default="lenient", choices=["strict", "lenient"], help="with --brain: strict (recommended for the show) answers only a sentence "
                    "with a trigger word (يا كيو, كيو, q, روبوت, robot, ... anywhere in it) or one inside the --wake-window after a bare trigger; "
                    "lenient (default) also answers any sentence that matches a row of the brain, and keeps the window open after every answer")
    ap.add_argument("--strict-wake", action="store_const", const="strict", dest="wake", help="same as --wake strict")
    ap.add_argument("--wake-window", type=float, default=10.0, help="the attention window: seconds after a bare trigger word (lenient: also after an answer) "
                    "during which Q answers without the trigger word (default 10)")
    ap.add_argument("--repeat-after", type=float, default=REPEAT_S, help="the repeat guard: a row answered within this many seconds is not answered again, "
                    "unless asked with the trigger word, a full match and at least 3 content words (default %(default)s)")
    ap.add_argument("--fallback-after", type=float, default=FALLBACK_EVERY_S, help="the fallback line (\"I don't have that\") at most once per this many seconds (default %(default)s)")
    ap.add_argument("--busy-grace", type=float, default=BUSY_GRACE_S, help="the busy gate: sentences heard while Q speaks, and this many seconds after its voice ends, "
                    "are ignored (a stop phrase still stops it) (default %(default)s)")
    ap.add_argument("--speak", help="with --brain: speak the replies. voicetut[:Speaker] (local Egyptian, e.g. voicetut:Hassan; names: Ahmed, Ali, Hassan, Karim, Mahmoud, Mohammed, Mostafa, Ramy, Shaker, Tareq, Yehia, Youssef, Hadeer, Hanan, ...), munsit[:Voice] (cloud, e.g. munsit:Fares), elevenlabs[:Voice[@model]] (cloud, e.g. elevenlabs:George, elevenlabs:Haytham@eleven_turbo_v2_5; model default eleven_v3), piper[:voice]")
    ap.add_argument("--tts-device", default=None, help="for --speak voicetut: cuda (default) or cpu; use cpu if the GPU is full")
    ap.add_argument("--tts-steps", type=int, default=32, help="for --speak voicetut: diffusion steps (16 = faster, 32 = default quality)")
    ap.add_argument("--robot", metavar="IP", help="use the Yanshee's microphone (and, with --speak, its speakers) instead of the browser's; this PC still runs the models")
    ap.add_argument("--robot-user", default=None, help="ssh user on the robot (default pi)")
    ap.add_argument("--robot-password", default=None, help="ssh password on the robot (default: YANSHEE_PASSWORD or the factory one)")
    ap.add_argument("--robot-volume", type=int, default=100, help="the robot's speaker volume 0-100 at start (default 100 = max; set through its REST API only if it differs; the page has a slider too)")
    ap.add_argument("--robot-tail", type=float, default=0.6, help="seconds the robot's microphone stays muted after Q finishes talking")
    ap.add_argument("--robot-mic", default="default", metavar="DEVICE", help="where the robot listens: default = its own microphone; an ALSA capture "
                    "device on the Pi such as plughw:PowerConf for a USB speakerphone plugged into it (not a Bluetooth microphone: see README)")
    ap.add_argument("--robot-out", default="default", metavar="DEVICE", help="where the robot plays Q's voice: default = its own speakers; anker = the paired "
                    "Anker PowerConf Bluetooth speaker (pcm.anker on the Pi; set its volume on the speaker or with amixer -D bluealsa)")
    ap.add_argument("--tv", default="auto", help="with --brain: the TV for each answer row's TV column (video/image in tv_media/). auto (default): the last TV used, else the first found on the network (the robot scans in --tv-via robot, this PC otherwise); an IP; part of the TV's name; or off")
    ap.add_argument("--tv-via", default="auto", choices=["auto", "robot", "laptop"], help="who drives the TV: robot (the Yanshee wakes the TV, serves the video and controls it, over its ssh link; needs --robot) or "
                    "laptop (this PC finds the TV at start and serves the files). auto (default): robot with --robot, else laptop")
    ap.add_argument("--tv-off-after", type=float, default=90, help="switch the TV off after this many seconds with no TV action and nothing playing, and at exit "
                    "(Samsung power key, sent only when the TV is on); 0 = Q never switches the TV off (default 90)")
    ap.add_argument("--tv-rescan", type=float, default=30, help="laptop mode: seconds between TV searches while none is found (default 30)")
    ap.add_argument("--tv-media", default=None, help="folder with the TV files (default: tv_media/ next to the --brain file)")
    ap.add_argument("--tv-port", type=int, default=8809, help="laptop mode: port this PC serves the TV files on (default 8809)")
    ap.add_argument("--tv-wake", default="on", choices=["on", "off"], help="wake the TV from standby when a reply first needs it (Samsung power key: the robot's "
                    "own pairing in robot mode, `python3 q_tv.py --pair` or the tv-open pairing on this PC; Wake-on-LAN fallback); default on")
    ap.add_argument("--gesture", default="auto", help="with --brain: the robot moves while Q speaks (wave at a greeting, bow at a goodbye, head turns and hands otherwise; a row's 5th column picks another). auto (default): the --robot IP, else off; off; or an IP[:PORT] with the robot's REST API (e.g. a fake robot for tests)")
    ap.add_argument("--no-adapter", action="store_true", help="plain whisper-large-v3 without the Egyptian adapter")
    ap.add_argument("--language", default="ar", help="ar (default), en, ... or auto")
    ap.add_argument("--device", default=None, help="cuda or cpu (default: cuda if available)")
    ap.add_argument("--partial-every", type=float, default=1.5, help="seconds between live updates while you talk")
    ap.add_argument("--silence", type=int, default=800, help="ms of quiet that ends a phrase")
    ap.add_argument("--threshold", type=float, default=0, help="energy threshold for the fallback detector (0 = automatic)")
    ap.add_argument("--beams", type=int, default=1, help="beam size for the live partial updates (1 = fastest)")
    ap.add_argument("--beams-final", type=int, default=1, help="beam size for the final line (1 = greedy; beam search tends to loop on long noisy phrases)")
    ap.add_argument("--vad", type=float, default=0.6, help="voice probability needed to start a phrase; raise towards 0.8 in a noisy room")
    ap.add_argument("--min-conf", type=float, default=-0.8, help="finals whose mean token log-prob is below this are marked (unclear)")
    ap.add_argument("--highpass", type=float, default=100, help="high-pass cutoff in Hz against hum and rumble (0 = off)")
    ap.add_argument("--no-denoise", action="store_true", help="skip the spectral noise gate before Whisper")
    ap.add_argument("--log", help="append final lines to this file")
    ap.add_argument("--dump", help="debug: save 10 s of ambient audio after Start and every phrase as WAV files in this folder")
    ap.add_argument("--panic-key", default="esc", metavar="KEY", help="the key that stops Q at once, pressed anywhere on this screen (voice cut, queue dropped, presentation ended, "
                    "arms down, 2 s of not listening): esc (default), f12, pause, scroll_lock, a letter, or a combination like ctrl+alt+q; none disables "
                    "the global key (the page's STOP button, Esc on the page and POST /stop always work). Needs a display (pynput); without one it is logged and skipped")
    ap.add_argument("--awards", default="auto", metavar="JSON", help="the awards ceremony (q_awards.py): the awards.json made by scripts/build_awards_media.py. Default: "
                    "tv_media/awards/awards.json next to the TV media when it exists, else awards mode is off; off disables it. Trigger phrases, → / ← keys and the page's box, see README \"Awards ceremony\"")
    ap.add_argument("--awards-auto-arm", dest="awards_auto_arm", action="store_true", default=True, help="arm the ceremony by itself once the %s answer has been spoken (default)" % "712 Q17")
    ap.add_argument("--no-awards-auto-arm", dest="awards_auto_arm", action="store_false", help="only a trigger phrase, → or the page starts the ceremony")
    ap.add_argument("--awards-start", type=int, default=None, metavar="N", help="resume the ceremony at recipient N (its order in awards.json): armed at start, the first next calls N without the intro")
    a = ap.parse_args()
    try:
        panic_key.parse_key_spec(a.panic_key)
    except ValueError as e:
        ap.error(str(e))

    def _term(*_):                                   # `kill PID` (and a service stop) shuts down like Ctrl-C: robot and voice closed
        raise KeyboardInterrupt
    signal.signal(signal.SIGTERM, _term)
    import torch
    device = a.device or ("cuda" if torch.cuda.is_available() else "cpu")
    if device == "cpu" and a.partial_every < 4:
        a.partial_every = 4
    hub = Hub()
    robot = None
    if a.robot:                               # the link object only (its ssh command, shared with the TV layer); connected after the models load
        from robot_audio import RobotAudio
        kw = {k: v for k, v in (("user", a.robot_user), ("password", a.robot_password)) if v}
        robot = RobotAudio(a.robot, sink=hub.audio.put, tail=a.robot_tail, out=a.robot_out, mic=a.robot_mic, **kw)
    hub.tv, hub.tv_state = None, None
    if a.brain and a.tv.lower() != "off":     # boot: the TV layer; everything runs with or without a TV
        sys.path.insert(0, os.path.dirname(HERE_DIR))
        from q_tv import RobotTvCaster, TvCaster

        def tv_state(connected, text):
            hub.tv_state = {"connected": connected, "text": text}
            hub.publish(dict(type="tvstate", **hub.tv_state))
        tv_media = a.tv_media or os.path.join(os.path.dirname(os.path.abspath(a.brain)), "tv_media")
        via = a.tv_via if a.tv_via != "auto" else ("robot" if robot is not None else "laptop")
        if via == "robot" and robot is None:
            print("WARNING: --tv-via robot needs --robot IP; the laptop drives the TV instead.", flush=True)
            via = "laptop"
        if via == "robot":                    # the robot copies nothing but what changed, scans nothing, wakes the TV at the first video

            def robot_run(cmd, input=None, timeout=25):
                r = robot._run(cmd, timeout=timeout, input=input)      # the audio's multiplexed ssh connection
                return r.returncode, r.stdout, r.stderr
            try:
                hub.tv = RobotTvCaster(robot_run, host=a.robot, tv=a.tv, media_dir=tv_media, off_after=a.tv_off_after, user=robot.user,
                                       log=lambda m: print(m, flush=True), on_state=tv_state, wake=a.tv_wake == "on").start()
                print("TV layer: the robot at %s drives the TV (q_tv.py and tv_media/ are on it). Nothing is woken now: the first reply with a video "
                      "wakes the TV, which takes 15-25 s on the office set, so that video starts late; the TV is switched off after %.0f s idle and at exit%s."
                      % (a.robot, a.tv_off_after, "" if a.tv_off_after > 0 else " (off: never)"), flush=True)
            except Exception as e:
                print("WARNING: TV layer: %s. Falling back to casting from this PC." % e, flush=True)
                via = "laptop"
        if via == "laptop":                   # this PC searches for the TV while the models load, and serves the files
            try:
                hub.tv = TvCaster(a.tv, tv_media, port=a.tv_port, rescan=a.tv_rescan, log=lambda m: print(m, flush=True), on_state=tv_state,
                                  wake=a.tv_wake == "on", off_after=a.tv_off_after).start()
                hub.tv_state = {"connected": False, "text": "searching for a TV..."}
                print("TV layer: looking for %s on the network while the models load (a TV in standby is woken at the first video)"
                      % ("a TV" if a.tv == "auto" else a.tv), flush=True)
            except OSError as e:
                print("WARNING: TV layer off, cannot serve files on port %d: %s. Q keeps running without the TV." % (a.tv_port, e), flush=True)
    hub.gestures, hub.gesture_label = None, ""
    gesture_at = a.robot if a.gesture.lower() == "auto" else ("" if a.gesture.lower() == "off" else a.gesture)
    if a.brain and gesture_at:                # boot: the gesture layer checks the robot's REST API in the background
        sys.path.insert(0, os.path.dirname(HERE_DIR))
        from q_gestures import Gestures
        hub.gestures = Gestures(log=lambda m: print(m, flush=True)).start(gesture_at)
        hub.gesture_label = "gestures: on (robot %s)" % gesture_at
        print("gesture layer: the robot at %s moves while Q speaks (--gesture off to disable)" % gesture_at, flush=True)
    if a.model == "whisper":
        asr = Transcriber(device, not a.no_adapter, a.beams)
        model_label = "+ Egyptian adapter" if not a.no_adapter else "(no adapter)"
    else:
        asr = make_backend(a.model, device=device)
        model_label = "· " + asr.name
        print("model ready:", asr.name)
    brain = load_q_brain(a.brain, a.internal) if a.brain else None
    if brain:
        print("Q brain: %d answers from %s%s; repeat guard %.0f s, fallback at most every %.0f s, busy gate +%.1f s" % (
            brain["n"], os.path.basename(a.brain), "; answers everything heard (--no-wake)" if a.no_wake else
            "; wake %s: a trigger word (%s, كيو, q, روبوت, robot ...) or the %.0f s attention window%s" % (
                wake_mode(a), brain["wake_title"].split(" · ")[1], a.wake_window, "" if wake_mode(a) == "strict" else ", or any sentence that matches a row"),
            a.repeat_after, a.fallback_after, a.busy_grace))
        model_label += "  ·  Q brain: " + os.path.basename(a.brain) + ("" if a.no_wake else "  ·  wake %s: " % wake_mode(a) + brain["wake_title"].split(" · ")[1])
    tts = None
    if a.speak:
        if not brain:
            sys.exit("--speak needs --brain (there is nothing to say without the Q brain)")
        tts = panic_key.InterruptibleTTS(make_tts(a.speak, device=a.tts_device, steps=a.tts_steps), hub)   # the panic key ends a reply being synthesised
        print("voice:", tts.name, flush=True)
        model_label += "  ·  voice: " + tts.name
        hub.voice_label = tts.name
    if robot is not None:
        robot.connect(player=tts is not None)
        hub.volume = robot.get_volume()
        if hub.volume != max(0, min(100, a.robot_volume)):
            hub.volume = robot.set_volume(a.robot_volume)
        hub.robot, hub.robot_label = robot, a.robot
        model_label += "  ·  robot: " + a.robot
        print("robot: microphone%s at %s (volume %s)" % (" and speakers" if tts is not None else "", a.robot, hub.volume), flush=True)
    if tts is not None:
        threading.Thread(target=speaker, args=(hub, tts, None, robot), daemon=True).start()
    det = SpeechDetector(a.threshold, a.vad)
    print("phrase detection:", det.name)
    print("noise handling: %s%s" % ("high-pass %.0f Hz" % a.highpass if a.highpass > 0 else "no high-pass", ", spectral gate" if not a.no_denoise else ", no gate"))
    hub.model_label = model_label
    log = io.open(a.log, "a", encoding="utf-8") if a.log else None
    threading.Thread(target=worker, args=(hub, asr, det, a, log, brain, tts), daemon=True).start()
    def on_panic(source="panic key"):                # the global key below, the page's STOP / Esc, POST /stop; an accepted stop also counts for the ceremony (Esc twice leaves it)
        stopped = panic_stop(hub, brain, log, source)
        if stopped and getattr(hub, "awards", None) is not None:
            hub.awards.on_panic(source)
        return stopped
    hub.on_panic = on_panic
    hub.awards = setup_awards(hub, brain, a, log, tts)
    on_key = lambda: hub.on_panic(panic_key.describe(a.panic_key) + " key")   # noqa: E731
    if hub.awards is not None:                       # one global listener: the panic key, → next, ← previous (q_awards.py)
        panic = panic_key.start_hotkeys({a.panic_key: on_key, "right": lambda: hub.awards.command("next", source="→ key"), "left": lambda: hub.awards.command("prev", source="← key"),
                                         "shift+right": lambda: hub.awards.command("next", source="shift+→ key"), "shift+left": lambda: hub.awards.command("prev", source="shift+← key")},
                                        log=key_log(hub), names={a.panic_key: "stop", "right": "awards next", "left": "awards previous", "shift+right": "awards next", "shift+left": "awards previous"})
    else:
        panic = panic_key.start_listener(a.panic_key, on_key, log=key_log(hub))
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(hub))
    srv.daemon_threads = True
    print("ready: open http://127.0.0.1:%d in Edge or Chrome and %s  (Ctrl-C here to quit)" % (a.port, "watch (the robot is listening already)" if robot is not None else "press Start"), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        panic_key.stop_listener(panic)
        if log:
            log.close()
        if hub.tv is not None:               # before the robot link closes: in robot mode the TV is switched off over that link
            hub.tv.close()
        if robot is not None:
            robot.close()
        if hub.gestures is not None:
            hub.gestures.close()
        if getattr(hub, "awards", None) is not None:
            hub.awards.close()
        if tts is not None and hasattr(tts, "close"):
            tts.close()


if __name__ == "__main__":
    main()
