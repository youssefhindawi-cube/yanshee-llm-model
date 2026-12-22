# Q robot — open items (22 Dec 2026)

Plain-language list for the project plan. One line per item. **show** = a problem we hit live on 7 Dec at 712 | The Cube Forum
and only patched by hand on the day. Technical details live in REHEARSAL.md and the *Yanshee Hardware Test Plan* page.

## A. The show setup

**Network and the robot's computer**
- [ ] **R1 show** Make sure the robot always gets onto the network, even in a room full of phones (full plan in section N).
- [ ] **R2** Let the laptop find the robot by itself instead of someone typing its address before every show.
- [ ] **R3 show** The robot's clock runs wrong whenever it has no internet; have the laptop set the robot's time at every start.
- [ ] **R4 show** The robot's Wi-Fi was doing too many jobs at once (voice down, microphone up, TV video out, Bluetooth). Move the TV video and the speaker off the robot's radio.
- [ ] **R5** The robot runs 2017-era software. Some checks need special commands and a Bluetooth microphone is impossible. Do not upgrade it without a backup copy of its memory card first.

**Sound**
- [ ] **A1** At start, check the Anker speaker is actually connected; if not, warn and use the robot's own speaker.
- [ ] **A2 show** In a noisy room the robot hears everyone. Use the Anker plugged in by USB as the microphone (it cancels echo and noise) and have the presenter speak within half a metre.
- [ ] **A3** Try the Anker over USB as both microphone and speaker on the real robot in a real room. Check: the robot sees it, how quickly the first word comes out, no echo of Q's own voice, the call word works from 2 m and 5 m with people talking, the mute button really mutes, and silence does not confuse the recogniser. Compare with the robot's own microphone.

**TV**
- [ ] **T1 show** Confirm the robot is paired with the TV in the Dr's meeting room. Today we only know it is paired with the other meeting-room TV.
- [ ] **T2** Wake the TV when the show starts, not at the first picture, so the first slide is on time (the TV takes 15–25 s to wake).
- [ ] **T3** The office has two identical TVs. Always name the TV in the start command; never let the system pick one.

**Dialogue**
- [ ] **D1** Re-run the automatic "say every question in different ways" test after the 7 Dec fixes to confirm nothing got worse.
- [ ] **D2** Tell the presenter: for the Alexandria presentation cues say "يا كيو" in full. The recogniser often drops a bare "كيو".
- [ ] **D3** Keep two phrases out of the presenter's own speech, "قبل توزيع الجوائز" and "بنحتفل بإنجازات فريق كيوب", because Q answers them even without being called.
- [ ] **D6** On 7 Dec Q started answering question 15 twice without being asked and was cut off both times. Find which phrase set it off and tighten it.
- [ ] **D4** Check the gestures against the voice on the real robot: do they land on the right word, do the bow, hug, victory and scared moves work from standing, does the clap overheat the shoulders after 50 repeats.
- [x] **D5** Write up what happened on 7 Dec (section C).
- [ ] **H5** Always start the show with the log file switched on. On 7 Dec nothing was saved and we had to reconstruct the day from the voice provider's records.

**Awards ceremony**
- [ ] **W1** Get the director's final word on three Arabic names (ميريل، عبدول، آلاء), the order of the award tiers and the two "announced on stage" awards, then rebuild the clips.
- [ ] **W2** Time the pause after each name with the real clip and real applause.
- [ ] **W3** Produce the ceremony-order Excel automatically from the awards data instead of by hand, so they never disagree.

**Housekeeping**
- [ ] **H1** Change the ElevenLabs voice key: it was pasted in a chat on 7 Dec.
- [ ] **H2** Commit the checklist edits.
- [ ] **H3** One automatic test fails only when the whole test suite runs together; find out why.
- [ ] **H4** Keep the short copy-paste commands for the operator up to date in REHEARSAL.md; the assistant cannot touch the robot or the TV itself.

## N. Network plan for the next event

What happened on 7 Dec: the room filled with guests' phones. The office network stopped giving the robot an address, so the robot
had no connection, no internet and no way to reach the TV. Even after we fixed the address by hand, the robot's Wi-Fi stayed five
times slower than the laptop's in the same room. The cure is to stop sharing the guests' network.

- [ ] **N1** Bring our own small Wi-Fi router for the show. Only the robot, the laptop and the TV go on it; the laptop by cable. Set it up and test it a week before.
- [ ] **N2** If the show must use the office Wi-Fi: ask IT to reserve a fixed address for the robot and tell IT the date so guests do not use up the addresses.
- [ ] **N3** Give the robot a fallback address of its own, so a silent network never leaves it with nothing again.
- [ ] **N4** Have the laptop set the robot's clock at every start, so the robot never needs the internet for the time.
- [ ] **N5** Take load off the robot's radio: speaker and microphone by USB cable instead of Bluetooth, TV video sent from the laptop, and all media copied to the robot the day before.
- [ ] **N6** A written pre-show check one hour and ten minutes before: robot answers, speaker connected, TV wakes, log on. Go or no-go before the guests come in.
- [ ] **N7** Keep the robot within 3 m of the router, in line of sight, unplugged from the charger, and ask nobody to run a phone hotspot nearby.

## B. Hardware tests still to run on the robot

31 of the 74 planned checks have been measured; 5 are half done. Each line below is one group of checks from the *Yanshee Hardware Test Plan* page.

- [ ] **Retests** Repeat the walk that made the robot fall on 9 Nov, with a full and a 60 % battery and someone ready to catch · the balance feature standing still · a face-down get-up repeated until a leg ends wide · the backward-left step · walking speeds 3 and 4 · network latency on our own router.
- [ ] **Walking** How it stops at higher speeds · how fast it turns · how much it drifts off a straight line · the venue's floor · walking on a low battery.
- [ ] **Motors** Do the motors overheat after 20 minutes of dancing · the untested end of two joint ranges.
- [ ] **Safety** Does it notice a fall within a second · the stop drill (keyboard and the red head button) · does it stop by itself when the tablet disconnects.
- [ ] **Arms while walking** Seven checks on whether arms and head can move during a walk and what wins when two commands clash.
- [ ] **Motions** List and time the built-in moves · play a move made in the simulator at half speed · dances with music · the full routine three times clean.
- [ ] **Senses and extras** Face recognition on three people · the built-in microphone · is full volume loud enough for a hall · LED timing · the buttons · the game controller · plugging in a monitor · what it does after 10 idle minutes.
- [ ] **Endurance** A 45-minute slot with battery readings · Wi-Fi at the stand · failure drills · a full two-person dress rehearsal with a go/no-go list.
- [ ] **Decisions** Who stands the robot up after a fall, the robot itself or our software · the charging curve · the pairing light colours · refresh the list of built-in moves.
- [ ] **Home sheet** The eight laptop-and-TV checks were all exercised by the 7 Dec show but never ticked on the page.
- **Parked on purpose (12)** balance while walking · our own walking gait · getting up from a mat · the wide stance after a get-up · a faster command path · simulator turning · simulator tuning · replaying a whole session · fall manager on/off · reading joints during a move · a 5 GHz Wi-Fi adapter · walking speeds 3–4 without the ramp.

## C. What happened on 7 Dec

No log was switched on, so the only record is the voice provider's history: every sentence Q spoke, with the time. What Q
*heard* was not saved.

**The night before (01:13–01:31):** all 17 answers spoken in order, one wrong answer to question 10 (fixed the same night), and a
run-through of the awards ceremony from the start cue to the end.

**The show (17:24–17:55, 31 minutes):**

| Time | What Q said | Result |
|---|---|---|
| 17:24, 17:30, 17:43, 17:49 | "I don't have that information" four times | ✗ Q was called but did not recognise the question |
| 17:26 | An answer about the OPET studio's services | ? not one of the 17 questions |
| 17:48 | Q1 Who is Q | ✓ complete |
| 17:49 | Q5 the salary | ✓ complete |
| 17:50 | Q6 taking Dr Ashraf's place | ✓ complete |
| 17:51 | Q15 opinion of Dr Ashraf, started without being asked | ✗ cut off |
| 17:51 | Q7 graduation | ✓ complete |
| 17:53 | Q15 again, without being asked | ✗ cut off |
| 17:55 | Q9 how old is Q | ✓ complete, the last thing Q said |
| — | Q2, Q3, Q4, Q8, Q10–Q14, Q16, Q17 | never spoken |
| — | The awards ceremony through Q | never started |

In short: 5 of the 17 answers were delivered, 4 times Q did not understand, once it answered something off-script, and question 15
fired twice on its own. Whether the other 11 questions were cut from the programme or lost because of Q is not in this record;
the operator should add that from memory.
