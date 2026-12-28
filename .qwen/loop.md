# StreamFinder improvement loop

Self-paced loop over this queue. Work tasks top to bottom, ONE task per fire — finish it,
verify it, tick its box, then re-arm. When all boxes are ticked and new ideas came up during
work, append them at the bottom of the queue (keep going; the user wants a running loop).

## Rules for every fire

- Work in the local main checkout (`C:\Users\tomas\Documents\GitHub\stream-finder-torrent`).
- After each change run: `py -m ruff check .` and `py -m ruff format .`, then
  `py -m pytest tests -q` (takes ~90 s, all must pass). Deps are installed; if not,
  `py -m pip install -r requirements.txt -r requirements-dev.txt`.
- Small focused diffs, repo style: short comments only where the *why* is hidden.
- **Commit continuously.** At the end of every fire `git commit` the work with a Conventional
  Commit message (`feat:`/`fix:`/`perf:`/`refactor:`/`test:`/... — the version number comes
  from the tag, not the subject). No AI/co-author trailer. Split into one focused commit per
  logical change when a fire spans several concerns; do not push unless asked.
- **Improve the loop over time.** Each fire, look for one thing to make this loop better —
  a sharper gate, a cleaner task split, a rule that saved real time — and fold it into these
  instructions/queue so future fires get easier. Keep edits small and honest; drop stale rules.
- Tick boxes with `[x]` here so progress survives compaction; note findings under the task.
- **Chain fires.** After a task is finished and committed, re-arm LoopWakeup with a short delay
  (60–120 s) so the next queue task starts immediately — don't wait 30 min between tasks. Use a
  longer fallback only when a fire ends waiting on something external (e.g. a slow CI run).

## Queue

1. [x] Baseline gate (done 2026-12-27): deps installed, `ruff check` clean,
   `ruff format --check` clean (81 files), `pytest tests -q` → **1188 passed** in 86 s.
2. [x] Provider resilience (done 2026-12-27): audited providers.py — mirror failover with
   promotion, Retry(total=1, backoff 0.3) on 429/5xx, per-provider health checks all sound.
   `TorrentSearcher.search()` now cancels pending futures at the deadline (was: they stayed
   queued and ate pool workers); new test `test_queued_provider_work_is_cancelled_after_the_deadline`.
   Suite: 1189 passed. Suggested commit: `fix(search): drop queued provider work at the deadline`.
3. [x] Caching & perf pass (done 2026-12-27): baseline bench saved in `.qwen/tmp/bench_before.txt`.
   Profiling showed the per-cue subtitle pipeline dominates `to_webvtt` (17 ms / 1500 cues).
   Changes in `subtitles/formats.py`: precompiled `_TAG_NAME_RE` + `_lower_tag`, new
   `_clean_lines()` single-line fast path (skips splitlines/genexpr), loop-localized bindings
   in `to_webvtt()`. Bench after: to_webvtt_srt 16.96→16.50 ms, rank_600 16.27→16.00 ms,
   sync.align_full_film unchanged (~12 ms). Equivalence pinned by tests/test_perf.py (3000
   random cases vs old impl) + 183 subtitle tests pass; full suite 1189 passed.
   Suggested commit: `perf(subtitles): faster per-cue cleaning in the WebVTT conversion`.
4. [x] Security hardening audit (done 2026-12-27): audited — CSRF Origin/Referer check covers
   every POST/PUT/PATCH/DELETE app-wide; session cookie already HttpOnly + SameSite=Lax;
   login has failure lockout (5 → 60 s) and a 0.5 s slow-down; admin default password is
   surfaced via `using_default()` in views/admin API. Missing: response security headers.
   Added `security_headers` after_request in `streamfinder/__init__.py`: nosniff,
   X-Frame-Options SAMEORIGIN, Referrer-Policy strict-origin-when-cross-origin; new test
   `test_security_headers_are_sent_on_every_response`. Suite: 1190 passed.
   Suggested commit: `feat(security): nosniff, frame and referrer policy headers`.
5. [x] Test gaps (done 2026-12-27): property-style tests in `tests/test_matching.py` —
   randomized scene-name round-trip (300 cases: title/year/resolution/source/codec/group all
   survive `parse_release`), `normalize_title` idempotence + `title_similarity` bounds (200
   random pairs), seeders monotonicity (50 random templates, low vs high rank). New e2e in
   `tests/e2e/test_e2e_pages.py`: profiles listed and kept apart per profile via the API, and
   the notification test-send reaching an ntfy sink server (query title/tags + body checked).
   Calendar coverage already existed. Suite: 1195 passed. Note: Playwright's request context
   takes `data=json.dumps(...)` + Content-Type header, not `json=`.
   Suggested commit: `test: randomized matching checks and e2e for profiles and notifications`.
6. [x] Maintainability (done 2026-12-27): `streamfinder/i18n.py` split — new
   `streamfinder/locales/` package (`__init__.py` re-exports, `en.py` EN=532 keys, `cs.py`
   CS=532 keys, comments preserved); i18n.py down to 107 lines with the same public API
   (t(), tmdb_locale(), current_language, plural, js_keys, js_strings...). views.py slimmed
   643→435 lines: new `streamfinder/catalog.py` (232 lines) holds the browse/search layer
   (BROWSE_* constants, browse_filters, browse_page, search_items, card/cards/with_imdb,
   year_of/detail_url/is_released/coming_label); importers updated (api, upcoming, playback,
   subtitle_api, shared, test_coming, test_settings). Suite: 1195 passed.
   Suggested commit: `refactor(i18n): per-locale data files and a catalog module for views`.
7. [x] UX/a11y audit (done 2026-12-27): new `tests/e2e/test_e2e_a11y.py` (6 tests) covers
   landmarks + focus ring, skip link, search combobox, carousel arrows, show episodes and the
   phone tabbar. Fixes: `<main id="main" tabindex="-1">` so the skip link actually moves focus
   (+ `#main:focus{outline:none}`); suggest options get ids and the input gets
   `aria-activedescendant` (plus an empty-list guard in highlight()); fakes gained a
   `/search/multi` answer. Verified live: header nav-links vs tabbar are complementary via the
   760px media query; arrows hide/show correctly at both ends. Suite: 1201 passed.
   Suggested commit: `fix(a11y): skip-link focus, combobox activedescendant and e2e audit`.
8. [x] Docs & versioning sanity (done 2026-12-28): audited — provider list in README matches
   config.py exactly (YTS, EZTV, Pirate Bay, Knaben, Torrents-CSV, Torrentio, SkTorrent);
   every env var in config.py is documented in `.env.example` (`WHISPER_DIR` read in
   library.py/whisper_models.py, `SETTINGS_FILE` meta-config with `.env` default); installers
   reference only `requirements.txt`/`app.py`, no stale paths after the i18n/catalog split;
   windows/ ships control.py, launcher.cs, build-release.ps1 as claimed. Fixed: README version
   example used stale hardcoded digits — now mirrors version.py (`feat:` bumps minor and resets
   patch, other bumps patch, `type!:` bumps major). Suite: 1201 passed (markdown-only change).
   Suggested commit: `docs(readme): version-numbering example matches the counting rule`.

9. [x] Queue empty next fire (done 2026-12-28): queue refreshed with tasks 10–13 below.

10. [x] Dependency & security sweep (done 2026-12-28): pip-audit found PYSEC advisories in
   flask 3.1.1, python-dotenv 1.1.0, requests 2.32.5 — bumped to 3.1.3 / 1.2.5 / 2.34.2 in
   requirements.txt; re-audit clean except pillow 13.0.0 (CVE-2026-137940, transitive via
   ImageIO/pystray/scikit-image, no fixed release yet — re-check next sweep). gunicorn left at
   23.0.0 (latest 27 is a big jump; only bump deliberately later). Suite: 1201 passed.

11. [x] Player e2e smoke (done 2026-12-28): tests/e2e/test_e2e_player.py already covered open/Back,
   fullscreen + versions sheet, phone fit, cs→en switching with seek, audio tracks and the
   keyboard; layer focus-return was asserted there too (activeElement == play-btn after close).
   New test `test_controls_wake_and_idle_and_subtitles_toggle_off_and_on`: video + control bar
   visible, controls go `is-idle` after 3 s and wake on hover, subtitles Off → no <track>,
   then Czech again → exactly one showing track. Suite: 1202 passed. (Note: there is no /watch
   route — the player lives on /movie/<id> and /show/<id> via detail.html.)

12. [x] Search-cache audit (done 2026-12-28): `SearchQuery.cache_key()` in torrents/search.py now
   carries a docstring listing the omitted fields (titles, imdb_id, runtime, season_episodes/
   total_episodes, local_titles, ambiguous, countries) and why they can't disagree between
   identical keys. Bounds confirmed: 15-min TTL per entry + whole-dict clear past 500 entries;
   new hygiene — an expired entry is deleted on the next miss so stale keys don't linger.
   Tests added in tests/test_search.py: same title with a different runtime is one cache hit;
   600 distinct searches keep `len(_cache) <= 501`. Suite: 1204 passed.

13. [x] Provider-failure e2e (done 2026-12-28): new tests/e2e/test_e2e_provider_failover.py —
   a real YTSProvider over two local mirrors: one answers 429 always, one serves YTS-shaped JSON.
   Asserts the busy mirror was asked (and urllib3-retried once), the healthy one answered and was
   promoted to front (`provider.mirrors[0]`), the versions sheet lists the release with a recommended
   pick, no toast/message for the transient failure, and a second search keeps the promoted order.
   Suite: 1205 passed.

Regenerated queue (2026-12-28) — user priority now: **optimization, UX, design**.

14. [x] Perf — home page load (done 2026-12-28): new tests/e2e/test_e2e_perf.py measures in a
   raw Chromium context (no offline stubs): FCP/DCL/load/LCP via paint entries + a buffered
   PerformanceObserver, request count, css/js/img payload sizes, and top-10 resources by bytes;
   results land in `.qwen/tmp/home_perf.txt` for comparison. Baseline: FCP/LCP ≈3.2 s driven by
   the render-blocking cross-origin Google Fonts stylesheet (3142 ms for 2 kb). Fix in
   base.html: preload as=style + `media="print" onload="this.media='all'"` + noscript fallback,
   so FCP waits only on local app.css; display=swap already covers the flash of fallback text.
   Re-measured: **FCP 3220→148 ms, LCP 3220→148 ms**, load 1490 ms (TMDB images now dominate),
   requests 11 / total 34 kb unchanged; metric fixed so css_kb/js_kb strip the `?v=` query string
   before matching. Suite: 1206 passed.

15. [x] UX — loading & empty states (done 2026-12-28): audited every async surface — browse
   load-more is the canonical pattern (disable + "Loading…" → results or "Couldn't load – try
   again"); player has overlay + steps + buffering spinner; suggestions close on short queries
   and self-heal per keystroke. Outliers fixed: live search now sets `aria-busy` on the grid
   while fetching (new CSS rule dims it to 0.55 opacity) and, on failure, shows the shared
   `load_failed` text instead of silently keeping stale results; the notify form's send() shows
   "Loading…" during the round-trip like the login form does. Pinned by new e2e
   `test_search_busy_results_and_failure_states`: slow route → busy appears and clears, fresh
   heading; failing route → retry hint visible; retyping restores both. Suite: 1207 passed.

16. [x] Design — CSS token pass (done 2026-12-28): counted every repeated value in app.css with
   a throwaway script, then folded the duplicates into `:root`: `--radius-sm/-md/-lg` (4/8/12px),
   `--pill` (999px), `--space-2xs/s/m/l` (2/8/12/16px) and a `var(--brand)` fallback for the
   profile badge — 104 declarations replaced, values visually identical. One-offs left alone on
   purpose (gap 10px/14px, radii 3/14/16px, font sizes) rather than force-fitting a scale;
   shadows stay per-component because none repeated enough. Visual gate green: all 157 e2e tests
   (a11y landmarks, phone-fit widths, carousel geometry) plus the full suite — 1207 passed.

17. [x] A11y/UX — keyboard journey + reduced motion (done 2026-12-28): new e2e
   `test_keyboard_journey_home_to_player_and_back` — "/" focuses the header search, typing shows
   suggestions, ArrowDown+Enter opens a film page, Tab reaches #play-btn (asserts the solid 2px
   focus ring), Enter plays, Escape closes and hands focus back. New e2e
   `test_reduced_motion_stills_animations_and_scrolls_instantly` — with the media emulated, the
   carousel arrow scrolls instantly (app.js now picks scrollBy behavior via matchMedia) and nav's
   transition collapses (<1ms; Chromium prints it as "1e-05s", so compare numerically). A
   blanket `@media (prefers-reduced-motion: reduce)` block in app.css pins animation-duration
   0.01ms/iteration 1 + transition-duration for player fades and spinners. Suite: 1209 passed.

Regenerated queue (2026-12-28, second pass) — lens stays **optimization, UX, design**.

18. [x] Perf — self-host the fonts (done 2026-12-28): fetched the Google css2 API CSS with a Chrome
   UA, kept latin + latin-ext per weight → 12 woff2 files in `static/fonts/` (bebas-neue-400,
   onest-400..800); @font-face block with font-display: swap now sits at the top of app.css.
   base.html lost the googleapis/gstatic preconnects, the media=print trick and the noscript line
   (image.tmdb.org preconnect stays). sw.js precache walk gained `("fonts", True)` (?v= mtimes) and
   its dead googleapis/gstatic origin array is gone; conftest's googleapis stub branch went with it.
   Measured: two font `<link rel=preload>`s cost ~50 ms of FCP (the dev server serialises requests,
   so the fonts queue ahead of the render-blocking app.css) — dropped them; final **FCP/LCP 148 ms**,
   matching baseline, requests 14–15 all local, repeat visits lose the cross-origin hop. Suite:
   1209 passed. Server runs live at http://127.0.0.1:5000 for visual checks.
19. [x] Perf — player startup (done 2026-12-28): new e2e `test_player_startup_timing` measures
   click → first playing frame in Chromium (t0 on the button's click, t1 on the video's first
   `playing` event) and writes `.qwen/tmp/player_perf.txt`: total, request count, payload, a
   per-URL timeline with start offsets and a wrapped-fetch log. Baseline chain: POST /api/play
   fires at the click (the hero already cached the version search on page load), then the
   torrent-stats poll, subtitles/find and the stream fetch all go out within ~12 ms and the VTT
   at +23; first picture at 67–147 ms depending on incidental font/poster fetches. Fixed the
   remaining serial part in core.js: the ffprobe and the resume keyframe (each a round trip) now
   run in one Promise.all instead of probe → startConverted → keyframe, so converted resumes save
   a round trip; seek/audio-switch/heal paths keep fetching their own keyframe. Suite: 1210 passed.
20. [x] UX — Media Session API + TV-remote audit (done 2026-12-28): wiring audit found metadata
   (title/poster), play/pause/seek handlers and per-episode nexttrack already in place; closed the
   three gaps — Enter/OK off a control wakes the faded controls (button-focus keeps native
   activation), left/right arrows walk the visible `.controls-row` buttons when one holds focus
   (Down/Up still step in and out), and `updatePositionState()` now runs on every timeupdate so
   the lock-screen scrubber moves while playing. New e2e
   `test_media_session_metadata_and_tv_remote_matrix`: metadata title equals #player-title,
   artwork non-empty, idle→Enter wake, row walk ctl-play↔ctl-back, Enter opens the subs menu,
   Escape closes menu then player with focus back on play-btn. Suite: 1211 passed.
21. [x] Design — screenshot baselines + shadow tokens (done 2026-12-28): e2e
   `test_screenshot_baselines_for_visual_diffs` captures home/suggest/search/movie into
   `.qwen/tmp/screens/*.png` (full-page, fonts loaded, mouse parked at 0,0; asserts >10 kB each).
   Shadow tokens now on `:root`: `--shadow-pop` (dropdowns/menus), `--shadow-toast`,
   `--shadow-sheet`; the four raw duplicates replaced. Hover/focus audit: menu lists unified at
   `rgba(255,255,255,0.08)` hover — `.subs-option`, `.episodes-menu-item` and `.version` all match,
   each gaining a `:focus-visible` pair so keyboard shows the same level; `.chip`, `.choice`
   paired too (`.episode`/`.filter-pill` already had `:focus-within`). Suite: 1212 passed.
   Suggested commit: `feat(design): screenshot baselines, shadow tokens and hover/focus parity`.

Regenerated queue (2026-12-28, third pass) — lens stays **optimization, UX, design**, fed by
premium-app research: designmd.cc/benchmarks/netflix (measured Netflix palette/type/space/radius),
atlassian.design/foundations/elevation (sunken→overlay levels), techlearningpro Netflix frontend
case study (scroll-snap rows, border-color hovers, LCP hero).

22. [x] Perf — LCP hero as `<img>` (done 2026-12-28): already compliant — home.html/detail.html
   ship `<img class="hero-backdrop" fetchpriority="high">` with srcset/sizes="100vw" and
   object-fit: cover; posters lazy-load with width/height reserved (_macros.html). Nothing to
   change; perf e2e stays the gate if the hero ever regresses.
23. [x] Design — motion timing tokens (done 2026-12-28): `--dur-fast: 150ms` (press/hover
   feedback), `--dur: 200ms` (standard UI), `--dur-slow: 300ms` (nav fade), `--ease-out:
   cubic-bezier(0.16, 1, 0.3, 1)` on `:root`; nav-links/search, row-arrow, poster, chips,
   episodes, play-badge, btn/icon-btn/tool-btn transitions folded onto them. Suite: 1212 passed.

Premium design pass (user-driven, 2026-12-28) — sources: rune.codes micro-interactions guide
(hover 150–200 ms, press <100 ms feel via 150 ms, card lift = translateY(-4px)+scale(1.04)+40px
blur shadow in 200 ms, button press scale(0.97), shimmer 200%-wide sweep at 1.5 s), mediaplus
12-patterns (glass only on overlays/sticky nav: translucency + 1px white border 20–40% opacity +
backdrop-filter blur; dark-first tokens surface-1/2; desaturate brand 10–15% in dark), muz.li
dark-mode collection (near-black canvas → lighter card layer → soft glow hover; off-white type).
Implemented in app.css: glass nav (`rgba(20,20,20,0.85)` + blur(12px) + 1px rgba(255,255,255,0.2)
bottom edge when solid), poster hover lift+glow (translateY(-4px) scale(1.04) + img shadow),
btn/icon-btn/tool-btn :active scale(0.97), shimmer keyframes on .poster img/.episode-thumb/
.suggest-item img placeholders. Reduced-motion block still authoritative (shimmer goes static).
24. [x] Design — surface elevation ladder (done 2026-12-28): tokens extended Atlassian-style —
   new `--shadow-raised: 0 6px 18px rgba(0,0,0,0.45)` for in-page dropdowns/menus (now on
   `.player-menu`), `--shadow-sheet` renamed `--shadow-overlay` (sheets pair with their
   `.sheet-backdrop` scrim), `--shadow-pop` kept for layers hanging off the sticky nav
   (`.suggest`), `--shadow-toast` unchanged; every step up sits on a lighter --surface-N.
   Z-index scale documented in a comment next to `:root`: -2/-1 hero backdrop+scrim · 1 badges/
   menu heads/messages · 2 arrows/controls/status/toast · 3 open player menus · 30 nav ·
   40 suggest+tabbar · 50 player · 60 sheets · 100 skip link. Suite: 1212 passed.
   Suggested commit: `feat(design): elevation ladder tokens and a documented z-index scale`.
25. [x] Test — dedicated files for `playback.py`, `lan.py`, `api_helpers.py`, `config.py` (survey D13:
   no focused test file each); start with playback's retry/sleep logic since task-5 perf work
   touched it.

When every box is ticked again, regenerate this list from fresh findings and keep numbering up.

## Findings log (append per fire)

- 2026-12-27: baseline green. `TorrentSearcher.search()` uses `wait(futures, timeout=15)`;
  pending futures are NOT cancelled — they keep occupying the 16-worker pool. Cache key
  omits runtime/local_titles/ambiguous/countries but those derive from title+media_type.
- 2026-12-27 (task 5): `notify.send()` puts title/tags in the ntfy URL query params (header
  encoding), body is the text; `/api/notify` POST ends with `notify_status()`. Profiles:
  default profile has id "", others under `data.<id>` + `profiles.<id>`; default name falls
  back to i18n "Home" (en). Next big item: split `i18n.py` (task 6) — locale data lives in
  two big dicts (~600 lines each) with the `t()`/`tmdb_locale()` API on top.
- 2026-12-27 (task 6): i18n split done via a throwaway ast script (deleted after); locale
  dicts kept their inline section comments. `views.py` seam: the browse/search layer was the
  natural extract — api.py already imported it alongside `season_episodes` (which stayed).
  Ruff auto-fix (`--fix`) reorders the new import groups; run it before pytest. Next: task 7,
  UX/a11y Playwright audit on home/show/player.
- 2026-12-27 (task 7): a11y baseline was already strong — skip link, sr-only labels,
  aria-current/pressed/selected, global :focus-visible ring, player layers with inert + focus
  return (core.js `layers`), combobox role on the nav search. Gaps fixed: main wasn't focusable
  (skip link only scrolled), suggestions lacked option ids/aria-activedescendant, highlight()
  crashed on an empty list (`(index+len) % len` with len 0). Playwright API notes:
  `wait_for_function(expr, arg=...)` is keyword-only; `page.set_viewport_size()` works through
  the conftest Page wrapper. Carousel geometry at 700px: row-track columns are 31vw, gutter
  clamp(16px,4vw,60px) — three posters overflow by ~20px, enough to exercise both arrows.
  Next: task 8, docs & versioning sanity.
- 2026-12-28 (task 9): queue regenerated — tasks 10–13 (dependency sweep, player e2e smoke,
  search-cache audit, provider-failure e2e). State at refresh: all of tasks 1–8 ticked, suite at
  1201 passed. Next fire starts at task 10; when the queue empties again, regenerate from fresh
  findings instead of re-using these ideas.
- 2026-12-28 (task 10): pip-audit usage that works here: `py -m pip_audit -r requirements.txt
  -r requirements-dev.txt --progress-spinner off` (plain env audit errors on `--disable-pip`
  without `-r`). pillow shows up only as a transitive dep (ImageIO/pystray/scikit-image);
  13.0.0 is the newest release, so CVE-2026-137940 has nothing to bump to yet — re-check on the
  next sweep and only pin pillow in requirements.txt if a fixed version ships. pytest run took
  107 s this time (was ~86–90 s) after the dependency bumps; still well under two minutes.
  Next fire starts at task 11 (player e2e smoke).
- 2026-12-28 (task 11): the player already had a solid e2e file — check what exists before
  writing new tests; extend rather than duplicate. Player id facts: controls fade via the
  `is-idle` class on #player (3 s timer in controls.js wakeControls); subs menu's first option
  is labelled "Off" (en) / "Vypnuto" (cs); recommended rows are named by language ("Czech",
  "English") because settings.primary defaults to the first of subtitle_defaults. Next fire
  starts at task 12 (search-cache audit).
- 2026-12-28 (task 12): the torrent result cache is `TorrentSearcher._cache` (dict of
  key -> (expiry, result)) in torrents/search.py — not the LRU class; bounds come from the TTL
  check plus a coarse `len > 500: clear()`. Existing tests to extend live in tests/test_search.py
  with its own FakeProvider/`searcher` fixture and QUERY constant; time travel there is done by
  monkeypatching `search_module.time.monotonic`. Last queue task left: 13 (provider-failure e2e).
- 2026-12-28 (task 13): failover facts — `Provider.request()` walks `self.mirrors` in order;
  the requests `Retry(total=1, status_forcelist=[429,...])` retries a GET once (0.3 s backoff)
  before the provider moves to the next mirror, then promotes the winner to the front. e2e tests
  can reuse helpers across files (`from .test_e2e_player import start_movie, wait_playing`) and
  reach services via the `app_server` fixture (`app_server["services"]`). User set the priority
  on 2026-12-28: optimization, UX, design — tasks 14–17 follow it; keep that lens when the queue
  is regenerated again. Next fire starts at task 14 (home page load perf).
- 2026-12-28 (task 14): perf-e2e facts worth keeping — run this test in a raw context on purpose
  (real Google Fonts + TMDB) so payload numbers mean something; `performance.getEntriesByType`
  URLs carry `?v=` versioning, so suffix matching needs `.split("?")[0]`. Cross-origin resources
  report transferSize 0 but duration is still meaningful — the hero backdrop at ~1.4–3.5 s is
  network variance, not app weight. The async-font pattern (preload + media swap + noscript) cut
  FCP by >20×; if fonts are ever self-hosted, drop the googleapis preconnect but keep gstatic.
  Next fire starts at task 15 (UX loading & empty states).
- 2026-12-28 (task 15): shared busy/failure vocabulary is i18n keys `loading` ("Loading…") and
  `load_failed` ("Couldn't load – try again", cs "Nepodařilo se načíst – zkusit znovu") — reuse
  them for new async UI instead of new strings. Playwright route tricks used here: page-level
  `page.route("**/api/search*", handler)` takes precedence over the conftest context routes, and
  handlers registered later win, so slow-then-fail sequences work by unrouting in between; a
  blocking `time.sleep` inside a sync handler is a clean way to simulate latency. Note: when
  inserting a test above a parametrized one, keep the decorator adjacent to its def or pytest
  attaches it to the wrong function. Next fire starts at task 16 (CSS token pass).
- 2026-12-28 (task 16): counting CSS values first paid off — a collections.Counter script over
  app.css showed exactly which repeats were worth tokens (radius/gap families) and which weren't
  (shadows, one-off radii). Replace with the *full* declaration incl. trailing `;` so multi-value
  rules like `border-radius: 12px 12px 0 0` keep their extra corners untouched. New tokens live
  next to `--radius` in `:root`; reuse them (don't add new ones) when styling future components.
  Next fire starts at task 17 (keyboard journey + reduced motion).
- 2026-12-28 (task 17): keyboard-journey recipe that worked: `page.keyboard.press("/")` focuses
  the header search (the app's own shortcut), Enter on a suggestion navigates, then Tab-loop until
  `activeElement.id == 'play-btn'`, and one Escape closes the player with focus returned — the
  player's keydown handler in controls.js owns Escape (sheet → menus → player). Reduced-motion
  facts: `page.emulate_media(reduced_motion="reduce")` flips matchMedia live, so JS can branch on
  it per action; computed transitionDuration prints as "1e-05s" in Chromium — parse floats, don't
  compare strings. All of tasks 14–17 are now ticked: regenerate the queue next fire (tasks 18+,
  keep numbering up) from fresh findings with the optimization/UX/design lens. Next fire starts
  at the queue regeneration.
- 2026-12-28 (queue regen): tasks 14–17 all ticked; new pass 18–21 above. Facts that shaped it:
  the perf e2e pattern (raw context + baseline file in `.qwen/tmp/`) proved itself and is reused
  by task 19; base.html still pulls fonts from googleapis/gstatic despite preconnects — task 18
  self-hosts them. e2e helpers for reuse: `start_movie`/`start_show`/`wait_playing` in
  test_e2e_player.py, `_new_page(browser, base_url, request, viewport)` in conftest, and
  `page.emulate_media(...)` for preference flips mid-test. Next fire starts at task 18
  (self-host the fonts).
- 2026-12-28 (task 18): self-hosting recipe — the css2 API with a Chrome UA returns one block per
  weight × subset; latin + latin-ext cover both UI languages (Czech diacritics live in latin-ext),
  so skip cyrillic/vietnamese/math blocks. Two URL traps: preload `href` must use plain url_for() —
  asset()'s `?v=` turns it into a different resource than the CSS url() and the file downloads twice;
  and preloading font files against the serialising dev server pushed FCP 148→~200 ms, so no font
  preloads. sw.js's SHELL is built by walking the css/js/icons folders in __init__.py's
  service_worker(); new static folders need adding to that tuple. Throwaway scripts for this lived
  in `.qwen/tmp/` (gf_fetch.py wrote the @font-face block into gf_faces.css). Dev server: background
  `py app.py` → http://127.0.0.1:5000 (HOST/PORT from config/.env); user wants it running for real-time
  checks. Next fire starts at task 19 (player startup perf).
- 2026-12-28 (task 19): player-startup facts — refreshHero() calls findVersions(target) during page
  load, so a Play click never waits for the search; the click chain is /api/play → torrent-stats
  poll + subtitles/find + video-src fetch in parallel → VTT. For exact ordering, wrap window.fetch
  in the test and log `performance.now()` offsets — resource entries alone don't show call order,
  and video stream entries report tiny durations (they end when the first chunk lands).
  startConverted now takes an optional third arg `prefetchedKeyframe` (play() passes what its
  Promise.all fetched; seekTo/switchAudio/healConverted omit it and fetch their own). Static JS/CSS
  edits reach the running dev server on refresh — only Python changes need a restart. Next fire
  starts at task 20 (Media Session API + TV-remote key matrix audit).
- 2026-12-28 (task 20): TV-keyboard facts — "enter" is not in the actions map, so the old
  `if (!actions[key]) return` swallowed OK before any wake logic; the fix branches inside that
  miss and skips preventDefault when a button holds focus, or native activation never fires.
  Chromium has no native arrow-focus movement between buttons, so the row walk (filter
  `.controls-row button` by `!disabled && offsetParent`) is app code; seek itself keeps its own
  stopPropagation keydown handler, so it never reaches the document one. The ArrowDown-into-row
  special case only fires while `is-idle`, which the Enter wake just cleared — wait for the fade
  again in tests. Media Session positionState has no readable getter in Chromium; verify via the
  timeupdate wiring instead. Next fire starts at task 21 (screenshot baselines + shadow tokens).
- 2026-12-28 (task 21): the shadow/hover work was already half-done as uncommitted changes from an
  earlier fire — check `git diff` before rewriting. Menu-list hover level is now one value,
  `rgba(255,255,255,0.08)`, shared by `.subs-option`, `.episodes-menu-item`, `.version`; global
  ring stays `outline: 2px solid #fff` on `:focus-visible` (app.css ~line 210). Research sources
  for the queue regen: designmd.cc/benchmarks/netflix gives measured Netflix values (palette
  #e50914/#232323/#2d2d2d, 4px base spacing, radius ≤8px on containers, shadowless depth via
  color/opacity/z-index, 0.2s ease transitions); atlassian.design/foundations/elevation gives the
  sunken→default→raised→overlay ladder where only raised/overlay carry shadows and dark mode makes
  higher elevations *lighter* surfaces; techlearningpro case study adds scroll-snap rows
  (`scroll-snap-type: x mandatory` — app uses proximity), border-color hover transitions instead
  of box-shadow (a shadow change stalled composite on some STB chipsets), `content-visibility:
  auto` for off-screen rows, and `<img>` heroes with fetchpriority for LCP. Suite at 1212.
  Next fire starts at task 22 (LCP hero as <img>).
- 2026-12-28 (premium pass): the numbers worth reusing came from rune.codes (durations ladder:
  press <100 ms feel / hover 150–200 ms / state transitions 300–400 ms; card lift translateY(-4px)
  + scale(1.04); shimmer background-size 200% at 1.5 s ease-in-out) and mediaplus (glass recipe:
  translucency + 1px white border at 20–40% opacity + backdrop-filter blur, confined to overlays
  and sticky nav; desaturate brand accents 10–15% in dark mode — NOT yet applied to --brand).
  CSS order trap: a later `.episode-thumb { background: … }` shorthand would wipe an earlier
  shimmer rule's background-image, so the shimmer block sits AFTER all three placeholder defs.
  Hero was already `<img fetchpriority="high">` — task 22 verified without changes. Static JS/CSS
  edits reach the running dev server on refresh. Next fire starts at task 24 (elevation ladder).
- 2026-12-28 (Rudy pass): user picked https://zombiera.net:8443 (Little Rudy AI site) as the visual
  reference; measured it live — body #F6F6F3 on #15181D text, Geist, **h1 90px @ weight 640**,
  buttons/cards at radius 0 / no shadow, solid teal rgb(14,106,110), full-bleed alternating bands,
  two-tone play CTA (dark square icon chip on a white label block). Folded into app.css: ten static
  Onest weights collapsed into two *variable* faces (`font-weight: 100 900`, one file per subset) —
  4 font files total now, arbitrary mid-weights available (verified live: `document.fonts.check('640
  16px Onest')` → true; hero renders 86.4px @800). Two-tone CTA rule `.btn-play .icon` (1.5em chip,
  padding 0.32em, radius 2px, bg #141414) + hero-title clamp pushed to 5.6rem max. Variable-font
  recipe: css2 API with `family=Onest:wght@100..900`; delete old static files only after the CSS
  rewrite or sw.js precache breaks. Next fire starts at task 25 (dedicated module tests).
- 2026-12-28 (pills): user flagged the AI/sync status pills overlapping the captions — they were
  bottom-center (`left:50%; bottom:28px`, lifting above controls when visible). Now a compact
  top-right pill aligned with the player's top bar row (16px pad + 44px buttons → pill top 25px;
  ≤760px block: 19px; landscape-phone block: 17px). `#sync-status` stacks below at +34px because a
  translated track syncs while its windows stream (both visible at once). The sentence moved to a
  clipped span (screen-reader only via role=status) plus a hover `title` set in JS
  (updateAiStatus / showSyncStatus); badge + pulsing dots are all that shows. New e2e
  `test_status_pills_sit_in_the_top_right_corner` drives the real sync-by-audio flow and checks
  geometry, clipping and title; screenshot in `.qwen/tmp/screens/player-status.png`. Suite 1213.
  Next fire starts at task 25 (dedicated module tests).
- 2026-12-28 (task 25): dedicated module tests added. New `tests/test_playback.py` (26 tests:
  search_query free-text/tmdb paths, quality/saver/hevc rules, season-count + runtime fallback
  chains, `_search_titles` diacritic handling — "Hra o trůny" → "Hra o truny" — namesake flagging;
  /play retry ladder with patched `time.sleep`: one sleep on recover (`[2]`), three on exhaustion
  (`[2,2,2]`→422), empty result → 504 retry token, extra-trackers `&tr=` URL encoding, file_index
  override, natural-sort order of the files list (720p before 1080p), public-URL switching,
  preload warm-up thread, probe/keyframe/transcode routes incl. ffprobe-timeout fallbacks and
  TranscoderBusy→503, torrent-stats int truncation, torrent-stop drop/offline/404). New
  `tests/test_api_helpers.py` (as_int/as_float/parse_media_type/id_list/json_body incl. the
  abort-with-Response shape where `.code` is None so assert `.response.status_code`;
  torrserver_error ts_* mapping + raw-key fallback for unknown codes; torrent_file variants;
  HASH_RE lowercase-only). `tests/test_settings.py` grew _env_bool/_env_list edge cases,
  SECRET_SETTINGS hasattr check and both lan_ip branches (conftest's no_internet forces the
  OSError fallback by default; monkeypatching socket.connect+getsockname exercises the happy
  path). Fixtures mirror test_routes.py locally (no cross-test imports exist in this repo).
  Suite 1280 passed (~118s). Queue fully ticked — regenerate below with tasks 26+.

Regenerated queue (all boxes were ticked):

26. Perf — desaturate `--brand` (#e5383b) by ~10-15% for large-area use (hero meta rows, tab
   bar accents) while keeping CTAs vivid; verify contrast of white-on-brand text stays ≥4.5.
27. Perf — `content-visibility: auto` (+ `contain-intrinsic-size`) on off-screen catalog rows
   and their cards to cut first-paint layout work on long home/browse pages.
28. UX — scroll-snap rows: move proximity → mandatory where rows align to card widths, keeping
   keyboard/home-end edge behavior tested in e2e.
29. Build — minify CSS/JS for release builds (a small py/build step writing static/*.min plus a
   VERSION stamp), wired so sw.js precache keeps working.
30. Test — extend the pills e2e matrix: assert pill overlap-free geometry at 760px and landscape
   breakpoints via viewport resize, not just the desktop case.