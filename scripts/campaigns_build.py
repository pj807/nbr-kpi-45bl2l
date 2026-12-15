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
PAGE_VERSION = "1.0.2"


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
    out["survey_name"] = (c.get("survey") or {}).get("name")
    if not R or not R.get("ok"):
        out.update(status="unknown", read_at=(R or {}).get("read_at"), emails=[
            {"n": i + 1, "subject": e["subject"], "send_at": e["send_at"], "status": "scheduled", "total": zero(), "by_day": {}, "batches": [], "waiting": None}
            for i, e in enumerate(c.get("emails") or [])], why="No GHL read for this campaign yet.")
        return out
    out["read_at"] = R["read_at"]
    out["read_label"] = stamp(ts(R["read_at"]))
    out["stale"] = (now - ts(R["read_at"])).total_seconds() / 3600 > stale_h
    W = R.get("workflow") or {}
    out["workflow_status"], out["workflow_version"] = W.get("status"), W.get("version")
    if len(R.get("emails") or []) != out["planned"]:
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
    last_e = emails[-1] if emails else None
    all_done = bool(emails) and all(e["status"] == "sent" for e in emails) and not active
    out["status"] = ("paused" if W.get("status") != "published" and not all_done else
                     "finished" if all_done or (today > c["end"] and not out["next"]) else "live")
    out["emails_sent"] = len(sent_emails)
    out["emails_left"] = len(emails) - len([e for e in emails if e["status"] == "sent"])
    out["last_send"] = last_e["date"] if last_e else c.get("end")
    out["total"] = {k: sum((e["total"] or {}).get(k) or 0 for e in emails) for k in KEYS}
    out["levels"] = checks(out["total"], TH)
    out["apps"] = R.get("apps")
    out["apps_error"] = R.get("apps_error")
    return out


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
        lines.append(c["name"])
        if y["tried"]:
            lines.append(f"Headline: {' + '.join(sent_names)} went to {y['sent']:,} people: {y['delivered']:,} delivered ({pct(y['delivered'], y['sent'])}%), "
                         f"{y['opened']:,} opened ({pct(y['opened'], y['delivered'])}%), {y['clicked']:,} clicked ({pct(y['clicked'], y['delivered'], 2)}%).")
            lv = checks(y, TH)
            if y["clicked"]:
                win = f"{y['clicked']:,} clicked through to the ISLA application page (clicks are the real interest signal; opens include Apple auto-opens)."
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
        n = c.get("next")
        nxt = f"Next: Email {n['n']} {n['label']} ({n['manila']}), next batch {n['contacts']:,} contacts." if n else "Next: all emails have been sent."
        lines.append("Watch: " + ("; ".join(watch) + ". " if watch else "nothing over the limits. ") + nxt)
        if A:
            lines.append(f"Applications: {ay} yesterday · {A.get('total', 0)} since {day_label(c['start'], False)} ({A.get('from_campaign', 0)} from campaign contacts).")
        lines.append("")
    h = health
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
    active, past = [], []
    for c in cfg["list"]:
        is_active = c.get("active") and today <= (datetime.fromisoformat(c["end"]) + timedelta(days=2)).date().isoformat()
        R = reads.get(c["key"])
        if R or is_active:
            card = build_campaign(c, R, now, cfg["thresholds"], cfg["stale_hours"])
        else:
            card = prev_by_key.get(c["key"]) or build_campaign(c, None, now, cfg["thresholds"], cfg["stale_hours"])
        (active if is_active else past).append(card)
    health = health_strip(data, ui, cfg)
    # today's report: fixed by the first build after 7:00 AM ET whose campaign reads are from today; kept until tomorrow's
    F = prev.get("frozen") or {}
    hm = now_et.strftime("%H:%M")
    fresh = all(c.get("read_at") and ts(c["read_at"]).astimezone(ET).date().isoformat() == today for c in active)
    if F.get("day") != today and cfg["report_hour_et"] <= hm < cfg["report_until_et"] and fresh:
        F = {"day": today, "yesterday": yday, "at": now.isoformat(), "as_of": stamp(now), "report": report_text(active, yday, health, cfg)}
    head = active[0] if active else None
    out = {"version": PAGE_VERSION, "generated_at": now.isoformat(), "as_of": stamp(now), "today": today, "yesterday": yday,
           "update_times_et": cfg_all["schedule"]["update_times_et"], "thresholds": cfg["thresholds"], "stale_hours": cfg["stale_hours"],
           "dates_label": f"{day_label(head['start'], False)}–{datetime.fromisoformat(head['end']).day}" if head else None,
           "health": health, "campaigns": active, "past": past, "frozen": F}
    json.dump(out, open(os.path.join(ROOT, "campaigns.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    print(f"campaigns.json: {len(active)} active, {len(past)} past; report {'fixed ' + F.get('as_of', '') if F else 'not made yet'}.")


if __name__ == "__main__":
    main()
