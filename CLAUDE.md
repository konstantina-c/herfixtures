# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

HerFixtures (herfixtures.com) is a women's sports calendar subscription service: 14 competitions on the homepage (12 refreshing, plus WNBA 2026 and FIBA WWC 2026 frozen; football + basketball), each with a competition calendar and team calendars, added to Google or Apple Calendar with one click.

**Start every session in Notion:** Steady Forward (the backlog, Product Roadmap) and HerFixtures HQ, then the **Agent Brief** ("Playbook & Rebuild: Agent Brief", https://www.notion.so/4263af1e743881c19420eea1e07106d7: the Dec 2026 – Mar 2027 plan for the rebuild and The Playbook design system; it wins over older pages) and the **System Map** (https://www.notion.so/4263af1e74388126b6d9efae3e46ada1: what feeds what). Any change to a source, a data file, a homepage area or a component's placement updates the System Map in the same session.

**Full architecture (plain-language + reference): Notion → HerFixtures HQ → Knowledge Base → "HerFixtures Architecture".** Keep it in sync: any change to how feeds are built, published or checked must update that page in the same session.

## Calendar addresses never change (one exception)

A moved or deleted `.ics` file silently stops updating for every subscriber, so a feed's file name and address never change, including the `vercel.json` rewrite for the FIBA feed.

**The one exception (decided by Konstantina, Nov 29 2026): ICC Women's T20 World Cup 2026**, a finished tournament we no longer cover. Deleting a file alone would leave old matches stuck in fans' calendars, so it is retired in two steps. Step 1 (Nov 29 2026) replaces all 13 files, at the same addresses, with valid calendars that have 0 events and the approved farewell name and description. Step 2 (about early March 2027) deletes the 13 files and the `"retired"` entry in `feeds/manifest.json`. This is not a precedent: any other retirement needs its own written decision.

**Enforced by `scripts/check_repo.py`** (Repo check, every PR): it fails if any `.ics` path that exists on main is removed or renamed, or if a `vercel.json` rewrite serving a `.ics` (the FIBA feed) changes. The 13 ICC files are its only listed exception. ICC step 2 deletes the 13 files and keeps that list (the check compares against main, where the files still exist); a follow-up PR removes the list once the files are gone from main.

## Architecture (summary)

There is **no build system**. Deployment is on **Vercel** (`vercel.json`: `text/calendar` + 12h cache for `.ics`).

- `index.html`: the homepage (about 3,200 lines of vanilla HTML/CSS/JS, all inline): the hero (map + search, `COMPS`), competition cards, team pickers (`*_CONFIG` objects + `FeedModal`; 13 team lists are typed in by hand, only the UCL picker reads data, from `feeds/teams/ucl-women.json`), the **Scores Strip** (reads `scores.json`, built from our own feeds by `scripts/build_scores_json.py`; its rules are in that file's docstring), badges (read `feed_status.json`).
- `blog/`: the blog pages, each with its own copy of the styles.
- `assets/consent.js`: cookie consent and analytics, shared by every page. `assets/fonts/`: the self-hosted fonts.
- `api/subscribe.js`: Vercel function for email capture (Beehiiv).
- `*.ics`: the feeds, committed to the repo, served statically.
- **`fetch_espn_feeds.py` + `feeds/espn_leagues.json`: the shared feed engine.** 2 competitions still come from ESPN: WSL (held until API-Football's December times catch up; its API-Football mapping is saved under `_api_football_ready`) and NCAA WBB (needs API-Basketball). 8 come from **API-Football**: Eredivisie Women, Serie A Women, UEFA Women's Champions League, Liga F, Liga MX Femenil, NWSL, A-League Women, Première Ligue (`"source": "api-football"`, adapter `apifootball.py`, paid access on Konstantina's account, **not a licence to publish**: its terms say any permission to publish data or logos must come from the rights holders, and reselling the data is banned): one request per league per run, same calendar building and shrink guard.
- Other sources: `fetch_frauen_bundesliga.py` (+ `_teams`, OpenLigaDB; it has no TBC flag, so unfinished games at its Sunday 15:30 Berlin placeholder become all-day "(time TBC)" events; hand-checked DFB kick-offs for games OpenLigaDB has wrong go in `feeds/frauen_bl_overrides.json`, never edit OpenLigaDB itself. A correction stops applying, with a warning in the refresh log, once OpenLigaDB edits that game again); `generate_euroleague_women_ics.py` + `scripts/update_euroleague_fixtures.py` (hand-maintained from FIBA's site, scheduled Claude runs).
- **Frozen** (files kept for subscribers, not refreshed): WNBA 2026 (re-add to the engine with the 2027 schedule), FIBA WWC 2026.
- **Farewell** (ICC T20 2026, since Nov 29 2026): its 13 files (`icc_womens_t20.ics` + 12 `icc_womens_t20_*.ics`) are empty calendars with a farewell name and description, listed under `"retired"` in `feeds/manifest.json`. They are deleted in ICC step 2 (due early March 2027), which also removes that manifest entry.
- `feeds/manifest.json`: every competition's season dates/status. It drives the health check, badges, and auto-publish paths.
- `.github/workflows/refresh.yml`: runs 06:00 + 18:00 UTC: engine → Frauen-BL → Scores Strip → badges → sitemap → commit → health check. `.github/workflows/pr-checks.yml`: Repo check on every PR.

## Running the feed scripts locally

8 of the 10 engine leagues come from API-Football and need `APIFOOTBALL_KEY` (see "API-Football leagues" below; Konstantina runs those). Without a key, only the ESPN leagues (`wsl`, `ncaa-wbb`) and the Frauen-Bundesliga scripts (OpenLigaDB) run:

```bash
python3 fetch_espn_feeds.py --out-dir /tmp/x wsl     # one league into a scratch folder (testing)
python3 fetch_frauen_bundesliga.py && python3 fetch_frauen_bundesliga_teams.py
python3 scripts/check_repo.py && python3 scripts/check_feed_health.py
```

Python dependencies: `pip install requests icalendar pytz`

## Serving locally

There is no build step, but use a static file server: opening `index.html` directly from disk breaks it, because the fonts, `consent.js`, `scores.json` and `feed_status.json` load from root paths (`/assets/...`).

```bash
python3 -m http.server 8080
```

The `api/subscribe.js` endpoint only works when deployed to Vercel (it uses `process.env.BEEHIIV_API_KEY`).

## Visual comparison (before every visual PR)

`scripts/visual_snapshots.py` takes the same screenshots of production and of a Vercel Preview and puts them side by side. Run it by hand; nothing runs it automatically. It uses Playwright for Python and its Chromium, installed on Konstantina's Mac (not a repo dependency).

```bash
python3 scripts/visual_snapshots.py --pr 87        # production vs the Preview of PR #87's latest commit
python3 scripts/visual_snapshots.py --preview URL  # production vs any Preview address (https://….vercel.app)
python3 scripts/visual_snapshots.py --self-test    # production vs production: checks the method itself
```

- **Getting into the Preview:** Previews sit behind Vercel's Deployment Protection. The script uses Vercel's **Protection Bypass for Automation** secret, read from `~/.config/herfixtures/vercel_bypass` (permissions 600; the script refuses to run otherwise). It sends the secret only to the Preview's own host, as the `x-vercel-protection-bypass` header plus `x-vercel-set-bypass-cookie`, and never prints it. `--pr` finds the Preview address through `gh` (Vercel reports each deployment to GitHub). Vercel share links are no longer used.
- **Creating or replacing the secret (Konstantina only; Claude never sees, copies or reads it):** Vercel → herfixtures project → Settings → Deployment Protection → Protection Bypass for Automation → add a secret and copy it. Then run this in Terminal: it writes the clipboard into the file with permissions 600, clears the clipboard, and keeps the secret off the screen and out of shell history:
  ```bash
  mkdir -p ~/.config/herfixtures && (umask 077; pbpaste > ~/.config/herfixtures/vercel_bypass) && pbcopy < /dev/null && echo saved
  ```
  **If it ever leaks** (pasted in chat, a log, a commit or Notion): regenerate it in the same Vercel setting, which makes the old one stop working, then run the command again. Never put the secret in the repo, a GitHub secret, a log, Notion or chat.
- **The shots:** widths 375, 768 and 1280 × light and dark × 7 shots (page, search open, UCL picker, Liga F picker, cookie banner, email signup, footer) = 42 per site, 84 per comparison.
- **Fair comparison:** reduced motion on, clock frozen and `Math.random` seeded the same on both sides, crest images fetched once per run, and both sides get production's `scores.json`, `feed_status.json` and UCL team list (`--live-data` turns that off, for a PR that changes those files).
- **Clean numbers:** every page starts with `hf_internal=1` and the cookie choice "declined"; nothing is ever clicked on the banner; requests to Google Analytics, Tag Manager, Vercel Analytics and `/api/subscribe` are blocked (the run prints the count and stops if any get through).
- **Where the screenshots go:** `~/HerFixtures-screenshots/latest/` only, outside the repo. Each run replaces it, so only one comparison is ever on disk: no dated folders. Open `latest/compare.html` (pairs side by side, differing pixels in red, "Show only differences" filter). Shots that matter go into the PR description.

## Key design decisions

- **`.ics` files are committed to the repo** — Vercel serves them as static assets. The GitHub Actions bot refreshes and commits them twice a day. This keeps the calendar feeds stable even during API outages.
- **Single `index.html`** — all CSS and JS are inline. **Fonts are self-hosted**, not Google Fonts: DM Sans and Zalando Sans Expanded in `assets/fonts/` (`fonts.css`, `.woff2` files, OFL licences). Scripts: only `assets/consent.js`, which loads GA4 (after consent) and Vercel Web Analytics. **The site loads no images from other domains** (see "Crests and flags").
- **Crests and flags** (decided by Konstantina, 15 Dec 2026): one file per team in `assets/crests/football/`, `assets/crests/basketball/` and `assets/flags/`, used by the pickers, search, Scores Strip and blog. `feeds/crests.json` lists every file with its source, date, and the outside `addresses` our data sources use for that team; `crests.py` swaps those addresses for our file in `scripts/build_scores_json.py` (strip) and `fetch_espn_feeds.py` (UCL list). **Only crests the site can show are kept**; for NCAA that means our pickers plus every opponent in this season's Top 25 calendar (trimmed 15 Dec 2026, so a new opponent may need its crest added: the refresh warns). Crests not from API-Football or ESPN are also listed in `assets/crests/SOURCES.md`. Images live only in the places named in `IMAGE_PLACES` in `scripts/check_repo.py`: `assets/crests/football/`, `assets/crests/basketball/`, `assets/flags/`, `assets/fonts/` and `assets/map/` (the hero's world map), plus `Favicon.svg` and `og-image.png` in the main folder. The repo check fails on an image anywhere else; a new folder needs a line in that list. Sources: API-Football for football (the club's own website where its crest is missing or old), ESPN for NCAA and WNBA until we buy API-Basketball, Flagcdn for flags. Rules: small, next to the team name; never altered (no recolouring, cropping or effects; scaling down and trimming empty margins are fine); never in ads or social posts. **Swap one crest:** replace the file, same name, and update its `source` and `saved`. **Remove one:** give the team an `emoji` instead of `logo` in its picker config, and delete the file and its `crests.json` entry (the strip then shows the initial). A team without a file logs a `::warning::` in the refresh run and shows the fallback. `scripts/check_repo.py` (check 6) fails a PR that loads an image from another domain, names a missing crest, or adds one without its source; `scripts/visual_snapshots.py` fails if the Preview loads an outside image.
- **Light/dark theme** — controlled by `data-theme` on `<html>`. CSS custom properties (`--bg`, `--text`, `--brand-fg`, etc.) handle all theming. The `toggleTheme()` function (button `#theme-icon-btn`) handles the toggle and saves the choice to `localStorage` (`theme` key); an inline script in `<head>` reads it back on load.
- **Cookie consent** (`assets/consent.js`): a banner asks before any analytics cookie. The choice is stored in `localStorage` (`hf_consent`); any element with `[data-cookie-settings]` (the footer link) reopens the banner. Each page keeps an inline `gtag()` stub so events never throw; events queued before consent are discarded, never sent. No privacy page yet.
- **Analytics (both loaded by `assets/consent.js` on every page):** GA4 loads only after "Accept analytics" (never add a direct gtag.js tag). **The event list lives in Notion → Knowledge Base → "Measurement plan"** (decided 14 Dec 2026; an event not on it doesn't ship, and every change gets a dated line in its change log): `add_to_calendar` (key event: competition, team, calendar, source), `team_picker_open` (competition, source, team when pre-selected; fires inside `FeedModal.open(config, {source, team})`, so card buttons need nothing), `email_signup` (key event: `suggested` yes/no, on success only), `share_copy_link` (competition), `scores_strip_filter` (competition). `competition` is always the picker config's `gaLabel` (the Scores Strip maps feed ids through the hero's `COMPS`), `source` is `card` / `search` / `map` / `blog`. Rules: generic event names with details as parameters, a new parameter is registered as a GA4 custom dimension the same day (now Competition, Team, Calendar Type, Source, Suggested), no free text or personal data. Form interactions (Enhanced measurement) are off. The blog previews have their own copy of `FeedModal`: change both when events change. Testing: GA4's Internal Traffic filter is Exclude, so `?internal=1` browsers never reach GA4; check events by recording `gtag` calls on the Preview, and a key event can only be starred once GA4 has received it. Vercel Web Analytics (Hobby, cookieless, no consent needed) counts every visitor and page view; no custom events on Hobby. `?internal=1` once per browser excludes our own visits from both (`traffic_type=internal` → GA4 "Internal Traffic" filter; Vercel `beforeSend` drops them); `?internal=0` undoes it. Dashboard: Data Studio "HerFixtures — Growth Dashboard" ("Calendar adds" tile = add_to_calendar; "No data" means 0).
- **Email capture** calls `POST /api/subscribe` which proxies to Beehiiv's subscriptions API. The Beehiiv publication ID is hardcoded in `api/subscribe.js`. The function only accepts requests from the site that served the page (`Origin` = `Host`, so Previews work too), checks the email and caps the league text, never re-subscribes someone who unsubscribed (`reactivate_existing: false`), and never returns or logs Beehiiv's error details. It cannot rate-limit by itself: that needs a Vercel Firewall rule on `/api/subscribe` (Hobby allows one per project, set in the dashboard).

## Required secrets

| Secret | Used by |
|---|---|
| `BEEHIIV_API_KEY` | `api/subscribe.js` — email subscriptions (Vercel environment variable) |
| `APIFOOTBALL_KEY` | `fetch_espn_feeds.py` for `"source": "api-football"` leagues (GitHub Actions secret; locally `~/.config/herfixtures/apifootball_key`, which Konstantina runs herself — Claude's permissions block reading it) |

The ESPN, OpenLigaDB and FIBA paths need no secrets. RapidAPI was dropped in Nov 2026 — never hardcode an API key as a fallback in source. Never use RapidAPI resellers of FotMob/Sofascore/Flashscore data.

### API-Football leagues (time TBC)

API-Football has no reliable "time not confirmed" flag: unconfirmed games get a placeholder kick-off. `apifootball.py` marks status `TBD`, plus (rule 2) any future round where ≥ `api_football.uniform_min` games (default 4) share one kick-off > 7 days out. **Check each new league against a second source before enabling it:** Eredivisie Women really plays 4 games at Sunday 16:45, so it has `uniform_min: 0`. Serie A Women uses real placeholders (`uniform_min: 4`; checked against FIGC Nov 24: round 9 exact, rounds 10–22 all at one time → TBC). UCL Women has `uniform_min: 0`: the final league-stage matchday really kicks off simultaneously (ESPN and API-Football agree). Liga F, Liga MX Femenil and NWSL moved ESPN → API-Football on Nov 25 (Liga F identical incl. all 136 TBC; NWSL identical except ESPN's actual-vs-scheduled kick-offs; Liga MX gained 7 quarter-finals). When moving a league, map each team to its API-Football id but keep its slug (subscriber URLs) and display name. Liga MX uses `uniform_min: 2` (play-off placeholders come in pairs) and `api_football.seasons: [2026, 2027]` (Apertura + Clausura in one calendar). A-League Women and Première Ligue moved on Nov 25 (A-League gained a missing Nov 14–15 round and lost a fake 0–0 for a postponed game). **Hand-checked corrections:** `api_football.overrides` (fixture id → `api_date`, `kickoff`, `game`, `source`) moves a game API-Football hasn't updated yet (Première Ligue: Saint-Malo v Paris FC, 13 Jan 2027); it stops applying, with a `::warning::` in the refresh log, as soon as API-Football's date for that game changes. `api_football.rename` keeps display names stable when a competition moves source; `title_round` appends API-Football's round to description line 1. Test locally with `--out-dir`: Konstantina runs `APIFOOTBALL_KEY="$(cat ~/.config/herfixtures/apifootball_key)" python3 fetch_espn_feeds.py --out-dir _af_test <league>`.

## Who reviews what (decided Nov 13, 2026)

- **Konstantina reviews and merges** anything a visitor sees or experiences: `index.html`, any `.html`, `blog/`, `assets/`, CSS, images, copy, links, bottom sheets, add-to-calendar flows. She checks it on the Vercel Preview like a design review on staging.
- **Claude owns everything technical** (fetch scripts, feeds, workflows, infra, tooling) end to end, from branch to merge to production check. It uses only:
  - `bash scripts/push_branch.sh`: pushes the current feature branch; never main, never force.
  - `bash scripts/merge_pr.sh <n>`: squash-merges a PR only if it's open, targets main, touches **no** visual/experience file, is mergeable, and all checks pass.
  - `bash scripts/publish_feed_update.sh`: feed-data-only pushes to main (scheduled runs).
  - `git push` and `gh pr merge` stay denied in `.claude/settings.json`.

### Editing gotcha: trailing spaces

The Edit tool drops a trailing space at the end of a replacement string, so an edit that ends in a space glues two words together. This broke the refresh `git add` line on Nov 15, 2026 and nearly did again. Anchor edits on the next word instead of a space, and always run `python3 scripts/check_repo.py` before a PR (the "Repo check" CI enforces it).

### Technical release checklist (every non-visual PR)

1. Root cause confirmed from evidence (run logs, git history), not assumed.
2. Branch from a fresh `git pull --ff-only` of main.
3. `python3 -m py_compile` on every changed `.py`; run every changed fetch script locally.
4. Event counts before → after for every touched feed; `python3 scripts/check_feed_health.py` all healthy (or only known, unrelated problems).
5. Revert files that only changed by side effect (DTSTAMP-only `.ics` diffs, `scores.json`) to keep the PR focused.
6. PR description: root cause, fix, before/after numbers, what was tested.
7. Measurement: the PR template's question ("What will we want to know about this change, and what measurement answers it?") is answered and matches the card's Measurement section; any new event or parameter is in the Measurement plan, registered in GA4, and gets its dated change-log line once live. Visual PRs answer it too.
8. Vercel Preview: fetch the changed `.ics` files from the Preview (Dia, via the Claude in Chrome extension; Previews need a Vercel login) and compare event counts.
9. Merge with `scripts/merge_pr.sh`, then verify **production**: fetch the live `.ics` from herfixtures.com, compare counts, and trigger `gh workflow run refresh.yml`. Confirm the run succeeds and the next bot commit keeps the counts (the shrink guard will warn if not).
10. Log it in Notion "Session Log — Sam".

### The shared feed engine (`feeds/espn_leagues.json`)

**New competitions never come from ESPN** (its terms forbid automated use; decided Nov 24, 2026): add them from API-Football. Engine leagues are **config, not code**: add an entry to `feeds/espn_leagues.json`. Required fields: `"source": "api-football"` with an `api_football` block (the 2 legacy ESPN leagues use an ESPN slug instead), season dates, calendar names, `order` (`away_at_home` / `home_vs_away`), team list with stable slugs. Then add it to `feeds/manifest.json` (health check + homepage badge). `fetch_espn_feeds.py` (one refresh step) builds the competition feed and every team feed. Test with `python3 fetch_espn_feeds.py --out-dir <scratch> <league-id>` before writing into the repo. Built in:
- **Time TBC:** ESPN's `timeValid=false` kick-offs (placeholder 18:00/20:00 UTC) become all-day "(time TBC)" events. They turn timed automatically when confirmed (same UID).
- **Polite fetching:** leagues run sequentially with 2 parallel requests. Games older than 7 days are kept from the existing file, not re-fetched. `HERFIXTURES_FULL_REFETCH=1` rebuilds everything.
- Placeholder games dropped, shrink guard on every write, partial fetches refused.
- Optional per-league settings: `rank_filter` (only games involving a team ranked 1..N), `show_rank` ("#5 Duke"), `team_name: "location"`, `team_source: "schedule"` (team feeds from each team's ESPN schedule; needed when the league feed is a subset, e.g. NCAA Top 25). All off by default.
- **Formatting changes to the engine** (summary, description, names) only reach games older than 7 days after a full rebuild: run `HERFIXTURES_FULL_REFETCH=1 python3 fetch_espn_feeds.py <league>` and commit the result.
- Team crests: save API-Football's crest as our own file (see "Crests and flags"). Look at it first: it can be missing ("image not available") or old. Then use the club's men's-team entry or its own website, and an emoji tile only if there is no clean file.
- Moves to API-Football: UCL Women on Nov 24 (all 54 league-stage games identical, +9 qualifiers; UIDs changed once, `af-ucl-women`); Liga F, Liga MX Femenil, NWSL, A-League Women and Première Ligue on Nov 25. WNBA frozen until the 2027 schedule.

### Adding or removing a competition: the homepage pieces

What updates **automatically** from the data: the hero subtitle's competition count (it counts the homepage cards), the Scores Strip and its dropdown, each card badge's colour and shape (from `feed_status.json`: one shape per status, picked by `statusShape()` in `index.html`, so status is never colour alone; gold trophy only for a highlight with `"style": "final"`; decided 5 Dec 2026, Figma "Status colours — direction A"; the old green is retired, badges use the `--status-*` tokens), and each map pin's colour (coral in season or on a final day, grey otherwise). The map keeps plain dots, no shapes (decided 5 Dec 2026: icons on the map add cognitive load); the featured pin's ripple runs whether the tour is playing or paused, and stays off under reduced motion.

What needs **one manual step**, done in the same visual PR (Konstantina reviews):
1. **Card + picker** in `index.html`: the `feed-card` block with `data-feed="<manifest id>"`, a `*_CONFIG` object (teams + crests: our own files, listed in `feeds/crests.json`) and an `open…Modal()` opener.
2. **Map dot**: one line in the hero's `COMPS` list (`id`, `cfg`, `name`, optional `short`, `x`, `y`) and one entry in `COUNTRY` (the caption's "where"). Position as % of the map: `x = (lon + 130) / 310 × 100`, `y = (72 − lat) × 1.2 / 144 × 100` (use the league's centre of gravity, e.g. Eredivisie lon 5.3, lat 52.1). US competitions also go in `AWAY_FIRST`.
3. **Scores Strip labels** in `feeds/strip.json`: `order`, `labels` (dropdown), `short` (cards), and `away_first` if it's a US competition (technical file, can ship with the card).

Removing a competition = remove the card, its `COMPS` line and its `COUNTRY` entry; freezing it in `feeds/manifest.json` (`source: "frozen"`) already drops it from the Scores Strip.

### ESPN API constraints (current)

- **Since 2026-09-15 ESPN returns 400 for any multi-day `dates=A-B` range, in every sport.** Use `espn_common.fetch_days()` (one request per day, cached per run, refuses partial seasons). This bug silently emptied Liga F (240 → 1), froze WNBA, and stripped all FIBA scores until Nov 13.
- Every feed write goes through `espn_common.safe_write_ics()` (shrink guard: refuses <50% of the existing event count; override for one run with `HERFIXTURES_ALLOW_SHRINK=<file>`).
- Placeholder ("TBD") games are dropped via `espn_common.is_placeholder()`.

## Feed maintenance (autonomous, no review)

Decided Nov 13, 2026: **feed-data updates go straight to main without Konstantina's review.** Anything visual or user-facing (`index.html`, badges, copy, design) still goes through a PR for her review.

- `feeds/manifest.json` — one entry per competition: season dates, breaks, expected event count, how it is updated, and `publish_paths` (the only files an automatic update may push). **Add every new feed here.**
- `scripts/check_feed_health.py` — runs at the end of every `refresh.yml` run. Opens one GitHub issue "🚨 Feed health alert" (Konstantina gets the email) when an in-season feed has no upcoming events, is far below its expected size, or contains TBD placeholders. Updates it when the problems change and closes it automatically when all feeds are healthy.
- `scripts/update_euroleague_fixtures.py` — the only way to change EuroLeague Women data: pipe new games as JSON on stdin. Adds or corrects future games only, never deletes, refuses on any failed check (unknown team/round, unrealistic tip-off, team playing twice within 20h, game outside the season). Use `--dry-run` first.
- `scripts/publish_feed_update.sh <feed-id> "<summary>"` — the only way Claude may push. Refuses unless on main, in sync with origin, every changed file is in that feed's `publish_paths`, and the health check passes. Commits as HerFixtures Bot.
- EuroLeague Women updates run as scheduled Claude tasks on Konstantina's Mac (Dec 3 2026, Feb 3 2027, Mar 11 2027; they retry daily for up to 7 days). FIBA's site blocks scripts, so the runs read it through her Dia browser (Claude in Chrome extension).

## FIBA WWC 2026 feed

**Frozen:** the tournament is over. Its files stay at their addresses for subscribers (including the `vercel.json` rewrite); don't edit `fixtures.json` or re-run the scripts below. The rest of this section is kept as reference.

Fixture data lives at `feeds/fiba-wwc-2026/fixtures.json` — this is a manually maintained JSON file, not fetched by any cron. It is not part of the V1/V2 feed list. After editing it, always re-run the fetch script locally before committing:

```bash
python3 fetch_fiba_scores.py        # fetches ESPN scores + writes all.ics + 16 team feeds + patches scores.json
```

`generate_fiba_ics.py` and `generate_fiba_ics_teams.py` still exist as dev tools (no ESPN call, no scores) but are no longer in the cron — `fetch_fiba_scores.py` replaced them in Stage 3 (PR #25).

There is no cron refresh for this feed — it only goes live on merge to main.

### Knockout-stage partially-known matchups

When a round is scheduled before the previous round's winner is known, **never use placeholder text** like "Winner of Game X" or "TBD". Instead:

- If one team is confirmed and the other is one of two, show both real possibilities using a slash: `Puerto Rico/China vs France`.
- In `fixtures.json`, store the display string in `home` (or `away`) and list the candidate team names in a parallel `home_options` (or `away_options`) array so team feeds pick up the event correctly.
- `generate_fiba_ics.py` requires no code change — the slash string passes all existing checks and triggers STATUS:CONFIRMED automatically.
- `generate_fiba_ics_teams.py` matches via the `home_options`/`away_options` arrays.
- Once the previous round finishes, follow up to replace the slash string and options array with the single confirmed team name and bump SEQUENCE.
