# Q on Yanshee — brain, voice and speech tests

Experiments for putting "Q", Cube Consultants' company AI, on a UBTech Yanshee robot, plus the laptop tooling
built around it. Private: `Q_Brain_Brief_Yanshee.md` / `.pdf` contain an internal section (Part 2).

## What is here

| Path | What it does |
|---|---|
| `q_yanshee.py` | The Q "brain": keyword matching over the speech-ready table in `Q_Brain_Brief_Yanshee.md`. No LLM, no network. Runs on the robot (robot TTS/ASR via YanAPI) or on a laptop (`--text`, `--mic`, Piper voice). |
| `Q_Brain_Brief_Yanshee.md` | The knowledge file Q answers from (public Part 1, internal Part 2 behind `--internal`). |
| `Q_Brain_Brief_Yanshee_ar.md` | The same brain in Arabic: Egyptian keywords and spoken Egyptian answers; `q_yanshee.py --md Q_Brain_Brief_Yanshee_ar.md` (Arabic matching by word stems, one-letter slips allowed, see [How the brain matches](#how-the-brain-matches-a-question)). |
| `asr/live_arabic_web.py` | Live Egyptian-Arabic speech-to-text in the browser. `--model whisper|cohere|munsit` picks the recogniser; `--brain Q_Brain_Brief_Yanshee_ar.md` turns it into Q: a question addressed with the wake word "يا كيو" (or a follow-up within 15 s) is answered in Egyptian Arabic as text, the rest is shown as "not for Q" (`--no-wake` answers everything, `--wake-window` changes the 15 s); `--speak voicetut:Hassan` (local) or `--speak munsit:Fares` (cloud) also speaks the answer in the browser, muting the microphone while Q talks. |
| `asr/backends.py` | The three recognisers behind one interface (Whisper + adapter, Cohere + Sygma in bfloat16, Munsit cloud). |
| `asr/tts_backends.py` | The voices behind one interface: `voicetut[:Speaker]` (VoiceTut-TTS, local Egyptian, 19 speakers: 12 male, 7 female), `munsit[:Voice]` (Munsit Faseeh cloud TTS, Fusha/Gulf voices only), `piper[:voice]` (offline baseline). `python3 asr/tts_backends.py voicetut:Hassan "النص" out.wav` makes a file. |
| `asr/robot_audio.py` | The Yanshee's microphone and speakers over the network for the live pipeline (`live_arabic_web.py --robot IP`): ssh to the robot, `arecord` streams its mic to the PC, a small player on the Pi sounds Q's replies, mic gated while Q talks. Also `--record`, `--play`, `--latency`, `--volume` on their own. |
| `asr/voicetut_worker.py` | VoiceTut runs in its own virtual environment (it needs transformers 5); this worker is started by `tts_backends.py` and streams sentences back over a pipe. |
| `scripts/setup_voicetut.sh` | Creates `~/.venvs/voicetut` (OmniVoice + voicetut-tts, sharing the laptop's CUDA PyTorch) and fetches the 2.5 GB model. |
| `asr/tts_samples/` | The same Q greeting spoken by every voice tested (listen before choosing). |
| `asr/live_arabic.py` | Same pipeline in the terminal (`--mic` or `--wav file`). Shares Silero VAD, the denoiser and the transcriber with the web version. |
| `asr/denoise.py` | High-pass + spectral gate used before Whisper. |
| `asr/test_arabic_whisper.py` | Batch comparison of Whisper large-v3 with and without the Arabic adapter on `asr/clips/`. |
| `asr/clips/` | Short synthetic Arabic/English test sentences with reference text. |
| `asr/eval_casablanca_egypt.py` | Egyptian-dialect benchmark: scores ASR systems on the Casablanca Egypt test set (846 clips, 1.02 h) with the Open Universal Arabic ASR Leaderboard normalisation. Systems: `whisper`, `whisper-adapter`, `cohere-greedy`, `cohere-beam8`, `cohere-sygma`, `cloud:<provider>`. |
| `asr/sygma/` | Vendored Sygma decoding (Apache-2.0) and Cohere's model code for `CohereLabs/cohere-transcribe-arabic-07-2026` (gated: accept its terms on Hugging Face, then log in). |
| `asr/cloud_asr.py` | Cloud speech-to-text adapters (OpenAI, ElevenLabs, Deepgram, Azure, Google) with keys from the environment or a git-ignored `.env`. |
| `asr/elevenlabs_transcribe.py` | `python3 asr/elevenlabs_transcribe.py file.m4a` prints the ElevenLabs transcript of any audio file. |
| `asr/results/casablanca_egypt/` | Per-clip predictions and summaries from the benchmark runs below. |
| `asr/clips_fabhaus30/`, `asr/results/fabhaus30/` | Second Egyptian test set (30 clips from `fabhaus/masri_audio_transcription`, MIT) and its results; `--dataset fabhaus30`. |
| `asr/compare_sets.py` | Prints every system on both 30-clip sets side by side. |
| `q_tv.py` | The TV layer: finds a TV on the network by itself at start and casts a reply row's video or image to it over DLNA while Q speaks. Standard library only, Python 3.5+. Used by `q_yanshee.py` and `live_arabic_web.py`; on its own: `python3 q_tv.py --scan`. See [TV layer](#tv-layer). |
| `tests/` | `test_gestures.py` (the gesture layer against the fake robot), `test_tv_wake.py` and `test_tv_robot.py` (the TV layer's wake, switch-off and robot mode with a recorded command runner): `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests` |
| `tv_media/` | The files the TV column of the brain can show (`welcome.mp4` is the greeting's welcome animation, `welcome.png` its still). |
| `q_gestures.py` | The gesture layer: the robot waves, bows, turns its head and lifts its hands while Q speaks, through its REST API (upper body only, never the legs). Standard library only, Python 3.5+. Used by `live_arabic_web.py --robot`; on its own against a fake robot: `python3 q_gestures.py --robot 127.0.0.1:9191 wave`. See [Gestures](#gestures). |
| `tests/test_gestures.py` | pytest for the gesture layer against `yanshee_sim/tests/fake_robot.py` (started on a free port; no robot). |
| `scripts/build_tv_media.py` | Turns an image (AVIF, PNG, JPG, ...) into a TV-ready 1920x1080 H.264 video with a fade in, slow zoom and fade out. |
| `scripts/download_models.sh` | Fetches the Piper voices and Vosk models that are not in git. |

## Setup (laptop)

```bash
pip install --user -r requirements.txt      # torch first, from pytorch.org, for your CUDA
scripts/download_models.sh                  # Piper voices + Vosk models (~570 MB)
sudo apt install espeak                     # optional fallback voice
sudo apt install sshpass                    # for --robot (ssh to the Yanshee's Raspberry Pi)
scripts/setup_voicetut.sh                   # optional: VoiceTut Egyptian voice in its own venv (~/.venvs/voicetut) + 2.5 GB model
sudo apt install ffmpeg                     # only to make TV videos (scripts/build_tv_media.py, Pillow: AVIF needs a recent one, 11.3 here); the TV layer itself needs nothing
```

## Run

```bash
python3 q_yanshee.py --selftest             # check the keyword brain
python3 q_yanshee.py --text                 # type questions, Q answers with the Piper voice
python3 q_yanshee.py --md Q_Brain_Brief_Yanshee_ar.md --text --voice none   # silent typed test: replies printed only (TV still found and used)
python3 q_yanshee.py --mic                  # laptop microphone (offline Vosk) + Piper voice
python3 q_yanshee.py --ip 192.168.x.x       # drive a Yanshee over the network (needs YanAPI.py next to the script)

python3 asr/live_arabic_web.py              # then open http://127.0.0.1:8765 and press Start
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md   # say "يا كيو ..." in Egyptian, Q replies in Arabic text (--no-wake: answer everything)
#   a sentence that matches one of the brain's rows (e.g. "مين مؤسس الشركة؟") is answered without the wake word too; only sentences
#   the brain has no row for need "يا كيو" or the 15 s follow-up window (--strict-wake: the plain wake-word rule, as before 1 Dec 2026)
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan   # ... and in an Egyptian voice (local)
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak munsit:Fares    # ... cloud voice (Fusha; needs MUNSIT_API_KEY)
python3 q_yanshee.py --md Q_Brain_Brief_Yanshee_ar.md --text --voice voicetut:Hassan   # keyboard in, Egyptian voice out through the speakers
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan --robot 192.168.89.99   # the robot's own mic and speakers (volume slider on the page); this PC runs the models
#   ^ the show configuration. With --brain and --robot the TV layer runs on the robot: nothing happens at start; the first reply with a
#   video wakes the TV (15-25 s) and casts, 90 s of idle switches it off (--tv-off-after), so does Ctrl-C. --tv-via laptop casts from here.;
#     with --robot the gesture layer is on too: the robot waves at a greeting, bows at a goodbye, turns its head and lifts its hands while it talks (--gesture off)
python3 asr/live_arabic.py --wav clip.m4a   # transcribe a recording through the live pipeline
python3 asr/test_arabic_whisper.py asr/clips cuda
```

## TV layer

When Q answers with a row that has a TV action, the video or image shows on a TV in the room at the same time as the
voice. Example: say "هاي كيو" or "hi" and the welcome animation (`tv_media/welcome.mp4`) plays on the TV while Q greets you.
It is on by default whenever a brain is loaded (`q_yanshee.py`, `live_arabic_web.py --brain ...`); nothing to type.

Nothing is woken at start: the TV (in network standby between visitors) is woken by the first reply that needs it,
which takes 15-25 s on the office set, so that first video starts late; afterwards casts are immediate. After 90 s
with no TV action and nothing playing (`--tv-off-after`), and when Q exits, the TV is switched off again.

### Who drives the TV: the robot or the laptop (`--tv-via`)

| Mode | When | What happens |
|---|---|---|
| `robot` | default with `--robot IP` (`live_arabic_web.py`) | The **Yanshee** wakes the TV, serves the video and controls the TV. At start `q_tv.py` and `tv_media/` are copied to the Pi (`/home/pi/q_tv.py`, `/home/pi/tv_media/`, only files whose md5 changed, 2-3 MB, over the audio link's multiplexed ssh). No scan, no local HTTP server. Each TV action is a command on the Pi (below). The robot wakes the TV with **its own pairing** (`~/.tv-token` on the Pi, client "YansheeRobot", made with `rcast.py --pair`). If the copy fails (robot unreachable) one warning is printed and the laptop mode is used. |
| `laptop` | default without `--robot`, and `q_yanshee.py` | This machine finds the TV at start (below), serves the files on port 8809 and talks to the TV. The original mode; `--tv-via laptop` forces it with `--robot` too. |

What the robot runs (user `pi`, passwordless `sudo`; a plain background process on the Pi dies with the ssh session,
so a cast is a transient systemd unit):

```bash
# cast (the previous cast is stopped first; the unit serves the file until the TV has played it, then exits)
sudo -n systemctl stop q-tv-cast; sudo -n systemctl reset-failed q-tv-cast
sudo -n systemd-run --unit=q-tv-cast --uid=pi --setenv=HOME=/home/pi /bin/sh -c 'exec python3 -u /home/pi/q_tv.py welcome.mp4 --tv-media /home/pi/tv_media --wait 90 [--tv X] > /home/pi/q_tv.log 2>&1'
# stop                                      # off (power key only if the TV is on)
sudo -n systemctl stop q-tv-cast; python3 /home/pi/q_tv.py stop --no-wake --wait 15 --tv-media /home/pi/tv_media
sudo -n systemctl stop q-tv-cast; python3 /home/pi/q_tv.py off
# while a cast runs, every few seconds (its log lines are printed here as "tv (robot): ...")
systemctl is-active q-tv-cast; cat /home/pi/q_tv.log
```

On the Pi, `q_tv.py FILE` tries the TV it used last (`~/.cache/q_tv/last_tv.json`, seeded from the laptop's at the
first start), else scans the LAN; a TV in standby is woken with the power key; the file is cast as soon as the player
answers. The laptop prints what happened: `tv (robot): waking the TV and casting welcome.mp4 (the set takes 15-25 s to
come on, so the video starts late)`, the robot's own lines (`tv (robot): TV connected: ...`), `tv (robot): switched off
after 90 s idle`. Python 3.5 and the standard library only, as everything in `q_tv.py` (the Pi has nothing else).

### What happens at start (laptop mode)

1. The TV search runs in the background, while the speech model loads, so it never delays Q.
2. It tries the TV used last time first (saved in `~/.cache/q_tv/last_tv.json`): reconnects in under a second.
3. Otherwise it scans every real network interface (Wi-Fi, Ethernet; docker, VPN and loopback are skipped) three ways:
   SSDP multicast search for DLNA renderers, an SSDP search sent to every host of the subnet (for networks that drop
   multicast between clients), and a probe of Samsung's renderer port 9197 on every host (some Samsung TVs, such as the
   Q80BA, do not answer SSDP at all). About 7 s on a /24 network. Every device that can play a URL (UPnP AVTransport)
   counts; TVs come first.
4. Found: `TV connected: Samsung Q80BA 55 TV ... at 192.168.1.6`, and the live page shows "📺 TV: ...".
5. Not found but a Samsung TV answers its remote-control port: `tv: 192.168.89.9 is in standby; it is woken (power key)
   when a reply first needs it` (the page shows this too); the first video is queued, the TV woken, and the video cast
   as soon as the player answers.
6. Not found at all: one `WARNING: could not find a TV ...` (the page shows ⚠️), a new search every 30 s, and Q keeps
   listening, answering and speaking as normal. A TV switched on later is picked up; a TV that stops answering is
   dropped, with a warning, and searched for again.

Casting uses the method proven in `yanshee_sim/tv_cast`: this machine serves the file over HTTP (port 8809) and tells
the TV's renderer to play that URL (UPnP `SetAVTransportURI` + `Play`). Asking for the same file again within 20 s
does not restart it.

### Waking the TV

A Samsung TV in network standby keeps its remote-control API up (ports 8001/8002) while its video player (port 9197)
is down, so a scan sees nothing to cast to. Q therefore wakes the TV it used last time (or the `--tv IP`) when a reply
first needs it: the POWER key over that API, the way the robot's own caster does it (`yanshee_sim/tv_cast`, proven on
the office set, where Wake-on-LAN is ignored), plus a Wake-on-LAN packet to the TV's MAC as a fallback. The power key
needs one pairing per machine, approved on the TV's screen (in robot mode the robot's `~/.tv-token` is used; nothing
to do on the laptop):

```bash
python3 q_tv.py --pair                 # only if not paired yet: the TV on, approve "YansheeQ" on the screen (not needed here: this laptop is paired as "ClaudeRemote" via tv-open, the robot as "YansheeRobot" via its caster; both tokens are used with their own names)
python3 q_tv.py --wake                 # try it: wakes the last TV used and reports
```

The token is read from `~/.cache/q_tv/<ip>.token`, `~/.config/tv-open/<ip>.token` (the laptop's existing pairing) or the robot's `~/.tv-token`; a TV whose DHCP address changed keeps its pairing, so tokens filed under other addresses are tried too and refiled under the new one. A standby TV does not answer the renderer scan at all, so when nothing is found Q also sweeps the LAN for Samsung's remote-control port (8001) and wakes what it finds. Verified on the office set on 1 Dec 2026: in standby at a new address, on within 20 s. Nothing is woken at start;
whenever a reply needs the TV and it is in standby, Q wakes it and casts as soon as the player answers, about 15-25 s
on the office set (the note says so: `tv: waking the TV and casting welcome.mp4 (... the video starts late)`).
`--tv-wake off` (both `q_yanshee.py` and `live_arabic_web.py`) or `q_tv.py --no-wake` turns this off. A TV switched
off at the wall cannot be woken by anything.

### Switching the TV off

KEY_POWER toggles, so it is never sent blindly: `q_tv.py off` (and `q_tv.tv_off`) sends it only when the TV's player
port 9197 answers, with the same pairing tokens as the wake, and waits for the port to close. Q sends it after
`--tv-off-after` seconds (default 90) with no TV action and no video playing (a `loop` video never counts as idle), and
at exit (Ctrl-C / `close()`), in both modes: `tv (robot): switched off after 90 s idle`. `--tv-off-after 0`: Q never
switches the TV off (a running cast is still stopped at exit). A TV Q has not used is left alone.

### Adding a TV action to an answer

The quick-answer table in `Q_Brain_Brief_Yanshee_ar.md` has a fourth column, **التلفزيون (TV)**. Put one of these in a row:

| Cell | What the TV does when Q answers with that row |
|---|---|
| `welcome.mp4` | plays the file once |
| `welcome.mp4 loop` | plays it and starts it again whenever it ends, until another row's action replaces it |
| `stop` | stops whatever is playing |
| `off` | switches the TV off (only if it is on; the next video wakes it again) |
| (empty) | nothing; the TV stays as it is |

```markdown
| الكلمات المفتاحية | السؤال | الرد (يُقال كما هو) | التلفزيون (TV) |
|---|---|---|---|
| اهلا, ازيك, ..., هاي, مرحبا, hi, hello | Greeting · تحية | أهلاً وسهلاً! أنا كيو ... | welcome.mp4 |
| كيوب ايه, ايه هي كيوب, ... | What is Cube? · ما هي كيوب | كيوب للاستشارات شركة ... | cube_intro.mp4 |
| شكرا, مع السلامه, باي, ... | Closing · ختام | العفو! ... | stop |
```

Files are looked up in `tv_media/` next to the brain file (or `--tv-media DIR`). Only the file name goes in the cell.
Tables without the fourth column (the English brain) work as before. The wake word on its own ("يا كيو") has no TV
action; a wake word that is a greeting ("هاي كيو", "hello Q") counts as the greeting row.

### Making media for the TV

* **Video is the dependable path**: H.264 MP4, 1920x1080 (what the Samsung TVs play reliably over DLNA).
  Images (`.jpg`, `.png`) work too, but the TV's photo viewer can get stuck after repeated pushes.
* From an image (any format Pillow reads, AVIF included):

  ```bash
  python3 scripts/build_tv_media.py picture.avif --out tv_media/welcome.mp4    # 12 s: fade in, slow zoom, fade out
  python3 scripts/build_tv_media.py logo.png --out tv_media/logo.mp4 --secs 8 --bg white --fill 0.6
  ```

  It also writes a 1920x1080 still next to the video (same name, `.png`). Needs Pillow and ffmpeg (laptop).
* Your own clips: re-encode anything unusual first, e.g.
  `ffmpeg -i in.mov -vf scale=1920:1080 -c:v libx264 -pix_fmt yuv420p -movflags +faststart tv_media/clip.mp4`.

### Options (both `q_yanshee.py` and `live_arabic_web.py`)

| Option | Meaning |
|---|---|
| `--tv auto` | default: the last TV used, else the first TV found |
| `--tv 192.168.1.6` | that TV only |
| `--tv Q80` | the TV whose name contains this text (when several are found; the start-up line lists the others) |
| `--tv off` | no TV layer |
| `--tv-via auto` | `live_arabic_web.py` only: `robot` (the Yanshee drives the TV; default with `--robot`) or `laptop` (this machine does; default otherwise) |
| `--tv-off-after 90` | switch the TV off after this many seconds with no TV action and nothing playing, and at exit; `0` = never |
| `--tv-media DIR` | folder with the TV files (default `tv_media/` next to the brain file; copied to `/home/pi/tv_media/` in robot mode) |
| `--tv-port 8809` | laptop mode: port this machine serves the files on |
| `--tv-rescan 30` | laptop mode: seconds between searches while no TV is found |
| `--tv-wake on` | default: wake the TV from standby when a reply first needs it (power key: the robot's pairing in robot mode, `q_tv.py --pair` / the tv-open pairing on the laptop; Wake-on-LAN fallback); `off` never tries |

### On its own

```bash
python3 q_tv.py --scan                          # list the TVs (DLNA renderers) on the network
python3 q_tv.py tv_media/welcome.mp4            # find a TV (wake it if it is in standby) and play the file once
python3 q_tv.py --tv 192.168.1.6 stop           # stop playback on that TV
python3 q_tv.py off                             # switch the last TV used off (nothing is sent if it is off already)
ssh pi@ROBOT 'python3 /home/pi/q_tv.py welcome.mp4 --tv-media /home/pi/tv_media'   # the same from the robot, once Q has copied the files there
```

### If the TV shows nothing

* **First cast from a new laptop to a Samsung**: the TV may ask on screen whether to allow this device; press
  **Allow** on the remote (asked once per device). Until then it answers with UPnP error 705 "Transport is locked";
  Q stops the TV, retries once, and then logs that hint.
* **No TV found**: the TV must be on (not in deep standby) and on the same network as this machine. `q_tv.py --scan`
  shows what is visible. The warning lists any renderers it did see, in case the name given with `--tv` does not match.
* **The TV fetches nothing**: the TV downloads the file from this machine on port 8809, so a firewall must allow that
  port from the local network (`--tv-port` to use another one).
* **Stuck photo viewer**: change the TV's source or press Home, then greet Q again. Prefer video files.
* **Robot mode, nothing shows**: the laptop prints the robot's log lines (`tv (robot): ...`); the full log is
  `/home/pi/q_tv.log` on the Pi and `systemctl status q-tv-cast` shows the unit. Needs passwordless `sudo` for `pi`
  (the Yanshee has it), the robot's pairing `~/.tv-token` on the Pi (`tv (robot): tv: ... not paired` otherwise: run
  `python3 ~/rcast.py --pair --tv auto` on the Pi with the TV on and approve the prompt), and the TV allowing the robot
  as a DLNA device (asked once on the TV's screen; done on 9 Nov 2026 for the office set). The first cast after a
  standby waits for the TV to come on (15-25 s); a first cast from a robot that never saw the TV also scans the LAN
  (another 10-20 s on the Pi). Casting from the laptop instead: `--tv-via laptop`.
* Miracast / screen mirroring and the TV's built-in browser do not work for this; see `yanshee_sim/tv_cast/README.md`.

## Gestures

The robot moves while Q speaks, the way the TV shows a video while Q speaks: `q_gestures.py`, built like `q_tv.py`
(a class started once from `live_arabic_web.py`, one `act()` per reply, `stop()` when the voice ends; standard
library only, Python 3.5+). It is on by default whenever `--robot IP` is given with a brain: the robot's REST API
(YanAPI, port 9090, the same IP) plays its built-in motions and moves its head and arm servos.

### What happens

| The reply | What the robot does |
|---|---|
| a greeting row (`Greeting · تحية`) | its own **wave** built-in, both hands |
| a thanks / goodbye row (`Closing · ختام`) | its own **bow** built-in |
| the wake reply ("يا كيو" alone) | a short look toward the listener: one small head turn and back |
| every other row, and the fallback | small **head turns** as if scanning the audience, plus a subtle lift of both forearms; paced to the reply (0.45 s per word, 2.5-20 s) |

Every gesture ends the same way, whether the voice finished, STOP was pressed or a new reply replaced it: the six arm
servos and the head go back to the **standing rest pose** (`REST_POSE` in `q_gestures.py`: RightShoulderRoll 90,
RightShoulderFlex 140, RightElbowFlex 165, LeftShoulderRoll 90, LeftShoulderFlex 40, LeftElbowFlex 15, NeckLR 90, copied
from `RESET_POSE` in `yanshee_sim/yanshee_sim/servos.py`) in one smooth servo command of 0.7 s. A built-in still playing
(wave, bow) is left to finish first: the motion state is polled (at most 20 s) and the arms are lowered once it says
idle, never while it runs. The legs are never part of it (the robot's own `reset` built-in would move them too, so it is
not used for this). The `talk` lift is an absolute target above that rest pose, not an offset from a pose read off the
robot, so a gesture interrupted while its arms were still coming down cannot hand the raised arms on to the next one.

* The gesture starts with the reply (before the voice is synthesised) and ends when the audio has finished sounding
  on the robot: the speaker thread knows when the last chunk ends and schedules the stop for that moment. STOP on the
  page stops it too.
* A built-in that has started plays to its end (a few seconds; the robot's own motions end standing in the reset pose,
  stopping a bow half-way would leave it leaning), then the arms and head are moved to the rest pose. Only
  `stop(hard=True)` freezes a motion where it is (the arms are still lowered afterwards).
* A new reply replaces the gesture (arms down and head back to centre first), one gesture at a time.
* The page shows a short `🤖 gesture: wave both (greeting)` note; the terminal prints the same line.
* Nothing blocks the pipeline: `act()` returns at once and the REST calls run in a background thread with a 2 s
  timeout. An unreachable robot is logged once (`gestures: no answer from the robot ...`) and Q keeps talking.

### The safety rule

Only the upper body, never the legs: whatever the table says, the layer sends
* built-in motions from an allow-list: the parametric `wave`, `raise`, `stretch`, `come on`, `head`, `bow`, `reset`
  and, from this robot's own motion list, `RaiseRightHand`, `Hug`, `Victory`, `Reset`, `reset_without_head` and the
  v2 layered hand/head motions (`H_Wave_R`, `H_Rise_B`, `H_Bec_L`, `Hd_Wacth_F`, `Hd_SwivelH`, ...). All of them keep
  the feet planted; `bow` is the one that bends at the hips (and comes back up).
* servo moves of `NeckLR` (clamped 45-135, 90 = centre) and the six arm servos only; a leg servo in a command is
  dropped before it is sent.
* nothing at all while the robot is already playing a motion (`GET /v1/motions` says `run`: the app, a dance, the
  previous gesture): the gesture is skipped with a log line, never stacked.

Walking, turning, stepping, crouch, bend, football, fight, get-up, push-up, dances and system motions (`Shutdown`,
`calibration`, ...) are refused: `gesture: wave both (greeting) ('TurnLeft' refused: not an upper-body motion; default used)`.

### Choosing a gesture per answer: the fifth column

The quick-answer table may have a fifth column, **الحركة (Gesture)**, after the TV column. Rows without it (or with
an empty cell / `-`) get the default above.

| Cell | Gesture |
|---|---|
| `wave`, `wave right`, `wave left` | the wave built-in (`both` when no side is given) |
| `bow` | the bow |
| `raise`, `stretch`, `beckon` (= `come on`), `hug`, `victory` | those built-ins (`both` hands by default) |
| `head left` / `head right` / `head forward` | the robot's own head built-in |
| `RaiseRightHand`, `H_Wave_R`, `Hd_SwivelH`, ... | any allowed name from the robot's motion list, as spelt there |
| `... x2` | repeat count (1-5), e.g. `wave right x2` |
| `talk` | the default head turns + hands, whatever the row kind |
| `look` | one short head turn and back |
| `none` (or `لا`) | no gesture for this row |

```markdown
| الكلمات المفتاحية | السؤال | الرد (يُقال كما هو) | التلفزيون (TV) | الحركة (Gesture) |
|---|---|---|---|---|
| اهلا, ازيك, ..., hi, hello | Greeting · تحية | أهلاً وسهلاً! أنا كيو ... | welcome.mp4 | wave |
| كيوب ايه, ايه هي كيوب, ... | What is Cube? · ما هي كيوب | كيوب للاستشارات شركة ... | cube_intro.mp4 | talk |
| شكرا, مع السلامه, باي, ... | Closing · ختام | العفو! ... | stop | bow |
```

`q_yanshee.py` reads the column (`gesture_cell(title, rules)`, like `tv_cell`); four-column tables keep working.

### Options (`live_arabic_web.py`)

| Option | Meaning |
|---|---|
| `--gesture auto` | default: the `--robot` IP; no `--robot`, no gestures |
| `--gesture off` | no gesture layer |
| `--gesture 127.0.0.1:9191` | another REST address, e.g. the fake robot, to watch the layer without the robot |

The show command is unchanged; the robot moves because `--robot` is there:

```bash
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan --robot 192.168.89.99
python3 asr/live_arabic_web.py ... --robot 192.168.89.99 --gesture off      # voice through the robot, no movement
```

### Testing with the fake robot (no hardware)

`yanshee_sim/tests/fake_robot.py` is a stdlib Yanshee REST server that accepts motions (3 s each) and servo
commands and reports their state. The pytest starts it by itself on a free port (looked for in `../yanshee_sim`
next to this repo, or `FAKE_ROBOT=/path/to/fake_robot.py`):

```bash
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest tests/test_gestures.py -v
```

It covers: a greeting plays `wave` and ends in the rest pose with NeckLR at 90 (arms raised beforehand, nothing sent
while the wave plays); a default reply turns the head and comes back to 90 with no leg servo touched and no motion
played; a `talk` gesture interrupted twice while its arms are up still ends in the rest pose; nothing is sent while a
motion is playing; `stop()` ends the head turns promptly, and during a built-in waits for it and then lowers the arms;
`stop(hard=True)` stops a running motion; a new reply replaces the gesture; a motion without a direction (`bow`, `Hug`)
is sent without a `direction` key; a dead robot never raises and is logged once; every leg motion of the real motion
list is refused. By hand:

```bash
cd ../yanshee_sim && python3 tests/fake_robot.py --port 9191        # terminal 1
python3 q_gestures.py --robot 127.0.0.1:9191 --title "Greeting · تحية"             # terminal 2: wave
python3 q_gestures.py --robot 127.0.0.1:9191 --text "a reply of about ten words to talk through"
python3 q_gestures.py --robot 127.0.0.1:9191 TurnLeft                               # refused, default used
curl -s http://127.0.0.1:9191/v1/motions                                            # what the fake robot is playing
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --gesture 127.0.0.1:9191   # the whole pipeline, browser mic, fake robot
```

### With the real robot: what to watch

* The robot must stand on its feet with room for both arms (the wave and the bow move the arms out and up); do not
  run it hanging from its stand with the arms blocked.
* First time: watch one greeting, one goodbye and one ordinary answer, and where the arms end after each. They should
  come down to the standing pose in under a second after the voice stops (and after the wave/bow has finished). If the
  robot's own standing pose differs from `REST_POSE` (compare `GET /v1/servos/angles` after its `reset` built-in), the
  arms will visibly settle to a slightly different pose at the end of every reply: change the numbers in
  `q_gestures.py` (and in `yanshee_sim/yanshee_sim/servos.py`, the source). The size of the forearm lift (22-30
  degrees above that pose) is worth a look too.
* `gesture ...: arms not lowered, the robot is still playing ...` in the terminal means a motion was still running 20 s
  after the gesture ended (the app or a dance started meanwhile): the arms are left as they are rather than fighting it.
* Motions without a direction (`bow`, `Hug`, `RaiseRightHand`, `reset`, the `H_*`/`Hd_*` names) are sent without a
  `direction` key: the robot answered `HTTP 400` to `"direction": ""` (the goodbye bow failed that way on 1 Dec 2026
  while the wave, which has a direction, played). `wave`, `raise`, `stretch`, `come on` and `head` keep theirs.
* `bow` is the only built-in that bends at the hips; replace it with `wave` or `none` in the Closing row's fifth column
  if the exhibition floor is uneven.
* The robot refuses motions below 30 % battery (code 6): the terminal then shows `gestures: the robot refused ...`
  once, and the voice goes on without movement.
* The layered `H_*`/`Hd_*` names are sent with `"version": "v2"`; only `wave` (both) has been played on this robot
  through the REST API so far (recorded in `yanshee_sim`). The first use of another name is a test.

## Egyptian-dialect benchmark (Casablanca / Egypt / test, 846 clips, 1.02 h)

| System | WER | CER | Time on an RTX 4060 | Breakdowns |
|---|---|---|---|---|
| Cohere transcribe-arabic + Sygma decoding | **26.95%** | **11.99%** | 120 s | 0 |
| Cohere transcribe-arabic, plain 8-beam | 27.43% | 13.00% | 119 s | 1 |
| Cohere transcribe-arabic, greedy | 28.32% | 13.22% | 77 s | 8 |
| Whisper-large-v3 + Egyptian LoRA adapter | 45.91% | 21.94% | 557 s | 3 |
| Whisper-large-v3 | 46.05% | 22.37% | 535 s | 4 |

ElevenLabs Scribe on the first 3 clips only (free-plan quota): WER 25.8%, CER 14.6%, versus 35.5% / 30.0% for
Cohere + Sygma on the same 3 clips. Run the Cohere variants in separate processes: two loaded models exceed 8 GB.

```bash
python3 asr/eval_casablanca_egypt.py --systems whisper
python3 asr/eval_casablanca_egypt.py --systems cohere-sygma
python3 asr/eval_casablanca_egypt.py --systems cloud:elevenlabs --limit 3   # cloud runs are cached per clip
```

## Notes

* Whisper large-v3 needs about 3 GB of VRAM in fp16 (5 GB peak while merging the adapter). The adapter
  (`MohamedAhmedAE/Whisper-large-V3-Arabic`) is a light fine-tune; on standard-Arabic test clips its output
  equals the base model.
* On the development laptop (HP Victus, Linux) the internal mic is only usable through the browser's processing,
  which is why the web version captures audio in the browser. A headset gives far better results than the built-in mic.
* Robot side, still open: `q_yanshee.py` calls the Yanshee's `sync_do_voice_asr` (a chatbot endpoint) and should
  use the dictation functions (`sync_do_voice_iat` / `get_voice_iat`); on the robot the SDK import is
  `from YansheeRobot import YanAPI`. Both Yanshee speech services are Chinese cloud services.

## The voice and punctuation

Every reply is cleaned before a voice says it (`q_yanshee.for_speech`, applied by `make_tts` and by the robot-side
`speak()`): question and exclamation marks, Latin and Arabic (`? ! ؟`), become full stops, markdown and bracket
characters are dropped, repeated punctuation collapses. VoiceTut, Munsit and the robot's own TTS turned `!` and `?`
into odd noises (1 Dec 2026). The written reply on the page and in the logs keeps its punctuation, so the brain file
can stay as written.

## How the brain matches a question

`q_yanshee.best_answer` (used by `--text`, `--mic`, the robot loop and `live_arabic_web.py --brain`) no longer needs a
keyword to appear literally. Since 1 Dec 2026:

* **Stems.** Every word of the question and of the keyword cells is normalised (hamza, ة, ى, diacritics, digits) and
  stemmed: one prefix (و ف ب ل ك ال, وال بال لل) and up to two suffixes (كوا ها هم كم نا ني ين ون ات ي ه ت ك) go, never
  below 3 letters. So `مكتبكم`, `المكتب`, `مكاتبكم` all reach the keyword `مكتب`; `رسالتكم` and `الرساله` meet at `رسال`.
  (`الفين` is kept whole: it is 2000 in speech, not ال + فين.)
* **One-letter slips.** A question word may differ from a keyword stem by one letter when both have 4+ letters:
  any one change for 5+ letters (`استديو`, `السعوديا`), only an inserted or dropped letter for 4-letter words (`مكتب` ~
  `مكاتب`, but `تراث` is not `تراب`), never in numbers (`2030` is not `2050`). Such a hit counts 0.8 of an exact one;
  a question word that merely begins with a 4+ letter keyword stem counts 0.9.
* **Phrases and the score.** A keyword cell is a comma-separated list of phrases; inside a phrase `أ/ب/ج` lists
  alternatives for one word (`مين اسس/عمل/بدا كيوب/الشركه`). Each phrase is scored by the share of it that the question
  covers: a content word weighs 1 (0.7 when two rows use it, 0.5 when more, so `كيوب`/`الشركه` decide less than
  `رؤيه`), a question word (`مين ايه فين كام امتى ازاي ليه`, who/what/where...) 0.6 and is required, any other function
  word (`اللي`, `دي`, `the`) 0.6. A phrase counts only if a content word was found; phrases of function words only
  (`انت مين`, `فين`, `who are you`) must occur whole and in order. The row's score is its best phrase; ties go to the
  row that covers more of the question, then to the earlier row.
* **Threshold.** A row needs a phrase score of at least **0.7** (`MIN_SCORE`): both words of a two-word phrase, two of
  three content words, a single-word keyword exactly or one letter off. Below that Q gives the fallback, and because
  `addressed_enough()` answers a non-fallback match without the wake word, this is what keeps room chatter unanswered
  (`python3 q_yanshee.py --md Q_Brain_Brief_Yanshee_ar.md --selftest` has 15 chatter sentences that must stay fallback).
* **Guard row.** The prices / safety / projects row still wins whenever one of its phrases is present with exact
  stems (no one-letter slips there), before any scoring.
* `--text` prints the chosen row with its score; `q_yanshee.explain(question, rules)` lists every row's score when a
  sentence lands on the wrong row, and the fix is normally a phrase in the table, not code. Known weak spots: the bare
  keywords `فين` and `مكتب` (kept from the original table) make Q answer any "where is X" / "the office" sentence.
