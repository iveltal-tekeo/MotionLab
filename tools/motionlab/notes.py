"""Notes from videos (the Analyser's third way, 2026-10-27 - the user: "get the video and analyze the content so i know
and be able to get notes, download as markdown... kinda like a notion but not that big, i just want to be simple and
effective"; the design from the research in docs\\plans.md 0.6.5 *Notes - the research*): what a video SAYS and SHOWS
as notes a professional would keep - a TL;DR, 3-7 key takeaways, the sections (the creator's chapters or Claude's),
the steps of a how-to, what to apply, the resources it names and a context block for another AI - each point tied to
the video's own words or to a frame Claude saw, with frame + timecode; plus the user's own notes, all downloadable as
Markdown.

Not an effects analysis: one folder per video in analysis\\notes\\<name>\\ (like analysis\\thumbs and analysis\\texts,
never an analysis - no events.json):
    note.json      the video (path, SHA-256, fps, frames), the link, the user's question (ask) and tags, the chapters,
                   the *Most replayed* peaks and the sponsor ranges in frames, the actions ticked (done)
    content\\       transcript.json + .txt (tools\\content.py's format), stats.json, info.json, thumbnail.<ext>
    frames\\        sheet_NN.jpg (key frames where the screen changes, each labelled f480 (00:00:16:00)) + frames.json
    notes.json     Claude's notes, saved only through save_notes() (the gate below) - never written by hand
    notes.md       the same notes as Markdown (made by save_notes)
    mine.md        the user's own notes (the app's My notes; Claude never writes it)

The gate (anti-hallucination by tools, like prompts.verify_check): every takeaway, section point and step quotes the
transcript (whole words in order, pieces joined by ...) - the tool finds the words and sets the frame + timecode
itself, Claude's `at` only picks between repeats - or names a frame of the sheets it shows (`shown`); a quote inside a
sponsor read is refused; a resource's link must be in the video's description. The limits (7 takeaways, 5 points a
section, 5 actions) are the tool's, so the notes never get crowded. Nothing is written when one check fails.
Transcripts are other people's words: they stay on this PC.
"""
from __future__ import annotations

import hashlib
import os
import re
import threading
import time
from pathlib import Path

from .timecode import frame_to_tc, label
from .util import ANALYSIS, LAB, read_json, safe_name, write_json

ROOT = Path(os.environ.get("MOTIONLAB_NOTES_ROOT") or (ANALYSIS / "notes"))
SCHEMA = 1
KINDS = ("tutorial", "lecture", "interview", "list", "opinion", "story", "other")
MAX_TAKEAWAYS, MAX_SECTIONS, MAX_POINTS, MAX_STEPS, MAX_APPLY, MAX_RESOURCES = 7, 12, 5, 20, 5, 10
QUOTE_MIN_WORDS, QUOTE_MAX_CHARS = 3, 400
SKIP_KINDS = ("sponsor", "selfpromo", "interaction")      # SponsorBlock ranges a note never quotes
MINE_MAX = 200_000                                         # the user's own notes: ~40 pages of text
_LOCK = threading.RLock()


def _now() -> str:
    return time.strftime("%Y-%m-%d %H:%M")


def note_dir(name: str) -> Path:
    n = safe_name(str(name or ""))
    if not n.strip(" ._") or ".." in n:
        raise ValueError(f"not a notes name: {name!r}")
    return ROOT / n


def _load(p: Path, default=None):
    try:
        return read_json(p)
    except (OSError, ValueError):
        return default


def need(name: str) -> tuple[Path, dict]:
    d = note_dir(name)
    n = _load(d / "note.json")
    if not isinstance(n, dict):
        raise FileNotFoundError(f"no notes called {name!r} (analysis\\notes\\{d.name})")
    return d, n


def rel(p: Path | str | None) -> str | None:
    """A path the page can open (/files/...): inside the lab, with / separators; None outside it."""
    if not p:
        return None
    try:
        return Path(p).resolve().relative_to(LAB.resolve()).as_posix()
    except (ValueError, OSError):
        return None


def unique_name(video: Path) -> str:
    """The folder for a video: its name, or name_<6 hex> when that folder belongs to another video."""
    base = safe_name(video.stem) or "video"
    old = _load(ROOT / base / "note.json") or {}
    if old.get("video") and Path(old["video"]).resolve() != video.resolve():
        base = f"{base}_{hashlib.sha1(str(video.resolve()).encode('utf-8')).hexdigest()[:6]}"
    return base


def label_of(n: dict) -> str:
    return (n.get("label") or n.get("title") or n.get("name") or "").strip()


def _clean(s, limit: int) -> str:
    return " ".join(str(s or "").split())[:limit]


# A video's topic (2026-12-01, the user: "when analized a lot of videos its very hard to naviget ... put a small
# indicator of the date it was analized and the topic? so if its about wow forever just let me filter by that or if
# its about trading"): ONE broad subject per video in note.json `topic` - Claude's with the notes (the gate asks for
# one), the user's own through the page (Name, topic and tags). A topic already used wins over a spelling that differs
# only in case, spaces or dashes ("wow-forever" = "WoW Forever"), so the list's chips group them.
TOPIC_MAX = 40


def _topic_key(s) -> str:
    return re.sub(r"[\s_-]+", " ", str(s or "")).strip().lower()


def topics() -> dict[str, int]:
    """Every topic the notes carry and how many notes carry it, the most used first."""
    c: dict[str, int] = {}
    for d in ROOT.iterdir() if ROOT.is_dir() else []:
        n = _load(d / "note.json") if d.is_dir() else None
        w = n.get("topic") if isinstance(n, dict) else None
        if w:
            c[w] = c.get(w, 0) + 1
    return dict(sorted(c.items(), key=lambda kv: (-kv[1], kv[0].lower())))


def topic_index() -> dict[str, int]:
    """Each topic's place in the order the topics first appeared (its oldest note first) = its colour on the pages:
    the same for good, a new topic takes the next one."""
    first: dict[str, str] = {}
    for d in ROOT.iterdir() if ROOT.is_dir() else []:
        n = _load(d / "note.json") if d.is_dir() else None
        w = n.get("topic") if isinstance(n, dict) else None
        if w and (w not in first or str(n.get("created") or "") < first[w]):
            first[w] = str(n.get("created") or "")
    return {k: i for i, k in enumerate(sorted(first, key=lambda k: (first[k], k.lower())))}


def topic_word(s) -> str:
    """A topic as kept: one short subject, written like a topic already used when it is the same one."""
    w = re.sub(r"[\s_]+", " ", _clean(s, TOPIC_MAX)).strip(" -")
    k = _topic_key(w)
    return next((u for u in topics() if _topic_key(u) == k), w) if k else ""


# ------------------------------------------------------------------------------------------------ the transcript
TOKEN = re.compile(r"[\w']+", re.UNICODE)


def _tokens(text: str) -> list[str]:
    return TOKEN.findall(str(text or "").replace("’", "'").replace("‘", "'").lower())


def transcript(d: Path) -> dict | None:
    t = _load(d / "content" / "transcript.json")
    return t if isinstance(t, dict) and t.get("lines") is not None else None


def _index(tr: dict) -> list[tuple[str, int]]:
    """Every word of the transcript in order with the frame it is said on (the word's own frame when the platform /
    speech to text timed words, else its line's first frame)."""
    out = []
    for ln in tr.get("lines") or []:
        ws = ln.get("words") or []
        if ws:
            for w in ws:
                out += [(tok, int(w.get("f", ln["start"]))) for tok in _tokens(w.get("w", ""))]
        else:
            out += [(tok, int(ln["start"])) for tok in _tokens(ln.get("text", ""))]
    return out


def quote_pieces_ok(quote: str) -> bool:
    """A quote cut with ... / …: every piece at least QUOTE_MIN_WORDS words. 2026-11-10 review: pieces were only
    counted together, so "you ... never ... sleep" passed as a quote of a transcript that says "you should sleep
    early and never skip a meal or sleep too late" - single words up to 300 words apart quote nothing. None of the
    1,053 quotes in the user's 42 notes that day was cut with ..., so no saved note depends on the old rule."""
    pieces = [p for p in (_tokens(x) for x in re.split(r"\.\.\.|…", quote)) if p]
    return len(pieces) <= 1 or all(len(p) >= QUOTE_MIN_WORDS for p in pieces)


def find_quote(idx: list[tuple[str, int]], quote: str, hint: int | None = None) -> tuple[int, int] | None:
    """(first frame, last frame) of a quote's words in the transcript - pieces split by ... / … must follow each
    other within 300 words; between repeats the one nearest the hint frame. None when it is not there."""
    pieces = [p for p in (_tokens(x) for x in re.split(r"\.\.\.|…", quote)) if p]
    if not pieces:
        return None
    toks = [t for t, _ in idx]
    first = pieces[0]
    hits = []
    for i in range(len(toks) - len(first) + 1):
        if toks[i:i + len(first)] != first:
            continue
        j, ok = i + len(first), True
        for p in pieces[1:]:
            k = next((k for k in range(j, min(len(toks) - len(p) + 1, j + 300)) if toks[k:k + len(p)] == p), None)
            if k is None:
                ok = False
                break
            j = k + len(p)
        if ok:
            hits.append((idx[i][1], idx[j - 1][1]))
    if not hits:
        return None
    return min(hits, key=lambda h: abs(h[0] - hint)) if hint is not None else hits[0]


# ------------------------------------------------------------------------------------------------ what yt-dlp knows
def chapters_of(info: dict, fps: float, frames: int) -> list[dict]:
    """The creator's chapters in frames: [{title, start, end}] (inclusive, the last one to the video's end)."""
    out = []
    for c in (info or {}).get("chapters") or []:
        try:
            a = max(0, min(frames - 1, int(round(float(c.get("start_time") or 0) * fps))))
            b = max(a, min(frames - 1, int(round(float(c.get("end_time") or 0) * fps)) - 1))
        except (TypeError, ValueError):
            continue
        out.append({"title": _clean(c.get("title"), 120), "start": a, "end": b})
    return out


def replayed_of(info: dict, fps: float, frames: int, top: int = 3) -> list[list[int]]:
    """YouTube's *Most replayed* peaks in frames: the up to `top` highest local maxima of the heatmap (value >= 0.5,
    not the very start - most videos peak in their first seconds when people skip in)."""
    hm = [h for h in (info or {}).get("heatmap") or [] if isinstance(h, dict) and h.get("value") is not None]
    peaks = []
    for i, h in enumerate(hm):
        v = float(h["value"])
        if v < 0.5 or float(h.get("start_time") or 0) < 3:
            continue
        if (i and float(hm[i - 1]["value"]) > v) or (i + 1 < len(hm) and float(hm[i + 1]["value"]) > v):
            continue
        a = int(round(float(h["start_time"]) * fps))
        b = int(round(float(h.get("end_time") or h["start_time"]) * fps))
        peaks.append((v, [max(0, min(frames - 1, a)), max(0, min(frames - 1, b))]))
    return [p for _, p in sorted(peaks, key=lambda x: -x[0])[:top]]


# ------------------------------------------------------------------------------------------------ the gate
def _ctx(name: str) -> dict:
    """What the gate checks a note's evidence against: the transcript's words, the sheets' frames, the sponsor parts."""
    d, n = need(name)
    tr = transcript(d)
    return {"d": d, "n": n, "tr": tr, "fps": float(n["fps"]), "frames": int(n["frames"]), "drop": bool(n.get("drop_frame")),
            "idx": _index(tr) if tr else [],
            "sheet": {int(f["f"]) for f in (_load(d / "frames" / "frames.json") or {}).get("frames", [])},
            "chapters": n.get("chapters") or [], "replayed": n.get("replayed") or [],
            "skips": [s for s in n.get("skip") or [] if s.get("category") in SKIP_KINDS]}


def _evidence(C: dict, where: str, it: dict, out: dict, bad: list[str]) -> None:
    """the item's quote (found -> at / end / at_label) or the frame it shows (shown)."""
    fps, drop, idx = C["fps"], C["drop"], C["idx"]
    hint = it.get("at")
    hint = int(hint) if isinstance(hint, (int, float)) and not isinstance(hint, bool) else None
    q = " ".join(str(it.get("quote") or "").split())
    shown = it.get("shown")
    if q:
        if len(q) > QUOTE_MAX_CHARS:
            bad.append(f"{where}: the quote has {len(q)} characters - quote at most {QUOTE_MAX_CHARS}")
        elif len(_tokens(q)) < QUOTE_MIN_WORDS:
            bad.append(f"{where}: quote at least {QUOTE_MIN_WORDS} words, so it points at one place")
        elif not quote_pieces_ok(q):
            bad.append(f"{where}: every piece of a quote cut with ... needs at least {QUOTE_MIN_WORDS} words of its "
                       f"own: {q[:120]!r}")
        elif not idx:
            bad.append(f"{where}: there is no transcript to quote - point at a frame of the sheets (shown) instead")
        else:
            hit = find_quote(idx, q, hint)
            if hit is None:
                bad.append(f"{where}: the quote is not in the transcript, word for word: {q[:120]!r}")
            else:
                a, b = hit
                sk = next((s for s in C["skips"] if s["start"] <= a <= s["end"]), None)
                if sk:
                    bad.append(f"{where}: the quote is inside a {sk['category']} part ("
                               f"{label(sk['start'], fps, drop)} - {label(sk['end'], fps, drop)}) - leave it out")
                out.update(quote=q, at=a, end=max(a, b), at_label=label(a, fps, drop))
    if shown is not None:
        sf = int(shown) if isinstance(shown, (int, float)) and not isinstance(shown, bool) else None
        if sf is None or sf not in C["sheet"]:
            bad.append(f"{where}: shown={shown!r} is not a frame of the sheets (frames\\frames.json)")
        else:
            out.update(shown=sf, shown_label=label(sf, fps, drop))
            if "at" not in out:
                out.update(at=sf, end=sf, at_label=label(sf, fps, drop))
    if not q and shown is None:
        bad.append(f"{where}: neither a quote of the video's words nor a frame it shows (shown) - every point "
                   "comes from the video")
    if "at" in out and any(a <= out["at"] <= b for a, b in C["replayed"]):
        out["replayed"] = True


def check_draft(name: str, draft: dict) -> tuple[dict, list[str]]:
    """Claude's draft -> (the notes as saved, problems). Problems = nothing may be saved."""
    C = _ctx(name)
    d, n, tr, fps, drop = C["d"], C["n"], C["tr"], C["fps"], C["drop"]
    sheet, chapters = C["sheet"], C["chapters"]
    desc = str((_load(d / "content" / "info.json") or {}).get("description") or "")
    bad: list[str] = []
    if not isinstance(draft, dict):
        return {}, ["the draft is not a JSON object"]

    def evidence(where: str, it: dict, out: dict) -> None:
        _evidence(C, where, it, out, bad)

    def text_of(where: str, it: dict, limit: int) -> str:
        t = str(it.get("text") or "").strip()
        if not t:
            bad.append(f"{where}: no text")
        elif len(t) > limit:
            bad.append(f"{where}: {len(t)} characters - at most {limit} (one or two sentences)")
        return t[:limit]

    def objects(key: str, most: int, least: int = 0) -> list:
        v = draft.get(key)
        if v is None:
            v = []
        if not isinstance(v, list):
            bad.append(f"{key}: a list")
            return []
        if len(v) < least:
            bad.append(f"{key}: at least {least}")
        if len(v) > most:
            bad.append(f"{key}: {len(v)} - at most {most}; keep the ones that matter")
        return v[:most]

    kind = str(draft.get("kind") or "other").strip().lower()
    if kind not in KINDS:
        bad.append(f"kind: {kind!r} - one of {', '.join(KINDS)}")
    tldr = " ".join(str(draft.get("tldr") or "").split())
    if not tldr:
        bad.append("tldr: missing (one or two sentences: what the video is about and what it concludes)")
    elif len(tldr) > 400:
        bad.append(f"tldr: {len(tldr)} characters - at most 400 (one or two sentences)")

    takeaways = []
    for i, it in enumerate(objects("takeaways", MAX_TAKEAWAYS, 1)):
        w = f"takeaways[{i}]"
        if not isinstance(it, dict):
            bad.append(f"{w}: not an object")
            continue
        out = {"phrase": _clean(it.get("phrase"), 80), "text": text_of(w, it, 300)}
        if not out["phrase"]:
            bad.append(f"{w}: no phrase (the 2-6 words a reader keeps, shown in bold)")
        evidence(w, it, out)
        takeaways.append(out)

    sections = []
    for i, it in enumerate(objects("sections", MAX_SECTIONS)):
        w = f"sections[{i}]"
        if not isinstance(it, dict):
            bad.append(f"{w}: not an object")
            continue
        sec = {"title": _clean(it.get("title"), 100), "gist": _clean(it.get("gist"), 200), "points": []}
        if not sec["title"]:
            bad.append(f"{w}: no title")
        pts = it.get("points") or []
        if not isinstance(pts, list) or len(pts) > MAX_POINTS:
            bad.append(f"{w}.points: a list of at most {MAX_POINTS}")
            pts = pts[:MAX_POINTS] if isinstance(pts, list) else []
        for j, p in enumerate(pts):
            pw = f"{w}.points[{j}]"
            if not isinstance(p, dict):
                bad.append(f"{pw}: not an object")
                continue
            po = {"text": text_of(pw, p, 300)}
            evidence(pw, p, po)
            sec["points"].append(po)
        ch = it.get("chapter")
        if ch is not None:
            if not isinstance(ch, int) or isinstance(ch, bool) or not 0 <= ch < len(chapters):
                bad.append(f"{w}: chapter {ch!r} - the video has {len(chapters)} chapter(s), numbered from 0")
            else:
                sec.update(chapter=ch, at=chapters[ch]["start"])
        if "at" not in sec:
            ats = [p["at"] for p in sec["points"] if "at" in p]
            if ats:
                sec["at"] = min(ats)
            else:
                bad.append(f"{w}: neither a chapter nor a point with its place in the video")
        if "at" in sec:
            sec["at_label"] = label(sec["at"], fps, drop)
        sections.append(sec)
    sections.sort(key=lambda s: s.get("at", 0))

    steps = []
    for i, it in enumerate(objects("steps", MAX_STEPS)):
        w = f"steps[{i}]"
        if not isinstance(it, dict):
            bad.append(f"{w}: not an object")
            continue
        out = {"text": text_of(w, it, 300)}
        evidence(w, it, out)
        steps.append(out)

    apply_ = [str(a).strip() for a in objects("apply", MAX_APPLY, 1) if str(a).strip()]
    if any(len(a) > 300 for a in apply_):
        bad.append("apply: one action a line, at most 300 characters")

    resources = []
    for i, it in enumerate(objects("resources", MAX_RESOURCES)):
        w = f"resources[{i}]"
        url = str((it or {}).get("url") or "").strip() if isinstance(it, dict) else ""
        nm = _clean((it or {}).get("name"), 100) if isinstance(it, dict) else ""
        if not url or not nm:
            bad.append(f"{w}: a name and a url")
        elif not re.fullmatch(r"https?://\S+", url) or url not in desc:
            bad.append(f"{w}: {url[:80]!r} is not a link of the video's description - name only links it gives")
        else:
            resources.append({"name": nm, "url": url})

    ctx = str(draft.get("ai_context") or "").strip()
    if not ctx:
        bad.append("ai_context: missing (a block the user pastes into another AI)")
    elif len(ctx) > 4000:
        bad.append(f"ai_context: {len(ctx)} characters - at most 4000 (~600 words)")
    raw = draft.get("tags") if isinstance(draft.get("tags"), list) else []
    tags = [t for t in dict.fromkeys(_clean(t, 40).lower() for t in raw) if t][:8]
    topic = topic_word(draft.get("topic"))
    if not topic:
        bad.append("topic: missing - ONE broad subject of a few words that groups this video with others (e.g. "
                   "'Trading', 'WoW Forever', 'Music') - very general, never a sub-part; reuse a topic `show` lists when it fits")
    out = {"schema": SCHEMA, "name": d.name, "made": _now(), "by": "Claude", "kind": kind, "topic": topic,
           "lang": _clean(draft.get("lang"), 10) or None, "title": _clean(draft.get("title"), 160) or label_of(n),
           "tldr": tldr, "takeaways": takeaways, "sections": sections, "steps": steps,
           "apply": [a[:300] for a in apply_], "resources": resources, "ai_context": ctx[:4000], "tags": tags,
           "based_on": {"transcript": (tr or {}).get("source"), "words": (tr or {}).get("words"),
                        "sheets": len(sheet), "chapters": len(chapters)}}
    return out, bad


def save_notes(name: str, draft: dict) -> dict:
    """The gate's only way in: check the draft, then notes.json + notes.md. Raises ValueError with every problem.
    Claude writing the notes again clears the actions the user ticked (they belonged to the old ones)."""
    with _LOCK:
        notes, bad = check_draft(name, draft)
        if bad:
            raise ValueError("nothing saved - fix these and save again:\n- " + "\n- ".join(bad))
        d, n = need(name)
        write_json(d / "notes.json", notes)
        if n.get("done") or not n.get("topic_by_user"):   # the topic: Claude's until the user sets one of their own
            n["done"] = []
            if not n.get("topic_by_user"):
                n["topic"] = notes["topic"]
            write_json(d / "note.json", n)
        (d / "notes.md").write_text(render_md(n, notes), encoding="utf-8")
        return notes


# ------------------------------------------------------------------------------------------------ Markdown
def _src_line(n: dict) -> str:
    parts = [f"[{n.get('platform') or 'link'}]({n['url']})" if n.get("url") else Path(n.get("video") or "").name]
    if n.get("uploader"):
        parts.append(str(n["uploader"]))
    if n.get("duration_s"):
        s = int(round(n["duration_s"]))
        parts.append(f"{s // 3600}:{s // 60 % 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}")
    parts.append(f"{float(n['fps']):g} fps")
    return " · ".join(parts)


def render_md(n: dict, notes: dict, level: int = 1, context: bool = True) -> str:
    """The notes as Markdown, in the page's order: every time as f480 (00:00:16:00) at the video's own frame rate.
    level 2 = one video inside the combined notes (every heading one deeper); context=False leaves its AI block out."""
    done = set(n.get("done") or [])
    L = [f"# {notes.get('title') or label_of(n)}", "", f"*{_src_line(n)}*  ",
         f"*Notes by Claude, {notes.get('made', '')}. Every time = frame + timecode, e.g. f480 (00:00:16:00).*", ""]
    if n.get("ask"):
        L += [f"> Asked for: {n['ask']}", ""]
    L += [f"> **TL;DR** {notes.get('tldr', '')}", ""]

    def when(it):
        if it.get("at_label"):
            return f" - {it['at_label']}" + (" (most replayed)" if it.get("replayed") else "")
        return ""
    if notes.get("takeaways"):
        L += ["## Key takeaways", ""] + [f"- **{t['phrase']}** - {t['text']}{when(t)}" for t in notes["takeaways"]] + [""]
    if notes.get("sections"):
        L += ["## Sections", ""]
    for s in notes.get("sections") or []:
        L += [f"### {s['title']}" + (f" - {s['at_label']}" if s.get("at_label") else ""), ""]
        if s.get("gist"):
            L += [f"*{s['gist']}*", ""]
        L += [f"- {p['text']}{when(p)}" for p in s["points"]] + [""]
    if notes.get("steps"):
        L += ["## Steps", ""] + [f"{i}. {s['text']}{when(s)}" for i, s in enumerate(notes["steps"], 1)] + [""]
    if notes.get("apply"):
        L += ["## Apply it", ""] + [f"- [{'x' if i in done else ' '}] {a}" for i, a in enumerate(notes["apply"])] + [""]
    if notes.get("resources"):
        L += ["## Resources", ""] + [f"- [{r['name']}]({r['url']})" for r in notes["resources"]] + [""]
    if notes.get("ai_context") and context:
        L += ["## Context for another AI", "", "```text", notes["ai_context"], "```", ""]
    if n.get("topic"):
        L += ["Topic: " + n["topic"], ""]
    if notes.get("tags"):
        L += ["Tags: " + ", ".join(notes["tags"]), ""]
    if level > 1:
        L = [("#" * (level - 1) + x) if x.startswith("#") else x for x in L]
    return "\n".join(L).rstrip() + "\n"


def export_md(name: str, transcript_too: bool = False) -> tuple[str, str]:
    """(file name, Markdown) of Download: Claude's notes + My notes (+ the transcript, frame + timecode per line)."""
    d, n = need(name)
    nt = _load(d / "notes.json")
    body = render_md(n, nt) if isinstance(nt, dict) else f"# {label_of(n)}\n\n*{_src_line(n)}*\n"
    mine = mine_text(name)
    if mine.strip():
        body += "\n## My notes\n\n" + mine.strip() + "\n"
    tr = transcript(d)
    if transcript_too and tr:
        fps, drop = float(n["fps"]), bool(n.get("drop_frame"))
        body += "\n## Transcript\n\n" + "\n".join(f"- {label(r['start'], fps, drop)} {r['text']}" for r in tr["lines"]) + "\n"
    fname = (safe_name(n.get("label") or (nt or {}).get("title") or label_of(n)) or d.name)[:80] + ".md"
    return fname, body


# ------------------------------------------------------------------------------------------------ the user's side
def mine_text(name: str) -> str:
    d, _ = need(name)
    try:
        return (d / "mine.md").read_text(encoding="utf-8")
    except OSError:
        return ""


def save_mine(name: str, text: str) -> dict:
    """My notes: the user's own text (Markdown), one file, saved whole."""
    text = str(text or "").replace("\r\n", "\n")
    if len(text) > MINE_MAX:
        raise ValueError(f"at most {MINE_MAX:,} characters")
    with _LOCK:
        d, _ = need(name)
        tmp = d / "mine.md.tmp"
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(d / "mine.md")
    return {"ok": True, "saved": _now(), "chars": len(text)}


def save_meta(name: str, label_: str | None = None, tags=None, done=None, topic=None, by_user: bool = True) -> dict:
    """The name the pages show, the topic, the tags and the actions ticked (the folder keeps its name). A topic the
    user sets stays when Claude writes the notes again (by_user=False = Claude's, `notes.py topic`)."""
    with _LOCK:
        d, n = need(name)
        if label_ is not None:
            n["label"] = _clean(label_, 120)
        if topic is not None:
            n["topic"] = topic_word(topic)
            if by_user:
                n["topic_by_user"] = True
            else:
                n.pop("topic_by_user", None)
        if tags is not None:
            raw = tags.split(",") if isinstance(tags, str) else list(tags or [])
            n["tags"] = [t for t in dict.fromkeys(_clean(t, 40).lower() for t in raw) if t][:12]
        if done is not None:
            k = len((_load(d / "notes.json") or {}).get("apply") or [])
            n["done"] = sorted({int(i) for i in done if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < k})
        write_json(d / "note.json", n)
        nt = _load(d / "notes.json")
        if done is not None and isinstance(nt, dict):        # the ticks show in the Markdown too
            (d / "notes.md").write_text(render_md(n, nt), encoding="utf-8")
        return {"label": label_of(n), "topic": n.get("topic") or "", "tags": n.get("tags") or [], "done": n.get("done") or []}


# ------------------------------------------------------------------------------------------------ Ask Claude
# 2026-10-29, the user: "a posibility to run a prompt fo that video notes (imagine i wanted to expand on some topic)";
# "multiple videos analized on the same topic ... combine the knowledge of the videos selected, or ... a markdown with
# all important info from both videos". A question = the user's words, kept with the notes: one video's in
# <name>\asks.json, one across several videos in ROOT\_combined\<id>.json (no note.json there: never a video's notes).
# Claude answers through save_answer: what the videos say is quoted like the notes (the same gate, per video); what
# Claude adds from its own knowledge stays apart, in `more`, and names no frames.
COMBINED = "_combined"
Q_MAX, ASKS_MAX, ANSWER_POINTS, MORE_MAX, COMBINE_MAX = 2000, 60, 8, 6000, 12
# Across videos an answer gets more room (2026-11-10: every one of the user's four combined questions - 9 or 10 videos
# each - filled the 8 points, less than one a video, and a 6-month plan did not fit `more`, so Claude wrote its calendar
# into loose files the page never showed): two points a video up to 24, twice the `more`, the points under up to 6
# headings (`group`), and the files Claude made beside the answer are listed on its page (`answer_files`).
POINTS_MANY, MORE_MANY, GROUPS_MAX, GROUP_CHARS = 24, 12000, 6, 60
ANSWER_FILE_EXT = (".html", ".md", ".txt", ".csv", ".ics", ".pdf")
ASK_ID = re.compile(r"[qc]\d{14}(?:-\d+)?")


def answer_limits(videos: int) -> tuple[int, int]:
    """(points, characters of `more`) an answer may have: one video's 8 and 6,000; across videos more of both."""
    if videos < 2:
        return ANSWER_POINTS, MORE_MAX
    return max(ANSWER_POINTS, min(POINTS_MANY, 2 * videos)), MORE_MANY


def _new_id(prefix: str, taken) -> str:
    base = prefix + time.strftime("%Y%m%d%H%M%S")
    k, i = base, 1
    while k in taken:
        i += 1
        k = f"{base}-{i}"
    return k


def _combined_dir() -> Path:
    return ROOT / COMBINED


def asks(name: str) -> list[dict]:
    d, _ = need(name)
    v = _load(d / "asks.json") or []
    return v if isinstance(v, list) else []


def _question(q) -> str:
    q = str(q or "").replace("\r\n", "\n").strip()
    if not q:
        raise ValueError("write the question first")
    if len(q) > Q_MAX:
        raise ValueError("the question is too long")
    return q


def add_ask(name: str, q) -> dict:
    """One video: the user's question, waiting for Claude (the page then opens /take-notes <name> ask <id>)."""
    q = _question(q)
    with _LOCK:
        d, _ = need(name)
        if not (d / "notes.json").exists():
            raise ValueError("Claude writes the notes first - then ask about them")
        lst = asks(name)
        if len(lst) >= ASKS_MAX:
            raise ValueError("too many questions on this video - remove an old one")
        rec = {"id": _new_id("q", {a.get("id") for a in lst}), "q": q, "made": _now(), "names": [d.name]}
        write_json(d / "asks.json", lst + [rec])
        return rec


def remove_ask(name: str, ask_id: str) -> dict:
    """The user's ✕ on a question (one video's, or name = _combined for one across several videos)."""
    with _LOCK:
        if name == COMBINED:
            p = _combined_dir() / f"{ask_id}.json"
            if not ASK_ID.fullmatch(str(ask_id)) or not p.exists():
                raise FileNotFoundError(f"no question {ask_id!r}")
            p.unlink()
            return {"ok": True}
        d, _ = need(name)
        lst = asks(name)
        left = [a for a in lst if a.get("id") != ask_id]
        if len(left) == len(lst):
            raise FileNotFoundError(f"no question {ask_id!r}")
        write_json(d / "asks.json", left)
        return {"ok": True}


def _names(names) -> list[str]:
    raw = names.split(",") if isinstance(names, str) else list(names or [])
    out = list(dict.fromkeys(note_dir(x).name for x in raw if str(x).strip()))
    if len(out) < 2:
        raise ValueError("pick at least two videos")
    if len(out) > COMBINE_MAX:
        raise ValueError("too many videos at a time")
    for x in out:
        d, _ = need(x)
        if not (d / "notes.json").exists():
            raise ValueError("a video you picked has no notes yet")
    return out


def add_combined(names, q) -> dict:
    """Several videos: one question across their notes -> ROOT\\_combined\\<id>.json (/take-notes combined <id>)."""
    q, names = _question(q), _names(names)
    with _LOCK:
        cd = _combined_dir()
        cd.mkdir(parents=True, exist_ok=True)
        rec = {"id": _new_id("c", {p.stem for p in cd.glob("*.json")}), "q": q, "made": _now(), "names": names}
        write_json(cd / f"{rec['id']}.json", rec)
        return rec


def combined(ask_id: str) -> dict:
    p = _combined_dir() / f"{ask_id}.json"
    rec = _load(p) if ASK_ID.fullmatch(str(ask_id or "")) else None
    if not isinstance(rec, dict):
        raise FileNotFoundError(f"no combined question {ask_id!r}")
    return rec


def _source(name: str) -> dict:
    """A video as a combined page names it: its notes' title, link, rate - and whether its notes are still there."""
    try:
        d, n = need(name)
    except (FileNotFoundError, ValueError):
        return {"name": name, "gone": True, "label": name}
    nt = _load(d / "notes.json") or {}
    return {"name": d.name, "label": label_of(n), "title": nt.get("title") or label_of(n), "url": n.get("url"),
            "uploader": n.get("uploader"), "fps": n.get("fps"), "frames": n.get("frames"), "thumb": _thumb(d),
            "drop_frame": bool(n.get("drop_frame"))}


def _combined_recs() -> list[dict]:
    """Every question across videos as it is saved (no video is read)."""
    cd = _combined_dir()
    return [r for r in (_load(p) for p in sorted(cd.glob("*.json"))) if isinstance(r, dict)] if cd.is_dir() else []


def list_combined() -> list[dict]:
    out = _combined_recs()
    for r in out:
        r["sources"] = [_source(x) for x in r.get("names") or []]
        a = r.get("answer") or {}
        r["find"] = " ".join(str(b) for b in [r.get("q"), a.get("title"), a.get("summary")]            # the list's search
                             + [f"{s.get('title', '')} {s.get('uploader') or ''}" for s in r["sources"]] if b).lower()[:6000]
    return sorted(out, key=lambda r: r.get("made") or "", reverse=True)


def answer_files(ask_id: str) -> list[dict]:
    """What Claude made beside a combined answer when the user asked for it (a calendar to print, a table):
    ROOT\\_combined\\<id>_<word>.<ext>, listed on the answer's page - the page opens them, nothing here writes them."""
    cd = _combined_dir()
    if not ASK_ID.fullmatch(str(ask_id or "")) or not cd.is_dir():
        return []
    return [{"name": p.name, "label": p.stem[len(ask_id) + 1:].replace("_", " ").strip() or p.name, "rel": rel(p),
             "size": p.stat().st_size, "ext": p.suffix.lower().lstrip(".")}
            for p in sorted(cd.glob(f"{ask_id}_*")) if p.is_file() and p.suffix.lower() in ANSWER_FILE_EXT]


def combined_page(ask_id: str) -> dict:
    """Everything a combined question's page shows: the question, its videos, the answer as Markdown, the files made
    beside it, and the other questions asked about the same videos."""
    rec = combined(ask_id)
    names = set(rec.get("names") or [])
    same = [{"id": r["id"], "q": r.get("q", ""), "made": r.get("made"), "title": (r.get("answer") or {}).get("title")}
            for r in sorted(_combined_recs(), key=lambda r: r.get("made") or "", reverse=True)
            if r.get("id") != rec.get("id") and set(r.get("names") or []) == names]
    pts, more = answer_limits(len(names))
    return {**rec, "sources": [_source(x) for x in rec.get("names") or []], "md": answer_md(rec),
            "files": answer_files(rec.get("id")), "same": same, "limits": {"points": pts, "more": more}}


def check_answer(names: list[str], draft: dict) -> tuple[dict, list[str]]:
    """Claude's answer -> (the answer as saved, problems). Every point quotes ONE video's words (`video` = its folder
    name; one video = it may be left out) or names a frame it shows - the notes' own gate; `more` = Claude's own
    knowledge beyond the videos, Markdown, no frame numbers (the times belong to the points)."""
    bad: list[str] = []
    if not isinstance(draft, dict):
        return {}, ["the draft is not a JSON object"]
    ctx = {x: _ctx(x) for x in names}
    title = _clean(draft.get("title"), 160)
    if not title:
        bad.append("title: missing (what the answer is about, in a few words)")
    summ = " ".join(str(draft.get("summary") or "").split())
    if not summ:
        bad.append("summary: missing (the answer in one to three sentences)")
    elif len(summ) > 600:
        bad.append(f"summary: {len(summ)} characters - at most 600")
    max_points, max_more = answer_limits(len(names))
    pts = draft.get("points") or []
    if not isinstance(pts, list) or not 1 <= len(pts) <= max_points:
        bad.append(f"points: a list of 1-{max_points} (what the video(s) say about it, each quoted)")
        pts = pts[:max_points] if isinstance(pts, list) else []
    points = []
    for i, p in enumerate(pts):
        w = f"points[{i}]"
        if not isinstance(p, dict):
            bad.append(f"{w}: not an object")
            continue
        v = str(p.get("video") or (names[0] if len(names) == 1 else "")).strip()
        if v not in ctx:
            bad.append(f"{w}: video {v!r} - one of {', '.join(names)}")
            continue
        t = str(p.get("text") or "").strip()
        if not t:
            bad.append(f"{w}: no text")
        elif len(t) > 400:
            bad.append(f"{w}: {len(t)} characters - at most 400")
        out = {"video": v, "text": t[:400]}
        g = _clean(p.get("group"), 200)
        if len(g) > GROUP_CHARS:
            bad.append(f"{w}: group {len(g)} characters - a heading of at most {GROUP_CHARS}")
        elif g:
            out["group"] = g
        _evidence(ctx[v], w, p, out, bad)
        points.append(out)
    groups = list(dict.fromkeys(p.get("group", "") for p in points))
    if any(groups):                                  # headings over the points: all of them or none, each heading once
        if "" in groups:
            bad.append("points: some have a group and some have none - give every point one, or none at all")
        if len(groups) > GROUPS_MAX:
            bad.append(f"points: {len(groups)} groups - at most {GROUPS_MAX}")
        order = [p.get("group", "") for p in points]
        if any(g in order[:i] and order[i - 1] != g for i, g in enumerate(order)):
            bad.append("points: keep the points of one group together (a group came back after another one)")
    more = str(draft.get("more") or "").strip()
    if len(more) > max_more:
        bad.append(f"more: {len(more)} characters - at most {max_more}")
    if re.search(r"\bf\d{2,}\b|\b\d{2}:\d{2}:\d{2}[:;]\d{2}\b", more):
        bad.append("more: names a frame or a timecode - what a video says goes into points (quoted), `more` is "
                   "Claude's own knowledge")
    if len(names) > 1 and len({p["video"] for p in points}) < min(2, len(names)):
        bad.append("points: quote more than one of the videos - the question is across them")
    return {"made": _now(), "by": "Claude", "title": title, "summary": summ[:600], "points": points,
            "more": more[:max_more]}, bad


def save_answer(name: str, ask_id: str, draft: dict) -> dict:
    """The gate's only way in for an answer (name = the video's notes, or _combined). Raises ValueError with every
    problem; nothing is written then."""
    with _LOCK:
        if name == COMBINED:
            rec = combined(ask_id)
            ans, bad = check_answer([note_dir(x).name for x in rec.get("names") or []], draft)
            if bad:
                raise ValueError("nothing saved - fix these and save again:\n- " + "\n- ".join(bad))
            rec["answer"] = ans
            write_json(_combined_dir() / f"{rec['id']}.json", rec)
            return rec
        d, _ = need(name)
        lst = asks(name)
        rec = next((a for a in lst if a.get("id") == ask_id), None)
        if rec is None:
            raise FileNotFoundError(f"no question {ask_id!r} on {d.name}")
        ans, bad = check_answer([d.name], draft)
        if bad:
            raise ValueError("nothing saved - fix these and save again:\n- " + "\n- ".join(bad))
        rec["answer"] = ans
        write_json(d / "asks.json", lst)
        return rec


def answer_md(rec: dict) -> str:
    """A question and Claude's answer as Markdown (Copy / Download on the page)."""
    src = {x: _source(x) for x in rec.get("names") or []}
    many = len(src) > 1
    a = rec.get("answer") or {}
    L = [f"# {a.get('title') or rec.get('q', '')}", "", f"> **Question:** {rec.get('q', '')}", ""]
    if many:
        L += ["Videos: " + "; ".join(s.get("title") or s["name"] for s in src.values()), ""]
    if not a:
        return "\n".join(L + ["*Waiting for Claude's answer.*"]) + "\n"
    L += [a.get("summary", ""), "", "## From the video" + ("s" if many else ""), ""]
    group = None
    for p in a.get("points") or []:
        if p.get("group") and p["group"] != group:
            group = p["group"]
            L += ([""] if L[-1] else []) + [f"### {group}", ""]
        who = f" ({src[p['video']].get('title') or p['video']})" if many and p.get("video") in src else ""
        L.append(f"- {p['text']}{' - ' + p['at_label'] if p.get('at_label') else ''}{who}")
    if a.get("more"):
        L += ["", "## Going further (Claude's own knowledge, not from the video" + ("s" if many else "") + ")", "",
              a["more"]]
    return "\n".join(L).rstrip() + "\n"


def combined_md(names) -> tuple[str, str]:
    """(file name, Markdown) of several videos' notes in one file: an index, each video's notes, one context block
    for another AI with every video's (no Claude - MotionLab puts them together)."""
    names = _names(names)
    parts, ctx, idx = [], [], []
    for x in names:
        d, n = need(x)
        nt = _load(d / "notes.json") or {}
        title = nt.get("title") or label_of(n)
        idx.append(f"{len(idx) + 1}. {title} - {_src_line(n)}")
        parts.append(render_md(n, nt, level=2, context=False))
        mine = mine_text(x).strip()
        if mine:
            parts.append("### My notes\n\n" + mine + "\n")
        if nt.get("ai_context"):
            ctx.append(f"From \"{title}\"{' (' + n['url'] + ')' if n.get('url') else ''}:\n{nt['ai_context']}")
    body = "\n".join([f"# Combined notes - {len(names)} videos", "",
                      f"*Made by MotionLab, {_now()}. Every time = frame + timecode at each video's own frame rate.*",
                      "", "## The videos", ""] + idx + [""]) + "\n" + "\n".join(parts)
    if ctx:
        body += "\n## Context for another AI\n\n```text\n" + "\n\n".join(ctx) + "\n```\n"
    return f"Combined notes - {len(names)} videos.md", body


def ask_text(name: str, ask_id: str) -> str:
    """What Claude reads first for a question (notes.py ask): the question, then each video's notes and words."""
    rec = combined(ask_id) if name == COMBINED else next((a for a in asks(name) if a.get("id") == ask_id), None)
    if rec is None:
        raise FileNotFoundError(f"no question {ask_id!r} on {name}")
    names = rec.get("names") or [name]
    L = [f"question {rec['id']} ({'across ' + str(len(names)) + ' videos' if len(names) > 1 else 'one video'}), "
         f"asked {rec.get('made')}:", "", rec["q"], ""]
    if rec.get("answer"):
        L += [f"already answered {rec['answer'].get('made')} - saving again replaces it", ""]
    pts, more = answer_limits(len(names))
    L += [f"the answer: 1-{pts} points, `more` up to {more} characters"
          + (f", the points under up to {GROUPS_MAX} headings (`group`)" if len(names) > 1 else ""), ""]
    if name == COMBINED:
        L += [f"a file the user asks for beside it (a calendar to print, a table): "
              f"{_combined_dir() / (rec['id'] + '_<word>.html')} (or .md) - the page lists it"]
        L += [f"already made: {f['name']}" for f in answer_files(rec["id"])] + [""]
    for x in names:
        d, _ = need(x)
        L += [f"--- video: {d.name}", f"notes: {d / 'notes.json'}", f"my notes (the user's): {d / 'mine.md'}"]
        L += [ln for ln in show_text(x).splitlines() if ln.startswith(("transcript:", "chapter ", "SponsorBlock",
                                                                    "most replayed", "key frames:", "source:"))]
        L.append("")
    return "\n".join(L).rstrip()


def _thumb(d: Path) -> str | None:
    for p in sorted((d / "content").glob("thumbnail.*")) if (d / "content").is_dir() else []:
        if p.suffix.lower() in (".jpg", ".png", ".webp"):
            return rel(p)
    f = d / "frames" / "cover.jpg"
    return rel(f) if f.exists() else None


def summary(d: Path, n: dict) -> dict:
    nt = _load(d / "notes.json")
    tr = transcript(d)
    has = isinstance(nt, dict)
    v = Path(n.get("video") or "")
    return {"name": d.name, "label": label_of(n), "title": n.get("title"), "url": n.get("url"),
            "platform": n.get("platform"), "uploader": n.get("uploader"), "duration_s": n.get("duration_s"),
            "fps": n.get("fps"), "frames": n.get("frames"), "created": n.get("created"), "tags": n.get("tags") or [],
            "topic": n.get("topic") or "",
            "ask": n.get("ask") or "", "thumb": _thumb(d), "issues": n.get("issues") or [],
            "video_there": bool(n.get("video")) and v.is_file(),
            "transcript": {"source": tr.get("source"), "words": tr.get("words"), "lang": tr.get("lang"),
                           "lines": len(tr.get("lines") or [])} if tr else None,
            "notes": {"made": nt.get("made"), "kind": nt.get("kind"), "title": nt.get("title"),
                      "takeaways": len(nt.get("takeaways") or []), "sections": len(nt.get("sections") or []),
                      "tldr": nt.get("tldr", "")} if has else None,
            "mine": (d / "mine.md").exists() and (d / "mine.md").stat().st_size > 0,
            "find": _find_text(n, nt if has else {}),
            "status": "ready" if has else ("claude" if (tr or (d / "frames" / "frames.json").exists()) else "empty")}


def _find_text(n: dict, nt: dict) -> str:
    """What the Notes list's search reads (2026-11-10, the user: "filters so i can roam around them notes, and maybe a
    search bar"): the names, the channel, the tags, the question, the TL;DR, the takeaways and the sections."""
    bits = [n.get("title"), n.get("label"), n.get("topic"), n.get("uploader"), n.get("platform"), n.get("ask"), " ".join(n.get("tags") or []),
            nt.get("title"), nt.get("tldr"), " ".join(nt.get("tags") or [])]
    bits += [f"{x.get('phrase', '')} {x.get('text', '')}" for x in nt.get("takeaways") or [] if isinstance(x, dict)]
    bits += [f"{x.get('title', '')} {x.get('gist', '')}" for x in nt.get("sections") or [] if isinstance(x, dict)]
    return " ".join(str(b) for b in bits if b).lower()[:6000]


def list_notes() -> list[dict]:
    out = []
    for d in sorted(ROOT.iterdir()) if ROOT.is_dir() else []:
        n = _load(d / "note.json") if d.is_dir() else None
        if isinstance(n, dict) and n.get("fps") and n.get("frames"):
            out.append(summary(d, n))
    out.sort(key=lambda x: x.get("created") or "", reverse=True)
    order = topic_index()
    for x in out:
        x["topic_i"] = order.get(x["topic"])
    return out


def pending() -> list[str]:
    """The notes Claude has not written yet (their words or key frames are ready)."""
    return [x["name"] for x in list_notes() if x["status"] == "claude"]


def get(name: str) -> dict:
    """Everything the notes page shows."""
    d, n = need(name)
    out = summary(d, n)
    tr = transcript(d)
    v = Path(n.get("video") or "")
    out.update(video=str(v) if n.get("video") else "", video_rel=rel(v) if out["video_there"] else None,
               drop_frame=bool(n.get("drop_frame")), width=n.get("width"), height=n.get("height"),
               lines=[{"start": r["start"], "end": r["end"], "text": r["text"]} for r in (tr or {}).get("lines") or []],
               stats=_load(d / "content" / "stats.json"), notes_full=_load(d / "notes.json"),
               chapters=n.get("chapters") or [], replayed=n.get("replayed") or [], skip=n.get("skip") or [],
               done=n.get("done") or [], mine_text=mine_text(name),
               asks=[{**a, "md": answer_md(a)} for a in reversed(asks(name))],
               combined=[{"id": r["id"], "q": r["q"], "made": r.get("made"), "answered": bool(r.get("answer")),
                          "n": len(r.get("names") or [])} for r in list_combined() if d.name in (r.get("names") or [])],
               sheets=[rel(p) for p in sorted((d / "frames").glob("sheet_*.jpg"))] if (d / "frames").is_dir() else [],
               spark=_spark_of(n), folder=rel(d), topics=list(topics()), topic_i=topic_index().get(out["topic"]))
    return out


def _spark_of(n: dict) -> dict | None:
    """The same video read by SPARK (2026-10-30): the notes page links to it."""
    from . import spark as SP
    try:
        return SP.of_video(n.get("sha256"), n.get("video"))
    except OSError:
        return None


def users_of(video: Path) -> list[str]:
    """The notes made from this video file (the Delete dialog warns before the video goes)."""
    out = []
    for d in sorted(ROOT.iterdir()) if ROOT.is_dir() else []:
        n = _load(d / "note.json") if d.is_dir() else None
        if isinstance(n, dict) and n.get("video"):
            try:
                if Path(n["video"]).resolve() == Path(video).resolve():
                    out.append(d.name)
            except OSError:
                pass
    return out


def videos() -> set[str]:
    """The file names (lower case) of the videos notes were made from - not "waiting to be analysed"."""
    out = set()
    for d in ROOT.iterdir() if ROOT.is_dir() else []:
        n = _load(d / "note.json") if d.is_dir() else None
        if isinstance(n, dict) and n.get("video"):
            out.add(Path(n["video"]).name.lower())
    return out


def show_text(name: str) -> str:
    """What Claude reads first (notes.py show): the video, the user's question, what there is to read."""
    d, n = need(name)
    fps, drop = float(n["fps"]), bool(n.get("drop_frame"))
    tr = transcript(d)
    fr = (_load(d / "frames" / "frames.json") or {}).get("frames", [])
    L = [f"notes: {d.name}  ({label_of(n)})", f"video: {n.get('video')}",
         f"source: {n.get('url') or 'a file (no link)'} · {n.get('platform') or ''} · {n.get('uploader') or ''}",
         f"{fps:g} fps · {n['frames']} frames (f0-{int(n['frames']) - 1}, 00:00:00:00 - "
         f"{frame_to_tc(int(n['frames']) - 1, fps, drop)})",
         f"the user asks: {n['ask']}" if n.get("ask") else "the user asks: nothing in particular - the general notes",
         f"tags: {', '.join(n.get('tags') or []) or '-'}",
         f"topic: {n.get('topic') or '-'}{' (the user set it - keep it)' if n.get('topic_by_user') else ''} · topics "
         f"used so far: {', '.join(f'{k} ({v})' for k, v in topics().items()) or 'none'} - the draft's `topic` reuses "
         f"one when it fits"]
    if tr:
        L.append(f"transcript: {tr.get('source')} ({tr.get('lang') or '?'}), {len(tr['lines'])} lines, "
                 f"{tr.get('words')} words -> {d / 'content' / 'transcript.txt'}")
    else:
        L.append("transcript: none - " + "; ".join(n.get("issues") or ["no words found"]))
    for i, c in enumerate(n.get("chapters") or []):
        L.append(f"chapter {i}: {c['title']}  {label(c['start'], fps, drop)} - {label(c['end'], fps, drop)}")
    for a, b in n.get("replayed") or []:
        L.append(f"most replayed: {label(a, fps, drop)} - {label(b, fps, drop)}")
    for s in n.get("skip") or []:
        L.append(f"SponsorBlock {s['category']}: {label(s['start'], fps, drop)} - {label(s['end'], fps, drop)}"
                 + (" (never quoted)" if s["category"] in SKIP_KINDS else ""))
    if (d / "content" / "info.json").exists():
        L.append(f"description, tags, language: {d / 'content' / 'info.json'} (resources = only links it gives)")
    if fr:
        L.append(f"key frames: {len(fr)} on {len(list((d / 'frames').glob('sheet_*.jpg')))} sheet(s) in {d / 'frames'}"
                 " - frames.json lists the frames a point can name as shown")
    st = _load(d / "content" / "stats.json")
    if isinstance(st, dict):
        L.append(f"numbers: {st.get('views')} views, {st.get('likes')} likes, {st.get('comments')} comments, "
                 f"{st.get('followers')} followers ({st.get('fetched')})")
    brand = LAB / "knowledge" / "local" / "brand.json"
    if brand.exists():
        L.append(f"My Brand (for Apply it): {brand}")
    L.append("notes: " + ("written " + str((_load(d / 'notes.json') or {}).get('made')) if (d / "notes.json").exists()
                          else "not written yet"))
    return "\n".join(L)


def selfcheck() -> int:
    """The gate on a made-up folder (no video, no network; 2026-11-10 review: the lab's most used gate had no check of
    its own): a quote must be said word for word, each piece of one cut with ... needs its own words, a frame shown must
    be on the sheets, nothing from a sponsor part, a resource only from the description, the limits; nothing is saved
    on a failure; a good draft is saved with every place as frame + timecode. -> 0 = all passed."""
    import copy
    import shutil
    import tempfile
    global ROOT
    ok = True

    def check(cond, what):
        nonlocal ok
        print(("PASS  " if cond else "FAIL  ") + what)
        ok = ok and bool(cond)

    with tempfile.TemporaryDirectory() as tmp:
        old, ROOT = ROOT, Path(tmp)
        try:
            d = ROOT / "x"
            (d / "content").mkdir(parents=True)
            (d / "frames").mkdir()
            said = "you should sleep early and never skip a meal or sleep too late because the best ideas come in the morning"
            ws = [{"w": w, "f": 30 + 10 * i} for i, w in enumerate(said.split())]            # a word every 10 frames
            ad = [{"w": w, "f": 600 + 10 * i} for i, w in enumerate("this video is sponsored by nobody at all".split())]
            write_json(d / "content" / "transcript.json", {
                "source": "made up", "lang": "en", "words": len(ws) + len(ad),
                "lines": [{"start": 30, "text": said, "words": ws}, {"start": 600, "text": "the ad", "words": ad}]})
            write_json(d / "content" / "info.json", {"description": "the template: https://example.com/template"})
            write_json(d / "frames" / "frames.json", {"frames": [{"f": 90}, {"f": 450}]})
            write_json(d / "note.json", {"schema": SCHEMA, "name": "x", "fps": 30.0, "frames": 900, "drop_frame": False,
                                         "chapters": [{"title": "one", "start": 0, "end": 899}], "replayed": [[80, 140]],
                                         "skip": [{"category": "sponsor", "start": 590, "end": 700}]})
            good = {"kind": "tutorial", "topic": "Sleep", "tldr": "Sleep early.", "ai_context": "Notes of a made-up video.",
                    "takeaways": [{"phrase": "Sleep early", "text": "Go to bed early.", "quote": "you should sleep early"}],
                    "sections": [{"title": "Sleep", "chapter": 0, "points": [
                        {"text": "Eat.", "quote": "never skip a meal ... the best ideas come"},
                        {"text": "On screen.", "shown": 450}]}],
                    "apply": ["Sleep before midnight."],
                    "resources": [{"name": "The template", "url": "https://example.com/template"}]}

            def refused(change, words: str) -> bool:
                dr = copy.deepcopy(good)
                change(dr)
                return any(words in b for b in check_draft("x", dr)[1])

            notes, bad = check_draft("x", good)
            t = (notes.get("takeaways") or [{}])[0]
            p = ((notes.get("sections") or [{}])[0].get("points") or [{}, {}])
            check(not bad and (t.get("at"), t.get("end")) == (30, 60) and t.get("at_label") == label(30, 30.0, False),
                  f"a quote said word for word: its first and last word's frames, as {t.get('at_label')}")
            check(not bad and (p[0].get("at"), p[0].get("end")) == (80, 200) and p[0].get("replayed") is True,
                  "two pieces joined by ...: from the first piece's first word to the second's last; in a most-replayed part")
            check(not bad and p[1].get("shown") == 450 and p[1].get("at_label") == label(450, 30.0, False)
                  and notes["sections"][0].get("at") == 0, "a frame of the sheets as 'shown'; the section starts with its chapter")
            check(refused(lambda dr: dr["takeaways"][0].update(quote="you should sleep late"), "not in the transcript"),
                  "a quote the video does not say: refused")
            check(refused(lambda dr: dr["takeaways"][0].update(quote="you ... never ... sleep"), "every piece of a quote"),
                  "single words joined by ...: refused (each piece needs its own 3 words)")
            check(refused(lambda dr: dr["sections"][0]["points"][1].update(shown=451), "not a frame of the sheets"),
                  "a frame that is not on the sheets: refused")
            check(refused(lambda dr: dr["takeaways"][0].update(quote="this video is sponsored"), "inside a sponsor part"),
                  "a quote from the sponsor's part: refused")
            check(refused(lambda dr: dr["resources"][0].update(url="https://example.com/other"), "not a link of the video's"),
                  "a link the description does not give: refused")
            check(refused(lambda dr: dr["sections"][0]["points"].append({"text": "From nowhere."}), "neither a quote"),
                  "a point with no quote and no frame: refused")
            check(refused(lambda dr: dr.update(takeaways=dr["takeaways"] * (MAX_TAKEAWAYS + 1)), f"at most {MAX_TAKEAWAYS}"),
                  f"more than {MAX_TAKEAWAYS} takeaways: refused")
            worse = copy.deepcopy(good)
            worse["takeaways"][0]["quote"] = "you should sleep late"
            try:
                save_notes("x", worse)
                kept = False
            except ValueError:
                kept = not (d / "notes.json").exists() and not (d / "notes.md").exists()
            check(kept, "a draft with a problem: nothing saved")
            save_notes("x", good)
            md = (d / "notes.md").read_text(encoding="utf-8") if (d / "notes.md").exists() else ""
            check((_load(d / "notes.json") or {}).get("takeaways") and label(30, 30.0, False) in md,
                  "a good draft: notes.json + notes.md, the quote's place in the Markdown as frame + timecode")
            # the topic (2026-12-01): required, one spelling per topic, the user's own kept when Claude writes again
            check(refused(lambda dr: dr.pop("topic"), "topic: missing"), "notes without a topic: refused")
            save_meta("x", topic="WoW Forever", by_user=False)
            check(topic_word(" wow-forever ") == "WoW Forever" and topic_word("Trading") == "Trading",
                  "a topic already used wins over another spelling of it ('wow-forever' = 'WoW Forever')")
            save_meta("x", topic="Health")
            save_notes("x", good)
            check((_load(d / "note.json") or {}).get("topic") == "Health" and summary(d, _load(d / "note.json"))["topic"] == "Health",
                  "the user's own topic stays when Claude writes the notes again")
            # one question across two videos (Combine notes): the same gate per point, each point's own video
            shutil.copytree(d, ROOT / "y")
            rec = add_combined(["x", "y"], "What do they agree on?")
            ans = {"title": "Sleep", "summary": "Both say to sleep early.", "points": [
                {"text": "Sleep early.", "quote": "you should sleep early", "video": "x", "group": "They agree"},
                {"text": "Eat.", "quote": "never skip a meal", "video": "y", "group": "They agree"}]}

            def ans_refused(change, words: str) -> bool:
                dr = copy.deepcopy(ans)
                change(dr)
                return any(words in b for b in check_answer(["x", "y"], dr)[1])

            check(answer_limits(1) == (ANSWER_POINTS, MORE_MAX) and answer_limits(10) == (20, MORE_MANY)
                  and answer_limits(40)[0] == POINTS_MANY, "an answer's room: 8 points for one video, two a video across "
                                                           "several, never more than 24")
            check(ans_refused(lambda dr: dr["points"][1].update(video="x"), "quote more than one"),
                  "an answer across videos that quotes only one of them: refused")
            check(ans_refused(lambda dr: dr["points"][1].pop("group"), "give every point one"),
                  "a heading on some points only: refused")
            check(ans_refused(lambda dr: dr.update(more="x" * (MORE_MANY + 1)), f"at most {MORE_MANY}"),
                  "Claude's own part longer than its room: refused")
            save_answer(COMBINED, rec["id"], ans)
            (ROOT / COMBINED / f"{rec['id']}_calendar.html").write_text("<p>the plan</p>", encoding="utf-8")
            page = combined_page(rec["id"])
            check("### They agree" in page["md"] and [f["label"] for f in page["files"]] == ["calendar"]
                  and len(page["answer"]["points"]) == 2 and not page["same"],
                  "a good answer: saved, its heading in the Markdown, the file made beside it listed on its page")
        finally:
            ROOT = old
    print("notes selfcheck: " + ("PASS" if ok else "FAIL"))
    return 0 if ok else 1
