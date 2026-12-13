"""Structured errors shared by the CLI, the MCP server and the tooling.

Every failure an agent can act on carries a stable ``code``, a JSON-pointer-ish
``path`` and a ``hint``.  The CLI prints them as JSON with ``--json`` so the
agent never has to parse prose.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Iterable

# Exit codes (documented in middleware/docs/WORKFLOW.md and the README).
EXIT_OK = 0
EXIT_CHECK_FAILED = 1
EXIT_USAGE = 2
EXIT_ENVIRONMENT = 3


@dataclass
class Issue:
    """One validation finding."""

    code: str
    path: str
    message: str
    hint: str = ""
    severity: str = "error"  # error | warning

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "severity": self.severity,
            "code": self.code,
            "path": self.path,
            "message": self.message,
        }
        if self.hint:
            out["hint"] = self.hint
        return out


@dataclass
class IssueList:
    """A collection of issues with a stable ordering."""

    issues: list[Issue] = field(default_factory=list)

    def add(
        self,
        code: str,
        path: str,
        message: str,
        hint: str = "",
        severity: str = "error",
    ) -> None:
        self.issues.append(Issue(code, path, message, hint, severity))

    def error(
        self, code: str, path: str, message: str, hint: str = ""
    ) -> None:
        self.add(code, path, message, hint, "error")

    def warning(
        self, code: str, path: str, message: str, hint: str = ""
    ) -> None:
        self.add(code, path, message, hint, "warning")

    @property
    def errors(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "error"]

    @property
    def warnings(self) -> list[Issue]:
        return [i for i in self.issues if i.severity == "warning"]

    def has_errors(self) -> bool:
        return bool(self.errors)

    def extend(self, other: "IssueList") -> None:
        self.issues.extend(other.issues)

    def as_list(self) -> list[dict[str, Any]]:
        return [i.as_dict() for i in self.issues]

    def summary(self) -> dict[str, Any]:
        return {
            "errors": len(self.errors),
            "warnings": len(self.warnings),
            "items": self.as_list(),
        }


class AIUIError(Exception):
    """A single actionable failure (as opposed to a list of issues)."""

    def __init__(
        self,
        code: str,
        message: str,
        hint: str = "",
        *,
        exit_code: int = EXIT_USAGE,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.hint = hint
        self.exit_code = exit_code
        self.details = details or {}

    def as_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "ok": False,
            "error": {
                "code": self.code,
                "message": self.message,
            },
        }
        if self.hint:
            out["error"]["hint"] = self.hint
        if self.details:
            out["error"]["details"] = self.details
        return out


class EnvironmentError(AIUIError):
    """Missing browser / node / project layout."""

    def __init__(self, code: str, message: str, hint: str = "") -> None:
        super().__init__(code, message, hint, exit_code=EXIT_ENVIRONMENT)


def issues_or_raise(issues: IssueList, what: str) -> None:
    """Raise a compact error when validation found blocking problems."""
    if not issues.has_errors():
        return
    first = issues.errors[0]
    more = len(issues.errors) - 1
    suffix = f" (+{more} more)" if more else ""
    raise AIUIError(
        first.code,
        f"{what}: {first.message}{suffix}",
        first.hint,
        exit_code=EXIT_CHECK_FAILED,
        details={"issues": issues.as_list()},
    )


def flatten(items: Iterable[Issue]) -> list[dict[str, Any]]:
    return [i.as_dict() for i in items]
