# Move mentor meetings off `/old/meetings/` (issue #1668)

Status: **done, released to prod 2026-11-30 (`2f461261`).** Written 2026-11-30 from `main` at `caff4529`. Issue: https://github.com/WeAllCode/website/issues/1668.

**Rules (Ali's, carried from `docs/plans/onboarding-redesign.md`). These override anything below:**

- Releases need Ali's explicit OK. Ask through AskUserQuestion before running the plan, before pushing, before merging, and before each release (staging, then prod). Never push, merge or release without it.
- **Never send any email** in local runs, staging or prod checks. Local servers run with `EMAIL_BACKEND=anymail.backends.test.EmailBackend` and `RESEND_API_KEY=` (empty). Anything that needs an email to prove itself gets a Django test with `mail.outbox`. On staging and prod: page loads only, no form submits, never open an `/announce/` URL.

## Goal and done

**User story (volunteer).** As a volunteer who gets a meeting link (in the welcome email, the announcement email, a calendar invite or a bookmark), I want it to open the meeting at a normal address, and any old `/old/meetings/…` link I already have to keep working, so that I can find and attend the meeting.

**User story (maintainer).** As the maintainer, I want mentor meetings served at `/meetings/`, next to `/classes/` and `/mentors/`, so that `/old/` is only a redirect shim and nothing new is built on it.

**Acceptance criteria.**

1. **New home.** The meeting list is at `/meetings/`, and each meeting's pages are at `/meetings/<pk>/`, `/meetings/<pk>/attend/`, `/meetings/<pk>/announce/`, `/meetings/<pk>/register/` and `/meetings/<pk>/calendar/`. URL names stay the same (`meetings`, `meeting-detail`, `meeting-attend-start`, `meeting-announce`, `meeting-register`, `meeting-calendar`), so every `reverse()`, `{% url %}` and `get_absolute_url()` caller moves with no edit.
2. **Old links redirect permanently.** `GET /old/meetings/`, `/old/meetings/<pk>/`, `/old/meetings/<pk>/attend/`, `/old/meetings/<pk>/register/` and `/old/meetings/<pk>/calendar/` answer **301** to the same page under `/meetings/`, with the query string kept (`?utm_source=x` survives). They never redirect off-site: the target is built with `reverse()` from the URL name and the integer `pk`.
3. **No legacy announce route.** `/old/meetings/<pk>/announce/` is **404**. It is a staff-only GET that sends email, nothing outside the site links to it, and a second path into it buys nothing.
4. **Emails and calendars use the new URL.** `Meeting.get_absolute_url()`, `get_sign_up_url()` and `get_calendar_url()` (`coderdojochi/models/meeting.py:89-96`) return `/meetings/…`. That covers the `welcome_mentor` email (`coderdojochi/views/welcome.py:61-66`), the announcement email's `meeting_url`, the confirmation email, the `.ics` `URL` field (`coderdojochi/views/calendar.py:53`), the account home and the Django admin "View on site".
5. **Legacy `?next=` still works.** `/account/?next=/old/meetings/<pk>/` and `?next=/old/meetings/<pk>/register/` (old bookmarks, old login links) still store a `meeting` intent for `<pk>`, exactly as `/meetings/<pk>/` does (onboarding-redesign criterion 11).
6. **robots.txt.** Disallows `/meetings/*/attend/`, and keeps `/old/meetings/*/attend/` so crawlers don't fetch the old start URL either.
7. **Scanner defenses let it through.** `/meetings/` and `/old/meetings/` are in `docs/plans/scanner-must-pass-paths.txt` with their statuses (200 and 301), so `infra/vm/test-caddy-probes.sh` and `infra/vm/check-edge-blocks.sh` check them.
8. Full test suite, `uv run ruff check .`, `uv run ruff format --check .` and `pre-commit run --all-files` pass. Every criterion has a test with a recorded mutation (Proof).

**Out of scope.** The meeting pages' content, CSS or copy. The `/admin/meetings/<id>/check-in/` staff URL (already not under `/old/`). Making `meeting_announce` POST-only (a real issue, not this one: file it as a follow-up). Removing the `/old/meetings/` redirects (keep them; they cost nothing). Editing the historical plans that mention `/old/meetings/` (`frontend-rewrite.md`, `onboarding-redesign.md`): they record what was true then.

## Read first

| File | Lines | Why |
| --- | --- | --- |
| `coderdojochi/urls.py` | 42-94 | The `old/` → `meetings/` block being moved. Six routes, six names. |
| `coderdojochi/urls.py` | 172-255 | The `classes/` block: the shape to copy for the new `meetings/` block (comments, `StartView` start route). |
| `coderdojochi/urls.py` | 180-184 | Existing `RedirectView.as_view(pattern_name=…)` use to copy. |
| `coderdojochi/urls.py` | 318-319 | `# Meetings` / `urlpatterns += []`: the empty placeholder where the new block goes. |
| `coderdojochi/models/meeting.py` | 89-96 | `get_absolute_url`, `get_sign_up_url`, `get_calendar_url` all `reverse()` by name: no edit needed. |
| `coderdojochi/onboarding/intent.py` | 45-51, 158-178 | `LEGACY_URL_KINDS` and `intent_from_legacy_next`: it `resolve()`s the `next` path and looks up the **URL name**. Once `/old/meetings/<pk>/` resolves to a redirect route with a new name, the name must be in this dict or criterion 5 breaks. |
| `coderdojochi/views/public/robots.py` | 1-20 | `DISALLOWED_PATHS`. |
| `coderdojochi/tests/test_onboarding_followups.py` | 106-132 | `RobotsTxtTest` (decorator at 106): the path list to extend. |
| `coderdojochi/tests/test_onboarding_intent.py` | 100-150 | `LegacyNextTest`: the converter tests that use `/old/meetings/1/` and `/old/meetings/9/register/`. They must keep passing unchanged (they prove criterion 5) and gain `/meetings/` twins inside the same class, using its `convert()`. Don't reuse this file's `make_meeting` elsewhere: it sets no dates or `is_public`. |
| `coderdojochi/tests/test_onboarding_links.py` | 26-35 | The meeting builder to copy (dates, `is_public`, `MeetingType`, `Location`; there's no `MeetingFactory`). |
| `coderdojochi/tests/test_calendar_view.py` | whole file | `_event()` parses the `.ics` with icalendar. Reuse it to assert the event `URL`. |
| `coderdojochi/views/meetings.py` | 55-67 | `MeetingDetailView`: a meeting that isn't `is_active` (and `is_public` for anonymous users) redirects to `/meetings/`. Tests and staging checks must use a public, active meeting. |
| `coderdojochi/onboarding/start.py` | 72 | Anonymous start → `account_signup` (not login). |
| `coderdojochi/middleware.py` | 15-45 | Cache headers. Non-200 responses are always stamped private, so the 301s are never edge-cached; meeting views aren't in `PUBLIC_CACHE_VIEW_NAMES`. Nothing to change. |
| `infra/terraform/cache.tf` | 18 | The Cloudflare cache rule: everything outside `/admin/`, `/dj-admin/`, `/account/` is eligible, so the redirects stay uncached only because of the middleware above. Nothing to change. |
| `infra/terraform/waf.tf`, `infra/vm/Caddyfile:40-41` | — | Probe blocks. Checked: no rule matches `/meetings/` or `/old/meetings/`. Nothing to change. |
| `docs/plans/scanner-must-pass-paths.txt` | 1-4 | Header explains the format (`<path> <status>`) and who reads it. |

Django docs: `RedirectView` (https://docs.djangoproject.com/en/5.2/ref/class-based-views/base/#redirectview), the `pattern_name`, `permanent` and `query_string` attributes. With `pattern_name`, it calls `reverse(pattern_name, args=args, kwargs=kwargs)` with the captured `pk`, so the target is always our own URL.

Checked and needing no change: no template, email or Python file hard-codes `/old/meetings/` (only `urls.py`, `robots.py` and two tests); no nav or sitemap entry points at meetings (`weallcode/views/sitemap.py`); no other route uses the `/meetings/` prefix (`weallcode/urls.py`, `accounts/urls.py`).

## Tasks

All five tasks own different files and can be **written in parallel**: the URL names they share are fixed here. Their tests depend on each other (T1's proof is T4's file; the intent tests need T1 and T2 together), so **sub-agents don't run the Proof commands**; they only check their own file imports and lints clean (`uv run ruff check <file>`). The lead runs every Proof command after all five land.

**Names fixed by this plan.** New routes keep the current names. Legacy routes are named `legacy-meetings`, `legacy-meeting-detail`, `legacy-meeting-attend-start`, `legacy-meeting-register`, `legacy-meeting-calendar`.

### T1. Move the routes and add the redirects — `coderdojochi/urls.py`

- Cut the six routes out of the `old/` → `meetings/` include (lines 42-94) and put them, unchanged (same views, same names, same `StartView.as_view(kind="meeting", role="mentor")`), into a new `path("meetings/", include([...]))` at the `# Meetings` placeholder (lines 318-319). Fix the stale comments to the real paths (`# /meetings/ID/register/`, not `sign-up`).
- In the `old/` block, replace the routes with five `RedirectView.as_view(pattern_name=<new name>, permanent=True, query_string=True)` routes, same path converters (`<int:pk>`), named as above. No announce route.
- Copy: `coderdojochi/urls.py:180-184` for `RedirectView`; `coderdojochi/urls.py:174-255` for the block shape.
- Pitfalls: `<int:pk>` must stay `int` (an `str` converter would let anything through to `reverse`). Don't use `url=` with `%(pk)s` interpolation; use `pattern_name`. `RedirectView` also answers POST with the 301 (browsers then GET), so a stale `/old/meetings/<pk>/register/` form lands on the register confirmation page; that's acceptable, the user clicks again. Leave `/admin/meetings/` alone.
- Proof: `DJANGO_SETTINGS_MODULE=coderdojochi.test_settings uv run python manage.py test coderdojochi.tests.test_meeting_urls` (T4's file).

### T2. Accept legacy names in the `?next=` converter — `coderdojochi/onboarding/intent.py`

- Add `"legacy-meeting-detail": "meeting"` and `"legacy-meeting-register": "meeting"` to `LEGACY_URL_KINDS` (lines 46-51), with a one-line comment: the old `/old/meetings/` URLs resolve to redirect routes.
- Pitfall: don't add `legacy-meeting-attend-start` or `legacy-meeting-calendar`; the current dict doesn't accept the new-path equivalents either. Behaviour must match today's exactly.
- Proof: `… manage.py test coderdojochi.tests.test_onboarding_intent`.

### T3. robots.txt — `coderdojochi/views/public/robots.py`

- Add `"/meetings/*/attend/"` to `DISALLOWED_PATHS` next to the class start paths; keep `"/old/meetings/*/attend/"`.
- Proof: `… manage.py test coderdojochi.tests.test_onboarding_followups.RobotsTxtTest`.

### T4. Tests — `coderdojochi/tests/test_meeting_urls.py` (new), `coderdojochi/tests/test_onboarding_intent.py`, `coderdojochi/tests/test_onboarding_followups.py`

- New `test_meeting_urls.py`, one class `MeetingUrlsTest(TestCase)` with `@override_settings(SECURE_SSL_REDIRECT=False)` (as `test_onboarding_followups.py:106`), one public, active meeting built as in `test_onboarding_links.py:26-35`:
  - `test_new_paths`: `reverse()` of each of the six names returns exactly `/meetings/`, `/meetings/<pk>/`, `…/attend/`, `…/announce/`, `…/register/`, `…/calendar/`; `meeting.get_absolute_url()`, `get_sign_up_url()`, `get_calendar_url()` equal `/meetings/<pk>/`, `/meetings/<pk>/register/`, `/meetings/<pk>/calendar/`.
  - `test_meeting_pages_load`: anonymous GET `/meetings/` and `/meetings/<pk>/` → 200; `/meetings/<pk>/calendar/` → 200, and with `_event()` from `test_calendar_view.py` (import or copy it) `str(event["URL"]) == f"{settings.SITE_URL}/meetings/{pk}/"`.
  - `test_legacy_paths_redirect` (subTest per path): `/old/meetings/?utm_source=x` → 301, `Location == "/meetings/?utm_source=x"`; same for `<pk>/`, `<pk>/attend/`, `<pk>/register/`, `<pk>/calendar/`, each to its own new path. Plus `/old/meetings/abc/` → 404.
  - `test_legacy_announce_is_gone`: staff GET `/old/meetings/<pk>/announce/` → 404, `len(mail.outbox) == 0`.
  - `test_legacy_redirect_keeps_next_on_site`: `/old/meetings/<pk>/?next=https://evil.example/` → 301; `urlsplit(Location).netloc == ""` and `.path == f"/meetings/{pk}/"` (Django carries the query raw). No view under `/meetings/` reads `next` (onboarding-redesign criterion 1), so carrying it is safe; the test pins that the target itself is ours.
- `test_onboarding_intent.py`: leave the two `/old/meetings/` cases untouched; inside `LegacyNextTest` add `test_new_meeting_path_has_no_role` (`/meetings/1/`) and `test_new_meeting_register_resolves_to_the_meeting` (`/meetings/9/register/`) beside them, same asserts.
- `test_onboarding_followups.py` `RobotsTxtTest.test_robots_txt`: add `"/meetings/*/attend/"` to the path tuple.
- Pitfall: no test may send real email; `mail.outbox` only. Build users with `first_name` as the other tests do.
- Proof: the three test modules pass.

### T5. Must-pass paths — `docs/plans/scanner-must-pass-paths.txt`

- Add `/meetings/ 200` and `/old/meetings/ 301`. Add a line to the header saying these two were added for #1668 and their statuses are from the local test client until checked on prod (the lead updates it after the prod release).
- Pitfall: `check-edge-blocks.sh` against **prod** will flag both lines until this ships (`/meetings/` is 404 and `/old/meetings/` is 200 today). Run it against prod only after the prod release.
- Proof (lead, required, local): `bash infra/vm/test-caddy-probes.sh` (Caddy is installed at `/opt/homebrew/bin/caddy`; it passes 18/18 today). CI's `infra` job does not run it.

## Checkpoints

One checkpoint: the change is small and only works as a whole.

**CP1 — meetings at `/meetings/`, old links redirect.** Tasks T1-T5 in parallel. Check: the full suite, lint, the grep and the manual run below (How to run it, Proof). Commit, then write the result and evidence into Progress.

**Release (after CP1, each step only on Ali's OK through AskUserQuestion).** Push the branch and open the PR; on CI green, ask to release to staging (`CLOUDSDK_ACTIVE_CONFIG_NAME=wac infra/vm/release.sh --target staging <branch>`); staging checks, page loads only (curl with basic auth, never print credentials): `/meetings/` 200, a public, active meeting `/meetings/<pk>/` 200 (an inactive or private one 302s to `/meetings/`), `/old/meetings/` and `/old/meetings/<pk>/` 301 to `/meetings/…`, `/old/meetings/<pk>/attend/` → 301 → `/meetings/<pk>/attend/` → `/account/signup/`, `/robots.txt` lists both attend paths. Then ask to merge (squash) and release to prod; record the previous prod SHA and its rollback command (`infra/vm/release.sh --target prod --force <sha>`). Prod checks: the same page loads, plus `infra/vm/check-edge-blocks.sh --must-pass-only https://www.weallcode.org`. Write both into Progress.

**Rollback caveat (accepted).** Browsers cache a 301 indefinitely. After a prod rollback, anyone who already followed `/old/meetings/…` → `/meetings/…` would get a 404 from the old code until their cache clears. Accepted: meeting traffic is low and a rollback is unlikely for a URL-only change. If Ali prefers zero risk, ship with `permanent=False` (302) and flip to 301 in a follow-up after a week; ask him in the "run the plan" question.

## How to run it

Read the whole plan before you start. Run it as the lead: you write no code. At the start of CP1, give every task to its own sub-agent, all at once. Each brief names its task, its files and only those, the bar to meet (the task's text and its Proof command), and the report format: files changed, the command run and its last lines of output, anything not done. Tell each sub-agent not to run git and not to send email. T5 leaves nothing to judge and may use a smaller model; T1-T4 use the default.

You alone run the checkpoint's check, commit, and write the result into this plan. If something comes up that isn't in the plan, write it into the plan before anyone builds it. After the checkpoint, if your context window is half full, write what is next into Progress and stop; a fresh session continues from this plan.

Work on a branch off `main` (`claude/meetings-url-move` or the worktree's branch). Commit message ends with the attribution line the session gives you.

## Proof

| # | Test | One-line mutation that must make it fail |
| --- | --- | --- |
Labels are Django dotted labels under `coderdojochi.tests.`.

| # | Test | One-line mutation that must make it fail |
| --- | --- | --- |
| 1 | `test_meeting_urls.MeetingUrlsTest.test_new_paths` | In `urls.py`, change the new block's `path("meetings/", …)` to `path("meetings2/", …)` |
| 2 | `test_meeting_urls.MeetingUrlsTest.test_legacy_paths_redirect` | In one legacy route, set `permanent=False` (302); then separately `query_string=False`; then point `legacy-meeting-calendar`'s `pattern_name` at `meeting-detail`; then change one legacy `<int:pk>` to `<str:pk>` (the `abc` case) |
| 3 | `test_meeting_urls.MeetingUrlsTest.test_legacy_announce_is_gone` | Add a `legacy-meeting-announce` redirect route |
| 4 | `test_meeting_urls.MeetingUrlsTest.test_new_paths` and `test_meeting_pages_load` (exact `.ics` `URL`) | In `meeting.py:90`, return `"/old" + reverse(…)` |
| 5 | `test_onboarding_intent.LegacyNextTest.test_meeting_has_no_role` and `test_meeting_register_resolves_to_the_meeting` (old paths) | Remove `"legacy-meeting-detail"` (then `"legacy-meeting-register"`) from `LEGACY_URL_KINDS` |
| 5 | `test_onboarding_intent.LegacyNextTest.test_new_meeting_path_has_no_role` | Remove `"meeting-detail"` from `LEGACY_URL_KINDS` |
| 6 | `test_onboarding_followups.RobotsTxtTest.test_robots_txt` | Delete `"/meetings/*/attend/"` from `DISALLOWED_PATHS` |
| 7 | `bash infra/vm/test-caddy-probes.sh` (local) | Not mutation-tested: it's a fixture file. Read the two lines and run the script |

For each: make the one-line change, run the test, confirm it fails, then undo it with the exact reverse edit (never `git checkout`/reset). Record each result in Progress.

**Whole build.**

```bash
DJANGO_SETTINGS_MODULE=coderdojochi.test_settings uv run python manage.py test
```

```bash
uv run ruff check .
```

```bash
uv run ruff format --check .
```

```bash
uv run pre-commit run --all-files
```

```bash
bash infra/vm/test-caddy-probes.sh
```

```bash
git grep -n "old/meetings" -- '*.py' '*.html' '*.txt'
```

The grep may only show `coderdojochi/urls.py` (the legacy block), `coderdojochi/views/public/robots.py`, the two kept cases in `test_onboarding_intent.py`, `test_onboarding_followups.py`, `test_meeting_urls.py` and `docs/plans/scanner-must-pass-paths.txt`.

Before the commit, check the actual files, never the sub-agent's report. Anything that doesn't match goes back to its sub-agent or is fixed, never accepted on trust. Commit only when every check passes.

**Manual (real entry point).** Run the dev server locally with email off (`EMAIL_BACKEND=anymail.backends.test.EmailBackend RESEND_API_KEY= uv run python manage.py runserver`) against a DB with at least one active public meeting. Logged out: open `/meetings/`, click a meeting, confirm the address is `/meetings/<pk>/` and "Log in or sign up to attend" points at `/meetings/<pk>/attend/`; open `/old/meetings/<pk>/` and confirm the browser lands on `/meetings/<pk>/`; download the calendar file and check its URL. Logged in as a mentor: the account home's meeting link opens `/meetings/<pk>/`. Then check normal use still works: `/`, `/programs/`, a class page, `/account/login/`. Do not click "Attend Meeting" or "Announce" unless the email backend is the test backend.

## Plan review (2026-11-30, fresh sub-agent)

Verdict: serves the goal; line refs and claims checked against the code; `test-caddy-probes.sh` passes locally (18/18); Caddy and WAF regexes don't match either path. Findings, all written into the plan above:

- Complete: add `test_calendar_view.py` `_event()` and assert the exact `.ics` `URL` (done, T4); pin `<int:pk>` with `/old/meetings/abc/` → 404 (done, T4 and Proof 2); cite `infra/terraform/cache.tf` (done, Read first).
- Safe: browsers cache 301s, so a prod rollback 404s returning visitors (added as an accepted caveat with a 302-first alternative, Release); staging checks corrected: attend → signup, use a public, active meeting (done). No open redirect, no email risk.
- Builds first time: `"/old" + reverse()` mutation wouldn't fail a "contains" assert → exact asserts (done); CI doesn't run `test-caddy-probes.sh` → local proof (done, T5, Proof 7); per-task proofs depend on each other → lead runs all proofs after T1-T5 (done, Tasks); `uv run pre-commit` (done); name `MeetingUrlsTest` and use dotted labels (done); Django carries the query raw → assert `netloc`/`path` (done); line refs fixed (`test_onboarding_followups.py:106`, `test_onboarding_links.py:26-35`, new intent tests inside `LegacyNextTest`); `git grep` instead of `grep -rn` to skip `.venv` (done); `/old/meetings/ 301` also fails against prod pre-release (done, T5).

## Progress

**2026-11-30, Ali's decisions:** run the plan in a fresh session; ship **301 now** (rollback caveat accepted, no 302 step). Push, merge and each release still need his OK through AskUserQuestion.

**2026-11-30, CP1 done** (branch `claude/epic-hawking-3515f1`, off `main` at `552cf078` with the two plan commits cherry-picked from `claude/trusting-satoshi-8224d6`). T1-T5 written by five parallel sub-agents (T1, T4 default model; T2, T3 Sonnet; T5 Haiku); lead read every diff and the new test file before running anything. All match the plan; no deviations.

- Proof modules: `test_meeting_urls`, `test_onboarding_intent`, `test_onboarding_followups.RobotsTxtTest`: 79 tests OK.
- Mutations (each applied with one edit, test run, reversed with the exact reverse edit; tree diff re-checked afterwards, `meeting.py` unchanged):
  - 1 `path("meetings2/", …)` → `test_new_paths` FAIL.
  - 2a `legacy-meeting-calendar` `permanent=False` → `test_legacy_paths_redirect` FAIL (calendar subTest). 2b `query_string=False` → FAIL. 2c `pattern_name="meeting-detail"` → FAIL. 2d legacy detail `<str:pk>` → ERROR (`NoReverseMatch` on `abc`). A hook blocked the first 2a revert mid-batch, so 2b/2c were first run on a mixed tree; the tree was restored and 2b/2c re-run alone, results above are the clean runs.
  - 3 added `legacy-meeting-announce` redirect → `test_legacy_announce_is_gone` FAIL.
  - 4 `"/old" + reverse(…)` in `get_absolute_url` → `test_new_paths` and `test_meeting_pages_load` FAIL.
  - 5 removed `legacy-meeting-detail` → `test_meeting_has_no_role` ERROR; removed `legacy-meeting-register` → `test_meeting_register_resolves_to_the_meeting` ERROR; removed `meeting-detail` → `test_new_meeting_path_has_no_role` ERROR.
  - 6 removed `/meetings/*/attend/` from `DISALLOWED_PATHS` → `test_robots_txt` FAIL.
  - 7 `scanner-must-pass-paths.txt`: read the two lines (`/meetings/ 200`, `/old/meetings/ 301`) and header note; `test-caddy-probes.sh` → `must-pass reached the app: 20/20`, PASS.
- Whole build: full suite `Ran 373 tests … OK`; `ruff check .` all passed; `ruff format --check .` 163 files formatted; `pre-commit run --all-files` exit 0; `test-caddy-probes.sh` PASS 20/20.
- `git grep -n "old/meetings"` (plus the untracked new test): `urls.py` (5, legacy block), `robots.py`, `test_onboarding_intent.py` (2 kept cases), `test_onboarding_followups.py`, `test_meeting_urls.py`, `scanner-must-pass-paths.txt` (2), and one extra: the T2 comment in `onboarding/intent.py` ("The old `/old/meetings/` URLs resolve to redirect routes…"), which the plan asked for. Accepted.
- Manual run: `runserver` on :8765 with a scratch SQLite DB (`DJANGO_SETTINGS_MODULE` = scratch settings importing `test_settings`, anymail test backend, `RESEND_API_KEY=` empty), seeded with one public active meeting, a mentor registered for it, a class, and a Google `SocialApp` (without it `/account/login/` 500s with `SocialApp.DoesNotExist`, a scratch-DB artifact). Checked with curl, not a browser. Logged out: `/meetings/` 200 and links to `/meetings/1/`; `/meetings/1/` 200, "Log in or sign up to attend" → `/meetings/1/attend/`; `/meetings/1/attend/` 302 → `/account/signup/`; `/old/meetings/` 301 → `/meetings/`; `/old/meetings/1/` 301, followed lands on `/meetings/1/` 200; `/old/meetings/1/attend/?utm_source=x` 301 → `/meetings/1/attend/?utm_source=x`; `/old/meetings/1/announce/` 404; `.ics` `URL:http://127.0.0.1:8765/meetings/1/`; `/robots.txt` disallows both attend paths. Logged in as the mentor: `/account/` 200 with meeting link `/meetings/1/`. Normal use: `/` 200, `/programs/` 200, `/classes/1/` 200, `/account/login/` 200. No email sent; Attend and Announce not clicked.

**2026-11-30, PR and staging (Ali's OK for each).** PR https://github.com/WeAllCode/website/pull/1680, CI green (4 passing, 1 skipped). Staging released `619e73f5` (was `552cf078`), `wac-deploy@staging` Result=success, `wac-staging` active. Staging checks (page loads only, curl with basic auth via a temp netrc, password never printed; run by Ali from the lead's script because the lead's 1Password read was denied): `/` 200, `/meetings/` 200, `/old/meetings/` 301 → `/meetings/`, `/robots.txt` disallows `/meetings/*/attend/` and `/old/meetings/*/attend/`. Staging has no public active meeting, so the per-meeting checks (`/meetings/<pk>/`, `/old/meetings/<pk>/` 301, attend → signup) were not run there; they are covered by `test_meeting_urls` and the local manual run. No `/announce/` URL opened. Current prod `552cf078` (rollback after the prod release: `CLOUDSDK_ACTIVE_CONFIG_NAME=wac infra/vm/release.sh --target prod --force 552cf0787037ff296e86c9456eb63afcbaa641c1`).

**2026-11-30, merged and released to prod (Ali's OK).** Squash-merged as `2f461261` (on top of `904bf71a` #1679, docs-only; merged after the docs-only Progress commit's CI had queued, since the code commit `619e73f5` was green). Released to prod: `wac-deploy@prod` "done: 2f461261", `wac-web` restarted 22:57:33 UTC, `current` → `releases/20261130T225518-2f4612611cd6`. Previous prod `552cf078`; rollback: `CLOUDSDK_ACTIVE_CONFIG_NAME=wac infra/vm/release.sh --target prod --force 552cf0787037ff296e86c9456eb63afcbaa641c1` (301 caveat above applies). Prod checks (page loads only, no logins or submits): `/`, `/programs/`, `/account/login/` 200; `/meetings/` 200; `/old/meetings/` 301 → `/meetings/`, `?utm_source=x` kept; `/robots.txt` disallows both attend paths; `check-edge-blocks.sh --must-pass-only https://www.weallcode.org` → Must-pass 20/20 PASS. Prod has no public active meeting, so per-meeting paths weren't loaded there. `scanner-must-pass-paths.txt` header updated to say the two statuses are prod-checked.

Lesson: the first post-release prod check ran while `wac-deploy@prod` was still `activating` (`systemctl is-active` is false for that state), so it saw the old code; wait on `ActiveState` leaving `activating`/`active`, or on the "done: <sha>" log line.

**Status: done.** Follow-up to file: make `meeting_announce` POST-only.

**Next (was):** push and open the PR (Ali's OK), staging release and checks (Ali's OK), merge and prod release (Ali's OK), then update the `scanner-must-pass-paths.txt` header note with the prod-checked statuses. Follow-up to file: make `meeting_announce` POST-only.

