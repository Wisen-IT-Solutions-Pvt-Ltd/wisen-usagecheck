"""Totals over many usage records."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import replace
from typing import Any, Literal

from .normalize import SUPPORTED, analyze
from .reports import AggregateReport, UsageIssue, status_from


def _add(total: int | None, value: int | None) -> int | None:
    return total if value is None else (total or 0) + value


def _record_problem(record: object) -> str | None:
    if not isinstance(record, Mapping):
        return f"The record must be a dictionary, not {type(record).__name__}."
    if not isinstance(record.get("provider"), str):
        return f"The record needs a provider: {SUPPORTED}."
    usage = record.get("usage")
    if usage is not None and not isinstance(usage, Mapping):
        return f"The record's usage must be a dictionary, not {type(usage).__name__}."
    return None


def aggregate_usage(records: Iterable[Mapping[str, Any]]) -> AggregateReport:
    """Normalize and add up usage records, one per distinct API call.

    Each record has ``"provider"`` and ``"usage"``, and optionally the response ``"id"``. A
    repeated id gives a warning, but every record is still counted. Records that break a rule
    or cannot be interpreted add nothing to the totals.
    """
    if isinstance(records, (Mapping, str, bytes)) or not isinstance(records, Iterable):
        raise TypeError(
            f"records must be an iterable of dictionaries, not {type(records).__name__}"
        )
    request_count = valid = invalid = incomplete = 0
    input_tokens: int | None = None
    output_tokens: int | None = None
    total_tokens: int | None = None
    issues: list[UsageIssue] = []
    first_seen: dict[tuple[str, str], int] = {}

    for index, record in enumerate(records):
        request_count += 1
        path = f"records[{index}]"
        problem = _record_problem(record)
        if problem:
            invalid += 1
            issues.append(UsageIssue("INVALID_RECORD", "error", problem, path))
            continue

        provider, record_id = record["provider"], record.get("id")
        if isinstance(record_id, str) and record_id:
            first = first_seen.setdefault((provider, record_id), index)
            if first != index:
                issues.append(
                    UsageIssue(
                        "POSSIBLE_DUPLICATE_RECORD",
                        "warning",
                        f"{path} has the same provider and id as records[{first}].",
                        f"{path}.id",
                        recommendation="Remove one if both describe the same API call.",
                    )
                )

        found, usage = analyze(record.get("usage"), provider)
        for issue in found:
            if issue.severity != "info":
                where = issue.field_path
                if where not in ("provider", "usage"):
                    where = f"usage.{where}"
                issues.append(replace(issue, field_path=f"{path}.{where}"))
        status = status_from(found)
        if status in ("INVALID", "UNSUPPORTED"):
            invalid += 1
            continue
        if status == "VALID":
            valid += 1
        else:
            incomplete += 1
        input_tokens = _add(input_tokens, usage.input_tokens)
        output_tokens = _add(output_tokens, usage.output_tokens)
        total_tokens = _add(total_tokens, usage.total_tokens)

    completeness: Literal["complete", "partial", "empty"] = "complete"
    if not request_count:
        completeness = "empty"
        input_tokens = output_tokens = total_tokens = 0
    elif valid < request_count:
        completeness = "partial"
        issues.append(
            UsageIssue(
                "PARTIAL_AGGREGATE",
                "warning",
                f"Only {valid} of {request_count} records were fully verified, so the totals "
                "may not cover all usage.",
                "records",
                recommendation="Fix or exclude the records named in the other issues.",
            )
        )
    return AggregateReport(
        request_count=request_count,
        valid_record_count=valid,
        invalid_record_count=invalid,
        incomplete_record_count=incomplete,
        total_input_tokens=input_tokens,
        total_output_tokens=output_tokens,
        total_tokens=total_tokens,
        issues=tuple(issues),
        completeness=completeness,
    )
