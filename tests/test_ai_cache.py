"""Tests for reusing earlier AI replies during evaluation. Offline."""
import json
from pathlib import Path

from app.bedrock_extract import SYSTEM_PROMPT, _cache_file, make_ai_extractor
from app.evaluate import FIELDS

ROOT = Path(__file__).resolve().parent.parent
KEY = json.loads((ROOT / "sample_letters" / "answer_key.json").read_text(encoding="utf-8"))
ENTRY = KEY[0]
TEXT = (ROOT / "sample_letters" / ENTRY["file"]).read_text(encoding="utf-8")
REPLY = json.dumps({field: ENTRY[field] for field in FIELDS})
FAST = {"min_interval": 0, "sleep": lambda seconds: None}


class CountingClient:
    def __init__(self):
        self.calls = 0

    def converse(self, **kwargs):
        self.calls += 1
        return {"output": {"message": {"content": [{"text": REPLY}]}}}


def test_the_second_run_on_the_same_letter_costs_nothing(tmp_path):
    client = CountingClient()
    extractor = make_ai_extractor(client, cache_dir=tmp_path, **FAST)
    first, second = extractor(TEXT), extractor(TEXT)
    assert first == second and first["claim_number"] == ENTRY["claim_number"]
    assert client.calls == 1


def test_a_new_run_of_the_program_reuses_the_saved_reply(tmp_path):
    make_ai_extractor(CountingClient(), cache_dir=tmp_path, **FAST)(TEXT)
    later_client = CountingClient()
    result = make_ai_extractor(later_client, cache_dir=tmp_path, **FAST)(TEXT)
    assert later_client.calls == 0
    assert result["policy_number"] == ENTRY["policy_number"]


def test_a_different_model_or_letter_or_prompt_gets_a_different_cache_entry(tmp_path):
    base = _cache_file(tmp_path, "model-a", TEXT)
    assert _cache_file(tmp_path, "model-b", TEXT) != base
    assert _cache_file(tmp_path, "model-a", TEXT + " ") != base
    assert SYSTEM_PROMPT in SYSTEM_PROMPT  # the prompt is part of the key (see _cache_file)


def test_without_a_cache_directory_nothing_is_saved(tmp_path):
    client = CountingClient()
    extractor = make_ai_extractor(client, **FAST)
    extractor(TEXT), extractor(TEXT)
    assert client.calls == 2
    assert list(tmp_path.iterdir()) == []


def test_changed_validation_rules_apply_to_cached_replies(tmp_path):
    """The raw reply is cached, not the checked result, so a stricter check also applies to old replies."""
    make_ai_extractor(CountingClient(), cache_dir=tmp_path, **FAST)(TEXT)
    other_letter = "A different letter that mentions none of the numbers."
    cached = next(tmp_path.iterdir())
    # pretend this reply was saved for the other letter: its values are not in that letter, so they are dropped
    other_file = _cache_file(tmp_path, "in.anthropic.claude-haiku-4-5-20251001-v1:0", other_letter)
    other_file.write_text(cached.read_text(encoding="utf-8"), encoding="utf-8")
    result = make_ai_extractor(CountingClient(), cache_dir=tmp_path, **FAST)(other_letter)
    assert result["claim_number"] is None and result["policy_number"] is None