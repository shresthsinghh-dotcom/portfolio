#!/usr/bin/env python3
"""
sync_music.py — rebuild philosophy/music-data.js from the music Google Doc.

Run by .github/workflows/sync-music.yml once a day (and on demand). You can also
run it yourself:  python scripts/sync_music.py

How the doc must be laid out (Format > Paragraph styles):
  Heading 1  "Shelf One", "Shelf Two", ...  -> CDs I own        (any Heading 1 starting with "Shelf")
  Heading 1  "Wishlist"                     -> CDs I want to buy
  Heading 1  "Genres"                       -> what I have heard / want to hear
  Heading 2  an artist (under Shelf/Wishlist) or a genre (under Genres)
  Normal     one entry per line

Entry lines:
  Genres:   "Drake - 5 (VFam.) D"  -> heard: Very Familiar, discography downloaded
            "Kid Cudi"             -> not heard yet
  Shelves:  "Thriller - 4 (VFam.)" -> an album (the listen count is ignored)
            bold "The Wall", then "Disc One - 4 (Fam.)", "Disc Two ..." -> one multi-disc set
  Wishlist: bold line   -> especially wanted
            "(all other albums welcome...)" or "All Other Albums Welcome!!" -> a note

Safety: if the doc can't be read, or the new data has far fewer entries than the
current file, the script exits with an error and writes nothing.
"""
import argparse, html, json, os, re, sys, urllib.request
from datetime import datetime, timezone
from html.parser import HTMLParser

DOC_ID = os.environ.get("MUSIC_DOC_ID", "1USOc3Gw5SIbWDzP_T4z6MswYsoSDguSH8FhyG0dmQIM")
EXPORT_URL = "https://docs.google.com/document/d/{id}/export?format=html"
OUT_DEFAULT = os.path.join(os.path.dirname(__file__), "..", "philosophy", "music-data.js")

CODES = {"unf": "Unf.", "aqt": "Aqt.", "fam": "Fam.", "vfam": "VFam."}
# "- 4 (Fam.)", " 1 (Unf.)", "- 5 V(Fam.)", "-4(VFam.)", "- 4 (Fam).", optional trailing " D"
ARTIST_SUFFIX = re.compile(r"\s*-?\s*\d+\s*([A-Za-z]?)\s*\(([^)]*)\)\.?\s*(D)?\s*$")
ALBUM_SUFFIX = re.compile(r"\s*(?:-\s*\d+|\s\d+(?=\s*[A-Za-z]?\())\s*(?:([A-Za-z]?)\s*\(([^)]*)\)\.?)?\s*$")
DISC_LINE = re.compile(r"^(disc|cd|side)\b|^\d+[- ]?tracks?\b", re.I)
NOTE_LINE = re.compile(r"^\(|welcome", re.I)


# ---------------------------------------------------------------- HTML -> blocks
class DocParser(HTMLParser):
    """Turns a Google Docs HTML export into [(kind, text, bold)] blocks."""
    BLOCKS = {"h1", "h2", "h3", "h4", "p", "li"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.blocks, self.bold_classes = [], set()
        self._in_style = False
        self._kind = None
        self._runs = []          # [(text, bold)] for the current block
        self._bold_stack = []

    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == "style":
            self._in_style = True
        elif tag in self.BLOCKS:
            self._flush(); self._kind = "h2" if tag in ("h3", "h4") else tag
        elif tag == "br" and self._kind:
            kind = self._kind; self._flush(); self._kind = kind
        elif tag in ("span", "b", "strong"):
            classes = set((a.get("class") or "").split())
            style = a.get("style") or ""
            bold = tag in ("b", "strong") or bool(classes & self.bold_classes) or bool(
                re.search(r"font-weight:\s*(bold|[6-9]00)", style))
            self._bold_stack.append(bold)

    def handle_endtag(self, tag):
        if tag == "style":
            self._in_style = False
        elif tag in self.BLOCKS:
            self._flush()
        elif tag in ("span", "b", "strong") and self._bold_stack:
            self._bold_stack.pop()

    def handle_data(self, data):
        if self._in_style:
            for cls, body in re.findall(r"\.([\w-]+)\s*\{([^}]*)\}", data):
                if re.search(r"font-weight:\s*(bold|[6-9]00)", body):
                    self.bold_classes.add(cls)
        elif self._kind:
            self._runs.append((data, any(self._bold_stack)))

    def _flush(self):
        if self._kind:
            text = re.sub(r"\s+", " ", "".join(t for t, _ in self._runs)).strip()
            if text:
                # A line counts as bold when it STARTS bold, e.g. "**Bully Deluxe** (DELUXE ONLY)".
                vis = [b for t, b in self._runs if t.strip()]
                bold = bool(vis) and vis[0]
                self.blocks.append((self._kind, text, bold))
        self._kind, self._runs = None, []


# ---------------------------------------------------------------- line parsers
def norm_code(prefix, inside):
    raw = (prefix + inside).lower().replace(".", "").replace(" ", "")
    found = []
    for part in raw.split("/"):
        if "vfam" in part or (part.startswith("v") and "fam" in part):
            found.append("vfam")
        else:
            for key in ("unf", "aqt", "fam"):
                if key in part:
                    found.append(key); break
    return "/".join(CODES[k] for k in found) or None


def parse_artist(line):
    m = ARTIST_SUFFIX.search(line)
    if not m:
        return {"name": line.strip(" -"), "heard": False}
    return {"name": line[:m.start()].strip(" -"), "heard": True,
            "code": norm_code(m.group(1), m.group(2)), "discog": bool(m.group(3))}


def parse_album(line):
    m = ALBUM_SUFFIX.search(line)
    title, code = (line[:m.start()], norm_code(m.group(1) or "", m.group(2) or "")) if m else (line, None)
    title = re.sub(r"[\s:–-]+$", "", title.strip()) or line.strip()
    return title, code


# ---------------------------------------------------------------- build data
def build(blocks):
    section, group = None, None
    genres, owned, wish = [], {}, {}
    for kind, text, bold in blocks:
        if kind == "h1":
            t = text.lower()
            section = "owned" if t.startswith("shelf") else "wish" if t.startswith("wish") else "genres" if t.startswith("genre") else None
            group = None
            continue
        if section is None:
            continue
        if kind == "h2":
            if section == "genres":
                name, _, sub = text.partition(":")
                group = {"name": name.strip(), "subtitle": sub.strip(), "artists": []}
                genres.append(group)
            else:
                book = owned if section == "owned" else wish
                group = book.setdefault(text.strip(), {"artist": text.strip(), "items": [], "notes": []})
            continue
        if group is None:          # text before the first artist/genre, e.g. "Bolded albums especially desired."
            continue
        if section == "genres":
            group["artists"].append(parse_artist(text))
        elif section == "owned":
            title, code = parse_album(text)
            last = group["items"][-1] if group["items"] else None
            if bold:
                group["items"].append({"title": title, "discs": 0})
            elif last is not None and "discs" in last and DISC_LINE.search(text):
                last["discs"] += 1
            else:
                group["items"].append({"title": title, "code": code})
        else:  # wishlist
            if NOTE_LINE.search(text) and not bold:
                group["notes"].append(text.strip())
            else:
                group["items"].append({"title": text.strip(), "star": bold})
    key = lambda d: d["artist"].lower()
    return {
        "genres": [g for g in genres if g["artists"]],
        "owned": sorted(owned.values(), key=key),
        "wishlist": sorted(wish.values(), key=key),
    }


def counts(data):
    heard = sum(a["heard"] for g in data["genres"] for a in g["artists"])
    total = sum(len(g["artists"]) for g in data["genres"])
    return {"artists": total, "heard": heard, "owned_albums": sum(len(a["items"]) for a in data["owned"]),
            "owned_artists": len(data["owned"]), "wishlist_albums": sum(len(a["items"]) for a in data["wishlist"])}


def previous(path):
    try:
        txt = open(path, encoding="utf-8").read()
        m = re.search(r"const MUSIC = (\{.*\});", txt, re.S)
        return json.loads(m.group(1)) if m else None
    except (OSError, ValueError):
        return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--input", help="read a saved HTML export instead of downloading the doc")
    ap.add_argument("--out", default=OUT_DEFAULT)
    ap.add_argument("--min-ratio", type=float, default=0.7, help="refuse to shrink any list below this fraction")
    args = ap.parse_args()

    if args.input:
        raw = open(args.input, encoding="utf-8").read()
    else:
        req = urllib.request.Request(EXPORT_URL.format(id=DOC_ID), headers={"User-Agent": "music-sync"})
        with urllib.request.urlopen(req, timeout=60) as r:
            raw = r.read().decode("utf-8", "replace")

    p = DocParser(); p.feed(raw); p.close()
    data = build(p.blocks)
    c = counts(data)
    print("parsed:", json.dumps(c))

    problems = []
    if c["artists"] < 20:        problems.append("fewer than 20 artists under 'Genres' (is the doc shared, with a 'Genres' Heading 1?)")
    if c["owned_albums"] == 0:   problems.append("no CDs found (are the shelves Heading 1s starting with 'Shelf'?)")
    if c["wishlist_albums"] == 0: problems.append("no wishlist albums found (is 'Wishlist' a Heading 1?)")
    prev = previous(args.out)
    if prev and "counts" in prev:
        for k in ("artists", "owned_albums", "wishlist_albums"):
            if prev["counts"].get(k) and c[k] < prev["counts"][k] * args.min_ratio:
                problems.append(f"{k} dropped from {prev['counts'][k]} to {c[k]}")
    if problems:
        print("NOT updating music-data.js:\n  - " + "\n  - ".join(problems), file=sys.stderr)
        sys.exit(1)

    data["counts"] = c
    if prev and {k: v for k, v in prev.items() if k != "synced"} == data:
        print("no changes in the doc; music-data.js left as is")
        return
    data["synced"] = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    body = json.dumps(data, ensure_ascii=False, indent=1)
    with open(args.out, "w", encoding="utf-8") as f:
        f.write("/* AUTO-GENERATED by scripts/sync_music.py from the music Google Doc.\n"
                "   Do not edit by hand: edit the doc, and the daily sync rewrites this file. */\n"
                f"const MUSIC = {body};\n")
    print("wrote", os.path.normpath(args.out))


if __name__ == "__main__":
    main()
