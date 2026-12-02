"""NBR KPI dashboard: one-off READ-ONLY test of what GHL's API (GHL_TOKEN) can give. Run by hand in the GitHub Action
"API test". Prints totals, field NAMES, status words and automation/campaign names only: never a contact name, email,
phone or ID, and never the token. NBR location only. Every call is a GET, except the read-only contact search
(POST /contacts/search, the same kind of search the Mac read uses), which only reads the "total".
Usage: python3 -I scripts/api_probe.py 2026-11-30 2026-12-01
"""
import hashlib, json, os, re, sys, time, urllib.request, urllib.parse, urllib.error
from collections import Counter
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CFG = json.load(open(os.path.join(ROOT, "config.json"), encoding="utf-8"))
LOC, TZ = CFG["location_id"], ZoneInfo("America/New_York")
FORBIDDEN = set(CFG.get("forbidden_location_sha256", []))
TOK = os.environ.get("GHL_TOKEN", "").strip()
if LOC != "JResmiMkYCKiyhmQ3Aa3" or not TOK:
    raise SystemExit("Stopped: not the NBR location, or no GHL_TOKEN.")
POST_OK = ("/contacts/search",)
OUT = {}


def scrub(s):
    s = str(s)
    s = re.sub(r"[\w.+-]+@([\w-]+\.[\w.]+)", r"(email @\1)", s)
    s = re.sub(r"\b[A-Za-z0-9]{20,}\b", "(id)", s)
    s = re.sub(r"\b[0-9a-f]{8}-[0-9a-f-]{27,}\b", "(id)", s)
    return re.sub(r"\d{7,}", "#", s)[:160]


def call(method, host, path, params=None, body=None):
    method = method.upper()
    if method != "GET" and not (method == "POST" and path in POST_OK):
        raise SystemExit(f"Refused {method} {path}: read-only.")
    blob = json.dumps([path, params, body])
    if any(hashlib.sha256(w.encode()).hexdigest() in FORBIDDEN for w in re.findall(r"[A-Za-z0-9]{20}", blob)):
        raise SystemExit("Refused: names a non-NBR location.")
    url = host + path + ("?" + urllib.parse.urlencode(params, doseq=True) if params else "")
    data = json.dumps(body).encode() if body is not None else None
    for i in range(4):
        r = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": "Bearer " + TOK, "Version": "2021-07-28", "Accept": "application/json",
            "Content-Type": "application/json", "User-Agent": "nbr-kpi-probe/1.0"})
        try:
            with urllib.request.urlopen(r, timeout=90) as resp:
                return resp.status, json.loads(resp.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 429 or e.code >= 500:
                time.sleep(3 * (i + 1)); continue
            try:
                msg = json.loads(e.read() or b"{}").get("message")
            except Exception:
                msg = None
            return e.code, {"_error": scrub(msg) if msg else None}
        except urllib.error.URLError as e:
            time.sleep(3)
            last = str(e)
    return 0, {"_error": "no answer"}


S = "https://services.leadconnectorhq.com"
BK = "https://backend.leadconnectorhq.com"


def keys(objs):
    c = Counter()
    for o in objs:
        if isinstance(o, dict):
            c.update(o.keys())
    return sorted(f"{k} x{v}" for k, v in c.items())      # names as plain text, never "key": value


def et_range(d):
    a = datetime.combine(date.fromisoformat(d), datetime.min.time(), TZ)
    b = a + timedelta(days=1) - timedelta(milliseconds=1)
    f = lambda x: x.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")
    return f(a), f(b)


def main(days):
    # ---- workflows (names + status + dates)
    st, wf = call("GET", S, "/workflows/", {"locationId": LOC})
    wfl = wf.get("workflows", []) if st == 200 else []
    wname = {w.get("id"): w.get("name") for w in wfl}
    OUT["workflows_list"] = {"http": st, "count": len(wfl), "fields": keys(wfl),
                             "status_counts": dict(Counter(w.get("status") for w in wfl)),
                             "watch": [{k: w.get(k) for k in ("name", "status", "version", "createdAt", "updatedAt")}
                                       for w in wfl if re.search(r"WU 5|ISLA Application|3\.0", w.get("name") or "")]}
    sample_wf = next((w["id"] for w in wfl if (w.get("name") or "").startswith("WU 5")), None)
    if sample_wf:
        for path in (f"/workflows/{sample_wf}", f"/workflows/{sample_wf}/steps", f"/workflows/{sample_wf}/actions"):
            st, r = call("GET", S, path, {"locationId": LOC})
            OUT.setdefault("workflow_detail_paths", {})[path.replace(sample_wf, "{WU5}")] = {"http": st, "fields": sorted(r.keys())[:30], "error": r.get("_error")}

    # ---- campaigns (email schedule)
    st, sc = call("GET", S, "/emails/schedule", {"locationId": LOC, "limit": 100, "offset": 0})
    camps = (sc.get("schedules") or sc.get("data") or []) if st == 200 else []
    OUT["emails_schedule"] = {"http": st, "count": len(camps), "fields": keys(camps), "top_level": list(sc.keys())}
    bf = [c for c in camps if "BFCM Email" in (c.get("name") or "")]
    OUT["emails_schedule"]["bfcm"] = []
    for c in bf:
        row = {"name": c.get("name")}
        for k, v in c.items():
            if isinstance(v, (int, float, bool)) or k in ("emailStatus", "status", "campaignType", "senderDomain", "sendingDomain", "rotate"):
                row[k] = v
            elif isinstance(v, str) and re.search(r"from|sender|domain|reply", k, re.I):
                row[k] = scrub(v) if v else "(blank)"
            elif isinstance(v, dict) and re.search(r"stat|from|sender|setting", k, re.I):
                row[k] = {kk: (vv if isinstance(vv, (int, float, bool)) else scrub(vv) if isinstance(vv, str) else type(vv).__name__) for kk, vv in v.items()}
        OUT["emails_schedule"]["bfcm"].append(row)
    if bf:
        cid = bf[0].get("id") or bf[0].get("_id")
        bid = bf[0].get("bulkRequestId")
        for host, path in ((S, f"/emails/schedule/{cid}"), (S, f"/bulk-actions/request/{bid}"), (BK, f"/bulk-actions/request/{bid}/"),
                           (S, f"/emails/schedule/{cid}/stats")):
            st, r = call("GET", host, path, {"locationId": LOC})
            OUT.setdefault("campaign_detail_paths", {})[host.split("//")[1].split(".")[0] + path.replace(str(cid), "{id}").replace(str(bid), "{bulk}")] = {
                "http": st, "fields": sorted(r.keys())[:30], "error": r.get("_error")}

    # ---- per-message statuses: /conversations/messages/export, per ET day
    OUT["messages_export"] = {}
    for d in days:
        a, b = et_range(d)
        cur, msgs = None, []
        while True:
            p = {"locationId": LOC, "channel": "Email", "limit": 1000, "startDate": a, "endDate": b}
            if cur:
                p["cursor"] = cur
            st, r = call("GET", S, "/conversations/messages/export", p)
            if st != 200:
                break
            msgs += r.get("messages", [])
            cur = r.get("nextCursor")
            if not cur or not r.get("messages") or len(msgs) > 40000:
                break
        out = [m for m in msgs if m.get("direction") == "outbound"]
        enum = {}
        for k in ("status", "source", "messageType", "type", "contentType", "direction", "messageSource"):
            vals = Counter(str(m.get(k)) for m in out)
            if len(vals) <= 25:
                enum[k] = dict(vals)
        metaf = keys([m.get("meta") for m in out if isinstance(m.get("meta"), dict)])
        # what meta.mailgun holds: sub-field names and the counts of short text values (status-like words only)
        mg = [((m.get("meta") or {}).get("mailgun") or {}) for m in out]
        mg = [x for x in mg if isinstance(x, dict)]
        mgk, mgv = keys(mg), {}
        for x in mg:
            for k, v in x.items():
                if isinstance(v, (str, bool, int)) and not isinstance(v, bool) or isinstance(v, bool):
                    sv = scrub(v) if isinstance(v, str) else v
                    if isinstance(sv, str) and (len(sv) > 40 or "(" in sv):
                        continue
                    mgv.setdefault(k, Counter())[str(sv)] += 1
                elif isinstance(v, dict):
                    for kk, vv in v.items():
                        if isinstance(vv, (str, int, bool)) and len(str(vv)) <= 40 and "@" not in str(vv):
                            mgv.setdefault(k + "." + kk, Counter())[str(vv)] += 1
        metaf = {"meta": metaf, "mailgun_fields": mgk, "mailgun_values": {k: dict(c.most_common(8)) for k, c in mgv.items() if len(c) <= 30}}
        # attribution to a workflow / campaign if a field carries it
        attr = {}
        for k in ("workflowId", "campaignId", "bulkActionId", "bulkRequestId", "altId"):
            ids = Counter(m.get(k) for m in out if m.get(k))
            if ids:
                attr[k] = {"distinct": len(ids), "top": [(wname.get(i, "(not a workflow)"), c) for i, c in ids.most_common(6)]}
        errs = Counter(scrub((m.get("error") or {}).get("message") if isinstance(m.get("error"), dict) else m.get("error")) for m in out if m.get("error"))
        OUT["messages_export"][d] = {"http": st, "all": len(msgs), "outbound": len(out), "fields": keys(out), "meta_fields": metaf,
                                     "enums": enum, "attribution": attr, "errors": dict(errs.most_common(5))}
        # details for a few messages of each status: what /messages/{id} and /messages/email/{id} return
        if d == days[-1]:
            det = {}
            by_status = {}
            for m in out:
                by_status.setdefault(str(m.get("status")), []).append(m)
            for s_, ms in by_status.items():
                for m in ms[:3]:
                    mid = m.get("id")
                    st1, r1 = call("GET", S, f"/conversations/messages/{mid}")
                    if st1 != 200:
                        det.setdefault("_detail_error", r1.get("_error"))
                    msg = r1.get("message", r1) if st1 == 200 else {}
                    em = (msg.get("meta") or {}).get("email") or {}
                    eids = em.get("messageIds") or []
                    st2, r2 = (call("GET", S, f"/conversations/messages/email/{eids[0]}") if eids else (None, {}))
                    e2 = r2.get("emailMessage", r2) if st2 == 200 else {}
                    frm = e2.get("from") or ""
                    det.setdefault(s_, []).append({
                        "msg_http": st1, "msg_fields": " ".join(sorted(msg.keys())[:40]), "msg_status": msg.get("status"), "msg_source": msg.get("source"),
                        "email_http": st2, "email_fields": " ".join(sorted(e2.keys())[:40]), "email_status": e2.get("status"), "email_provider": e2.get("provider"),
                        "from_domain": (frm.split("@")[-1].strip("> ") if "@" in frm else ("(blank)" if not frm else "(no @)")),
                        "has_error": bool(msg.get("error") or e2.get("error"))})
            OUT["message_details"] = det

    # ---- reporting / notice endpoints (GHL's own screens use these on the backend host)
    a, b = et_range(days[-1])
    tests = [
        (S, "/conversations-reporting/emails/aggregate", {"locationId": LOC, "provider": "leadconnector", "startDate": a, "endDate": b}),
        (BK, "/conversations-reporting/emails/aggregate", {"locationId": LOC, "provider": "leadconnector", "startDate": a, "endDate": b}),
        (S, "/conversations-reporting/emails", {"locationId": LOC, "status": "failed", "limit": 1, "startDate": a, "endDate": b}),
        (S, "/reporting/notification/revex/email-isv/email-blocked-status", {"locationId": LOC}),
        (BK, "/reporting/notification/revex/email-isv/email-blocked-status", {"locationId": LOC}),
        (S, f"/locations/{LOC}", None),
        (S, "/emails/builder", {"locationId": LOC, "limit": 1}),
        (S, "/email-isv/feature/google/postmaster/domain/list", {"locationId": LOC, "entityType": "LOCATION"}),
        (S, "/campaigns/", {"locationId": LOC}),
    ]
    OUT["other_endpoints"] = {}
    for host, path, p in tests:
        st, r = call("GET", host, path, p)
        nums = {}
        if st == 200 and isinstance(r.get("results"), dict):
            nums = {k: (v.get("value") if isinstance(v, dict) else v) for k, v in r["results"].items()}
        OUT["other_endpoints"][host.split("//")[1].split(".")[0] + path.replace(LOC, "{loc}")] = {
            "http": st, "fields": list(r.keys())[:20], "error": r.get("_error"), "numbers": nums,
            "total": r.get("total") if isinstance(r.get("total"), int) else None}

    # ---- whole list counts: GET total + the read-only search (total only, 1 row asked, row not read)
    st, r = call("GET", S, "/contacts/", {"locationId": LOC, "limit": 1})
    OUT["contacts_get_total"] = {"http": st, "total": (r.get("meta") or {}).get("total"), "error": r.get("_error")}
    searches = {
        "all": [],
        "email_exists": [{"field": "email", "operator": "exists"}],
        "no_email": [{"field": "email", "operator": "not_exists"}],
        "dnd_all": [{"field": "dnd", "operator": "eq", "value": True}],
        "email_dnd": [{"field": "email", "operator": "exists"}, {"field": "dndSettings.Email.status", "operator": "eq", "value": "active"}],
        "email_dnd_alt": [{"field": "email", "operator": "exists"}, {"field": "dnd_settings.Email.status", "operator": "eq", "value": "active"}],
        "invalid": [{"field": "email", "operator": "exists"}, {"field": "validEmail", "operator": "eq", "value": False}],
        "invalid_alt": [{"field": "email", "operator": "exists"}, {"field": "valid_email", "operator": "eq", "value": False}],
        "can_email": [{"field": "email", "operator": "exists"}, {"field": "dndSettings.Email.status", "operator": "not_eq", "value": "active"},
                      {"field": "validEmail", "operator": "not_eq", "value": False}, {"field": "dnd", "operator": "not_eq", "value": True}],
    }
    OUT["contacts_search"] = {}
    for k, f in searches.items():
        body = {"locationId": LOC, "page": 1, "pageLimit": 1}
        if f:
            body["filters"] = [{"group": "AND", "filters": f}]
        st, r = call("POST", S, "/contacts/search", None, body)
        OUT["contacts_search"][k] = {"http": st, "total": r.get("total"), "error": r.get("_error")}

    txt = json.dumps(OUT, indent=1, default=str)
    # last guard: nothing that looks like an email address or a contact ID leaves this script
    txt = re.sub(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}", "(email)", txt)
    print(txt)          # the workflow privacy-scans this output before showing it


if __name__ == "__main__":
    main(sys.argv[1:] or [(datetime.now(TZ).date() - timedelta(days=i)).isoformat() for i in (2, 1)])
