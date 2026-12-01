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
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import numpy as np

HERE_DIR = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE_DIR)
from live_arabic import FIRM_CUT_S, FRAME, FRAME_MS, MAX_PHRASE_S, MIN_VOICED_MS, RATE, SOFT_CUT_S, SpeechDetector, Transcriber, is_hallucination  # noqa: E402
from denoise import Highpass, SpectralGate  # noqa: E402
from backends import make_backend  # noqa: E402
from tts_backends import make_tts, wav_bytes  # noqa: E402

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
  .final.ignored { opacity: .45; }  .final.ignored .meta::after { content: "  ·  not for Q"; }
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
  <button id="clear" style="margin-left:auto">Clear</button>
</div>
<div id="status">Press Start, then allow the microphone if asked. Best results with a headset or a microphone close to your mouth; grey lines with ؟ are low-confidence guesses.</div>
<div id="partial" class="ar"></div>
<div id="finals"></div>
<script>
const $ = id => document.getElementById(id);
let ctx, stream, node, running = false, es;
let aq = [], playing = false, speaking = false;          // Q's voice: play chunks in order, mute the mic meanwhile
function playNext() {
  if (playing || !aq.length) return;
  playing = true; speaking = true;
  const a = new Audio(aq.shift());
  const done = () => { playing = false; if (aq.length) playNext(); else setTimeout(() => { if (!playing) speaking = false; }, 400); };
  a.onended = done; a.onerror = done;
  a.play().catch(done);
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
      d.querySelector('.meta').textContent = ev.time + ' · ' + ev.audio_s.toFixed(1) + 's audio · ' + ev.proc_s.toFixed(2) + 's · conf ' + (ev.conf === undefined ? '-' : ev.conf.toFixed(2)) + (ev.unclear ? ' (unclear)' : '');
      $('finals').prepend(d);
    }
    else if (ev.type === 'reply') {
      const d = document.createElement('div'); d.className = 'reply ar';
      d.innerHTML = '<span class="who"></span><span class="text"></span>';
      d.querySelector('.who').textContent = 'Q  ·  ' + (ev.title || ''); d.querySelector('.text').textContent = ev.text; d.dataset.id = ev.id;
      const first = $('finals').firstChild; if (first) first.insertAdjacentElement('afterend', d); else $('finals').prepend(d);
    }
    else if (ev.type === 'audio') {
      if (ev.url && $('voice').checked) { aq.push(ev.url); playNext(); }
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
    else if (ev.type === 'tvstate') { $('tv').hidden = false; $('tv').textContent = (ev.connected ? '📺 TV: ' : '⚠️ ') + ev.text; $('tv').style.color = ev.connected ? '' : '#b42318'; }
    else if (ev.type === 'tv') { $('tv').hidden = false; $('tv').title = ev.text; }
    else if (ev.type === 'volume') { showVolume(ev.value); if (ev.error) setStatus('robot volume: ' + ev.error); }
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
            "gesture_cell": getattr(q_yanshee, "gesture_cell", lambda title, rules: "")}


def set_robot_volume(hub, value):
    """The page's slider: set the robot's speaker volume (its REST API; the robot plays a short tip sound) and tell every page."""
    try:
        hub.volume = hub.robot.set_volume(max(0, min(100, int(value))))
        print("    robot volume: %s" % hub.volume, flush=True)
        hub.publish({"type": "volume", "value": hub.volume})
    except Exception as e:
        print("    robot volume failed: %s" % e, flush=True)
        hub.publish({"type": "volume", "value": hub.volume, "error": str(e)})


def speaker(hub, tts, log, robot=None):
    """Voice thread: synthesise each reply (sentence by sentence when the engine can) and send the chunks to the page, or
    to the robot's speakers (robot = RobotAudio), which also gates the robot's microphone while it talks."""
    gestures = getattr(hub, "gestures", None)
    while True:
        rid, text = hub.tts_q.get()
        t, n, secs, first, ends = time.time(), 0, 0.0, None, time.time()
        try:
            for sr, pcm in tts.synth(text):
                n += 1
                secs += len(pcm) / sr
                first = first or (time.time() - t)
                ev = {"type": "audio", "id": rid, "audio_s": round(len(pcm) / sr, 2), "gen_s": round(time.time() - t, 2)}
                if robot is not None:
                    ends = robot.play(sr, pcm) + len(pcm) / sr        # when this chunk has sounded on the robot
                    ev["where"] = "robot"
                else:
                    ev["url"] = "/reply_audio/%d.wav" % hub.add_sound(wav_bytes(sr, pcm))
                    ends = max(ends, time.time()) + len(pcm) / sr      # the page plays the chunks back to back
                hub.publish(ev)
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


def worker(hub, asr, det, a, log, brain=None, tts=None):
    hp = Highpass(a.highpass) if a.highpass > 0 else None
    clean = (lambda x: x) if a.no_denoise else SpectralGate()
    pre = collections.deque(maxlen=300 // FRAME_MS)
    talking, buf, above, below, unsure, last_partial, voiced, status_t = False, [], 0, 0, 0, 0.0, 0, 0.0
    ambient, ambient_left = [], 0            # --dump: the first 10 s after Start, VAD or not
    attention = {"until": 0.0}               # wake word: after "يا كيو" (or an answer) Q keeps listening this long without it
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
        question = text
        if brain is not None and not a.no_wake:   # answer when addressed ("يا كيو ..."), shortly after the last exchange, or
            addressed, question = brain["wake_split"](text)   # (unless --strict-wake) when the sentence matches a row of the brain
            known = (not a.strict_wake) and brain["addressed_enough"](False, question, brain["rules"], brain["fallback"])
            ev["ignored"] = not addressed and not known and time.time() > attention["until"]
        if a.dump:
            stamp = time.strftime("%H%M%S")
            save_wav(os.path.join(a.dump, "phrase_%s_raw.wav" % stamp), audio)
            save_wav(os.path.join(a.dump, "phrase_%s_clean.wav" % stamp), enhanced)
        hub.publish(ev)
        print("[%s] %s   (%.1f s audio, %.2f s, conf %.2f%s%s)" % (ev["time"], text, ev["audio_s"], ev["proc_s"], ev["conf"], ", unclear" if ev["unclear"] else "",
                                                               ", not for Q" if ev.get("ignored") else ""), flush=True)
        if log:
            log.write("[%s] %s%s\n" % (ev["time"], text, "   (not for Q)" if ev.get("ignored") else ""))
            log.flush()
        if brain is not None and not ev.get("ignored"):   # the Q brain: match the question, answer as text and (with --speak) as voice
            if not a.no_wake and not question.strip():      # "يا كيو" alone
                title, answer = brain["wake_title"], brain["wake_reply"]
            else:
                title, answer = brain["best_answer"](question, brain["rules"], brain["fallback"])
            attention["until"] = time.time() + a.wake_window
            hub.n_reply += 1
            hub.publish({"type": "reply", "id": hub.n_reply, "title": title.split(" · ")[0], "text": answer})
            print("    Q [%s]: %s" % (title, answer), flush=True)
            if getattr(hub, "tv", None) is not None:     # the TV layer: this row's video/image on the TV, with the voice
                from q_tv import parse_action
                note = hub.tv.act(parse_action(brain["tv_cell"](title, brain["rules"])))
                if note:
                    print("    " + note, flush=True)
                    hub.publish({"type": "tv", "text": note})
            if getattr(hub, "gestures", None) is not None:   # the gesture layer: the robot moves while it speaks (q_gestures.py)
                note = hub.gestures.act(title, answer, brain["gesture_cell"](title, brain["rules"]))
                if note:
                    print("    " + note, flush=True)
                    hub.publish({"type": "gesture", "text": note})
            if tts is not None:
                hub.tts_q.put((hub.n_reply, answer))
            if log:
                log.write("    Q: %s\n" % answer)
                log.flush()

    for item in frames(hub):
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


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0], formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--model", default="whisper", choices=["whisper", "cohere", "munsit"], help="recogniser: whisper (default), cohere (local, best on noisy dialect), munsit (cloud)")
    ap.add_argument("--brain", help="Q brain Markdown (e.g. Q_Brain_Brief_Yanshee_ar.md): each final transcript is answered by Q as text")
    ap.add_argument("--internal", action="store_true", help="with --brain: also load the internal Part 2 answers (private tests only)")
    ap.add_argument("--no-wake", action="store_true", help="with --brain: answer everything heard. Default: only sentences with the wake word (يا كيو / Hey Q), plus follow-ups within --wake-window")
    ap.add_argument("--strict-wake", action="store_true", help="with --brain: answer only after the wake word or within --wake-window; default: a sentence "
                    "that matches one of the brain's rows is answered without the wake word too (only unknown sentences need it)")
    ap.add_argument("--wake-window", type=float, default=15.0, help="seconds after a wake word or an answer during which Q answers without the wake word again (default 15)")
    ap.add_argument("--speak", help="with --brain: speak the replies. voicetut[:Speaker] (local Egyptian, e.g. voicetut:Hassan; names: Ahmed, Ali, Hassan, Karim, Mahmoud, Mohammed, Mostafa, Ramy, Shaker, Tareq, Yehia, Youssef, Hadeer, Hanan, ...), munsit[:Voice] (cloud, e.g. munsit:Fares), piper[:voice]")
    ap.add_argument("--tts-device", default=None, help="for --speak voicetut: cuda (default) or cpu; use cpu if the GPU is full")
    ap.add_argument("--tts-steps", type=int, default=32, help="for --speak voicetut: diffusion steps (16 = faster, 32 = default quality)")
    ap.add_argument("--robot", metavar="IP", help="use the Yanshee's microphone (and, with --speak, its speakers) instead of the browser's; this PC still runs the models")
    ap.add_argument("--robot-user", default=None, help="ssh user on the robot (default pi)")
    ap.add_argument("--robot-password", default=None, help="ssh password on the robot (default: YANSHEE_PASSWORD or the factory one)")
    ap.add_argument("--robot-volume", type=int, default=100, help="the robot's speaker volume 0-100 at start (default 100 = max; set through its REST API only if it differs; the page has a slider too)")
    ap.add_argument("--robot-tail", type=float, default=0.6, help="seconds the robot's microphone stays muted after Q finishes talking")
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
    a = ap.parse_args()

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
        robot = RobotAudio(a.robot, sink=hub.audio.put, tail=a.robot_tail, **kw)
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
        print("Q brain: %d answers from %s%s" % (brain["n"], os.path.basename(a.brain), "" if a.no_wake else "; answers only after the wake word (%s), %.0f s follow-up window" % (brain["wake_title"].split(" · ")[1], a.wake_window)))
        model_label += "  ·  Q brain: " + os.path.basename(a.brain) + ("" if a.no_wake else "  ·  wake: " + brain["wake_title"].split(" · ")[1])
    tts = None
    if a.speak:
        if not brain:
            sys.exit("--speak needs --brain (there is nothing to say without the Q brain)")
        tts = make_tts(a.speak, device=a.tts_device, steps=a.tts_steps)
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
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(hub))
    srv.daemon_threads = True
    print("ready: open http://127.0.0.1:%d in Edge or Chrome and %s  (Ctrl-C here to quit)" % (a.port, "watch (the robot is listening already)" if robot is not None else "press Start"), flush=True)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        srv.server_close()
        if log:
            log.close()
        if hub.tv is not None:               # before the robot link closes: in robot mode the TV is switched off over that link
            hub.tv.close()
        if robot is not None:
            robot.close()
        if hub.gestures is not None:
            hub.gestures.close()
        if tts is not None and hasattr(tts, "close"):
            tts.close()


if __name__ == "__main__":
    main()
