# Q on Yanshee — brain, voice and speech tests

Experiments for putting "Q", Cube Consultants' company AI, on a UBTech Yanshee robot, plus the laptop tooling
built around it. Private: `Q_Brain_Brief_Yanshee.md` / `.pdf` contain an internal section (Part 2).

## What is here

| Path | What it does |
|---|---|
| `q_yanshee.py` | The Q "brain": keyword matching over the speech-ready table in `Q_Brain_Brief_Yanshee.md`. No LLM, no network. Runs on the robot (robot TTS/ASR via YanAPI) or on a laptop (`--text`, `--mic`, Piper voice). |
| `Q_Brain_Brief_Yanshee.md` | The knowledge file Q answers from (public Part 1, internal Part 2 behind `--internal`). |
| `Q_Brain_Brief_Yanshee_ar.md` | The same brain in Arabic: Egyptian keywords and spoken Egyptian answers; `q_yanshee.py --md Q_Brain_Brief_Yanshee_ar.md` (Arabic matching by word stems, one-letter slips allowed, see [How the brain matches](#how-the-brain-matches-a-question)). |
| `asr/live_arabic_web.py` | Live Egyptian-Arabic speech-to-text in the browser. `--model whisper|cohere|munsit` picks the recogniser; `--brain Q_Brain_Brief_Yanshee_ar.md` turns it into Q: a question with a trigger word ("يا كيو", "كيو", "روبوت", "robot", "q", anywhere in it; or a follow-up within the attention window) is answered in Egyptian Arabic as text, the rest is shown dimmed with the reason (`--wake strict` for the show, `--wake lenient` (default) also answers any sentence that matches a row, `--no-wake` answers everything; see "The wake word" below: busy gate, repeat guard); `--speak voicetut:Hassan` (local) or `--speak munsit:Fares` (cloud) also speaks the answer in the browser, muting the microphone while Q talks. |
| `asr/backends.py` | The three recognisers behind one interface (Whisper + adapter, Cohere + Sygma in bfloat16, Munsit cloud). |
| `asr/tts_backends.py` | The voices behind one interface: `voicetut[:Speaker]` (VoiceTut-TTS, local Egyptian, 19 speakers: 12 male, 7 female), `munsit[:Voice]` (Munsit Faseeh cloud TTS, Fusha/Gulf voices only), `piper[:voice]` (offline baseline). `python3 asr/tts_backends.py voicetut:Hassan "النص" out.wav` makes a file. |
| `asr/robot_audio.py` | The Yanshee's microphone and speakers over the network for the live pipeline (`live_arabic_web.py --robot IP`): ssh to the robot, `arecord` streams its mic to the PC, a small player on the Pi sounds Q's replies, mic gated while Q talks. Also `--record`, `--play`, `--latency`, `--volume` on their own. |
| `asr/panic_key.py` | The panic key for the show: Esc (or `--panic-key ctrl+alt+q`, ...) pressed anywhere on the laptop stops Q at once (pynput global listener); the key spec, the listener, the voice wrapper that ends a reply being synthesised, the 2 s cooldown check. What a panic does is `live_arabic_web.panic_stop()`. See [Panic key](#panic-key). |
| `q_awards.py` | The awards ceremony of the 712 forum: Q calls the 63 recipients one by one while the TV shows each one's clip (`tv_media/awards/awards.json`). The state machine (off → armed → running → done), the trigger / next / previous vocabulary and the composed line per recipient; hooked into `live_arabic_web.py` (flags `--awards`, → / ← keys, the page's Awards box, `POST /awards`). See [Awards ceremony](#awards-ceremony). |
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
| `tv_media/` | The files the TV column of the brain can show: `welcome.mp4` (greeting), `founder.mp4`, `alex/alex_pNN.mp4` (ALEX 2040 deck pages), `cube/cube_pNN.mp4` (company profile pages) and `dialogue/qNN.mp4` (the director's picture for 712 questions 2, 3, 6, 7, 9, 13, and the team photo for 17; see `tv_media/dialogue/README.md`); `_all/` holds the unreferenced pages and all PNG stills and is neither synced nor in git (see [ALEX 2040 and the company profile](#alex-2040-and-the-company-profile)). |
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
pip install --user pynput                   # the panic key (Esc anywhere stops Q, live_arabic_web.py --panic-key); without it the page's STOP button still works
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
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --wake strict   # say "يا كيو ..." in Egyptian, Q replies in Arabic text
#   --wake strict (the show mode): Q answers only a sentence with a trigger word (يا كيو, كيو, روبوت, robot, q ... anywhere in it) or the
#   sentence that follows a bare "يا كيو" within 10 s (--wake-window). --wake lenient (default, as before): a sentence that matches one of
#   the brain's rows (e.g. "مين مؤسس الشركة؟") is answered without the trigger too. --no-wake: everything. Section "The wake word" below.
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan   # ... and in an Egyptian voice (local)
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak munsit:Fares    # ... cloud voice (Fusha; needs MUNSIT_API_KEY)
python3 q_yanshee.py --md Q_Brain_Brief_Yanshee_ar.md --text --voice voicetut:Hassan   # keyboard in, Egyptian voice out through the speakers
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan --robot 192.168.89.99   # the robot's own mic and speakers (volume slider on the page); this PC runs the models
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak munsit:Fares --robot 192.168.89.49 --wake strict       # the show as of 5 Dec 2026: robot mic/speakers, Munsit voice, TV and gestures on, trigger words only
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak elevenlabs:Haytham --robot 192.168.89.49 --wake strict --panic-key esc --robot-out anker --tv "meeting room"   # ElevenLabs Eleven v4 (cloud, expressive, Egyptian narrator; elevenlabs:Haytham@eleven_v3 for the older model)
#   ^ the show configuration. With --brain and --robot the TV layer runs on the robot: nothing happens at start; the first reply with a
#   video wakes the TV (15-25 s) and casts, 90 s of idle switches it off (--tv-off-after), so does Ctrl-C. --tv-via laptop casts from here.;
#     with --robot the gesture layer is on too: the robot waves at a greeting, bows at a goodbye, turns its head and lifts its hands while it talks (--gesture off)
#   during the show: Esc, in whatever window is focused, stops Q at once (voice cut, queue dropped, presentation and TV clip stopped, arms down,
#   2 s of not listening); --panic-key ctrl+alt+q picks another key, --panic-key none disables it. The page has a STOP button and Esc too. See "Panic key".
#   the awards: with tv_media/awards/awards.json present the ceremony is on: "يلا نكرم الفريق" (or → once it is armed, after the 712 Q17 answer)
#   starts it, "التالي" / → calls the next recipient, ← the previous, Esc twice or "اقفل التكريم" ends it; --awards-start 23 resumes after a break. See "Awards ceremony".
python3 asr/live_arabic.py --wav clip.m4a   # transcribe a recording through the live pipeline
python3 asr/test_arabic_whisper.py asr/clips cuda
```

### ALEX 2040 and the company profile

Since 2 Dec 2026 the brains cover three things: the original wiki rows (who we are, founder, Cairo 2050, the Four
Cares, vision, studios, offices, Saudi work), the **ALEX 2040** corniche project (`Alex ...` rows: what it is, where,
the New Corniche, beaches, sea level, phases, investment, hotels, zones, the five principles; and the **presentation**
rows that run the deck on the TV slide by slide, triggered by "ابدأ العرض" / "اعرض مشروع اسكندرية" for the whole
talk, "الافتتاحية", "المهمة الأولى" ... "المهمة الخامسة", "ختام العرض" for one part), and the **company profile 2026**
(52 rows per brain, TV column `cube/cube_pNN.mp4`: founder bio, Tutera/METATUT, milestones, vision and mission 2026,
ethics, design principles, sustainability, AI, services, Opet visuals, supervision, numbers, awards, clients,
government partners, countries, organisation, contact, past work, then one row per flagship project: New Capital,
Oman, Gaza, Libya, Vinhomes, Majarra, Grozny, Zomra, Boardwalk, Red Hills, Vortex, Ras El Hekma, LRT, Kemet, Shubaily,
Al Mutlaq, Sahara School, National Theatre, Tarboul, Luxor, Egypt Palace, Damietta, the Palestinian Embassy, Lujain).
"آخر مشروع / المشروع الحالي" point to ALEX 2040 (`Latest project`); "مشاريعكم / بورتفوليو / أعمالكم" list the
portfolio (`Past work`); "عملاءكم / بتشتغلوا مع مين" are answered by `Clients` (they left the guard row, which keeps
prices, contracts, tenders, safety, codes and permits for a human). A guard word heard inside one of the 17 scripted
712 questions does not take the question away: a `712 Q` row matched at `GUARD_OVERRIDE` (0.8) or better keeps its
answer (live on 7 Dec 2026 Cohere wrote "كيوب" as "كيو كود" and the building code took Q10 to the hand-off; `ASR_PHRASES`
also folds that two-word spelling back into كيوب).

The slides are 25 s H.264 clips of the deck pages: `tv_media/alex/alex_pNN.mp4` (ALEX 2040 vision deck, 95 pages) and
`tv_media/cube/cube_pNN.mp4` (company profile, 80 pages), with a `manifest.md` in each folder describing every page.
Only the pages a brain refers to live there (30 + 50 clips, about 200 MB with the welcome and founder clips, what the
robot copies over ssh at its first start); the other pages and all the 1920x1080 PNG stills are in `tv_media/_all/`
(git-ignored; folders starting with `_` are never copied to the robot). To use another page, move its `.mp4` out of
`_all/` and name it in a TV cell or a `[[slide:...]]` marker (`tests/test_media_refs.py` checks that every referenced
file exists and that nothing unreferenced is left in `alex/` or `cube/`). To rebuild a clip from a page image (or
from any picture), `python3 scripts/build_tv_media.py page.png --out tv_media/cube/cube_p12.mp4 --secs 25`.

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

### Show visuals and the finale

The 7 Dec 2026 ceremony dialogue (rows `712 Q01`..`712 Q17`) has its own screen graphics, all in the company profile's
theme (charcoal, Cube red, the brochure's thin diagonal-line graphic, Bebas Neue and Tajawal type) around the **Cube
Consultants logo**: the mark (red square, white triangle) drawn by `scripts/build_tv_media.py` to the profile's proportions,
the wordmark taken from `tv_media/cube/key_cube_logo.png` (the mark alone is in `tv_media/_all/cube_mark.png`). Three
clips, all H.264 1920x1080 30 fps:

| Clip | Length | What it shows | Where it is used |
|---|---|---|---|
| `tv_media/welcome.mp4` | 12 s | "أهلاً وسهلاً / WELCOME", the Cube mark breathing, the wordmark | the greeting row (as before); the old lettering clip is kept as `tv_media/_all/welcome_old.mp4` |
| `tv_media/q_identity.mp4` | 60 s, loops seamlessly | the Cube logo (mark + wordmark) on the brand background with a slow breathing glow | TV column of `712 Q01`..`Q16`: `q_identity.mp4 loop` |
| `tv_media/q_finale.mp4` | 75 s, with music | the identity screen for 3 s, the picture dims to near black over 20 s, a large luminous Cube mark fades in at 24-31 s and stays; piano track under it (2 s fade in, -16 LUFS, 4 s fade out) | `[[slide:q_finale.mp4]]` at the start of the `712 Q17` answer (the closing message: music, lights down, the letter Q) |

```bash
python3 scripts/build_tv_media.py --scene all        # or: --scene welcome | identity | finale   (needs tv_media/_fonts/ and tv_media/music/)
```

The music and its licence are described in `tv_media/music/README.md` (Pixabay Content License: free use, no
attribution; the MP3 itself is not synced to the robot, only the MP4 is). The fonts in `tv_media/_fonts/` are SIL OFL
(Bebas Neue, Tajawal). `tests/test_media_refs.py` checks the three clips exist and have the right format.

Voice for the dialogue (`--speak elevenlabs:...`): the default model is **Eleven v4** (`elevenlabs:Voice@eleven_v3` etc.
picks another), the expressive one: `asr/tts_backends.py` sends `voice_settings` stability 0.35 and similarity_boost 0.8
(v4 takes no style or speed), keeps `!` and `?` in the text (they carry the delivery) and turns `[[emotion:NAME]]`
markers in an answer into v4 audio tags (`[laughs]`, `[whispers]`, `[sighs]`, `[excited]`, `[nervous]`, `[sarcastic]`
...; the 712 answers carry some). On v2/v3 models the settings are calm and warm (stability 0.6 — snapped to 0.5
"Natural" on Eleven v3, which only has three steps — similarity_boost 0.8, style 0.25, speaker boost on, speed 0.95).
Override any key with JSON in `ELEVENLABS_VOICE_SETTINGS='{"stability": 0.5}'` (`null` sends none); Munsit takes
`MUNSIT_VOICE_SETTINGS='{"stability": 0.5, "speed": 0.95}'` the same way. VoiceTut has no speed/emotion input.

### Awards ceremony media

After the 17-question dialogue Q calls the award recipients one by one (in Arabic) while the TV shows each person's
photo. `scripts/build_awards_media.py` builds everything for that from the recipients spreadsheet
(`../awards/Cube_Awards_50_Photos.xlsx`, sheet "Recipients") and the photo folder (`../awards/CUBE Awards 2026 Photos/`,
one jpg per person named as the Name column) into `tv_media/awards/`:

| File | What it is |
|---|---|
| `awards.json` | The call order and every text Q needs: `{"version": 2, "tiers": [5 prize tiers in ceremony order, with `id`, `en`, `ar`, `card`], "awards": [8 awards with `id`, `en`, `ar`, `category`, `card`], "recipients": [52 calls with `order`, `sheet_no`, `tier`, `tier_en`, `tier_ar`, `award`, `studio`, `name_en`, `name_ar`, `prize_en`, `prize_ar`, `note_en`, `note_ar`, `photo`, `clip`, `tbd`]}`. **Order: by prize tier**, ascending: `certificate` (Certificate only: 8), `medal` (Medal + Certificate: 13), `trophy` (Trophy + Certificate: 23), `big_trophy` (the six managers' big trophies), then `stage` (the two company-wide awards with "Winner to be announced", `tbd: true`, no photo). Inside a tier the recipients stay grouped by award (spark, pillar, compass, rising_line, first_light, lighthouse, keystone, frame), inside an award CDS, CTS, OPET, Management, then sheet order; so the Lighthouse award appears in three tiers (2 certificates, 3 trophies, 6 big trophies) and its card is shown each time. `sheet_no` is `null` for the four Management rows the sheet left unnumbered. |
| `names_ar.tsv` | `name_en TAB name_ar TAB note_ar`: the Arabic transliteration of every name and the Egyptian-Arabic rendering of the sheet's notes, written once from the script's built-in table. **Correct the Arabic here by hand** and rebuild: a non-empty TSV cell always wins over the built-in table. |
| `photos/NN.jpg` | The photos, square, framed on the face (OpenCV Haar cascades; `crops.tsv` overrides a window by hand: `name_en TAB cx TAB cy TAB size`, fractions), at most 1080 px, sRGB, numbered by call order. |
| `NN_slug.mp4` | One 30 s clip per call, 1920x1080 H.264 + AAC: 0-2.5 s the award title card with a suspense roll and a drum roll (the crash lands on the reveal), then the photo pops in inside a red ring with 4 s of applause fading under, the name in Arabic (large) and English, the **prize badge** (a drawn pictogram, certificate / medal / trophy / big trophy, with "TROPHY + CERTIFICATE · درع وشهادة"), the award in English and Arabic, the Cube mark; the photo keeps a very slow zoom until 30 s. The **department's identity is the background**: the charcoal leans to its own tint (CDS blue, CTS green, OPET violet, Management gold, All departments grey), its full name runs along the top ("CUBE DESIGN STUDIOS", "CUBE TECHNICAL STUDIOS", "OPET STUDIOS" as the brochure's own logo, "CUBE MANAGEMENT", "ALL DEPARTMENTS") and a huge faint abbreviation (CDS, CTS, OPET, MANAGEMENT, CUBE) sits behind the photo; the ring, badge and studio tag stay Cube red. The two `tbd` clips show a question mark instead of the photo over the tension bed. Audio about -16 LUFS integrated, true peak -1.5 dBTP. |
| `card_<award>.mp4` | 10 s award title card with a game-show tension bed, for the moment before the names. |
| `tier_<tier>.mp4` | 7 s prize-tier card in the same style ("Certificates · شهادات التقدير", "Medals · الميداليات", "Trophies · الدروع", "Big trophies · الكؤوس", "Announced on stage · يُعلن على المسرح", with the tier's pictogram) over a drum roll and the tension bed; Q casts it when the tier changes. |
| `intro.mp4`, `outro.mp4` | 15 s "تكريم فريق كيوب · CUBE AWARDS 2026" with the tension bed; 10 s "مبروك لكل الفريق" with applause. |
| `sounds/` | The four Mixkit samples (drum roll, two applause, a game-show suspense bed) and `sounds/README.md` with the Mixkit Sound Effects Free License text: commercial use and public performance allowed, no attribution. |

```bash
python3 scripts/build_awards_media.py                      # everything (about 4 min on 24 cores; outputs with unchanged inputs are skipped)
python3 scripts/build_awards_media.py --data-only          # only awards.json, names_ar.tsv and the photos (no ffmpeg)
python3 scripts/build_awards_media.py --only 5,12-14,cards,tiers # some clips / the award cards / the tier cards / intro / outro; --force re-renders
PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_awards_data.py
```

The look is the brochure theme of the show visuals above (same palette, Tajawal + Bebas Neue from `tv_media/_fonts/`;
if that folder is missing the script downloads the OFL fonts into `tv_media/awards/_fonts/`). Arabic is shaped by
Pillow's raqm layout engine (`python3 -c "from PIL import features; print(features.check('raqm'))"` must say True;
otherwise `pip install arabic-reshaper python-bidi` is used as a fallback). The whole folder is about 100 MB
(CRF 27, AAC 96k) and is synced to the robot like the rest of `tv_media/` (`_build/` and `_fonts/` are not).
`tests/test_awards_data.py` checks the JSON schema, the counts per award and per tier, the tier-then-award-then-studio
order, that every clip, card and photo exists, the TSV override and the prize / tier mapping.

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

## Presentations, pauses and gestures in an answer

An answer cell can carry **markers**: a short talk with pictures on the TV, a beat before a punchline, a wave at the
right word. No new column: the markers sit in the answer text, and Q speaks the answer **segment by segment**
(`q_yanshee.split_segments`, `live_arabic_web.present`, `q_yanshee.present_local` for `--text`/`--mic`/the robot).

| Marker | Meaning |
|---|---|
| `[[slide:alex/alex_p01.mp4]]` | cast this file (a name or a relative path under `tv_media/`, forward slashes; `.mp4`, `.png`, `.jpg`) and speak the text that follows it, up to the next marker |
| `⏸` (U+23F8, the pause sign the written scripts use) | a pause of about 0.8 s inside the voice (`PAUSE_S`); `⏸⏸` is two pauses (1.6 s), and so on |
| `[[emotion:laughs]]` | how the words after it are said, on an ElevenLabs Eleven v3/v4 voice: becomes the audio tag `[laughs]` in the text sent to ElevenLabs (`[excited]`, `[whispers]`, `[sighs]`, `[nervous]`, `[sarcastic]`, `[cheerful]`, `[curious]` ...). Silent on every other voice; never shown on the page |
| `[[sound:applause]]` | play `sounds/applause.wav` (any 16-bit WAV under `sounds/`, by name) at this point of the voice, through the same speaker as the voice (the robot's, or the laptop's), inside the busy gate; a missing file is logged ("sound marker [[sound:x]]: no sounds/x.wav; ignored") and the voice goes on; with no voice (`--brain` alone) sounds are skipped. The awards ceremony says the name, then `[[gesture:clap]] [[sound:applause]]`: both arms clap while the applause sounds from Q |
| `[[gesture:wave both]]` | start this gesture when the voice reaches this point, i.e. with the text that follows it. The cell is anything the gesture column takes (`q_gestures.parse_cell`): `wave both`, `wave right`, `bow`, `raise right`, `stretch`, `come on`, `hug`, `Victory`, `H_Wave_B`, `head left`, `talk`, `look`, `... x2`; `none` lowers the arms and stops the gesture for the rest of the answer. Only upper-body motions, as for the column: a refused name (`walk`) is logged ("gesture marker [[gesture:walk]] refused ... ignored") and nothing happens |

How the pieces fit:

- A marker applies to the text after it, up to the next marker. A marker at the very start applies to the first
  segment; text before the first marker is spoken with no slide change and no gesture of its own. Two slide markers in
  a row show a slide with nothing said; `[[slide:...]] [[gesture:...]]` (either order) is one segment that casts and
  gestures together; of two gesture markers in a row the later one counts.
- **Where to put the `⏸`.** A pause is silence at that point of the voice, wherever it stands relative to markers:
  `... الجملة العادية. ⏸ [[gesture:wave both]] النكتة!` and `... الجملة العادية. [[gesture:wave both]] ⏸ النكتة!` do
  the same thing (first line, the wave starts, 0.8 s of silence, the punchline). Put it after the punctuation of the
  sentence before, with spaces around it. A `⏸` at the very end of the answer does nothing.
- **Gestures.** The row's gesture column (or the default for its kind) still runs across the whole answer; a marker
  gesture starts on top of it when its words come: the robot cannot play a built-in and the head turns at the same time,
  so the marker's built-in plays first and the row's head turns go on after it for the rest of the text. If a second
  marker arrives while a built-in still plays, that built-in finishes (a bow cut half-way would leave the robot leaning),
  the arms settle, and the **latest** marker plays; markers that arrived in between are dropped, so quick successions
  never pile up. A running `talk`/`look` plan is cut at once by a marker. The gesture never holds the voice back: the
  REST call runs in a thread, and the voice of the next segment is synthesised while the previous one still sounds.
  After the last segment the usual lowering applies (arms down to the rest pose when the voice ends).
- **TV.** With at least one slide marker the answer is a presentation: the slides are its TV actions (the row's TV
  column is not used), the page shows "slide n/N · file" in the bar and the reply text fills in segment by segment,
  and 0.5 s (`SLIDE_GAP_S`) separates a segment's end from the next slide. An answer with only pauses and gestures is an
  ordinary reply for the TV and the page: the row's TV column plays, the page gets the whole text at once.
- An answer with markers is never cut at 60 words (a plain answer is), and `strip_markers()` gives the clean text for
  the page and the logs (a run of `⏸` becomes a comma unless the text before it already ends in punctuation).
- A plain answer (no markers) is spoken exactly as before, in one go.

Example rows: a presentation, and an ordinary answer with a beat and a gesture before the punchline, hands down after it:

```markdown
| الاسكندريه, مشروع الاسكندريه, احكيلي عن الاسكندريه | Alex · مشروع الإسكندرية | [[slide:alex/alex_p01.mp4]] أهلاً بكم في مشروع الإسكندرية. ⏸ المشروع ده بدأ سنة 2015. [[slide:alex/alex_p02.mp4]] هنا الواجهة البحرية ⏸ وده المخطط العام. [[slide:alex/alex_p03.mp4]] وده شكل المدينة بالليل. |  |  |
| نكته, قول نكته, ضحكنا | Joke · نكتة | الحكاية بسيطة: أنا بشتغل أربعة وعشرين ساعة. ⏸ [[gesture:wave both]] وأنا الوحيد هنا اللي مش بيشرب قهوة! [[gesture:none]] نرجع للشغل؟ |  | talk |
```

What happens (`live_arabic_web.py --brain ... --speak ...`): for each segment Q casts the slide (`hub.tv.act`, not
waiting for the TV) if it has one, waits for the previous voice to end and starts the gesture if it has one, speaks the
segment's text with the silences at every `⏸`, then the next segment. Without `--speak` the slides still turn and the
gestures still fire, paced at 0.4 s per word. In `python3 q_yanshee.py --text` (and `--mic`, and on the robot) the plain
text is printed once, each gesture marker is printed as `[gesture: wave both]`, the segments are spoken one after
another with the pauses; the slides go to the TV when its TV layer is on and the gestures to the robot when there is one
(`--ip`, or running on the robot itself; `--gesture off` to disable, `--gesture IP[:port]` for another robot).

**Stopping by voice.** While an answer with markers runs, Q listens only for a stop phrase: **كفاية, بس كده, وقف,
استوب, خلاص** or **stop, enough** (`q_yanshee.STOP_PHRASES`, matched by stems, so "كفاية يا كيو" counts). It then ends
the answer between two chunks of voice (audio already sent, up to one sentence, still sounds), lowers the gesture and
says **تمام.** (`STOP_ACK`); the TV keeps the last slide. Any other sentence heard meanwhile is ignored and logged
("ignored during the presentation" / "ignored during the answer"). The microphone is muted while Q talks (the page's
mute, the robot's gate), so in practice a stop word is caught in the pauses and slide gaps, or right after the answer.

**Limits.** In robot mode (`--tv-via robot`) each cast is a command on the Pi (stop the previous cast unit, start
`q_tv.py`, DLNA push): the slide appears a few seconds after its text starts; the laptop mode changes slides within
about a second. The robot's REST call that starts a motion takes 0.3-0.5 s, so a gesture marker lands a beat after its
word; put the marker one short phrase early if it must coincide. Slides are files under `tv_media/` and are copied to
the robot at start like the other media, subfolders included (`alex/alex_p05.mp4`; folders whose name starts with `_`
or `.`, such as `_extracted/`, are work folders and stay on the laptop). A large slide set makes the first robot start
slow (hundreds of MB over ssh, once; unchanged files are skipped afterwards). Markers are only read from the answer
cell; `[[row:...]]` sequences of several rows are not supported.

## Panic key

If Q starts saying something wrong during the show, press **Esc**. It works in whatever window is focused (the TV casting
window, a browser, the terminal): `live_arabic_web.py` listens for the key on the whole X11 session with pynput
(`asr/panic_key.py`). What happens, at once (`live_arabic_web.panic_stop()`):

* the voice is cut: the page pauses the chunk playing and drops the queued ones; on the robot the player on the Pi is
  killed (the ~0.3 s already in `aplay`'s buffer are the last thing heard) and a fresh one is started, about a second over
  the ssh link (`RobotAudio.cut`); the reply still being synthesised ends at its next chunk (`panic_key.InterruptibleTTS`);
* every reply waiting in the voice queue is dropped;
* a running presentation or marked answer ends between chunks (`stop_presentation`, without the spoken "تمام."; the page
  gets the "Stop" note); the clip on the TV is stopped with the caster's own stop action (`hub.tv.act({"stop": True})`,
  the TV stays on and shows its own idle screen; no new slide comes);
* the gesture is lowered: arms down, head centred (`hub.gestures.stop()`; a built-in motion half-way plays to its end,
  a few seconds, so the robot never freezes leaning);
* for 2 s Q ignores what it hears (shown as "not for Q" on the page; the robot's microphone stays muted), then listens
  again. A second press within 1 s is a no-op;
* every open page shows a red line "⛔ stopped by panic key (Esc key) · time".

The page has the same: a red **STOP** button and the **Esc** key while the page is focused (both `POST /stop`, which
`curl -X POST http://127.0.0.1:8765/stop` can call too; the answer is `{"stopped": true}` or `false` when it fell in the
1 s debounce). The server listens on 127.0.0.1 only, as before, so a phone on the LAN cannot reach the button unless the
bind is changed or tunnelled (`ssh -L 8765:127.0.0.1:8765 laptop`); nothing here widens it.

```bash
python3 asr/live_arabic_web.py ... --panic-key esc          # default
python3 asr/live_arabic_web.py ... --panic-key ctrl+alt+q   # when Esc is taken (a fullscreen player leaves fullscreen on Esc, and Q stops too)
python3 asr/live_arabic_web.py ... --panic-key f12          # also: pause, scroll_lock, any single key or pynput key name, combos with ctrl/alt/shift/cmd
python3 asr/live_arabic_web.py ... --panic-key none         # no global key; the page's STOP, Esc on the page and POST /stop stay
```

The listener does not stop the focused window from seeing the key as well (Esc also closes a dialog, leaves
fullscreen, ...). It needs a display: started from ssh or a service without `DISPLAY` it logs `panic key unavailable (no
display)` and the pipeline runs on with the page's STOP button. On the show laptop (Ubuntu GNOME on X11) it is caught
in every window; on a Wayland session pynput only sees XWayland windows, so use the page or a GNOME custom shortcut
instead: Settings → Keyboard → Custom Shortcuts, command `curl -s -X POST http://127.0.0.1:8765/stop`, key Esc or
another (the same with `gsettings` for scripts); that path is not configured by anything here.

Tests: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_panic_key.py` (a fake pynput, a fake hub, robot
and TV; no listener is started, nothing reaches a robot).

## Awards ceremony

At the end of the 712 forum dialogue Q hands out the awards: 63 recipients in 8 awards, called **prize tier by prize
tier** (certificates, medals, trophies, big trophies, then the two awards announced on stage; inside a tier award by
award, inside an award CDS, CTS, OPET, Management), each with a 30 s clip on the TV (`tv_media/awards/`, made by
`scripts/build_awards_media.py` from the sheet: `awards.json` with the tiers, the awards and the recipients in call
order, `intro.mp4`, `outro.mp4`, one card per tier, one card per award, one clip per recipient: 0-2.5 s a suspense title
card with a drum roll, at 2.5 s the photo with applause from the TV's own speaker). `q_awards.py` is the ceremony:
a state machine **off → armed → running → done** and the line Q says for each recipient; `live_arabic_web.py` hooks it in
when the JSON exists (`--awards PATH` names another file, `--awards off` disables it; without the file the mode is off).
Every line Q says in it is an ordinary marked answer handed to `say_reply()`, so the casting, the pauses, the gestures,
the stop phrases and the panic key behave exactly as in [Presentations, pauses and gestures](#presentations-pauses-and-gestures-in-an-answer).

**Starting.** Three ways:

* a trigger phrase heard by Q (`q_awards.TRIGGERS`, matched by word stems like the brain's rows): **يلا نكرم الفريق,
  نبدأ التكريم, نبدأ توزيع الجوائز, يلا نوزع الجوائز, نعلن الجوائز, يلا نعلن الأسماء, ابدأ التكريم, ابدأ الجوائز, مراسم
  التكريم, let's announce, start the awards** (and a few variants). The phrase must be there whole and the sentence needs two
  content words, so chatter with "الجوائز" in it does not start anything; a sentence with **قبل / before / مش / لسه** never
  does, so the 712 Q16 question ("عايز حاجة مننا قبل ما نبدأ توزيع الجوائز") goes to the brain as it should, and neither does
  a question ("هل نبدأ التكريم؟", "نكرم الفريق إمتى؟": a question mark, a question word, هل or ولا). "نبدأ الحفل" is not a
  trigger (the MC opens the evening with it). In `--wake strict` too a trigger phrase starts the ceremony WITHOUT the wake
  word ("يلا بينا نوزع الجوائز", heard on stage 6 Dec 2026): the phrases are the MC's cue, specific and awards-only;
* **→ (right arrow) anywhere on the laptop, or the page's Next button, while the ceremony is armed**, or **"يا كيو التالي" /
  "يا كيو يلا"**: while armed a heard next-word, go-word or jump starts it only with the wake word, in every wake mode (not
  the attention window, which lenient mode opens after every answer), so the MC's "يلا" or "التالي" to the hall starts
  nothing (it is shown dimmed, "needs the wake word", and the brain does not answer it either). The ceremony arms itself when the **712 Q17** answer (the closing
  message) has been spoken (`--awards-auto-arm`, the default; `--no-awards-auto-arm` turns it off): Q says nothing, the TV
  keeps the finale clip, the page shows that it is armed;
* `--awards-start N`: armed from the start, pointing at recipient N (its `order` in the JSON), for resuming after a break; the
  first next calls N without the intro.

Starting casts `awards/intro.mp4` and Q says a short opening ("ودلوقتي نبدأ تكريم فريق كيوب..." with a wave), then
waits. Nothing is called until the first next.

**During the ceremony.**

| What | Voice (`q_awards.NEXT_WORDS` ...) | Key / page |
|---|---|---|
| next recipient | a sentence that is only **التالي, اللي بعده, بعده, بعدين, يلا التالي, يلا كمل, كمل التالي, التاني, اللي بعد كده, next, go on** ("يا كيو" before it, or one function word, is fine). A bare **يلا** or **كمل** is not a next-word: the MC says them to the hall all evening | **→**, Next |
| previous | **السابق, اللي قبله, ارجع, رجع, قبله, back, previous** | **←**, Prev |
| jump | an award's Arabic or English name alone ("جائزة الإبداع" → its first recipient in the call order), a tier's name alone (`q_awards.TIER_WORDS`: **الشهادات, الميداليات, الدروع, الكؤوس**, the certificates / medals / trophies / big trophies → the tier's first recipient), **رقم N / number N** | click a row in the page's list |
| stop the call being spoken | the usual stop phrases **كفاية, خلاص, وقف, stop** (Q says "تمام."; the TV keeps the clip, the ceremony stays where it is) | **Esc** (no "تمام."; the clip on the TV is stopped) |
| leave the ceremony | **اقفل التكريم, خلص التكريم, end the awards** (not as a question: "خلصنا التكريم ولا لسه؟" ends nothing) | **Esc twice within 3 s** (only while a call is running; Esc while merely armed is the plain stop), End |

A next heard (or pressed) while a call is being spoken is queued, one at most, and runs when the voice ends; a second one
meanwhile is ignored; a stop phrase or Esc drops the queued one. After the last recipient a next casts `awards/outro.mp4`
and Q says "مبروك لكل الفريق!" (so does leaving). When Esc twice ended it, the outro waits for the panic cooldown (2 s,
during which the voice is muted) and goes out by itself; any line of the ceremony issued during that cooldown waits the same
way instead of being lost. **"done" is resumable**: after an accidental Esc twice, → / Next / `start` go on at the first
recipient not yet called (the last one again when all were), never the intro again; `POST /awards {"cmd": "off"}` then
`start` replays it from the intro, `{"cmd": "arm"}` arms it by hand. Other sentences go to the brain as usual (the host can
still ask Q something between two calls); while a call is spoken only a stop phrase is listened to, as for any presentation.

**One call.** For recipient *r* the composed answer is (`q_awards.compose`):

```
[[slide:awards/tier_trophy.mp4]] وننتقل دلوقتي إلى الدروع.                        <- only when the prize tier changes (the tier's card); the first call says "نبدأ بشهادات التقدير"
[[slide:awards/card_spark.mp4]] والجائزة التالية: جائزة الإبداع، للأفراد.          <- only when the award changes (the award's card); the first call says "الجائزة الأولى"
[[slide:awards/22_mariam_shrief_ramadan.mp4]] جائزة الإبداع، درع وشهادة، من استوديو التصميم: ⏸ مريم شريف رمضان! ⏸ <note_ar if any> [[gesture:clap]] [[sound:applause]]
```

The prize (`prize_ar`: درع وشهادة, ميدالية وشهادة, شهادة تقدير, كأس وشهادة) is said once per recipient, right after the
award's name. The tier lines are `q_awards.TIER_SAY` (شهادات التقدير, الميداليات, الدروع, الكؤوس, الجوائز اللي هتتعلن على
المسرح); an `awards.json` without `tiers` (version 1) gets no tier cards and works as before.

Studio phrases: CDS → استوديو التصميم, CTS → الاستوديو التقني, OPET → أوبت, Management → الإدارة, All departments → على
مستوى الشركة كلها; categories: Individual → للأفراد, Managers → للمديرين, Best department achievement → لأفضل إنجاز قسم,
Best department film → لأفضل فيلم قسم. A **tbd** row (the two awards announced on stage, orders 62 and 63) casts its
suspense clip (`awards/53_tbd_keystone.mp4`, `54_tbd_frame.mp4`; after the stage tier's card and the award's card, which
always change for those two) and says "جائزة حجر الزاوية، كأس وشهادة كبرى… ⏸ والفائز يُعلن على المسرح!"; a tbd row
without a clip keeps the card. The clap (`[[gesture:clap]]`; `wave both` when the gesture layer does not know
`clap`) starts when the award and studio words have been said, runs through the silence and the name, and the arms come
down after the voice as for any answer. The page shows the line as it is spoken (slide n/N), the Awards box shows
state, the current order / award / name and the list of all recipients with the current one highlighted; every
transition is an SSE event `{"type": "awards", "state": "off|armed|running|done", "index": order, "name", "award",
"tier", "total", "pending"}` (the list's rows carry `tier` too). `GET /awards` returns the state and the list, `POST /awards {"cmd": "next|prev|start|end|goto",
"n": 12}` is what the buttons call (`curl -X POST http://127.0.0.1:8765/awards -d '{"cmd":"next"}'` works too; the
server still binds 127.0.0.1 only).

**Timing the reveal.** The clip reveals the photo at 2.5 s after it starts; the voice starts right after the cast
returns (0.5-1.5 s on DLNA), the award, prize and studio words take about 2.5 s, then `REVEAL_PAUSES` × `PAUSE_S`
(1 × 0.8 s) of silence, so the name lands about at the reveal. Tune `REVEAL_PAUSES` in `q_awards.py` at the rehearsal: every call
logs `awards: call 7: name sent 4.1 s after the cast (clap 2.6 s; the clip reveals at 2.5 s; REVEAL_PAUSES = 2 ...)`,
measured from the hub's own events (the cast's "presentation" event to the name's "audio" event), with a hint when it
is far off. In robot mode (`--tv-via robot`) a cast takes a few seconds on the Pi, so expect to lower it there; in
laptop mode the clip starts within about a second.

**Keys.** → and ← are caught like the panic key, anywhere on the laptop (pynput `GlobalHotKeys`, one listener for Esc,
→ and ←: `panic_key.start_hotkeys`). Without a display (ssh, a service) or without pynput this is logged and the
page's buttons still work. The page does not bind the arrows itself, so a press with the page focused is one "next",
not two. The arrows are global: they also reach whatever window has the focus (a video player seeks, the browser's address
bar moves its cursor) and, the other way round, an arrow pressed to move a cursor in a terminal or a text field calls the
next recipient. **During the ceremony the operator keeps the Q page focused** (click on an empty part of it) and types
nowhere else; Esc, → and ← are then exactly stop / next / previous.

```bash
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak munsit:Fares --robot 192.168.89.49 --wake strict                    # awards on: tv_media/awards/awards.json exists
python3 asr/live_arabic_web.py ... --awards off                     # the dialogue only
python3 asr/live_arabic_web.py ... --no-awards-auto-arm             # only a trigger phrase / → starts it (never by itself after Q17)
python3 asr/live_arabic_web.py ... --awards-start 23                # after a break: armed, the first next calls recipient 23 without the intro
```

Tests: `PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 python3 -m pytest -q tests/test_awards_mode.py` (a fake `awards.json` with 3
awards and 6 recipients, the fake voice / TV / gesture layer of `test_presentation.py`, a fake pynput; nothing reaches
a robot or a TV).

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

`q_yanshee.py` reads the column (`gesture_cell(title, rules)`, like `tv_cell`); four-column tables keep working. The
same cells can be placed inside an answer as `[[gesture:CELL]]` markers, to move at a given word: see "Presentations,
pauses and gestures in an answer" above.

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

### A Bluetooth speaker instead of the robot's own (`--robot-out anker`)

For a hall, Q's voice can go to a paired Bluetooth speaker while the robot's microphone keeps listening. The Yanshee's
Raspbian has `bluealsa` (an ALSA bridge, no PulseAudio) and the Pi's built-in Bluetooth; the player script then opens
that ALSA device instead of `default`. Paired on 6 Dec 2026: an **Anker PowerConf** (classic address `F4:9D:8A:5D:18:6D`;
the `CB:9D:...` address it also advertises is its BLE side and does not pair). Once, on the robot (`ssh pi@IP`):

```
(echo "agent NoInputNoOutput"; echo "default-agent"; echo "scan on"; sleep 10; echo "pair F4:9D:8A:5D:18:6D"; sleep 12;
 echo "trust F4:9D:8A:5D:18:6D"; echo "connect F4:9D:8A:5D:18:6D"; sleep 8; echo quit) | bluetoothctl   # speaker in pairing mode
sudo tee -a /etc/asound.conf <<'EOF2'
pcm.anker { type plug  slave.pcm { type bluealsa  device "F4:9D:8A:5D:18:6D"  profile "a2dp" } }
EOF2
```

(`/etc/asound.conf`, not `~/.asoundrc`: the player runs as root.) The speaker is trusted, so it reconnects by itself when
switched on near the robot; check with `bluetoothctl info F4:9D:8A:5D:18:6D | grep Connected`. Then:

```
python3 asr/robot_audio.py IP --out anker --play asr/tts_samples/voicetut_Hassan.wav     # Q's voice from the speaker
python3 asr/live_arabic_web.py ... --robot IP --robot-out anker                           # the show
```

The speaker's volume is its own buttons or `amixer -D bluealsa sset 'Anker PowerConf - A2DP' 80%` on the Pi (`--robot-volume`
sets the robot's card, which is silent then). The echo lag used by the microphone gate gets 0.25 s more for Bluetooth
(`BT_EXTRA_LAG_S`). Known risk of the Pi 3B: Wi-Fi and Bluetooth share one antenna, so Q's voice streaming over Wi-Fi and
playing over Bluetooth at the same time can stutter; if it does on the day, keep the speaker a metre from the robot, and
fall back to the robot's speakers (`--robot-out default`) or to the laptop paired with the speaker (no `--robot`, the page
plays the voice).

The speaker's microphone over Bluetooth is NOT an option: that is the hands-free profile (HFP), telephone-quality 8 kHz mono,
which also drops the speaker's output to the same quality while active, and the Pi 3B's Bluetooth chip cannot route that
audio over its UART link (bluealsa 0.7 offers HFP, the chip does not). The PowerConf is also a USB speakerphone: plugged
into the Pi's USB (the robot's rear ports; keep it on its own battery) it appears as a sound card with echo cancellation,
`arecord -l` on the robot shows its name, and `--robot-mic plughw:PowerConf --robot-out plughw:PowerConf` uses it for both
directions with no Bluetooth at all. Tried 6 Dec 2026: card 1 "PowerConf" (playback S16 stereo 48 kHz, capture mono 48 kHz;
`plughw:` converts), Q's voice clean, send-to-microphone lag 1.69 s measured on its own microphone (`--latency`), speech
at -16 to -30 dBFS. Two habits of the device: its noise suppression outputs digital silence until someone speaks (a quiet
room records all zeros; that is not a fault), and its MUTE button (red LED) silences the microphone with no sign on the Pi:
check the LED first. Its own volume: the buttons, or `amixer -c PowerConf sset PCM 100%` on the Pi.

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

## The wake word: trigger words, strict and lenient, the gates

Seen at the stage rehearsal of 5 Dec 2026 (laptop + browser microphone): the presenter's question reached Q in two
fragments 27 s apart ("ما كنتش عايزك تتخرج في الجامعة", then "في شهر ابريل"), and Q gave the same 25 s answer twice. The hall
will be noisy and people talk near the robot, so `live_arabic_web.py --brain` now has four gates in front of the brain
(`on_sentence` in `asr/live_arabic_web.py`; `tests/test_wake_gate.py` covers them). **Run the show with `--wake strict`.**

**Trigger words** (`q_yanshee.WAKE`, shared by `q_yanshee.py --wake` and the live pipeline; anywhere in the sentence,
start, middle or end: "عرفنا بنفسك يا كيو"):

| Arabic | what the recognisers make of "يا كيو" | the robot's name | Latin |
|---|---|---|---|
| يا كيو, كيو, يا كيوو, كيو يا, هاي كيو, اهلا كيو | ياتيو, يا تي, يا كايو, يا قيو, ياكويو, ياكي و, هي كيو, هيكيو | روبوت, يا روبوت, الروبوت | q, hey q, يا q, hey/hi/hello/ok Q, robot, hey robot |

The trigger is cut out before the brain matches ("يا كيو مكتبكم فين" -> "مكتبكم فين"). A sentence that is only a trigger word
("يا كيو", "روبوت", "hey q") gets the short wake reply "أيوه، اتفضل." and opens the attention window; a greeting with the
trigger ("هاي كيو", "hello robot") is the greeting row (so the welcome video plays). "كيوب" is not a trigger, nor "يا كابتن",
"روبوتات", "the queue". A question about Q itself keeps its name ("مين كيو"), and the robot's name is also a keyword of the
"Who is Q?" row ("انت روبوت", "are you a robot": the whole sentence is matched).

**Where the spellings come from.** Since 6 Dec 2026 the call word is tested systematically instead of being patched after each
live surprise: `tools/spoken_eval.py --cases tools/cases_712_calls.tsv --gate strict --voice voicetut:Hassan` speaks the 17
scripted questions (as written, as the row's title, as its first two keywords) in six forms ("يا كيو، …", "كيو، …", "… يا كيو",
"يا كيوب …", "روبوت، …" and bare) through the live recogniser, judges each transcript exactly as the `--wake strict` gate would
(trigger word, scripted door, fragment rule) and lists every spelling the recogniser wrote for the call clip. Cohere's usual
spellings are `يا كايو` / `كايو` (often with a hesitation in front, "آآآآ كايو"), `كيف؟` and a bare `كي` for "كيو،", `يكيوب آه` and
`يوتيوب` for "يا كيوب"; all are triggers (`WAKE`, `ASR_FIXES`), the negatives above are not, and a short "كيو،" is dropped
outright about one time in five, which is why the scripted door exists. `--transcripts run.json` replays an earlier run through
today's brain and `WAKE` in seconds; `.agent_progress/trigger_pass.md` has the table of spellings, pass counts and the residue
(the "Who is Q? · 712 Q01" row counts as scripted since 6 Dec: the door looks for "712 Q" anywhere in the title; and a listed
phrase heard whole, three words or longer, opens it even with one content word, for "انت عندك كام سنة" of Q09).

The same pass was run on the ALEX 2040 rows on 7 Dec 2026 (`tools/cases_alex_calls.tsv`: 55 phrasings of the ~30 `Alex` rows in the
five call-word forms, 275 cases; no bare form, since the Alex rows are answered only with the call word). New spellings folded in: a
bare `كيف` / `كيفية` at the start before a noun for "كيو،" (not before حال, ال…, كان or a verb prefix: "كيف حالك" stays silent), `ربوت`
for "روبوت", the MSA `كم` for "كام" (`ASR_FIXES`), `Mini Q` and `Protocol Cube` in Latin letters, `كونسيبت`, `الساحي`, `يحلل` as keywords.
200 -> 215 / 275; the 60 left are call clips the recogniser dropped outright ("كيو،" alone is lost two times in three, "يا كيوب" two in
five), which the strict gate must keep silent: call Q with "يا كيو" or "روبوت", or end the question with "يا كيو". Table of spellings,
counts per form and the residue: `.agent_progress/alex_pass.md`; the test is
`tests/test_matcher_asr.py::test_alex_rows_reach_their_rows_with_the_recognisers_spellings`.

**The wake gate** (`--wake strict|lenient`, `--strict-wake` = `--wake strict`, `--no-wake` = answer everything):

* `strict` (recommended for the show): Q answers only (a) a sentence with a trigger word in it, or (b) the sentence(s)
  arriving within the attention window, `--wake-window` s (default 10) after a bare trigger ("يا كيو" -> "أيوه، اتفضل" -> the
  question). Nothing else, however well it matches a row.
* `lenient` (the default, as before, so an old run line behaves as it did): also any sentence that matches one of the
  brain's rows, and the window reopens after every answer (follow-ups without the name). Room chatter that happens to
  match a row is answered; that is what made the rehearsal's second fragment an answer.

**The busy gate** (all modes, `--busy-grace`, default 1.5 s): while Q is speaking, from the first voice chunk sent until the
last has sounded plus the grace, sentences heard are dropped and logged `ignored (Q is speaking): ...`. On the robot path
the microphone is the robot's own, and on the browser path the page mutes the mic while the voice plays but the
recogniser still delivers a sentence that started before the voice did. How the hub knows Q is speaking: the page never
reports that playback ended, so `voice_ends()` estimates it from the chunks sent (send time + their durations, played
back to back); on the robot `RobotAudio.busy_until` (send time + the measured 0.85 s lag + duration) is exact and the later
of the two counts. A **stop phrase** (كفاية، بس كده، خلاص، وقف، stop, enough) is still honoured while Q speaks: a
presentation ends as before (Q says "تمام."); a plain reply is cut like the panic key (`panic_stop`: queue dropped, page
audio paused, robot player restarted, gesture lowered, TV clip stopped) and Q says "تمام." (on the robot the ack is written
on the page only, its player is restarting at that moment).

**The repeat guard** (all modes, `--repeat-after`, default 60 s): a row answered within the last 60 s is not answered
again, unless the new sentence has a trigger word AND is a full match (score >= 0.95) AND has at least 3 content words.
Logged `repeat of <row> ignored (asked again within 60 s; say it with يا كيو to repeat)`. A different row is answered
normally; the wake reply is never a repeat. The fallback line ("معنديش المعلومة دي") is said at most once per
`--fallback-after` s (default 20).

**The fragment rule** (strict only): once the trigger is removed, a sentence with fewer than 2 content words (fewer than 3
when it came through the window, without a trigger) is answered only at a full match (score >= 0.95); the score is in
the log line (`ignored (2 content words, score 0.80 < 0.95: a fragment?) 712 Q07 ...`). So "في شهر ابريل" (0.8) inside a
window is ignored, "مكتبكم فين" (1.0) is answered, and "يا كيو في شهر ابريل" (two content words, said to Q by name) is answered.
Content words are what is left after the question words (مين ايه فين كام امتى ازاي ليه, who what where ...) and the
function words of `q_yanshee.STOP`. Keyword-level fragment resistance belongs in the brain's table.

Every sentence Q does not answer is still transcribed, shown dimmed on the page with the reason, and logged.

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

### Spoken evaluation

`tools/spoken_eval.py` answers "if someone says this question out loud, does Q pick the right row?" end to end, without
the robot: each question is spoken by a TTS voice (`--voice piper` by default, fast and local; `voicetut:Hassan` is
Egyptian and the harder, more realistic test), the audio goes through the same cleaning and recogniser as the live
pipeline (`--model cohere`: high-pass, spectral gate, Cohere transcribe-arabic + Sygma, hallucination filter), the
transcript through the wake-word split and `q_yanshee.best_answer`, and the row is compared with the expected title
(a case-insensitive substring; `(fallback)` = no row; an expected row the brain does not have is reported as "no such
row" and not scored). Cases come from a tab-separated file (`tools/cases_712.tsv`: the 17 demo-day questions in
several spoken forms plus existing rows and chatter) and/or `--from-brain` (every row's own Arabic question). `--noise 15`
mixes hall noise at that SNR, `--speed 1.1` a faster speaker, `--repeat N` re-runs with fresh noise, `--only 712` and
`--limit N` filter, `--json out.json` keeps the transcripts. Synthesised audio is cached in `~/.cache/q_spoken_eval/`;
below 5000 MiB of free GPU memory (the live pipeline is probably running) the recogniser goes to the CPU unless
`--device cuda` is given.

    python3 tools/spoken_eval.py --brain Q_Brain_Brief_Yanshee_ar.md --cases tools/cases_712.tsv --from-brain --voice voicetut:Hassan --noise 15 --json out.json
