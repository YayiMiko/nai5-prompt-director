#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Draw random popular characters from LIVE online pools (no local pool/cache).

Sources:
  - Danbooru character tags (category=4) ordered by post_count; series inferred
    from a sample post's copyright tag.
  - AniList character ranking (FAVOURITES_DESC); series from media title.

Sampling: weighted sample without replacement: female 99%, male 1% by default
(--male-weight); other/unknown never drawn. Same series is allowed.
No seed, no pool version, no saved pool, no compliance filters.
Could not reach a source -> use the other; both fail -> error, never fall back
to a local/memory pool.

Usage:
  python tools/draw_characters.py
  python tools/draw_characters.py --count 5 --json
  python tools/draw_characters.py --top-danbooru 200 --top-anilist 200
"""
from __future__ import annotations

import argparse
import concurrent.futures
import json
import re
import secrets
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter

UA = "NAI5-Prompt-Director/1.0 (character pool draw; Python urllib)"
DANBOORU = "https://danbooru.donmai.us"
ANILIST = "https://graphql.anilist.co"


def norm_gender(value) -> str:
    s = str(value or "").strip().lower()
    if s.startswith("female") or s == "f":
        return "female"
    if s.startswith("male") or s == "m":
        return "male"
    if s:
        return "other"
    return "unknown"


def fetch_json(url: str, payload: dict | None = None, timeout: float = 30.0, retries: int = 2):
    headers = {"User-Agent": UA, "Accept": "application/json"}
    data = None
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"
    last = None
    for attempt in range(retries + 1):
        try:
            req = urllib.request.Request(url, data=data, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return json.loads(r.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            try:
                body = e.read().decode("utf-8", "replace")[:600]
            except Exception:
                body = ""
            last = RuntimeError(f"HTTP {e.code}: {body}")
            if attempt < retries:
                time.sleep(1.0 + attempt)
        except Exception as e:  # noqa: BLE001
            last = e
            if attempt < retries:
                time.sleep(1.0 + attempt)
    raise RuntimeError(f"request failed: {url}: {last}")


def danbooru_top(limit: int) -> list[dict]:
    """Top character tags; resolve series from a sample post's copyright tag."""
    qs = urllib.parse.urlencode({
        "search[category]": "4",
        "search[order]": "count",
        "limit": str(limit),
    })
    tags = fetch_json(f"{DANBOORU}/tags.json?{qs}")
    if not isinstance(tags, list):
        raise RuntimeError("Danbooru: unexpected response")
    candidates = []
    for t in tags:
        raw = str(t.get("name") or "")
        if not raw or "(cosplay)" in raw:
            continue
        candidates.append((raw, int(t.get("post_count") or 0)))
    # Resolve series with a few parallel requests (public API, polite concurrency).
    def series_for(raw: str) -> tuple[str, str, str]:
        q = urllib.parse.urlencode({"tags": raw, "limit": "8",
                                    "only": "tag_string_copyright,tag_string_general"})
        try:
            posts = fetch_json(f"{DANBOORU}/posts.json?{q}", timeout=25.0, retries=1)
            cnt = Counter()
            gvotes = Counter()
            for p in posts or []:
                for c in str(p.get("tag_string_copyright") or "").split():
                    if c:
                        cnt[c] += 1
                gs = set(str(p.get("tag_string_general") or "").split())
                if "1girl" in gs:
                    gvotes["female"] += 1
                if "1boy" in gs:
                    gvotes["male"] += 1
                if "1other" in gs:
                    gvotes["other"] += 1
            if not cnt:
                return raw, "", "unknown"
            gender = gvotes.most_common(1)[0][0] if gvotes else "unknown"
            return raw, cnt.most_common(1)[0][0], gender
        except Exception:
            return raw, "", "unknown"

    out = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
        for raw, series_tag, gender in ex.map(series_for, [c[0] for c in candidates]):
            if not series_tag:
                continue
            name = raw.replace("_", " ")
            series = series_tag.replace("_", " ")
            if "(" in name:  # e.g. "furina (genshin impact)" already has series
                name = name.split("(")[0].strip()
            out.append({
                "name": name.lower(),
                "series": series.lower(),
                "gender": gender,
                "sources": {"danbooru_tag": raw, "danbooru_posts": next((n for r, n in candidates if r == raw), 0)},
            })
    return out


def anilist_top(limit: int) -> list[dict]:
    """Top characters by favourites; series from their first media."""
    query = """
    query ($page: Int) {
      Page(page: $page, perPage: 50) {
        characters(sort: FAVOURITES_DESC) {
          name { full }
          favourites
          gender
          media(perPage: 1, sort: POPULARITY_DESC) {
            nodes { title { romaji english } }
          }
        }
      }
    }
    """
    out = []
    page = 1
    while len(out) < limit:
        data = fetch_json(ANILIST, {"query": query, "variables": {"page": page}})
        page_data = (((data or {}).get("data") or {}).get("Page") or {})
        nodes = page_data.get("characters") or []
        if not nodes:
            break
        for n in nodes:
            name = str((n.get("name") or {}).get("full") or "").strip()
            media = (((n.get("media") or {}).get("nodes") or [{}])[0]) or {}
            title = media.get("title") or {}
            series = str(title.get("romaji") or title.get("english") or "").strip()
            series = re.sub(r"\s*\(\d{4}\)\s*$", "", series)
            if not name or not series:
                continue
            out.append({
                "name": name.lower(),
                "series": series.lower(),
                "gender": norm_gender(n.get("gender")),
                "sources": {"anilist_favourites": int(n.get("favourites") or 0)},
            })
            if len(out) >= limit:
                break
        page += 1
        if page > 10:
            break
    return out


def merge_pools(*pools: list[dict]) -> list[dict]:
    merged: dict[tuple[str, str], dict] = {}
    for pool in pools:
        for c in pool:
            key = (c["name"].strip().casefold(), c["series"].strip().casefold())
            if not key[0] or not key[1]:
                continue
            if key in merged:
                merged[key]["sources"].update(c.get("sources", {}))
                if merged[key].get("gender") != c.get("gender"):
                    merged[key]["gender"] = "unknown"
            else:
                merged[key] = {"name": c["name"].strip(), "series": c["series"].strip(),
                               "gender": c.get("gender", "unknown"),
                               "sources": dict(c.get("sources", {}))}
    return list(merged.values())


def draw(pool: list[dict], count: int, male_weight: float = 0.01) -> list[dict]:
    rng = secrets.SystemRandom()
    eligible = [c for c in pool if c.get("gender") in ("female", "male")]
    if len(eligible) < count:
        raise RuntimeError(f"only {len(eligible)} gendered characters in pool; need {count}")
    weights = {"female": 1.0 - male_weight, "male": male_weight}
    chosen = []
    for _ in range(count):
        total = sum(weights[c["gender"]] for c in eligible)
        r = rng.random() * total
        acc = 0.0
        pick_i = len(eligible) - 1
        for i, c in enumerate(eligible):
            acc += weights[c["gender"]]
            if r <= acc:
                pick_i = i
                break
        chosen.append(eligible.pop(pick_i))
    return chosen


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Draw random popular characters from live online pools.")
    ap.add_argument("--count", type=int, default=5)
    ap.add_argument("--top-danbooru", type=int, default=200)
    ap.add_argument("--top-anilist", type=int, default=200)
    ap.add_argument("--male-weight", type=float, default=0.01,
                    help="probability weight for male characters (default 0.01; female gets 1 - this)")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args(argv)
    if args.count < 1:
        print("count must be >= 1", file=sys.stderr)
        return 2
    if not (0.0 <= args.male_weight <= 1.0):
        print("--male-weight must be between 0 and 1", file=sys.stderr)
        return 2

    errors = []
    pools = []
    labels = []
    try:
        pools.append(danbooru_top(args.top_danbooru))
        labels.append("Danbooru")
        print(f"[pool] Danbooru: {len(pools[-1])} characters", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        errors.append(f"Danbooru: {e}")
        print(f"[pool] Danbooru failed: {e}", file=sys.stderr)
    try:
        pools.append(anilist_top(args.top_anilist))
        labels.append("AniList")
        print(f"[pool] AniList: {len(pools[-1])} characters", file=sys.stderr)
    except Exception as e:  # noqa: BLE001
        errors.append(f"AniList: {e}")
        print(f"[pool] AniList failed: {e}", file=sys.stderr)
    if not pools:
        print("ERROR: both online sources failed; no local pool fallback. " + " | ".join(errors), file=sys.stderr)
        return 1
    pool = merge_pools(*pools)
    try:
        picked = draw(pool, args.count, args.male_weight)
    except Exception as e:  # noqa: BLE001
        print(f"ERROR: {e}", file=sys.stderr)
        return 1

    gender_counts = Counter(c.get("gender", "unknown") for c in pool)
    result = {
        "sources": labels,
        "pool_size": len(pool),
        "pool_gender": dict(gender_counts),
        "characters": picked,
    }
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        print(f"online pool: {len(pool)} characters from {'+'.join(labels)}; female={gender_counts.get('female', 0)} male={gender_counts.get('male', 0)} other/unknown={gender_counts.get('other', 0) + gender_counts.get('unknown', 0)}")
        print(f"drew {len(picked)} characters / {len({p['series'] for p in picked})} series; male_weight={args.male_weight}")
        for i, c in enumerate(picked, 1):
            src = ", ".join(f"{k}={v}" for k, v in c["sources"].items())
            print(f"{i}. {c['name']} — {c['series']} ({src})")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
