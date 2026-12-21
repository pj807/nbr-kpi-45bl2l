"""NBR KPI dashboard v2 (email only): build data.json and report.txt from the GHL reads. Read-only.

Location: JResmiMkYCKiyhmQ3Aa3 (NBR) only. The WUW location is refused.

Two sources, each with its own "read at" time on the page:
  1. ui.json  - the daily GHL read on the Mac (scripts/ghl_read.js via scripts/mac_daily.sh): email per day, provider
                blocks, failure and bounce reasons, the GHL sending notice, per-send results, Google Postmaster, list counts.
  2. GHL API  - only when the GHL_TOKEN secret (or the Mac Keychain item "ghl-nbr-kpi") exists: scheduled campaigns
                (/emails/schedule) and email statuses per day (/conversations/messages/export) to compare with source 1.
READ-ONLY GUARD: every API call goes through API.req(), which refuses anything that is not a GET. Nothing in GHL is
ever created, edited, saved, published, paused, scheduled or sent. Token: never printed.
Freshness: a part older than config stale_hours turns amber, and its numbers keep their own date (never shown as today's).
Only totals are written.
"""
import hashlib, json, os, re, subprocess, sys, time
import urllib.request, urllib.parse, urllib.error
from datetime import date as Date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
TZ = ZoneInfo(CFG["timezone"])
LOC = CFG["location_id"]
BASE = "https://services.leadconnectorhq.com"
KEEP = "Nothing published; the page keeps the last good numbers."
ON_ACTIONS = bool(os.environ.get("GITHUB_ACTIONS"))
FORBIDDEN = set(CFG.get("forbidden_location_sha256", []))
H = CFG["health"]


def is_forbidden(text):
    return any(hashlib.sha256(w.encode()).hexdigest() in FORBIDDEN for w in re.findall(r"[A-Za-z0-9]{20}", text or ""))


if LOC != "JResmiMkYCKiyhmQ3Aa3" or is_forbidden(LOC):
    raise SystemExit("Stopped: config.json location_id is not the NBR location. Nothing read.")


def log(*a):
    print(*a, file=sys.stderr, flush=True)


def pct(a, b, nd=2):
    return round(100.0 * a / b, nd) if b else None


def parse(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def short_day(d):
    d = Date.fromisoformat(d) if isinstance(d, str) else d
    return f"{d.strftime('%a %b')} {d.day}"


def label_time(dt):
    dt = dt.astimezone(TZ)
    return f"{short_day(dt.date())}, {dt.strftime('%I:%M %p').lstrip('0')} ET"


def n(x):
    return f"{x:,}" if isinstance(x, int) else ("—" if x is None else str(x))


# ------------------------------------------------------------------ read-only API (optional)
class NotReadOnly(Exception):
    pass


def token():
    if os.environ.get("GHL_TOKEN", "").strip():
        return os.environ["GHL_TOKEN"].strip()
    if ON_ACTIONS:
        return None
    try:
        r = subprocess.run(["security", "find-generic-password", "-s", "ghl-nbr-kpi", "-w"], capture_output=True, text=True)
        return r.stdout.strip() or None
    except FileNotFoundError:
        return None


def where(path):
    return re.sub(r"/[A-Za-z0-9-]{16,}", "/…", path.split("?")[0])


class API:
    def __init__(self, tok):
        self.tok = tok

    # The one exception to GET: GHL's contact SEARCH (a read; it changes nothing). Asked for 1 row; only "total" is used.
    POST_READ_ONLY = ("/contacts/search",)

    def req(self, method, path, params=None, body=None):
        method = method.upper()
        if method != "GET" and not (method == "POST" and path in self.POST_READ_ONLY):   # READ-ONLY GUARD (hard rule)
            raise NotReadOnly(f"Refused {method} {where(path)}: this script only reads GHL.")
        if is_forbidden(json.dumps([path, params, body])):
            raise NotReadOnly("Refused: the request names a non-NBR (WUW) location.")
        if (params or {}).get("locationId", LOC) != LOC or (body or {}).get("locationId", LOC) != LOC:
            raise NotReadOnly("Refused: the request is for a location other than NBR.")
        url = BASE + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
        data = json.dumps(body).encode() if body is not None else None
        for i in range(6):
            r = urllib.request.Request(url, data=data, method=method, headers={"Authorization": "Bearer " + self.tok, "Version": "2021-07-28",
                                                                   "Accept": "application/json", "Content-Type": "application/json",
                                                                   "User-Agent": "nbr-kpi/2.0"})
            try:
                with urllib.request.urlopen(r, timeout=120) as resp:
                    return json.loads(resp.read() or b"{}")
            except urllib.error.HTTPError as e:
                if e.code == 429 or e.code >= 500:
                    time.sleep(3 * (i + 1)); continue
                if e.code in (401, 403):
                    raise SystemExit(f"Stopped: GHL refused the key (HTTP {e.code}) reading {where(path)}. "
                                     f"The GHL_TOKEN may be missing a read scope (see README). {KEEP}")
                raise SystemExit(f"Stopped: GHL returned HTTP {e.code} reading {where(path)}. {KEEP}")
            except urllib.error.URLError:
                time.sleep(3 * (i + 1))
        raise SystemExit(f"Stopped: no answer from GHL for {where(path)} after 6 tries. {KEEP}")

    def campaigns(self):                       # scope: View Email Schedule (emails/schedule.readonly)
        out, off = [], 0
        while off < 1000:
            r = self.req("GET", "/emails/schedule", {"locationId": LOC, "limit": 100, "offset": off})
            rows = r.get("schedules") or r.get("data") or []
            out += rows
            if len(rows) < 100:
                return out
            off += 100
        return out

    def statuses(self, start, end):            # scope: View Conversation Messages (conversations/message.readonly)
        counts, cur = {}, None
        while True:
            p = {"locationId": LOC, "channel": "Email", "limit": 1000,
                 "startDate": start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
                 "endDate": end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")}
            if cur:
                p["cursor"] = cur
            r = self.req("GET", "/conversations/messages/export", p)
            for m in r.get("messages", []):
                if m.get("direction") == "outbound":
                    st = (m.get("status") or "none").lower()
                    counts[st] = counts.get(st, 0) + 1
            cur = r.get("nextCursor")
            if not cur or not r.get("messages"):
                return counts


    def workflows(self):                       # scope: View Workflows (workflows.readonly). Name, status, last change.
        return self.req("GET", "/workflows/", {"locationId": LOC}).get("workflows", [])

    def count(self, filters):                  # scope: View Contacts. Read-only search, 1 row asked, only "total" read.
        body = {"locationId": LOC, "page": 1, "pageLimit": 1}
        if filters:
            body["filters"] = [{"group": "AND", "filters": filters}]
        return self.req("POST", "/contacts/search", None, body).get("total")


def ms_iso(v):
    return datetime.fromtimestamp(v / 1000, timezone.utc).isoformat() if isinstance(v, (int, float)) else (v or None)


def from_api(api, now, prev=None):
    """Everything the token can read (tested Dec 2, see README 'Sources'). Totals and names only."""
    today = now.date()
    y = today - timedelta(days=1)
    camps, all_camps = [], []
    for c in api.campaigns():
        nxt = c.get("nextProcessingOn")
        if c.get("deleted") or c.get("archived"):
            continue
        row = {"name": c.get("name"), "status": c.get("emailStatus") or c.get("status"), "updated_at": ms_iso(c.get("updatedAt") or c.get("dateUpdated")),
               "at": ms_iso(c.get("dateScheduled") or nxt), "meant": c.get("totalCount"), "processed": c.get("processed"),
               "sent_counter": c.get("success"), "not_sent": c.get("error"), "skipped": c.get("failed"), "queued": c.get("queuedCount"),
               "selected_domain": c.get("selectedDomain") or ""}
        all_camps.append(row)
        if row["status"] == "scheduled" and isinstance(nxt, (int, float)):
            camps.append({"name": row["name"], "at": ms_iso(nxt), "meant": row["meant"], "scheduled": True, "status": "scheduled",
                          "selected_domain": row["selected_domain"]})
    # per ET day: emails GHL tried (all outbound), handed to the provider ("sent"), and not sent (no status = failed)
    days = dict((prev or {}).get("days") or {})
    for k in (2, 1, 0):
        d = today - timedelta(days=k)
        start = datetime.combine(d, datetime.min.time(), TZ)
        st = api.statuses(start, start + timedelta(days=1) - timedelta(milliseconds=1))
        days[d.isoformat()] = {"total": sum(st.values()), "accepted": st.get("sent", 0) + st.get("delivered", 0), "failed": st.get("none", 0),
                               "statuses": st, "complete": k > 0, "read_at": now.isoformat()}
    days = dict(sorted(days.items())[-15:])
    E, NE = {"field": "email", "operator": "exists"}, {"field": "email", "operator": "not_exists"}
    DE = {"field": "dndSettings.Email.status", "operator": "eq", "value": "active"}
    lst = {"total": api.count([]), "can_email": api.count([E, {"field": "dndSettings.Email.status", "operator": "not_eq", "value": "active"},
                                                          {"field": "validEmail", "operator": "not_eq", "value": False},
                                                          {"field": "dnd", "operator": "not_eq", "value": True}]),
           "email_dnd": api.count([E, DE]), "invalid_email": api.count([E, {"field": "validEmail", "operator": "eq", "value": False}]),
           "no_email": api.count([NE]), "dnd_all": api.count([{"field": "dnd", "operator": "eq", "value": True}])}
    wfs = [{"name": w.get("name"), "status": w.get("status"), "updated_at": w.get("updatedAt")} for w in api.workflows()]
    return {"read_at": now.isoformat(), "scheduled": camps, "campaigns": all_camps, "workflows": wfs, "list": lst, "days": days,
            "yesterday": y.isoformat(), "yesterday_statuses": days.get(y.isoformat(), {}).get("statuses", {})}


# ------------------------------------------------------------------ rating helpers
RANK = {"green": 0, "grey": 0, "amber": 1, "red": 2}


def worst(*levels):
    lv = [l for l in levels if l]
    return max(lv, key=lambda l: RANK[l]) if lv else "grey"


def rate_level(key, v):
    r = H[key]
    if v is None or "red_over" not in r:
        return "grey"
    if v > r["red_over"]:
        return "red"
    if "amber_from" in r and v >= r["amber_from"]:
        return "amber"
    return "green"


def day_rates(x):
    sent, dl = x.get("accepted", 0), x.get("delivered", 0)
    tried = sent + x.get("failed", 0)
    return {"sent": sent, "delivered": dl, "failed": x.get("failed", 0), "tried": tried,
            "complaint_pct": pct(x.get("complained", 0), dl, 3), "bounce_pct": pct(x.get("hard", 0) + x.get("soft", 0), sent),
            "hard_pct": pct(x.get("hard", 0), sent), "soft_pct": pct(x.get("soft", 0), sent),
            "block_pct": pct(x.get("blocks", 0), sent), "unsub_pct": pct(x.get("unsubscribed", 0), dl, 3),
            "click_pct": pct(x.get("clicked", 0), dl, 2), "failed_pct": pct(x.get("failed", 0), tried, 1)}


def sum_days(rows):
    keys = ("total", "accepted", "delivered", "opened", "clicked", "complained", "unsubscribed", "hard", "soft", "blocks", "failed", "rejected")
    return {k: sum(r.get(k, 0) for r in rows) for k in keys}


def is_sender_reason(text):
    t = (text or "").lower()
    return any(w in t for w in CFG["reach"]["sender_reason_words"])


def plain_reason(text):
    t = (text or "").lower()
    if "suspended" in t or "violated" in t:
        return "GHL suspended sending (policy)"
    if "blocked" in t:
        return "GHL blocked sending"
    if is_sender_reason(t):
        return "Sender not allowed"
    return text or "No reason given"


def send_rows(sends, warm_days, wname, split_failed, hint, now, win_from, win_to):
    """One row per campaign send and per warm-up day, dates win_from <= d < win_to (ET)."""
    today = now.date()
    rows = []
    for c in sends:
        at = parse(c["at"]).astimezone(TZ)
        d = at.date().isoformat()
        if not (win_from <= d < win_to):
            continue
        base = {"kind": "campaign", "name": c["name"], "date": d, "label": short_day(d), "time": at.strftime("%I:%M %p").lstrip("0")}
        if c.get("scheduled") and at > now:
            h = hint(c["name"])
            rows.append({**base, "scheduled": True, "status": "scheduled", "meant": c.get("meant") or (h["contacts"] if h else None),
                         "meant_note": None if c.get("meant") else (f"about, from {h['source']}" if h else "GHL sets the list when it starts")})
            continue
        meant = c.get("meant") or 0
        acc = c.get("accepted") or 0
        blocks = round(acc * (c.get("block_rate") or 0) / 100)
        bounced = max(0, (c.get("hard") or 0) + (c.get("soft") or 0) - blocks)
        ghl_failed, sender = split_failed(c.get("failed") or 0, c["name"])
        not_sent = max(0, meant - (c.get("processed") or 0)) if c.get("status") in ("paused", "pause", "complete") else 0
        reached = c.get("delivered") or 0
        rows.append({**base, "scheduled": False, "status": c.get("status"), "meant": meant, "reached": reached, "not_reached": max(0, meant - reached),
                     "why": {"ghl": ghl_failed + not_sent, "ghl_failed": ghl_failed, "not_sent": not_sent, "sender": sender,
                             "bounced": bounced, "provider": blocks + (c.get("rejected") or 0), "skipped": c.get("skipped") or 0},
                     "clicked": c.get("clicked"), "processed": c.get("processed"), "accepted": acc})
    for d, x in warm_days.items():
        if not (win_from <= d < win_to) or not x or not x.get("total"):
            continue
        ghl_failed, sender = split_failed(x.get("failed", 0), wname)
        done = x.get("complete", d < today.isoformat())
        rows.append({"kind": "warmup", "name": wname, "date": d, "label": short_day(d), "time": "today so far" if not done else "all day",
                     "scheduled": False, "status": "partial" if not done else "done", "meant": x["total"], "reached": x.get("delivered", 0),
                     "not_reached": max(0, x["total"] - x.get("delivered", 0)),
                     "why": {"ghl": ghl_failed, "ghl_failed": ghl_failed, "not_sent": 0, "sender": sender,
                             "bounced": max(0, x.get("hard", 0) + x.get("soft", 0) - x.get("blocks", 0)),
                             "provider": x.get("blocks", 0) + x.get("rejected", 0), "skipped": None},
                     "clicked": x.get("clicked")})
    return rows


def warm_enrolled(w, WM, now):
    """WU 5 contacts in it now: read every update from GHL's own workflow-list numbers; the hand-read value only if never read."""
    e = (w or {}).get("enrolled")
    if e:
        at = parse(e["read_at"])
        return {"active": e.get("active"), "total_enrolled": e.get("total"), "enrolled_read_at": e["read_at"], "enrolled_read_label": label_time(at),
                "enrolled_how": "read from GHL's workflow list numbers", "enrolled_stale": (now - at).total_seconds() / 3600 > CFG["stale_hours"]}
    return {"active": WM.get("active"), "total_enrolled": WM.get("total"), "enrolled_read": WM.get("read"), "enrolled_how": WM.get("how")}


# ------------------------------------------------------------------ "Needs attention" flags (top of the page)
# Flag 1 (DATA OUT OF DATE) is worked out in index.html from the browser's own clock, so it shows even if no update runs.
# The others are built here from the latest reads. Each names the sections it affects; index.html tags those sections.
ORDER = ["blocked", "into_block", "warmup", "not_delivering", "sender", "stale", "health", "xcheck", "changed", "big_send", "nothing"]


def attention(ui, A, now, sending, ghl_stale, ghl_at, api_at, metrics, upcoming, big, mail_level, gap, ns, wname, wy, w, xcheck):
    out, dom = [], CFG["sending_domain"]
    ghl_lbl = label_time(ghl_at) if ghl_at else None
    api_lbl = label_time(api_at) if api_at else None

    def add(fid, level, label, text, sections, cmd, read_label, key=None, v=None):
        # v = the values the page's plain-words text (config.json → plain) fills in. label/text stay as before:
        # they go in the Details line and in the GitHub alert email.
        out.append({"id": fid, "key": key or fid, "level": level, "label": label, "text": text, "sections": sections,
                    "cmd": cmd, "read_label": read_label, "vars": v or {}})

    def md(d):                       # "Nov 21" from a date or ISO time
        try:
            return parse(d).strftime("%b %-d") if "T" in str(d) else datetime.fromisoformat(str(d)[:10]).strftime("%b %-d")
        except Exception:
            return str(d)

    def short_name(nm):              # "3.0 - ISLA Application Approved > Shopify…" → "ISLA Application Approved"
        return re.sub(r"^\s*[\d.]+\s*[-–:]\s*", "", (nm or "").split(" > ")[0]).strip() or nm

    # 2. SENDING BLOCKED (and recently blocked)
    blocked_now = bool(sending and sending["state"] == "blocked" and not sending["expired"])
    if blocked_now:
        add("blocked", "red", "Sending blocked",
            f"GHL is blocking all NBR email until {sending['until_label'] or 'further notice'}. GHL's reason: “{re.sub(r' ?The services will resume.*$', '', sending['title'] or 'no reason given')}” "
            "Nothing sent before then reaches anyone.", ["email", "next"], "mac_read", ghl_lbl,
            v={"kind": "now", "until": sending['until_label'] or 'further notice'})
    else:
        lb = ui.get("last_blocked") or {}
        lb_until = parse(lb["until"]) if lb.get("until") else None
        if sending and sending["state"] == "blocked" and sending["expired"]:
            add("blocked", "amber", "Sending was blocked",
                f"The last read showed GHL blocking email until {sending['until_label']}. That time has passed, but no read since then "
                "has confirmed sending is back. Run the update to check.", ["email", "next"], "mac_read", ghl_lbl,
                v={"kind": "expired", "until": sending['until_label']})
        elif lb_until and timedelta(0) <= now - lb_until <= timedelta(hours=48):
            add("blocked", "amber", "Sending was blocked",
                f"GHL blocked NBR email until {label_time(lb_until)} (“{lb.get('title') or 'no reason given'}”). It is back now, "
                "but GHL blocks again quickly if bounces and provider blocks stay high: watch section 1.", ["email", "next"], "mac_read", ghl_lbl,
                v={"kind": "recent", "until": label_time(lb_until)})

    # 3. SENDING INTO A BLOCK: a live automation or a campaign still sending while GHL blocks
    autos = ui.get("automations") or []
    if blocked_now:
        hit = [a for a in autos if a.get("status") == "published" and (a.get("yday") or {}).get("failed")]
        if not hit and w.get("status") == "published" and wy.get("failed"):
            hit = [{"name": wname, "yday": {"failed": wy["failed"]}}]
        for a in hit:
            add("into_block", "red", "Sending into a block",
                f"{a['name']} is published and still sending: {n(a['yday']['failed'])} of its emails failed yesterday because GHL is blocking email. "
                "Every send now lands on a blocked account.", ["next", "email"], "mac_read", ghl_lbl, key="into_block:" + a["name"],
                v={"kind": "automation", "name": a["name"], "short": short_name(a["name"]), "count": n(a['yday']['failed'])})
        until = parse(sending["until"]) if sending.get("until") else None
        for r in upcoming:
            at = parse(r["at"]) if r.get("at") else datetime.fromisoformat(r["date"] + "T00:00:00").replace(tzinfo=TZ)
            if until and at <= until:
                add("into_block", "red", "Sending into a block", f"{r['name']} is scheduled for {r['label']}, {r['time']} ET, before the block lifts "
                    f"({sending['until_label']}). It would fail.", ["next"], "api_run", api_lbl, key="into_block:" + r["name"],
                    v={"kind": "campaign", "name": r["name"], "short": short_name(r["name"]), "when": f"{r['label']}, {r['time']} ET", "until": sending['until_label']})

    # 3b. THE WARM-UP IS SENDING AGAIN (PJ, Dec 10): WU 5 is finished. Red whenever it has contacts in it or sent anything
    #     yesterday or today (on Nov 30 contacts were re-added and it sent into a block).
    wdays = {d: x for d, x in (ui.get("warmup_days") or {}).items() if x}
    en = (w or {}).get("enrolled") or {}
    yd, td = (now.date() - timedelta(days=1)).isoformat(), now.date().isoformat()
    recent = [d for d in (yd, td) if (wdays.get(d) or {}).get("total")]
    if en.get("active", 0) > 0 or recent:
        last = max(recent) if recent else None
        start = last
        while start and (wdays.get((Date.fromisoformat(start) - timedelta(days=1)).isoformat()) or {}).get("total"):
            start = (Date.fromisoformat(start) - timedelta(days=1)).isoformat()
        sent = sum((wdays.get(d) or {}).get("total", 0) for d in wdays if start and start <= d <= last) if start else 0
        failed = sum((wdays.get(d) or {}).get("failed", 0) for d in wdays if start and start <= d <= last) if start else 0
        asince = ui.get("warmup_active_since")
        parts = []
        if en.get("active", 0) > 0:
            parts.append(f"{n(en['active'])} contacts are in it" + (f" (since {label_time(parse(asince))})" if asince else ""))
        if sent:
            parts.append(f"it has sent {n(sent)} emails since {md(start)}" + (f", {n(failed)} of them failed" if failed else ""))
        what = " and ".join(parts) + "."
        add("warmup", "red", "The warm-up is sending again", f"{wname}: {what[0].upper() + what[1:]}", ["next", "email"], "mac_read", ghl_lbl,
            key="warmup:" + wname, v={"name": wname, "short": short_name(wname), "what": what[0].upper() + what[1:],
                                      "active": n(en.get("active", 0)), "sent": n(sent), "since": md(start) if start else None})

    # 4. AUTOMATION NOT DELIVERING: live, has email steps, tried to send in the last 7 days, delivered 0
    for a in autos:
        d7 = a.get("d7") or {}
        if a.get("status") == "published" and a.get("email_steps") and d7.get("total") and not d7.get("delivered"):
            since = f"0 delivered since {short_day(a['first_zero'])}" if a.get("first_zero") else "0 delivered in the last 21 days or more"
            add("not_delivering", "red", "Automation not delivering",
                f"{a['name']}: {since} ({n(d7['total'])} email{'s' if d7['total'] != 1 else ''} tried in the last 7 days, {n(d7.get('failed'))} failed). People who trigger it get nothing.",
                ["reach"], "mac_read", ghl_lbl, key="not_delivering:" + a["name"],
                v={"kind": "automation", "name": a["name"], "short": short_name(a["name"]), "since": md(a["first_zero"]) if a.get("first_zero") else "3+ weeks ago",
                   "since_text": f"Since {md(a['first_zero'])}" if a.get("first_zero") else "For 3 weeks or more",
                   "since_text_l": f"since {md(a['first_zero'])}" if a.get("first_zero") else "for 3 weeks or more",
                   "tried": n(d7["total"]), "failed": n(d7.get("failed"))})

    # 5. WRONG OR BLANK SENDER: live automation steps and scheduled campaigns
    for a in autos:
        if a.get("status") != "published":
            continue
        bad = [s for s in a.get("senders") or [] if s.get("from_domain") != dom]
        if bad:
            steps = "; ".join(f"“{s['step']}” " + ("has a blank From" if not s["from_domain"] else f"sends from @{s['from_domain']}") for s in bad[:4])
            more = f" (+{len(bad) - 4} more)" if len(bad) > 4 else ""
            add("sender", "red", "Wrong or blank sender",
                f"{a['name']}: {steps}{more}. Live emails must send from an @{dom} address, or they fail or land in spam.",
                ["reach"], "mac_read", ghl_lbl, key="sender:" + a["name"],
                v={"kind": "automation", "name": a["name"], "short": short_name(a["name"]), "steps": len(bad),
                   "blank": sum(1 for s in bad if not s["from_domain"]), "domain": dom})
    seen = set()
    sched = [c for c in ui.get("sends") or [] if c.get("scheduled") and parse(c["at"]) > now]
    for c in sched + [dict(x, from_domain=None) for x in A.get("scheduled") or []]:
        if c["name"] in seen:
            continue
        seen.add(c["name"])
        probs = []
        if c.get("from_domain") is not None and c.get("from_domain") != dom:
            probs.append("a blank From" if not c["from_domain"] else f"a From address @{c['from_domain']}")
        sd = (c.get("selected_domain") or "").lower()
        if "selected_domain" in c and sd != dom:
            probs.append("Sender Domain set to All Domains / rotate" if sd in ("", "all", "rotate", "all domains") else f"Sender Domain {sd}")
        if probs:
            add("sender", "red", "Wrong or blank sender", f"Scheduled campaign {c['name']} has " + " and ".join(probs) +
                f". It should send from @{dom} with that Sender Domain.", ["next", "reach"], "api_run", api_lbl, key="sender:" + c["name"],
                v={"kind": "campaign", "name": c["name"], "short": short_name(c["name"]), "domain": dom})

    # 6. NEW OR CHANGED, NOT IN THE PLAN (config.json → plan)
    plan = CFG.get("plan") or {}
    if plan.get("workflows") is not None:
        nk = lambda s: re.sub(r"[^a-z0-9]+", "", (s or "").lower())     # the Mac read drops & and quotes from names
        steps_by = {nk(a["name"]): a.get("email_steps") for a in autos}
        pw = {nk(k): v for k, v in plan["workflows"].items()}
        wl = A.get("workflows") if A.get("workflows") and (not ghl_at or (api_at and api_at > ghl_at)) else \
            [{"name": a["name"], "status": a["status"], "updated_at": a.get("updated_at")} for a in autos]
        for x in wl or []:
            p = pw.get(nk(x["name"]))
            es = steps_by.get(nk(x["name"]), p.get("email_steps") if p else None)
            if x.get("status") != "published" or es == 0:
                continue
            when = label_time(parse(x["updated_at"])) if x.get("updated_at") else "an unknown time"
            if not p:
                what = f"New automation {x['name']} is published (last changed {when})" + ("" if es else " and may send email")
            elif p.get("status") != "published":
                what = f"{x['name']} was published or resumed (last changed {when}); the plan has it as {p.get('status')}"
            elif p.get("updated_at") != x.get("updated_at"):
                what = f"{x['name']} was changed {when}, after the plan was read"
            else:
                continue
            add("changed", "amber", "New or changed, not in the plan", what + ". Counts may be off until config.json is updated.",
                ["next", "reach"], "plan_update", api_lbl or ghl_lbl, key="changed:" + x["name"],
                v={"kind": "automation", "name": x["name"], "short": short_name(x["name"]), "when": when})
        for c in A.get("campaigns") or []:
            if c.get("status") not in ("scheduled", "active", "processing", "running", "resumed"):
                continue
            p = {nk(k): v for k, v in (plan.get("campaigns") or {}).items()}.get(nk(c["name"]))
            when = label_time(parse(c["updated_at"])) if c.get("updated_at") else "an unknown time"
            if not p:
                what = f"New campaign {c['name']} is {c['status']} (last changed {when})"
            elif p.get("status") != c.get("status"):
                what = f"Campaign {c['name']} went from {p.get('status')} to {c['status']} ({when})"
            elif p.get("updated_at") != c.get("updated_at"):
                what = f"Campaign {c['name']} was changed {when}, after the plan was read"
            else:
                continue
            at = parse(c["at"]) if c.get("at") else None
            soon = bool(at and c.get("status") == "scheduled" and now <= at <= now + timedelta(hours=(CFG.get("plain") or {}).get("changed_soon_hours", 48)))
            add("changed", "amber", "New or changed, not in the plan", what + ". Counts may be off until config.json is updated.",
                ["next", "reach"], "plan_update", api_lbl, key="changed:" + c["name"],
                v={"kind": "campaign_soon" if soon else "campaign", "name": c["name"], "short": short_name(c["name"]), "when": when,
                   "at": label_time(at) if at else None})

    # 7. BIG SEND WHILE HEALTH IS RED
    if big and mail_level in ("amber", "red"):
        for r in big[:4]:
            add("big_send", "amber", "Big send while health is " + mail_level,
                f"{r['name']} ({r['label']}, {r['time']} ET) goes to about {n(r['meant'])} contacts while email health is {mail_level}. "
                "A big send now can push bounces and blocks higher.", ["next"], "api_run", api_lbl, key="big_send:" + r["name"],
                v={"name": r["name"], "short": short_name(r["name"]), "when": f"{r['label']}, {r['time']} ET", "contacts": n(r['meant'])})

    # 8. HEALTH OVER THE LINE (thresholds in config.json → health)
    over = [m for m in metrics if m["key"] in ("bounce_pct", "block_pct", "complaint_pct", "failed_pct") and m["level"] in ("amber", "red")]
    if over:
        lv = "red" if any(m["level"] == "red" for m in over) else "amber"
        add("health", lv, "Health over the line",
            "; ".join(f"{m['label']} {m['value']}% on {m['day_label']} " + (f"(red over {H[m['key']]['red_over']}%)" if m["level"] == "red" else f"(amber from {H[m['key']].get('amber_from')}%)")
                      for m in over) + ". Details in section 1.",
            ["email"], "mac_read", ghl_lbl, v={"keys": [m["key"] for m in over], "day": over[0].get("day_label")})

    # 9. NOTHING GOING OUT
    if gap >= ns["gap_days_amber"]:
        add("nothing", "amber", "Nothing going out",
            f"No campaign is scheduled for {gap} days of the next {ns['window_days']} (the warm-up workflow isn't counted). "
            "Engaged contacts hear nothing from NBR until one is scheduled.", ["next"], "api_run", api_lbl,
            v={"kind": "all" if gap >= ns['window_days'] else "some", "gap": gap, "window": ns['window_days']})

    # Mac read vs API: more than 5% apart on the same number
    if xcheck:
        add("xcheck", "amber", "Sources disagree",
            "The Mac read and the GHL API differ by more than 5%: " + "; ".join(
                f"{x['what']} ({x['date']}): Mac {n(x['mac'])}, API {n(x['api'])} ({x['diff_pct']}%)" for x in xcheck[:4]) +
            ". The page shows the API number; check before using it.", ["email", "reach"], "mac_read", ghl_lbl,
            v={"what": xcheck[0]["what"], "day": "today" if xcheck[0]["date"] == "today" else md(xcheck[0]["date"]),
               "mac": n(xcheck[0]["mac"]), "api": n(xcheck[0]["api"]), "more": len(xcheck) - 1})

    out.sort(key=lambda f: (0 if f["level"] == "red" else 1, ORDER.index(f["id"])))
    return out


# ------------------------------------------------------------------ build
# ------------------------------------------------------------------ Sending pauses history (history.json, kept for good)
# Every GHL pause or limit, plus any day GHL held back emails, so it doesn't drop off after 14 days. Totals only.
# Rows seeded by hand have "seeded": true and their own source. New rows are added when a read sees a new GHL notice,
# or a day with GHL-failed sends that no row covers. Failed sends per day use the page's rule (API when complete, else Mac).
def _day(x):
    return str(x)[:10] if x and len(str(x)) >= 10 else None


def md_(d):                          # "Dec 9" from an ISO date
    return datetime.fromisoformat(str(d)[:10]).strftime("%b %-d")


def update_history(now, sending, ui, fday, d14):
    path = os.path.join(ROOT, "history.json")
    Hs = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    Hs.setdefault("pauses", []); Hs.setdefault("warnings", []); fd = Hs.setdefault("failed_days", {})
    HW = CFG["history"]
    # Hand-written rows and warning emails live in config.json (history.seeded / history.warnings), so a publish that starts
    # from the repo's history.json never loses an edit. They replace the row with the same id; computed fields are kept.
    byid = {r.get("id"): r for r in Hs["pauses"]}
    for seed in HW.get("seeded", []):
        r = byid.get(seed["id"])
        if r is None:
            Hs["pauses"].append(dict(seed, seeded=True))
        else:
            for k in [k for k in r if k not in seed and k not in ("failed", "failed_days")]:
                r.pop(k)
            r.update(seed, seeded=True)
    if "warnings" in HW:
        Hs["warnings"] = HW["warnings"]
    for d in d14:
        f = fday(d)
        if f is not None:
            fd[d] = {"failed": f["failed"], "src": f["src"]}
    Hs["failed_days"] = fd = dict(sorted(fd.items()))
    P = Hs["pauses"]
    # 1. a GHL notice (blocked / limited): extend the open row, or add one
    if sending and sending.get("state") in ("blocked", "limited") and ui.get("read_at"):
        seen = parse(ui["read_at"])
        until = sending.get("until")
        text = sending.get("title") or ""
        reason = next((k for k in HW["reasons"] if k != "_how" and k in text.lower()), "other")
        row = next((r for r in reversed(P) if r.get("kind") in ("blocked", "limited") and r.get("end") and len(r["end"]) > 10
                    and parse(r["end"]) >= seen - timedelta(days=1)), None)
        if row:
            if until and parse(until) > parse(row["end"]):
                row["notes"] = (row.get("notes", "") + f" GHL moved the end from {label_time(parse(row['end']))} to {label_time(parse(until))}.").strip()
                row["end"] = until
            row["ghl_text"] = text or row.get("ghl_text")
        else:
            start = seen.astimezone(TZ).date()
            while fd.get((start - timedelta(days=1)).isoformat(), {}).get("failed"):
                start -= timedelta(days=1)
            P.append({"id": start.isoformat(), "kind": sending["state"], "start": start.isoformat(), "end": until or seen.isoformat(),
                      "what": HW["what"][sending["state"]].format(reason=HW["reasons"][reason]), "ghl_text": text,
                      "source": HW["sources"]["notice"].format(seen=label_time(seen)), "auto": True})
    # 2. days with GHL-failed sends that no row covers
    def covered(d):
        for r in P:
            a, b = _day(r.get("start")), _day(r.get("end"))
            if a and b and (Date.fromisoformat(a) - timedelta(days=1)).isoformat() <= d <= (Date.fromisoformat(b) + timedelta(days=1)).isoformat():
                return True
        return False
    for d, x in fd.items():
        if not x.get("failed") or covered(d):
            continue
        prevd = (Date.fromisoformat(d) - timedelta(days=1)).isoformat()
        row = next((r for r in P if r.get("kind") == "failed_only" and _day(r.get("end")) == prevd), None)
        if row:
            row["end"] = d
        else:
            P.append({"id": d, "kind": "failed_only", "start": d, "end": d, "what": HW["what"]["failed_only"], "ghl_text": None,
                      "source": HW["sources"]["failed_days"], "auto": True})
    # 3. emails that failed in each row (sum of failed_days in its days)
    for r in P:
        a, b = _day(r.get("start")), _day(r.get("end"))
        if r.get("failed_fixed") is not None:      # seeded with its own count (days older than the read's daily counts)
            r["failed"], r["failed_days"] = r["failed_fixed"], ((Date.fromisoformat(b) - Date.fromisoformat(a)).days + 1) if a and b else 0
            continue
        if not (a and b):
            r["failed"], r["failed_days"] = None, 0
            continue
        ks = [k for k in fd if a <= k <= b]
        r["failed"] = sum(fd[k]["failed"] or 0 for k in ks) if ks else None
        r["failed_days"] = len(ks)
    P.sort(key=lambda r: r.get("start") or "")
    json.dump(Hs, open(path, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(path, "a").write("\n")
    return Hs


def recovery_checks(now, sending, ui, days, fday, d14, gmail, Hs):
    """'Is it really working?' (config.json → recovery). Each line: pass / notyet / notread."""
    RC, out = CFG["recovery"], []
    T = RC["text"]
    def add(key, status, detail, **v):
        out.append({"key": key, "status": status, "label": T[key]["label"], "short": T[key]["short"], "detail": detail.format(**v) if v else detail})
    read = bool(ui.get("read_at"))
    paused = bool(sending and sending.get("state") in ("blocked", "limited") and not sending.get("expired"))
    # the last pause (any kind) and the day it ended
    ends = [_day(r.get("end")) for r in Hs.get("pauses", []) if _day(r.get("end"))]
    last_end = max(ends) if ends else None
    # 1. GHL is letting emails out
    fl = [(d, fday(d)) for d in d14]
    fl = [(d, f) for d, f in fl if f is not None]
    quiet = 0
    for d, f in reversed(fl):
        if f["failed"]:
            break
        quiet += 1
    lastf = next(((d, f) for d, f in reversed(fl) if f["failed"]), None)
    if not read:
        add("letting_out", "notread", T["letting_out"]["notread"])
    elif paused:
        add("letting_out", "notyet", T["letting_out"]["paused"], until=sending.get("until_label") or "further notice")
    elif quiet >= RC["quiet_days"]:
        add("letting_out", "pass", T["letting_out"]["pass"], days=quiet)
    else:
        add("letting_out", "notyet", T["letting_out"]["notyet"], count=n(lastf[1]["failed"]) if lastf else "some", day=short_day(lastf[0]) if lastf else "a recent day")
    # 2. tested at real volume since the last pause ended (days after the end day; Mac "sent" = handed to Gmail, Outlook and others)
    # Pass only if a day in the last volume_recent_days had volume_min_sent+; the first such day after the pause stays as evidence.
    after = sorted((d, x) for d, x in days.items() if x.get("complete") and (not last_end or d > last_end))
    big_days = [(d, x) for d, x in after if x.get("accepted", 0) >= RC["volume_min_sent"]]
    first, lastt = (big_days[0], big_days[-1]) if big_days else (None, None)
    recent_from = (now.date() - timedelta(days=RC["volume_recent_days"])).isoformat()
    endl = short_day(last_end) if last_end else "the last pause"
    if not read:
        add("volume", "notread", T["volume"]["notread"])
    elif lastt and lastt[0] >= recent_from:
        add("volume", "pass", T["volume"]["pass"], count=n(first[1]["accepted"]), day=short_day(first[0]), end=endl,
            last=short_day(lastt[0]), last_count=n(lastt[1]["accepted"]))
    else:
        add("volume", "notyet", T["volume"]["notyet_old" if lastt else "notyet"], end=endl, min=n(RC["volume_min_sent"]),
            days=RC["volume_recent_days"], last=short_day(lastt[0]) if lastt else None, last_count=n(lastt[1]["accepted"]) if lastt else None)
    out[-1]["last_tested"] = md_(lastt[0]) if lastt else None
    # 3. bounces (and GHL's block rate) on the last day with enough sends
    big = [(d, x) for d, x in sorted(days.items()) if x.get("complete") and x.get("accepted", 0) >= RC["bounce_day_min_sent"]]
    if not big:
        add("bounces", "notread", T["bounces"]["notread"], min=n(RC["bounce_day_min_sent"]))
    else:
        d, x = big[-1]
        r = day_rates(x)
        ok = (r["bounce_pct"] or 0) < RC["bounce_under_pct"] and (r["block_pct"] or 0) < RC["block_under_pct"]
        add("bounces", "pass" if ok else "notyet", T["bounces"]["pass" if ok else "notyet"], day=short_day(d), sent=n(x["accepted"]),
            bounce=r["bounce_pct"], block=r["block_pct"], bmax=RC["bounce_under_pct"], kmax=RC["block_under_pct"])
    # 4. Gmail verdict (Google Postmaster through GHL)
    v = (gmail or {}).get("verdict")
    if not (gmail or {}).get("connected") or not v:
        add("gmail", "notread", T["gmail"]["notread"])
    elif v.upper() in RC["gmail_not_ok"]:
        add("gmail", "notyet", T["gmail"]["notyet"], why=RC["gmail_reasons"].get((gmail.get("verdict_reason") or "").upper(), "Google gives no reason"))
    else:
        add("gmail", "pass", T["gmail"]["pass"])
    # 4b. Gmail is accepting our email: Postmaster delivery error rate on the latest day, with the 7-day trend
    pdays = [x for x in ((ui.get("postmaster") or {}).get("days") or []) if x.get("error_rate") is not None]
    if not pdays:
        add("gmail_errors", "notread", T["gmail_errors"]["notread"])
    else:
        sent = lambda x: (days.get(x["date"]) or {}).get("accepted")     # emails GHL sent that day (all providers)
        last = pdays[-1]
        rate = round(100 * last["error_rate"], 1)
        trend = " · ".join(f"{md_(x['date'])} {round(100 * x['error_rate'], 1):g}%" for x in pdays[-7:])
        mx, mn = RC["gmail_error_under_pct"], RC["gmail_min_sent"]
        words = lambda r: RC["gmail_error_words"]["most"] if r >= 50 else RC["gmail_error_words"]["many"]
        if sent(last) is not None and sent(last) < mn:
            # too few emails that day to tell: judge on the last day with enough emails, if any
            enough = next((x for x in reversed(pdays) if (sent(x) or 0) >= mn), None)
            er = round(100 * enough["error_rate"], 1) if enough else None
            fails = enough is not None and er >= mx
            add("gmail_errors", "notyet" if fails else "toofew", T["gmail_errors"]["toofew_fail" if fails else "toofew"],
                sent=n(sent(last)), rate=f"{rate:g}", day=short_day(last["date"]), max=mx, trend=trend, min=mn,
                eday=short_day(enough["date"]) if enough else "none yet", erate=f"{er:g}" if enough else "–")
            out[-1].update({"rate": er if fails else rate, "date": enough["date"] if fails else last["date"],
                            "date_label": md_(enough["date"]) if fails else md_(last["date"]), "how_many": words(er if fails else rate),
                            "toofew_since": md_(enough["date"]) if enough else None})
        else:
            ok = rate < mx
            add("gmail_errors", "pass" if ok else "notyet", T["gmail_errors"]["pass" if ok else "notyet"], rate=f"{rate:g}", day=short_day(last["date"]),
                max=mx, trend=trend)
            out[-1].update({"rate": rate, "date": last["date"], "date_label": md_(last["date"]), "how_many": words(rate)})
    # 5. email numbers fresh (the page re-checks this with the browser clock)
    age = (now - parse(ui["read_at"])).total_seconds() / 3600 if read else None
    if age is None:
        add("fresh", "notread", T["fresh"]["notread"])
    else:
        add("fresh", "pass" if age < RC["fresh_hours"] else "notyet", T["fresh"]["pass" if age < RC["fresh_hours"] else "notyet"],
            when=label_time(parse(ui["read_at"])), hours=RC["fresh_hours"])
        out[-1]["read_at"], out[-1]["limit_h"] = ui["read_at"], RC["fresh_hours"]
    # 6. automations delivering
    autos = ui.get("automations")
    if not autos:
        add("automations", "notread", T["automations"]["notread"])
    else:
        zero = [a for a in autos if a.get("status") == "published" and a.get("email_steps") and (a.get("d7") or {}).get("total") and not (a.get("d7") or {}).get("delivered")]
        if zero:
            nm = lambda a: re.sub(r"^\s*[\d.]+\s*[-–:]\s*", "", a["name"].split(" > ")[0]).strip()
            add("automations", "notyet", T["automations"]["notyet"], count=len(zero), names=", ".join(nm(a) for a in zero[:3]))
        else:
            add("automations", "pass", T["automations"]["pass"])
    # trend only (not a pass/fail line): opens and clicks per day, last 7 complete days (opens are inflated by Apple Mail)
    eng = [(d, x) for d, x in sorted(days.items()) if x.get("complete")][-7:]
    engagement = None
    if eng:
        dl, op, cl = (sum(x.get(k, 0) for _, x in eng) for k in ("delivered", "opened", "clicked"))
        engagement = {"from": md_(eng[0][0]), "to": md_(eng[-1][0]), "open_pct": pct(op, dl, 1) if dl else None, "clicks": cl, "delivered": dl,
                      "days": [{"label": md_(d), "open_pct": pct(x.get("opened", 0), x.get("delivered", 0), 1) if x.get("delivered") else None,
                                "clicks": x.get("clicked", 0), "delivered": x.get("delivered", 0)} for d, x in eng]}
    return {"items": out, "last_end": last_end, "last_end_label": endl, "engagement": engagement}


def build(ui, api_src, now, store=None):
    today = now.date()

    yday = (today - timedelta(days=1)).isoformat()
    stale_h = CFG["stale_hours"]
    ghl_at = parse(ui["read_at"]) if ui.get("read_at") else None
    ghl_age = (now - ghl_at).total_seconds() / 3600 if ghl_at else None
    ghl_stale = ghl_age is None or ghl_age > stale_h
    days = ui.get("days", {})
    A = api_src or {}
    SRC = CFG.get("api_sources", {})
    api_at = parse(A["read_at"]) if A.get("read_at") else None
    # Per-day "GHL tried / not sent" from the API (every 6 h) when switched on; the Mac read stays as a cross-check.
    adays = {d: x for d, x in (A.get("days") or {}).items() if x.get("complete")} if SRC.get("day_counts") else {}
    xcheck = []
    for d, a in sorted((A.get("days") or {}).items()):
        m = days.get(d)
        if not (a.get("complete") and m and m.get("complete")):
            continue
        for k, lab in (("total", "emails GHL tried"), ("accepted", "emails handed to providers"), ("failed", "failed sends")):
            mv, av = m.get(k) or 0, a.get(k) or 0
            if max(mv, av) >= 50 and abs(mv - av) > 0.05 * max(mv, av):
                xcheck.append({"date": d, "what": lab, "mac": mv, "api": av, "diff_pct": round(100 * abs(mv - av) / max(mv, av), 1)})

    def fday(d):        # failed / tried for a day: API when switched on and complete, else the Mac read
        if d in adays:
            return {"failed": adays[d]["failed"], "tried": adays[d]["total"], "src": "api"}
        x = days.get(d)
        if x and x.get("complete"):
            return {"failed": x.get("failed", 0), "tried": x.get("accepted", 0) + x.get("failed", 0), "src": "mac"}
        return None
    # Only complete days count. "Yesterday" exists only if a read made after midnight covered all of it.
    ydata = days.get(yday) if days.get(yday, {}).get("complete") else None
    last_full = max([d for d, x in days.items() if x.get("complete")], default=None)
    rate_day = yday if ydata else last_full
    rate_label = "Yesterday" if ydata else (f"{short_day(last_full)} (latest full day read)" if last_full else None)
    d14 = [(today - timedelta(days=i)).isoformat() for i in range(14, 0, -1)]
    d7 = d14[-7:]
    rows7 = [days[d] for d in d7 if days.get(d, {}).get("complete")]
    pm = ui.get("postmaster") or {}
    pm_days = {x["date"]: x for x in pm.get("days", [])}

    # ---- trends (14 days)
    trend = []
    for d in d14:
        x = days.get(d)
        r = day_rates(x) if x and x.get("complete") else None
        g = pm_days.get(d)
        row = {"date": d, "label": short_day(d), "read": bool(r),
               "gmail_spam_pct": round(100 * g["spam"], 3) if g and g.get("spam") is not None else None}
        if r:
            row.update({k: r[k] for k in ("sent", "delivered", "failed", "tried", "complaint_pct", "bounce_pct", "hard_pct", "soft_pct",
                                          "block_pct", "unsub_pct", "click_pct", "failed_pct")})
        f = fday(d)
        if f and f["src"] == "api":
            row.update({"failed": f["failed"], "tried": f["tried"], "failed_pct": pct(f["failed"], f["tried"], 1), "failed_src": "api"})
        trend.append(row)

    # ---- health metrics for the rated day
    rd = day_rates(days[rate_day]) if rate_day else None
    enough = bool(rd and rd["sent"] >= H["min_sent"])
    few = {"sent": rd["sent"], "min": H["min_sent"]} if rd and not enough else None
    pm_spam = None
    lastpm = [x for x in pm.get("days", []) if x.get("spam") is not None]
    if lastpm:
        pm_spam = {"date": lastpm[-1]["date"], "pct": round(100 * lastpm[-1]["spam"], 3)}
    metrics = []

    def metric(key, value, level=None, note=None, src="GHL email reporting (daily Mac read)", day=None):
        cfg = H.get(key, {})
        if "amber_from" in cfg:
            th = f"green under {cfg['amber_from']}% · amber {cfg['amber_from']}–{cfg['red_over']}% · red over {cfg['red_over']}%"
        elif "red_over" in cfg:
            th = f"red over {cfg['red_over']}%"
        else:
            th = "trend only"
        lv = level or (rate_level(key, value) if (enough or key == "gmail_spam_pct") else "grey")
        metrics.append({"key": key, "label": cfg.get("label", key), "how": cfg.get("how"), "value": value, "level": lv, "day_label": short_day(day or rate_day) if (day or rate_day) else None,
                        "thresholds": th, "note": note, "source": src})

    if rd:
        metric("complaint_pct", rd["complaint_pct"], note=f"{n(days[rate_day].get('complained', 0))} complaints")
        metric("gmail_spam_pct", pm_spam["pct"] if pm_spam else None,
               note=(f"Google's figure for {short_day(pm_spam['date'])} (Google reports 1–2 days late)" if pm_spam else "Not connected yet"),
               src="Google Postmaster, through GHL's Postmaster connection" if pm.get("connected") else "Not connected yet")
        metric("bounce_pct", rd["bounce_pct"], note=f"hard {rd['hard_pct']}% · soft {rd['soft_pct']}%")
        metric("block_pct", rd["block_pct"], note=f"{n(days[rate_day].get('blocks', 0))} blocked by Gmail, Outlook and others")
        metric("unsub_pct", rd["unsub_pct"], note=f"{n(days[rate_day].get('unsubscribed', 0))} unsubscribes")
        fy = fday(yday) if yday in adays else None    # the API has yesterday even when the Mac hasn't read it yet
        if fy:
            fv = pct(fy["failed"], fy["tried"], 1)
            metric("failed_pct", fv, level=rate_level("failed_pct", fv) if fy["tried"] >= H["min_sent"] else "grey",
                   note=f"{n(fy['failed'])} of {n(fy['tried'])} emails GHL tried were not sent (yesterday)", src="GHL API (GitHub, every 6 h)", day=yday)
        else:
            metric("failed_pct", rd["failed_pct"], note=f"{n(rd['failed'])} of {n(rd['tried'])} emails GHL tried were not sent")
        metric("click_pct", rd["click_pct"], level="grey", note=f"{n(days[rate_day].get('clicked', 0))} clicks · trend only")

    # ---- GHL sending status
    s = ui.get("sending") or {}
    sending, send_level = None, None
    if s.get("state"):
        until = parse(s["until"]) if s.get("until") else None
        expired = bool(until and until <= now and s["state"] != "normal")
        sending = {"state": s["state"], "title": s.get("title"), "until": s.get("until"), "until_label": label_time(until) if until else None,
                   "read_label": label_time(ghl_at) if ghl_at else None, "expired": expired, "stale": ghl_stale}
        if expired or ghl_stale:
            send_level = "amber"            # we can't confirm today's state: no newer read
        else:
            send_level = "red" if s["state"] in H["ghl_sending"]["red_if"] else "amber" if s["state"] in H["ghl_sending"]["amber_if"] else "green"

    # ---- Gmail / Postmaster
    comp = pm.get("compliance")
    verdict = (pm.get("verdict") or {}).get("state")
    comp_level = None
    if comp:
        comp_level = "red" if comp != H["gmail_compliance"]["red_if_not"] else ("amber" if verdict in H["gmail_compliance"]["amber_if_verdict"] else "green")
    nice = {"SPF_AND_DKIM": "SPF and DKIM", "DMARC_ALIGNMENT": "DMARC alignment (From header)", "DMARC_POLICY": "DMARC policy",
            "ENCRYPTION": "Encryption (TLS)", "USER_REPORTED_SPAM_RATE": "Spam rate under 0.3%", "DNS_RECORDS": "DNS records (PTR)"}
    reqs = pm.get("requirements_subdomain") or pm.get("requirements_domain") or []
    last_pm = pm_days.get(max(pm_days)) if pm_days else None
    gmail = {"connected": pm.get("connected", False), "direct_access": CFG["postmaster"]["direct_access"], "domain": CFG["sending_domain"],
             "compliance": comp, "verdict": verdict, "verdict_reason": (pm.get("verdict") or {}).get("reason"),
             "requirements": [{"req": nice.get(r["req"], r["req"]), "status": r["status"]} for r in reqs],
             "requirements_domain": [{"req": nice.get(r["req"], r["req"]), "status": r["status"]} for r in pm.get("requirements_domain") or []],
             "one_click_unsub": pm.get("one_click_unsub"), "spam_pct": pm_spam,
             "error_rate_pct": round(100 * last_pm["error_rate"], 2) if last_pm and last_pm.get("error_rate") is not None else None,
             "error_rate_date": max(pm_days) if pm_days else None, "level": comp_level,
             "refreshed_label": label_time(parse(pm["refreshed_at"])) if pm.get("refreshed_at") else None}

    # ---- why emails failed (last 7 full days), from GHL's own error text on failed emails (sampled)
    fr = ui.get("failed_reasons", {})
    reason_tot, reason_sampled, reason_total = {}, 0, 0
    for d in d7:
        x = fr.get(d)
        if not x or not x.get("sampled"):
            continue
        scale = x["total"] / x["sampled"]
        reason_sampled += x["sampled"]; reason_total += x["total"]
        for why, c in x["reasons"].items():
            k = plain_reason(why)
            reason_tot.setdefault(k, {"reason": k, "ghl_text": why, "est": 0.0})
            reason_tot[k]["est"] += c * scale
    reasons = sorted(reason_tot.values(), key=lambda r: -r["est"])
    for r in reasons:
        r["est"] = round(r["est"]); r["share"] = pct(r["est"], reason_total, 1)
    fails_by_day = []
    for d in d14:
        x = days.get(d) or {}
        top = fr.get(d, {}).get("reasons")
        f = fday(d)
        fails_by_day.append({"date": d, "label": short_day(d), "failed": f["failed"] if f else None,
                             "top": plain_reason(max(top.items(), key=lambda kv: kv[1])[0]) if top else None})

    # ---- bounces
    def brows(rows):
        tot = sum(r["count"] for r in rows) or 0
        return [{"provider": r["provider"], "category": r["category"], "code": f"{r['code']} {r['enhanced']}".strip(),
                 "kind": "provider block" if r["kind"] == "espblock" else "bounce", "count": r["count"], "share": pct(r["count"], tot, 1)} for r in rows[:6]]
    bounces = {"yesterday": brows((ui.get("bounces") or {}).get("yesterday", [])) if ydata else [],
               "last7": brows((ui.get("bounces") or {}).get("last7", []))}

    # ---- who is getting our emails: one row per send
    sample_by_send = {}
    for x in fr.values():
        for src, rs in (x.get("by_source") or {}).items():
            agg = sample_by_send.setdefault(src, {})
            for why, c in rs.items():
                agg[why] = agg.get(why, 0) + c
    win_from = (today - timedelta(days=7)).isoformat()
    win_to = (today + timedelta(days=CFG["next_sends"]["window_days"])).isoformat()
    hints = CFG["next_sends"]["audience_hints"]

    def hint(name):
        return next((h for h in hints if (name or "").startswith(h["name_starts"])), None)

    def split_failed(failed, src_name):
        rs = sample_by_send.get(src_name) or {}
        tot = sum(rs.values())
        if not failed or not tot:
            return failed or 0, 0
        sender = round(failed * sum(c for w, c in rs.items() if is_sender_reason(w)) / tot)
        return failed - sender, sender

    wname = (ui.get("warmup") or {}).get("name") or CFG["reach"]["warmup_workflow"]
    rows = send_rows(ui.get("sends", []), ui.get("warmup_days") or {}, wname, split_failed, hint, now, win_from, win_to)
    rows.sort(key=lambda r: (r["date"], r["kind"] == "campaign"), reverse=True)
    if store is not None:                      # every past send kept for good, same rules (the page's date filter)
        swarm = {d: dict(x["warm"], complete=x.get("complete")) for d, x in store["days"].items() if x.get("warm")}
        srows = send_rows(list(store["sends"].values()), swarm, wname, split_failed, hint, now, "0000-01-01",
                          (today + timedelta(days=1)).isoformat())
        store["send_rows"] = sorted([r for r in srows if not r.get("scheduled")], key=lambda r: (r["date"], r["kind"] == "campaign"), reverse=True)
        for d, a in adays.items():
            if d in store["days"]:
                store["days"][d]["api"] = {"failed": a["failed"], "tried": a["total"]}
    past = [r for r in rows if not r["scheduled"] and r["meant"] and r.get("status") != "partial"]
    reach_level = "grey"
    if past:
        low = min(100 * r["reached"] / r["meant"] for r in past)
        reach_level = "red" if low < CFG["reach"]["red_under"] else "amber" if low < CFG["reach"]["amber_under"] else "green"

    e1c = next((c for c in ui.get("sends", []) if c["name"].startswith("[ISLA] BFCM Email 1")), None)
    if not e1c:   # keep the Email 1 check after it leaves the read window
        e1c = (ui.get("email1_check") or None)
    e1 = None
    if e1c:
        e1 = {k: e1c.get(k) for k in ("name", "meant", "processed", "accepted", "delivered", "hard", "failed", "skipped")}
        e1["not_processed"] = (e1c.get("meant") or 0) - (e1c.get("processed") or 0)

    # ---- the whole list today
    L = dict(ui.get("list") or {})
    list_at = ghl_at
    AL = A.get("list") or {}
    if SRC.get("list") and AL.get("total") and api_at and (not ghl_at or api_at > ghl_at):
        L.update({k: AL[k] for k in ("total", "can_email", "email_dnd", "invalid_email", "no_email", "dnd_all") if AL.get(k) is not None})
        list_at = api_at                     # the two Mac-only extras (invalid + DND overlap, validity checked) keep the Mac's value
    lst = None
    if L.get("total"):
        lst = {**{k: L.get(k) for k in ("total", "can_email", "email_dnd", "invalid_email", "invalid_and_dnd", "no_email", "dnd_all", "valid_checked")},
               "cant": L["total"] - (L.get("can_email") or 0), "read_label": label_time(list_at) if list_at else None}
        if SRC.get("list") and AL.get("total") and ui.get("list"):     # cross-check with the Mac's own count
            for k in ("total", "can_email", "email_dnd"):
                mv, av = ui["list"].get(k) or 0, AL.get(k) or 0
                if max(mv, av) >= 50 and abs(mv - av) > 0.05 * max(mv, av):
                    xcheck.append({"date": "today", "what": f"whole list: {k.replace('_', ' ')}", "mac": mv, "api": av,
                                   "diff_pct": round(100 * abs(mv - av) / max(mv, av), 1)})

    # ---- email status
    rated = [m for m in metrics if m["key"] != "click_pct"]
    worst_metric = max(rated, key=lambda m: RANK[m["level"]]) if rated else None
    mail_level = worst(*(m["level"] for m in rated), send_level, comp_level)
    if ghl_stale and mail_level == "green":
        mail_level = "amber"

    # ---- next sends
    ns = CFG["next_sends"]
    upcoming = [r for r in rows if r["scheduled"]]
    if api_src and api_src.get("scheduled") is not None:   # the API schedule wins when the token exists
        upcoming = []
        for c in api_src["scheduled"]:
            at = parse(c["at"]).astimezone(TZ)
            if now <= at < now + timedelta(days=ns["window_days"]):
                h = hint(c["name"])
                upcoming.append({"name": c["name"], "at": at.isoformat(), "date": at.date().isoformat(), "label": short_day(at.date()), "time": at.strftime("%I:%M %p").lstrip("0"),
                                 "scheduled": True, "meant": c.get("meant") or (h["contacts"] if h else None),
                                 "meant_note": None if c.get("meant") else (f"about, from {h['source']}" if h else None)})
    upcoming.sort(key=lambda r: (r["date"], r["time"]))
    flags = []
    edge = [today.isoformat()] + sorted({r["date"] for r in upcoming}) + [(today + timedelta(days=ns["window_days"])).isoformat()]
    gap = max((Date.fromisoformat(b) - Date.fromisoformat(a)).days for a, b in zip(edge, edge[1:]))
    if gap >= ns["gap_days_amber"]:
        flags.append({"level": "amber", "text": f"No campaign scheduled for {gap} days of the next {ns['window_days']}."})
    big = [r for r in upcoming if (r.get("meant") or 0) > ns["big_send_contacts"]]
    if big and mail_level in ("amber", "red"):
        flags.append({"level": "red", "text": f"{len(big)} send(s) over {ns['big_send_contacts']:,} contacts while email is {mail_level}: "
                      + "; ".join(f"{r['name']} ({r['label']})" for r in big[:4])})
    w = dict(ui.get("warmup") or {})
    aw = next((x for x in A.get("workflows") or [] if x.get("name") == wname), None)
    if SRC.get("workflows") and aw and api_at and (not ghl_at or api_at > ghl_at):
        w.update({"status": aw.get("status"), "changed_at": aw.get("updated_at")})     # status every 6 h from the API
    wy = (ui.get("warmup_days") or {}).get(yday) or {}
    warm_flag = bool(w.get("status") == "published" and sending and sending["state"] == "blocked" and not sending["expired"] and not ghl_stale)
    if warm_flag:
        flags.append({"level": "red", "text": f"{wname} is published and still sending while GHL blocks email"
                      + (f" ({n(wy.get('failed'))} of its emails failed yesterday)." if wy.get("failed") else ".")})
    next_level = worst(*(f["level"] for f in flags)) if flags else ("green" if upcoming else "amber")
    wdays = dict(ui.get("warmup_days") or {})
    if store:                                  # older days from the kept daily totals
        for d, x in store["days"].items():
            if x.get("warm") and d not in wdays:
                wdays[d] = dict(x["warm"], complete=x.get("complete"))
    sent_days = sorted(d for d, x in wdays.items() if (x or {}).get("total"))
    last_sent = sent_days[-1] if sent_days else None
    WM = CFG["next_sends"].get("warmup_enrolled") or {}
    warm = {"name": wname, "status": w.get("status"), "changed_label": label_time(parse(w["changed_at"])) if w.get("changed_at") else None,
            "yesterday": {k: wy.get(k) for k in ("total", "delivered", "failed")} if wy else None,
            "last_sent": last_sent, "last_sent_label": short_day(last_sent) if last_sent else None,
            "last_sent_count": wdays[last_sent]["total"] if last_sent else None,
            "quiet_days": (today - Date.fromisoformat(last_sent)).days - 1 if last_sent else None,
            **(warm_enrolled(w, WM, now))}

    # ---- daily report
    yr = day_rates(ydata) if ydata else None
    if sending and sending["state"] == "blocked" and not sending["expired"] and not ghl_stale:
        headline = f"Email is blocked in GHL until {sending['until_label'] or 'further notice'}."
    elif mail_level == "red" and worst_metric and worst_metric["level"] == "red":
        headline = f"Email is not healthy: {worst_metric['label'].lower()} {worst_metric['value']}%."
    elif mail_level == "amber" and worst_metric and worst_metric["level"] == "amber":
        headline = f"Email needs watching: {worst_metric['label'].lower()} {worst_metric['value']}%."
    elif yr:
        headline = f"{n(yr['delivered'])} of {n(yr['tried'])} emails reached people yesterday."
    else:
        headline = "No complete day read yet."
    good = [r for r in past if r["reached"] / r["meant"] >= CFG["reach"]["amber_under"] / 100]
    if good:
        r = max(good, key=lambda r: r["date"])
        win = f"{r['name']} ({r['label']}) reached {round(100 * r['reached'] / r['meant'])}% ({n(r['reached'])} of {n(r['meant'])})."
    elif ydata and ydata.get("accepted") and not ydata.get("complained"):
        win = "No spam complaints yesterday."
    elif comp == "COMPLIANT":
        win = f"{CFG['sending_domain']} passes all Gmail sender checks."
    else:
        win = "No win to report today."
    if ydata and ydata.get("failed"):
        watch = f"{n(ydata['failed'])} emails failed yesterday ({reasons[0]['reason'] if reasons else 'no reason given'})."
    elif warm_flag:
        watch = f"{wname} keeps sending while GHL is blocking email."
    elif big and mail_level in ("amber", "red"):
        watch = f"{big[0]['name']} ({big[0]['label']}) goes to about {n(big[0]['meant'])} contacts while email is {mail_level}."
    elif gap >= ns["gap_days_amber"]:
        watch = f"No campaign scheduled for {gap} days."
    else:
        watch = "Nothing to watch."
    if ghl_stale:
        watch = (f"The GHL numbers are from {label_time(ghl_at)}, over {stale_h} hours old. " if ghl_at else "The GHL numbers haven't been read yet. ") + watch

    # ---- API vs GHL screen numbers (only with the token)
    compare = {"state": "no token", "note": "No GHL API read yet."}
    if api_src:
        ui_y = days.get(api_src["yesterday"]) or {}
        compare = {"state": "ok", "day": api_src["yesterday"], "api_statuses": api_src.get("yesterday_statuses") or {},
                   "screen": {k: ui_y.get(k) for k in ("accepted", "delivered", "failed", "hard", "soft")}}

    def age_part(key, label, at, how, limit):
        dt = parse(at) if at else None
        return {"key": key, "label": label, "read_at": at, "read_label": label_time(dt) if dt else None,
                "stale": (dt is None) or (now - dt).total_seconds() / 3600 > limit, "how": how}
    LT = CFG["late"]
    parts = [age_part("ghl", "GHL email numbers", ui.get("read_at"), "Read on the Mac every 6 hours (2 AM, 8 AM, 2 PM, 8 PM ET)", LT["ghl"]["amber_h"]),
             age_part("gmail", "Google Postmaster", pm.get("refreshed_at"), "GHL's Postmaster snapshot, one read behind; Google runs 1–2 days late", LT["gmail"]["amber_h"]),
             age_part("api", "GHL API", api_src["read_at"] if api_src else None, "GitHub Action, every 6 hours (2 AM, 8 AM, 2 PM, 8 PM ET)", LT["api"]["amber_h"])]
    for pt in parts:
        pt.update({"amber_h": LT[pt["key"]]["amber_h"], "red_h": LT[pt["key"]]["red_h"]})
    if not api_src:
        parts[2]["read_label"] = "no API read yet"

    attn = attention(ui, A, now, sending, ghl_stale, ghl_at, api_at, metrics, upcoming, big, mail_level, gap, ns, wname, wy, w, xcheck)
    hist = update_history(now, sending, ui, fday, d14)
    recovery = recovery_checks(now, sending, ui, days, fday, d14, gmail, hist)

    data = {
        "version": 2, "updated_at": now.isoformat(), "updated_label": label_time(now), "today": today.isoformat(), "yesterday": yday,
        "parts": parts, "stale_hours": stale_h, "page_late": LT["page"], "attention": attn,
        "commands": CFG["commands"], "xcheck": xcheck, "plain": CFG.get("plain") or {},
        "schedule": CFG["schedule"], "recovery": recovery,
        "recovery_cfg": {k: CFG["recovery"][k] for k in ("title", "intro", "status_words", "engagement")},
        "history_cfg": {k: CFG["history"][k] for k in ("title", "intro", "warnings_title", "warnings_note")},
        "history": {"pauses": hist["pauses"], "warnings": hist["warnings"], "_how": CFG["history"]["_how"]},
        "status": {"mail": mail_level, "reach": reach_level, "gmail": comp_level or "grey", "next": next_level},
        "report": {"headline": headline, "win": win, "watch": watch},
        "mail": {"rate_day": rate_day, "rate_label": rate_label, "yesterday_read": bool(ydata), "sending": sending, "few": few, "reason_words": CFG["reach"]["sender_reason_words"],
                 "yesterday_few": ({"sent": day_rates(ydata)["sent"], "min": H["min_sent"]} if ydata and day_rates(ydata)["sent"] < H["min_sent"] else None),
                 "tiles_day": ({**day_rates(ydata), **{k: ydata.get(k) for k in ("complained", "unsubscribed", "blocks", "hard", "soft", "clicked", "opened", "accepted")}} if ydata else None),
                 "tiles_7d": ({**day_rates(sum_days(rows7)), **{k: sum_days(rows7)[k] for k in ("complained", "unsubscribed", "blocks", "hard", "soft", "clicked", "opened", "accepted")},
                               "days": len(rows7), "from": d7[0], "to": d7[-1]} if rows7 else None),
                 "metrics": metrics, "trend": trend, "reasons": reasons[:5], "reason_sample": {"sampled": reason_sampled, "total": reason_total},
                 "fails_by_day": fails_by_day, "bounces": bounces},
        "gmail": gmail,
        "reach": {"rows": rows, "email1": e1, "list": lst, "level": reach_level},
        "next": {"rows": upcoming, "flags": flags, "warmup": warm, "window_days": ns["window_days"]},
        "compare": compare,
    }
    rep = [f"NBR daily email report — {short_day(today)}", f"Headline: {headline}", f"Win: {win}", f"Watch: {watch}",
           f"Status: email {mail_level} · reach {reach_level} · Gmail {comp_level or 'n/a'} · next sends {next_level}",
           f"GHL numbers read {parts[0]['read_label'] or 'never'}. Page: https://pj807.github.io/nbr-kpi-45bl2l/"]
    return data, "\n".join(rep) + "\n"


def store_mod():
    import importlib.util
    spec = importlib.util.spec_from_file_location("daily_store", os.path.join(ROOT, "scripts", "daily_store.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def main():
    now = datetime.now(TZ)
    ui_path = os.path.join(ROOT, "ui.json")
    ui = json.load(open(ui_path, encoding="utf-8")) if os.path.exists(ui_path) else {}
    if ui.get("v") != 2:
        ui = {}
    api_src = None
    prev_path = os.path.join(ROOT, "data.json")
    prev = json.load(open(prev_path, encoding="utf-8")) if os.path.exists(prev_path) else {}
    tok = token()
    if tok:
        api_src = from_api(API(tok), now, prev.get("_api"))
        log("GHL API read OK (campaigns, workflows, list counts, email statuses per day).")
    else:
        # No token here (e.g. the Mac): keep the last API read from the published data.json, with its own read time,
        # so a Mac publish never wipes the Action's API numbers. It still turns amber when it is late.
        api_src = prev.get("_api")
        log("No GHL token here: " + (f"keeping the last API read ({api_src['read_at']})." if api_src else "no API read yet."))
    DS = store_mod()
    spath = os.path.join(ROOT, "daily.json")
    store = DS.load(spath)
    pub = os.path.join(ROOT, "data", "raw", "daily_published.json")
    if os.path.exists(pub):                    # refresh.sh: the published copy (never lose a day another publish added)
        P = DS.load(pub)
        for d, row in P["days"].items():
            DS.merge_day(store, d, row)
        for k, sd in P["sends"].items():
            DS.merge_send(store, sd, sd.get("_read_at"))
    data, report = build(ui, api_src, now, store)
    DS.save(store, spath)
    data["daily"] = {"file": "daily.json", "first_day": store.get("first_day"), "days": len(store["days"])}
    log(f"daily.json: {len(store['days'])} days kept ({store.get('first_day')} on), {len(store.get('send_rows') or [])} send rows.")
    if api_src:
        data["_api"] = api_src            # totals and campaign names only
    # The 8:00 AM ET update makes the day's report ("yesterday"): the first run from report_from_hour ET on a new day.
    # Other runs keep the report they found, so it doesn't change during the day.
    made = prev.get("report_date")
    if made and prev.get("report") and (made == now.date().isoformat() or now.hour < CFG["schedule"]["report_from_hour_et"]):
        data["report"], data["report_date"] = prev["report"], made
        log(f"Daily report kept (made {made}; the next one is made by the first run from {CFG['schedule']['report_from_hour_et']}:00 AM ET).")
    else:
        data["report_date"] = now.date().isoformat()
        open(os.path.join(ROOT, "report.txt"), "w", encoding="utf-8").write(report)
        log("Daily report made for", data["report_date"])
    json.dump(data, open(os.path.join(ROOT, "data.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    log("Headline:", data["report"]["headline"])
    if data["compare"]["state"] == "ok":
        log("Compare (yesterday): API statuses", data["compare"]["api_statuses"], "| GHL numbers", data["compare"]["screen"])


if __name__ == "__main__":
    main()
