"""Check OpenAI Responses API usage, first consistent and then contradictory."""

from wisen_usagecheck import inspect_cache, inspect_reasoning, validate_usage

# With the OpenAI SDK, this would be response.usage.model_dump().
usage = {
    "input_tokens": 1200,
    "input_tokens_details": {"cached_tokens": 400, "cache_write_tokens": 300},
    "output_tokens": 300,
    "output_tokens_details": {"reasoning_tokens": 100},
    "total_tokens": 1500,
}

report = validate_usage(usage, provider="openai")
print(report.status, "-", report.summary)

cache = inspect_cache(usage, provider="openai")
print(f"cache reads: {cache.cache_read_tokens} ({cache.cache_read_ratio:.0%} of input)")
print(f"cache writes: {cache.cache_write_tokens}, regular input: {cache.regular_input_tokens}")

reasoning = inspect_reasoning(usage, provider="openai")
print(f"reasoning: {reasoning.reasoning_tokens} of {reasoning.output_tokens} output tokens")

# Adding the cached tokens to the total again is a common mistake.
report = validate_usage({**usage, "total_tokens": 1900}, provider="openai")
for issue in report.issues:
    print(f"{report.status} - {issue.code}: {issue.message}")
