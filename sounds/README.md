# sounds/

WAV clips for `[[sound:NAME]]` markers in an answer (README "Markers inside an answer"): `sounds/NAME.wav`, 16-bit, mono or
stereo (mixed down), any rate. Played by `asr/live_arabic_web.py` (`present()`) in the voice's own stream.

| file | from | use |
|---|---|---|
| applause.wav | the first 4.5 s of `tv_media/awards/sounds/mixkit-medium-size-crowd-applause-485.mp3` (Mixkit, free licence; see `scripts/build_awards_media.py`), faded out, mono 22.05 kHz | the awards ceremony: after each name, with the clap (`q_awards.APPLAUSE`) |

Remake: `ffmpeg -y -i tv_media/awards/sounds/mixkit-medium-size-crowd-applause-485.mp3 -t 4.5 -af "afade=t=out:st=3.7:d=0.8,volume=0.9" -ac 1 -ar 22050 -sample_fmt s16 sounds/applause.wav`
