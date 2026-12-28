"""Loopback-only Chromium test of the exact source parity corpus; no external traffic."""
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from threading import Thread
from functools import partial
from playwright.sync_api import sync_playwright
import json, sys

directory = Path(sys.argv[1]).resolve()
executable = str(Path(sys.argv[2]).resolve())
class Quiet(SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass
server = ThreadingHTTPServer(("127.0.0.1", 0), partial(Quiet, directory=str(directory)))
Thread(target=server.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{server.server_port}"
try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=executable, headless=True)
        page = browser.new_page()
        errors = []
        blocked = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        def route(r):
            if r.request.url.startswith(base+"/"):
                r.continue_()
            else:
                blocked.append(r.request.url)
                r.abort()
        page.route("**/*",route)
        page.goto(base+"/browser.html")
        page.wait_for_function("window.QA !== undefined", timeout=120000)
        result = page.evaluate("window.QA")
        result["browserVersion"] = browser.version
        result["pageErrors"] = errors
        result["externalBlocked"] = len(blocked)
        print(json.dumps(result, indent=2))
        assert not result.get("error"), result
        assert not errors and not blocked
        browser.close()
finally:
    server.shutdown()
