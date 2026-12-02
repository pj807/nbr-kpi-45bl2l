# NBR email health

A private-link dashboard for NBR Education's email (GHL location "Natural Beaded Rows (NBR)" only).
Page: https://pj807.github.io/nbr-kpi-45bl2l/ (not indexed: robots.txt + noindex).
v2 (Dec 2, 2026): email only. Payments and the buyer-access check were removed (v1 is in `archive/2026-12-02_nbr-kpi-v1/` in the NBR folder).

**Read-only.** Nothing in GHL is created, edited, saved, published, paused, scheduled or sent.
- `scripts/ghl_read.js` (the daily Mac read) runs only on app.gohighlevel.com, location `JResmiMkYCKiyhmQ3Aa3`, with
  "Natural Beaded Rows (NBR)" on screen. It makes GET requests, plus the two read-only searches GHL's own report
  screens use (bounce report, contact count). It refuses any other POST and any request that names another location.
- `scripts/pull.py` (GitHub Action) refuses any API call that is not a GET.
- Only totals are published: no names, emails, phone numbers, contact or order IDs, coupon codes or keys.
  `scripts/privacy_scan.py` checks every file before each publish and stops the publish if it finds any.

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
- **Last updated**: each part shows its own read time and turns amber when older than 26 hours (Google Postmaster: 50 hours,
  because Google reports a day or two late). Old numbers keep their own date and are never labelled as today's.
- **Daily report** (Headline / Win / Watch): fixed rules in `config.json` → `report_rules`. "Copy daily report" copies `report.txt`.

## How it updates

**1. Daily GHL read on the Mac, 6:30 AM ET (the main source).** A launchd job (`scripts/com.nbr.kpi.daily.plist`, installed
in `~/Library/LaunchAgents/`) starts `scripts/mac_daily.sh` at 6:30, 7:30, 8:30, 9:30 and 11:00 PM Manila time. It opens
`scripts/mac_daily.command` in Terminal (a Terminal window appears for about a minute), because macOS doesn't let background jobs
read the iCloud Drive folder and Terminal already can. The first start at
or after 6:25 AM ET (7:30 PM Manila until Mar 8, 2027; 6:30 PM after) does the read; later starts that day exit at once
(they're retries). It works without Claude Code open:
1. `scripts/receive.py` listens on 127.0.0.1 only, on a one-time secret path.
2. `claude -p --chrome` (headless Claude Code) follows `scripts/mac_daily_prompt.md`: it opens the NBR Email Services page in Chrome,
   runs `scripts/ghl_read.js` and closes the tab. It may only use the Chrome tab, navigate and JavaScript tools (no clicks, no Bash, no file edits).
3. The read goes to `data/raw/ghl_read_<date>.txt` (private). `scripts/ui_update.py` checks it (the `#check` line must match) and merges
   totals into `ui.json`; `./refresh.sh` rebuilds, privacy-scans and publishes.

What has to be on: the Mac awake and logged in, Chrome open with the Claude extension connected, and GHL logged in
(Chrome profile "WUW"). If the Mac is asleep at a start time, macOS runs the job once when it wakes. If it is shut down or Chrome
is closed for all five starts, that day is skipped: the page keeps the last numbers, turns amber after 26 hours, and the GitHub
Action's last step fails, which makes GitHub email the repo owner. Log: `data/raw/mac_daily.log`. Run by hand: `scripts/mac_daily.sh --now`.
Turn off: `launchctl bootout gui/$(id -u)/com.nbr.kpi.daily`.

**2. GitHub Action "Daily refresh"** at about 6 AM, noon, 6 PM and midnight ET (cron 10:15, 16:15, 22:15, 04:15 UTC; GitHub
often starts 0–60 min late). It rebuilds the page (dates roll forward, old parts turn amber) and, once the `GHL_TOKEN` secret exists,
reads the scheduled campaigns and yesterday's email statuses from the API. If a step fails it waits 3 minutes and retries once;
if it fails again nothing is published (the last good numbers stay) and GitHub emails the repo owner.
- Daylight saving: the crons are UTC for EST. After Mar 8, 2027 (EDT), move each one hour earlier.
- Run by hand: repo → Actions → Daily refresh → Run workflow.

**The API token: set.** PJ added the repo secret `GHL_TOKEN` on Dec 2, 2026 (read-only GHL Private Integration, NBR sub-account,
with View Conversations, View Conversation Messages, View Email Schedule, View Workflows, View Contacts). First run with it:
Daily refresh #34, Dec 2, 3:07 AM ET ("GHL API read OK"). The Action uses only `/emails/schedule` (scheduled campaigns) and
`/conversations/messages/export` (yesterday's email statuses, shown as the API check in the footer). The Mac has no copy of the token:
its publish keeps the Action's last API read (stored in data.json as `_api`, with its own read time) instead of wiping it.
GHL's email reporting, Bounce Classification, sending notice and Postmaster aren't in GHL's public API, so they stay on the Mac read.
On days the Mac is off, the Action still publishes the API part; the GHL email numbers turn amber after 26 hours.

## Files
`index.html` page · `data.json` totals · `report.txt` daily report · `config.json` rules · `ui.json` totals from the Mac read ·
`scripts/ghl_read.js` the read-only GHL read · `scripts/receive.py` local receiver · `scripts/mac_daily.sh` + `scripts/mac_daily.command` + `scripts/mac_daily_prompt.md`
the daily Mac run · `scripts/ui_update.py` merge a read · `scripts/pull.py` build (+ optional API) · `scripts/privacy_scan.py` publish check ·
`.github/workflows/daily-refresh.yml` schedule · `refresh.sh` publish from the Mac.
`data/raw/` is a private cache on the Mac only (blocked by `.gitignore` and by the scan). The launchd plist stays local (it has the Mac's home path).
