"""Check Anthropic Messages API usage and get its total input."""

from wisen_usagecheck import normalize_usage, validate_final_usage, validate_usage

# With the Anthropic SDK, this would be message.usage.model_dump().
usage = {
    "input_tokens": 100,
    "cache_creation_input_tokens": 200,
    "cache_read_input_tokens": 800,
    "cache_creation": {"ephemeral_5m_input_tokens": 150, "ephemeral_1h_input_tokens": 50},
    "output_tokens": 150,
}

report = validate_usage(usage, provider="anthropic")
print(report.status, "-", report.summary)

result = normalize_usage(usage, provider="anthropic")
print(f"input_tokens field: {usage['input_tokens']}, total input: {result.input_tokens}")
print(f"total: {result.total_tokens} ({result.total_tokens_source})")

# A stream that stopped before its last event has no complete usage.
report = validate_final_usage({"input_tokens": 100, "output_tokens": None}, provider="anthropic")
print(report.status)
for issue in report.issues:
    print(f"  {issue.code}: {issue.message}")
