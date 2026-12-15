#!/usr/bin/env python3
"""Before/after screenshots of the homepage: production vs a Vercel Preview.

Run it by hand before every visual PR (the rebuild in particular). Nothing runs
it automatically.

    python3 scripts/visual_snapshots.py --pr 87       # production vs PR #87's Preview
    python3 scripts/visual_snapshots.py --preview URL # production vs any Preview address
    python3 scripts/visual_snapshots.py --self-test   # production vs production

--pr finds the Preview of the PR's latest commit through gh (Vercel reports
each deployment to GitHub). Previews sit behind Vercel's Deployment Protection;
the script gets through with Vercel's "Protection Bypass for Automation"
secret, read from ~/.config/herfixtures/vercel_bypass (must be readable by its
owner only, permissions 600). The secret is sent only to the Preview's own
host, as the x-vercel-protection-bypass header, and is never printed, logged
or written anywhere else.

What one run takes, for each side: 3 widths (375, 768, 1280) x light and dark x
7 shots = 42 screenshots:
    01-page           the full page as it loads (cookie banner answered)
    02-search         search open, with results for "bar"
    03-picker-ucl     team picker, UCL (team list read from data)
    04-picker-liga-f  team picker, Liga F (team list typed into index.html)
    05-cookie-banner  the cookie banner, as a first-time visitor sees it
    06-email-signup   the email signup section
    07-footer         the footer

Output: ~/HerFixtures-screenshots/latest/ only. Each run replaces it (the new
set is written next to it first and swapped in only when the run succeeds).
Open latest/compare.html to see every pair side by side, with the pixels that
differ marked in red. Shots that matter go into the PR description.

A fair comparison:
  * reduced motion is on (stops the map tour and the rotating placeholder);
  * both sides see the same clock (frozen at the start of the run), the same
    Math.random sequence (placeholder, featured pin), the same crest images
    (fetched once per run) and the same data: production's scores.json, feed_status.json and UCL team list are
    fetched once and served to both sides. --live-data turns this off, for a PR
    that changes those files;
  * the script waits for fonts and images before each shot.

Our numbers stay clean: every page starts with hf_internal=1 (the ?internal=1
switch, so Vercel Web Analytics drops the page view), the cookie choice is
"declined" (GA4 never loads; the banner shot answers nothing), and every
request to Google Analytics, Google Tag Manager, Vercel Analytics or
/api/subscribe is blocked. The run prints how many were blocked.

It also counts images loaded from other domains on each side and fails if the
Preview loads any (the site serves every crest and flag itself).

Needs Playwright for Python and its Chromium (pip install playwright;
python3 -m playwright install chromium). Not a repo dependency.
"""
import argparse
import base64
import html
import json
import os
import shutil
import stat
import subprocess
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from playwright.sync_api import sync_playwright, TimeoutError as PWTimeout
except ImportError:
    sys.exit("Playwright is missing: pip install playwright && python3 -m playwright install chromium")

PRODUCTION = "https://herfixtures.com/"
OUT_ROOT = Path.home() / "HerFixtures-screenshots"
OUT = OUT_ROOT / "latest"
BYPASS_FILE = Path.home() / ".config" / "herfixtures" / "vercel_bypass"
WIDTHS = {375: 812, 768: 1024, 1280: 800}
THEMES = ("light", "dark")
SHOTS = ("01-page", "02-search", "03-picker-ucl", "04-picker-liga-f",
         "05-cookie-banner", "06-email-signup", "07-footer")
FROZEN_DATA = ("/scores.json", "/feed_status.json", "/feeds/teams/ucl-women.json")
BLOCKED = ("googletagmanager.com", "google-analytics.com", "/_vercel/insights", "/api/subscribe")

STORAGE_JS = """([theme, consent]) => {
  // Same "random" choices on both sides (search placeholder, featured pin…).
  let seed = 20261214;
  Math.random = () => { seed = (seed * 1664525 + 1013904223) >>> 0; return seed / 4294967296; };
  try {
    localStorage.setItem('theme', theme);
    localStorage.setItem('hf_internal', '1');
    if (consent) localStorage.setItem('hf_consent', JSON.stringify({v: 'denied', t: Date.now()}));
    else localStorage.removeItem('hf_consent');
  } catch (e) {}
}"""

SETTLE_JS = """async () => {
  await document.fonts.ready;
  // Lazy images below the fold never load on their own; the full-page shot needs them.
  const imgs = Array.from(document.images);
  imgs.forEach(i => { if (i.loading === 'lazy') i.loading = 'eager'; });
  await Promise.all(imgs.map(i => i.complete ? null : new Promise(r => {
    i.addEventListener('load', r, {once: true}); i.addEventListener('error', r, {once: true});
    setTimeout(r, 8000);
  })));
}"""


class Run:
    def __init__(self, live_data):
        self.live_data = live_data
        self.data = {}
        self.images = {}
        self.blocked = 0
        self.leaked = []
        self.outside = {}         # images from other domains: side -> {host: count}
        self.side = None
        self.bypass_host = None   # the Preview's host: the only one that gets the secret
        self._bypass = None

    def extra_headers(self, request):
        if self._bypass and urllib.parse.urlsplit(request.url).hostname == self.bypass_host:
            h = dict(request.headers)
            h["x-vercel-protection-bypass"] = self._bypass
            h["x-vercel-set-bypass-cookie"] = "true"
            return h
        return None

    def fetch_frozen_data(self):
        if self.live_data:
            return
        for path in FROZEN_DATA:
            with urllib.request.urlopen(PRODUCTION.rstrip("/") + path, timeout=30) as r:
                self.data[path] = r.read()

    def route(self, route):
        url = route.request.url
        if any(b in url for b in BLOCKED):
            self.blocked += 1
            return route.abort()
        path = urllib.parse.urlsplit(url).path
        if path in self.data:
            return route.fulfill(status=200, body=self.data[path],
                                 headers={"Content-Type": "application/json; charset=utf-8"})
        if route.request.resource_type == "image":
            host = urllib.parse.urlsplit(url).hostname
            if host and host not in ("herfixtures.com", self.bypass_host):
                seen = self.outside.setdefault(self.side, {})
                seen[host] = seen.get(host, 0) + 1
            # Crests and flags come from outside CDNs that re-encode them on
            # each request; fetch each once per run so both sides get the same bytes.
            if url not in self.images:
                try:
                    r = route.fetch(timeout=20000, headers=self.extra_headers(route.request))
                    self.images[url] = (r.status, r.body(), r.headers.get("content-type", ""))
                except Exception:
                    return route.abort()
            status, body, ctype = self.images[url]
            return route.fulfill(status=status, body=body, headers={"Content-Type": ctype})
        return route.continue_(headers=self.extra_headers(route.request))

    def watch(self, request):
        # Belt and braces: anything analytics-like that got past the block list.
        url = request.url
        if ("collect" in url and "google" in url) or "vitals.vercel" in url:
            self.leaked.append(url)


def settle(page, ms=400):
    try:
        page.wait_for_load_state("networkidle", timeout=15000)
    except PWTimeout:
        pass
    page.evaluate(SETTLE_JS)
    page.wait_for_timeout(ms)


def new_page(ctx, start, theme, consent, now_ms):
    page = ctx.new_page()
    page.clock.set_fixed_time(now_ms / 1000)
    page.add_init_script(script="(%s)(%s)" % (STORAGE_JS, json.dumps([theme, consent])))
    page.goto(start, wait_until="load", timeout=60000)
    settle(page)
    return page


def shoot_combo(ctx, start, width, theme, folder, now_ms):
    p = lambda name: str(folder / ("%d-%s-%s.png" % (width, theme, name)))

    page = new_page(ctx, start, theme, True, now_ms)
    if not page.query_selector("#mhero-q"):
        # e.g. Vercel's login page: the bypass secret is missing, wrong or regenerated.
        raise RuntimeError("%s is not the HerFixtures homepage (no search box)" % urllib.parse.urlsplit(start).hostname)
    if page.evaluate("document.documentElement.getAttribute('data-theme')") != theme:
        raise RuntimeError("theme %s did not apply" % theme)
    page.screenshot(path=p("01-page"), full_page=True)

    # 02 search open, with results
    page.evaluate("window.scrollTo(0, 0)")
    page.click("#mhero-q")
    page.keyboard.type("bar")
    page.wait_for_selector("#mhero-results:not([hidden])", timeout=10000)
    settle(page, 500)
    page.screenshot(path=p("02-search"))
    page.keyboard.press("Escape")
    page.evaluate("document.activeElement && document.activeElement.blur()")
    page.close()

    # 03/04 team pickers: fresh page each, so nothing carries over
    for name, opener in (("03-picker-ucl", "openUCLModal"), ("04-picker-liga-f", "openLigaFModal")):
        page = new_page(ctx, start, theme, True, now_ms)
        page.evaluate("%s()" % opener)
        page.wait_for_selector("#feedOverlay.is-open #feedGrid .wnba-tile", timeout=10000)
        settle(page, 700)
        page.screenshot(path=p(name))
        page.close()

    # 05 cookie banner: first-time visitor, no stored choice. Nothing is clicked.
    page = new_page(ctx, start, theme, False, now_ms)
    page.wait_for_selector(".hf-consent.is-open", timeout=10000)
    settle(page, 500)
    page.screenshot(path=p("05-cookie-banner"))
    page.close()

    # 06 email signup, 07 footer (from the footer bar to the end of the page)
    page = new_page(ctx, start, theme, True, now_ms)
    page.locator("#tell-us").scroll_into_view_if_needed()
    settle(page, 300)
    page.locator("#tell-us").screenshot(path=p("06-email-signup"))
    box = page.evaluate("""() => {
      const f = document.querySelector('.real-footer').getBoundingClientRect();
      return {x: 0, y: f.top + window.scrollY, width: document.documentElement.clientWidth,
              height: document.documentElement.scrollHeight - (f.top + window.scrollY)};
    }""")
    page.screenshot(path=p("07-footer"), full_page=True, clip=box)
    page.close()


def shoot_side(browser, run, label, start, folder, now_ms):
    folder.mkdir(parents=True)
    run.side = label
    for width, height in WIDTHS.items():
        for theme in THEMES:
            ctx = browser.new_context(viewport={"width": width, "height": height},
                                      device_scale_factor=1, reduced_motion="reduce",
                                      color_scheme=theme, service_workers="block")
            ctx.route("**/*", run.route)
            ctx.on("request", run.watch)
            try:
                shoot_combo(ctx, start, width, theme, folder, now_ms)
            finally:
                ctx.close()
            print("  %-16s %4d %-5s done" % (label, width, theme))


DIFF_JS = """async ([a, b]) => {
  const load = src => new Promise((res, rej) => { const i = new Image(); i.onload = () => res(i); i.onerror = rej; i.src = src; });
  const [A, B] = await Promise.all([load(a), load(b)]);
  const w = Math.max(A.width, B.width), h = Math.max(A.height, B.height);
  const draw = img => { const c = new OffscreenCanvas(w, h); const x = c.getContext('2d'); x.drawImage(img, 0, 0); return x.getImageData(0, 0, w, h); };
  const da = draw(A), db = draw(B);
  const out = new OffscreenCanvas(w, h), ox = out.getContext('2d'), od = ox.createImageData(w, h);
  let diff = 0;
  for (let i = 0; i < da.data.length; i += 4) {
    const d = da.data[i] !== db.data[i] || da.data[i+1] !== db.data[i+1] || da.data[i+2] !== db.data[i+2] || da.data[i+3] !== db.data[i+3];
    if (d) { diff++; od.data[i] = 255; od.data[i+1] = 0; od.data[i+2] = 0; od.data[i+3] = 255; }
    else { const g = (da.data[i] + da.data[i+1] + da.data[i+2]) / 3; od.data[i] = od.data[i+1] = od.data[i+2] = 255 - (255 - g) * 0.25; od.data[i+3] = 255; }
  }
  ox.putImageData(od, 0, 0);
  const blob = await out.convertToBlob({type: 'image/png'});
  const buf = new Uint8Array(await blob.arrayBuffer());
  let s = ''; for (let i = 0; i < buf.length; i += 0x8000) s += String.fromCharCode.apply(null, buf.subarray(i, i + 0x8000));
  return {diff, total: w * h, sizeA: [A.width, A.height], sizeB: [B.width, B.height], png: btoa(s)};
}"""


def compare(browser, tmp, left, right, left_label, right_label, meta):
    (tmp / "diff").mkdir()
    page = browser.new_page()
    rows = []
    same = 0
    for width in WIDTHS:
        for theme in THEMES:
            for shot in SHOTS:
                name = "%d-%s-%s.png" % (width, theme, shot)
                a = "data:image/png;base64," + base64.b64encode((tmp / left / name).read_bytes()).decode()
                b = "data:image/png;base64," + base64.b64encode((tmp / right / name).read_bytes()).decode()
                r = page.evaluate(DIFF_JS, [a, b])
                (tmp / "diff" / name).write_bytes(base64.b64decode(r["png"]))
                identical = r["diff"] == 0 and r["sizeA"] == r["sizeB"]
                same += identical
                rows.append((name, identical, r))
    page.close()

    css = """body{font:14px/1.4 -apple-system,system-ui,sans-serif;margin:24px;color:#1a1a2e;background:#f6f6fb}
h1{font-size:20px;margin:0 0 4px}.meta{color:#555;margin:0 0 16px}
.filter{margin:0 0 20px}.row{background:#fff;border:1px solid #ddd;border-radius:10px;padding:12px;margin:0 0 16px}
.row h2{font-size:15px;margin:0 0 8px;display:flex;gap:10px;align-items:center}
.tag{font-size:12px;padding:2px 8px;border-radius:99px}.same{background:#e3f4e8;color:#14532d}.diff{background:#fde2e2;color:#7f1d1d}
.cols{display:grid;grid-template-columns:repeat(3,1fr);gap:10px}.cols figure{margin:0}.cols figcaption{font-size:12px;color:#555;margin:0 0 4px}
.cols img{width:100%;border:1px solid #ddd;display:block}body.only-diff .row.is-same{display:none}"""
    out = ["<!DOCTYPE html><html lang='en'><head><meta charset='utf-8'><title>HerFixtures visual comparison</title>",
           "<style>%s</style></head><body>" % css,
           "<h1>Visual comparison: %s vs %s</h1>" % (html.escape(left_label), html.escape(right_label)),
           "<p class='meta'>%s · <b>%d of %d identical</b> · clock frozen at %s · data: %s</p>" % (
               html.escape(meta["when"]), same, len(rows), html.escape(meta["clock"]), html.escape(meta["data"])),
           "<p class='filter'><label><input type='checkbox' onchange=\"document.body.classList.toggle('only-diff',this.checked)\"> Show only differences</label></p>"]
    for name, identical, r in rows:
        status = ("<span class='tag same'>identical</span>" if identical else
                  "<span class='tag diff'>%s pixels differ (%.2f%%)%s</span>" % (
                      format(r["diff"], ","), 100.0 * r["diff"] / r["total"],
                      "" if r["sizeA"] == r["sizeB"] else ", size %dx%d vs %dx%d" % tuple(r["sizeA"] + r["sizeB"])))
        out.append("<section class='row %s'><h2>%s %s</h2><div class='cols'>" % (
            "is-same" if identical else "is-diff", html.escape(name[:-4]), status))
        for folder, label in ((left, left_label), (right, right_label), ("diff", "differences in red")):
            out.append("<figure><figcaption>%s</figcaption><a href='%s/%s'><img loading='lazy' src='%s/%s' alt='%s, %s'></a></figure>" % (
                html.escape(label), folder, name, folder, name, html.escape(name[:-4]), html.escape(label)))
        out.append("</div></section>")
    out.append("</body></html>")
    (tmp / "compare.html").write_text("\n".join(out), encoding="utf-8")
    return same, len(rows)


def read_bypass():
    """The Protection Bypass for Automation secret. Never printed."""
    if not BYPASS_FILE.is_file():
        sys.exit("No bypass secret at %s (see CLAUDE.md, \"Visual comparison\"). Nothing was run." % BYPASS_FILE)
    mode = stat.S_IMODE(os.stat(BYPASS_FILE).st_mode)
    if mode & 0o077:
        sys.exit("%s can be read by others (permissions %o); run: chmod 600 %s. Nothing was run."
                 % (BYPASS_FILE, mode, BYPASS_FILE))
    secret = BYPASS_FILE.read_text(encoding="utf-8").strip()
    if not secret or any(c.isspace() for c in secret):
        sys.exit("%s should hold the secret alone, on one line. Nothing was run." % BYPASS_FILE)
    return secret


def gh(*args):
    return subprocess.run(["gh"] + list(args), check=True, capture_output=True, text=True).stdout.strip()


def preview_for_pr(number):
    """Address of the Preview built from the PR's latest commit (Vercel reports it to GitHub)."""
    sha = gh("pr", "view", str(number), "--json", "headRefOid", "--jq", ".headRefOid")
    deps = json.loads(gh("api", "repos/{owner}/{repo}/deployments?sha=%s&environment=Preview" % sha))
    for d in deps:
        statuses = json.loads(gh("api", "repos/{owner}/{repo}/deployments/%d/statuses" % d["id"]))
        if statuses and statuses[0]["state"] == "success" and statuses[0].get("environment_url"):
            return statuses[0]["environment_url"]
    sys.exit("PR #%s has no finished Preview for its latest commit (%s) yet. Nothing was run." % (number, sha[:8]))


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    side = ap.add_mutually_exclusive_group(required=True)
    side.add_argument("--pr", type=int, help="compare with the Preview of this PR's latest commit")
    side.add_argument("--preview", help="compare with this Preview address (https://….vercel.app)")
    side.add_argument("--self-test", action="store_true", help="production vs production (checks the method itself)")
    ap.add_argument("--live-data", action="store_true", help="don't give both sides production's data files")
    args = ap.parse_args()

    run = Run(args.live_data)
    if args.self_test:
        right, right_label, right_start = "production-again", "production (2nd run)", PRODUCTION
    else:
        url = preview_for_pr(args.pr) if args.pr else args.preview
        host = urllib.parse.urlsplit(url).hostname or ""
        if not url.startswith("https://") or not host.endswith(".vercel.app"):
            sys.exit("Not a Vercel Preview address (https://….vercel.app). Nothing was run.")
        right_start = "https://%s/" % host
        run.bypass_host, run._bypass = host, read_bypass()
        right = "preview"
        right_label = "Preview of PR #%d (%s)" % (args.pr, host) if args.pr else "Preview (%s)" % host

    run.fetch_frozen_data()
    now_ms = int(time.time() * 1000)
    tmp = OUT_ROOT / "latest.incoming"
    if tmp.exists():
        shutil.rmtree(tmp)
    OUT_ROOT.mkdir(exist_ok=True)

    with sync_playwright() as pw:
        # Flags that make Chromium paint the same pixels run after run.
        browser = pw.chromium.launch(args=[
            "--force-color-profile=srgb", "--disable-gpu", "--disable-partial-raster",
            "--disable-skia-runtime-opts", "--font-render-hinting=none", "--disable-lcd-text"])
        try:
            print("Shooting production…")
            shoot_side(browser, run, "production", PRODUCTION, tmp / "production", now_ms)
            print("Shooting %s…" % right_label)
            shoot_side(browser, run, right, right_start, tmp / right, now_ms)
            run._bypass = None
            same, total = compare(browser, tmp, "production", right, "production", right_label, {
                "when": time.strftime("%Y-%m-%d %H:%M"),
                "clock": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now_ms / 1000)),
                "data": "live, each side its own" if args.live_data else "production's, same for both sides"})
        finally:
            browser.close()

    if run.leaked:
        shutil.rmtree(tmp)
        sys.exit("Stopped: %d analytics request(s) got through the block list. Nothing kept." % len(run.leaked))
    if OUT.exists():
        shutil.rmtree(OUT)
    tmp.rename(OUT)
    print("\n%d of %d screenshots identical." % (same, total))
    print("Analytics requests blocked: %d; got through: 0." % run.blocked)
    for label in ("production", right):
        hosts = run.outside.get(label, {})
        print("Images from other domains, %s: %s" % (label, ", ".join("%s %d" % h for h in sorted(hosts.items())) or "none"))
    print("Open: %s" % (OUT / "compare.html"))
    if run.outside.get(right):
        sys.exit("The site must load no images from other domains (see above).")


if __name__ == "__main__":
    main()
