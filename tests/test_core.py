import json

import pytest

from wisen_usagecheck import (
    inspect_cache,
    inspect_reasoning,
    normalize_usage,
    validate_final_usage,
    validate_usage,
)
from wisen_usagecheck.__main__ import main

VALID = {"input_tokens": 1000, "output_tokens": 250, "total_tokens": 1250}


def codes(report):
    return [issue.code for issue in report.issues]


@pytest.mark.parametrize(
    "usage, status",
    [
        (VALID, "VALID"),
        ({"input_tokens": 1}, "INCOMPLETE"),
        ({"input_tokens": 1, "output_tokens": -1}, "INVALID"),  # over INCOMPLETE
        ({"cache_creation": {}, "input_tokens": -1}, "UNSUPPORTED"),  # over INVALID
    ],
)
def test_status_precedence(usage, status):
    report = validate_usage(usage, "openai")
    assert report.status == status
    assert report.valid == (status == "VALID")
    assert report.has_errors == (status in ("INVALID", "UNSUPPORTED"))
    assert report.summary


def test_incomplete_outranks_warning():
    report = validate_usage({"input_tokens": 1}, "anthropic")
    assert report.status == "INCOMPLETE" and report.has_warnings
    assert "MISSING_CACHE_BREAKDOWN" in codes(report)


@pytest.mark.parametrize("function", [validate_usage, inspect_cache, inspect_reasoning])
def test_unsupported_provider(function):
    report = function(VALID, "OpenAI")
    assert report.status == "UNSUPPORTED"
    assert codes(report) == ["UNSUPPORTED_PROVIDER"]
    assert normalize_usage(VALID, "gemini").completeness == "unavailable"


@pytest.mark.parametrize("provider", ["openai", "anthropic"])
@pytest.mark.parametrize("usage, state", [(None, "null"), ({}, "empty")])
def test_missing_usage(provider, usage, state):
    report = validate_usage(usage, provider)
    assert (report.status, codes(report)) == ("INCOMPLETE", ["MISSING_USAGE"])
    assert report.issues[0].actual == state
    assert report.normalized_usage.total_tokens is None


def test_chat_completions_usage_is_unsupported():
    usage = {"prompt_tokens": 1, "completion_tokens": 2, "total_tokens": 3}
    report = validate_usage(usage, "openai")
    assert report.status == "UNSUPPORTED"
    assert "Chat Completions" in report.issues[0].recommendation


@pytest.mark.parametrize("usage", [[], "text", 3, object()])
def test_wrong_usage_argument(usage):
    with pytest.raises(TypeError, match="model_dump"):
        validate_usage(usage, "openai")


def test_wrong_provider_argument():
    with pytest.raises(TypeError, match="provider must be a string"):
        validate_usage(VALID, None)


def test_final_usage():
    assert validate_final_usage(VALID, "openai") == validate_usage(VALID, "openai")
    for partial in (None, {"output_tokens": 15}):
        report = validate_final_usage(partial, "anthropic")
        assert report.status == "INCOMPLETE"
        assert codes(report)[-1] == "INCOMPLETE_USAGE_RECORD"
        assert report.normalized_usage.input_tokens is None


@pytest.mark.parametrize(
    "usage, code, word",
    [
        (VALID, 0, "VALID"),
        ({**VALID, "total_tokens": 1}, 1, "TOKEN_TOTAL_MISMATCH"),
        ({"input_tokens": 1}, 3, "INCOMPLETE"),
        ({"model": "secret-value"}, 1, "UNSUPPORTED"),
    ],
)
def test_cli(usage, code, word, tmp_path, capsys):
    path = tmp_path / "usage.json"
    path.write_text(json.dumps(usage), encoding="utf-8")
    args = ["validate", "--provider", "openai", "--file", str(path)]
    assert main(args) == code
    text = capsys.readouterr().out
    assert word in text and "secret-value" not in text
    assert main([*args, "--json"]) == code
    assert json.loads(capsys.readouterr().out)["provider"] == "openai"


@pytest.mark.parametrize("content", [b"{secret", b"\xff\xfe\x00", b"[1]", None])
def test_cli_unreadable_file(content, tmp_path, capsys):
    path = tmp_path / "usage.json"
    if content is not None:
        path.write_bytes(content)
    assert main(["validate", "--provider", "openai", "--file", str(path)]) == 2
    error = capsys.readouterr().err
    assert error.startswith("wisen-usagecheck: ") and "secret" not in error
