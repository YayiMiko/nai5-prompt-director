#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Extract and normalize an arbitrary artist set for NAI5 Prompt Director.

Standard library only (Python 3.10+). Supports:
  .docx (paragraphs + tables), .xlsx (all sheets; header detection),
  .txt/.md/.csv/.json; also stdin with "-".

Numbered-group DOCX files (numbered titles plus trailing "画师串 N 位 ｜ 例图 N
张" notes) are parsed as whole entries in addition to the legacy flat list:
  python tools/artist_set.py "groups.docx" --index ".nai5-local/groups.json"
  python tools/artist_set.py "groups.docx" --index ".nai5-local/groups.json" --ids 0001,0002
  python tools/artist_set.py "groups.docx" --index ".nai5-local/groups.json" --sample 5 --section 厚涂
  python tools/artist_set.py "groups.docx" --index ".nai5-local/groups.json" --ids 0001 --images out/

It never invents artists or weights. Ambiguous records are flagged.
Output is a canonical JSON object (for --json):
  {source, count, weighted_count, groups, artists:[{name,weight,group,order,raw,source,ambiguous}]}
Combined output adds version/source_size/source_mtime_ns/entry_count/sections/
entries/issues; `entries` keeps each group's prompt, note, embedded image paths,
@ artists in original order, non-artist tags, and per-entry issues.
"""
from __future__ import annotations

import argparse
import csv
import io
import json
import math
import os
import posixpath
import random
import re
import sys
import zipfile
import xml.etree.ElementTree as ET
from pathlib import Path

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
X = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}"
R = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}"
PR = "{http://schemas.openxmlformats.org/package/2006/relationships}"
A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
V = "{urn:schemas-microsoft-com:vml}"

INDEX_VERSION = 2
GROUP_TITLE_RE = re.compile(r"^(\d+)\s*[·•]\s*(.+?)\s*$")
GROUP_NOTE_RE = re.compile(r"^画师串\s*(\d+)\s*位\s*[｜|]\s*例图\s*(\d+)\s*张")
SECTION_RE = re.compile(r"^(.+?)\s*[（(]\s*(\d+)\s*条\s*[）)]\s*$")
ARTIST_RE = re.compile(r"\[@([^\[\]\n]*)\]|(?<![\w@])@([^,;\[\]\n]+)")
WEIGHT_RE = re.compile(r"-?\d*\.?\d+")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif", ".bmp"}

HEADER_ALIASES = {
    "name": {"artist", "artists", "name", "author", "画师", "画师名", "作者", "名字"},
    "weight": {"weight", "w", "权重", "weighted"},
    "group": {"group", "style", "category", "组", "分组", "风格", "类别"},
    "note": {"note", "notes", "备注", "说明", "description"},
}
PROMPT_HINTS = re.compile(
    r"\b(1girl|1boy|2girls|2boys|solo|anime illustration|best quality|masterpiece|"
    r"very aesthetic|looking at viewer|full body|upper body|cowboy shot|year 20\d\d|"
    r"high quality|amazing quality|white background)\b",
    re.I,
)
PROSE_HINTS = re.compile(r"\b(she|he|her|his|they|their|wearing|holding|stands|sits)\b", re.I)


def norm_header(s: str) -> str:
    return re.sub(r"[\s_\-]+", "", str(s or "").strip().lower())


def clean_name(s: str) -> str:
    s = str(s or "").strip()
    s = s.strip("`\"' ")
    s = re.sub(r"^(?:artist\s*:\s*)", "", s, flags=re.I)
    s = s.lstrip("@").strip()
    # Parentheses may be part of the artist's disambiguating suffix.
    s = s.strip("[]{} \t,;|")
    s = re.sub(r"\s+", " ", s)
    if not s or len(s) > 160:
        return ""
    return s


def parse_weight(v) -> tuple[float | None, bool, str]:
    if v is None or str(v).strip() == "":
        return None, False, ""
    s = str(v).strip()
    m = re.search(r"[-+]?\d*\.?\d+", s)
    if not m:
        return None, True, f"weight not numeric: {s!r}"
    w = float(m.group(0))
    note = ""
    ambiguous = False
    if w <= 0:
        return None, True, f"weight <= 0: {w}"
    if w > 2.0:
        w = 2.0
        ambiguous = True
        note = f"weight > 2.0 clamped to 2.0 (raw {s!r})"
    if w < 0.1:
        w = 0.1
        ambiguous = True
        note = f"weight < 0.1 clamped to 0.1 (raw {s!r})"
    return round(w, 3), ambiguous, note


def artist_name_problem(name: str) -> str:
    """Flag names that look like mangled NAI/Noob2 tags rather than artist names."""
    if not name:
        return "empty artist name"
    if "@" in name:
        return "artist name contains '@'"
    if ":" in name:
        return "artist name contains ':'"
    if "," in name or '"' in name:
        return "artist name contains a comma or double quote"
    if re.search(r"[;|｜]", name):
        return "artist name contains a separator"
    if re.match(r"^\d*\.\d+\s", name):
        return "artist token starts with a weight-like number"
    if re.search(r"\s\d*\.\d+\s*$", name):
        return "artist token ends with a weight-like number"
    outside = re.sub(r"\([^()]*\)", "", name)
    if re.search(r"\bartist\b", outside, re.I):
        return "artist token contains inline artist syntax"
    if re.search(r"\byear\s+20\d\d\b", name, re.I):
        return "artist token contains a year tag"
    return ""


def read_artist_token(raw: str) -> tuple[str, float, bool, list[str]]:
    """Parse one @token; return (name, weight, weight_explicit, problems)."""
    raw = raw.strip()
    weight = 1.0
    explicit = False
    problems: list[str] = []
    if raw.startswith("[@"):
        m = re.fullmatch(r"\[@([^\[\]\n]*)\]", raw)
        if not m:
            return "", weight, explicit, ["malformed bracketed artist token"]
        inner = m.group(1)
        if "::" in inner:
            name, w = inner.rsplit("::", 1)
            name = name.strip()
            w = w.strip()
            if WEIGHT_RE.fullmatch(w):
                value = float(w)
                if not math.isfinite(value):
                    problems.append(f"weight {w!r} is not finite")
                else:
                    weight = value
                    explicit = True
                    if weight <= 0:
                        problems.append(f"weight {weight:g} is not positive")
            else:
                problems.append(f"weight {w!r} is not numeric")
        else:
            name = inner.strip()
            problems.append("bracketed artist is missing ::weight")
    elif raw.startswith("@"):
        name = raw[1:].strip()
        if "::" in name:
            problems.append("bare @ artist carries ::weight; expected [@name::weight]")
    else:
        return "", weight, explicit, ["not an artist token"]
    name_problem = artist_name_problem(name)
    if name_problem:
        problems.append(name_problem)
    return name, weight, explicit, problems


def parse_prompt_artists(prompt: str) -> tuple[list[dict], list[str], list[str], str]:
    """Extract @name and [@name::w] in one pass, keeping input order."""
    artists: list[dict] = []
    issues: list[str] = []
    parts: list[str] = []
    last = 0
    for order, m in enumerate(ARTIST_RE.finditer(prompt), 1):
        start, end, raw = m.start(), m.end(), m.group(0)
        if m.group(1) is None:
            if start > 0 and prompt[start - 1] == "[":
                start -= 1
                raw = "[" + raw
            raw = raw.strip()
        name, weight, explicit, problems = read_artist_token(raw)
        issue_text = "; ".join(problems)
        artists.append({
            "name": name, "weight": weight, "weight_explicit": explicit, "raw": raw, "order": order,
            "valid": not problems, "issue": issue_text,
        })
        for problem in problems:
            issues.append(f"artist #{order} {raw!r}: {problem}")
        parts.append(prompt[last:start])
        last = end
    parts.append(prompt[last:])
    residual = " ".join(parts)
    others = [x.strip() for x in residual.split(",") if x.strip()]
    return artists, others, issues, residual


def prompt_syntax_issues(prompt: str, residual: str) -> list[str]:
    issues: list[str] = []
    if prompt.count("[") != prompt.count("]"):
        issues.append("unbalanced square brackets in prompt")
    if re.search(r"(?<![\w@])artist\s*:(?!:)", residual, re.I):
        issues.append("artist tag without @ prefix in prompt")
    if "@" in residual:
        issues.append("stray '@' in prompt")
    if re.search(r"\d\s*;+\s*:?", residual):
        issues.append("suspicious ';' weight syntax in prompt")
    return issues


def detect_header(cells: list[str]) -> dict | None:
    keys = [norm_header(c) for c in cells]
    out = {}
    for role, aliases in HEADER_ALIASES.items():
        for i, k in enumerate(keys):
            if k in aliases:
                out[role] = i
                break
    if "name" in out:
        return out
    return None


def parse_text_line(line: str) -> list[tuple[str, float | None, str]]:
    """Return [(name, weight_or_None, raw_token)] from one line.
    Marked artist tokens (@ / artist: / [::]) take priority; otherwise pure list.
    """
    raw = line.strip()
    if not raw or raw.startswith("#") or raw.startswith("//") or raw.startswith(">"):
        return []
    if re.search(r"[。！？；]$", raw) or "：" in raw:
        return []
    # code fences / headings / table separators
    if raw.startswith("```") or re.fullmatch(r"[-=*_| :]+", raw):
        return []
    marked = []

    def add(position, name, weight=None):
        name = clean_name(name)
        if name:
            marked.append((position, name, weight, raw))

    # Do not mutate the original; consume spans from a working copy.
    work = raw

    def consume(pattern, flags=0):
        nonlocal work
        for m in list(re.finditer(pattern, work, flags)):
            yield m
        # Preserve offsets across passes so mixed token formats keep input order.
        work = re.sub(pattern, lambda m: ' ' * len(m[0]), work, flags=flags)

    # 1) [@name::0.8] / [name::0.8]
    for m in consume(r"\[\s*@?([^\[\]\n]+?)\s*::\s*([0-9]*\.?[0-9]+)\s*\]"):
        add(m.start(), m.group(1), parse_weight(m.group(2))[0])
    # 2) 0.8::artist:name:: or 0.8::artist:name7, ::
    for m in consume(r"([0-9]*\.?[0-9]+)\s*::\s*artist\s*:\s*([^,;:\n]+?)\s*,?\s*::", re.I):
        add(m.start(), m.group(2), parse_weight(m.group(1))[0])
    # 3) artist:name::0.8::
    for m in consume(r"artist\s*:\s*([^,;:\n]+?)\s*::\s*([0-9]*\.?[0-9]+)\s*::", re.I):
        add(m.start(), m.group(1), parse_weight(m.group(2))[0])
    # 4) @name (bare; not email-like)
    for m in consume(r"(?<![\w@])@([^,;\[\]\n]+?)(?=\s*(?:,|;|\]|::|$))"):
        add(m.start(), m.group(1))
    # 5) artist:name (bare)
    for m in consume(r"artist\s*:\s*([^,;:\n]+?)(?=\s*(?:,|;|\n|$))", re.I):
        add(m.start(), m.group(1))
    # 6) (name:0.8) — only if line is mostly a list of these
    if not marked and re.search(r"\([^()]+:\s*[0-9]*\.?[0-9]+\s*\)", raw):
        for m in consume(r"\(([^()]+?)\s*:\s*([0-9]*\.?[0-9]+)\s*\)"):
            add(m.start(), m.group(1), parse_weight(m.group(2))[0])

    if marked:
        return [(name, weight, source) for _, name, weight, source in sorted(marked)]

    # Prompt line with no marked artists: don't treat all tags as artists.
    if raw.count(",") >= 3 and PROMPT_HINTS.search(raw):
        return []

    # Pure list: one per line, or comma/semicolon separated names.
    # "name | 0.8" shorthand
    if "|" in raw and raw.count("|") == 1:
        a, b = [x.strip() for x in raw.split("|", 1)]
        w, amb, _ = parse_weight(b)
        if a and (w is not None or re.fullmatch(r"\d*\.?\d+", b)):
            return [(clean_name(a), w or 1.0, raw)]

    names = [clean_name(x) for x in re.split(r"[,;|\t]+", raw)]
    names = [n for n in names if n]
    # If the "names" look like prose, skip rather than poison the set.
    if len(names) >= 4 and (PROSE_HINTS.search(raw) or raw.count(" ") > 12):
        return []
    return [(n, None, raw) for n in names]


def process_table(rows: list[list[str]], source: str, default_group: str = "") -> list[dict]:
    rows = [[str(c or "").strip() for c in r] for r in rows]
    rows = [r for r in rows if any(r)]
    if not rows:
        return []
    header = detect_header(rows[0])
    if header:
        data = rows[1:]
    else:
        # Infer: first non-numeric column = name; numeric column = weight; other = group.
        data = rows
        ncol = max(len(r) for r in rows)
        name_col = None
        weight_col = None
        group_col = None
        for ci in range(ncol):
            vals = [r[ci] for r in rows if ci < len(r) and r[ci] != ""]
            if not vals:
                continue
            nums = sum(1 for v in vals if re.fullmatch(r"[0-9]*\.?[0-9]+", v))
            if nums >= max(1, len(vals) * 0.7) and weight_col is None:
                weight_col = ci
            elif name_col is None:
                name_col = ci
            elif group_col is None:
                group_col = ci
        if name_col is None:
            name_col = 0
        header = {"name": name_col}
        if weight_col is not None:
            header["weight"] = weight_col
        if group_col is not None:
            header["group"] = group_col
    out = []
    for r in data:
        if header.get("name", 0) >= len(r):
            continue
        name = clean_name(r[header["name"]])
        if not name:
            continue
        weight = None
        amb = False
        note = ""
        if "weight" in header and header["weight"] < len(r):
            weight, amb, note = parse_weight(r[header["weight"]])
        group = default_group
        if "group" in header and header["group"] < len(r) and r[header["group"]]:
            group = r[header["group"]]
        raw = "\t".join(r)
        out.append({
            "name": name, "weight": weight, "group": group or "",
            "raw": raw, "source": source, "ambiguous": amb, "note": note,
        })
    return out


def extract_docx(path: Path) -> list[str]:
    with zipfile.ZipFile(path) as z:
        xml = z.read("word/document.xml")
    root = ET.fromstring(xml)
    body = root.find(W + "body")
    lines: list[str] = []
    if body is None:
        return lines
    for child in body:
        if child.tag == W + "p":
            txt = "".join(t.text or "" for t in child.iter(W + "t")).strip()
            style = ""
            ppr = child.find(W + "pPr")
            if ppr is not None:
                ps = ppr.find(W + "pStyle")
                if ps is not None:
                    style = ps.get(W + "val", "") or ""
            if style.lower().startswith(("heading", "title")):
                continue
            if txt and not txt.endswith(("。", "！", "？")) and not txt.startswith(">"):
                lines.append(txt)
        elif child.tag == W + "tbl":
            for tr in child.findall(W + "tr"):
                cells = []
                for tc in tr.findall(W + "tc"):
                    cells.append("".join(t.text or "" for t in tc.iter(W + "t")).strip())
                if any(cells):
                    lines.append("\t".join(cells))
    return lines


def resolve_image_target(target: str, mode: str, names: set[str]) -> tuple[str, str]:
    target = str(target or "").strip()
    if mode.lower() == "external" or re.match(r"^[a-z][a-z0-9+.-]*://", target, re.I):
        return "", f"image target is external: {target!r}"
    t = target.replace("\\", "/")
    if t.startswith("/"):
        zp = posixpath.normpath(t.lstrip("/"))
    elif t.startswith("word/"):
        zp = posixpath.normpath(t)
    else:
        zp = posixpath.normpath(posixpath.join("word", t))
    if zp in ("", ".") or zp == ".." or zp.startswith("../"):
        return "", f"image target escapes package: {target!r}"
    if zp not in names:
        return "", f"image target not in package: {target!r} -> {zp}"
    return zp, ""


def extract_docx_groups(path: Path) -> dict | None:
    """Return a combined document dict for numbered-group DOCX files, else None."""
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if "word/document.xml" not in names:
            return None
        root = ET.fromstring(z.read("word/document.xml"))
        rmap: dict[str, tuple[str, str]] = {}
        rel_path = "word/_rels/document.xml.rels"
        if rel_path in names:
            for rel in ET.fromstring(z.read(rel_path)):
                if rel.tag == PR + "Relationship":
                    rmap[rel.get("Id", "")] = (rel.get("Target", ""), rel.get("TargetMode", ""))
    body = root.find(W + "body")
    if body is None:
        return None
    paras: list[tuple[str, list[str]]] = []
    for child in body:
        if child.tag != W + "p":
            continue
        text = "".join(t.text or "" for t in child.iter(W + "t")).strip()
        rids = []
        for blip in child.iter(A + "blip"):
            rid = blip.get(R + "embed")
            if rid:
                rids.append(rid)
        for image in child.iter(V + "imagedata"):
            rid = image.get(R + "id")
            if rid:
                rids.append(rid)
        paras.append((text, rids))
    if not any(GROUP_TITLE_RE.match(t) for t, _ in paras if t):
        return None
    if not any(GROUP_NOTE_RE.match(t) for t, _ in paras if t):
        return None
    entries: list[dict] = []
    sections: list[dict] = []
    top_issues: list[str] = []
    seen_ids: set[str] = set()
    current: dict | None = None
    current_section: dict | None = None
    started = False

    def flush_images(entry: dict, rids: list[str]) -> None:
        for rid in rids:
            if rid not in rmap:
                entry["issues"].append(f"image relationship {rid!r} is missing")
                continue
            target, mode = rmap[rid]
            zp, err = resolve_image_target(target, mode, names)
            if err:
                entry["issues"].append(err)
            else:
                entry["images"].append(zp)

    for text, rids in paras:
        if rids and not text:
            if current is not None:
                flush_images(current, rids)
            elif started:
                top_issues.append("image paragraph outside any entry")
            continue
        if not text:
            continue
        if GROUP_NOTE_RE.match(text):
            if current is None:
                top_issues.append("trailing note outside any entry")
            elif current["_declared"] is not None:
                current["issues"].append("multiple trailing notes")
            else:
                m = GROUP_NOTE_RE.match(text)
                current["_declared"] = (int(m.group(1)), int(m.group(2)))
                current["note"] = text
            continue
        m = GROUP_TITLE_RE.match(text)
        if m:
            started = True
            eid, title = m.group(1), m.group(2).strip()
            current = {
                "id": eid, "title": title,
                "section": current_section["name"] if current_section else "",
                "prompt": "", "note": "", "images": [], "artists": [], "others": [],
                "issues": [], "_declared": None,
            }
            if current_section is None:
                current["issues"].append("entry appears before any section heading")
            else:
                current_section["count"] += 1
            if eid in seen_ids:
                current["issues"].append(f"duplicate id {eid!r}")
                top_issues.append(f"duplicate entry id {eid!r}")
            seen_ids.add(eid)
            entries.append(current)
            if rids:
                flush_images(current, rids)
            continue
        m = SECTION_RE.match(text)
        if m:
            started = True
            current = None
            current_section = {"name": m.group(1).strip(), "declared": int(m.group(2)), "count": 0}
            sections.append(current_section)
            continue
        if current is None:
            if started:
                top_issues.append(f"text outside any entry: {text[:80]!r}")
            continue
        if current["prompt"]:
            current["prompt"] += "\n" + text
            current["issues"].append("multiple prompt paragraphs")
        else:
            current["prompt"] = text
        if rids:
            flush_images(current, rids)

    for entry in entries:
        prompt = entry["prompt"]
        artists, others, artist_issues, residual = parse_prompt_artists(prompt)
        entry["artists"] = artists
        entry["others"] = others
        entry["issues"].extend(artist_issues)
        if prompt:
            entry["issues"].extend(prompt_syntax_issues(prompt, residual))
        else:
            entry["issues"].append("missing prompt")
        declared = entry.pop("_declared")
        if not entry["note"]:
            entry["issues"].append("missing trailing note")
        if declared is not None:
            if declared[0] != len(artists):
                entry["issues"].append(f"artist count: note says {declared[0]}, parsed {len(artists)}")
            if declared[1] != len(entry["images"]):
                entry["issues"].append(f"image count: note says {declared[1]}, parsed {len(entry['images'])}")
        if not entry["images"] and (declared is None or declared[1] > 0):
            entry["issues"].append("missing images")
    for section in sections:
        if section["declared"] != section["count"]:
            msg = f"section {section['name']!r}: heading says {section['declared']} entries, parsed {section['count']}"
            top_issues.append(msg)
            for entry in entries:
                if entry["section"] == section["name"]:
                    entry["issues"].append(msg)
    for entry in entries:
        entry["blocked"] = nai5_blocked(entry) or any(not artist.get("valid", True) for artist in entry["artists"])
    st = path.stat()
    return {
        "kind": "docx-groups",
        "source": str(path.resolve()),
        "source_size": st.st_size,
        "source_mtime_ns": st.st_mtime_ns,
        "sections": sections,
        "entries": entries,
        "issues": top_issues,
    }


def extract_xlsx(path: Path) -> list[list[str]]:
    """Return list of tables, one per sheet; table rows are cell text lists."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        sst: list[str] = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall(X + "si"):
                sst.append("".join(t.text or "" for t in si.iter(X + "t")))
        sheet_targets: list[tuple[str, str]] = []
        try:
            wb = ET.fromstring(z.read("xl/workbook.xml"))
            rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
            rmap = {rel.get("Id"): rel.get("Target") for rel in rels}
            for sh in wb.find(X + "sheets"):
                rid = sh.get(R + "id")
                target = rmap.get(rid, "")
                if target:
                    target = target.lstrip("/")
                    if not target.startswith("xl/"):
                        target = "xl/" + target
                    sheet_targets.append((sh.get("name") or target, target))
        except Exception:
            sheet_targets = []
        if not sheet_targets:
            for n in sorted(names):
                if re.fullmatch(r"xl/worksheets/sheet\d+\.xml", n):
                    sheet_targets.append((Path(n).stem, n))
        tables = []
        for title, target in sheet_targets:
            if target not in names:
                continue
            try:
                root = ET.fromstring(z.read(target))
            except Exception:
                continue
            rows: list[list[str]] = []
            sd = root.find(X + "sheetData")
            if sd is None:
                continue
            for row in sd.findall(X + "row"):
                vals: list[str] = []
                for c in row.findall(X + "c"):
                    ref = c.get("r", "")
                    col = 0
                    for ch in re.match(r"[A-Z]+", ref or "").group(0) if re.match(r"[A-Z]+", ref or "") else "":
                        col = col * 26 + (ord(ch) - 64)
                    col = max(0, col - 1)
                    while len(vals) <= col:
                        vals.append("")
                    t = c.get("t")
                    v = c.find(X + "v")
                    is_ = c.find(X + "is")
                    val = ""
                    if t == "s" and v is not None and (v.text or "").isdigit():
                        idx = int(v.text)
                        val = sst[idx] if idx < len(sst) else ""
                    elif t == "inlineStr" and is_ is not None:
                        val = "".join(tt.text or "" for tt in is_.iter(X + "t"))
                    elif v is not None and v.text is not None:
                        val = v.text
                    vals[col] = str(val)
                if any(x.strip() for x in vals):
                    rows.append(vals)
            if rows:
                tables.append((title, rows))
        return tables


def extract_json(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8-sig"))
    out: list[dict] = []

    def walk(obj, group=""):
        if isinstance(obj, dict):
            if "artists" in obj and isinstance(obj["artists"], list) and "name" not in obj:
                g = str(obj.get("group", group) or group)
                for it in obj["artists"]:
                    walk(it, g)
                return
            name = None
            for k in ("name", "artist", "author", "画师", "作者"):
                if obj.get(k):
                    name = str(obj[k])
                    break
            if name:
                weight, amb, note = parse_weight(obj.get("weight", obj.get("w", obj.get("权重"))))
                g = str(obj.get("group", obj.get("style", group)) or group)
                out.append({"name": clean_name(name), "weight": weight, "group": g,
                            "raw": json.dumps(obj, ensure_ascii=False), "source": str(path),
                            "ambiguous": amb, "note": note})
                return
            for k, v in obj.items():
                if isinstance(v, (list, dict)):
                    walk(v, group)
        elif isinstance(obj, list):
            for it in obj:
                if isinstance(it, str):
                    for n, w, raw in parse_text_line(it):
                        out.append({"name": n, "weight": w, "group": group, "raw": raw,
                                    "source": str(path), "ambiguous": False, "note": ""})
                else:
                    walk(it, group)

    walk(data)
    return out


def read_text(path: Path) -> str:
    raw = path.read_bytes()
    for enc in ("utf-8-sig", "utf-8", "gb18030", "utf-16"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def extract_md(text: str, source: str) -> list[dict]:
    lines = text.splitlines()
    records: list[dict] = []
    i = 0
    while i < len(lines):
        ln = lines[i]
        if "|" in ln and ln.strip().startswith("|") and i + 1 < len(lines) and re.match(r"^\s*\|?\s*[-: ]+\|", lines[i + 1]):
            tbl = []
            j = i
            while j < len(lines) and "|" in lines[j] and lines[j].strip():
                row = [c.strip() for c in lines[j].strip().strip("|").split("|")]
                if not re.match(r"^[-: ]+$", "".join(row)):
                    tbl.append(row)
                j += 1
            records.extend(process_table(tbl, source))
            i = j
            continue
        line = re.sub(r"^\s*[-*+]\s+", "", ln)
        always_tables = False
        if "\t" in line:
            records.extend(process_table([line.split("\t")], source))
        else:
            for name, weight, raw in parse_text_line(line):
                records.append({"name": name, "weight": weight, "group": "",
                                "raw": raw, "source": source, "ambiguous": False, "note": ""})
        i += 1
    return records


def extract_csv(path: Path) -> list[dict]:
    text = read_text(path)
    rows = list(csv.reader(io.StringIO(text)))
    return process_table(rows, str(path))


def extract_any(path: Path) -> list[dict] | dict:
    suf = path.suffix.lower()
    source = str(path)
    if suf == ".docx":
        groups = extract_docx_groups(path)
        if groups is not None:
            return groups
        lines = extract_docx(path)
        recs: list[dict] = []
        # Paragraphs and table rows come in document order; group consecutive
        # tab-separated rows into one table so header detection works.
        i = 0
        while i < len(lines):
            ln = lines[i]
            if "\t" in ln:
                table = []
                while i < len(lines) and "\t" in lines[i]:
                    table.append(lines[i].split("\t"))
                    i += 1
                recs.extend(process_table(table, source))
                continue
            parts = [p.strip() for p in ln.strip().strip("|").split("|")]
            if len(parts) >= 2 and re.fullmatch(r"[0-9]*\.?[0-9]+", parts[1] or ""):
                recs.extend(process_table([parts], source))
                i += 1
                continue
            for n, w, raw in parse_text_line(ln):
                recs.append({"name": n, "weight": w, "group": "", "raw": raw,
                             "source": source, "ambiguous": False, "note": ""})
            i += 1
        return recs
    if suf == ".xlsx":
        recs = []
        for title, rows in extract_xlsx(path):
            recs.extend(process_table(rows, source, default_group=title))
        return recs
    if suf == ".json":
        return extract_json(path)
    if suf == ".csv":
        return extract_csv(path)
    text = read_text(path)
    if suf in (".md", ".markdown"):
        return extract_md(text, source)
    recs = []
    for line in text.splitlines():
        for n, w, raw in parse_text_line(line):
            recs.append({"name": n, "weight": w, "group": "", "raw": raw,
                         "source": source, "ambiguous": False, "note": ""})
    return recs


def normalize(raw_records: list[dict] | dict, source: str) -> dict:
    if isinstance(raw_records, dict) and raw_records.get("kind") == "docx-groups":
        return normalize_combined(raw_records, source)
    merged: dict[str, dict] = {}
    order = 0
    for r in raw_records:
        name = clean_name(r.get("name", ""))
        if not name:
            continue
        key = name.casefold()
        order += 1
        if key in merged:
            cur = merged[key]
            cur["ambiguous"] = cur.get("ambiguous", False) or bool(r.get("ambiguous"))
            if r.get("weight") is not None:
                if cur.get("weight") is None:
                    cur["weight"] = r["weight"]
                elif abs(float(cur["weight"]) - float(r["weight"])) > 1e-6 and "weight conflict" not in cur.get("note", ""):
                    cur["note"] = (cur.get("note", "") + "; weight conflict, kept first").strip("; ")
                    cur["ambiguous"] = True
            if r.get("group") and r["group"] not in cur.get("group", ""):
                cur["group"] = (cur.get("group", "") + "/" + r["group"]).strip("/")
            continue
        w = r.get("weight")
        merged[key] = {
            "name": name,
            "weight": round(float(w), 3) if w is not None else 1.0,
            "weight_explicit": w is not None,
            "ends_with_digit": bool(re.search(r"\d$", name)),
            "group": r.get("group", "") or "",
            "order": order,
            "raw": r.get("raw", ""),
            "source": r.get("source", source),
            "ambiguous": bool(r.get("ambiguous", False)),
            "note": r.get("note", "") or "",
        }
    artists = list(merged.values())
    groups = []
    for a in artists:
        for g in [x.strip() for x in str(a["group"]).split("/") if x.strip()]:
            if g not in groups:
                groups.append(g)
    return {
        "source": source,
        "count": len(artists),
        "weighted_count": sum(1 for a in artists if a.get("weight_explicit")),
        "groups": groups,
        "ambiguous_count": sum(1 for a in artists if a.get("ambiguous")),
        "artists": artists,
    }


def normalize_combined(doc: dict, source: str) -> dict:
    entries = doc["entries"]
    sections = doc["sections"]
    source_path = doc.get("source") or str(Path(source).resolve())
    merged: dict[str, dict] = {}
    order = 0
    for entry in entries:
        for artist in entry["artists"]:
            if not artist.get("valid", True):
                continue
            order += 1
            key = artist["name"].casefold()
            if key in merged:
                continue
            merged[key] = {
                "name": artist["name"],
                "weight": artist["weight"],
                "weight_explicit": bool(artist["weight_explicit"]),
                "ends_with_digit": bool(re.search(r"\d$", artist["name"])),
                "group": entry["section"] or "",
                "order": order,
                "raw": artist["raw"],
                "source": source_path,
                "ambiguous": False,
                "note": "",
            }
    artists = list(merged.values())
    data = {
        "source": source_path,
        "count": len(artists),
        "weighted_count": sum(1 for artist in artists if artist["weight_explicit"]),
        "ambiguous_count": sum(1 for artist in artists if artist["ambiguous"]),
        "artists": artists,
    }
    issues = list(doc.get("issues", []))
    for entry in entries:
        for msg in entry["issues"]:
            issues.append(f"{entry['id']}: {msg}")
    data.update({
        "version": INDEX_VERSION,
        "source": source_path,
        "source_size": doc["source_size"],
        "source_mtime_ns": doc["source_mtime_ns"],
        "entry_count": len(entries),
        "groups": [section["name"] for section in sections],
        "sections": sections,
        "entries": entries,
        "issues": issues,
    })
    return data


def entry_nai5(entry: dict) -> str:
    """Build the NAI5 artist string; blank if any @token in the entry is invalid."""
    artists = entry.get("artists") or []
    if not artists or entry.get("blocked") or nai5_blocked(entry):
        return ""
    tokens = []
    for artist in artists:
        raw = str(artist.get("raw") or "")
        name = str(artist.get("name") or "")
        parsed_name, _, explicit, problems = read_artist_token(raw)
        if problems or not artist.get("valid", True) or not raw or parsed_name != name:
            return ""
        if artist.get("weight_explicit"):
            if not explicit or not raw.startswith("[@") or not raw.endswith("]"):
                return ""
            _, weight_text = raw[2:-1].rsplit("::", 1)
            weight_text = weight_text.strip()
            if not WEIGHT_RE.fullmatch(weight_text):
                return ""
            weight = float(weight_text)
            if not math.isfinite(weight) or weight <= 0:
                return ""
            if name[-1:].isdigit():
                tokens.append(f"{weight_text}::artist:{name}, ::")
            else:
                tokens.append(f"{weight_text}::artist:{name}::")
        else:
            if explicit:
                return ""
            tokens.append(f"artist:{name}")
    return ", ".join(tokens)


NON_ARTIST_ISSUES = (
    "image count:", "missing images", "image relationship", "image target",
    "section ", "duplicate id", "entry appears before any section heading",
)


def nai5_blocked(entry: dict) -> bool:
    """Missing artists, syntax damage, or unverifiable notes can truncate an artist string."""
    return any(not msg.startswith(NON_ARTIST_ISSUES) for msg in entry.get("issues", []))


def select_entries(index: dict, ids: list[str] | None, sample: int | None, section: str | None) -> tuple[list[dict], int]:
    entries = index.get("entries") or []
    filtered = entries
    if section:
        needle = section.casefold()
        filtered = [entry for entry in entries if needle in str(entry.get("section") or "").casefold()]
    if ids is not None:
        all_by_id: dict[str, list[dict]] = {}
        pool_by_id: dict[str, list[dict]] = {}
        for entry in entries:
            all_by_id.setdefault(entry["id"], []).append(entry)
        for entry in filtered:
            pool_by_id.setdefault(entry["id"], []).append(entry)
        picked = []
        seen = set()
        for eid in ids:
            if eid in seen:
                continue
            seen.add(eid)
            if eid not in all_by_id:
                raise ValueError(f"unknown id: {eid}")
            if len(all_by_id[eid]) != 1:
                raise ValueError(f"ambiguous id: {eid}")
            if eid not in pool_by_id:
                raise ValueError(f"id {eid} is outside section filter {section!r}")
            picked.append(pool_by_id[eid][0])
        matched = len(filtered)
    else:
        n = int(sample or 0)
        if n < 1:
            raise ValueError("--sample must be a positive integer")
        matched = len(filtered)
        picked = random.sample(filtered, min(n, matched))
    candidates = []
    for entry in picked:
        candidate = dict(entry)
        candidate["nai5"] = entry_nai5(entry)
        candidates.append(candidate)
    return candidates, matched


def safe_stem(value: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z._-]+", "_", str(value)).strip("._-")
    return (cleaned or "entry")[:60]


def image_ext(zip_path: str) -> str:
    suffix = Path(zip_path).suffix.lower()
    return suffix if suffix in IMAGE_EXTENSIONS else ".img"


def image_target(out: Path, stem: str, ext: str, data: bytes) -> tuple[Path, bool]:
    n = 1
    while True:
        name = f"{stem}{ext}" if n == 1 else f"{stem}-{n}{ext}"
        target = out / name
        if os.path.lexists(target):
            if not target.is_symlink() and target.is_file() and target.read_bytes() == data:
                return target, False
            n += 1
            continue
        try:
            with open(target, "xb") as fh:
                fh.write(data)
        except FileExistsError:
            n += 1
            continue
        return target, True


def export_images(index: dict, candidates: list[dict], outdir: str) -> list[dict]:
    source = Path(str(index.get("source") or ""))
    if not source.is_file():
        raise FileNotFoundError(f"image source not found: {source}")
    out = Path(outdir)
    out.mkdir(parents=True, exist_ok=True)
    manifest: list[dict] = []
    with zipfile.ZipFile(source) as z:
        names = set(z.namelist())
        for entry in candidates:
            for ordinal, zp in enumerate(entry.get("images") or [], 1):
                if zp not in names:
                    manifest.append({
                        "id": entry["id"], "source": zp, "output": None, "bytes": 0,
                        "written": False, "error": "not in source package",
                    })
                    continue
                data = z.read(zp)
                target, wrote = image_target(out, f"{safe_stem(entry['id'])}-{ordinal:02d}", image_ext(zp), data)
                manifest.append({
                    "id": entry["id"], "source": zp, "output": str(target),
                    "bytes": len(data), "written": wrote,
                })
    return manifest


def report_selection(result: dict) -> str:
    section = f" | section~{result['section']!r}" if result.get("section") else ""
    lines = [f"selected {result['count']}/{result['matched']} of {result['total']}{section}"]
    candidates = result.get("candidates", [])
    for c in candidates[:20]:
        flag = f" | issues={len(c['issues'])}" if c.get("issues") else ""
        lines.append(f"  {c['id']} {c['title']} | artists={len(c['artists'])} images={len(c['images'])}{flag}")
        lines.append(f"    nai5: {c['nai5'] or '(empty)'}")
    if len(candidates) > 20:
        lines.append(f"  ... {len(candidates) - 20} more")
    extracted = result.get("extracted_images")
    if extracted is not None:
        lines.append(f"images: {sum(1 for item in extracted if item.get('written'))} written, {len(extracted)} selected")
    return "\n".join(lines)


def report_combined(data: dict) -> str:
    entries = data.get("entries", [])
    image_count = sum(len(entry.get("images", [])) for entry in entries)
    token_count = sum(len(entry.get("artists", [])) for entry in entries)
    lines = [
        f"file: {data['source']}",
        f"groups: {len(entries)} entries | {image_count} images | {len(data.get('sections', []))} sections | "
        f"{token_count} artist tokens | {data['count']} unique artists | issues: {len(data.get('issues', []))}",
    ]
    for section in data.get("sections", []):
        lines.append(f"  {section['name']}: {section['count']}/{section['declared']}")
    issues = data.get("issues", [])
    if issues:
        lines.append("issues (first 5):")
        for msg in issues[:5]:
            lines.append("  " + msg[:180])
        if len(issues) > 5:
            lines.append(f"  ... {len(issues) - 5} more")
    return "\n".join(lines)


def _same_path(a, b) -> bool:
    try:
        return os.path.normcase(str(Path(a).resolve())) == os.path.normcase(str(Path(b).resolve()))
    except OSError:
        return False


def _write_index(path: Path, data: dict) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp-{os.getpid()}")
    try:
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, path)
    finally:
        if tmp.exists():
            try:
                tmp.unlink()
            except OSError:
                pass


def load_index(path: Path) -> tuple[dict | None, str]:
    p = Path(path)
    if not p.is_file():
        return None, "missing"
    try:
        data = json.loads(p.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as exc:
        return None, f"unreadable: {exc}"
    if not isinstance(data, dict) or data.get("version") != INDEX_VERSION:
        return None, "version mismatch"
    if not isinstance(data.get("entries"), list):
        return None, "entries missing"
    for key in ("source", "source_size", "source_mtime_ns"):
        if key not in data:
            return None, f"missing {key}"
    return data, ""


def index_fresh(data: dict, source: Path) -> tuple[bool, str]:
    if not _same_path(data.get("source", ""), source):
        return False, "source path changed"
    try:
        st = Path(str(data.get("source"))).stat()
    except OSError:
        return False, "source missing"
    if data.get("source_size") != st.st_size or data.get("source_mtime_ns") != st.st_mtime_ns:
        return False, "source changed"
    return True, ""


def _emit(text: str, out: str | None) -> None:
    if out:
        Path(out).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)


def report(data: dict) -> str:
    arts = data["artists"]
    lines = [
        f"file: {data['source']}",
        f"count: {data['count']} | explicit weights: {data['weighted_count']} | groups: {data['groups'] or '-'} | ambiguous: {data['ambiguous_count']}",
        "sample:",
    ]
    for a in arts[:8]:
        w = a["weight"] if a.get("weight_explicit") else None
        flag = "  [AMBIG]" if a.get("ambiguous") else ""
        if a.get("ends_with_digit"):
            flag += "  [END-DIGIT: add comma before closing :: if weighted]"
        lines.append(f"  {a['order']:>3}. {a['name']} | weight={w if w is not None else '1.0(default)'} | group={a['group'] or '-'}{flag}")
    if len(arts) > 8:
        lines.append(f"  ... {len(arts) - 8} more")
    amb = [a for a in arts if a.get("ambiguous")]
    if amb:
        lines.append("ambiguous records:")
        for a in amb[:12]:
            lines.append(f"  {a['name']}: {a.get('note') or 'needs review'}")
    if not arts:
        lines.append("WARNING: no artists found. Check the format or provide txt/csv; do not invent artists.")
    return "\n".join(lines)


def style_notes(index_path, notes_path, record, query, fields):
    index, reason = load_index(index_path)
    if index is None:
        raise ValueError(f'invalid index: {reason}')
    library = {k: index[k] for k in ('source', 'source_size', 'source_mtime_ns', 'version')}
    notes = {'library': library, 'cards': {}}
    if notes_path.exists():
        notes = json.loads(notes_path.read_text(encoding='utf-8-sig'))
        if not isinstance(notes, dict) or notes.get('library') != library or not isinstance(notes.get('cards'), dict):
            raise ValueError('notes do not match this library; use a separate notes file')
    cards = notes['cards']
    entries = {e['id']: e for e in index['entries']}
    if record is not None:
        if record not in entries or not entry_nai5(entries[record]):
            raise ValueError('unknown or unusable group')
        card = cards.setdefault(record, {})
        card.update(fields)
        if not fields or not (card.get('evidence') or card.get('feedback')):
            raise ValueError('supply an observation source or actual feedback')
        _write_index(notes_path, notes)
        return card
    if fields:
        raise ValueError('note fields require --record')
    results = []
    for gid, card in cards.items():
        row = {'id': gid, 'section': entries[gid]['section'], **card}
        if query.casefold() in ' '.join(row.values()).casefold():
            results.append(row)
    return results


def main(argv=None) -> int:
    p = argparse.ArgumentParser(description="Extract/normalize an arbitrary artist set (docx/xlsx/txt/md/csv/json).")
    p.add_argument("file", help="input file, or - for stdin text")
    p.add_argument("--json", action="store_true", help="emit canonical JSON")
    p.add_argument("--report", action="store_true", help="emit human report (default)")
    p.add_argument("--out", help="write output to file")
    p.add_argument("--index", metavar="PATH", help="local JSON cache for a numbered-group DOCX")
    p.add_argument("--ids", help="comma-separated group ids to return, e.g. 0001,0002")
    p.add_argument("--sample", type=int, metavar="N", help="randomly sample N groups")
    p.add_argument("--section", help="filter groups by section name substring")
    p.add_argument("--images", metavar="DIR", help="export selected groups' embedded images to DIR")
    p.add_argument('--notes', type=Path, help='private style cards for an existing index (pass index as file)')
    action = p.add_mutually_exclusive_group()
    action.add_argument('--record', metavar='ID', help='update selected fields on one card')
    action.add_argument('--find', metavar='TEXT', help='search cards by substring')
    keys = ('evidence', 'traits', 'fit', 'risk', 'feedback')
    for key in keys:
        p.add_argument('--' + key, help='style card: ' + key)
    args = p.parse_args(argv)
    try:
        fields = {key: getattr(args, key) for key in keys if getattr(args, key) is not None}
        if args.notes or args.record is not None or args.find is not None or fields:
            if not args.notes or (args.record is None and args.find is None):
                raise ValueError('use --notes with --record or --find')
            if args.index or args.out or args.images or args.ids or args.section or args.sample is not None:
                raise ValueError('notes use an existing index, not extraction options')
            result = style_notes(Path(args.file), args.notes, args.record, args.find, fields)
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0
        if args.ids and args.sample is not None:
            raise ValueError("use either --ids or --sample, not both")
        selecting = bool(args.ids) or args.sample is not None
        if args.section and not selecting:
            raise ValueError("--section requires --ids or --sample")
        if args.images and not selecting:
            raise ValueError("--images requires --ids or --sample")
        ids = None
        if args.ids:
            ids = [x.strip() for x in args.ids.split(",") if x.strip()]
            if not ids:
                raise ValueError("--ids is empty")
        if args.sample is not None and args.sample < 1:
            raise ValueError("--sample must be a positive integer")
        if args.file == "-":
            if args.index or selecting:
                raise ValueError("stdin input cannot be used with --index/--ids/--sample/--images")
            text = sys.stdin.read()
            source = "<stdin>"
            recs = []
            for line in text.splitlines():
                for n, w, raw in parse_text_line(line):
                    recs.append({"name": n, "weight": w, "group": "", "raw": raw,
                                 "source": source, "ambiguous": False, "note": ""})
            data = normalize(recs, source)
            text = json.dumps(data, ensure_ascii=False, indent=2) if args.json else report(data)
            _emit(text, args.out)
            return 0
        path = Path(args.file)
        if not path.exists():
            raise FileNotFoundError(path)
        index_path = Path(args.index) if args.index else None
        if index_path is not None and _same_path(index_path, path):
            raise ValueError("--index must not point at the source file")
        out_path = Path(args.out) if args.out else None
        if out_path is not None:
            if _same_path(out_path, path):
                raise ValueError("--out must not point at the source file")
            if index_path is not None and _same_path(out_path, index_path):
                raise ValueError("--out must not point at the index file")
        data = None
        built = False
        if index_path is not None and index_path.is_file():
            cached, _ = load_index(index_path)
            if cached is not None:
                fresh, _ = index_fresh(cached, path)
                if fresh:
                    data = cached
        if data is None:
            raw = extract_any(path)
            if isinstance(raw, dict) and raw.get("kind") == "docx-groups":
                data = normalize(raw, str(path))
                built = True
            else:
                if index_path is not None:
                    raise ValueError("--index requires a numbered-group DOCX")
                if selecting:
                    raise ValueError("--ids/--sample require a numbered-group DOCX")
                data = normalize(raw, str(path))
        if selecting:
            candidates, matched = select_entries(data, ids, args.sample, args.section)
            result = {
                "source": data.get("source"),
                "index": str(index_path) if index_path is not None else None,
                "version": data.get("version"),
                "section": args.section,
                "total": data.get("entry_count", len(data.get("entries", []))),
                "matched": matched,
                "count": len(candidates),
                "candidates": candidates,
            }
            if args.images:
                result["extracted_images"] = export_images(data, candidates, args.images)
            if index_path is not None and built:
                _write_index(index_path, data)
            text = report_selection(result) if (args.report and not args.json) else json.dumps(result, ensure_ascii=False, indent=2)
        else:
            if index_path is not None and built:
                _write_index(index_path, data)
            if args.json:
                text = json.dumps(data, ensure_ascii=False, indent=2)
            elif "entries" in data:
                text = report_combined(data)
            else:
                text = report(data)
        _emit(text, args.out)
        return 0
    except Exception as e:
        print(f"ERROR: {type(e).__name__}: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
