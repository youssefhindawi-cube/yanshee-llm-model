# The 712 dialogue pictures (7 Dec 2026)

The director's picture for a question, shown on the TV instead of the Cube identity loop while Q answers it. Sources
`qNN_src.jpg/png` (from the director), clips built with `scripts/build_tv_media.py` (45 s, 6 % zoom, looped by the TV column
`dialogue/qNN.mp4 loop`); the team photo is the first slide of 712 Q17 (75 s, the finale's piano under it, blurred
photo behind the portrait):

    for q in 02 06 07 09 13 16; do python3 scripts/build_tv_media.py tv_media/dialogue/q${q}_src.jpg --out tv_media/dialogue/q${q}.mp4 --secs 45 --zoom 0.06 --fill 0.8 --bg blur; done
    python3 scripts/build_tv_media.py tv_media/dialogue/q03_src.jpg --out tv_media/dialogue/q03.mp4 --secs 45 --zoom 0.06 --fill 0.8
    python3 scripts/build_tv_media.py tv_media/dialogue/q17_team_src.jpg --out tv_media/dialogue/q17_team.mp4 --secs 75 --zoom 0.06 --bg blur --music default

| Row | Picture |
|---|---|
| 712 Q02 (replace the architects) | Q with the helmet, drawings and the T-square |
| 712 Q03 (the successful project) | the five criteria icons |
| 712 Q06 (take Dr Ashraf's place) | Dr Ashraf with the small Q |
| 712 Q07 (graduate in April 2027) | Q in cap and gown |
| 712 Q09 (how old are you) | the small Q and the tall Q |
| 712 Q13 (what would you change) | Q hiding its face |
| 712 Q16 (anything before the awards) | the team portrait with the real Q (Yanshee) on the stairs |
| 712 Q17 (the closing message) | the team on the stairs with Q |
