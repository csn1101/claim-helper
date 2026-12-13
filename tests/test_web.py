"""Tests for the local web page's server. Offline: the AI and the picture reader are fakes."""
import base64
import http.client
import json
import re
import threading
from datetime import date
from pathlib import Path

import pytest

from app.bedrock_extract import DailyQuotaError
from app.evaluate import FIELDS
from app.web import MAX_BODY, make_server

ROOT = Path(__file__).resolve().parent.parent
KEY = json.loads((ROOT / "sample_letters" / "answer_key.json").read_text(encoding="utf-8"))
ENTRY = KEY[0]
TEXT = (ROOT / "sample_letters" / ENTRY["file"]).read_text(encoding="utf-8")
PICTURE = base64.b64encode(b"\x89PNG\r\n\x1a\n fake picture").decode()


def fake_ai(_text):
    return {field: ENTRY[field] for field in FIELDS}


class FakeOcr:
    def __init__(self, text=TEXT, quality="good", error=None):
        self.text, self.quality, self.error, self.calls = text, quality, error, 0

    def __call__(self, data):
        self.calls += 1
        if self.error:
            raise self.error
        return {"text": self.text, "quality": self.quality, "mean_confidence": 97.5, "warnings": ["fake warning"]}


@pytest.fixture
def start():
    servers = []

    def _start(ocr=None, ai=fake_ai):
        server = make_server(0, ai, ocr or FakeOcr())
        threading.Thread(target=lambda: server.serve_forever(poll_interval=0.01), daemon=True).start()
        servers.append(server)
        return server.server_port

    yield _start
    for server in servers:
        server.shutdown()
        server.server_close()


def request(port, method, path, body=None, headers=None, host=None):
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    all_headers = {"Host": host or f"127.0.0.1:{port}", **(headers or {})}
    data = None
    if body is not None:
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        all_headers.setdefault("Content-Type", "application/json")
    connection.request(method, path, body=data, headers=all_headers)
    response = connection.getresponse()
    raw = response.read()
    connection.close()
    return response.status, response.headers, raw


def post_json(port, path, body, **kwargs):
    status, headers, raw = request(port, "POST", path, body, **kwargs)
    return status, json.loads(raw)


# ---------- the page ----------


def test_the_page_and_its_files_are_served_with_strict_headers(start):
    port = start()
    status, headers, raw = request(port, "GET", "/")
    assert status == 200 and b"TEST VERSION" in raw
    assert "default-src 'self'" in headers["Content-Security-Policy"]
    assert headers["X-Content-Type-Options"] == "nosniff"
    assert request(port, "GET", "/app.js")[0] == 200
    assert request(port, "GET", "/fx.js")[0] == 200
    assert request(port, "GET", "/style.css")[0] == 200
    assert "blob:" in headers["Content-Security-Policy"]  # for the picture preview


def test_the_page_loads_no_outside_scripts_and_has_no_inline_scripts_or_styles(start):
    port = start()
    page = request(port, "GET", "/")[2].decode("utf-8")
    assert "http://" not in page and "https://" not in page
    assert "<script>" not in page and "<style" not in page  # only <script src="...">
    assert ' style="' not in page and "onclick=" not in page  # the strict policy would block them anyway


def test_the_scripts_and_styles_use_no_outside_files(start):
    port = start()
    for name in ("/app.js", "/fx.js", "/style.css"):
        text = request(port, "GET", name)[2].decode("utf-8")
        assert "https://" not in text, name
        assert "@import" not in text and "url(http" not in text, name
        # the only web address allowed is the SVG namespace name, which is not a file that gets loaded
        assert text.replace("http://www.w3.org/2000/svg", "").count("http://") == 0, name


def test_the_scripts_never_use_innerhtml(start):
    port = start()
    for name in ("/app.js", "/fx.js"):
        text = request(port, "GET", name)[2].decode("utf-8")
        assert "innerHTML" not in text and "insertAdjacentHTML" not in text and "eval(" not in text, name


# ---------- the sample letters ----------


@pytest.mark.parametrize("key", ["rejection", "partial", "conflict", "nodecision"])
def test_the_sample_buttons_load_the_fictional_letters(start, key):
    status, headers, raw = request(start(), "GET", f"/api/sample/{key}")
    answer = json.loads(raw)
    assert status == 200 and answer["ok"] is True
    assert "Synthetic sample for software testing" in answer["text"]


@pytest.mark.parametrize("key", ["nothing", "..", "..%2Fapp%2Fweb.py", "letter_01_pre_existing.txt"])
def test_a_sample_name_is_never_a_file_path(start, key):
    status, headers, raw = request(start(), "GET", f"/api/sample/{key}")
    assert status == 404 and json.loads(raw)["ok"] is False


@pytest.mark.parametrize("path", ["/nothing", "/../app/web.py", "/app/web.py", "/.env", "/index.html?x=1"])
def test_only_the_known_files_are_served(start, path):
    assert request(start(), "GET", path)[0] == 404


def test_other_methods_are_refused(start):
    assert request(start(), "PUT", "/api/analyse", {})[0] == 405


# ---------- who may talk to it ----------


def test_a_wrong_host_is_refused(start):
    port = start()
    assert request(port, "GET", "/", host="evil.example")[0] == 403
    assert request(port, "POST", "/api/analyse", {"text": TEXT}, host="evil.example:80")[0] == 403


def test_a_request_from_another_website_is_refused(start):
    port = start()
    status, answer = post_json(port, "/api/analyse", {"text": TEXT}, headers={"Origin": "http://evil.example"})
    assert status == 403 and answer["ok"] is False
    ok_status, _ = post_json(port, "/api/analyse", {"text": TEXT}, headers={"Origin": f"http://127.0.0.1:{port}"})
    assert ok_status == 200


# ---------- /api/analyse ----------


def test_analysing_pasted_text(start):
    status, answer = post_json(start(), "/api/analyse", {"text": TEXT})
    assert status == 200 and answer["ok"] is True
    assert answer["result"]["decision_summary"] == "The insurer has refused to pay this claim."
    assert "scan" not in answer


def test_analysing_a_picture_reads_it_first_and_returns_the_text_read(start):
    ocr = FakeOcr()
    _, answer = post_json(start(ocr), "/api/analyse", {"image_base64": PICTURE})
    assert ocr.calls == 1
    assert answer["ok"] is True and answer["text_read"] == TEXT
    assert answer["scan"]["quality"] == "good"
    assert answer["result"]["plan_status"] == "ready"


def test_a_poorly_read_picture_never_gives_a_ready_plan(start):
    _, answer = post_json(start(FakeOcr(quality="poor")), "/api/analyse", {"image_base64": PICTURE})
    assert answer["result"]["plan_status"] == "provisional"


@pytest.mark.parametrize(
    "ocr, body, expected",
    [
        (FakeOcr(error=ValueError("Unsupported file type.")), {"image_base64": PICTURE}, "Unsupported file type."),
        (FakeOcr(text="   "), {"image_base64": PICTURE}, "No text was found"),
        (FakeOcr(error=RuntimeError("secret detail")), {"image_base64": PICTURE}, "could not be read right now"),
        (FakeOcr(), {"image_base64": "***not base64***"}, "could not be decoded"),
        (FakeOcr(), {"image_base64": PICTURE, "text": "also text"}, "either the text or a picture"),
    ],
)
def test_picture_problems_are_explained_without_leaking_details(start, ocr, body, expected):
    _, answer = post_json(start(ocr), "/api/analyse", body)
    assert answer["ok"] is False and expected in answer["error"]
    assert "secret detail" not in answer["error"]


def test_a_forged_scan_quality_is_refused(start):
    _, answer = post_json(start(), "/api/analyse", {"text": TEXT, "scan_quality": "good"})
    assert answer["ok"] is False and "Unknown fields" in answer["error"]


def test_confirmed_values_unblock_a_plan(start):
    hard = ROOT / "sample_letters_hard"
    key = json.loads((hard / "answer_key.json").read_text(encoding="utf-8"))
    entry = next(e for e in key if e["file"].startswith("hard_09"))
    text = (hard / entry["file"]).read_text(encoding="utf-8")
    port = start(ai=lambda t: {f: entry[f] for f in FIELDS})
    _, blocked = post_json(port, "/api/analyse", {"text": text})
    assert blocked["result"]["plan_status"] == "blocked"
    _, fixed = post_json(port, "/api/analyse", {"text": text, "confirmed": {"letter_date": "2026-11-12"}})
    assert fixed["result"]["plan_status"] == "ready"


# ---------- malformed requests ----------


def test_malformed_requests_get_clear_errors(start):
    port = start()
    assert request(port, "POST", "/api/analyse", b"{not json")[0] == 400
    assert request(port, "POST", "/api/analyse", b"[1, 2]")[0] == 400
    assert request(port, "POST", "/api/analyse", b"\xff\xfe")[0] == 400
    assert request(port, "POST", "/api/nothing", {})[0] == 404


def test_an_oversized_request_is_refused_before_it_is_read(start):
    port = start()
    connection = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    connection.putrequest("POST", "/api/analyse", skip_host=True)
    connection.putheader("Host", f"127.0.0.1:{port}")
    connection.putheader("Content-Length", str(MAX_BODY + 1))
    connection.endheaders()
    assert connection.getresponse().status == 413
    connection.close()


# ---------- /api/draft ----------


def analysis_from(port):
    return post_json(port, "/api/analyse", {"text": TEXT})[1]["result"]


def test_a_draft_is_made_from_the_analysis(start):
    port = start()
    status, answer = post_json(
        port,
        "/api/draft",
        {
            "analysis": analysis_from(port),
            "insurer_name": "Example Insurance Ltd.",
            "sender": {"name": "A. Person", "address": "1 Test Road", "phone": "000", "email": "a@example.test"},
            "grounds": "My reasons, in my own words.",
        },
    )
    assert answer["ok"] is True
    draft = answer["draft"]
    assert ENTRY["claim_number"] in draft["text"] and "My reasons, in my own words." in draft["text"]
    assert "Example Insurance Ltd." in draft["text"] and draft["warnings"] == []


def test_a_draft_without_details_has_placeholders_and_warnings(start):
    port = start()
    _, answer = post_json(port, "/api/draft", {"analysis": analysis_from(port)})
    assert "[your name]" in answer["draft"]["text"]
    assert any("no reasons" in w for w in answer["draft"]["warnings"])


@pytest.mark.parametrize("body", [{}, {"analysis": "text"}, {"analysis": {"plan_status": "ready"}}, {"analysis": {}}])
def test_a_missing_or_damaged_analysis_is_refused_politely(start, body):
    _, answer = post_json(start(), "/api/draft", body)
    assert answer["ok"] is False and answer["error"]


def test_a_blocked_analysis_cannot_be_drafted(start):
    port = start()
    result = analysis_from(port)
    result["plan_status"] = "blocked"
    _, answer = post_json(port, "/api/draft", {"analysis": result})
    assert answer["ok"] is False and "Confirm" in answer["error"]


def test_overlong_inputs_are_cut_down(start):
    port = start()
    _, answer = post_json(port, "/api/draft", {"analysis": analysis_from(port), "grounds": "x" * 20_000})
    assert answer["ok"] is True
    longest_run = max(len(run) for run in re.findall(r"x+", answer["draft"]["text"]))
    assert longest_run == 5000  # the reasons were cut to 5000 characters


def test_when_the_ai_limit_is_reached_the_page_still_works_with_the_simple_reader(start):
    def over_the_limit(_text):
        raise DailyQuotaError("limit")

    _, answer = post_json(start(ai=over_the_limit), "/api/analyse", {"text": TEXT})
    assert answer["ok"] is True
    assert answer["result"]["ai_available"] is False
    assert answer["result"]["plan_status"] == "blocked"
    assert "daily limit" in answer["result"]["notes"][0]


def test_the_token_usage_is_reported_to_the_page(start):
    _, answer = post_json(start(), "/api/analyse", {"text": TEXT})
    assert set(answer["usage"]) == {"calls", "cached", "input_tokens", "output_tokens"}