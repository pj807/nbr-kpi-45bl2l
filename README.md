# NBR email health

A private-link dashboard for NBR Education's email (GHL location "Natural Beaded Rows (NBR)" only).
Page: https://pj807.github.io/nbr-kpi-45bl2l/ (not indexed: robots.txt + noindex).
v2 (Dec 2, 2026): email only. Payments and the buyer-access check were removed (v1 is in `archive/2026-12-02_nbr-kpi-v1/` in the NBR folder).

**Read-only.** Nothing in GHL is created, edited, saved, published, paused, scheduled or sent.
- `scripts/ghl_read.js` (the daily Mac read) runs only on app.gohighlevel.com, location `JResmiMkYCKiyhmQ3Aa3`, with
  "Natural Beaded Rows (NBR)" on screen. It makes GET requests, plus the two read-only searches GHL's own report
  screens use (bounce report, contact count). It refuses any other POST and any request that names another location.
- `scripts/pull.py` (GitHub Action) refuses any API call that is not a GET, except GHL's contact search (`POST /contacts/search`,
  a read that changes nothing; 1 row asked, only the total is used).
- Only totals are published: no names, emails, phone numbers, contact or order IDs, coupon codes or keys.
  `scripts/privacy_scan.py` checks every file before each publish and stops the publish if it finds any.

## Needs attention (top of the page)

**Written for the team (Anna, Danielle), Dec 10, 2026.** Wording and layout only: the flags, rules, levels and numbers below are unchanged.
- **Status line** above the box: one sentence rebuilt from data.json on every load, rules in `config.json` → `plain.status_line`
  (GHL paused sending until … / Sending is working again (no failed sends 3+ days in a row) / some emails still aren't going out,
  then the open items in plain words, or "Nothing needs fixing today").
- **Each alert in 4 parts:** a "Needs a fix" (red) or "Heads-up" (amber) badge, a plain title, what it means for customers, "To do"
  (what and who), and a collapsed **Details** line with the original technical text, source, last read, affected sections, alert
  key and the **Copy re-check command** button (commands in `config.json` → `commands`, button labels in `button`; read-only, no secrets).
- **Merged:** "Automation not delivering" + "Wrong or blank sender" on the same automation show as one alert and count once
  (`plain.merge`). The flags themselves stay separate in data.json, so the GitHub alert email still lists each one.
- **For PJ (technical):** alerts with `audience: "pj"` (today: Sources disagree) go to a collapsed section below the box and aren't counted.
- **Text for every alert type** is in `config.json` → `plain.types` (`<type>` or `<type>:<kind>`), with `plain.overrides` for one named
  automation or campaign (today: the ISLA approval workflow). `{placeholders}` come from each flag's `vars` in data.json (`scripts/pull.py`).
- Affected sections still get a "needs attention" / "out of date" tag and their status pill turns amber/red; a late part's dot in
  "Last updated" turns amber/red (only alerts in the team box tag sections).

| Flag | When | Source |
|---|---|---|
| DATA OUT OF DATE | GHL API > 8 h · GHL email numbers > 8 h · Google Postmaster > 14 h (red > 5 days) · page built > 8 h. Red over 48 h or when 2+ parts are late | worked out in the browser from its own clock (shows even if nothing runs) |
| SENDING BLOCKED (red) / SENDING WAS BLOCKED (amber) | GHL's block notice is on / its end time passed without a newer read / it was on in the last 48 h | Mac read |
| SENDING INTO A BLOCK (red) | a live automation had failed sends yesterday, or a campaign is scheduled before the block lifts, while GHL blocks | Mac read + API schedule |
| AUTOMATION NOT DELIVERING (red) | a live automation with email steps tried to send in the last 7 days and delivered 0 (says since when, up to 21 days back) | Mac read |
| WRONG OR BLANK SENDER (red) | a live automation email step's From is blank or not @mail.nbrtribe.com; a scheduled campaign's From or Sender Domain is wrong, blank or All Domains/rotate | Mac read (From) + API (campaign Sender Domain) |
| NEW OR CHANGED, NOT IN THE PLAN (amber) | a live automation with email steps (or unknown steps) or a running/scheduled campaign is new, published/resumed or changed since `config.json` → `plan`. Update with `scripts/plan_update.py` | API (every 6 h) + Mac read |
| BIG SEND WHILE HEALTH IS RED (amber) | a scheduled send over 3,000 contacts while email is amber/red | API schedule |
| HEALTH OVER THE LINE (amber/red) | bounce, provider blocks, complaints or failed sends over the `config.json` → `health` lines | Mac read; failed sends from the API |
| NOTHING GOING OUT (amber) | no campaign scheduled for 5+ of the next 7 days | API schedule |
| SOURCES DISAGREE (amber) | the Mac read and the API differ by more than 5% on a number both read | both |

**Email alert:** the Action's last step fails (GitHub emails the repo owner) when the Mac read is over 8 h old (`stale_hours`), when Google
Postmaster is over 14 h, when a red flag appears that wasn't there on the last run, or at the ~7:15 AM ET run (the 8 AM update) while
any red flag is on (one reminder a day, not four). Each red flag is listed as an annotation on the run.

## Round 2 (Dec 10, 2026): honest status, recovery check, sending pauses
- **Status line** (`config.json` → `plain.status_line`): GHL paused → "GHL has paused NBR email sending until …"; else Gmail check
  failing → "GHL is sending, but Gmail is rejecting most of our emails right now (89% on Dec 9). Hold campaigns."; else real volume
  not tested → "…hasn't been tested at normal volume yet."; else all checks pass → "Sending is working again."; else GHL still holding
  emails back, or "…N of 7 recovery checks haven't passed yet (names)". Then "<part> is out of date (last read …)" for each late
  part, then the open items.
- **Is it really working?** (section 1, top; `config.json` → `recovery`): 7 lines, Pass / Not yet / Not read: GHL letting emails out
  (no notice, 0 GHL-failed sends 3+ days), tested at real volume (300+ sent on one day after the last pause ended), bounces under 2%
  and provider blocks under 1% on the last day with 100+ sent, Gmail verdict not "Needs work", Gmail accepting our email (Postmaster
  delivery error rate under 10% on the latest day, with the 7-day trend), email numbers under 8 h old (browser clock), no live
  automation with 0 delivered. Plus a trend-only line: opens and clicks per day, last 7 complete days.
- **Sending pauses** (section 1, under "GHL sending"): `history.json` in the repo, kept for good, totals only. Seeded by hand (each row
  names its source); `scripts/pull.py` adds a row when a read sees a new GHL notice (and moves the end if GHL extends it), or a day
  with GHL-failed sends that no row covers. Failed sends per day follow the page's rule (GHL API when complete, else the Mac read).
  GHL block-rate warning emails (email only) are listed under the table, added by hand to `history.json` → `warnings`.
- "For PJ" alerts no longer tag sections or colour the section pills. "New or changed, not in the plan" is in "For PJ", except a
  campaign going out within 48 h (`plain.changed_soon_hours`), which stays in the team box. "To do" names who: "PJ, after Weston
  approves." for anything that changes GHL, "PJ." for page checks (`plain.who`, `who` per type).

## Round 5 (Dec 10, 2026 ET): warm-up alert, automatic WU 5 count, no calendar-year rule, 2025 backfill
- **WU 5 contacts in it now** is read automatically by every Mac read (`scripts/ghl_read.js` → `workflows/status/search/enroll-stats-cache`,
  the same read GHL's workflow list makes for its "Total enrolled" / "Active enrolled" columns; active = total − finished). Section 4 shows
  it with its "last read" time. The hand-read value in `config.json → next_sends.warmup_enrolled` is only a fallback.
- **Red alert "The warm-up is sending again"** (`attention` id `warmup`, text in `config.json → plain.types.warmup`, To do: PJ, after
  Weston approves): whenever WU 5 has contacts in it or sent anything yesterday or today. Says how many contacts (and since which read)
  and how many emails since which day.
- **No calendar-year rule** (replaces round 4's fix c): campaigns and days are kept across years; sends show when they fall in the picked days,
  so last year's drop out of the default view on their own, and Last 7 days works across Jan 1.
- **Backfill to Jul 1, 2025** (GHL's first day with email data): daily.json now starts Jul 1, 2025. Bounce reasons (~3 months) and Gmail figures
  (from Nov 7, 2026) stay "not read" for older days.

## Round 4 (Dec 10, 2026 ET): date filter, daily totals kept for good, fixes b–d
- **Date filter** at the top of section 1: Yesterday · Last 7 days (default) · Last 14 days · Last 30 days · This month · Custom (from/to,
  the phone's own date picker). Days are New York time. It changes section 1's totals (now with opens), the health-card trends, failed sends
  per day, top failed reasons, top bounce/block reasons, and section 2's per-send table. The summary, status line, "Is it really working?",
  sending pauses, the Yesterday column and the health ratings always show now. The range is kept in the link: `?from=2026-11-21&to=2026-11-24`.
  For exactly the build's last 7 days the bounce table uses GHL's own 7-day report (identical to before); other ranges add up per-day reports.
- **daily.json** (repo, kept for good; `scripts/daily_store.py`): one row per ET day, totals only: `t` (GHL email reporting), `warm` (WU 5),
  `reasons` (GHL error text on a sample of failed emails, account IDs masked), `bounces` (GHL keeps them ~3 months), `gmail` (Postmaster, ~5 weeks),
  `api` (failed/tried from the GHL API). `null` = not read; a day with no row = never read ("not read" on the page, never 0). Plus every past
  send (`sends`) and the per-send rows the page shows (`send_rows`). Every Mac read adds its days (`scripts/ui_update.py`); `refresh.sh` merges
  the published copy first; the Action keeps it. Backfilled from Jan 1, 2026 in round 4, and from Jul 1, 2025 in round 5.
  Backfill = `scripts/ghl_read.js` with `window.__NBRKPI_BACKFILL = {from, to}` (read-only, same guards), run by hand per quarter.
- **Fix b:** section 4 now says what's true about WU 5: published, contacts in it now (GHL's API doesn't give this, so it's read by hand
  from the workflow list: `config.json → next_sends.warmup_enrolled`; Dec 10: 0 active, 6,668 total), and the last day it sent (from the data).
- **Fix c:** (replaced in round 5: no calendar-year rule.)
- **Fix d:** when yesterday had under `health.min_sent` (50) emails, "(only n emails, too few to rate)" shows next to the Yesterday column,
  the health heading and each unrated card.

## Round 3 (Dec 10, 2026): executive summary
- **Executive summary** card at the very top (`config.json` → `plain.summary`), "as of" the page build time. 1 Where we stand: same state
  as the status line (`summary.where`); 2 What happened: pauses in `history.json` since `happened_from` (count, dates, failed emails
  rounded to the nearest 1,000) + the hand-written `causes`; 3 Customer impact: the `impact` sentence of the open red alerts + BFCM Email 1
  reached (data); 4 What's being done and 5 What we need from the team: hand-written `doing` / `asks` with an `edited` date — over 7 days
  old the page shows an amber "Check this is still current". "Copy daily report" copies the summary first.
- **Gmail check, tiny days:** under 50 emails sent that day (`recovery.gmail_min_sent`) → "Too few to tell" (grey, neither pass nor fail),
  judged on the last day with 50+ sent; if that day failed → Not yet. Status line + summary line 1: "…too few emails have gone out since
  <date> to tell whether Gmail accepts us…".
- **Tested at real volume:** keeps the first 300+ day after the pause as evidence and shows "Last tested <date>"; Not yet if no day in the
  last 7 (`recovery.volume_recent_days`) had 300+ sent.
- Hand-written pause rows and warning emails now live in `config.json` → `history.seeded` / `history.warnings` (copied into `history.json`
  by id on every run, so a publish never loses an edit).

## v3.0 (Dec 15, 2026): ONE page
- `index.html` is the only page: the Campaigns layout, plus **Can we send email today?** (whole account, last 7 complete days;
  Send / Send small / Hold, worked out in the browser from `data.json` by the rules in `config.json` → `one_page.verdict`),
  one so what, one **Daily report for Anna and Danielle** (the account line on top, then the fixed campaign lines from
  `campaigns.json` → `frozen`), and **Account: to do** (at most 3; rules + hand items in `config.json` → `one_page.todo`, each
  hidden after its `until` date).
- **Details for PJ** (collapsed) holds the old Email health page as `details.html` in a frame: same code, same numbers, own
  date filter, loaded only when opened. Its executive summary, status line, daily report and menu are hidden (shown once above).
  Draft and 0-contact sends no longer show in section 2.
- `campaigns.html` redirects to `./` keeping `?query` and `#hash`. Old Email health links (`?from=…&to=…`, `#email`, `#gmail`…)
  open Details for PJ on the same days.
- No campaign running (no dated campaign started): one "No campaign running" card; the date-filtered sections, needs a look
  and what's left are hidden.
- Light by default; "Dark mode" in the header (localStorage `nbr-theme`).
- v3.0.1: the "yesterday over a red line with 300+ sent" HOLD rule counts only while the send that caused most of yesterday's
  bounces + blocks is still sending (published and sent in the last 24 h; `config.json` → `one_page.verdict.cause`). If it is
  paused, finished or a draft, the call is SEND SMALL and the sentence names the cause and says it stopped.
- Data files are read as they are: nothing in `data.json`, `campaigns.json` or `status.json` changed.

## Campaigns page (campaigns.html, Dec 15, 2026)

Page: https://pj807.github.io/nbr-kpi-45bl2l/campaigns.html (menu link both ways with the main page). Per-campaign email numbers, totals only.
- **Sections:** Today's report (fixed by the first update after 7:00 AM ET whose GHL read is from today, Headline / Win / Watch, Copy button),
  Active campaigns (status live / paused / finished, enrolled, still in the workflow, finished, left early by tag, next send in ET + Manila;
  filter Yesterday / Last 7 days / Campaign to date), Emails sent so far (one row per email step, matched by step ID in builder order;
  expandable drip batches), ISLA applications, What's left, Account health strip, Past campaigns (collapsed).
- **Where the numbers come from (all read-only, Mac read `scripts/ghl_read.js` section 9, GET only except the contact count search):**
  workflow `workflow/{loc}/{id}` (status, version, email steps and drip size/interval); `workflows/status/search/enroll-stats-cache`
  (enrolled/finished, same as GHL's workflow list); `workflows/status/search/workflow-with-filter` (where each contact is now and when it moves:
  used for "still waiting", "waiting per email" and "next send"; contact IDs stay in the GHL tab); `conversations-reporting/emails/aggregate`
  with `source=workflow&sourceId={workflow}&subSourceId={email step}` (per email, per ET day, per batch window = batch time −10 min to the next
  batch); `contacts/search/count` with `id` + tag filters (left early: applied `lead:isla_app_hair`, buyer `isla_hair:buyer`, blocklist
  `email-blocklist:bounced`, Email DND); `surveys/submissions` (applications since the start; "from campaign contacts" = applicant is in the workflow).
- **Bounced** = hard + soft bounces; **blocked** = provider blocks (a part of bounced). Both out of sent (accepted). Opened/clicked/unsub/complaints out of delivered.
- **Not in GHL's data:** clicks by UTM (only the email's own click count), GHL's Automated Email Warm-Up status (hand-set in `config.json → campaigns.automated_warmup`).
- **Build:** `scripts/campaigns_build.py` (no GHL calls) turns `ui.json → campaigns` + `config.json → campaigns` + `data.json` (health) into
  `campaigns.json`. Runs in `refresh.sh` (Mac) and the Daily refresh Action after `pull.py`. Stale = GHL read over 8 h (amber).
- **Add a campaign:** one entry in `config.json → campaigns.list` (copy the ISLA one: key, name, workflow_id, start, end, sender, audience,
  audience_size, emails[subject, send_at], survey, exit_tags, active: true). Set `active: false` (or let the end date pass by 2 days) to move it to Past campaigns.

### Campaigns page v2.0 (Dec 15, 2026)
- **Look:** the WC6 KPI page's colors, type and components (black, Saira Condensed headings, Inter body), with NBR gold `#D7B065` as the
  accent (black text on gold). Red only for numbers over a line. The "Agency FB" font file is not linked (it lives on another account's media).
- **Order:** header (Last updated ET, late warning, version / What's new, menu) · hero · The so what · Daily report for Anna · At a glance
  (Yesterday / Last 7 days / Campaign to date / Custom dates, kept in the browser) · By email (batches underneath, planned emails) · Day by day ·
  gold "End of date-filtered numbers" line · Needs a look · What's left · Account health · Past campaigns.
- **Date rule:** a batch counts in a range if it was sent inside it (ET days); its opens/clicks/unsubs are all of that batch's, even later ones.
- **Late warning (as WC6):** amber "Update is late — showing the last numbers" when the newest read is over 1 h past an update time
  (or over 7 h old), red after 24 h. The reason comes from `status.json`, which `scripts/publish_status.sh` publishes when a Mac read fails
  (Mac had no network / Chrome or the extension wasn't running / GHL page didn't load / GHL logged out / read timed out / Claude login expired).
  Each part shows its own "read at" time; the Daily report shows "Not updated today" when the morning update didn't make it.
- **Needs a look (Mac read `ghl_read.js` section 10, GET only):** GHL email campaigns (not drafts) in the last 7 / next 14 days, and every
  published workflow with email steps (fixed-date waits, drips, sender, contacts in it, emails sent in the last 7 days incl. today). `campaigns_build.py`
  shows those not in `config.json → campaigns.list` and not on `campaigns.watch.ignore` (ongoing automations; names compared on letters and
  digits, starts-with). Reasons: sent in the last 7 days, a fixed-date wait in the next 14 days, new with a drip or fixed date, or edited.
  The first build after this change records every workflow as the baseline (`campaigns.json → watch_seen`).
- **Found automatically:** a flagged workflow that has actually sent becomes its own card ("Found automatically · check settings") and is named in
  the Daily report, until it's added to `config.json` (then the config entry wins) or it ends (+2 days → Past).
- **Plan out of date:** `config.json → campaigns.list[].plan.version` is the workflow version the plan was checked against. When GHL shows a
  higher version, an amber "! Plan out of date" banner names the edit time. After checking the plan, set `plan.version` / `plan.read_at`.
- **Account health by hand:** `config.json → campaigns.account` (blocklist count, Microsoft, Email Verification) with the date checked.

## Sources: what moved to the GitHub Action (API test, Dec 2, 2026)

Tested with `scripts/api_probe.py` (Action "API test", read-only, totals only) against the Mac read for Nov 30 and Dec 1.
Moved to the Action (every 6 h; the Mac read stays as a cross-check, "Sources disagree" if over 5% apart):
- Emails GHL tried / handed to providers / failed, per ET day (`/conversations/messages/export`: all outbound = tried,
  status "sent" = handed over, no status = failed). Drives failed sends per day and the failed-sends health number.
- Whole-list counts: total, can email, email DND, invalid, no email, DND all (`POST /contacts/search`, total only).
- Workflow status and last change (`/workflows/`), campaign list size, status, last change and Sender Domain (`/emails/schedule`).
Still on the Mac read (the API can't give them; see the task report for what each would need): delivered, bounces,
provider blocks, complaints, unsubscribes, clicks per day; per-send reached / didn't reach and why; the warm-up per day;
GHL's sending-blocked notice; failure and bounce reasons; workflow email-step From addresses; campaign From address;
Google Postmaster.

## What each number means and where it comes from

Days are Eastern Time. "Yesterday" = the full ET day before today. GHL's own Email Analytics screen uses the browser's
time zone (Manila on PJ's Mac), so its day totals differ from the page; for the same window they match (checked Dec 1:
Nov 25–Dec 1 Manila days = 19,603 sent, 8,242 failed, 60 clicks on both).

| Section | Number | Source (all read by the daily Mac read unless noted) |
|---|---|---|
| 1 Email | GHL tried / reached (delivered) / not sent (failed) / bounced hard+soft / blocked by providers / complaints / unsubscribes / clicks, per ET day | GHL email reporting (`conversations-reporting/emails/aggregate`, the numbers behind Email Analytics) |
| 1 Email | GHL sending status (blocked / limited + until when) | GHL's own banner notice (`email-blocked-status`) |
| 1 Email | Failed sends: top reasons | GHL's error text on failed emails (sample of up to 500 a day, scaled to the day's total) |
| 1 Email | Top bounce and block reasons | GHL Bounce Classification (`bounce-classification/get-data-v2`) |
| 1 Email | Health numbers + 14-day trends | computed from the rows above, thresholds in `config.json` → `health` |
| 1 Email | Gmail spam rate, SPF/DKIM/DMARC | Google Postmaster through GHL's Postmaster connection (Email Services → Postmaster Tools) |
| 2 Reach | Per campaign: meant for / reached / didn't reach, and why | GHL campaign stats (`emails/schedule` + each campaign's bulk-send stats) |
| 2 Reach | Warm-up per day | GHL email reporting filtered to the WU 5 workflow |
| 2 Reach | The whole list: can email vs can't | GHL contact search counts (email exists; email DND; invalid email; no email; DND all channels) |
| 3 Gmail | Compliance, verdict, requirements, delivery error rate | Google Postmaster through GHL's connection. PJ's own Google login has no access to mail.nbrtribe.com yet: "Not connected yet". |
| 4 Next | Scheduled campaigns, next 7 days | GHL campaign schedule (the GHL API instead, once `GHL_TOKEN` exists) |

**Reasons in "Who is getting our emails"**
- *Blocked by GHL / sending paused* = GHL's "failed" (it didn't send; the error text says why) + contacts a paused campaign never got to.
- *Sender not allowed* = failed emails whose GHL error mentions the sender (none so far).
- *Bounced* = hard + soft bounces, minus provider blocks.
- *Rejected by Gmail, Outlook…* = provider blocks (ESP/ISP) + GHL "rejected".
- *Skipped* = contacts GHL skipped (unsubscribed, DND, invalid). Workflows don't report skips.
GHL's parts can add up to slightly more than "didn't reach" because GHL counts some retries twice.

**BFCM Email 1:** the number actually delivered is **464**. GHL processed 3,900 of 4,427 (the "3,900"); 564 were handed to
providers; 464 delivered, 100 bounced, 3,324 failed, 78 skipped, 527 never processed (paused). "400 sent" was GHL's sent
counter part-way through.

### Status colours (rules in `config.json`)
- **Email** = the worst of: spam complaints (green <0.1%, amber 0.1–0.3%, red >0.3%), Gmail spam rate (same), bounces
  (green <2%, amber 2–4%, red >4%), provider blocks (red >1%), unsubscribes (green <0.5%, amber 0.5–1%, red >1%),
  failed sends (amber ≥1%, red >5%, confirmed by PJ Dec 2), GHL sending blocked = red, Gmail not compliant = red / "needs work" = amber.
  Rated on yesterday; days with fewer than 50 emails sent aren't rated. Click rate is a trend only (opens are inflated by Apple Mail).
- **Who is getting our emails**: red if a send in the last 7 days reached under 50% of the people it was meant for, amber under 90% (confirmed by PJ Dec 2).
- **Next sends**: red if a send over 3,000 contacts is scheduled while email is amber/red, or the warm-up keeps sending while GHL blocks;
  amber for a gap of more than 5 days with no campaign.
- **Last updated**: each part shows its own read time and turns amber when older than 8 hours (Google Postmaster: 14 hours, because GHL's
  Postmaster snapshot is one read behind). Old numbers keep their own date and are never labelled as today's.
- **Daily report** (Headline / Win / Watch): fixed rules in `config.json` → `report_rules`. "Copy daily report" copies `report.txt`.

## How it updates (every 6 hours, New York time)

Every part is published **by 2:00 AM, 8:00 AM, 2:00 PM and 8:00 PM ET** (`config.json` → `schedule`). The 8:00 AM update makes the
daily report ("yesterday"): the first run from 7:00 AM ET on a new day; other runs keep it. A part turns amber over 8 h
(Google Postmaster over 14 h: GHL's Postmaster snapshot is always one read behind, because GHL refreshes it when the read opens the page).
"Updates every 6 hours · next update …" shows under the freshness boxes.

| Update (ET) | Mac read window (ET) | Manila, EST (until Mar 14, 2027) | Manila, EDT (from Mar 14, 2027) | Action cron (UTC), EST set / EDT set |
|---|---|---|---|---|
| 2:00 AM | 1:15–1:45 AM | 2:15–2:45 PM (update 3 PM) | 1:15–1:45 PM (update 2 PM) | `15 6` / `15 5` |
| 8:00 AM (daily report) | 7:15–7:45 AM | 8:15–8:45 PM (update 9 PM) | 7:15–7:45 PM (update 8 PM) | `15 12` / `15 11` |
| 2:00 PM | 1:15–1:45 PM | 2:15–2:45 AM (update 3 AM) | 1:15–1:45 AM (update 2 AM) | `15 18` / `15 17` |
| 8:00 PM | 7:15–7:45 PM | 8:15–8:45 AM (update 9 AM) | 7:15–7:45 AM (update 8 AM) | `15 0` / `15 23` |

**1. Mac read** (GHL email numbers, Postmaster, automations, sending notice). launchd `com.nbr.kpi.daily` (`scripts/com.nbr.kpi.daily.plist`,
installed in `~/Library/LaunchAgents/`) starts at :15, :25, :35 and :45 in the Manila hours of both New York offsets (32 starts a day).
A small check inside the plist (only `date` and `open`, because launchd can't read iCloud Drive) opens `scripts/mac_daily.command` in
Terminal only when New York time is inside a read window, so the other set does nothing and the ET times hold after daylight saving.
Each start is one try (the 4 starts per window are the retries); a read that works is published at once and later starts for that
update exit. If the Mac was asleep, launchd runs a missed start once on wake: that start is off the :x5 minutes, so the check opens
Terminal and `scripts/mac_daily.sh` catches up the missed update (up to 3 tries) or exits if it was read. One read at a time (the lock holds the running process ID; it is stale only once that process has ended).
Network check (Dec 15): each start first checks that app.gohighlevel.com and api.anthropic.com resolve. With the lid closed, launchd's
missed starts run in a few-second "dark wake" with no network, so the start waits (up to 10 min of awake time; time asleep doesn't count),
then reads when the Mac really wakes. Back more than 30 min late: it starts over for the update due now. Still no network: it logs "skip" and does NOT use a catch-up try. The headless
read starts `ghl_read.js` and checks it every 30 s (the read takes over the 45 s JavaScript limit).
It needs the Mac awake and logged in, Chrome open with the Claude extension, GHL logged in (Chrome profile "WUW") and **claude logged in**.
Log: `data/raw/mac_daily.log`. Run by hand: `scripts/mac_daily.sh --now`. Turn off: `launchctl bootout gui/$(id -u)/com.nbr.kpi.daily`.
Turn on: `launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.nbr.kpi.daily.plist`.

**Claude login.** `claude -p` uses the login saved in the Keychain ("Claude Code-credentials"), which interactive claude sessions
refresh. If it expires while no session runs, every read fails with "OAuth session expired" (Dec 10, 2:05–9:06 AM ET) until an
interactive session logs in again; the run now logs "LOGIN EXPIRED" and shows a Mac notification. Fix: open Terminal, run `claude`
(then `/login` if asked). To stop it expiring (optional, valid a year): run `claude setup-token` in Terminal, copy the token it prints,
then run `security add-generic-password -a "$USER" -s nbr-kpi-claude-token -w` and paste the token when asked (it is stored in the
Keychain only; `mac_daily.sh` uses it if present and never prints it). Remove: `security delete-generic-password -s nbr-kpi-claude-token`.

**2. GitHub Action "Daily refresh"** 45 min before each update (crons above, UTC). GitHub cron is UTC only, so both sets are scheduled
and a "gate" job runs only the set that matches New York's current offset (nothing runs twice; nothing to change at daylight saving).
It reads the GHL API (scheduled campaigns, per-day statuses, list counts, workflows), rebuilds the page and publishes. If a step
fails it waits 3 minutes and retries once; if it fails again nothing is published and GitHub emails the repo owner. If a part is late,
the page still publishes, the status line names the late part, and the last step emails PJ. Run by hand: repo → Actions → Daily refresh → Run workflow.

**The API token: set.** PJ added the repo secret `GHL_TOKEN` on Dec 2, 2026 (read-only GHL Private Integration, NBR sub-account,
with View Conversations, View Conversation Messages, View Email Schedule, View Workflows, View Contacts). The Mac has no copy of the
token: its publish keeps the Action's last API read (stored in data.json as `_api`, with its own read time) and the published
`history.json`. GHL's email reporting, Bounce Classification, sending notice and Postmaster aren't in GHL's public API, so they stay on the Mac read.

## Files
- `campaigns.html` + `campaigns.json` + `scripts/campaigns_build.py`: the Campaigns page (see above). `status.json` + `scripts/publish_status.sh`: why the last Mac read failed (for the late warning).
`index.html` page · `data.json` totals · `history.json` sending pauses (kept for good) · `report.txt` daily report · `config.json` rules · `ui.json` totals from the Mac read ·
`scripts/ghl_read.js` the read-only GHL read · `scripts/receive.py` local receiver · `scripts/mac_daily.sh` + `scripts/mac_daily.command` + `scripts/mac_daily_prompt.md`
the daily Mac run · `scripts/ui_update.py` merge a read · `scripts/pull.py` build (+ API) · `scripts/plan_update.py` record the plan · `scripts/api_probe.py` API test · `scripts/privacy_scan.py` publish check ·
`.github/workflows/daily-refresh.yml` schedule · `refresh.sh` publish from the Mac.
`data/raw/` is a private cache on the Mac only (blocked by `.gitignore` and by the scan). The launchd plist stays local (it has the Mac's home path).

### Dec 16, 2026: reads survive sleep and network drops
- `scripts/mac_daily.sh` keeps the Mac awake (`caffeinate -i -s`) for the length of each read run. A closed lid on battery still sleeps: keep the Mac on power with the lid open at read times.
- If the Mac slept during a failed run (pmset log), the page's "Update is late" line says "the Mac was asleep".
- `refresh.sh` and `scripts/publish_status.sh` retry `git push` 3 times, 30 s apart.

### Email numbers for the ISLA Wigs campaign (v2.3.0, Dec 30, 2026)
- Each email has its own workflow. `config.json → campaigns.list[].email_workflows` says which workflow IDs send which email; anything not listed is
  matched by "Email N" (or "Emails N–M", in step order) in the workflow's name. No number found: the page shows a warning and nothing is guessed.
- Draft (paused) workflows are read too, so their past sends count. Contacts still waiting in a Draft workflow show as `paused`, not as planned sends.
- Dates come from GHL: the first real send, else the workflow's fixed-date wait. No workflow: "Planned, date to be confirmed" (`send_at`/`date`/`time` are null).
- Contacts waiting come from `workflows/status/search/count-per-step` (the status list stops at 20 to 100 rows).
- `campaigns.json` kept every field name. New: `emails[].sent_days`, `paused`, `ghl_status`, `batches[].contacts`; campaign `all_sent`, `paused_contacts`.
- The report says "all emails have been sent" only when `all_sent` is true. To make today's report again after a fix (7:00 AM to 12:15 PM ET):
  `NBR_REMAKE_REPORT=YYYY-MM-DD ./refresh.sh`.
