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

    def req(self, method, path, params=None):
        method = method.upper()
        if method != "GET":                                   # READ-ONLY GUARD (hard rule)
            raise NotReadOnly(f"Refused {method} {where(path)}: this script only reads GHL.")
        if is_forbidden(json.dumps([path, params])):
            raise NotReadOnly("Refused: the request names a non-NBR (WUW) location.")
        if (params or {}).get("locationId", LOC) != LOC:
            raise NotReadOnly("Refused: the request is for a location other than NBR.")
        url = BASE + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
        for i in range(6):
            r = urllib.request.Request(url, method="GET", headers={"Authorization": "Bearer " + self.tok, "Version": "2021-07-28",
                                                                   "Accept": "application/json", "User-Agent": "nbr-kpi/2.0"})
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


def from_api(api, now):
    y = now.date() - timedelta(days=1)
    start = datetime.combine(y, datetime.min.time(), TZ)
    camps = []
    for c in api.campaigns():
        nxt = c.get("nextProcessingOn")
        if c.get("emailStatus") == "scheduled" and isinstance(nxt, (int, float)):
            camps.append({"name": c.get("name"), "at": datetime.fromtimestamp(nxt / 1000, timezone.utc).isoformat(),
                          "meant": c.get("totalCount"), "scheduled": True, "status": "scheduled"})
    return {"read_at": now.isoformat(), "scheduled": camps, "yesterday": y.isoformat(),
            "yesterday_statuses": api.statuses(start, start + timedelta(days=1) - timedelta(milliseconds=1))}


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


# ------------------------------------------------------------------ build
def build(ui, api_src, now):
    today = now.date()
    yday = (today - timedelta(days=1)).isoformat()
    stale_h = CFG["stale_hours"]
    ghl_at = parse(ui["read_at"]) if ui.get("read_at") else None
    ghl_age = (now - ghl_at).total_seconds() / 3600 if ghl_at else None
    ghl_stale = ghl_age is None or ghl_age > stale_h
    days = ui.get("days", {})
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
        trend.append(row)

    # ---- health metrics for the rated day
    rd = day_rates(days[rate_day]) if rate_day else None
    enough = bool(rd and rd["sent"] >= H["min_sent"])
    pm_spam = None
    lastpm = [x for x in pm.get("days", []) if x.get("spam") is not None]
    if lastpm:
        pm_spam = {"date": lastpm[-1]["date"], "pct": round(100 * lastpm[-1]["spam"], 3)}
    metrics = []

    def metric(key, value, level=None, note=None, src="GHL email reporting (daily Mac read)"):
        cfg = H.get(key, {})
        if "amber_from" in cfg:
            th = f"green under {cfg['amber_from']}% · amber {cfg['amber_from']}–{cfg['red_over']}% · red over {cfg['red_over']}%"
        elif "red_over" in cfg:
            th = f"red over {cfg['red_over']}%"
        else:
            th = "trend only"
        lv = level or (rate_level(key, value) if (enough or key == "gmail_spam_pct") else "grey")
        metrics.append({"key": key, "label": cfg.get("label", key), "how": cfg.get("how"), "value": value, "level": lv,
                        "thresholds": th, "note": note, "source": src})

    if rd:
        metric("complaint_pct", rd["complaint_pct"], note=f"{n(days[rate_day].get('complained', 0))} complaints")
        metric("gmail_spam_pct", pm_spam["pct"] if pm_spam else None,
               note=(f"Google's figure for {short_day(pm_spam['date'])} (Google reports 1–2 days late)" if pm_spam else "Not connected yet"),
               src="Google Postmaster, through GHL's Postmaster connection" if pm.get("connected") else "Not connected yet")
        metric("bounce_pct", rd["bounce_pct"], note=f"hard {rd['hard_pct']}% · soft {rd['soft_pct']}%")
        metric("block_pct", rd["block_pct"], note=f"{n(days[rate_day].get('blocks', 0))} blocked by Gmail, Outlook and others")
        metric("unsub_pct", rd["unsub_pct"], note=f"{n(days[rate_day].get('unsubscribed', 0))} unsubscribes")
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
        fails_by_day.append({"date": d, "label": short_day(d), "failed": x.get("failed") if x.get("complete") else None,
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

    rows = []
    for c in ui.get("sends", []):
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
    wname = (ui.get("warmup") or {}).get("name") or CFG["reach"]["warmup_workflow"]
    for d, x in (ui.get("warmup_days") or {}).items():
        if not (win_from <= d <= today.isoformat()) or not x.get("total"):
            continue
        ghl_failed, sender = split_failed(x.get("failed", 0), wname)
        rows.append({"kind": "warmup", "name": wname, "date": d, "label": short_day(d), "time": "today so far" if not x.get("complete") else "all day",
                     "scheduled": False, "status": "partial" if not x.get("complete") else "done", "meant": x["total"], "reached": x.get("delivered", 0),
                     "not_reached": max(0, x["total"] - x.get("delivered", 0)),
                     "why": {"ghl": ghl_failed, "ghl_failed": ghl_failed, "not_sent": 0, "sender": sender,
                             "bounced": max(0, x.get("hard", 0) + x.get("soft", 0) - x.get("blocks", 0)),
                             "provider": x.get("blocks", 0) + x.get("rejected", 0), "skipped": None},
                     "clicked": x.get("clicked")})
    rows.sort(key=lambda r: (r["date"], r["kind"] == "campaign"), reverse=True)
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
    L = ui.get("list") or {}
    lst = None
    if L.get("total"):
        lst = {**{k: L.get(k) for k in ("total", "can_email", "email_dnd", "invalid_email", "invalid_and_dnd", "no_email", "dnd_all", "valid_checked")},
               "cant": L["total"] - (L.get("can_email") or 0), "read_label": label_time(ghl_at) if ghl_at else None}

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
                upcoming.append({"name": c["name"], "date": at.date().isoformat(), "label": short_day(at.date()), "time": at.strftime("%I:%M %p").lstrip("0"),
                                 "scheduled": True, "meant": c.get("meant") or (h["contacts"] if h else None),
                                 "meant_note": None if c.get("meant") else (f"about, from {h['source']}" if h else None)})
    upcoming.sort(key=lambda r: (r["date"], r["time"]))
    flags = []
    edge = [today.isoformat()] + sorted({r["date"] for r in upcoming}) + [(today + timedelta(days=ns["window_days"])).isoformat()]
    gap = max((Date.fromisoformat(b) - Date.fromisoformat(a)).days for a, b in zip(edge, edge[1:]))
    if gap > ns["gap_days_amber"]:
        flags.append({"level": "amber", "text": f"No campaign scheduled for {gap} days of the next {ns['window_days']}."})
    big = [r for r in upcoming if (r.get("meant") or 0) > ns["big_send_contacts"]]
    if big and mail_level in ("amber", "red"):
        flags.append({"level": "red", "text": f"{len(big)} send(s) over {ns['big_send_contacts']:,} contacts while email is {mail_level}: "
                      + "; ".join(f"{r['name']} ({r['label']})" for r in big[:4])})
    w = ui.get("warmup") or {}
    wy = (ui.get("warmup_days") or {}).get(yday) or {}
    warm_flag = bool(w.get("status") == "published" and sending and sending["state"] == "blocked" and not sending["expired"] and not ghl_stale)
    if warm_flag:
        flags.append({"level": "red", "text": f"{wname} is published and still sending while GHL blocks email"
                      + (f" ({n(wy.get('failed'))} of its emails failed yesterday)." if wy.get("failed") else ".")})
    next_level = worst(*(f["level"] for f in flags)) if flags else ("green" if upcoming else "amber")
    warm = {"name": wname, "status": w.get("status"), "changed_label": label_time(parse(w["changed_at"])) if w.get("changed_at") else None,
            "yesterday": {k: wy.get(k) for k in ("total", "delivered", "failed")} if wy else None}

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
    elif gap > ns["gap_days_amber"]:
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
    parts = [age_part("ghl", "GHL email numbers", ui.get("read_at"), "Read daily on the Mac at 6:30 AM ET", stale_h),
             age_part("gmail", "Google Postmaster", pm.get("refreshed_at"), "Google updates once a day, 1–2 days late", stale_h + 24),
             age_part("api", "GHL API (scheduled sends)", api_src["read_at"] if api_src else None, "GitHub Action, about every 6 hours", stale_h)]
    if not api_src:
        parts[2]["read_label"] = "no API read yet"

    data = {
        "version": 2, "updated_at": now.isoformat(), "updated_label": label_time(now), "today": today.isoformat(), "yesterday": yday,
        "parts": parts, "stale_hours": stale_h,
        "status": {"mail": mail_level, "reach": reach_level, "gmail": comp_level or "grey", "next": next_level},
        "report": {"headline": headline, "win": win, "watch": watch},
        "mail": {"rate_day": rate_day, "rate_label": rate_label, "yesterday_read": bool(ydata), "sending": sending,
                 "tiles_day": ({**day_rates(ydata), **{k: ydata.get(k) for k in ("complained", "unsubscribed", "blocks", "hard", "soft", "clicked")}} if ydata else None),
                 "tiles_7d": ({**day_rates(sum_days(rows7)), **{k: sum_days(rows7)[k] for k in ("complained", "unsubscribed", "blocks", "hard", "soft", "clicked")},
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


def main():
    now = datetime.now(TZ)
    ui_path = os.path.join(ROOT, "ui.json")
    ui = json.load(open(ui_path, encoding="utf-8")) if os.path.exists(ui_path) else {}
    if ui.get("v") != 2:
        ui = {}
    api_src = None
    tok = token()
    if tok:
        api_src = from_api(API(tok), now)
        log("GHL API read OK (scheduled campaigns + yesterday's email statuses).")
    else:
        # No token here (e.g. the Mac): keep the last API read from the published data.json, with its own read time,
        # so a Mac publish never wipes the Action's API numbers. It still turns amber after stale_hours.
        prev_path = os.path.join(ROOT, "data.json")
        prev = json.load(open(prev_path, encoding="utf-8")) if os.path.exists(prev_path) else {}
        api_src = prev.get("_api")
        log("No GHL token here: " + (f"keeping the last API read ({api_src['read_at']})." if api_src else "no API read yet."))
    data, report = build(ui, api_src, now)
    if api_src:
        data["_api"] = api_src            # totals and campaign names only
    json.dump(data, open(os.path.join(ROOT, "data.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    open(os.path.join(ROOT, "report.txt"), "w", encoding="utf-8").write(report)
    log("Headline:", data["report"]["headline"])
    if data["compare"]["state"] == "ok":
        log("Compare (yesterday): API statuses", data["compare"]["api_statuses"], "| GHL numbers", data["compare"]["screen"])


if __name__ == "__main__":
    main()
