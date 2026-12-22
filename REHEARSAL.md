# Q at 712 | The Cube Forum — what was built, and the rehearsal checklist

Show: Monday 7 Dec 2026. Everything below is committed (last `6351637`, pushed) and unit-tested; the items marked **HW**
have never run on the real robot or a TV and are what this rehearsal is for. The interactive copy of this checklist (verdicts
saved in the browser) is the "Q Rehearsal Checklist" artifact; the MC's cue sheet is the "712 Cue Sheet" artifact.

## 0. Added on 7 Dec (after the first rehearsal)

| Area | What changed |
|---|---|
| Voice | ElevenLabs Eleven v4, voice Haytham (`--speak elevenlabs:Haytham`, key in `.env`); Hassan stays the offline fallback. Every 712 answer carries delivery markers (2-4 `[[emotion:...]]` tags, `⏸` beats before punchlines, a few more gestures); the words are the director's script verbatim (the test compares words, not punctuation). Rotate the key after the show. |
| TV | With `--robot` the Yanshee wakes the meeting-room TV (192.168.89.46, paired 7 Dec with its own token) and serves the clips: `--tv "meeting room" --tv-off-after 3600`. Wake takes 15-25 s: wake it a few minutes before the first slide (`ssh pi@IP python3 q_tv.py --wake 192.168.89.46`). The real Cube logo on welcome/identity/finale. |
| Pictures | The director's pictures on the TV for Q02, Q03, Q06, Q07, Q09, Q13 and the team portrait for Q16 (`tv_media/dialogue/`); Q17 keeps the Cube finale (the team-photo slide was tried and dropped). |
| Awards | 61 people + 2 stage = 63 calls: Site, Admin and IT (Rising Line Award certificates) added. The start cue needs no call word and accepts the recogniser's spellings of الجوايز ("الجايز", "الجواز") and more MC phrasings (نبدأ التوزيع, نعلن الفايزين, نسلم الجوائز, نبدأ تكريم الفريق). |
| Gate | The scripted door: a whole 712 question is answered without the call word, including "عرفنا بنفسك" and "أنت عندك كام سنة". A scripted question matched at 0.8 keeps its answer over a guard word ("كيوب" heard as "كيو كود" had sent Q10 to the prices hand-off). |
| Alexandria | Call word required (by design). 275 spoken cases: "يا كيو، …" / "روبوت، …" / "… يا كيو" land 55/55; bare "كيو،" and "يا كيوب" are dropped by the recogniser half the time. Spellings folded in (`.agent_progress/alex_pass.md`). |
| Transfer | Nothing by hand: the show command copies `q_tv.py` and the changed `tv_media/` files to the Pi at start (md5). First start today: ~120 MB, 1-2 min on 2.4 GHz, robot near the access point. Brain, voice and sounds stream from the laptop. |
| Network | 7 Dec the office router gave the robot no IPv4 lease (dhcpcd: solicited, no offer, fell back to 169.254.133.10); it was reachable only over IPv6 link-local (`ssh pi@fe80::46d4:2eca:22be:f582%wlo1`). Recovery, lasts until the robot reboots: `ssh pi@fe80::46d4:2eca:22be:f582%wlo1 "sudo ip addr add 192.168.89.49/23 dev wlan0 && sudo ip route replace default via 192.168.88.1 dev wlan0"`, then `ping 192.168.89.49` and `curl http://192.168.89.49:9090/v1/devices/versions` from the laptop. Find the robot when it has no IPv4: `avahi-resolve -6 -n raspberrypi.local`. Ask IT for a DHCP reservation for b8:27:eb:20:d3:af after the show. |


## 1. What was added (5–6 Dec)

| Area | What it does | Where |
|---|---|---|
| 712 dialogue | The 17 director's answers, verbatim, as the first table of both brains; keywords for every spoken variant; gestures per answer (`[[gesture:...]]`), pauses before punchlines (`⏸`); the identity loop on the TV during Q01–Q16; the finale clip with music on Q17 | `Q_Brain_Brief_Yanshee_ar.md`, README "Presentations, pauses and gestures" |
| Show mode | `--wake strict`: Q answers only a sentence with كيو / روبوت / Q / robot, or within 10 s of a bare "يا كيو" ("أيوه، اتفضل"). Busy gate (ignores the hall while Q talks), repeat guard (same answer not twice in 60 s), fragment-proof keywords (the 252-case fragment test) | `asr/live_arabic_web.py`, FINDINGS §10l |
| Panic key | Esc anywhere on the laptop: cuts the voice (robot + laptop), drops the queue, stops slides and the TV, lowers the arms. Page STOP button, `POST /stop`. Stop phrases (كفاية / خلاص / بس كده / stop) do the same by voice | `asr/panic_key.py`, README "Panic key" |
| Awards ceremony | 61 people + 2 stage announcements (incl. the Finance, Site, Admin and IT certificates added 6-7 Dec), called by prize tier: certificates → medals → trophies → big trophies → stage. Tier card, award card, photo clip with drum roll + applause; Q says award, prize, studio, the name, reads the note, then claps with both arms while an applause clip (`sounds/applause.wav`, 4.5 s) plays from Q's own speaker. Voice: "يا كيو يلا" / "يلا نكرم الفريق" to start, التالي / ارجع / award or tier name to jump, "اقفل التكريم" to end. Keys: → ← (also shift+→ ←), Esc once stops a call, Esc twice ends; a finished ceremony resumes at the next person | `q_awards.py`, `tv_media/awards/`, README "Awards ceremony" |
| Clap gesture | `clap`, `clap x2`: arms forward, 1.4 claps/s for 4.2 s, MuJoCo-checked clearances, always opens the arms before lowering | `q_gestures.py`, `.agent_progress/clap.md` |
| Visuals | Welcome clip in the brochure theme, 60 s identity loop, 75 s finale (dim to black, the Cube mark, piano). Award frames: department tint + full name (CDS blue, CTS green, OPET violet with the OPET logo, Management gold), prize badge with pictogram, award in red, Arabic + English name; portraits framed on the face | `scripts/build_tv_media.py`, `scripts/build_awards_media.py` |
| Tools | Spoken bench (TTS → live recogniser → matcher): 173/181 = 95.6 %; PDF brief builder (19 pages); awards media builder | `tools/spoken_eval.py`, `scripts/build_brief_pdf.py` |
| Final review fixes | Esc busy-clock, worker crash guard, held Esc, cut() race, laptop fallback when the robot speaker fails, loose award triggers, tbd clips, q_tv tests | FINDINGS §10m |

## 2. Commands

```bash
cd ~/Downloads/humanoid_robot/llm_model
arp -a | grep -i b8:27:eb:20:d3:af                       # the robot's IP today (192.168.89.49 on 7 Dec); works once it has answered a ping
sudo arp-scan --localnet | grep -i b8:27:eb                # the sure way: every Raspberry Pi on the LAN (the robot is the only one)
ping -c 2 192.168.89.49 && curl -s http://192.168.89.49:9090/v1/devices/versions   # the robot answers and its REST API is up
python3 asr/robot_audio.py 192.168.89.49 --latency       # beep through the robot, timed on its own mic
python3 asr/robot_audio.py 192.168.89.49 --volume 70
python3 asr/robot_audio.py 192.168.89.49 --out anker --play asr/tts_samples/voicetut_Hassan.wav   # the Anker speaker (paired 6 Dec)
python3 q_tv.py --scan                                   # the TVs on the network
# the show (7 Dec): Haytham, robot mic, voice through the Anker, TV on the robot, TV on for an hour of idle
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak elevenlabs:Haytham --robot 192.168.89.49 --wake strict --panic-key esc --robot-out anker --tv "meeting room" --tv-off-after 3600 --log debrief/$(date +%F).log
# without the Anker: drop --robot-out anker; offline voice: --speak voicetut:Hassan
ssh pi@192.168.89.49 "python3 q_tv.py --wake --tv 192.168.89.46"     # wake the TV from the robot a few minutes before the first slide
# awards only, armed at recipient N
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan --robot 192.168.89.49 --wake strict --awards-start 1
# first clap, robot held (checklist in .agent_progress/clap.md)
python3 q_gestures.py --robot 192.168.89.49 "clap x2"
```

Then open http://127.0.0.1:8765 and press Start. Keep that page focused during the show (arrow keys).

## 3. Test cases (robot + TV connected)

Mark each PASS / FAIL and note what happened. "Log" = the terminal running live_arabic_web.py.

### A. Connections
| # | Do | Expect |
|---|---|---|
| A1 | `ping` the robot IP; `ssh pi@IP` once | replies; ssh works (pi / raspberry) |
| A2 | `robot_audio.py --latency` | one beep from the robot, latency printed (< 1 s) |
| A3 | `robot_audio.py --volume 70` | volume set; adjust for the hall later |
| A3b | Anker on; `robot_audio.py --out anker --play asr/tts_samples/voicetut_Hassan.wav` | Q's voice from the Anker, no stutter; then run the show with `--robot-out anker` and watch for stutter during a long answer (Wi-Fi + Bluetooth share the Pi's antenna) |
| A4 | `q_tv.py --scan` | the hall TV listed (note its IP/label) |
| A5 | Start the show command; open the page | log shows the brain rows, the TV, "panic key: esc" with NO "WARNING: no panic key"; awards "loaded 63" |
| A6 | Press Start on the page | level meter moves when you speak near the robot |

### S. Anker PowerConf speaker (paired with the robot 6 Dec; `--robot-out anker`)
| # | Do | Expect |
|---|---|---|
| S1 | Switch the Anker on near the robot, wait 10 s | `ssh pi@IP 'printf "info F4:9D:8A:5D:18:6D\nquit\n" | bluetoothctl'` shows Connected: yes (the Pi's bluez 5.43 ignores command arguments and waits on stdin, so pipe the commands) (trusted, no pairing mode needed) |
| S2 | `robot_audio.py IP --out anker --play asr/tts_samples/voicetut_Hassan.wav` | Q's voice from the Anker, clean for the full 10 s |
| S3 | Show with `--robot-out anker`; ask C01 | answer from the Anker, robot speakers silent |
| S4 | Ask C17 (longest answer + 75 s TV clip) **HW** | no stutter for the whole answer; if it stutters move the speaker 1 m from the robot, then fall back to the robot speakers |
| S5 | "كفاية" and Esc during an answer | voice cut within ~0.5 s on the Anker too |
| S6 | Speak right after an answer ends | Q hears you (Bluetooth adds 0.25 s to the gate; raise `--robot-tail` if the first word is lost) |
| S7 | Loudness on the speaker's buttons | back row hears; no distortion on C11/C17 |
| S8 | Switch the Anker off mid-show, ask a question **HW** | log "robot speaker failed -> laptop" or the robot speakers; the show goes on |
| S9 | Anker on the robot's USB (works, 6 Dec): mute LED OFF; show with `--robot-mic plughw:PowerConf --robot-out plughw:PowerConf` | Q hears you through the Anker and answers from it; repeat S3, S5, S6, B5 in this mode. A red LED = microphone muted |

### B. Wake and gates (strict mode)
| # | Say | Expect |
|---|---|---|
| B1 | "مين كيو؟" (no trigger) | log "not for Q", Q silent |
| B2 | "يا كيو" | Q: "أيوه، اتفضل" |
| B3 | "مين كيو؟" within 10 s of B2 | Q01 answer, identity loop on the TV, right hand raised |
| B4 | "يا كيو، مين كيو؟" in one sentence | Q01 again only if 60 s passed since B3, else log "repeat ... ignored" |
| B5 | Talk over Q while it answers | log "busy", nothing queued |
| B6 | Say "كفاية" while Q answers | voice stops, Q "تمام.", TV clip stops |
| B7 | Press Esc (terminal NOT focused) while Q answers | robot voice cut within ~0.5 s, arms lowered, TV stopped; log "panic" |
| B8 | Ask the next question right after B7 | answered normally (Q not "deaf") |

### C. The 17 answers (ask each with "يا كيو ..." as on stage; a catcher near the robot for bow/Hug)
| # | Question (short) | Expect on robot / TV |
|---|---|---|
| C01 | مين كيو | raise right, identity loop |
| C02 | هتحل محل المعماريين | gesture + pause before the joke |
| C03 | المشروع المعماري الناجح | three points as sentences |
| C04 | كيوب في نهاية 2027 | |
| C05 | بتشتغل 24 ساعة مش ناوي تطلب مرتب | pause then punchline; also try "يا كيو مرتبك كام" |
| C06 | هتاخد مكان دكتور أشرف | head turn |
| C07 | التخرج في أبريل 2027 | answered ONCE even if you say it in two halves |
| C08 | بتواكب التطور إزاي | |
| C09 | عندك كام سنة | |
| C10 | أصعب حاجة اتعلمتها | |
| C11 | تستحق جايزة | Victory |
| C12 | مشروع في خمس دقايق | |
| C13 | أكتر حاجة نفسك تغيرها | |
| C14 | مين أكتر واحد بيشتغل | |
| C15 | رأيك في دكتور أشرف | bow — from the rest pose, robot steady **HW** |
| C16 | عايز حاجة قبل توزيع الجوائز | must NOT start the awards |
| C17 | الرسالة الختامية (بنحتفل بإنجازات فريق كيوب، هتقول إيه) | finale clip + music on the TV, Hug, **check the TV volume HW**; log "awards armed" at the end |

### D. Awards ceremony
| # | Do | Expect |
|---|---|---|
| D1 | After C17, press → (page focused) | intro clip, tier card "شهادات التقدير", award card, first recipient; Q says award + prize + studio, pause, clap on the name **HW** |
| D2 | Watch the first call | photo reveal coincides with the name (log prints the cast-to-name gap; tune REVEAL_PAUSES in q_awards.py if off) |
| D3 | Hold the robot for the first clap | both shoulders reach 170/10; if a servo stops short use 165/15 (clap.md) |
| D4 | → from another window (terminal, browser bar) | still advances (global key); shift+→ too |
| D5 | "يا كيو التالي" / "التالي" while running | next person |
| D6 | "ارجع" / ← | previous person again |
| D7 | "يلا" alone while running | nothing (log "dropped") |
| D8 | "جائزة الركيزة" | jumps to the first Pillar recipient; "الدروع" jumps to the trophies tier card |
| D9 | A person with a note (Karim Ashraf, Toqa, Adel, Lamiaa ...) | the Arabic note is read after the name |
| D10 | Esc once during a call | that call stops (voice + clip); → continues with the next |
| D11 | Esc twice within 3 s while running | outro clip, "مبروك لكل الفريق" spoken AFTER the 2 s cooldown; → then resumes at the next person |
| D12 | "اقفل التكريم" | ends the ceremony |
| D13 | "خلص التكريم؟" (question) | does NOT end it |
| D14 | Recipients 62 and 63 | card, then the "?" suspense clip with the tension bed |
| D15 | `--awards-start 30` run | armed at start; first → calls recipient 30 without the intro |

### E. Robustness
| # | Do | Expect |
|---|---|---|
| E1 | Unplug/turn off the robot's Wi-Fi mid-answer (optional) | log "robot speaker failed -> laptop", the reply plays from the laptop |
| E2 | Press Esc twice fast (< 1 s) | one panic only; no traceback in the log |
| E3 | Leave the show idle 5 min | TV still on (or off after `--tv-off-after`); next question still answered |
| E4 | 50 claps in a row (D run-through) | shoulder servos not hot to the touch; arms always return to rest |

## 4. Known decisions to confirm with the director
- The welcome/identity/finale screens carry the Cube Consultants logo from the company profile (the Q mark was dropped on 6 Dec).
- Big trophies (6 managers) are called after the plain trophies; the 2 stage awards last.
- Names in Arabic: `tv_media/awards/names_ar.tsv` (review ميريل، عبدول، آلاء), then `python3 scripts/build_awards_media.py --data-only`.
