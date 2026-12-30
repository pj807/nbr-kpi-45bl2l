"""Receive one GHL read from scripts/ghl_read.js and save it to data/raw/ (Mac only, private).

Listens on 127.0.0.1 only (never the network), on one secret path made fresh for each run, accepts ONE post,
saves it, and exits. Nothing is sent anywhere. Usage:
    python3 scripts/receive.py <port> <secret> <out_file> [timeout_seconds]
"""
import http.server, os, sys, threading

PORT, SECRET, OUT = int(sys.argv[1]), sys.argv[2], sys.argv[3]
TIMEOUT = int(sys.argv[4]) if len(sys.argv) > 4 else 900
ALLOWED_ORIGIN = "https://app.gohighlevel.com"
done = threading.Event()


class H(http.server.BaseHTTPRequestHandler):
    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", ALLOWED_ORIGIN)
        self.send_header("Access-Control-Allow-Methods", "GET, POST")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.send_header("Access-Control-Allow-Private-Network", "true")

    def do_OPTIONS(self):
        self.send_response(204); self._cors(); self.end_headers()

    def do_GET(self):   # serves scripts/ghl_read.js to the GHL tab, so the code that runs is exactly the file
        if self.path == "/nbr-kpi/" + SECRET + "/campaigns.json":   # the active campaigns from config.json (Campaigns page)
            import json
            cfg = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config.json"), encoding="utf-8"))
            keep = ("key", "workflow_id", "start", "end", "emails", "survey", "exit_tags", "rows", "groups", "workflow_prefix", "email_workflows")
            camps = [{k: c.get(k) for k in keep} for c in (cfg.get("campaigns") or {}).get("list", []) if c.get("active")]
            for c in (cfg.get("campaigns") or {}).get("list", []):   # second workflows of a campaign ("Daily adds"): read like their own campaign
                for x in (c.get("extra_workflows") or []) if c.get("active") else []:
                    camps.append({**{k: x.get(k) for k in keep}, "survey": c.get("survey"), "branches": bool(x.get("branches"))})
            from datetime import datetime, timedelta
            from zoneinfo import ZoneInfo
            t = datetime.now(ZoneInfo("America/New_York")).date()
            for c, src in zip(camps, [c for c in (cfg.get("campaigns") or {}).get("list", []) if c.get("active")]):
                if src.get("ongoing"):   # ongoing sequence: read only the last window_days ET days (today included)
                    c["start"] = max(src.get("start") or "", (t - timedelta(days=(src.get("window_days") or 14) - 1)).isoformat())
                    c["end"] = t.isoformat()
            try:   # campaigns found automatically by campaigns_build.py ("Found automatically · check settings"), until added to config
                cj = json.load(open(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "campaigns.json"), encoding="utf-8"))
                have = {c["workflow_id"] for c in camps if c.get("workflow_id")}
                camps += [{k: a.get(k) for k in keep} for a in cj.get("auto") or [] if a.get("active") and a.get("workflow_id") not in have]
            except Exception:
                pass
            body = json.dumps({"list": camps}).encode()
            self.send_response(200); self._cors(); self.send_header("Content-Type", "application/json"); self.end_headers(); self.wfile.write(body)
            return
        if self.path != "/nbr-kpi/" + SECRET + "/read.js":
            self.send_response(404); self.end_headers(); return
        js = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "ghl_read.js"), "rb").read()
        self.send_response(200); self._cors(); self.send_header("Content-Type", "text/javascript"); self.end_headers(); self.wfile.write(js)

    def do_POST(self):
        ok = self.path == "/nbr-kpi/" + SECRET and self.headers.get("Origin") == ALLOWED_ORIGIN
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(min(n, 2_000_000)) if ok else b""
        if not ok or not body:
            self.send_response(403); self._cors(); self.end_headers(); return
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        with open(OUT, "wb") as f:
            f.write(body)
        self.send_response(200); self._cors(); self.end_headers(); self.wfile.write(b"saved")
        done.set()

    def log_message(self, *a):
        pass


srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
threading.Thread(target=srv.serve_forever, daemon=True).start()
got = done.wait(TIMEOUT)
srv.shutdown()
print("received" if got else "timeout")
sys.exit(0 if got else 2)
