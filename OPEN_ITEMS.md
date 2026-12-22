# Q robot — open items (22 Dec 2026)

Short form for the project plan. One line per item; **show** = found live on 7 Dec at 712 | The Cube Forum, worked around by hand.
Details: REHEARSAL.md (show), the *Yanshee Hardware Test Plan* page (hardware rows, measured results, parked items).

## A. Show pipeline (llm_model)

- [ ] **R1 show** Network plan for the next event (section N below): own router, DHCP reservation, static fallback, pre-show checks
- [ ] **R2** `--robot auto`: find the robot by mDNS/MAC (IPv4, then IPv6) instead of a typed IP
- [ ] **R3 show** Robot clock: NTP from the office, or set from the laptop at start
- [ ] **R4 show** Robot Wi-Fi load: USB PowerConf instead of Bluetooth, TV served from the laptop, media copied the day before (part of N)
- [ ] **R5** Old Pi stack (Raspbian 9, bluez 5.43): piped `bluetoothctl` only, no Bluetooth mic; no upgrade without a spare SD image
- [ ] **A1** Anker connected? self-test at start, fall back to the robot's speakers with a warning
- [ ] **A2 show** Loud room: USB PowerConf as mic (`--robot-mic plughw:PowerConf`), MC within 0.5 m, higher threshold
- [ ] **A3** USB PowerConf test on the robot, in a room (never done in front of the pipeline): Anker on the Pi's USB, Bluetooth off, `--robot-mic plughw:PowerConf --robot-out plughw:PowerConf`; check card PowerConf in `arecord -l`, first-word lag, no echo of Q's own voice, call word from 2 m and 5 m in room noise, the MUTE button (red LED kills the mic silently), zeros when nobody speaks do not stall the recogniser; compare with the robot's own mic; result → REHEARSAL.md and the show command
- [ ] **T1 show** Confirm the robot's pairing with the Dr's meeting room TV (192.168.89.149); file tokens by TV MAC
- [ ] **T2** Pre-wake the TV at start (`--tv-prewake`) so the first slide is on time
- [ ] **T3** Office has two identical TVs: label always explicit, never `--tv auto`
- [ ] **D1** Rerun the spoken bench after the 7 Dec matcher changes (`tools/spoken_eval.py`, ≥ 95.6 %)
- [ ] **D2** MC brief: Alexandria cues need "يا كيو" (bare "كيو" dropped 36/55)
- [ ] **D3** Keep the MC script off "قبل توزيع الجوائز" / "بنحتفل بإنجازات فريق كيوب" (self-answering)
- [ ] **D6** Q15 fired twice unasked on 7 Dec (17:51, 17:53) and was cut both times: find the phrase, narrow its keywords, rerun the bench
- [ ] **H5** Always run the show with `--log debrief/<date>.log` (7 Dec left no transcript; the ElevenLabs history was the only record)
- [ ] **D4** Gestures vs voice on the real robot: marker timing, bow/Hug/Victory/scared, first real clap, 50-clap heat
- [x] **D5** Debrief of 7 Dec (section C below, from the ElevenLabs history; no terminal log was written)
- [ ] **W1** Director: Arabic names (ميريل، عبدول، آلاء), tier order, two stage awards; then `build_awards_media.py --data-only`
- [ ] **W2** Re-time `REVEAL_PAUSES` with the real clip and applause
- [ ] **W3** Generate the ceremony-order Excel from `awards.json` (`--xlsx`) instead of by hand
- [ ] **H1** Rotate the ElevenLabs key (pasted in chat 7 Dec); `.env` only
- [ ] **H2** Commit REHEARSAL.md edits (Network row, Anker check) and this file
- [ ] **H3** Flaky `test_gestures.py::test_failures_do_not_raise` in the full run
- [ ] **H4** Keep the operator's one-line `!` commands in REHEARSAL.md current (robot/TV/sudo are hands-on only)

## N. Network plan for the next event (so the 7 Dec outage cannot repeat)

On 7 Dec the room filled with guests' phones; the office router stopped answering the robot's DHCP requests (no lease → no IP, no
internet, no TV) and the robot's 2.4 GHz link ran at 170–260 ms. Both are prevented by taking the robot off the shared network.

- [ ] **N1** Own show network: a travel router or AP in the room on channel 1 or 11, its own SSID with a password, no guests; robot, laptop and TV on it, laptop wired to the router. Bought/borrowed and configured a week before.
- [ ] **N2** Fallback if the show must use the office Wi-Fi: IT reservation for the robot's MAC `b8:27:eb:20:d3:af` → 192.168.89.49, and IT told the date so the guest pool is enlarged (or guests go to a separate SSID).
- [ ] **N3** Static fallback on the Pi so a silent DHCP server no longer takes the robot down: `/etc/dhcpcd.conf` `profile static_wlan0` (192.168.89.49/23, router 192.168.88.1, DNS 192.168.88.1) + `fallback static_wlan0` on wlan0. Same for the show router's subnet.
- [ ] **N4** Robot clock set from the laptop at pipeline start (`sudo date -s @<epoch>` over ssh) so it needs no internet; time zone to Africa/Cairo.
- [ ] **N5** Less traffic on the robot's radio: USB PowerConf as mic and speaker (Bluetooth off), `--tv-via laptop` so the laptop serves the TV clips, `tv_media/` copied the day before (no 120 MB at start).
- [ ] **N6** Pre-show check at T-60 and T-10, written in REHEARSAL.md: `hostname -I` on the Pi, ping < 50 ms from the laptop, REST answers, Anker connected, TV wakes, `--log` on; go/no-go before guests enter.
- [ ] **N7** Robot within 3 m of the AP, line of sight, off the charger; nobody's phone hotspot on the same channel.

## B. Hardware test plan — still to run (yanshee_sim)

Measured so far: 31 of 74 rows (A1–A7, B1–B6, B8, C1–C5, D2, D3, D7, E1, E5–E8, G2, G5, H1, H3, H8); 5 partial (D1, H5, H6, H9, H11).

- [ ] **Retests** The 9 Nov speed-2 fall: 3 walks full battery + 3 at 60 %, catcher ready · E7 balance standing, finger pushes · E8 face-down get-up until one ends wide · D3 backward-left · D2 speeds 3–4 · A2/I2 on the travel router, laptop wired
- [ ] **D Locomotion** D1 stops at speeds 3/5 + settle gate · D4 turning built-ins (°/s) · D5 heading drift · D6 venue floor · D8 walking at 40 % / 32 %
- [ ] **B Servos** B7 heat after 20 min of dances · B5 low-side limits and LeftHipFB 171
- [ ] **E Safety** E2 fall event < 1 s · E3 STOP drill (Esc, head button) · E4 dead-man when the tablet drops
- [ ] **F Layers** F1–F7 arms/head while walking (what wins: gait, command, bus)
- [ ] **G Motions** G1 list + durations · G3 sim-made motion through the gate at half speed · G4 dances with music · G6 routine ×3 clean
- [ ] **H Peripherals** H2 face enrolment ≥ 80 % · H4 built-in mic/Chinese ASR · H5 100 % loud enough for the hall · H6 LED timing vs sim · H7 buttons · H9 gamepad pairing · H10 HDMI desktop · H11 10-min idle
- [ ] **I Endurance** I1 45-min slot, battery curve · I2 Wi-Fi at the stand · I3 failure drills · I4 two-person dress rehearsal, go/no-go list
- [ ] **Decisions** One get-up owner (firmware fall manager vs GUI, C4) · charger voltage curve (A5) · pairing LEDs/name pattern (A1) · motion-list fixture refresh (A7)
- [ ] **Q Home sheet** Q1–Q8 exercised by the 7 Dec show but never ticked; tick or drop
- **Parked (12, by choice)** balance on the robot · SwayStep · mat get-up · wide stance after Base_GetupF · direct `/operation_cmd` path · sim turning ½ · damping refit · continuous session replay · fall-management on/off · encoder reads during motions · 5 GHz USB Wi-Fi · speeds 3–4 un-ramped

## C. Debrief of 7 Dec (from the ElevenLabs history, `debrief/2026-12-07_elevenlabs_history.json`)

No `--log` was given, so the terminal was the only transcript and it is gone. Every sentence Q spoke went through ElevenLabs
(no automatic fallback voice exists), so the account history is complete for what Q said; what was *heard* is lost.

**Night rehearsal, 01:13–01:31:** Q01–Q17 spoken in order; one misroute (01:20, a Q10 question hit the prices guard, fixed the same
night); awards run-through 01:25–01:31 with the start cue, certificates, a jump to the trophies, the two stage awards and the end.

**Show, 17:24–17:55 (31 min):**

| Time | What Q said | Landed? |
|---|---|---|
| 17:24, 17:30, 17:43, 17:49 | Fallback "معنديش المعلومة دي" ×4 | ✗ call word heard, question not matched |
| 17:26 | "Opet visuals" row (OPET studio services) | ? off-script row, asked or misrouted |
| 17:48 | Q01 Who is Q, all 5 pieces | ✓ |
| 17:49 | Q05 salary | ✓ |
| 17:50 | Q06 take Dr Ashraf's place | ✓ |
| 17:51:01 | Q15 opinion of Dr Ashraf, cut after 2 of 3 pieces | ✗ fired unasked, cut |
| 17:51:11 | Q07 graduation, all 6 pieces | ✓ |
| 17:52:59 | Q15 again, cut after the first piece | ✗ fired unasked, cut |
| 17:55 | Q09 how old, all 3 pieces | ✓ last words of the show |
| — | Q02, Q03, Q04, Q08, Q10–Q14, Q16, Q17 | never spoken |
| — | Awards ceremony through Q | never started |

Score: 5 of 17 answers delivered in full (Q01, Q05, Q06, Q07, Q09), 4 fallbacks, 1 off-script answer, Q15 twice unasked.
Whether the remaining 11 questions were dropped from the programme or lost to Q is not in this record: to be filled in by the operator.
