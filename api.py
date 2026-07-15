"""
api.py  --  HTTP integration surface  (Phase A).

The network transport of `service.submit` -- the form a custom-manufacturing
agent (OshCut / Xometry / ...) actually integrates: POST a structured spec, get
a versioned manifest. Deliberately stdlib-only (`http.server`) so there is NO
web-framework dependency to install, audit, or pin on the user machine -- the
same "orchestrate, don't add weight" instinct as the rest of the project. Swap
in FastAPI/Flask later if scale demands; the contract (`service.submit`) does
not change.

ENDPOINTS
  GET  /healthz   -> 200 {"ok": true}                       liveness
  GET  /version   -> 200 contract_info()                    a partner pins this
  POST /submit    -> 200 manifest (status ok|refused|error in the BODY)
                     400 if the body isn't valid JSON

DESIGN NOTES (robustness)
  - A REFUSAL or an engine ERROR is still HTTP 200 with the manifest in the body:
    those are *designed outcomes*, not transport failures. Only a malformed HTTP
    request (bad JSON) is a 4xx. This keeps the transport layer honest -- a
    partner distinguishes "the part can't be made" (200, status=refused) from
    "your request was garbage" (400) from "the server fell over" (5xx).
  - Every handler is wrapped so an unexpected exception becomes a clean 500 JSON
    body, never a stack trace leaked to the caller.
  - PURE wiring: the only engine call is `service.submit`, behind which the lazy
    kernel import lives. The self-test stubs `service._run_spec`, so the whole
    HTTP path is exercised in-container with no build123d and no key.

RUN
  py -3.12 api.py            # serve on 127.0.0.1:8000
  py -3.12 api.py --selftest # spin up + exercise every route, in-process
"""

from __future__ import annotations

import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from service import submit, contract_info

MAX_BODY_BYTES = 256 * 1024     # a spec is tiny; cap the body so a bad client can't OOM us


class _Handler(BaseHTTPRequestHandler):
    server_version = "ReasonCAD/1.0"

    # --- helpers -----------------------------------------------------------
    def _send_json(self, code, payload):
        body = json.dumps(payload, sort_keys=True).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):        # quiet by default; a real deploy adds logging
        pass

    # --- routes ------------------------------------------------------------
    def do_GET(self):
        try:
            if self.path == "/healthz":
                return self._send_json(200, {"ok": True})
            if self.path == "/version":
                return self._send_json(200, contract_info())
            return self._send_json(404, {"error": "not found", "path": self.path})
        except Exception as e:                      # never leak a traceback
            return self._send_json(500, {"error": "internal", "detail": str(e)})

    def do_POST(self):
        try:
            if self.path != "/submit":
                return self._send_json(404, {"error": "not found", "path": self.path})
            length = int(self.headers.get("Content-Length") or 0)
            if length <= 0:
                return self._send_json(400, {"error": "empty body; POST a spec JSON object"})
            if length > MAX_BODY_BYTES:
                return self._send_json(413, {"error": "spec too large"})
            raw = self.rfile.read(length)
            try:
                spec = json.loads(raw)
            except json.JSONDecodeError as e:
                return self._send_json(400, {"error": "invalid JSON", "detail": str(e)})
            manifest = submit(spec)                 # ok/refused/error all -> 200 + manifest
            return self._send_json(200, manifest)
        except Exception as e:
            return self._send_json(500, {"error": "internal", "detail": str(e)})


def make_server(host="127.0.0.1", port=8000):
    return ThreadingHTTPServer((host, port), _Handler)


def serve(host="127.0.0.1", port=8000):
    srv = make_server(host, port)
    print(f"ReasonCAD API on http://{host}:{port}  "
          f"(POST /submit, GET /version, GET /healthz)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        srv.shutdown()


# ===========================================================================
# Self-test -- run directly:  python3 api.py --selftest
# Starts the real server on an ephemeral port in a thread, hits every route with
# urllib, asserts the responses, with service._run_spec STUBBED (no kernel/key).
# ===========================================================================
if __name__ == "__main__":
    if "--selftest" in sys.argv:
        import threading
        import urllib.request
        import urllib.error
        import service as _service

        def _ok_env(spec):
            return {"status": "ok", "spec": spec, "stl_path": "o/x.stl",
                    "glb_path": None, "step_path": "o/x.step",
                    "volume_mm3": 9749.2, "bbox_mm": [43.0, 43.0, 46.0],
                    "validation": {"verdict": "PASS"}, "validation_passed": True,
                    "driven_by": [{"name": "wall_thickness_mm", "value": 3.0, "unit": "mm",
                                   "driven_by": {"role": "derived", "source_type": "process",
                                                 "source_id": "FDM+PLA", "bound_by": None,
                                                 "explanation": "floor"}}]}

        srv = make_server("127.0.0.1", 0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        base = f"http://127.0.0.1:{port}"

        def _get(path):
            try:
                with urllib.request.urlopen(base + path, timeout=5) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        def _post(path, obj, raw=None):
            data = raw if raw is not None else json.dumps(obj).encode()
            req = urllib.request.Request(base + path, data=data,
                                         headers={"Content-Type": "application/json"})
            try:
                with urllib.request.urlopen(req, timeout=5) as r:
                    return r.status, json.loads(r.read())
            except urllib.error.HTTPError as e:
                return e.code, json.loads(e.read())

        orig = _service._run_spec
        try:
            _service._run_spec = _ok_env

            # GET /healthz
            code, body = _get("/healthz")
            assert code == 200 and body == {"ok": True}

            # GET /version
            code, body = _get("/version")
            assert code == 200 and "contract_version" in body

            # POST /submit (ok) -> 200, status ok, fingerprint present
            code, body = _post("/submit", {"interfaces": [{"id": "motor_face",
                                                            "standard": "NEMA17"}],
                                            "process": {"method": "FDM", "material": "PLA"},
                                            "requirements": {"load_case": "light"}})
            assert code == 200 and body["status"] == "ok" and body["design_fingerprint"]

            # POST /submit (refusal) -> still 200, status refused
            _service._run_spec = lambda s: {"status": "refused", "reason": "no",
                                            "conflict": None,
                                            "unresolved": [["interface_standard", "NEMA34"]],
                                            "spec": s}
            code, body = _post("/submit", {"interfaces": [{"id": "m", "standard": "NEMA34"}]})
            assert code == 200 and body["status"] == "refused"
            assert body["outcome_code"] == "REFUSED_UNKNOWN_STANDARD"

            # POST /submit with garbage -> 400
            code, body = _post("/submit", None, raw=b"{not json")
            assert code == 400 and "error" in body

            # unknown route -> 404
            code, body = _get("/nope")
            assert code == 404

            # wrong method on /submit (GET) -> 404 (only POST routes it)
            code, body = _get("/submit")
            assert code == 404
        finally:
            _service._run_spec = orig
            srv.shutdown()

        print("api.py self-tests passed (healthz/version/submit ok+refused/bad-json/404 routes).")
        print("  Refusals and errors are HTTP 200 (designed outcomes); only bad transport is 4xx.")
    else:
        serve()
