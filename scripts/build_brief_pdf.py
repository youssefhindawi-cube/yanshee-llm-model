#!/usr/bin/env python3
"""Render Q_Brain_Brief_Yanshee.md (the English brain) as a readable PDF: the prose parts as they are, every table
row as a card (title, trigger keywords, question, the answer with its pause/gesture/slide markers shown as tags) and,
for the 712 dialogue rows, the verbatim Arabic line Q speaks on stage, taken from the Arabic brain by title.

    python3 scripts/build_brief_pdf.py            # writes Q_Brain_Brief_Yanshee.pdf (needs pandoc and Chrome/Edge, or libreoffice)
"""
import html, io, os, re, subprocess, sys, tempfile, shutil

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, ROOT)
import q_yanshee as q  # noqa: E402

EN = os.path.join(ROOT, "Q_Brain_Brief_Yanshee.md")
AR = os.path.join(ROOT, "Q_Brain_Brief_Yanshee_ar.md")
OUT = os.path.join(ROOT, "Q_Brain_Brief_Yanshee.pdf")
BROWSERS = ["google-chrome", "chromium", "chromium-browser", "microsoft-edge", "microsoft-edge-stable"]
MAX_TRIGGERS = 12   # phrases shown per general row (the 712 rows show all of theirs)

CSS = """
@page { size: A4; margin: 16mm 15mm; }
body { font-family: "DejaVu Sans", "Noto Sans", sans-serif; font-size: 9.5pt; line-height: 1.35; color: #1b1b1b; }
h1 { font-size: 19pt; margin: 0 0 4pt; } h2 { font-size: 13.5pt; margin: 16pt 0 4pt; border-bottom: 1px solid #999; padding-bottom: 2pt; }
h3 { font-size: 11.5pt; margin: 11pt 0 3pt; } h4 { font-size: 11pt; margin: 12pt 0 4pt; color: #333; }
p { margin: 3pt 0; } li { margin: 1pt 0; } hr { border: 0; border-top: 1px solid #ccc; margin: 8pt 0; }
code { font-family: "DejaVu Sans Mono", monospace; font-size: 8.5pt; }
.card { border: 1px solid #c9c9c9; border-left: 3px solid #5a6b8c; padding: 4pt 7pt 5pt; margin: 5pt 0; page-break-inside: avoid; }
.card.dlg { border-left-color: #b0632a; }
.ttl { font-weight: bold; font-size: 10pt; }
.tag { display: inline-block; font-size: 7.5pt; border: 1px solid #aaa; border-radius: 3pt; padding: 0 4pt; margin-left: 4pt; color: #333; background: #f3f3f3; }
.kw { font-size: 7.5pt; color: #666; margin: 2pt 0; }
.qq { font-style: italic; color: #333; margin: 2pt 0; }
.ans { margin: 2pt 0; }
.ar { direction: rtl; text-align: right; font-size: 10.5pt; margin: 3pt 0 0; padding-top: 3pt; border-top: 1px dotted #bbb; }
.mk { display: inline-block; font-size: 7.5pt; border-radius: 3pt; padding: 0 4pt; margin: 0 2pt; color: #fff; }
.mk.g { background: #b0632a; } .mk.s { background: #5a6b8c; } .mk.p { background: #777; }
.note { font-size: 8.5pt; color: #444; }
"""

MARK = re.compile(r"\[\[\s*(slide|gesture)\s*:\s*([^\]]+?)\s*\]\]|(⏸+)")


def answer_html(text):
    out, pos = [], 0
    for m in MARK.finditer(text):
        out.append(html.escape(text[pos:m.start()]))
        if m.group(3):
            out.append('<span class="mk p">pause %.1f s</span>' % (len(m.group(3)) * q.PAUSE_S))
        elif m.group(1) == "slide":
            out.append('<span class="mk s">slide %s</span>' % html.escape(m.group(2)))
        else:
            out.append('<span class="mk g">gesture: %s</span>' % html.escape(m.group(2)))
        pos = m.end()
    out.append(html.escape(text[pos:]))
    return "".join(out)


def inline_md(s):
    s = html.escape(s)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"\*(.+?)\*", r"<i>\1</i>", s)
    s = re.sub(r"`(.+?)`", r"<code>\1</code>", s)
    return s


def split_row(line):
    cells = [c.strip() for c in line.strip().strip("|").split("|")]
    return cells


def card(cells, ar_rows):
    kws, title, answer = cells[0], cells[1], cells[2]
    tv = cells[3] if len(cells) > 3 else ""
    gesture = cells[4] if len(cells) > 4 else ""
    dlg = "712 Q" in title
    tags = ""
    if tv:
        tags += '<span class="tag">TV: %s</span>' % html.escape(tv)
    if gesture:
        tags += '<span class="tag">gesture plan: %s</span>' % html.escape(gesture)
    h = ['<div class="card%s">' % (" dlg" if dlg else "")]
    h.append('<div><span class="ttl">%s</span>%s</div>' % (inline_md(title), tags))
    phrases = [k.strip() for k in kws.split(",") if k.strip()]
    if not dlg and len(phrases) > MAX_TRIGGERS:
        shown = ", ".join(phrases[:MAX_TRIGGERS]) + " … (+%d more in the .md)" % (len(phrases) - MAX_TRIGGERS)
    else:
        shown = ", ".join(phrases)
    h.append('<div class="kw">Triggers: %s</div>' % html.escape(shown))
    h.append('<div class="ans">%s</div>' % answer_html(answer))
    if dlg:
        m = re.search(r"712 Q\d\d", title)
        ar = ar_rows.get(m.group(0)) if m else None
        if ar:
            h.append('<div class="ar"><b>%s</b><br>%s</div>' % (html.escape(ar["title"]), answer_html(ar["answer"])))
    h.append("</div>")
    return "\n".join(h)


def arabic_rows():
    rules, _ = q.load_brain(AR)
    out = {}
    for r in rules:
        m = re.search(r"712 Q\d\d", r["title"])
        if m:
            out[m.group(0)] = r
    return out


def md_to_html(md_text):
    p = subprocess.run(["pandoc", "-f", "gfm", "-t", "html5"], input=md_text.encode("utf-8"), stdout=subprocess.PIPE, check=True)
    return p.stdout.decode("utf-8")


def build():
    ar_rows = arabic_rows()
    lines = io.open(EN, encoding="utf-8").read().splitlines()
    parts, prose, in_table, header_done = [], [], False, False
    for line in lines:
        if line.startswith("|"):
            if prose:
                parts.append(md_to_html("\n".join(prose))); prose = []
            cells = split_row(line)
            if set("".join(cells)) <= set("-: "):      # the |---|---| separator
                continue
            if cells[0].lower().startswith("keyword") or cells[0].startswith("الكلمات"):
                continue                               # header row
            parts.append(card(cells, ar_rows))
            continue
        prose.append(line)
    if prose:
        parts.append(md_to_html("\n".join(prose)))
    legend = ('<p class="note">Cards: the title is the row name used by the tests; <i>Triggers</i> are the keyword phrases that '
              'route a heard sentence to the row ("a/b" = alternatives); the answer is spoken as is. Tags inside an answer: '
              '<span class="mk p">pause</span> = silence before the next words, <span class="mk g">gesture</span> = the motion '
              'that starts at that point of the voice, <span class="mk s">slide</span> = the file cast to the TV before the words. '
              'Orange cards are the 712 first-dialogue rows; the Arabic line under each is the verbatim text Q speaks on stage.</p>')
    body = parts[0] + legend + "\n".join(parts[1:])
    doc = ('<!DOCTYPE html><html><head><meta charset="utf-8"><title>Q Brain Brief — Yanshee</title><style>%s</style></head>'
           '<body>%s</body></html>' % (CSS, body))
    tmp = tempfile.mkdtemp()
    src = os.path.join(tmp, "Q_Brain_Brief_Yanshee.html")
    io.open(src, "w", encoding="utf-8").write(doc)
    pdf = os.path.join(tmp, "Q_Brain_Brief_Yanshee.pdf")
    browser = next((b for b in BROWSERS if shutil.which(b)), None)
    if browser:    # Chrome/Edge print the CSS faithfully; LibreOffice is the fallback
        subprocess.run([browser, "--headless=new", "--disable-gpu", "--no-pdf-header-footer", "--print-to-pdf=" + pdf,
                        "file://" + src], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
    else:
        subprocess.run(["soffice", "--headless", "--convert-to", "pdf", "--outdir", tmp, src], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=300)
    shutil.copy(pdf, OUT)
    shutil.rmtree(tmp)
    print("wrote", OUT)


if __name__ == "__main__":
    build()
