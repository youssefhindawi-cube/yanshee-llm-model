# Findings and work log — Q on Yanshee, laptop voice stack, Egyptian-Arabic speech-to-text

Last updated: 2026-11-04. Repo: `youssefhindawi-cube/yanshee-llm-model` (private). Work was done on an
HP Victus 16 laptop (Ubuntu, kernel 6.8, RTX 4060 Laptop 8 GB, 31 GB RAM, Python 3.10 user-site packages).

This file is the hand-over: what exists, what was measured, which data and models were used, what is still open.

---

## 1. What the project is

"Q" is Cube Consultants' company AI persona, meant to run on a UBTech Yanshee humanoid as a receptionist.
`q_yanshee.py` is a deliberately simple brain: keyword matching over the speech-ready answer table in
`Q_Brain_Brief_Yanshee.md` (public Part 1; internal Part 2 only with `--internal`). No LLM, no network,
answers capped at 60 words. The Markdown brief was produced by the user from `Q_Brain_Brief_Yanshee.pdf`.

The rest of the repo is laptop tooling built around it, and an investigation into Egyptian-dialect speech
recognition, which is the hard part of putting Q in front of Egyptian visitors.

## 2. Timeline of what was done

### 2026-10-29
- Read and tested `q_yanshee.py`. Self-test passes 11/12: "who founded the company" ties between the
  "What is Cube?" row (keyword `company`) and the founder row (keyword `founded`); the first row wins.
  Fix not applied yet: add the two-word keyword `who founded` to the founder row in the Markdown.
- Found two robot-side problems in the script (not fixed, needs the robot to test):
  - `listen()` calls `sync_do_voice_asr`, which in this Yanshee SDK is the Tuling chatbot endpoint, not
    dictation. The dictation functions are `sync_do_voice_iat` / `start_voice_iat` / `get_voice_iat` and the
    script never tries them.
  - On the robot the SDK import is `from YansheeRobot import YanAPI`; the script only tries `import YanAPI`
    (fine on a PC with `YanAPI.py` next to it; the SDK copy is in `../yanshee robot/yanshee/yanshee python library/YanAPI.py`).
  - Both Yanshee speech services are Chinese cloud services; English dictation is unverified.
- Laptop voice: installed espeak (robotic) then Piper neural TTS. Voices in `voices/`:
  `en_US-lessac-medium` (default, the user's choice), `en_US-ryan-high`, `en_GB-jenny_dioco-medium`,
  `ar_JO-kareem-medium` (Arabic, used to synthesise test clips). `--voice NAME` or `--voice espeak`.
- Laptop microphone for Q: Vosk offline recogniser (`stt/vosk-model-small-en-us-0.15` default,
  `stt/vosk-model-en-us-0.22-lgraph` larger). `--mic`, `--mic --ip X` (laptop mic + robot voice), `--stt NAME`.
  Piper-spoken English questions fed to Vosk route 9/9 correctly (after fixing "for cares" → "four cares",
  spoken years → digits, "he q" as wake phrase, and ignoring lone noise words).

### 2026-11-02
- Tested `MohamedAhmedAE/Whisper-large-V3-Arabic` (a LoRA adapter, see §5). Built `asr/test_arabic_whisper.py`.
- Built the live transcriber (`asr/live_arabic.py`, `asr/live_arabic_web.py`), see §4.
- Diagnosed the laptop microphone (§3) and the noise / wrong-words problems (§4).
- Researched the Open Universal Arabic ASR Leaderboard (§6), ran the Egyptian benchmark (§7),
  surveyed cloud services (§8), connected ElevenLabs (§8), checked the Claude API (§8).
- Created the git repo and pushed everything (§10).

### 2026-11-03
- Second Egyptian test set (`asr/clips_fabhaus30/`), Deepgram / Munsit / Speechmatics / Gemini adapters, the
  old-vs-new comparison and the final ranking across both 30-clip sets (§7, §8).
- Q in Egyptian Arabic: `Q_Brain_Brief_Yanshee_ar.md`, Arabic normalisation in `q_yanshee.py`, `asr/backends.py`
  (one call for Whisper / Cohere / Munsit), `live_arabic_web.py --model cohere|munsit --brain ...` (§10b).
- Q's voice: `asr/tts_backends.py` (VoiceTut-TTS local in its own venv, Munsit Faseeh cloud, Piper),
  `live_arabic_web.py --speak`, `q_yanshee.py --voice voicetut:NAME`; measurements, verdict and run commands in §10c.

### 2026-11-04
- The Yanshee's own microphone and speakers as the pipeline's audio (`asr/robot_audio.py`, `live_arabic_web.py --robot IP`);
  the PC keeps running the models. Robot facts, the ssh/ALSA pitfalls and measurements in §10d.

## 3. The laptop microphone: what is true

- Raw capture of the internal digital mic (PulseAudio source `...hw_sofhdadsp_6__source`, ALSA `hw:1,6`
  and `hw:1,7`) gives a weak signal buried in 48–80 Hz hum. A loudspeaker-loopback test looked flat, which
  led to a wrong early conclusion that the mic was dead.
- Through Edge/Chrome `getUserMedia` with echo cancellation, noise suppression and auto gain on, the very
  same PulseAudio source yields usable speech. The browser and `arecord` open the same device; only the
  processing differs. This is why `live_arabic_web.py` captures audio in the browser.
- The headset-jack input (`Mic2`) is silent when nothing is plugged in. The HP webcam has no USB audio.
- Mic gain was raised from 32% to 100% and left there. No kernel fix was found for raw capture
  (closest public report: HP OMEN 16, same Ubuntu/kernel, unresolved).
- Browser auto-gain makes pauses almost as loud as speech, which breaks energy-based voice detection.
  Silero VAD handles it.

## 4. Live Egyptian-Arabic transcriber (what exists and why it looks like this)

Files: `asr/live_arabic.py` (terminal), `asr/live_arabic_web.py` (browser capture + RTL web page at
http://127.0.0.1:8765), `asr/denoise.py`. Shared parts: `Transcriber` (Whisper large-v3 + adapter),
`SpeechDetector` (Silero VAD, energy fallback), `Highpass` + `SpectralGate`.

Design decisions, each backed by a measurement on the user's own recordings:
- **Browser captures the mic** (see §3). The page streams 16 kHz PCM to the Python server; results stream back
  over server-sent events; Arabic renders right-to-left properly (terminal rendering of Arabic was poor).
- **Silero VAD** instead of energy thresholds: 512-sample frames, start at probability ≥ 0.6 (`--vad`),
  quiet below 0.35, phrase ends after 800 ms quiet (`--silence`) or 1.2 s without clear voice.
- **Shorter phrases**: soft cut at the first ≥250 ms pause after 8 s, firm cut after 12 s, hard cap 15 s.
  Long (19–28 s) noisy segments made Whisper drift and loop ("أقرأ لكوشو كمية" repeated).
- **Greedy final decoding**: beam search (4) looked better in theory but produced repetition loops on the
  user's real phrases; greedy was the most stable. `--beams-final` exists if needed.
- **Repeat collapsing** of Whisper loops, **blacklist** of Whisper's stock noise outputs
  ("اشتركوا في القناة", lone "شكرا", "موسيقى", ...), **confidence flag**: mean token log-prob below −0.8
  is shown grey with "؟" and "(unclear)". On real audio this flagged exactly the garbage lines.
- **High-pass 100 Hz + spectral gate** before Whisper: measured effect small (±1 WER point; helps at 0 dB
  SNR), kept on because it is free and helps the hum-laden terminal path.
- What the noise actually was: through the browser, the user's captures had ~30 dB between speech and quiet
  and almost nothing below 100 Hz. Silero rated 82% of a "quiet" capture as voice, and one 19 s segment was
  unintelligible to every system: speech-like background (people talking, or speaking away from the laptop).
  No filter fixes that; a headset or close microphone does.
- Verified: 6/6 phrases on a clean 40 s synthetic recording and on a noise+hum+auto-gain simulated copy, via
  both the terminal and the browser path; live Egyptian speech from the user came through
  ("أنت بتهم لي إيه؟", "هل انت شغال كويس؟").
- Debug aid: `--dump DIR` saves 10 s of ambient audio after Start and every phrase (raw and cleaned) as WAV.

Hand-over command: `python3 asr/live_arabic_web.py`, then open http://127.0.0.1:8765 and press Start.

## 5. Whisper and the "Egyptian" adapter

- `MohamedAhmedAE/Whisper-large-V3-Arabic` is not a model but a 923 MB LoRA adapter (rank 128, alpha 32,
  targets q/k/v/out/fc1/fc2) on `openai/whisper-large-v3`, trained for one epoch of 50 steps at batch 2 on
  `MightyStudent/Egyptian-ASR-MGB-3` (reported WER 38% on its own eval).
- On the RTX 4060 in fp16: 3.1 GB VRAM, 4.9 GB peak while merging, 0.2–0.6 s per short clip.
- Result: on 7 synthetic clips the adapter's output was byte-identical to the base model; on the real
  Egyptian test set (§7) it improves WER by 0.14 points. **Worthless in practice.**

## 6. Leaderboard research (Open Universal Arabic ASR Leaderboard, elmresearchcenter)

- The leaderboard has **no Egyptian column**. Test sets: SADA (Saudi broadcast), Common Voice 18 (read MSA),
  MASC clean/noisy (multi-dialect YouTube), MGB-2 (Al Jazeera), Casablanca (8 dialects incl. Egyptian).
  Casablanca is the only dialect-speech proxy. Results are hard-coded in the Space's `app.py`.
- Casablanca WER, Oct 2026: Sygma-ASR-Arabic 44.7 (a decoding recipe on Cohere's model), Cohere
  transcribe-arabic-07-2026 45.7, Jais-ASR 46.6, Audar-ASR-V1-Turbo 47.0; whisper-large-v3 71.8 (rank 25/39).
- The project's paper (arXiv 2412.13788, Dec 2024) has the only true per-Egyptian numbers (SADA Egyptian
  subset, older models): Nvidia Arabic Conformer-CTC 41.0, whisper-large-v2 48.4, whisper-large-v3 59.3.
- Model facts: Cohere 2.1B params bf16 (4.1 GB, gated with auto-approval, Apache-2.0); Audar Turbo 2.3B
  (licence "other"); Jais-ASR 5.7B (11.5 GB, would need 8-bit on an 8 GB GPU).

## 7. Egyptian-dialect benchmark (the main result)

Harness: `asr/eval_casablanca_egypt.py`. Scoring: the leaderboard's `normalize_arabic_text` (copied verbatim
in `asr/sygma/sygma_asr.py`: strip punctuation and diacritics, unify hamza/alef forms, Eastern→Western digits,
attach و) with word and character Levenshtein error rates (NeMo not installed; same arithmetic).

| System | WER | CER | Time for 1.02 h | Breakdowns |
|---|---|---|---|---|
| Cohere transcribe-arabic-07-2026 + Sygma decoding | **26.95%** | **11.99%** | 120 s | 0 |
| Cohere, plain 8-beam (top hypothesis) | 27.43% | 13.00% | 119 s | 1 |
| Cohere, greedy | 28.32% | 13.22% | 77 s | 8 |
| Whisper-large-v3 + Egyptian LoRA adapter | 45.91% | 21.94% | 557 s | 3 |
| Whisper-large-v3 | 46.05% | 22.37% | 535 s | 4 |
| ElevenLabs Scribe, first 3 clips only | 25.8% (3 clips) | 14.6% (3 clips) | 2 s | 0 |

Thirty-clip comparison (2026-11-03; ElevenLabs Scribe v1, v2 and v3 each sent the first 30 clips, ~2 min of audio
per version, cached in `asr/results/casablanca_egypt/cache_elevenlabs*.jsonl`). Three clips whose reference is a
label rather than speech (`22_1` "[Music]", `37_3` "[screaming]", `42_4` "[noise]") are excluded from the
real-speech columns: every system transcribed the speech actually present in them. 27 real clips, 219 reference words.

| System | WER, 27 real clips | CER, 27 real clips | WER, all 30 |
|---|---|---|---|
| Cohere, plain 8-beam (local) | 33.0% | 13.9% | 36.2% |
| Cohere + Sygma (local) | 33.5% | 14.5% | 37.6% |
| Cohere greedy (local) | 34.9% | 14.6% | 38.1% |
| Munsit, CNTXT AI, model `munsit` (cloud, Arabic specialist, dialect auto-detected) | 37.2% | **12.9%** | 41.3% |
| ElevenLabs Scribe v3 (cloud, undocumented model id `scribe_v3`) | 43.3% | 18.5% | 48.6% |
| ElevenLabs Scribe v1 (cloud) | 46.0% | 19.5% | 50.9% |
| ElevenLabs Scribe v2 (cloud) | 47.0% | 19.7% | 51.8% |
| Deepgram Nova-3, `language=ar` (cloud) | 57.2% | 26.1% | 57.8% |
| Whisper-large-v3 (local) | 62.8% | 30.2% | 65.6% |
| Whisper + adapter (local) | 64.7% | 30.5% | 67.4% |

Per-clip wins (lowest WER, ties shared): Cohere + Sygma 19, Scribe v3 13, Scribe v1 10, Scribe v2 9, Whisper 4.
Deepgram (added 2026-11-03, 30 clips, $200 free credit, no card): 57.2% WER on the 27 real clips, 5 of 30 clips returned
empty, no punctuation, and it writes ه for ة (e.g. حاجه), which the leaderboard normalisation counts as errors; unifying
ة/ه only moves it a few points, so it remains below ElevenLabs and well below Cohere. Per-clip wins with Deepgram in the
mix: Cohere 21, Scribe v3 14, Deepgram 5, Whisper 4. Full-set run deliberately not done.

Munsit (added 2026-11-03, 30 clips, free plan 10,000 credits, no card, ~200 credits used): 37.2% WER / 12.9% CER on
the 27 real clips, second only to Cohere on WER and the best CER of every system. Its errors are mostly character-level
(split or merged words such as "اه بل", "كدهفضل"), never an empty output. Per-clip wins with Munsit in: Cohere 19,
Scribe v3 12, Munsit 11, Deepgram 4, Whisper 3. Adapter: `cloud:munsit` (x-api-key, `MUNSIT_API_KEY` in .env).
Clips with zero word errors: Cohere 4, Scribe v1 4, Scribe v2 4, Scribe v3 3, Whisper 1.

Reading: Cohere stays ~10 WER points ahead of the best ElevenLabs model; Scribe v3 is the best ElevenLabs version
(3–4 points better than v1/v2, which are indistinguishable); the three Cohere decodings are within noise on 27
clips (on all 846, Sygma leads). ElevenLabs' characteristic failure is inventing words on utterances under ~2 s.
`scribe_v3` is accepted by the API but absent from ElevenLabs' reference and changelog as of 2026-11-03: treat as a
preview. Harness providers: `cloud:elevenlabs` (v2), `cloud:elevenlabs-v3`, `cloud:elevenlabs-v1`.

### Second Egyptian set: fabhaus30 (2026-11-03), and the old-vs-new comparison

Motivation: a concern that Cohere might have been trained on Casablanca. Second set: 30 clips drawn (seed 42, 2–15 s,
>= 3 words) from the test split of `fabhaus/masri_audio_transcription` (Hugging Face, MIT, Nov 2024; natural Egyptian
conversation, human-written transcripts, provenance undocumented). Stored in `asr/clips_fabhaus30/` (3.8 MB, 119 s,
309 words) with `refs.jsonl`; run with `--dataset fabhaus30`; results in `asr/results/fabhaus30/`;
`asr/compare_sets.py` prints old vs new. Candidates rejected: `Yousef1258852/arabic-asr-egyptian-eval` (no audio),
`ehabnegm/masri-podcast-300h` (ASR-made transcripts, Levantine samples), `NightPrince/MasriSpeech-Test` (no text),
`ismaeeelxd/Egyptian-Arabic-Lectures` (30 s clips, 303/305 with English, Gemini-made transcripts). Note: the
inspection downloaded two full test splits (~550 MB) before the user asked to limit traffic; avoid that next time.

WER on 27 (Casablanca) / 30 (fabhaus30) real-speech clips. "Unified" additionally maps ى→ي and ة→ه, because Cohere
writes word-final ى on the new set ("فى", "اللى") and Deepgram writes ة as ه, which the leaderboard normalisation
counts as errors although they are spelling conventions.

| System | Casablanca 30, strict | Casablanca 30, unified | fabhaus30, strict | fabhaus30, unified |
|---|---|---|---|---|
| Munsit | 37.2 | 36.3 | **25.4** | **25.4** |
| Speechmatics (batch v2, `ar`, enhanced; free 240 min/month) | 40.9 | 37.7 | 29.2 | 26.4 |
| ElevenLabs v2 | 47.0 | 44.7 | 29.2 | 29.2 |
| ElevenLabs v1 | 46.0 | 43.7 | 29.5 | 29.5 |
| Cohere + Sygma | 33.5 | 31.2 | 35.9 | 30.5 |
| Cohere greedy | 34.9 | 32.6 | 36.9 | 31.5 |
| Cohere beam8 | **33.0** | **30.7** | 38.3 | 32.9 |
| Deepgram Nova-3 | 57.2 | 51.6 | 36.9 | 35.9 |
| Whisper-large-v3 | 62.8 | 61.4 | 36.3 | 36.3 |
| Whisper + adapter | 64.7 | 63.3 | 36.6 | 36.6 |
| ElevenLabs v3 | 43.3 | 40.5 | 45.1 | 45.1 |

Per-clip wins (strict): Casablanca — Cohere+Sygma 16, Cohere beam8 15, ElevenLabs v3 12, Munsit 9; fabhaus30 — Munsit 22,
ElevenLabs v2 21, ElevenLabs v1 19, Whisper 17, Cohere+Sygma 11.

Added 2026-11-03: **Speechmatics** (second-best cloud after Munsit on both sets; drops fillers and repeats and adds
punctuation, so verbatim WER understates it; CER 11.4 on fabhaus30). **Gemini** (`gemini-3.5-flash`, thinking off,
verbatim prompt; `gemini-2.5-flash` is retired for new keys and `gemini-3.8-flash` was overloaded): the AI Studio
free tier allows only **20 generate-content requests per day**, so 21 Casablanca clips were answered (18 real-speech:
36.4% WER / 17.3% CER, between Cohere and ElevenLabs on that set; first clip near-perfect) and the rest, 9 + 30 clips,
need two more days of quota or billing. Table rows are added once both sets are complete. Harness now retries clips on
transient network errors. A full-846 Speechmatics run was started by mistake and stopped after ~11 extra clips.

Reading:
- **Cohere's accuracy is the same on both sets** (unified 31.2 → 30.5). A model trained on Casablanca would show an
  advantage there that vanishes on unseen data; it does not. This is evidence against contamination, not proof.
- **Every other system improves massively on the new set** (Whisper 61→36, ElevenLabs 44→29, Deepgram 52→36, Munsit
  36→25): fabhaus30 is cleaner, calmer speech (interviews/podcasts) than Casablanca's noisy TV drama. Cohere's edge is
  robustness on hard, noisy dialect audio, which is the closer match to a receptionist robot in a lobby.
- **Munsit is the most consistent and the best on the clean set**; ElevenLabs v1/v2 are strong on clean speech; v3 got
  worse on the new set (45%), so it is not a safe upgrade. Whisper-large-v3 is competitive on clean speech only.
- Recommendation unchanged for the robot (noisy, far-field): Cohere locally, Munsit as the cloud alternative. For clean
  recorded audio, Munsit first.

### Final ranking across both 30-clip sets (2026-11-03)

Average over the two sets (Casablanca 27 real-speech clips, fabhaus30 30 clips). "Unified" maps ى→ي and ة→ه; "strict"
is the leaderboard's own normalisation. Sorted by average strict WER, the leaderboard convention:

| Rank | System | Avg WER strict | Avg WER unified | Avg CER | Casablanca unif. | fabhaus30 unif. | Coverage |
|---|---|---|---|---|---|---|---|
| 1 | Munsit (cloud, Arabic specialist) | **31.3** | 30.9 | **11.6** | 36.3 | 25.4 | full |
| 2 | Cohere + Sygma (local) | 34.7 | **30.8** | 13.7 | 31.2 | 30.5 | full |
| 3 | Speechmatics (cloud) | 35.0 | 32.1 | 14.5 | 37.7 | 26.4 | full |
| 4 | Cohere beam8 (local) | 35.7 | 31.8 | 15.2 | 30.7 | 32.9 | full |
| 5 | Cohere greedy (local) | 35.9 | 32.0 | 14.2 | 32.6 | 31.5 | full |
| 6 | ElevenLabs v1 (cloud) | 37.8 | 36.6 | 15.2 | 43.7 | 29.5 | full |
| 7 | ElevenLabs v2 (cloud) | 38.1 | 36.9 | 15.5 | 44.7 | 29.2 | full |
| 8 | ElevenLabs v3 (cloud, undocumented) | 44.2 | 42.8 | 21.0 | 40.5 | 45.1 | full |
| 9 | Deepgram Nova-3 (cloud) | 47.1 | 43.8 | 22.6 | 51.6 | 35.9 | full |
| 10 | Whisper-large-v3 (local) | 49.5 | 48.8 | 22.7 | 61.4 | 36.3 | full |
| 11 | Whisper + Egyptian LoRA adapter (local) | 50.6 | 49.9 | 22.9 | 63.3 | 36.6 | full |
| – | Gemini 3.5 Flash (cloud) | n/a | n/a | n/a | 34.9 (18 of 27 clips) | not run | **incomplete**: free tier is 20 requests/day |

Munsit and Cohere + Sygma are joint first: a tenth of a point apart on unified WER, Munsit ahead on strict WER (Cohere's
word-final ى costs it ~3 points) and on CER, Cohere ahead by 5 points on the noisy Casablanca clips, Munsit by 5 on the
clean fabhaus30 clips. Choice by conditions: **Cohere (local) for noisy, far-field use such as the robot in a lobby;
Munsit for clean audio or as the cloud option; Speechmatics next (largest free allowance, 240 min/month).** Everything
from ElevenLabs v3 down is 10+ points behind on at least one set. Gemini sat in the top group on the 18 clips it answered
and needs two more free-tier days (9 + 30 clips) to be ranked.

## 8. Cloud speech-to-text, ElevenLabs, Claude

- Services with an explicit Egyptian setting: Google Cloud Speech-to-Text (`ar-EG`), Azure AI Speech
  (`ar-EG`), Deepgram Nova-3 (claims ar-EG, vendor-reported). Arabic specialist: Munsit by CNTXT AI
  (claims ~24% WER across dialects; sales-channel access). General strong models without a dialect setting:
  OpenAI gpt-4o-transcribe, ElevenLabs Scribe. No independent Egyptian head-to-head exists.
- `asr/cloud_asr.py`: adapters for OpenAI, ElevenLabs, Deepgram, Azure, Google (plain HTTPS, no SDKs).
  Keys from environment variables or the git-ignored `.env`. The harness caches each clip's answer so a
  rerun never bills twice; a run where every clip fails is reported as failed, not scored.
- ElevenLabs was connected with `npx -y @elevenlabs/cli@latest onboard init / connect / check`: the key
  (ending 0352) lives in `.env`; never print it, never commit it. The user's plan is free with very limited
  credits: send at most a few clips. `asr/elevenlabs_transcribe.py FILE` prints the transcript of any audio
  file. The ElevenLabs Python SDK was deliberately not installed.
- Google: `gcloud` is authenticated as the user's Starpilot work account; using it would bill a work project,
  so it was not used. No other provider keys exist on the machine.
- **Claude API / Console have no speech-to-text**: verified against the current docs on 2026-11-02; the
  Messages API accepts text, images, PDF/plain-text documents and sandbox uploads only.

## 9. Datasets and models used

| Item | Source | Size / notes | Where it lives |
|---|---|---|---|
| Casablanca, Egypt config, **test** split | `UBC-NLP/Casablanca` on Hugging Face (not gated), **licence CC BY-NC-ND 4.0** (non-commercial, no derivatives — fine for evaluation, not for training or redistribution) | 846 clips, 1.02 h, mean 4.4 s, max 39 s, 44.1 kHz stereo WAV in parquet; fields seg_id, transcription, gender, duration | `~/.cache/huggingface/hub/datasets--UBC-NLP--Casablanca` (0.56 GB). A **validation** split of 846 clips exists and is unused |
| Synthetic test clips | Piper TTS (`ar_JO-kareem-medium`, `en_US-lessac-medium`) reading 6 Arabic + 1 English sentences about Cube | 1 MB, with reference text | `asr/clips/` (in repo) |
| User's real room recordings | captured through the browser during tests | ambient + 2 phrases + a 52 s stream | session scratchpad only (not kept) |
| Leaderboard test sets (SADA, CV18, MASC, MGB-2, Casablanca all dialects) | referenced for context only | — | not downloaded |
| `openai/whisper-large-v3` | Hugging Face, Apache-2.0 | 3.09 GB fp16 | HF cache |
| `MohamedAhmedAE/Whisper-large-V3-Arabic` | Hugging Face, Apache-2.0, LoRA on MGB-3 Egyptian | 0.92 GB | HF cache |
| `CohereLabs/cohere-transcribe-arabic-07-2026` | Hugging Face, gated (auto), Apache-2.0 | 4.1 GB bf16, 2.1B params, rev `c3e911b4…` | HF cache |
| Sygma ASR Arabic | github.com/abedbanna/Sygma-ASR-Arabic, Apache-2.0 | decoding code only | `asr/sygma/` (vendored) |
| Silero VAD | `silero-vad` 6.2.3 (pip) | bundled model | user site |
| Vosk models | alphacephei.com: small-en-us-0.15, en-us-0.22-lgraph | 68 MB, 205 MB | `stt/` (git-ignored) |
| Piper voices | rhasspy piper-voices | 4 × ~60–120 MB | `voices/` (git-ignored) |
| ElevenLabs Scribe | cloud, `scribe_v2` with `scribe_v1` fallback | 3 clips sent | — |

`scripts/download_models.sh` restores `voices/` and `stt/`; the Hugging Face models download on first use.

## 10. Environment facts that cost time (read before installing anything)

- All ML packages live in the Python 3.10 **user site** (`~/.local`), shared with lerobot 0.4.4, open3d,
  depthai and others. Pins that must hold: `huggingface_hub<0.36` (lerobot), `transformers<5` (4.57.6; v5
  broke on the system Pillow 9.0.1 and on huggingface_hub 2.x's HTTP decoder with the system brotli),
  `numpy==2.2.6` (several packages pin it), `torch 2.10.0+cu128` with matching `torchaudio 2.10.0`.
- Installed this way during the work: Pillow 11 (user site, shadows the old system one), torchaudio 2.10
  (the old 2.5.1 was already broken), numexpr/bottleneck NumPy-2 builds (silence the NumPy-1 warnings),
  numba 0.68 + llvmlite, librosa 0.11, sentencepiece, coverage 7, piper-tts 1.8, vosk 0.3.45, silero-vad 6.2.3.
- **Do not install DeepFilterNet** here: it silently downgraded numpy to 1.26 and packaging to 23.2 and could
  not import anyway (needs the removed `torchaudio.backend`). It was fully reverted. Rule: run
  `pip install --dry-run` first and refuse anything that touches numpy, torch, transformers or huggingface_hub.
- GPU memory: Whisper large-v3 fp16 3.1 GB (4.9 GB peak with adapter merge); Cohere bf16 4.2 GB; a process
  that merged the adapter keeps ~5 GB reserved. Never load two models in one process on this card.
- Git/GitHub: "cube repo" = the user's second GitHub account `youssefhindawi-cube`, SSH alias `github-cube`
  (key `~/.ssh/github_yanshee`), commit identity `youssefhindawi-cube <yousef.hendawe@cubeconsult.org>`.
  `gh` has both this account and the Nodogoro work account logged in (`gh auth switch`).

## 10b. Q in Egyptian Arabic (2026-11-03): speech in, text out

- `Q_Brain_Brief_Yanshee_ar.md`: the brief in Arabic with Egyptian keywords and spoken Egyptian answers (<60 words);
  same structure the parser expects (`### Speech-ready quick answers`, `## PART 2`, `(anything else)` fallback,
  guard row title contains "المشاريع"). Titles are bilingual ("Greeting · تحية"); the self-test compares the English part.
- `q_yanshee.py`: `norm()` now normalises Arabic (diacritics, tatweel, أإآ→ا, ة→ه, ى→ي, ؤ→و, ئ→ي, ء dropped, Eastern
  digits, leading و/ف and ال stripped from longer words); keywords of 5+ letters also match as word prefixes (suffixes
  like ـك/ـكم); the price/safety guard counts short Arabic keywords; Arabic self-test (12/12) and Arabic Piper voice
  (`ar_JO-kareem-medium`, Jordanian) when the brain is Arabic; wake phrase "يا كيو".
- `asr/backends.py` (whisper / cohere / munsit behind one call) and `asr/live_arabic_web.py --model ... --brain ...`:
  each final transcript is matched by the brain and Q's reply is shown under it on the page (and printed/logged).
- End-to-end test: 7 Egyptian questions spoken by the Piper Arabic voice, streamed through the browser path with
  `--model cohere`: 7/7 transcribed and answered, 6/7 on the intended row before the prefix-match fix (the miss was
  "هتتكلف كام" heard as "هتتكلفك"), 7/7 after. Cohere latency 0.12–0.20 s per phrase on the RTX 4060.
- Voice output is in 10c. Still open: live test with the user's own voice through the browser; the robot path.

## 10c. Q's voice in Egyptian Arabic (2026-11-03): VoiceTut-TTS (local) vs Munsit Faseeh (cloud)

Piper's only Arabic voice is Jordanian MSA and sounds robotic, so two Egyptian candidates were wired in behind one
interface (`asr/tts_backends.py`: `make_tts("voicetut:Hassan" | "munsit:Fares" | "piper:...")`, each `.synth(text)`
yields `(sample_rate, int16)` chunks). `live_arabic_web.py --speak ENGINE[:VOICE]` synthesises every reply in a
separate thread, serves the chunks at `/reply_audio/N.wav` and the page plays them in order; the page stops posting
microphone audio while Q talks (plus the browser's echo cancellation), so Q does not answer itself.
`q_yanshee.py --voice voicetut:Hassan` / `--voice munsit:Fares` does the same through the speakers (aplay).
The same greeting spoken by every voice is in `asr/tts_samples/` (`sentence.txt` is the text): listen and choose.

**Munsit Faseeh TTS (cloud)** — `POST /api/v1/text-to-speech/faseeh-v1-preview` with `{voice_id, text, stability,
speed, streaming}`, `x-api-key` header (the same key as the STT). Works on the free tier (10 calls made on 2026-11-03,
HTTP 200 every time; the API has no usage endpoint, so the remaining credits must be read on app.munsit.com).
- `GET /voices/public` returns a plain list of 176 voices: 120 Emirati, 20 Najdi, 12 Fusha (MSA), 3 Hijazi, 2 Kuwaiti,
  2 Bahraini, 1 Omani, 1 Qatari and 14 English. **No Egyptian voice** in the public list, although the sign-in page
  advertises Egyptian; the Egyptian text is read with a Fusha or Gulf accent. Default here: `Fares` (Fusha male);
  samples also made with Moataz (Fusha male), Lina (Fusha female), Ahmed (Emirati), Majed (Emirati).
- Output: 24 kHz mono 16-bit WAV (`streaming: false`) or raw PCM16 chunks (`streaming: true`, content type
  `audio/raw;codec=pcm16;rate=24000`).
- Speed is the problem: the 117-character greeting (about 10 s of speech) took 2.7, 9.2, 16.4, 19.1 and 27.8 s to come
  back in non-streaming mode (varies with server load); in streaming mode the first bytes arrive after 3.0 s but the
  audio arrives at 0.4x real time (10.4 s of audio in 24.6 s), so playback would stutter unless most of it is buffered.
  End-to-end test (3 Piper-spoken questions through the browser path, `--model cohere --speak munsit:Fares`): 3/3
  answered, voice ready 12.1, 4.8 and 6.9 s after the text reply. Usable for a demo, too slow for a receptionist.

**VoiceTut-TTS (local, Egyptian)** — `mohammedaly22/VoiceTut-TTS` (Apache-2.0), an OmniVoice (Qwen3-0.6B backbone)
fine-tune for Egyptian Arabic with 19 built-in speakers (Ahmed, Ali, Hassan, Karim, Mahmoud, Mohammed, Mostafa, Ramy, Shaker, Tareq, Yehia, Youssef; Hadeer, Hanan, Mariam, Rana, Sarah, Yasmin, Yara), 24 kHz, `pip install voicetut-tts` plus the OmniVoice
backbone from GitHub. OmniVoice needs transformers 5, which this project cannot have in the user site (section 10),
so it lives in `~/.venvs/voicetut` (`scripts/setup_voicetut.sh`); the venv shares the user-site CUDA PyTorch through
symlinks in `~/.venvs/voicetut/shared` (`zz_shared_torch.pth`) instead of downloading 3 GB of torch again.
`asr/voicetut_worker.py` runs inside the venv and streams sentence WAVs back to the main process over a pipe.
Model download: `optimizer.bin` (4.9 GB, training only) is skipped; the 2.45 GB `model.safetensors` stalled twice at
67 MB with huggingface_hub on this connection and was fetched with a resumable `curl -C -` loop into the HF cache.
Results on the RTX 4060 (8 GB), fp16, 32 diffusion steps, the same 117-character greeting (about 10 s of speech):
- Load 6.7 s, 2.0 GB VRAM after load, 2.3 GB peak while generating. The worker splits the text at sentence
  punctuation and sends each sentence as soon as it is ready: **first sentence after 1.1–2.0 s**, whole answer in
  4.9–8.0 s, i.e. 0.5–0.76x real time (the page is already playing sentence 1 while 2–4 render). Second run of the
  same speaker 5.6 s. CPU (float32) is unusable: first sentence after 44 s, 196 s for the whole answer (20x real time).
- End-to-end with Cohere + Sygma in the same GPU (`--model cohere --speak voicetut:Hassan`, 3 Piper-spoken
  questions through the browser path): 3/3 answered on the right row; the first voice chunk was ready 1.5, 1.9 and
  1.2 s after each text reply; GPU memory peaked at 6.96 GB of 8.19 GB (Cohere 4.2 + VoiceTut 2.3 + CUDA contexts),
  so both fit, with about 1.2 GB to spare. Cohere's own latency rose from 0.15 to 0.8 s on the one phrase that
  arrived while a reply was still being synthesised (they share the GPU).
- Samples: `asr/tts_samples/voicetut_{Ahmed,Ali,Hassan,Hadeer,Hanan}.wav` next to `munsit_{Fares,Moataz,Lina,Ahmed,
  Majed}.wav` and `piper_ar_JO-kareem-medium.wav`. Quality was not judged by ear here (no listening possible from the
  session): the user should play them and pick the speaker; only VoiceTut's are Egyptian.

**Verdict.** VoiceTut is the receptionist voice: local, Egyptian, about 1.5 s to the first spoken words, free
(Apache-2.0), and it fits next to Cohere on the 8 GB card. Munsit Faseeh is a cloud fallback only: no Egyptian voice
today and 5–28 s per answer. Keep Piper's Jordanian voice for machines without a GPU. Still to do: the user's listening
test to choose the speaker (`--speak voicetut:NAME`), a live test with the user's own voice through the browser page,
and the robot path (the Yanshee speaker would have to play the WAV chunks that the page plays today).

**How to run (hand-over).** From `llm_model/` (keys for the cloud options in `.env`):
```
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan   # open http://127.0.0.1:8765, press Start
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hanan    # any of the 19 speakers
python3 asr/live_arabic_web.py --model munsit --brain Q_Brain_Brief_Yanshee_ar.md --speak munsit:Fares     # cloud recogniser and cloud voice
python3 q_yanshee.py --md Q_Brain_Brief_Yanshee_ar.md --text --voice voicetut:Hassan   # keyboard in, voice out through the speakers
python3 asr/tts_backends.py voicetut:Hassan "أهلاً بيك في كيوب" out.wav              # one WAV from any text and engine
```
Speakers: male Ahmed, Ali, Hassan, Karim, Mahmoud, Mohammed, Mostafa, Ramy, Shaker, Tareq, Yehia, Youssef; female Hadeer,
Hanan, Mariam, Rana, Sarah, Yasmin, Yara (plain `voicetut` = Ahmed; `munsit` = Fares). `--tts-steps 16` trades quality
for speed (fewer diffusion steps; not measured here); `--tts-device cpu` runs but at 20x real time. The first start loads
the recogniser and the voice; wait until the page's status line shows `voice: ...` before pressing Start. The page's
"play Q's voice" checkbox silences the replies without stopping the text.

## 10d. Q on the robot's own microphone and speakers (2026-11-04)

The Yanshee (192.168.89.99 on the same Wi-Fi) is now the microphone and the loudspeaker of the pipeline while this PC keeps
running the recogniser, the brain and the voice:
```
python3 asr/live_arabic_web.py --model cohere --brain Q_Brain_Brief_Yanshee_ar.md --speak voicetut:Hassan --robot 192.168.89.99
python3 asr/robot_audio.py 192.168.89.99 --record 5 out.wav | --play file.wav | --latency | --volume 70     # the pieces on their own
```
The web page (http://127.0.0.1:8765) becomes a monitor: it shows what the robot heard and what Q answered, with no Start button,
plus a **robot volume** slider (0-100, applied on release through the robot's REST API; every open page follows).
Options: `--robot-volume N` (0-100 at start, default 100 = max, set only if the robot is not there already),
`--robot-tail S` (microphone stays muted this long after Q stops, default 0.6),
`--robot-user/--robot-password` (default pi/raspberry, the factory login that yanshee_sim's tools also use; or `YANSHEE_PASSWORD`).

**What the robot is** (over ssh): Raspberry Pi 3B, Raspbian 9, kernel 4.14, Python 3.5, 875 MB RAM with about 170 MB free, one
sound card (Microsemi ZL380xx codec `snd_microsemi_dac`, capture and playback; 1 microphone, 2 speakers). `/etc/asound.conf`
makes `default` a dmix (48 kHz stereo) + dsnoop (48 kHz mono) pair, so several processes can share the card. The REST API on
port 9090 has the volume (`/v1/devices/volume`) and the Chinese cloud voice services (`/v1/voice/asr|iat|tts`), but nothing that
streams the microphone or plays our PCM with low latency, hence ssh. `sshpass` is needed on the PC (`sudo apt install sshpass`).

**How it works** (`asr/robot_audio.py`):
- One ssh connection, multiplexed (ControlMaster): the microphone stream and the player are two sessions on it. A second full
  ssh handshake costs 4-5 s of the Pi's CPU and starves its audio processes (aplay xruns were seen when a test opened one), so
  anything else that talks to the robot during a session should reuse the socket (`-o ControlPath=/tmp/qy-ssh-%C`).
- Microphone: `arecord -D default -r 16000` on the robot streams raw PCM; the frames go into the same queue the browser page
  feeds, so VAD, recogniser and brain are unchanged.
- Speakers: a 50-line pacer (`q_player.py`, copied to /home/pi at start) keeps one `aplay` fed with silence and plays whatever
  PCM arrives, at once; a fresh aplay session per sentence would have cost 0.6-1.5 s each. 24 kHz mono; other rates are
  resampled on the PC. If the player dies it is restarted at the next reply.
- Both run as root through the Pi's passwordless sudo. The robot's own services are root and open dmix/dsnoop too; ALSA's
  shared-memory objects belong to whoever opened them first, mode 600, so a player running as `pi` was refused ("unable to
  create IPC semaphore ... Permission denied") the moment the robot played its own "adjust volume" tip. As root, the robot's
  sounds and ours mix (verified: the tip plays in 0.9 s next to the running player).
- Echo: the robot hears its own speakers at about -42 dBFS (room floor -57 dBFS), loud enough to trigger the VAD, so the
  microphone is gated from the moment a reply is sent until it has sounded plus the tail, using the measured send -> sound ->
  microphone lag of 0.85 s (`--latency`). In three runs none of Q's own words came back as a transcript.
- Volume changes through the REST API make the robot play a 0.6 s tip sound each time; the microphone is gated for it.
  Verified 2026-11-04: slider 80 -> robot reads 80, slider to the end -> 100; the pipeline starts at 100 without a change.
- Shutdown: Ctrl-C or `kill PID` (SIGTERM is handled) closes the link in about 3 s; `arecord`/`q_player` leftovers on the Pi
  are killed at the next start.

**Measured (2026-11-04)**:
- Far-field pickup works: the microphone picked up people talking in the room well enough for Cohere to transcribe them, and
  a question played through the robot's own speaker at volume 70 was recognised and answered on the right row (founder).
- Voice on the robot: VoiceTut's first chunk 1.0-2.0 s after the text reply, as before, plus about 0.5 s until it sounds.
- ssh on the Pi: master connection 4.6 s, extra session 0.24 s; the microphone stream costs the Pi nothing visible (load 0.5-0.8).

**Open / what this showed**: Q answers everything it hears. With a room microphone every sentence of a nearby conversation got
a reply (mostly the fallback line). Before a demo the brain needs a wake word ("يا كيو" exists in `q_yanshee.py` but
`live_arabic_web.py --brain` does not use it) or push-to-talk; see §11 item 8. Still to do: the user's own voice in front of the
robot; pick the volume; the robot's head/arm gestures while it talks (yanshee_sim) are a separate project.

## 10e. Can the robot hear where a voice comes from? (2026-11-04, research)

**The robot's microphone.** The sound card is a Microsemi/Microchip ZL38063 "Timberwolf" voice processor (firmware
`/home/pi/ZLS38063/Microsemi_ZLS38063_1_P1_4_7_Firmware.bin`, driver `snd_soc_zl380xx` over SPI, audio over I2S). The chip
itself can take up to 3-4 digital microphones with beamforming, three AECs and noise reduction, but the Yanshee carries **one
microphone** (user manual and spec sheet: "single highly sensitive microphone"), and the I2S stream the Pi receives is the chip's
processed mono output: a 2-channel capture from `hw:0,0` gives two identical channels (correlation 0.9999, lag 0), and 3 or 4
channels are refused. The chip's tuning tools (MiTuner, firmware) are NDA-only from Microchip. So: **no direction of arrival is
possible with the built-in microphone**; one microphone cannot tell left from right.

**What it takes.** Direction finding needs at least two microphones a few centimetres apart (time difference of arrival); 4+ in
a ring give 360°. Options, cheapest first:
- A USB microphone array plugged into the Pi's USB port (the Pi HAT arrays are out: the Yanshee's I2S pins already carry the
  Timberwolf). ReSpeaker USB 4-Mic Array (XMOS XVF3000, about US$60-70, Digi-Key lead time was 32 weeks when checked) does
  AEC, beamforming and the direction itself on-board: `tuning.py DOAANGLE` reads the angle (0-359) over USB, and the array also
  works as a plain USB microphone (`arecord -D plughw:ArrayUAC10`), which would replace the built-in mic for better far-field
  pickup. Mounted on the chest, its angle maps to the head servo NeckLR (safe 45-135, i.e. +-45 deg; "turn around" for the rest).
- Software for a raw multi-channel array: ODAS (introlab/odas, MIT, C, runs on a Pi 3, localization + tracking + separation,
  JSON over sockets, `odas_web` GUI, `odas_ros`), pyroomacoustics' DOA module on the PC (MUSIC/NormMUSIC, SRP-PHAT, TOPS, ...;
  needs the mic coordinates), HARK (robot audition suite with ROS, MUSIC-based), and the 2-mic GCC-PHAT minimum (xiongyihui/tdoa).
- Without new hardware the "look at the speaker" effect can only come from vision: the 8 MP camera and face detection (the
  robot's own `/v1/vision` face functions or OpenCV on the PC) to turn the head to the face, triggered when a phrase starts.

**Plan if an array is bought.** Pi side: `pyusb` + the array's `tuning.py` polled at ~10 Hz over the existing ssh session (one
more multiplexed command); PC side: when the VAD opens a phrase, take the current angle and `PUT /v1/servos/angles
{"NeckLR": ...}` (REST) so the robot turns to the voice before Q answers; mic input from the array instead of the Timberwolf.

## 10f. The wake word: Q answers only "يا كيو" (2026-11-04)

Needed because the robot's microphone hears the whole room (10d). `q_yanshee.wake_split(text)` is shared by the keyboard/mic
modes (`--wake`) and the live pipeline, where it is on by default with `--brain` (`--no-wake` answers everything):
- A sentence is for Q when it contains the wake word. The regex takes "Hey Q" and "يا كيو" plus what the recognisers make of
  the Egyptian "يا كيو": after "يا" one consonant (ك, ق or ت), up to four vowel letters, an optional ب, and no further Arabic
  letter, so "ياكي و", "ياكيو", "يا كيوب", "ياكويو", "ياتيو", "ياتي" match and "يا كابتن", "يا كمان", "كيوب بتعمل إيه" do not;
  a bare "كيو" as its own word also counts ("كيوب" does not). Arabic punctuation (، ؟) is not a letter. 25 text cases pass.
- The wake word is cut out before the brain matches ("يا كيو مكتبكم فين" -> "مكتبكم فين"); "يا كيو" alone gets "أيوه، اتفضل." and
  opens the follow-up window; after every answer the window (`--wake-window`, 15 s) lets the next sentence through without
  the wake word, so a short conversation flows. Sentences outside are still transcribed and shown on the page dimmed with
  "not for Q", and logged as such.
- Test (fake browser client, Piper-spoken sequence, Cohere + VoiceTut on the PC, robot offline): "كيوب بتعمل إيه" and "مكتبكم فين"
  before any wake word -> not for Q; "يا كيو" -> wake reply; "مكتبكم فين" inside the window -> answered; a sentence 20 s later ->
  not for Q; "يا كيو مين اللي أسس الشركة" -> founder; "أهلا يا كيو إزيك" -> greeting; "يا كيو مكتبكم فين" -> office.
  Cohere's spellings of the Piper voice's "يا كيو" were ياكي و / ياكويو / ياتي / ياتيو, which is why the regex is that loose;
  a human Egyptian "يا كيو" should land closer, but check the "not for Q" lines on the page after the first real session and
  widen the regex if a new spelling shows up.

## 10g. Punctuation noises in the voice, and questions that went unanswered (2026-12-01)

Two things seen in a live run with the robot's microphone (`--robot`, VoiceTut voice):

- `!` and `?` (and the Arabic `؟`) in the brain's replies came out of the voice as odd noises. Fix: `q_yanshee.for_speech`
  turns them into full stops and drops markdown/bracket characters; `tts_backends.make_tts` wraps every engine with it
  (`Spoken`), and the robot-side `speak()` applies it too. The page and the logs keep the written punctuation.
- "مين مؤسس الشركة؟" asked 66 s after the last exchange was logged "not for Q": the wake-word rule answered only within
  15 s of the last exchange. Fix: a sentence that matches one of the brain's own rows is answered without the wake word
  (`q_yanshee.addressed_enough`); only sentences the brain has no row for (the fallback) still need "يا كيو" or the
  follow-up window, so room chatter is not answered with the fallback line as it was before 10f. `--strict-wake`
  restores the plain rule. Checked on the brain: "مين مؤسس الشركة؟" and "ازيك" are answered, "أكيد" and "الجو عامل ايه"
  are not.
- The same run found no TV on the office network (`no TV found (still scanning every 30 s)`): the 85-inch set was off
  or on another network; Q kept listening and speaking as designed.

## 10h. Similar questions: stems, one-letter slips and a score threshold (2026-12-01)

The brain answered only when a keyword of a row appeared more or less literally ("مكتبكم فين" yes, "مكاتبكم فين" no;
"رؤية كيوب ايه" went to "What is Cube?" because of "كيوب ايه"). `best_answer` now works on word stems, allows a
one-letter difference on longer words, scores how much of a keyword phrase the question covers, and keeps a threshold
(0.7) under which the fallback wins; see README "How the brain matches a question" for the rules. Things learned while
tuning it on 50 paraphrases and 60 chatter sentences:

- A score threshold alone is not enough: a phrase made of a filler word and one content word ("انت روبوت", "عن كيوب") was
  passing on the content word alone, and "الشركه دي ايه" matched "الشركة دي كبيرة". Two rules fixed it without touching the
  table: the question word of a phrase is mandatory (a question template without its "ايه/مين" is not a question), and
  function words weigh 0.6, so a two-word phrase needs both words unless the word is a keyword on its own.
- Words that several rows share ("كيوب", "الشركه", "رؤيه" after the Saudi "رؤية 2030") carry less weight (0.7 for two rows,
  0.5 for more). Without that, the generic "كيوب ايه" beat every specific row that also mentions Cube.
- Stems collide: "انشائي" (structural) and "أنشأ" (founded) both stem to "انشا", which sent "مين اللي أنشأ كيوب" to the
  price/safety guard; "تانيه" is the function word "تاني"; "الفين" (2000) is not ال + "فين". Fixed by dropping "انشائي" from
  the guard (kept "سلامه انشائيه"), checking stop words by stem, and a no-strip list.
- Fuzzy matching on 4-letter Arabic words is dangerous (roots are three letters: "عميل"/"جميل", "فريق"/"طريق", "اشرف"/"اشرب"),
  so 4-letter words only accept an inserted or dropped letter, and the guard row accepts no slips at all. 4-letter
  substitutions that the recogniser does produce ("قيوب" for "كيوب") are therefore still missed; the table carries the
  spelling variants instead.
- The Arabic table grew from 152 to 742 keywords over 14 rows (every original keyword kept, TV column unchanged:
  founder.mp4 and welcome.mp4), with phrases like "مين صاحب/مؤسس/رئيس/مالك كيوب/الشركه" using the new a/b syntax. Dropped
  from the drafts after the chatter test: "عامل ايه" (greeting; "الجو عامل ايه"), "ايه ده", "انت بتاع مين", "انا ماشي",
  "اجي ازاي", "رايحين فين", "المدير" alone (the managing director is a different person in Part 2), city names that are not
  in the brief (Riyadh, Jeddah). The English founder row got "who founded" and friends (self-test 26/26).
- Still answered from chatter, by keywords that were in the original table: a bare "فين" ("فين الريموت") and a bare
  "مكتب" ("هات كرسي من المكتب التاني") go to the office row. Removing `فين` and `مكتب` as single keywords (keeping
  "مكتبكم فين", "انتوا فين", "المكتب فين", ...) is the obvious next step if that shows up in a live session.
- Self-tests: `--md Q_Brain_Brief_Yanshee_ar.md --selftest` 57/57 (12 original + 30 paraphrases + 15 chatter),
  `--selftest` 26/26; both also pass with `--internal`, where the Part 2 rows match as before (one improvement: "tell me
  about the leadership" now reaches its internal row).

## 10i. Q wakes the TV from standby (2026-12-01)

The robot's caster in yanshee_sim/tv_cast (10 Nov) learnt that the office Samsung ignores Wake-on-LAN but comes out
of network standby on KEY_POWER sent over its remote-control WebSocket (port 8002, TLS, a pairing token). Q's TV layer
now does the same: `wake_tv()` in q_tv.py, called when a scan finds no TV but the last TV used (or `--tv IP`) still
answers on port 8001, and again when a reply needs the TV; `python3 q_tv.py --pair` saves the token
(`~/.cache/q_tv/<ip>.token`; the robot's `~/.tv-token` is honoured). Not yet exercised on the office TV from the
laptop: it was off the network on 1 Dec. Tests: tests/test_tv_wake.py (frames, packet, tokens, the decision).

## 11. Open items / suggested next steps

1. Done 2026-11-03: Cohere + Sygma is `--model cohere` in `live_arabic_web.py` (Whisper stays the default, Munsit
   is the cloud option; §10b). Still open: compare the three recognisers on the user's own voice through the page.
2. Use a headset or close microphone for any serious live test; the built-in mic picks up room speech.
3. `q_yanshee.py`: (`who founded` added 2026-12-01, matcher rewritten, §10h) fix `listen()` to use
   the Yanshee dictation functions; try `from YansheeRobot import YanAPI`; test English dictation on the robot.
4. Egyptian benchmark extensions, if budget allows: ElevenLabs on the full hour; Google (`ar-EG`) or Azure
   (`ar-EG`); Audar-ASR-V1-Turbo and Jais-ASR (8-bit) locally; the unused Casablanca validation split as a
   second test set; Sygma's β tuned on Egyptian validation data (keep test untouched).
5. The 50-step LoRA adapter should be dropped; if fine-tuning is ever wanted, start from Cohere's model,
   not Whisper, and use data whose licence permits derivatives (Casablanca's does not).
6. Keep `.env` out of git (already ignored) and rotate the ElevenLabs key if it is ever exposed.
7. Voice (10c): listen to `asr/tts_samples/` and pick the VoiceTut speaker; run the browser page with
   `--speak voicetut:NAME` and your own voice; check the Munsit credit balance on app.munsit.com (the API does not
   report it) and ask Munsit whether an Egyptian Faseeh voice is coming; for the robot, play the reply WAVs on the
   Yanshee instead of in the browser. (Done 2026-11-04: `--robot IP`, §10d.)
8. Robot (10d): wake word done 2026-11-04 (10f, on by default). Still: test with your own voice in front of the robot, watch
   the "not for Q" lines for unexpected spellings of "يا كيو", settle `--robot-volume`; then gestures while talking.
9. Looking toward the speaker (10e): needs a USB microphone array (ReSpeaker XVF3000 or similar) on the Pi; the built-in
   single microphone cannot give a direction. Vision (face detection) is the only no-hardware alternative.
