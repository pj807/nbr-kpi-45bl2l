"""Build campaigns.json for the Campaigns page (campaigns.html). No GHL calls: it only re-arranges what is already read.

Inputs (all in this folder): config.json → campaigns (which campaigns, send times, thresholds), ui.json → campaigns (the Mac's
read-only GHL read, scripts/ghl_read.js section 9), data.json (account health from the main page), and the last campaigns.json
(to keep today's frozen report and the numbers of past campaigns).
Totals only: no names, emails, phone numbers or contact IDs ever reach this file.

"Today's report" is fixed by the first build after 7:00 AM ET (the morning update) whose GHL read is from today, and stays
the same for the rest of the day (like the main page's daily report). Run by scripts/pull.py's callers: refresh.sh (Mac) and
the Daily refresh Action.
Usage: python3 -I scripts/campaigns_build.py
"""
import json, math, os
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ET, MNL = ZoneInfo("America/New_York"), ZoneInfo("Asia/Manila")
PAGE_VERSION = "2.3.0"
LOC = "JResmiMkYCKiyhmQ3Aa3"
GHL = f"https://app.gohighlevel.com/v2/location/{LOC}"


def load(name, default=None):
    p = os.path.join(ROOT, name)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default


def ts(s):
    return datetime.fromisoformat(str(s).replace("Z", "+00:00"))


def et_at(s):
    """'2026-12-15T09:30' (ET wall clock) -> aware datetime."""
    return datetime.fromisoformat(s).replace(tzinfo=ET)


def day_label(d, wd=True):
    d = d if isinstance(d, datetime) else datetime.fromisoformat(str(d)[:10])
    return (d.strftime("%a ") if wd else "") + d.strftime("%b ") + str(d.day)


def clock(dt, tz=ET):
    return dt.astimezone(tz).strftime("%I:%M %p").lstrip("0")


def stamp(dt):
    dt = dt.astimezone(ET)
    return f"{day_label(dt)}, {clock(dt)} ET"


def pct(a, b, d=1):
    return round(100 * a / b, d) if b else 0.0


KEYS = ("tried", "sent", "delivered", "opened", "clicked", "unsub", "complaints", "hard", "soft", "blocked", "failed")


def zero():
    return {k: 0 for k in KEYS}


def add(a, b):
    return {k: (a.get(k) or 0) + ((b or {}).get(k) or 0) for k in KEYS}


def bounced(x):
    return (x.get("hard") or 0) + (x.get("soft") or 0)


def level(v, th):
    return "red" if v > th["red"] else "amber" if v > th["amber"] else "ok"


def checks(x, TH):
    """Threshold levels for one set of totals."""
    s, d = x.get("sent") or 0, x.get("delivered") or 0
    return {"bounce": level(pct(bounced(x), s, 2), TH["bounce_pct"]) if s else "ok",
            "block": level(pct(x.get("blocked") or 0, s, 2), TH["block_pct"]) if s else "ok",
            "unsub": level(pct(x.get("unsub") or 0, d, 2), TH["unsub_pct"]) if d else "ok",
            "complaint": level(pct(x.get("complaints") or 0, d, 2), TH["complaint_pct"]) if d else "ok"}


def build_campaign(c, R, now, TH, stale_h):
    """One campaign card + its email rows, from config entry c and the last GHL read R (may be None)."""
    today = now.astimezone(ET).date().isoformat()
    out = {k: c.get(k) for k in ("key", "name", "short", "start", "end", "sender", "audience", "audience_size", "utm_campaign")}
    out["planned"] = len(c.get("emails") or [])
    out["auto"] = bool(c.get("auto"))
    out["ongoing"] = bool(c.get("ongoing"))
    if out["ongoing"]:   # no end date: the card runs to today; numbers cover the read's rolling window
        out["end"] = today
        out["window_start"] = max(c.get("start") or today, (now.astimezone(ET).date() - timedelta(days=(c.get("window_days") or 14) - 1)).isoformat())
        out["window_days"] = c.get("window_days") or 14
        out["report_rules"] = c.get("report") or {}
    out["workflow_id"] = c.get("workflow_id")
    out["survey_name"] = (c.get("survey") or {}).get("name")
    if not R or not R.get("ok"):
        out.update(status="unknown", read_at=(R or {}).get("read_at"), emails=[
            {"n": i + 1, "subject": e["subject"], "send_at": e.get("send_at"), "status": "scheduled", "total": zero(), "by_day": {}, "batches": [], "waiting": None}
            for i, e in enumerate(c.get("emails") or [])], why="No GHL read for this campaign yet.")
        return out
    out["read_at"] = R["read_at"]
    out["read_label"] = stamp(ts(R["read_at"]))
    out["stale"] = (now - ts(R["read_at"])).total_seconds() / 3600 > stale_h
    W = R.get("workflow") or {}
    out["workflow_status"], out["workflow_version"] = W.get("status"), W.get("version")
    if out["auto"] or out["ongoing"]:
        out["planned"] = len(R.get("emails") or [])
    if len(R.get("emails") or []) != out["planned"] and not (c.get("rows") and len(R.get("emails") or []) < out["planned"]):
        out["plan_warning"] = (f"GHL shows {len(R.get('emails') or [])} email steps in the workflow; config.json lists {out['planned']}. "
                               "Steps are matched in builder order: check config.json → campaigns.")
    emails, conf = [], c.get("emails") or []
    for i, e in enumerate(R.get("emails") or []):
        cf = conf[i] if i < len(conf) else {}
        tot = e.get("total") or zero()
        waiting = (R.get("waiting") or {}).get(e["step_id"])
        st = "scheduled" if not tot.get("tried") else ("sending" if waiting else "sent")
        send_at = cf.get("send_at") or e.get("send_at")
        b_out = []
        for b in e.get("batches") or []:
            at = ts(b["at"])
            b_out.append({"n": b["n"], "at": b["at"], "time": clock(at), "manila": clock(at, MNL) + " Manila",
                          "status": "sent" if b.get("stats") and b["stats"].get("tried") else ("scheduled" if at > now else "none"),
                          "stats": b.get("stats")})
        emails.append({"n": i + 1, "step_id": e["step_id"], "step": e.get("name"), "subject": cf.get("subject") or e.get("name"),
                       "send_at": send_at, "date": send_at[:10] if send_at else None,
                       "time": clock(et_at(send_at)) if send_at else None, "manila": (clock(et_at(send_at), MNL) + " Manila") if send_at else None,
                       "status": st, "waiting": waiting, "total": tot, "by_day": e.get("by_day") or {}, "batches": b_out,
                       "levels": checks(tot, TH)})
    for i in range(len(emails), len(conf) if c.get("rows") else 0):   # planned in config.json, not built in GHL yet
        cf = conf[i]
        emails.append({"n": i + 1, "step_id": None, "step": None, "subject": cf.get("subject"), "send_at": cf.get("send_at"), "date": cf["send_at"][:10] if cf.get("send_at") else None,
                       "time": clock(et_at(cf["send_at"])) if cf.get("send_at") else None, "manila": clock(et_at(cf["send_at"]), MNL) + " Manila" if cf.get("send_at") else None, "status": "scheduled", "waiting": None,
                       "total": zero(), "by_day": {}, "batches": [], "levels": checks(zero(), TH), "not_built": True, "confirm": cf.get("confirm")})
    if c.get("rows") and (R.get("rows") or {}).get("ok"):   # every campaign workflow's records: these totals include later ISLA Wigs workflows
        RW = R["rows"]
        for e in emails:
            x = (RW.get("emails") or {}).get(str(e["n"]))
            if x:
                e["total_ghl"] = e["total"]; e["total"] = {k: x["total"].get(k) or 0 for k in KEYS}; e["by_day"] = x.get("by_day") or {}
                e["levels"] = checks(e["total"], TH)
                if e["status"] == "scheduled" and e["total"].get("tried"):
                    e["status"] = "sending"
    RW = R.get("rows") or {}
    by_number = bool(c.get("rows") and RW.get("ok") and "queue" in RW)   # reads from Dec 30 on: every workflow matched to its email number
    if by_number:
        emails = emails_by_number(conf, RW, now, TH)
        if RW.get("unmatched"):
            out["plan_warning"] = "No email number found for: " + ", ".join(RW["unmatched"]) + ". Add its ID to config.json → email_workflows"
        elif RW.get("missing"):
            out["plan_warning"] = f"{len(RW['missing'])} workflow(s) in config.json → email_workflows weren't found in GHL"
    out["emails"] = emails
    EN = R.get("enrolled") or {}
    out["enrolled"] = EN.get("total")
    out["finished"] = EN.get("finished")
    active = sum((R.get("where") or {}).values())
    out["in_it_now"] = active
    out["left"] = R.get("left") or {}
    sent_emails = [e for e in emails if e["status"] != "scheduled"]
    nxt = next((q for q in (R.get("queued") or []) if ts(q["at"]) > now), None)
    if nxt:
        ne = next((e for e in emails if e["step_id"] == nxt["step_id"]), None)
        at = ts(nxt["at"])
        # contacts queued for the next email all wait for the same time; the drip step then sends them in batches of its size
        raw = next((x for x in (R.get("emails") or []) if x.get("step_id") == nxt["step_id"]), {})
        size = ((raw.get("drip") or {}).get("size")) or None
        nb = min(nxt["contacts"], size) if size else nxt["contacts"]
        out["next"] = {"n": ne["n"] if ne else None, "subject": ne["subject"] if ne else None, "at": nxt["at"], "contacts": nb,
                       "label": f"{day_label(at.astimezone(ET))}, {clock(at)} ET", "manila": f"{day_label(at.astimezone(MNL))}, {clock(at, MNL)} Manila"}
    else:
        out["next"] = None
    if by_number:
        out["next"] = next_of(emails, now)
        out["enrolled"] = (RW.get("unique") or {}).get("total")     # unique people emailed
        active = max([e["waiting"] or 0 for e in emails], default=0)  # the same people wait for each later email: never add them up
        out["in_it_now"], out["finished"] = active, None
        out["paused_contacts"] = sum(e.get("paused") or 0 for e in emails)
    last_e = emails[-1] if emails else None
    all_done = bool(emails) and all(e["status"] == "sent" for e in emails) and not active
    if by_number:
        all_done = all_done and RW.get("steps_ok") and not out["paused_contacts"]
        pub = any(w.get("status") == "published" for w in RW.get("workflows") or [])
    else:
        pub = W.get("status") == "published"
    out["all_sent"] = all_done = bool(all_done)
    out["status"] = ("paused" if not pub and not all_done else
                     "live" if out["ongoing"] else
                     "finished" if all_done or (today > c["end"] and not out["next"]) else "live")
    out["emails_sent"] = len(sent_emails)
    out["emails_left"] = len(emails) - len([e for e in emails if e["status"] == "sent"])
    out["last_send"] = (max((d for e in emails for d, x in (e["by_day"] or {}).items() if x and x.get("tried")), default=None)
                        if out["ongoing"] else last_e["date"] if last_e else c.get("end"))
    out["total"] = {k: sum((e["total"] or {}).get(k) or 0 for e in emails) for k in KEYS}
    out["levels"] = checks(out["total"], TH)
    out["apps"] = R.get("apps")
    out["apps_error"] = R.get("apps_error")
    if c.get("rows"):
        out["rows"] = build_rows(c, R, out, now, TH)
    return out


def emails_by_number(conf, RW, now, TH):
    """rows campaigns: one row per campaign email. Each workflow's sends are already under its email number (ghl_read.js: config.json
    email_workflows, then "Email N" in the name). Dates are GHL's: the first real send, else the workflow's fixed-date wait."""
    Q = RW.get("queue") or []
    X = RW.get("emails") or {}
    nums = sorted({*range(1, len(conf) + 1), *(q["n"] for q in Q if q.get("n")), *(int(k) for k in X if k != "0")})
    out = []
    for n in nums:
        cf = conf[n - 1] if n <= len(conf) else {}
        qs = [q for q in Q if q.get("n") == n]
        x = X.get(str(n)) or {}
        tot = {k: (x.get("total") or {}).get(k) or 0 for k in KEYS}
        live = [q for q in qs if q.get("status") == "published"]
        waiting = sum(q.get("waiting") or 0 for q in live)
        paused = sum(q.get("waiting") or 0 for q in qs if q.get("status") != "published")
        bs = [{"at": b["at"], "stats": b.get("stats")} for b in x.get("batches") or []]
        ahead = []
        for q in live:   # batches still to come: from the fixed-date wait, or one drip interval after the last batch
            if not q.get("waiting"):
                continue
            D = q.get("drip") or {}
            size, every = D.get("size") or q["waiting"], timedelta(hours=D.get("every_h") or 1)
            at = et_at(q["wait_until"]) if q.get("wait_until") else None
            if (at is None or at <= now) and bs:
                at = ts(bs[-1]["at"]) + every
            if at is None or at < now - every:   # GHL holds contacts but nothing says when: no made-up time
                continue
            left = q["waiting"]
            while left > 0 and len(ahead) < 60:
                ahead.append({"at": at.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), "stats": None, "contacts": min(size, left)})
                left -= size; at += every
        rows = []
        for i, b in enumerate(bs + ahead):
            at = ts(b["at"])
            rows.append({"n": i + 1, "at": b["at"], "time": clock(at), "manila": clock(at, MNL) + " Manila",
                         "status": "sent" if b["stats"] else "scheduled", "stats": b["stats"], **({"contacts": b["contacts"]} if "contacts" in b else {})})
        first = ts(rows[0]["at"]) if rows else None
        if first is None and qs and qs[0].get("wait_until"):
            first = et_at(qs[0]["wait_until"])
        loc = first.astimezone(ET) if first else None
        by_day = x.get("by_day") or {}
        e = {"n": n, "step_id": None, "step": None, "subject": cf.get("subject") or next((q["subject"] for q in qs if q.get("subject")), None) or f"Email {n}",
             "send_at": loc.strftime("%Y-%m-%dT%H:%M") if loc else None, "date": loc.date().isoformat() if loc else None,
             "time": clock(first) if first else None, "manila": (clock(first, MNL) + " Manila") if first else None,
             "status": "scheduled" if not tot["tried"] else ("sending" if waiting else "sent"), "waiting": waiting if qs else None,
             "total": tot, "total_ghl": tot, "by_day": by_day, "batches": rows, "levels": checks(tot, TH),
             "paused": paused, "sent_days": sorted(d for d, v in by_day.items() if v and v.get("tried")),
             "ghl_status": "published" if live else ("draft" if qs else None)}
        if not qs and not tot["tried"]:
            e.update(not_built=True, confirm=None)
        out.append(e)
    return out


def next_of(emails, now):
    """The next batch GHL will send, over every email of the campaign."""
    ups = [(ts(b["at"]), b["contacts"], e) for e in emails for b in e["batches"] if b["status"] == "scheduled" and ts(b["at"]) > now]
    if not ups:
        return None
    at, contacts, e = min(ups, key=lambda u: u[0])
    return {"n": e["n"], "subject": e["subject"], "at": at.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z"), "contacts": contacts,
            "label": f"{day_label(at.astimezone(ET))}, {clock(at)} ET", "manila": f"{day_label(at.astimezone(MNL))}, {clock(at, MNL)} Manila"}


def next_line(c):
    """The report's 'Next:' sentence. 'All emails have been sent' only when every email went out and nobody is waiting or paused."""
    n = c.get("next")
    if n:
        return f"Next: Email {n['n']} {n['label']} ({n['manila']}), next batch {n['contacts']:,} contacts."
    if c.get("all_sent"):
        return "Next: all emails have been sent."
    left = [f"Email {e['n']}" for e in c.get("emails") or [] if e["status"] != "sent"]
    bits = []
    if left:
        bits.append(f"still to send: {', '.join(left)}")
    if c.get("paused_contacts"):
        bits.append(f"{c['paused_contacts']:,} contacts paused in GHL")
    return "Next: no send time set in GHL right now" + ("; " + "; ".join(bits) if bits else "") + "."


def build_rows(c, R, card, now, TH):
    """rows: true campaigns (ISLA Wigs): groups, providers, warm-up progress, batch check (HOLD rule). Counts only."""
    RW = R.get("rows") or {}
    if not RW.get("ok"):
        return {"ok": False, "why": "The email records weren't read this time; groups, providers and the batch check fill in at the next read."}
    G, PR = c.get("groups") or {}, c.get("rule") or {}
    rule, gof = c.get("pause_rule") or {}, c.get("gmail_open_flag") or {}
    since = now - timedelta(hours=rule.get("window_hours") or 24)
    none = G.get("none_label") or "No group tag"
    sizes = RW.get("group_sizes") or {}
    order = [g for g in (G.get("first") or [])] + [t for t in (G.get("tags") or [])]
    order += sorted(k for k in sizes if k not in order)
    def gsum(src):   # {name: {day: stats}} -> {name: {"total": stats, "by_day": {...}}}
        return {k: {"total": reduce_days(v), "by_day": v} for k, v in (src or {}).items()}
    def reduce_days(v):
        t = zero()
        for x in v.values():
            t = add(t, x)
        return t
    emails, gtot, ptot = [], {}, {}
    for n, x in sorted((RW.get("emails") or {}).items(), key=lambda kv: int(kv[0])):
        if n == "0":
            continue
        gs, ps = gsum(x.get("groups")), gsum(x.get("providers"))
        for k, v in gs.items():
            gtot[k] = add(gtot.get(k) or zero(), v["total"])
        for k, v in ps.items():
            ptot[k] = add(ptot.get(k) or zero(), v["total"])
        bs = []
        for i, b in enumerate(x.get("batches") or []):
            st = b.get("stats") or zero()
            at = ts(b["at"])
            bad = bounced(st) + (st.get("blocked") or 0)
            bs.append({"n": i + 1, "at": b["at"], "time": clock(at), "day": at.astimezone(ET).date().isoformat(), "stats": st, "bad": bad,
                       "groups": b.get("groups") or {}, "providers": b.get("providers") or {},
                       "over": bad >= (rule.get("batch_min_bad") or 3), "recent": at >= since})
        emails.append({"n": int(n), "groups": gs, "providers": ps, "batches": bs})
    groups = [{"name": k, "contacts": sizes.get(k), "total": gtot.get(k) or zero(), "auto": k not in (G.get("tags") or []) and k != none} for k in order if k in sizes or k in gtot]
    provs = [{"name": k, "total": ptot.get(k) or zero()} for k in (c.get("providers") or ["Gmail", "Yahoo", "AOL", "Other"])]
    gm = ptot.get("Gmail") or zero()
    gm_open = pct(gm["opened"], gm["delivered"], 1) if gm["delivered"] else None
    gmail_flag = bool(gm["delivered"] >= (gof.get("min_delivered") or 50) and gm_open is not None and gm_open < (gof.get("below_pct") or 2))
    U = RW.get("unique") or {}
    days = [{"day": d, "label": day_label(d), "sent": v.get("sent", 0), "new": v.get("new", 0)} for d, v in sorted((U.get("by_day") or {}).items())]
    GM = RW.get("gmail") or {}
    # still sending = a campaign workflow published AND (an email in the last 24 h OR contacts still in it)
    pub = any(w.get("status") == "published" for w in RW.get("workflows") or [])
    recent = any(b["recent"] for e in emails for b in e["batches"])
    still = pub and (recent or (card.get("in_it_now") or 0) > 0)
    reasons = []
    for e in emails:
        for b in e["batches"]:
            if b["over"] and b["recent"]:
                reasons.append(f"Email {e['n']} batch {b['n']} ({day_label(b['day'])}, {b['time']} ET): {bounced(b['stats'])} bounce{'s' if bounced(b['stats']) != 1 else ''} + {b['stats'].get('blocked', 0)} block{'s' if b['stats'].get('blocked', 0) != 1 else ''} out of {b['stats'].get('tried', 0)}")
    lowrep = [t for t in GM.get("low_rep_at") or [] if ts(t) >= since]
    if rule.get("gmail_low_reputation", True) and lowrep:
        reasons.append(f"{len(lowrep)} Gmail block{'s' if len(lowrep) != 1 else ''} for low domain reputation in the last 24 h")
    hold = {"call": "hold" if reasons and still else "ok", "reasons": reasons, "still_sending": still,
            "rule": f"HOLD if a batch has {rule.get('batch_min_bad') or 3}+ bounces + blocks, any Gmail low domain reputation block, or a GHL notice (only while the campaign is still sending)."}
    return {"ok": True, "read_at": RW.get("read_at"), "records": RW.get("records"), "workflows": RW.get("workflows"),
            "groups": groups, "group_overlap": RW.get("group_overlap") or 0, "none_label": none, "providers": provs, "emails": emails,
            "progress": {"unique": U.get("total") or 0, "goal": c.get("goal_contacts"), "goal_label": c.get("goal_label"), "days": days},
            "gmail": {"blocks": GM.get("blocks", 0), "checked": GM.get("checked", 0), "low_rep": GM.get("low_rep", 0), "open_pct": gm_open, "flag": gmail_flag,
                      "delivered": gm["delivered"], "opened": gm["opened"]},
            "hold": hold, "new_groups": c.get("new_groups")}


def merge_extra(card, c, x, XR, now, TH, stale_h):
    """Add a second workflow (config 'extra_workflows', e.g. Daily adds) into the campaign card: every total is the sum,
    and each email keeps one line per workflow ('lines') with its own batches."""
    X = build_campaign({**{k: c.get(k) for k in ("sender", "survey", "utm_campaign")}, **x,
                        "emails": [{"subject": e.get("group"), "send_at": e["send_at"]} for e in x["emails"]]}, XR, now, TH, stale_h)
    main_line = c.get("line") or "Main list"
    for e in card["emails"]:
        if "lines" not in e:
            e["lines"] = [{"label": main_line, "total": e["total"], "waiting": e["waiting"]}]
            for b in e["batches"]:
                b["line"] = main_line
        L = {"label": x["line"], "total": zero(), "waiting": 0}
        for cf, xe in zip(x["emails"], X["emails"]):
            if cf["n"] != e["n"] or not (xe["total"].get("tried") or xe["waiting"]):   # a group nobody is in yet stays off the page
                continue
            if xe["waiting"]:
                L["from"] = min(L.get("from") or cf["send_at"], cf["send_at"])   # first batch, ET
            L["total"], L["waiting"] = add(L["total"], xe["total"]), L["waiting"] + (xe["waiting"] or 0)
            e["batches"] += [{**b, "line": x["line"], "group": cf.get("group")} for b in xe["batches"]]
            for d, v in (xe["by_day"] or {}).items():
                e["by_day"][d] = add(e["by_day"].get(d) or zero(), v)
        if not (L["total"]["tried"] or L["waiting"]):
            continue
        e["lines"].append(L)
        e["total"], e["waiting"] = add(e["total"], L["total"]), (e["waiting"] or 0) + L["waiting"]
        e["status"] = "scheduled" if not e["total"]["tried"] else ("sending" if e["waiting"] else "sent")
        e["levels"] = checks(e["total"], TH)
    card.setdefault("extra", []).append({"line": x["line"], "name": x["name"], "status": X.get("workflow_status") or "not read", "enrolled": X.get("enrolled")})
    if X["status"] == "unknown" or card["status"] == "unknown":
        return X
    for k in ("enrolled", "finished", "in_it_now"):
        card[k] = (card.get(k) or 0) + (X.get(k) or 0)
    card["left"] = {k: (card["left"].get(k) or 0) + (X["left"].get(k) or 0) for k in {*card["left"], *X["left"]}}
    if X.get("next") and X["next"].get("n"):
        nx = {**X["next"], "n": x["emails"][X["next"]["n"] - 1]["n"], "line": x["line"]}
        nx["subject"] = next((e["subject"] for e in card["emails"] if e["n"] == nx["n"]), None)
        if not card.get("next") or ts(nx["at"]) < ts(card["next"]["at"]):
            card["next"] = nx
    card["emails_sent"] = len([e for e in card["emails"] if e["status"] != "scheduled"])
    card["emails_left"] = len([e for e in card["emails"] if e["status"] != "sent"])
    card["total"] = {k: sum((e["total"] or {}).get(k) or 0 for e in card["emails"]) for k in KEYS}
    card["levels"] = checks(card["total"], TH)
    if card["status"] == "finished" and X["status"] == "live":
        card["status"] = "live"
    if card.get("apps") and X.get("apps"):
        card["apps"] = {**card["apps"], "from_campaign": (card["apps"].get("from_campaign") or 0) + (X["apps"].get("from_campaign") or 0)}
    return X


def plan_check(c, card, R):
    """'Plan out of date': the workflow in GHL is newer than the version config.json's emails/send_at were set from."""
    P, W = c.get("plan") or {}, (R or {}).get("workflow") or {}
    items = []
    if P.get("version") is not None and W.get("version") is not None and W["version"] > P["version"]:
        when = stamp(ts(W["updated_at"])) if W.get("updated_at") else "time not known"
        items.append(f"“{card['name']}” was edited in GHL {when} (workflow v{W['version']}; the plan here is from v{P['version']}, "
                     f"{stamp(ts(P['read_at'])) if P.get('read_at') else 'date not set'})")
    if card.get("plan_warning"):
        items.append(card["plan_warning"])
    return items


def _key(s):
    """letters and digits only: the Mac read's text cleaner drops & and some punctuation from names"""
    return "".join(ch for ch in (s or "").lower() if ch.isalnum())


def ignored(name, ignore):
    n = _key(name)
    return any(_key(i) and n.startswith(_key(i)) for i in ignore)


def needs_a_look(ui, cfg, prev, now, tracked_ids):
    """Email sends that aren't on the page: GHL email campaigns / bulk emails and list-style workflows (names and totals only).
    Returns (items, seen, auto): items for 'Needs a look', the remembered first-seen state, and workflows that have sent
    (added to the page as 'Found automatically · check settings')."""
    W = (ui or {}).get("watch") or {}
    ign = (cfg.get("watch") or {}).get("ignore") or []
    today = now.astimezone(ET).date()
    soon = (today + timedelta(days=14)).isoformat()
    first_run = not prev.get("watch_seen")   # the first read with workflows sets the baseline: nothing is "new" then
    seen = dict(prev.get("watch_seen") or {})
    items, auto = [], []
    for w in W.get("workflows") or []:
        old = seen.get(w["id"])
        if old is None:
            seen[w["id"]] = old = {"version": w.get("version"), "first_seen": W.get("read_at"), "baseline": first_run,
                                   "new": not first_run and bool(w.get("drips") or w.get("dates"))}
        if w["id"] in tracked_ids or ignored(w["name"], ign):
            continue
        listy = bool(w.get("drips") or w.get("dates"))
        nxt = next((d for d in w.get("dates") or [] if today.isoformat() <= d <= soon), None)
        why = []
        if (w.get("sent_7d") or 0) > 0:
            why.append(f"sent {w['sent_7d']:,} emails in the last 7 days")
        if nxt:
            why.append(f"fixed-date wait on {day_label(nxt)}")
        if old.get("new"):
            why.append("new workflow with a drip or fixed-date wait")
        if listy and old.get("version") is not None and (w.get("version") or 0) > old["version"]:
            old["edited"] = {"version": w.get("version"), "at": w.get("updated_at")}
        if listy and old.get("edited"):
            why.append(f"edited {stamp(ts(old['edited']['at'])) if old['edited'].get('at') else ''} (v{old['edited']['version']})".replace("  ", " "))
        if not why:
            continue
        dates = w.get("dates") or []
        items.append({"kind": "Workflow", "name": w["name"], "status": "published", "why": "; ".join(why),
                      "first": day_label(dates[0]) if dates else None, "next": day_label(nxt) if nxt else None,
                      "audience": w.get("in_now"), "audience_note": "in the workflow now", "sender": w.get("from_name") or None,
                      "link": f"{GHL}/automation/workflow/{w['id']}", "id": w["id"]})
        if (w.get("sent_7d") or 0) > 0:
            auto.append(w)
    for b in W.get("bulk") or []:
        if ignored(b["name"], ign):
            continue
        at = ts(b["at"]) if b.get("at") else None
        items.append({"kind": "Email campaign", "name": b["name"], "status": b.get("status"),
                      "why": "GHL email campaign in the last 7 / next 14 days", "first": stamp(at) if at else None,
                      "next": stamp(at) if at and at > now else None, "audience": b.get("audience"), "audience_note": "contacts",
                      "sender": b.get("from_name") or None, "link": f"{GHL}/marketing/emails/scheduled"})
    return items, seen, auto


def report_text(camps, day, health, cfg):
    """Headline / Win / Watch for yesterday (ET), one block per active campaign. Plain text, ready to paste."""
    TH = cfg["thresholds"]
    lines = [f"NBR campaigns · daily report · {day_label(datetime.fromisoformat(day) + timedelta(days=1))} (covers {day_label(day)}, ET)", ""]
    for c in camps:
        y = zero()
        sent_names = []
        for e in c.get("emails") or []:
            x = (e.get("by_day") or {}).get(day)
            if x and x.get("tried"):
                y = add(y, x); sent_names.append(f"Email {e['n']}")
        A = c.get("apps") or {}
        ay = (A.get("by_day") or {}).get(day, 0)
        if c.get("ongoing"):   # ongoing sequence: left out unless enough went out yesterday AND a red line was crossed
            red = [k for k, v in checks(y, TH).items() if v == "red"]
            if not red or y["sent"] < ((c.get("report_rules") or {}).get("min_sent_day") or 0):
                continue
            names = {"bounce": f"bounces {pct(bounced(y), y['sent'], 2)}% (red line {TH['bounce_pct']['red']}%)",
                     "block": f"blocks {pct(y['blocked'], y['sent'], 2)}% (red line {TH['block_pct']['red']}%)",
                     "unsub": f"unsubscribes {pct(y['unsub'], y['delivered'], 2)}% (red line {TH['unsub_pct']['red']}%)",
                     "complaint": f"spam complaints {pct(y['complaints'], y['delivered'], 2)}% (red line {TH['complaint_pct']['red']}%)"}
            lines += [f"{c['name']} (ongoing sequence)",
                      f"Red line crossed yesterday: {'; '.join(names[k] for k in red)}. {y['sent']:,} sent, {' + '.join(sent_names)}.", ""]
            continue
        lines.append(c["name"])
        if y["tried"]:
            lines.append(f"Headline: {' + '.join(sent_names)} went to {y['sent']:,} people: {y['delivered']:,} delivered ({pct(y['delivered'], y['sent'])}%), "
                         f"{y['opened']:,} opened ({pct(y['opened'], y['delivered'])}%), {y['clicked']:,} clicked ({pct(y['clicked'], y['delivered'], 2)}%).")
            lv = checks(y, TH)
            if y["clicked"]:
                win = f"{y['clicked']:,} clicked through to {c.get('click_label') or 'the ISLA application page'} (clicks are the real interest signal; opens include Apple auto-opens)."
            elif ay:
                win = f"{ay} ISLA application{'s' if ay != 1 else ''} came in."
            elif not bounced(y) and not y["blocked"] and not y["complaints"]:
                win = "Clean delivery: 0 bounces, 0 blocks, 0 spam complaints."
            else:
                win = f"{pct(y['delivered'], y['sent'])}% delivered."
            lines.append("Win: " + win)
            watch = []
            if lv["bounce"] != "ok": watch.append(f"bounces {pct(bounced(y), y['sent'], 2)}% (limit {TH['bounce_pct']['amber']}%)")
            if lv["block"] != "ok": watch.append(f"blocks {pct(y['blocked'], y['sent'], 2)}% (limit {TH['block_pct']['amber']}%)")
            if lv["unsub"] != "ok": watch.append(f"unsubscribes {pct(y['unsub'], y['delivered'], 2)}% (limit {TH['unsub_pct']['amber']}%)")
            if lv["complaint"] != "ok": watch.append(f"spam complaints {pct(y['complaints'], y['delivered'], 2)}% (limit {TH['complaint_pct']['amber']}%)")
        else:
            lines.append("Headline: no campaign email went out yesterday.")
            lines.append("Win: –")
            watch = []
        nxt = next_line(c)
        lines.append("Watch: " + ("; ".join(watch) + ". " if watch else "nothing over the limits. ") + nxt)
        RWc = c.get("rows") or {}
        if RWc.get("ok"):
            Pg = RWc["progress"]; yd = next((d for d in Pg["days"] if d["day"] == day), None)
            lines.append(f"Warm-up: {Pg['unique']:,} contacts emailed so far (goal {Pg.get('goal_label') or Pg.get('goal')}); {(yd or {}).get('new', 0):,} new yesterday.")
            if RWc["gmail"].get("flag"):
                lines.append(f"Gmail opens: {RWc['gmail']['open_pct']}% of {RWc['gmail']['delivered']:,} delivered (near 0%: likely landing in spam).")
            if RWc["hold"]["call"] == "hold":
                lines.append("HOLD: " + "; ".join(RWc["hold"]["reasons"]) + ".")
        if A:
            lines.append(f"Applications: {ay} yesterday · {A.get('total', 0)} since {day_label(c['start'], False)} ({A.get('from_campaign', 0)} from campaign contacts).")
        lines.append("")
    # Monday's report: one line per ongoing sequence whose last 7 days (to Sunday) are over a bounce or block red line
    for c in camps:
        Wk = (c.get("report_rules") or {}).get("weekly")
        if not (c.get("ongoing") and Wk and day_label(datetime.fromisoformat(day) + timedelta(days=1)).startswith(Wk.get("weekday", "Mon"))):
            continue
        w7 = zero()
        for e in c.get("emails") or []:
            for d, x in (e.get("by_day") or {}).items():
                if x and (datetime.fromisoformat(day) - timedelta(days=6)).date().isoformat() <= d <= day:
                    w7 = add(w7, x)
        lv = checks(w7, TH)
        if w7["sent"] >= (Wk.get("min_sent_7d") or 0) and "red" in (lv["bounce"], lv["block"]):
            lines += [f"{Wk.get('label') or c['name']}: {bounced(w7):,} bounce{'s' if bounced(w7) != 1 else ''} + {w7['blocked']:,} block{'s' if w7['blocked'] != 1 else ''} in 7 days"
                      + (f"; {Wk['note']}." if Wk.get("note") else "."), ""]
    h = health
    for c in camps:
        if c.get("auto"):
            lines.append(f"Found automatically: “{c['name']}” is sending and isn't in config.json yet. Its card is on the page; check its settings.")
    lines.append(f"Account, last 7 days: bounces {h['bounce_pct']}% · blocks {h['block_pct']}% · sending notice: {h['notice']} · WU 5: {h['wu5']} · GHL warm-up: {h['warmup']}.")
    return "\n".join(lines).strip() + "\n"


def health_strip(data, ui, cfg):
    M = (data or {}).get("mail") or {}
    t7 = M.get("tiles_7d") or {}
    ghl_part = next((p for p in (data or {}).get("parts", []) if p.get("key") == "ghl"), {})
    s = (ui or {}).get("sending") or {}
    w = (ui or {}).get("warmup") or {}
    A = cfg["automated_warmup"]
    wst = w.get("status")
    return {"bounce_pct": t7.get("bounce_pct"), "block_pct": t7.get("block_pct"), "sent_7d": t7.get("sent"),
            "as_of": ghl_part.get("read_at"), "as_of_label": ghl_part.get("read_label"),
            "notice": "none" if s.get("state") == "normal" else (s.get("title") or s.get("state") or "not read"),
            "notice_state": s.get("state"),
            "wu5": "paused (draft)" if wst == "draft" else ("sending (published)" if wst == "published" else (wst or "not read")),
            "wu5_state": wst, "wu5_read_at": (ui or {}).get("read_at"),
            "warmup": A["status"], "warmup_checked_at": A["checked_at"], "warmup_note": A.get("note")}


def main():
    cfg_all = load("config.json")
    cfg = cfg_all["campaigns"]
    ui, data, prev = load("ui.json", {}), load("data.json", {}), load("campaigns.json", {}) or {}
    now = datetime.now(timezone.utc)
    now_et = now.astimezone(ET)
    today = now_et.date().isoformat()
    yday = (now_et.date() - timedelta(days=1)).isoformat()
    reads = (ui or {}).get("campaigns") or {}
    prev_by_key = {c["key"]: c for c in (prev.get("campaigns") or []) + (prev.get("past") or [])}
    tracked = {w.get("workflow_id") for c in cfg["list"] for w in [c, *(c.get("extra_workflows") or [])] if w.get("workflow_id")}
    # workflows a rows campaign reads by name prefix (later ISLA Wigs workflows) are tracked too
    for c in cfg["list"]:
        if c.get("active") and c.get("workflow_prefix"):
            pre = _key(c["workflow_prefix"])
            tracked |= {w["id"] for w in ((ui or {}).get("watch") or {}).get("workflows") or [] if _key(w.get("name")).startswith(pre)}
            tracked |= {w["id"] for w in (((reads.get(c["key"]) or {}).get("rows") or {}).get("workflows") or [])}
    looks, seen, found = needs_a_look(ui, cfg, prev, now, tracked)
    # campaigns found automatically: kept in campaigns.json ("auto") until added to config.json; the Mac read serves them too
    autos = {a["workflow_id"]: a for a in prev.get("auto") or [] if a.get("workflow_id") not in tracked}
    for w in found:
        a = autos.get(w["id"]) or {"key": "auto-" + w["id"][:8], "workflow_id": w["id"], "auto": True, "active": True,
                                   "start": (w.get("dates") or [None])[0] or (now_et.date() - timedelta(days=7)).isoformat(),
                                   "emails": [], "audience": "found automatically", "utm_campaign": None}
        a.update(name=w["name"], short=w["name"][:40], sender=w.get("from_name") or "–", audience_size=w.get("enrolled"))
        a["end"] = max([a.get("end") or today, today] + list(w.get("dates") or []))
        autos[w["id"]] = a
    active, past = [], []
    for c in cfg["list"]:
        if c.get("hidden"):   # retired: off the page entirely (final numbers in data/archive/)
            continue
        is_active = c.get("active") and (c.get("ongoing") or today <= (datetime.fromisoformat(c["end"]) + timedelta(days=2)).date().isoformat())
        R = reads.get(c["key"])
        if R or is_active:
            card = build_campaign(c, R, now, cfg["thresholds"], cfg["stale_hours"])
        else:
            card = prev_by_key.get(c["key"]) or build_campaign(c, None, now, cfg["thresholds"], cfg["stale_hours"])
        card["plan_items"] = plan_check(c, card, R)
        if R or is_active:
            for x in c.get("extra_workflows") or []:
                X = merge_extra(card, c, x, reads.get(x["key"]), now, cfg["thresholds"], cfg["stale_hours"])
                card["plan_items"] += plan_check(x, X, reads.get(x["key"]))
        (active if is_active else past).append(card)
    for a in autos.values():   # found automatically: same card, marked; ends 2 days after its last send like the others
        if not a.get("active") or today > (datetime.fromisoformat(a["end"]) + timedelta(days=2)).date().isoformat():
            a["active"] = False
        R = reads.get(a["key"])
        card = build_campaign(a, R, now, cfg["thresholds"], cfg["stale_hours"])
        card["plan_items"] = []
        (active if a["active"] else past).append(card)
    health = health_strip(data, ui, cfg)
    health["account"] = {k: v for k, v in (cfg.get("account") or {}).items() if not k.startswith("_")}
    W = (ui or {}).get("watch") or {}
    # today's report: fixed by the first build after 7:00 AM ET whose campaign reads are from today; kept until tomorrow's
    F = prev.get("frozen") or {}
    hm = now_et.strftime("%H:%M")
    fresh = all(c.get("read_at") and ts(c["read_at"]).astimezone(ET).date().isoformat() == today for c in active)
    remake = os.environ.get("NBR_REMAKE_REPORT") == today   # by hand, after a fix: make today's report again (same hours and fresh-read rules)
    if (F.get("day") != today or remake) and cfg["report_hour_et"] <= hm < cfg["report_until_et"] and fresh:
        F = {"day": today, "yesterday": yday, "at": now.isoformat(), "as_of": stamp(now), "report": report_text(active, yday, health, cfg)}
    # a retired (hidden) campaign's block comes out of the kept report too (its lines run from its name to the next blank line)
    hidden_names = {c["name"].strip() for c in cfg["list"] if c.get("hidden")}
    if F.get("report") and hidden_names:
        keep, skip = [], False
        for ln in F["report"].split("\n"):
            if ln.strip() in hidden_names:
                skip = True
                continue
            if skip and not ln.strip():
                skip = False
                continue
            if not skip:
                keep.append(ln)
        F = {**F, "report": "\n".join(keep)}
    head = active[0] if active else None
    out = {"version": PAGE_VERSION, "generated_at": now.isoformat(), "as_of": stamp(now), "today": today, "yesterday": yday,
           "update_times_et": cfg_all["schedule"]["update_times_et"], "thresholds": cfg["thresholds"], "stale_hours": cfg["stale_hours"],
           "dates_label": f"{day_label(head['start'], False)}–{datetime.fromisoformat(head['end']).day if head['start'][:7] == head['end'][:7] else day_label(head['end'], False)}" if head else None,
           "health": health, "campaigns": active, "past": past, "frozen": F,
           "needs_a_look": {"read_at": W.get("read_at"), "items": looks,
                            "ignore_count": len((cfg.get("watch") or {}).get("ignore") or []), "found": [c["name"] for c in active if c.get("auto")]},
           "watch_seen": seen, "auto": list(autos.values())}
    json.dump(out, open(os.path.join(ROOT, "campaigns.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"campaigns.json: {len(active)} active, {len(past)} past; report {'fixed ' + F.get('as_of', '') if F else 'not made yet'}.")


if __name__ == "__main__":
    main()
