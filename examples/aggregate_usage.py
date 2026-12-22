"""Add up usage from both providers, including a record with missing counts."""

from wisen_usagecheck import aggregate_usage

records = [
    {
        "provider": "openai",
        "id": "resp_example",
        "usage": {"input_tokens": 1200, "output_tokens": 300, "total_tokens": 1500},
    },
    {
        "provider": "anthropic",
        "id": "msg_example",
        "usage": {
            "input_tokens": 100,
            "cache_creation_input_tokens": 200,
            "cache_read_input_tokens": 800,
            "output_tokens": 150,
        },
    },
]

summary = aggregate_usage(records)
print(f"{summary.request_count} requests, {summary.total_tokens} tokens, {summary.completeness}")

# The failed request has no usage. It is reported, not counted as zero.
summary = aggregate_usage([*records, {"provider": "openai", "usage": None}])
print(f"{summary.request_count} requests, {summary.total_tokens} tokens, {summary.completeness}")
for issue in summary.issues:
    print(f"  {issue.code} at {issue.field_path}")
