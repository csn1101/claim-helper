"""Tests for reading scans. Offline: Textract is replaced by a fake that returns prepared blocks."""
import json
from pathlib import Path

import pytest

from app.ocr import (
    FILE_PROBLEMS,
    MAX_BYTES,
    assess,
    detect_kind,
    extract_text,
    lines_from_blocks,
)
from app.scan_eval import evaluate_scans, normalise, similarity

ROOT = Path(__file__).resolve().parent.parent
PNG = b"\x89PNG\r\n\x1a\n" + b"fake image body"
JPEG = b"\xff\xd8\xff\xe0" + b"fake image body"


def line(text, confidence=99.0, page=1):
    return {"BlockType": "LINE", "Text": text, "Confidence": confidence, "Page": page}


class FakeTextract:
    def __init__(self, blocks=None, error=None):
        self.blocks, self.error, self.calls = blocks or [], error, []

    def detect_document_text(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return {"Blocks": self.blocks}


class TextractError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.response = {"Error": {"Code": code, "Message": "x"}}


# ---------- the file ----------


@pytest.mark.parametrize(
    "data, kind",
    [(JPEG, "jpeg"), (PNG, "png"), (b"%PDF-1.7 ...", "pdf"), (b"II*\x00....", "tiff"), (b"MM\x00*....", "tiff")],
)
def test_file_type_comes_from_the_first_bytes(data, kind):
    assert detect_kind(data) == kind


@pytest.mark.parametrize("data", [b"hello world", b"<html>", b"PK\x03\x04 zip", b"GIF89a"])
def test_other_file_types_are_refused(data):
    with pytest.raises(ValueError, match="Unsupported file type"):
        extract_text(data, client=FakeTextract())


def test_empty_and_oversized_files_are_refused_before_any_call():
    client = FakeTextract()
    with pytest.raises(ValueError, match="empty"):
        extract_text(b"", client=client)
    with pytest.raises(ValueError, match="too large"):
        extract_text(JPEG + b"x" * MAX_BYTES, client=client)
    assert client.calls == []


# ---------- the text ----------


def test_lines_are_joined_in_textracts_order_and_words_are_ignored():
    blocks = [
        {"BlockType": "PAGE"},
        line("First line"),
        {"BlockType": "WORD", "Text": "First", "Confidence": 99},
        line("Second line"),
        line("   "),  # blank lines are dropped
    ]
    result = extract_text(PNG, client=FakeTextract(blocks))
    assert result["text"] == "First line\nSecond line"
    assert result["line_count"] == 2


def test_pages_stay_in_page_order():
    blocks = [line("page two", page=2), line("page one", page=1)]
    assert [b["Text"] for b in lines_from_blocks(blocks)] == ["page one", "page two"]


def test_the_request_sends_the_file_bytes():
    client = FakeTextract([line("x")])
    extract_text(JPEG, client=client)
    assert client.calls == [{"Document": {"Bytes": JPEG}}]


# ---------- quality ----------


def test_quality_verdicts():
    assert assess([line("a", 98)] * 10)["quality"] == "good"
    assert assess([line("a", 88)] * 10)["quality"] == "fair"
    assert assess([line("a", 60)] * 10)["quality"] == "poor"
    assert assess([line("a", 99)] * 6 + [line("b", 50)] * 4)["quality"] == "poor"  # 40% weak lines
    assert assess([])["quality"] == "poor"


def test_a_poor_scan_carries_a_warning():
    result = extract_text(PNG, client=FakeTextract([line("blurry", 55)]))
    assert result["quality"] == "poor"
    assert any("hard to read" in w for w in result["warnings"])


def test_a_page_with_no_text_says_so():
    result = extract_text(PNG, client=FakeTextract([{"BlockType": "PAGE"}]))
    assert result["text"] == "" and result["quality"] == "poor"
    assert any("No text was found" in w for w in result["warnings"])


# ---------- errors ----------


@pytest.mark.parametrize("code", sorted(FILE_PROBLEMS))
def test_problems_with_the_file_become_messages_for_the_person(code):
    with pytest.raises(ValueError) as problem:
        extract_text(PNG, client=FakeTextract(error=TextractError(code)))
    assert str(problem.value) == FILE_PROBLEMS[code]


def test_other_aws_errors_are_not_hidden():
    with pytest.raises(TextractError):
        extract_text(PNG, client=FakeTextract(error=TextractError("AccessDeniedException")))


def test_the_text_is_never_logged(caplog):
    import logging

    with caplog.at_level(logging.INFO):
        extract_text(PNG, client=FakeTextract([line("MSH/CL/2026/004871 secret", 99)]))
    assert "MSH/CL" not in caplog.text and "secret" not in caplog.text
    assert "quality" in caplog.text


# ---------- measuring scans ----------


def test_similarity_ignores_spacing_but_notices_reading_mistakes():
    assert normalise("a   b\n c") == "a b c"
    assert similarity("Claim No. 123", "Claim   No.\n123") == 1.0
    assert similarity("Claim No. 123", "C1aim N0. 123") < 1.0


def make_scans_dir(tmp_path, entries):
    index = {}
    for name, (letter, kind) in entries.items():
        (tmp_path / name).write_bytes(PNG)
        index[name] = {"letter": letter, "quality": kind}
    (tmp_path / "index.json").write_text(json.dumps(index), encoding="utf-8")
    return tmp_path


def test_a_perfect_reader_scores_like_the_text_letters(tmp_path):
    letter = "sample_letters/letter_01_pre_existing.txt"
    original = (ROOT / letter).read_text(encoding="utf-8")
    scans = make_scans_dir(tmp_path, {"scan_a.png": (letter, "clean")})

    def perfect_ocr(_data):
        return {"text": original, "quality": "good", "mean_confidence": 99.0}

    rows = evaluate_scans(scans, perfect_ocr)
    assert rows[0]["similarity"] == 1.0
    assert rows[0]["rules_correct"] == 8


def test_reading_mistakes_lower_the_scores_and_a_wrong_but_unflagged_ai_answer_is_counted(tmp_path):
    letter = "sample_letters/letter_01_pre_existing.txt"
    key = json.loads((ROOT / "sample_letters" / "answer_key.json").read_text(encoding="utf-8"))
    entry = next(e for e in key if e["file"] == "letter_01_pre_existing.txt")
    original = (ROOT / letter).read_text(encoding="utf-8")
    scans = make_scans_dir(tmp_path, {"scan_a.png": (letter, "phone")})

    def noisy_ocr(_data):  # the label is misread, so the rules lose the claim number
        return {"text": original.replace("Claim Reference No.", "C1aim Reference N0."), "quality": "fair", "mean_confidence": 88.0}

    # an AI that is wrong about the decision, in agreement with the (equally wrong) rules: not flagged
    def wrong_ai(_text):
        return {**{f: entry[f] for f in entry if f in ("claim_number", "policy_number", "letter_date", "claim_amount_inr", "admission_date", "discharge_date", "clause_cited")}, "decision": "partially_settled"}

    rows = evaluate_scans(scans, noisy_ocr, wrong_ai)
    assert rows[0]["similarity"] < 1.0
    assert "decision" in rows[0]["ai_wrong_fields"]
    assert "decision" in rows[0]["flagged"]  # rules say rejected, AI says partially_settled: a conflict
    assert rows[0]["wrong_but_not_flagged"] == []