"""Typed access to a usage mapping, collecting issues along the way."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any, Literal

from .reports import Completeness, NormalizedUsage, UsageIssue, status_from


def field_name(key: object) -> str:
    """Return a printable, bounded name for a mapping key."""
    if not isinstance(key, str):
        return f"<{type(key).__name__} key>"
    return key if len(key) <= 60 else key[:57] + "..."


class UsageReader:
    """Reads one usage mapping without changing it."""

    def __init__(self, provider: str, usage: Mapping[Any, Any]) -> None:
        self.provider = provider
        self.usage = usage
        self.issues: list[UsageIssue] = []
        self.fields: dict[str, int | None] = {}
        self.unknown: list[str] = []

    def error(
        self,
        code: str,
        message: str,
        path: str,
        expected: int | str,
        actual: int | str,
        recommendation: str,
    ) -> None:
        self.issues.append(
            UsageIssue(code, "error", message, path, expected, actual, recommendation)
        )

    def warn(self, code: str, message: str, path: str, recommendation: str) -> None:
        self.issues.append(
            UsageIssue(code, "warning", message, path, recommendation=recommendation)
        )

    def count(
        self,
        source: Mapping[Any, Any] | None,
        key: str,
        prefix: str = "",
        required: bool = False,
    ) -> int | None:
        """Return a valid token count, or ``None`` when absent, null or invalid."""
        if source is None:
            return None
        path = prefix + key
        value = source.get(key)
        if value is None:
            state = "absent"
            if key in source:
                state = "null"
                self.fields[path] = None
            if required:
                self.issues.append(
                    UsageIssue(
                        "MISSING_REQUIRED_FIELD",
                        "warning",
                        f"{path} is {state}.",
                        path,
                        "nonnegative integer",
                        state,
                        "Treat the value as unknown, not as zero.",
                    )
                )
            return None
        # bool is a subclass of int, so it needs its own check.
        if isinstance(value, bool) or not isinstance(value, int):
            kind = type(value).__name__
            self.error(
                "INVALID_TOKEN_TYPE",
                f"{path} must be an integer, not {kind}.",
                path,
                "nonnegative integer",
                kind,
                "Pass the count exactly as the API returned it.",
            )
            return None
        if value < 0:
            self.error(
                "NEGATIVE_TOKEN_COUNT",
                f"{path} is negative.",
                path,
                "nonnegative integer",
                value,
                "Check any code that changes usage before this point.",
            )
            return None
        self.fields[path] = value
        return value

    def detail(
        self, source: Mapping[Any, Any] | None, key: str, prefix: str = ""
    ) -> Mapping[Any, Any] | None:
        """Return a nested detail object, or ``None`` when absent, null or invalid."""
        value = source.get(key) if source is not None else None
        if value is None or isinstance(value, Mapping):
            return value
        path = prefix + key
        kind = type(value).__name__
        self.error(
            "INVALID_DETAIL_OBJECT",
            f"{path} must be an object, not {kind}.",
            path,
            "object",
            kind,
            "Pass the nested object as a dictionary.",
        )
        return None

    def note_unknown(
        self, source: Mapping[Any, Any] | None, known: set[str], prefix: str = ""
    ) -> bool:
        """Record unrecognized fields by name and return whether there were any."""
        names = sorted(prefix + field_name(key) for key in source or () if key not in known)
        for name in names:
            self.issues.append(
                UsageIssue(
                    "UNKNOWN_USAGE_FIELD",
                    "info",
                    f"{name} is not recognized and was not checked.",
                    name,
                )
            )
        self.unknown += names
        return bool(names)

    def cache_writes(
        self,
        source: Mapping[Any, Any] | None,
        parent_key: str,
        detail_key: str,
        parts: tuple[str, str],
        prefix: str = "",
    ) -> int | None:
        """Return total cache writes, checking them against the breakdown by lifetime.

        Both providers document that the breakdown sums to the parent, so the sum can stand in
        for a missing parent. ``None`` is returned when the two contradict each other.
        """
        parent = self.count(source, parent_key, prefix)
        detail = self.detail(source, detail_key, prefix)
        if source is None or detail is None:
            return parent
        path = prefix + detail_key
        counts = [self.count(detail, key, path + ".") for key in parts]
        has_unknown = self.note_unknown(detail, set(parts), path + ".")
        known_sum = sum(count for count in counts if count is not None)
        # An unrecognized lifetime could account for a shortfall, but never for an excess.
        complete = None not in counts and not has_unknown
        if parent is None:
            invalid = source.get(parent_key) is not None
            return known_sum if complete and not invalid else None
        if known_sum > parent or (complete and known_sum != parent):
            self.error(
                "CACHE_BREAKDOWN_MISMATCH",
                f"The counts in {path} do not add up to {prefix}{parent_key}.",
                path,
                parent,
                known_sum,
                "Check that both come from the same response. Never add them together.",
            )
            return None
        return parent

    def reasoning(self, key: str, output: int | None) -> int | None:
        """Return the reasoning count, checking it against the output that contains it."""
        prefix = "output_tokens_details."
        detail = self.detail(self.usage, "output_tokens_details")
        count = self.count(detail, key, prefix)
        self.note_unknown(detail, {key}, prefix)
        if count is not None and output is not None and count > output:
            self.error(
                "REASONING_TOKENS_EXCEED_OUTPUT",
                f"{prefix}{key} is greater than output_tokens, which contains it.",
                prefix + key,
                f"at most {output}",
                count,
                "Check that both counts come from the same response.",
            )
        return count

    def result(
        self,
        *,
        total_source: Literal["reported", "calculated"],
        input_tokens: int | None,
        output_tokens: int | None,
        total_tokens: int | None,
        regular: int | None,
        cache_read: int | None,
        cache_write: int | None,
        reasoning: int | None,
    ) -> tuple[tuple[UsageIssue, ...], NormalizedUsage]:
        """Bundle the issues with the normalized counts."""
        issues = tuple(self.issues)
        status = status_from(issues)
        completeness: Completeness = "partial"
        if status == "VALID":
            completeness = "complete"
        elif status == "INVALID":
            completeness = "invalid"
        elif all(value is None for value in self.fields.values()):
            completeness = "unavailable"
        return issues, NormalizedUsage(
            provider=self.provider,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            total_tokens=total_tokens,
            regular_input_tokens=regular,
            cache_read_tokens=cache_read,
            cache_write_tokens=cache_write,
            reasoning_tokens=reasoning,
            completeness=completeness,
            total_tokens_source=None if total_tokens is None else total_source,
            provider_fields=self.fields,
            unknown_fields=tuple(self.unknown),
        )
