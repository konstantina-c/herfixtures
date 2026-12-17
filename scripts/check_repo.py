#!/usr/bin/env python3
"""Pre-merge consistency check (runs on every PR via .github/workflows/pr-checks.yml).

Catches mistakes that YAML validation and a local test run don't:
  1. every path/glob in refresh.yml's `git add` matches at least one tracked file
     (Nov 15, 2026: a missing space glued two names together and the bot's commit
      failed, which silently stops every feed update)
  2. every feed in feeds/manifest.json and every league in feeds/espn_leagues.json
     (competition + team files) is covered by that `git add` line
  3. every Python file compiles
  4. the JSON config files parse (and Frauen-BL corrections are complete)
  5. calendar addresses never change: no .ics path that exists on main disappears or
     moves, and the vercel.json rewrites that serve a .ics (the FIBA feed) stay as they are
  6. the site loads no images from other domains (decided Dec 15, 2026): pages, scripts,
     styles and the data files the pages read only use our own files; every crest they
     name exists and is listed, with its source, in feeds/crests.json; images live only in
     the places named in IMAGE_PLACES
Exit 1 with a list of problems, so scripts/merge_pr.sh refuses the merge.
"""

from __future__ import annotations

import fnmatch
import json
import os
import py_compile
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
problems: list[str] = []

tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
tracked += [str(p.relative_to(ROOT)) for p in ROOT.glob("*.ics")]  # new, not-yet-committed feeds count too

# 4. JSON configs
configs = {}
for name in ("feeds/manifest.json", "feeds/espn_leagues.json", "feeds/frauen_bl_overrides.json", "feeds/strip.json",
             "feeds/crests.json"):
    try:
        configs[name] = json.loads((ROOT / name).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        problems.append(f"{name} does not parse: {e}")

# 4b. Frauen-BL corrections: every entry complete, kick-off a real date-time
from datetime import datetime  # noqa: E402
for i, o in enumerate(configs.get("feeds/frauen_bl_overrides.json", {}).get("overrides", [])):
    missing = [k for k in ("match_id", "game", "kickoff_local", "openligadb_last_update", "source") if not o.get(k)]
    if missing:
        problems.append(f"frauen_bl_overrides.json entry {i}: missing {', '.join(missing)}")
        continue
    try:
        datetime.fromisoformat(o["kickoff_local"])
    except ValueError:
        problems.append(f"frauen_bl_overrides.json entry {i}: kickoff_local '{o['kickoff_local']}' is not YYYY-MM-DDTHH:MM")

# 1. git add paths in refresh.yml
wf = (ROOT / ".github/workflows/refresh.yml").read_text(encoding="utf-8")
m = re.search(r"^\s*git add (.+)$", wf, re.M)
patterns = m.group(1).split() if m else []
if not patterns:
    problems.append("refresh.yml: no `git add` line found")
for pat in patterns:
    if not any(fnmatch.fnmatch(f, pat) for f in tracked):
        problems.append(f"refresh.yml git add: '{pat}' matches no file (typo or two names glued together?)")

def covered(path: str) -> bool:
    return any(fnmatch.fnmatch(path, pat) for pat in patterns)

# 2. every feed is committed by the bot
for f in configs.get("feeds/manifest.json", {}).get("feeds", []):
    if f.get("source") == "auto" and not covered(f["ics"]):
        problems.append(f"manifest feed '{f['id']}': {f['ics']} is not in refresh.yml git add (bot would never publish it)")
for lid, lg in configs.get("feeds/espn_leagues.json", {}).get("leagues", {}).items():
    if not covered(lg["output"]):
        problems.append(f"ESPN league '{lid}': {lg['output']} is not in refresh.yml git add")
    for _, slug in lg.get("teams", {}).values():
        team_file = f"{lg['team_prefix']}{slug}.ics"
        if not covered(team_file):
            problems.append(f"ESPN league '{lid}': team file {team_file} is not in refresh.yml git add")
            break
    if not any(f["ics"] == lg["output"] for f in configs.get("feeds/manifest.json", {}).get("feeds", [])):
        problems.append(f"ESPN league '{lid}' is missing from feeds/manifest.json (no health check, no badge)")

# 3. Python compiles
for py in sorted(ROOT.glob("*.py")) + sorted((ROOT / "scripts").glob("*.py")):
    try:
        py_compile.compile(str(py), doraise=True)
    except py_compile.PyCompileError as e:
        problems.append(f"{py.relative_to(ROOT)} does not compile: {e.msg.strip().splitlines()[-1]}")

# 5. Calendar addresses never change (CLAUDE.md). No .ics path that exists on main may
#    disappear or move, and every vercel.json rewrite serving a .ics stays exactly as it is.
#    The one written exception (Konstantina, Nov 29 2026): the 13 ICC T20 2026 farewell files.
#    ICC step 2 (~early March 2027) deletes the 13 files and KEEPS this list (this check
#    compares against main, where the files still exist). A follow-up PR removes the list
#    once the files are gone from main.
ICC_FAREWELL = {"icc_womens_t20.ics"} | {f"icc_womens_t20_{t}.ics" for t in (
    "australia", "bangladesh", "england", "india", "ireland", "netherlands", "new_zealand",
    "pakistan", "scotland", "south_africa", "sri_lanka", "west_indies")}


def git(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True)


def ics_rewrites(vercel_text: str) -> dict[str, str]:
    try:
        rewrites = json.loads(vercel_text or "{}").get("rewrites", [])
    except ValueError:
        return {}
    return {r.get("source", ""): r.get("destination", "") for r in rewrites if r.get("source", "").endswith(".ics")}


main_ref = f"origin/{os.environ.get('GITHUB_BASE_REF') or 'main'}"
mb = git("merge-base", "HEAD", main_ref)  # local: where this branch left main
base = mb.stdout.strip() if mb.returncode == 0 else main_ref  # CI (shallow): HEAD is the merge commit
protected: list[str] = []
if git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode != 0:
    problems.append(f"calendar addresses: can't find {main_ref} to compare against "
                    "(run: git fetch origin main); refusing to pass without it")
else:
    protected = [f for f in git("ls-tree", "-r", "--name-only", base).stdout.splitlines() if f.endswith(".ics")]
    for f in protected:
        if f not in ICC_FAREWELL and not (ROOT / f).is_file():
            problems.append(f"calendar address removed or renamed: {f} "
                            "(every subscriber would silently stop getting updates; see CLAUDE.md)")
    try:
        current_rw = ics_rewrites((ROOT / "vercel.json").read_text(encoding="utf-8"))
    except OSError:
        current_rw = {}
    for src, dest in ics_rewrites(git("show", f"{base}:vercel.json").stdout).items():
        if current_rw.get(src) != dest:
            problems.append(f"vercel.json rewrite {src} -> {dest} changed or removed (it serves a subscribed calendar)")
        elif not (ROOT / dest.lstrip("/")).is_file():
            problems.append(f"vercel.json rewrite {src} points to {dest}, which no longer exists")

# 6. No images from other domains. feeds/strip/*.json is left out on purpose: pages never
#    read it, and it keeps each source's own address, which crests.py swaps for our file.
#    Images live only here. A new place needs a line in this list.
IMAGE_PLACES = (
    "assets/crests/football/", "assets/crests/basketball/", "assets/flags/", "assets/fonts/", "assets/map/",
    "Favicon.svg", "og-image.png",  # exceptions: browsers and social sites expect these in the main folder
)
IMAGE_TYPES = (".png", ".svg", ".webp", ".jpg", ".jpeg", ".gif", ".avif", ".ico")
OUR_HOSTS = {"herfixtures.com", "www.herfixtures.com"}
IMAGE_HOSTS = ("espncdn.com", "api-sports.io", "flagcdn.com", "imgur.com", "wikimedia.org")
OUTSIDE = r"""(?:https?:)?//([\w.-]+\.[a-z]{2,})(?::\d+)?"""
OUTSIDE_IMAGE = [re.compile(x, re.I) for x in (
    OUTSIDE + r"""/[^\s"'`<>()]*\.(?:png|jpe?g|svg|webp|gif|avif|ico)\b""",           # any image address
    r"""<(?:img|source|image|input)\b[^>]*?\b(?:src|srcset|href)\s*=\s*["']?\s*""" + OUTSIDE,  # <img src=…>
    r"""url\(\s*["']?""" + OUTSIDE,                                                 # CSS url(…)
    r"""["']?\b(?:logo|crest|flag|image|icon)["']?\s*:\s*["'`]""" + OUTSIDE,         # logo: "…" in data or scripts
)]
pages = [f for f in tracked if f.endswith((".html", ".css")) or (f.startswith("assets/") and f.endswith((".js", ".svg")))]
pages += [str(p.relative_to(ROOT)) for p in (ROOT / "assets").rglob("*.svg")]
data = ["scores.json", "feeds/strip.json"] + [str(p.relative_to(ROOT)) for p in (ROOT / "feeds/teams").glob("*.json")]
crest_files = configs.get("feeds/crests.json", {}).get("files", {})
named: set[str] = set()
for f in sorted(set(pages + data)):
    if not (ROOT / f).is_file():
        continue
    text = (ROOT / f).read_text(encoding="utf-8")
    hosts = {m.group(1).lower() for rx in OUTSIDE_IMAGE for m in rx.finditer(text)} - OUR_HOSTS
    hosts |= {h for h in IMAGE_HOSTS if h in text}
    for h in sorted(hosts):
        problems.append(f"{f}: loads an image from {h}; save it in assets/ instead (the site loads no images from other domains)")
    named |= set(re.findall(r"/assets/(?:crests|flags)/[\w./-]+\.(?:png|svg|webp)", text))
on_disk = {"/" + str(p.relative_to(ROOT)) for d in ("assets/crests", "assets/flags") for p in (ROOT / d).rglob("*.*") if p.name not in (".DS_Store", "SOURCES.md")}
every_file = subprocess.run(["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard"], cwd=ROOT,
                            capture_output=True, text=True, check=True).stdout.split("\0")  # new files count too
for f in sorted(set(every_file)):
    folder = f.rpartition("/")[0] + "/"
    if f.lower().endswith(IMAGE_TYPES) and (ROOT / f).is_file() and f not in IMAGE_PLACES and folder not in IMAGE_PLACES:
        problems.append(f"{f}: images live only in the places listed in IMAGE_PLACES (scripts/check_repo.py)")
for f in sorted(named - on_disk):
    problems.append(f"{f} is used on the site but the file doesn't exist")
for f in sorted(set(crest_files) - on_disk):
    problems.append(f"feeds/crests.json lists {f}, which doesn't exist")
for f in sorted(on_disk - set(crest_files)):
    problems.append(f"{f} is not listed in feeds/crests.json (every crest needs its source)")
for f, c in crest_files.items():
    if not all(c.get(k) for k in ("name", "from", "source", "saved")) or "addresses" not in c:
        problems.append(f"feeds/crests.json entry {f} is incomplete (name, from, source, saved, addresses)")

if problems:
    print("Repo check FAILED:")
    for p in problems:
        print("  ✗", p)
    sys.exit(1)
print(f"Repo check passed: {len(patterns)} git add paths, configs, Python files OK, "
      f"{len(set(protected) - ICC_FAREWELL)} calendar addresses protected "
      f"(+{len(set(protected) & ICC_FAREWELL)} ICC farewell exception), "
      f"no outside images, {len(crest_files)} crests and flags listed")
