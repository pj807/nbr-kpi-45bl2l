"""Record the current NBR automations and campaigns as "the plan" in config.json (used by the page's
"New or changed, not in the plan" flag). Reads only local files: ui.json (the Mac's GHL read: email steps per
automation) and data.json → _api (the GitHub Action's API read: workflow status + last change, campaigns).
Nothing in GHL is touched. Names, statuses, dates and email-step counts only.
Usage: python3 -I scripts/plan_update.py   (then ./refresh.sh to publish)
"""
import json, os, re
from datetime import datetime, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
cfg_p, ui_p, data_p = (os.path.join(ROOT, f) for f in ("config.json", "ui.json", "data.json"))
cfg = json.load(open(cfg_p, encoding="utf-8"))
ui = json.load(open(ui_p, encoding="utf-8")) if os.path.exists(ui_p) else {}
api = (json.load(open(data_p, encoding="utf-8")) if os.path.exists(data_p) else {}).get("_api") or {}

nk = lambda s: re.sub(r"[^a-z0-9]+", "", (s or "").lower())     # the Mac read drops & and quotes from names
autos = {nk(a["name"]): a for a in ui.get("automations") or []}
old = cfg.get("plan") or {}
wf = {}
for w in api.get("workflows") or [{"name": a["name"], "status": a["status"], "updated_at": a.get("updated_at")} for a in autos.values()]:
    if w.get("status") != "published":
        continue
    a = autos.get(nk(w["name"])) or {}
    es = a.get("email_steps")
    if es is None:
        es = ((old.get("workflows") or {}).get(w["name"]) or {}).get("email_steps")
    wf[w["name"]] = {"status": w["status"], "updated_at": w.get("updated_at"), "email_steps": es}
camps = {c["name"]: {"status": c.get("status"), "updated_at": c.get("updated_at")}
         for c in api.get("campaigns") or [] if c.get("status") in ("scheduled", "active", "processing", "running", "resumed", "paused")}

added = sorted(set(wf) - set(old.get("workflows") or {})) + sorted(set(camps) - set(old.get("campaigns") or {}))
changed = sorted(k for k, v in wf.items() if (old.get("workflows") or {}).get(k) not in (None, v))
cfg["plan"] = {"_how": "Live (published) automations and running/scheduled campaigns as last checked. The page flags anything that "
                       "appears, is published/resumed or is changed after this. Update with scripts/plan_update.py.",
               "read_at": datetime.now(timezone.utc).isoformat(), "workflows": dict(sorted(wf.items())), "campaigns": dict(sorted(camps.items()))}
json.dump(cfg, open(cfg_p, "w", encoding="utf-8"), indent=1, ensure_ascii=False)
print(f"Plan updated: {len(wf)} live automations ({sum(1 for v in wf.values() if v['email_steps'])} with email steps), {len(camps)} campaigns.")
print("New in the plan:", ", ".join(added) or "none")
print("Changed:", ", ".join(changed) or "none")
