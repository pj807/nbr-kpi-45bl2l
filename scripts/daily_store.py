"""Daily totals kept for good: daily.json in the repo (one row per ET day, totals only, no contact data).

Used by scripts/ui_update.py (adds the days of every GHL read, and one-off backfills) and scripts/pull.py
(merges the published copy, adds the API's failed counts, and works out the per-send rows the page's date filter shows).

Rules:
- A day that was never read has no row. The page shows it as "not read", never as 0.
- A part of a day that couldn't be read (GHL keeps bounce reasons 3 months, Postmaster ~5 weeks) is null, not 0.
- A newer read of a day replaces the older one; parts missing from the newer read keep the older value.
- Only this calendar year (ET) is kept: campaigns and days from earlier years never count (PJ, Dec 11).
"""
import json, os, re

KEYS = ("total", "accepted", "delivered", "opened", "clicked", "complained", "unsubscribed", "hard", "soft", "blocks", "failed", "rejected")
PARTS = ("warm", "reasons", "by_source", "bounces", "gmail", "api")


def load(path):
    if os.path.exists(path):
        d = json.load(open(path, encoding="utf-8"))
        d.setdefault("days", {}); d.setdefault("sends", {})
        return d
    return {"days": {}, "sends": {}}


def tot(x):
    return {k: int(x.get(k) or 0) for k in KEYS}


def merge_day(store, d, row):
    """row: {"t", "complete", "read_at", "src", and any of PARTS}. Keeps the newest complete read."""
    old = store["days"].get(d)
    if old:
        newer = (row.get("complete"), row.get("read_at") or "") >= (old.get("complete"), old.get("read_at") or "")
        base, top = (old, row) if newer else (row, old)
        merged = dict(base); merged.update({k: v for k, v in top.items() if v is not None})
        for k in PARTS:                       # a part the winning read couldn't read keeps the other read's value
            if top.get(k) is None and base.get(k) is not None:
                merged[k] = base[k]
        store["days"][d] = merged
    else:
        store["days"][d] = {k: v for k, v in row.items() if v is not None or k in ("bounces", "gmail", "warm", "reasons")}


def send_key(s):
    return f"{s.get('name')}|{(s.get('at') or '')[:16]}"


def merge_send(store, s, read_at):
    if s.get("scheduled"):
        return                                # future sends live in data.json (section 4), not here
    k = send_key(s)
    old = store["sends"].get(k)
    if not old or (read_at or "") >= (old.get("_read_at") or ""):
        store["sends"][k] = dict(s, _read_at=read_at)


def from_read(store, r):
    """Add one GHL read (daily or backfill) to the store."""
    today, read_at = r["today"], r["read_at"]
    year = today[:4]
    pm = {x["date"]: {"spam": x.get("spam"), "error_rate": x.get("error_rate")} for x in ((r.get("postmaster") or {}).get("days") or [])}
    warm = (r.get("warmup") or {}).get("days") or {}
    fr = r.get("failed_reasons") or {}
    bb = r.get("bounces_by_day") or {}
    for d, x in (r.get("days") or {}).items():
        if d[:4] != year:
            continue
        f = fr.get(d)
        b = bb.get(d)
        t = tot(x)
        if b is not None and not b and (t["hard"] + t["soft"]) > 0:
            b = None                          # GHL returned nothing for a day that had bounces: not read
        merge_day(store, d, {
            "t": t, "complete": d < today, "read_at": read_at, "src": r.get("mode") or "daily",
            "warm": tot(warm[d]) if d in warm else None,
            "reasons": {"sampled": f.get("sampled", 0), "total": f.get("total", 0), "by": f.get("reasons") or {}} if f else None,
            "by_source": (f.get("by_source") or {}) if f else None,
            "bounces": b,
            "gmail": pm.get(d),
        })
    for d, g in pm.items():                   # Postmaster can cover a day the GHL part didn't
        if d[:4] == year and d in store["days"] and store["days"][d].get("gmail") is None:
            store["days"][d]["gmail"] = g
    for s in r.get("sends") or []:
        if (s.get("at") or "")[:4] == year:
            merge_send(store, s, read_at)


ID = re.compile(r"[A-Za-z0-9]{20,}")


def scrub(text):
    """GHL error text can name an account ID ("Company not found for <id>"): masked, like scripts/ghl_read.js does."""
    return ID.sub("#", text) if isinstance(text, str) else text


def scrub_counts(m):
    out = {}
    for k, v in (m or {}).items():
        k2 = scrub(k)
        out[k2] = (out.get(k2, 0) + v) if isinstance(v, (int, float)) else scrub_counts(v) if isinstance(v, dict) else v
    return out


def save(store, path, year):
    for x in store["days"].values():
        if x.get("reasons"):
            x["reasons"]["by"] = scrub_counts(x["reasons"].get("by"))
        if x.get("by_source"):
            x["by_source"] = {scrub(k): scrub_counts(v) for k, v in x["by_source"].items()}
    store["days"] = {d: v for d, v in sorted(store["days"].items()) if d[:4] == year}
    store["sends"] = {k: v for k, v in sorted(store["sends"].items()) if (v.get("at") or "")[:4] == year}
    store["first_day"] = min(store["days"]) if store["days"] else None
    store["_how"] = ("Daily email totals kept for good (scripts/daily_store.py): one row per ET day, totals only, no contact data. "
                     "t = GHL email reporting totals; warm = WU 5 warm-up workflow; reasons = GHL's error text on a sample of failed emails; "
                     "bounces = GHL bounce classification (GHL keeps 3 months); gmail = Google Postmaster via GHL; api = failed/tried from the GHL API. "
                     "null = not read (never 0). A day with no row was never read. This calendar year only.")
    out = {k: store[k] for k in ("_how", "first_day", "days", "sends", "send_rows") if k in store}
    json.dump(out, open(path, "w", encoding="utf-8"), indent=0, ensure_ascii=False, sort_keys=False, separators=(",", ":"))
    open(path, "a", encoding="utf-8").write("\n")
