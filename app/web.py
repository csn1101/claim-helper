"""A small web page for trying the analysis on your own computer.

    python -m app.web                 then open http://127.0.0.1:8000
    python -m app.web --port 8080     use another port
    python -m app.web --cache         reuse earlier AI replies (fictional letters only)

TEST VERSION. It listens on 127.0.0.1 only, so nothing outside this computer can reach it, and it uses your
own AWS login (AWS_PROFILE) for Bedrock and Textract. Use the fictional sample letters only.

Safety measures, even for a local page: the Host and Origin headers must be this computer (this blocks other
websites from talking to it), request sizes are limited, the page loads no outside scripts (strict
Content-Security-Policy), and nothing from a letter is written to the log.

A hosted version would need real sign-in, a proper API, and a server-side check of the analysis that the draft
is made from. Here the page sends the analysis back to /api/draft, which is fine on your own computer.
"""
import base64
import binascii
import json
import logging
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from app.bedrock_extract import usage_summary
from app.draft import draft_grievance_letter
from app.handler import handle_event
from app.ocr import extract_text

ROOT = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT / "web"
MAX_BODY = 8_000_000  # a 4 MB picture becomes about 5.4 MB as base64

log = logging.getLogger("claim_helper.web")

PAGES = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/fx.js": ("fx.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; img-src 'self' data: blob:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cache-Control": "no-store",
}


# The fictional letters that the sample buttons can load. The page names one of these keys, never a file path.
SAMPLES = {
    "rejection": ("sample_letters", "letter_01_pre_existing.txt"),
    "partial": ("sample_letters", "letter_06_non_payable_items.txt"),
    "conflict": ("sample_letters_hard", "hard_09_date_of_issue_label.txt"),
    "nodecision": ("sample_letters_hard", "hard_08_query_letter_no_decision.txt"),
}


def _short_text(value, limit: int) -> str:
    return value.strip()[:limit] if isinstance(value, str) else ""


def make_server(port, ai_extractor, ocr=extract_text, host="127.0.0.1", web_dir=WEB_DIR):
    """Build the server. ai_extractor and ocr are passed in so that tests can replace them."""

    class Handler(BaseHTTPRequestHandler):
        server_version = "ClaimHelper"
        sys_version = ""

        # ---------- helpers ----------

        def log_message(self, fmt, *args):  # one line per request: method, path, status. Never the body.
            log.info(fmt % args)

        def _send(self, status, body: bytes, content_type: str):
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            for name, value in SECURITY_HEADERS.items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status, payload):
            self._send(status, json.dumps(payload).encode("utf-8"), "application/json; charset=utf-8")

        def _local_only(self) -> bool:
            """Refuse requests that were not aimed at this computer by this computer's own page."""
            port_now = self.server.server_port
            hosts = {f"127.0.0.1:{port_now}", f"localhost:{port_now}"}
            if self.headers.get("Host") not in hosts:
                self._json(403, {"ok": False, "error": "Forbidden host."})
                return False
            origin = self.headers.get("Origin")
            if origin is not None and origin not in {f"http://{h}" for h in hosts}:
                self._json(403, {"ok": False, "error": "Forbidden origin."})
                return False
            return True

        def _read_json(self):
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                self._json(411, {"ok": False, "error": "Content-Length is required."})
                return None
            if length < 0 or length > MAX_BODY:
                self._json(413, {"ok": False, "error": "The request is too large."})
                return None
            try:
                body = json.loads(self.rfile.read(length).decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError):
                self._json(400, {"ok": False, "error": "The request is not valid JSON."})
                return None
            if not isinstance(body, dict):
                self._json(400, {"ok": False, "error": "The request must be a JSON object."})
                return None
            return body

        # ---------- routes ----------

        def do_GET(self):
            if not self._local_only():
                return
            if self.path.startswith("/api/sample/"):
                self._json(*self._sample(self.path.rsplit("/", 1)[1]))
                return
            page = PAGES.get(self.path)
            if page is None:
                self._json(404, {"ok": False, "error": "Not found."})
                return
            name, content_type = page
            self._send(200, (Path(web_dir) / name).read_bytes(), content_type)

        def do_POST(self):
            if not self._local_only():
                return
            if self.path not in ("/api/analyse", "/api/draft"):
                self._json(404, {"ok": False, "error": "Not found."})
                return
            body = self._read_json()
            if body is None:
                return
            if self.path == "/api/analyse":
                self._json(200, self._analyse(body))
            else:
                self._json(200, self._draft(body))

        def _sample(self, key: str):
            if key not in SAMPLES:
                return 404, {"ok": False, "error": "There is no such sample."}
            folder, name = SAMPLES[key]
            path = ROOT / folder / name
            if not path.exists():
                return 404, {"ok": False, "error": "The sample letters are not in this folder."}
            return 200, {"ok": True, "text": path.read_text(encoding="utf-8")}

        def do_PUT(self):
            self._json(405, {"ok": False, "error": "Method not allowed."})

        do_DELETE = do_PATCH = do_PUT

        def _analyse(self, event: dict) -> dict:
            picture = event.pop("image_base64", None)
            scan = None
            if picture is not None:
                if str(event.get("text", "")).strip():
                    return {"ok": False, "error": "Send either the text or a picture, not both."}
                try:
                    data = base64.b64decode(picture, validate=True)
                except (binascii.Error, ValueError, TypeError):
                    return {"ok": False, "error": "The picture could not be decoded."}
                try:
                    scan = ocr(data)
                except ValueError as problem:  # the file is the problem: say what to do
                    return {"ok": False, "error": str(problem)}
                except Exception as problem:  # anything else: say nothing about the picture
                    log.error("Reading a picture failed (%s)", type(problem).__name__)
                    return {"ok": False, "error": "The picture could not be read right now. Please try again."}
                if not scan["text"].strip():
                    return {"ok": False, "error": "No text was found in the picture. Is it in focus, and is it the letter?"}
                event["text"] = scan["text"]

            response = handle_event(
                event, ai_extractor, scan_quality=scan["quality"] if scan else None, fallback_without_ai=True
            )
            response["usage"] = usage_summary()  # tokens used since this server started
            if scan and response["ok"]:
                response["scan"] = {
                    "quality": scan["quality"],
                    "mean_confidence": scan["mean_confidence"],
                    "warnings": scan["warnings"],
                }
                response["text_read"] = scan["text"]  # shown to the person, so they can check what was read
            return response

        def _draft(self, body: dict) -> dict:
            analysis = body.get("analysis")
            if not isinstance(analysis, dict):
                return {"ok": False, "error": "The analysis is missing. Analyse the letter first."}
            sender = body.get("sender") if isinstance(body.get("sender"), dict) else {}
            sender = {key: _short_text(sender.get(key), 300) for key in ("name", "address", "phone", "email")}
            try:
                draft = draft_grievance_letter(
                    analysis,
                    sender={key: value for key, value in sender.items() if value},
                    grounds=_short_text(body.get("grounds"), 5000),
                    insurer_name=_short_text(body.get("insurer_name"), 200) or None,
                )
            except ValueError as problem:
                return {"ok": False, "error": str(problem)}
            except (KeyError, TypeError, AttributeError):
                return {"ok": False, "error": "The analysis is damaged. Analyse the letter again."}
            return {"ok": True, "draft": draft}

    return ThreadingHTTPServer((host, port), Handler)


def main(args: list | None = None) -> None:
    args = sys.argv[1:] if args is None else args
    port = int(args[args.index("--port") + 1]) if "--port" in args else 8000
    from app.bedrock_extract import make_ai_extractor  # imported here: needs boto3

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    ai = make_ai_extractor(cache_dir=".ai_cache" if "--cache" in args else None)
    server = make_server(port, ai)
    print(f"Open http://127.0.0.1:{port}  (Ctrl+C to stop). TEST VERSION: fictional letters only.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()