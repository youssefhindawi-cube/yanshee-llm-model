# Q robot — open items (22 Dec 2026)

Short form for the project plan. One line per item; **show** = found live on 7 Dec at 712 | The Cube Forum, worked around by hand.
Details: REHEARSAL.md (show), the *Yanshee Hardware Test Plan* page (hardware rows, measured results, parked items).

## A. Show pipeline (llm_model)

- [ ] **R1 show** DHCP reservation for the robot (MAC b8:27:eb:20:d3:af → 192.168.89.49); static fallback in `/etc/dhcpcd.conf` meanwhile
- [ ] **R2** `--robot auto`: find the robot by mDNS/MAC (IPv4, then IPv6) instead of a typed IP
- [ ] **R3 show** Robot clock: NTP from the office, or set from the laptop at start
- [ ] **R4 show** Wi-Fi link from the robot 5× slower than the laptop's (170 ms): AP in the room or voice over USB
- [ ] **R5** Old Pi stack (Raspbian 9, bluez 5.43): piped `bluetoothctl` only, no Bluetooth mic; no upgrade without a spare SD image
- [ ] **A1** Anker connected? self-test at start, fall back to the robot's speakers with a warning
- [ ] **A2 show** Loud room: USB PowerConf as mic (`--robot-mic plughw:PowerConf`), MC within 0.5 m, higher threshold
- [ ] **T1 show** Confirm the robot's pairing with the Dr's meeting room TV (192.168.89.149); file tokens by TV MAC
- [ ] **T2** Pre-wake the TV at start (`--tv-prewake`) so the first slide is on time
- [ ] **T3** Office has two identical TVs: label always explicit, never `--tv auto`
- [ ] **D1** Rerun the spoken bench after the 7 Dec matcher changes (`tools/spoken_eval.py`, ≥ 95.6 %)
- [ ] **D2** MC brief: Alexandria cues need "يا كيو" (bare "كيو" dropped 36/55)
- [ ] **D3** Keep the MC script off "قبل توزيع الجوائز" / "بنحتفل بإنجازات فريق كيوب" (self-answering)
- [ ] **D4** Gestures vs voice on the real robot: marker timing, bow/Hug/Victory/scared, first real clap, 50-clap heat
- [ ] **D5** Debrief of 7 Dec from the terminal log (which answers landed)
- [ ] **W1** Director: Arabic names (ميريل، عبدول، آلاء), tier order, two stage awards; then `build_awards_media.py --data-only`
- [ ] **W2** Re-time `REVEAL_PAUSES` with the real clip and applause
- [ ] **W3** Generate the ceremony-order Excel from `awards.json` (`--xlsx`) instead of by hand
- [ ] **H1** Rotate the ElevenLabs key (pasted in chat 7 Dec); `.env` only
- [ ] **H2** Commit REHEARSAL.md edits (Network row, Anker check) and this file
- [ ] **H3** Flaky `test_gestures.py::test_failures_do_not_raise` in the full run
- [ ] **H4** Keep the operator's one-line `!` commands in REHEARSAL.md current (robot/TV/sudo are hands-on only)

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
