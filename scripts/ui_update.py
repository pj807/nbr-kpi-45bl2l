"""Merge one GHL read (data/raw/ghl_read_<date>.txt, made by scripts/ghl_read.js) into ui.json.

Refuses the file if its "#check" line doesn't match (so a cut-off or edited read never gets in), if it isn't the
NBR read format, or if it holds anything that looks like an email address. ui.json keeps totals only, 60 days.
Usage: python3 scripts/ui_update.py data/raw/ghl_read_<date>.txt
"""
import hashlib, json, os, re, sys
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = os.path.join(ROOT, "ui.json")


def stop(msg):
    raise SystemExit("ui_update: stopped, ui.json not changed. " + msg)


def load_read(path):
    text = open(path, encoding="utf-8").read().strip()
    if "\n#check " not in text:
        stop("The read has no #check line (it may be cut off).")
    body, check = text.rsplit("\n#check ", 1)
    if hashlib.sha256(body.encode("utf-8")).hexdigest()[:12] != check.strip():
        stop("The #check line doesn't match the read (cut off or changed).")
    if re.search(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}", body):
        stop("The read contains something that looks like an email address.")
    r = json.loads(body)
    if r.get("v") != 2 or not r.get("location_ok") or r.get("tz") != "America/New_York":
        stop("This is not an NBR v2 read.")
    return r


def until_from(title):
    """'... The services will resume at 02/12/2026 01:05 PM UTC.' -> ISO time (GHL writes day/month/year)."""
    m = re.search(r"(\d{2})/(\d{2})/(\d{4}) (\d{1,2}):(\d{2}) (AM|PM) UTC", title or "")
    if not m:
        return None
    d, mo, y, h, mi, ap = m.groups()
    h = int(h) % 12 + (12 if ap == "PM" else 0)
    return datetime(int(y), int(mo), int(d), h, int(mi), tzinfo=timezone.utc).isoformat()


def store_mod():
    import importlib.util
    spec = importlib.util.spec_from_file_location("daily_store", os.path.join(ROOT, "scripts", "daily_store.py"))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    return m


def to_store(r):
    """Every read (daily or backfill) also goes into daily.json, kept for good (the page's date filter)."""
    DS = store_mod()
    path = os.path.join(ROOT, "daily.json")
    st = DS.load(path)
    DS.from_read(st, r)
    DS.save(st, path, r["today"][:4])
    print(f"daily.json: {len(st['days'])} days kept ({st.get('first_day')} on), {len(st['sends'])} sends.")


def main(path):
    r = load_read(path)
    if r.get("mode") == "backfill":                     # one-off backfill: daily.json only, ui.json ("now") untouched
        to_store(r)
        return
    ui = json.load(open(UI, encoding="utf-8")) if os.path.exists(UI) else {}
    if ui.get("v") != 2:
        ui = {"v": 2, "_note": "UI/session totals read from GHL on the Mac (scripts/ghl_read.js). Totals only.", "days": {}, "warmup_days": {}, "failed_reasons": {}}
    today = r["today"]
    for d, x in r["days"].items():                       # a day read while it was still running is marked partial
        ui["days"][d] = dict(x, complete=d < today, read_at=r["read_at"])
    for d, x in r["warmup"]["days"].items():
        ui["warmup_days"][d] = dict(x, complete=d < today)
    for d, x in r["failed_reasons"].items():
        ui["failed_reasons"][d] = dict(x, complete=d < today)
    for k in ("days", "warmup_days", "failed_reasons"):  # keep 60 days
        ui[k] = dict(sorted(ui[k].items())[-60:])
    s = r.get("sending") or {}
    ui.update({
        "read_at": r["read_at"], "read_today": today,
        "warmup": {k: r["warmup"].get(k) for k in ("name", "status", "changed_at", "enrolled")},
        "sends": r["sends"], "bounces": r["bounces"], "postmaster": r["postmaster"], "list": r["list"],
        "sending": {"state": ("blocked" if s.get("show") and "block" in (s.get("title") or "").lower() else
                              "limited" if s.get("show") and "limit" in (s.get("title") or "").lower() else
                              "normal" if s else None),
                    "title": s.get("title"), "until": until_from(s.get("title"))},
        "read_errors": r.get("errors", []),
        "automations": r.get("automations"),            # live automations: email steps, sender domains, 7-day delivery
    })
    if r.get("watch") and (r["watch"].get("workflows") or not (ui.get("watch") or {}).get("workflows")):
        ui["watch"] = r["watch"]                         # Campaigns page "Needs a look" (a read that got no workflows keeps the last good)
    if r.get("campaigns"):                               # Campaigns page: last good read per campaign (a failed one keeps the last good)
        camps = ui.get("campaigns") or {}
        for k, c in r["campaigns"].items():
            if c.get("ok") or k not in camps:
                camps[k] = c
            else:
                camps[k]["last_error"] = {"at": c.get("read_at"), "error": c.get("error")}
        ui["campaigns"] = camps
    en = r["warmup"].get("enrolled")                     # WU 5 contacts in it now: remember since when it's above 0
    if en is not None:
        if en.get("active", 0) > 0:
            ui["warmup_active_since"] = ui.get("warmup_active_since") or r["read_at"]
        else:
            ui.pop("warmup_active_since", None)
    if ui["sending"]["state"] == "blocked":             # remembered for the "sending was blocked" flag (48 h)
        ui["last_blocked"] = {"title": s.get("title"), "until": ui["sending"]["until"], "seen_at": r["read_at"]}
    e1 = next((x for x in r["sends"] if x["name"].startswith("[ISLA] BFCM Email 1")), None)
    if e1:                                               # kept for the "which number is delivered" check
        ui["email1_check"] = e1
    json.dump(ui, open(UI, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    to_store(r)
    print(f"ui.json updated from the GHL read at {r['read_at']} ({len(r['days'])} days, {len(r['sends'])} sends).")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        stop("Usage: python3 scripts/ui_update.py data/raw/ghl_read_<date>.txt")
    main(sys.argv[1])
