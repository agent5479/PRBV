# Incident, Architecture & Hotfix Log — Booking Numbers Shown Instead of Guest Names

- **Date Logged:** 2026-12-30 (NZDT)
- **Reported Symptom:** *"The screen is showing booking numbers instead of names for people checking in."*
- **Status:** Mitigated via reversible hotfix; awaiting new Beds24 API keys / iCal tokens for permanent rectification.

---

## 1. Issue Log

### Timeline
- **2026-12-28 21:03–21:41 NZDT (`08:03–08:41 UTC`):** A test booking appeared in Villa 4 (`roomid=318486`), while all four room feeds were still exporting guest names in `SUMMARY:`.
- **2026-12-28 22:26–23:02 NZDT (`09:26–10:02 UTC`):** Between commits `eddc27d066b6a51e4336f8cc828642fd5d5acd06` (last good feed snapshot) and `da2b94b1a1fff3093477e83e91efb25095cce8ea` (first affected snapshot), Beds24's live iCal export endpoints (`https://api.beds24.com/ical/bookings.ics?roomid=...&token=...`) switched simultaneously across all four rooms (`318483`, `318484`, `318485`, `318486`) from returning guest names to returning `SUMMARY:Booking <bookid>`.
- **2026-12-28 23:02 NZDT onwards:** The scheduled GitHub Action (`.github/workflows/refresh-feeds.yml`, running every 20 minutes) saw HTTP `200` with `BEGIN:VCALENDAR` and overwrote `feeds/villa1.ics`–`feeds/villa4.ics` with the redacted `SUMMARY:Booking <bookid>` values.
- **2026-12-30 (Check-in Day):** Villas 1 and 2 had new arrivals scheduled for `2026-12-30`, causing the reception board (`index.html`) to display `Booking 80038360` and `Booking 87174457` instead of the guests' names.

### Root Cause
1. **Upstream Beds24 token invalidation / iCal Summary redaction:**
   - Calling `https://api.beds24.com/ical/bookings.ics?roomid=318483` **with** the existing `token=` parameter returns byte-for-byte the exact same response as calling it **without** any `token=` parameter (`SUMMARY:Booking <bookid>`).
   - In Beds24 (`Settings -> Channel Manager -> iCal Export`), an invalid/rotated secret token (e.g., when the iCal `Seed` or account credentials are changed) does **not** return HTTP `401`/`403`; instead, Beds24 silently falls back to the unauthenticated public feed with personal data redacted to `Booking <ID>` (or outputs `Booking <ID>` if `iCal Summary` was changed to `Booking [BOOKID]`).
   - The Google Calendar fallback feeds configured in `index.html` subscribe to those exact same Beds24 iCal URLs, so they inherited the same redacted `Booking <ID>` summaries.
2. **Lack of redaction detection in `refresh-feeds.yml`:**
   - `.github/workflows/refresh-feeds.yml` only checked `grep -q "BEGIN:VCALENDAR"` before overwriting `feeds/villa*.ics`, allowing redacted upstream summaries to overwrite previously cached guest names.

---

## 2. Optimal Long-Term Solution

### Option A (Recommended): Beds24 REST API v2 + Minimal Daily JSON Mirror
If moving to **Beds24 API v2 keys**:
1. **Keep credentials strictly server-side in GitHub Actions Secrets:**
   - Store a read-only Beds24 API v2 refresh/access token (`read:bookings` scope only) in GitHub repository secret `BEDS24_API_TOKEN`.
   - Remove all Beds24 tokens and third-party public CORS proxies (`corsproxy.io`, `api.codetabs.com`, `cors-anywhere`) from client-side `index.html` and `legacy-index.html`.
2. **Publish only today's board state (eliminate unnecessary PII exposure):**
   - Instead of committing full multi-year `.ics` calendars containing past and future guest names to a public repository, have the scheduled workflow query `GET https://beds24.com/api/v2/bookings` for Rooms `318483`–`318486` covering `today - 1 day` through `today + 1 day` (in `Pacific/Auckland`) and write a compact `feeds/today.json` containing only each villa's current status (`arrival` | `ongoing` | `no-booking`) and today's arriving guest display name.
   - *(Optional upgrade)* If sub-minute updates are desired without 20-minute GitHub Actions polling commits, run the same read-only Beds24 API v2 lookup behind a tiny Cloudflare Worker / Netlify Function holding `BEDS24_API_TOKEN`.
3. **Fail closed on auth or redaction errors:**
   - If Beds24 returns `401`/`403` or missing guest names on active bookings, fail the workflow run loudly (triggering GitHub Actions notifications) and preserve the last known-good feed rather than overwriting the reception screen with booking IDs.

### Option B (Alternative): Hardened iCal Export Mirror (if using new Beds24 iCal Tokens)
If continuing with **Beds24 iCal Export tokens**:
1. Store the four room tokens (`318483`–`318486`) in GitHub Actions Secrets (`BEDS24_ICAL_TOKEN_V1`..`V4`) rather than hardcoding them in `.github/workflows/refresh-feeds.yml` and `index.html`.
2. In Beds24 (`Settings -> Channel Manager -> iCal Export`), ensure `iCal Summary` is explicitly set to guest name variables (e.g. `[FIRSTNAME] [LASTNAME]`) and copy the token-authenticated export URLs.
3. Remove the direct Beds24 `token=` URLs and public CORS proxies from `index.html` (serving only same-origin `feeds/villa1..4.ics`).
4. Add a validation guard in `refresh-feeds.yml` that fails/alerts if upstream events revert to `^Booking [0-9]+$` instead of silently overwriting valid summaries.

---

## 3. Rectification Plan (Execute Once New API Keys / Tokens Are Available)

### Phase 1 — Verify New Credentials Against Beds24
1. Confirm credential type provided:
   - **If Beds24 API v2 token / invite code:** Exchange invite code (if applicable) for a `read:bookings` refresh token and verify `GET https://beds24.com/api/v2/bookings?roomId=318483,318484,318485,318486` returns `firstName` / `lastName`.
   - **If Beds24 iCal Export tokens:** Verify in Beds24 (`Settings -> Channel Manager -> iCal Export`) that `iCal Summary` outputs guest names, and test each room URL (`318483`–`318486`) with `curl` to confirm `SUMMARY:` contains actual guest names rather than `Booking <ID>`.

### Phase 2 — Store Secrets & Update Sync Pipeline
1. Add the new key(s) to GitHub Repository **Settings → Secrets and variables → Actions** (e.g., `BEDS24_API_TOKEN` or `BEDS24_ICAL_TOKEN_V1`..`V4`).
2. Update `.github/workflows/refresh-feeds.yml` to read from `${{ secrets.* }}` and validate non-empty / non-redacted guest names before overwriting `feeds/`.
3. Update `index.html` to consume the clean same-origin feed and remove stale hardcoded Beds24 tokens (and either retire `legacy-index.html` or remove embedded tokens from it; update Google Calendar import URLs only if Google fallback is still wanted).

### Phase 3 — Reverse the 2026-12-30 Hotfix & Verify End-to-End
1. Follow the **Hotfix Rollback Procedure** in Section 4 below to remove the temporary name-preservation shim.
2. Trigger `Refresh calendar feeds` manually via `workflow_dispatch` in GitHub Actions.
3. Confirm the live reception board renders today's check-in names and ongoing stays accurately and that `debug` footer reports `✔` across `V1`–`V4`.

---

## 4. Hotfix Record & Rollback Procedure (2026-12-30)

### Pre-Hotfix Baseline
- **Pre-hotfix `origin/main` commit:** `fa966e773099d3e944f3c6ca89abd00f24506b3b`
- **Last pre-incident snapshot with unredacted guest names:** `eddc27d066b6a51e4336f8cc828642fd5d5acd06` (`da2b94b1~1`, `2026-12-28T09:41:01Z`)

### What the Hotfix Changed
1. **Added `scripts/preserve_guest_names_hotfix.py`:**
   - Compares an incoming `.ics` file against a reference `.ics` file and, for any `VEVENT` whose incoming `SUMMARY:` is redacted to `Booking <digits>`, restores the known non-redacted `SUMMARY:` matched by `UID` (or `-b<bookid>@beds24.com`), preserving exact byte-level line endings (`\r\n`).
   - Leaves new bookings, date modifications, cancellations, and any future non-redacted Beds24 summaries untouched.
2. **Updated `.github/workflows/refresh-feeds.yml`:**
   - Added a delimited 3-line block (`# --- BEGIN HOTFIX (2026-12-30) ---` ... `# --- END HOTFIX (2026-12-30) ---`) inside `fetch_one()` so scheduled 20-minute refreshes preserve restored guest names in `feeds/villa1..4.ics` instead of clobbering them with `Booking <ID>`.
3. **Restored guest names in `feeds/villa1.ics`–`feeds/villa4.ics`:**
   - Ran `scripts/preserve_guest_names_hotfix.py` against pre-incident snapshot `eddc27d066b6a51e4336f8cc828642fd5d5acd06`, restoring `68 / 68` active bookings (including 2026-12-30 check-ins for Villa 1 and Villa 2).
   - *Limitation until new API keys are installed:* Any brand-new booking created in Beds24 after `2026-12-28 10:02 UTC` will still arrive from Beds24 as `Booking <ID>` until upstream credentials are updated.

### How to Reverse the Hotfix
Once upstream Beds24 API keys / tokens are configured and verified to return guest names directly:

1. Remove the delimited hotfix block from `.github/workflows/refresh-feeds.yml`:
   ```bash
   # Delete the lines between:
   # --- BEGIN HOTFIX (2026-12-30) ... ---
   # --- END HOTFIX (2026-12-30) ---
   ```
2. Delete the temporary helper script:
   ```bash
   git rm scripts/preserve_guest_names_hotfix.py
   ```
3. Commit and push, then trigger the `Refresh calendar feeds` workflow (`workflow_dispatch`) so `feeds/villa1.ics`–`feeds/villa4.ics` are populated cleanly from the authenticated upstream source.
