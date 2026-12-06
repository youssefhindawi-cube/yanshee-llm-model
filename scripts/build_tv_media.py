#!/usr/bin/env python3
"""Make TV-ready H.264 1920x1080 clips for Q's TV layer (laptop only: needs Pillow and ffmpeg).

From a picture (any format Pillow reads, AVIF included), centred on a 16:9 canvas with a fade in, a slow zoom and a fade out:

    python3 scripts/build_tv_media.py IMAGE [--out tv_media/welcome.mp4] [--secs 12] [--bg white|blur] [--music default]

The 712 dialogue pictures (tv_media/dialogue/qNN_src.jpg -> qNN.mp4, the TV column of rows 712 Q02/03/06/07/09/13, and
q17_team.mp4 with the finale's music, the first slide of 712 Q17): see tv_media/dialogue/README.md for the commands.

The three show scenes in the Cube brochure's theme (charcoal, Cube red, the diagonal-line graphic, Bebas Neue / Tajawal
type) around the Cube Consultants logo: the mark (red square, white triangle) is drawn here to the profile's proportions,
the wordmark (CUBE CONSULTANTS / DESIGNS AND ENGINEERING CONSULTATION) comes from tv_media/cube/key_cube_logo.png:

    python3 scripts/build_tv_media.py --scene welcome    # tv_media/welcome.mp4, 12 s: Arabic + English welcome, the Cube mark and wordmark
    python3 scripts/build_tv_media.py --scene identity   # tv_media/q_identity.mp4, 60 s loop: the Cube logo breathing on the brand background
    python3 scripts/build_tv_media.py --scene finale     # tv_media/q_finale.mp4, 75 s with music: identity -> dims to black -> the Cube mark
    python3 scripts/build_tv_media.py --scene all

Stills of each scene and the mark go to tv_media/_all/ (not synced to the robot). The finale's music is
tv_media/music/*.mp3 (see tv_media/music/README.md), normalised to -16 LUFS with a 2 s fade in and a 4 s fade out.
"""
import argparse
import glob
import json
import math
import os
import subprocess
import sys
import tempfile

from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MEDIA = os.path.join(ROOT, "tv_media")
FONTS = os.path.join(MEDIA, "_fonts")
W, H, FPS = 1920, 1080, 30

# the brochure's palette (sampled from "Cube Company Profile 2026.pdf": the logo red, the dark service spreads)
RED = (228, 49, 42)
DARK = (43, 39, 39)
DARKER = (26, 24, 24)
WHITE = (255, 255, 255)
GREY = (190, 186, 186)


def corner_colour(im):
    """The image's background: the most common colour among its four corners."""
    w, h = im.size
    px = [im.getpixel(p) for p in ((0, 0), (w - 1, 0), (0, h - 1), (w - 1, h - 1))]
    return max(set(px), key=px.count)


# ----------------------------------------------------------------------------------------------- drawing helpers

def font(name, size):
    """Bebas Neue (the brochure's headline face) or Tajawal (Arabic, geometric like the brochure's Avant Garde);
    DejaVu Sans when tv_media/_fonts/ is missing."""
    path = os.path.join(FONTS, name)
    if not os.path.exists(path):
        path = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
    return ImageFont.truetype(path, size)


def smoothstep(t):
    t = min(1.0, max(0.0, t))
    return t * t * (3 - 2 * t)


def cube_mark(size, square=RED, tri=WHITE):
    """The Cube Consultants mark as in the company profile: the red square with the white triangle outline. Proportions
    measured on tv_media/cube/key_cube_logo.png (apex at 0.51 of the side, base at 0.73, half-width 0.225, stroke
    0.03). Drawn 4x oversampled; RGBA of size x size, the square edge to edge."""
    s = size * 4
    im = Image.new("RGBA", (s, s), square + (255,))
    d = ImageDraw.Draw(im)
    cx, apex_y, base_y, half, stroke = 0.501 * s, 0.508 * s, 0.732 * s, 0.225 * s, 0.03 * s
    outer = [(cx, apex_y), (cx - half, base_y), (cx + half, base_y)]
    d.polygon(outer, fill=tri + (255,))
    slant, base = math.hypot(half, base_y - apex_y), 2 * half
    iy = (apex_y * base + 2 * slant * base_y) / (base + 2 * slant)            # the incentre
    r_in = half * (base_y - apex_y) / ((2 * slant + base) / 2.0)             # the inradius
    k = (r_in - stroke) / r_in                                               # shrink about the incentre by the stroke
    d.polygon([(cx + (x - cx) * k, iy + (y - iy) * k) for x, y in outer], fill=square + (255,))
    return im.resize((size, size), Image.LANCZOS)


def glow_of(layer, radius, colour=WHITE):
    """A soft halo behind an RGBA layer: its alpha blurred and tinted."""
    pad = int(radius * 3)                                 # room for the blur, so the halo has no square edge
    a = Image.new("L", (layer.width + 2 * pad, layer.height + 2 * pad), 0)
    a.paste(layer.split()[3], (pad, pad))
    a = a.filter(ImageFilter.GaussianBlur(radius))
    g = Image.new("RGBA", a.size, colour + (0,))
    g.putalpha(a)
    return g


def with_alpha(layer, k):
    """The RGBA layer with its alpha scaled by k (0..1)."""
    if k >= 1.0:
        return layer
    out = layer.copy()
    out.putalpha(layer.split()[3].point(lambda v: int(v * k)))
    return out


def brand_background(lines=True):
    """Charcoal gradient with the brochure's thin diagonal line graphic (the "35 years" spread and the cover)."""
    bg = Image.new("RGB", (W, H), DARK)
    d = ImageDraw.Draw(bg)
    for y in range(H):                                     # vertical gradient DARK -> DARKER
        t = y / float(H - 1)
        d.line((0, y, W, y), fill=tuple(int(DARK[i] * (1 - t) + DARKER[i] * t) for i in range(3)))
    if not lines:
        return bg
    layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    ld = ImageDraw.Draw(layer)
    white = WHITE + (46,)
    # a zigzag polyline across the lower half, as on the 35-years spread
    pts = [(-100, 980), (260, 540), (520, 860), (900, 300), (1180, 760), (1500, 380), (1760, 820), (2020, 460)]
    ld.line(pts, fill=white, width=2)
    pts2 = [(p[0] - 180, p[1] + 90) for p in pts]
    ld.line(pts2, fill=WHITE + (24,), width=2)
    # parallel diagonals in the top-left corner, as on the cover
    for k in range(6):
        x0 = -300 + k * 70
        ld.line((x0, 0, x0 + 700, 700), fill=WHITE + (22,), width=2)
    bg.paste(layer, (0, 0), layer)
    return bg


def lockup_on_dark():
    """The Cube Consultants lockup (tv_media/cube/key_cube_logo.png: red square + triangle, grey wordmark on white)
    turned into an RGBA layer for a dark background at its native size: the red stays red, the grey becomes white."""
    src = os.path.join(MEDIA, "cube", "key_cube_logo.png")
    im = Image.open(src).convert("RGB")
    im = im.crop(im.point(lambda v: 255 if v > 60 else 0).convert("L").getbbox())    # drop the frame's black bars
    px = im.load()
    out = Image.new("RGBA", im.size, (0, 0, 0, 0))
    op = out.load()
    for y in range(im.height):
        for x in range(im.width):
            r, g, b = px[x, y]
            if r > 150 and g < 120 and b < 120:          # the red square / wordmark "CUBE"
                op[x, y] = RED + (255,)
            else:
                lum = (r + g + b) // 3                     # the grey wordmark -> white; the off-white paper -> clear
                op[x, y] = WHITE + (max(0, min(255, int(255 * (235 - lum) / 85.0))),)
    return out.crop(out.split()[3].getbbox())


def fit_width(layer, width):
    return layer.resize((width, round(layer.height * width / float(layer.width))), Image.LANCZOS)


def cube_logo_on_dark(width):
    """The whole lockup, `width` wide."""
    return fit_width(lockup_on_dark(), width)


def cube_wordmark_on_dark(width):
    """The lockup's wordmark only (CUBE in red, CONSULTANTS and the strapline in white), `width` wide: the rows under
    the square (a row belongs to the square when it is red across more than 300 px; the "CUBE" letters never are)."""
    im = lockup_on_dark()
    px = im.load()
    last = 0
    for y in range(im.height):
        if sum(1 for x in range(im.width) if px[x, y][:3] == RED and px[x, y][3] == 255) > 300:
            last = y
    y = last + 1
    while y < im.height and any(px[x, y][3] for x in range(im.width)):   # the square's soft bottom edge: skip to a blank row
        y += 1
    words = im.crop((0, y, im.width, im.height))
    return fit_width(words.crop(words.split()[3].getbbox()), width)


LOCKUP_GAP, LOCKUP_WORDS = 0.22, 3.03   # the gap under the square and the wordmark's width, as fractions of the square's side


def cube_lockup(mark_size):
    """The mark drawn crisp (cube_mark) over the wordmark, spaced as in the profile's lockup; RGBA, and the mark's
    centre (x, y) inside it."""
    mark = cube_mark(mark_size)
    words = cube_wordmark_on_dark(int(round(mark_size * LOCKUP_WORDS)))
    gap = int(round(mark_size * LOCKUP_GAP))
    out = Image.new("RGBA", (words.width, mark_size + gap + words.height), (0, 0, 0, 0))
    out.paste(mark, ((words.width - mark_size) // 2, 0), mark)
    out.paste(words, (0, mark_size + gap), words)
    return out, (words.width / 2.0, mark_size / 2.0)


def text_layer(text, fnt, fill, arabic=False):
    """An RGBA layer tightly around one line of text (Arabic shaped and right-to-left through raqm)."""
    kw = {"direction": "rtl", "language": "ar"} if arabic else {}
    d = ImageDraw.Draw(Image.new("RGBA", (1, 1)))
    l, t, r, b = d.textbbox((0, 0), text, font=fnt, **kw)
    im = Image.new("RGBA", (r - l + 8, b - t + 8), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((4 - l, 4 - t), text, font=fnt, fill=fill + (255,), **kw)
    return im


def paste_centre(base, layer, cx, cy):
    base.alpha_composite(layer, (int(cx - layer.width / 2), int(cy - layer.height / 2)))


# ----------------------------------------------------------------------------------------------- encoding

def encode(frames, n, out, music=None, music_secs=None, fade_out=4.0, lufs=-16.0):
    """Pipe RGB frames to ffmpeg -> H.264 yuv420p MP4 (+ AAC music, loudness-normalised, 2 s in / `fade_out` s out)."""
    os.makedirs(os.path.dirname(os.path.abspath(out)), exist_ok=True)
    cmd = ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", "%dx%d" % (W, H),
           "-r", str(FPS), "-i", "-"]
    if music:
        cmd += music_args(music, music_secs or n / float(FPS), fade_out, lufs)
    cmd += ["-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high", "-level", "4.1",
            "-pix_fmt", "yuv420p", "-movflags", "+faststart"]
    if music:
        cmd += ["-shortest"]
    cmd += [out]
    p = subprocess.Popen(cmd, stdin=subprocess.PIPE)
    for i, fr in enumerate(frames):
        p.stdin.write(fr.tobytes())
    p.stdin.close()
    if p.wait() != 0:
        sys.exit("ffmpeg failed")


def music_args(music, secs, fade_out=4.0, lufs=-16.0):
    """ffmpeg input + audio filter for a music bed under `secs` s of video: trimmed, loudness-normalised, 2 s fade in,
    `fade_out` s fade out, AAC stereo."""
    measured = measure_loudness(music, secs)
    af = ("atrim=0:%.3f,asetpts=PTS-STARTPTS,loudnorm=I=%.1f:TP=-1.5:LRA=11:measured_I=%s:measured_TP=%s:measured_LRA=%s:"
          "measured_thresh=%s:offset=%s:linear=true,afade=t=in:st=0:d=2,afade=t=out:st=%.3f:d=%.3f"
          % (secs, lufs, measured["input_i"], measured["input_tp"], measured["input_lra"], measured["input_thresh"],
             measured["target_offset"], secs - fade_out, fade_out))
    return ["-i", music, "-filter:a", af, "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]


def measure_loudness(music, secs):
    """First loudnorm pass over the part of the track that is used (so the second pass can be linear)."""
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-i", music, "-t", "%.3f" % secs,
           "-af", "loudnorm=I=-16:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"]
    out = subprocess.run(cmd, stderr=subprocess.PIPE, stdout=subprocess.DEVNULL, text=True).stderr
    return json.loads(out[out.rfind("{"):out.rfind("}") + 1])


# ----------------------------------------------------------------------------------------------- the scenes

IDENTITY_MARK = 360    # the square's side on the identity screen; the lockup (square + wordmark) is centred


def identity_layers():
    """The identity screen as (background RGB, lockup layer, glow layer, the lockup's top-left, the mark's centre)."""
    bg = brand_background()
    lockup, (mx, my) = cube_lockup(IDENTITY_MARK)
    glow = glow_of(cube_mark(IDENTITY_MARK), 70)
    x0, y0 = (W - lockup.width) // 2, (H - lockup.height) // 2
    return bg, lockup, glow, (x0, y0), (x0 + mx, y0 + my)


def identity_still(k_glow):
    """One frame of the identity screen with the glow at strength k_glow (0..1)."""
    bg, lockup, glow, (x0, y0), (cx, cy) = IDENTITY
    fr = bg.convert("RGBA")
    paste_centre(fr, with_alpha(glow, 0.35 + 0.65 * k_glow), cx, cy)
    fr.alpha_composite(lockup, (x0, y0))
    return fr.convert("RGB")


IDENTITY = None
BREATH = 10.0          # seconds per breath: 60 s = 6 full cycles, so the identity clip loops seamlessly


def breath(t):
    return 0.5 - 0.5 * math.cos(2 * math.pi * t / BREATH)


def identity_frames(secs):
    """Blend between the dim-glow and bright-glow stills: cheap, smooth, loopable."""
    lo, hi = identity_still(0.0), identity_still(1.0)
    n = int(round(secs * FPS))
    for i in range(n):
        yield Image.blend(lo, hi, breath(i / float(FPS)))


def finale_frames(secs, dim_start=3.0, dim_secs=20.0, q_in=(24.0, 31.0)):
    """Identity screen for dim_start s, then the picture dims to near black over dim_secs s while a large luminous
    Cube mark fades in (q_in) and stays, breathing softly, to the end."""
    lo, hi = identity_still(0.0), identity_still(1.0)
    black = Image.new("RGB", (W, H), (0, 0, 0))
    big = cube_mark(560)
    big_glow = glow_of(big, 110)
    n = int(round(secs * FPS))
    q_scene = {}
    for i in range(n):
        t = i / float(FPS)
        fr = Image.blend(lo, hi, breath(t))
        if t > dim_start:
            k = smoothstep((t - dim_start) / dim_secs)        # 0 -> 1
            fr = Image.blend(fr, black, k * 0.995)            # near black: the identity screen is gone before the mark comes
        if t >= q_in[0]:
            a = smoothstep((t - q_in[0]) / (q_in[1] - q_in[0]))
            g = 0.45 + 0.55 * (0.5 - 0.5 * math.cos(2 * math.pi * (t - q_in[0]) / 12.0))
            key = (round(a, 2), round(g, 2))
            if key not in q_scene:
                layer = Image.new("RGBA", (W, H), (0, 0, 0, 0))
                paste_centre(layer, with_alpha(big_glow, a * g), W / 2, H / 2)
                paste_centre(layer, with_alpha(big, a), W / 2, H / 2)
                q_scene = {key: layer}                        # cache the current look only
            fr = fr.convert("RGBA")
            fr.alpha_composite(q_scene[key])
            fr = fr.convert("RGB")
        yield fr


def welcome_frames(secs):
    """Brand background, the Cube mark breathing on the left, Arabic and English welcome and the wordmark on the right."""
    bg = brand_background()
    mark = cube_mark(400)
    glow = glow_of(mark, 60)
    ar = text_layer("أهلاً وسهلاً", font("Tajawal-Bold.ttf", 170), WHITE, arabic=True)
    en = text_layer("WELCOME", font("BebasNeue-Regular.ttf", 190), RED)
    cap = text_layer("Q  ·  CUBE CONSULTANTS  ·  2026", font("BebasNeue-Regular.ttf", 50), GREY)
    logo = cube_wordmark_on_dark(640)
    rule = Image.new("RGBA", (560, 4), RED + (255,))
    n = int(round(secs * FPS))
    cx_mark, cx_text = 470, 1270
    for i in range(n):
        t = i / float(FPS)
        fr = bg.convert("RGBA")
        g = breath(t)
        paste_centre(fr, with_alpha(glow, 0.35 + 0.65 * g), cx_mark, 500)
        paste_centre(fr, mark, cx_mark, 500)
        paste_centre(fr, with_alpha(ar, smoothstep((t - 0.6) / 1.0)), cx_text, 330)
        paste_centre(fr, with_alpha(rule, smoothstep((t - 1.0) / 0.8)), cx_text, 455)
        paste_centre(fr, with_alpha(en, smoothstep((t - 1.2) / 1.0)), cx_text, 600)
        paste_centre(fr, with_alpha(cap, smoothstep((t - 1.8) / 1.0)), cx_text, 735)
        paste_centre(fr, with_alpha(logo, smoothstep((t - 2.2) / 1.0)), cx_text, 920)
        fr = fr.convert("RGB")
        fade = min(smoothstep(t / 1.2), smoothstep((secs - t) / 1.0))
        if fade < 1.0:
            fr = Image.blend(Image.new("RGB", (W, H), DARK), fr, fade)
        yield fr


def first_music():
    files = sorted(glob.glob(os.path.join(MEDIA, "music", "*.mp3")) + glob.glob(os.path.join(MEDIA, "music", "*.wav")))
    if not files:
        sys.exit("no music in tv_media/music/ (see tv_media/music/README.md)")
    return files[0]


def build_scene(scene, out=None, secs=None, music=None):
    global IDENTITY
    if IDENTITY is None:
        IDENTITY = identity_layers()
    stills = os.path.join(MEDIA, "_all")
    os.makedirs(stills, exist_ok=True)
    cube_mark(1024).save(os.path.join(stills, "cube_mark.png"))               # the mark on its own
    if scene == "welcome":
        out, secs = out or os.path.join(MEDIA, "welcome.mp4"), secs or 12.0
        frames = list(welcome_frames(secs))
        frames[int(4.0 * FPS)].save(os.path.splitext(out)[0] + ".png")          # welcome.png is tracked and used by --image
        encode(iter(frames), len(frames), out)
    elif scene == "identity":
        out, secs = out or os.path.join(MEDIA, "q_identity.mp4"), secs or 60.0
        identity_still(1.0).save(os.path.join(stills, "q_identity.png"))
        encode(identity_frames(secs), int(round(secs * FPS)), out)
    elif scene == "finale":
        out, secs = out or os.path.join(MEDIA, "q_finale.mp4"), secs or 75.0
        music = music or first_music()
        last = None
        for last in finale_frames(secs):
            pass
        last.save(os.path.join(stills, "q_finale.png"))
        encode(finale_frames(secs), int(round(secs * FPS)), out, music=music, music_secs=secs)
    else:
        sys.exit("unknown scene " + scene)
    print("video: %s (%d KB, %.0f s)" % (out, os.path.getsize(out) // 1024, secs))


def build_from_image(a):
    im = ImageOps.exif_transpose(Image.open(a.image)).convert("RGB")
    BW, BH = 3840, 2160                                 # build at 4K so the zoom has no visible stepping at 1080p
    blur = (a.bg or "").lower() == "blur"
    bg = (0, 0, 0) if blur else (a.bg or corner_colour(im))
    scale = min(BW * a.fill / im.width, BH * (0.94 if blur else 0.85) / im.height)
    art = im.resize((round(im.width * scale), round(im.height * scale)), Image.LANCZOS)
    if blur:                                            # the picture itself, blown up to cover the screen, blurred and darkened
        cover = max(BW / float(im.width), BH / float(im.height))
        back = im.resize((round(im.width * cover), round(im.height * cover)), Image.BILINEAR)
        back = back.crop(((back.width - BW) // 2, (back.height - BH) // 2, (back.width - BW) // 2 + BW, (back.height - BH) // 2 + BH))
        canvas = Image.blend(back.filter(ImageFilter.GaussianBlur(90)), Image.new("RGB", (BW, BH), (0, 0, 0)), 0.55)
    else:
        canvas = Image.new("RGB", (BW, BH), bg)
    canvas.paste(art, ((BW - art.width) // 2, (BH - art.height) // 2))

    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    still = os.path.splitext(a.out)[0] + ".png"
    canvas.resize((W, H), Image.LANCZOS).save(still)

    n = int(round(a.secs * FPS))
    hexbg = bg if isinstance(bg, str) else "0x%02x%02x%02x" % bg
    with tempfile.TemporaryDirectory() as tmp:
        src = os.path.join(tmp, "canvas.png")
        canvas.save(src)
        vf = ("zoompan=z='1+%f*on/%d':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':d=%d:s=1920x1080:fps=%d,"
              "fade=t=in:st=0:d=1.2:color=%s,fade=t=out:st=%.2f:d=1:color=%s,format=yuv420p"
              % (a.zoom, n, n, FPS, hexbg, a.secs - 1.0, hexbg))
        cmd = ["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-framerate", str(FPS), "-i", src]
        if a.music:
            cmd += music_args(first_music() if a.music == "default" else a.music, a.secs)
        cmd += ["-vf", vf, "-frames:v", str(n), "-c:v", "libx264", "-preset", "medium", "-crf", "18", "-profile:v", "high",
                "-level", "4.1", "-pix_fmt", "yuv420p", "-movflags", "+faststart"] + (["-shortest"] if a.music else []) + [a.out]
        if subprocess.call(cmd) != 0:
            sys.exit("ffmpeg failed")
    print("video: %s (%d KB, %.0f s)\nstill: %s" % (a.out, os.path.getsize(a.out) // 1024, a.secs, still))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("image", nargs="?", help="picture to turn into a clip (or use --scene)")
    ap.add_argument("--scene", choices=["welcome", "identity", "finale", "all"], help="build one of the show scenes instead")
    ap.add_argument("--out", default=None, help="output .mp4 (default tv_media/welcome.mp4, or the scene's file)")
    ap.add_argument("--secs", type=float, default=None, help="video length (default 12 s; scenes: 12 / 60 / 75)")
    ap.add_argument("--music", default=None, help="the music file under the finale, or under an image clip ('default': the first .mp3 in tv_media/music/)")
    ap.add_argument("--zoom", type=float, default=0.08, help="image clips: how much it grows over the clip (default 0.08 = 8%%)")
    ap.add_argument("--fill", type=float, default=0.75, help="image clips: share of the screen width the image takes (default 0.75)")
    ap.add_argument("--bg", default=None, help="image clips: canvas colour, e.g. white or #102030 (default: the image's corner colour), "
                                          "or 'blur': the picture itself blown up, blurred and darkened behind it (portrait photos)")
    a = ap.parse_args()
    if a.scene:
        for scene in (["welcome", "identity", "finale"] if a.scene == "all" else [a.scene]):
            build_scene(scene, out=a.out if a.scene != "all" else None, secs=a.secs, music=a.music)
        return
    if not a.image:
        ap.error("give an IMAGE or --scene")
    a.out = a.out or os.path.join(MEDIA, "welcome.mp4")
    a.secs = a.secs or 12.0
    build_from_image(a)


if __name__ == "__main__":
    main()
