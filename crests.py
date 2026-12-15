"""Self-hosted crests and flags: outside address -> our own file.

Every image on the site comes from our own site (decided by Konstantina, 15 Dec 2026).
feeds/crests.json lists each file, where it came from, and the outside addresses our data
sources use for that team. A team without a file gets "" (the page shows its initial in the
Scores Strip, an emoji tile in the pickers), never an outside address.
"""
import json
from pathlib import Path

CRESTS = Path(__file__).resolve().parent / "feeds" / "crests.json"
_files = json.loads(CRESTS.read_text(encoding="utf-8"))["files"]
_by_address = {a: path for path, f in _files.items() for a in f["addresses"]}
_warned = set()


def local(logo: str, team: str = "") -> str:
    """Our file for this crest, or "" when we don't have one."""
    if not logo:
        return ""
    if logo in _files:
        return logo
    path = _by_address.get(logo, "")
    if not path and logo not in _warned:
        _warned.add(logo)
        print(f"::warning::no self-hosted crest for {team or 'a team'} ({logo}): "
              "add the file to assets/crests/ and feeds/crests.json")
    return path
