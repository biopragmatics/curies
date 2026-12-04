"""Utilities for validation."""

from __future__ import annotations

from collections.abc import Iterable
from typing import TYPE_CHECKING, Literal, NamedTuple, TypeAlias

import click
from pydantic import BaseModel

from ..api import Converter, Record

if TYPE_CHECKING:
    import unittest

__all__ = [
    "Diagnostic",
    "Input",
    "Inputs",
    "Severity",
    "assert_diagnostics_equal",
    "format_diagnostics",
    "iter_diagnostics",
    "print_diagnostics",
    "tabulate_diagnostics",
]

#: The severity of a given diagnostic
Severity: TypeAlias = Literal["warning", "error"]


class Input(NamedTuple):
    """An input for a diagnostic."""

    prefix: str
    uri_prefix: str
    line_number: int | None


#: An iterable of inputs for diagnostics
Inputs: TypeAlias = Iterable[Input]


class Expansion(BaseModel):
    """An expansion from a CURIE prefix to a URI prefix."""

    prefix: str
    uri_prefix: str


class Diagnostic(Expansion):
    """A diagnostic."""

    error: str
    solution: str | None = None
    line: int | None = None
    severity: Severity = "error"


#: A mapping from severity to color
SEVERITY_TO_COLOR: dict[Severity, str] = {
    "warning": "yellow",
    "error": "red",
}


def format_diagnostics(diagnostics: list[Diagnostic]) -> str:
    """Format diagnostics as a human-readable string."""
    return "\n".join(_spacious_diagnostic(diagnostic) for diagnostic in diagnostics)


def tabulate_diagnostics(diagnostics: list[Diagnostic], *, tablefmt: str | None = None) -> str:
    """Format diagnostics into a table using :mod:`tabulate`."""
    from tabulate import tabulate

    rows = [
        (
            diagnostic.prefix,
            f"`{diagnostic.uri_prefix}`" if tablefmt == "rst" else diagnostic.uri_prefix,
            diagnostic.error,
            diagnostic.solution or "",
        )
        for diagnostic in diagnostics
    ]
    return (
        tabulate(
            rows,
            headers=["prefix", "uri_prefix", "issue", "solution"],
            tablefmt=tablefmt or "github",
        )
        + "\n"
    )


def print_diagnostics(diagnostics: list[Diagnostic], *, tablefmt: str | None = None) -> None:
    """Print diagnostics to the console using :func:`click.secho`."""
    if tablefmt is None:
        click.secho(format_diagnostics(diagnostics))
    else:
        click.echo(tabulate_diagnostics(diagnostics, tablefmt=tablefmt))
    errors = sum(diagnostic.severity == "error" for diagnostic in diagnostics)
    if errors:
        import sys

        click.secho(f"\nfailed with {errors:,} errors", fg="red")
        sys.exit(1)


def _spacious_diagnostic(diagnostic: Diagnostic) -> str:
    s = ""
    if diagnostic.line:
        s += f"[line {diagnostic.line}] "

    s += f"{diagnostic.prefix}: {diagnostic.uri_prefix}\n  "
    s += click.style("issue: " + diagnostic.error, fg=SEVERITY_TO_COLOR[diagnostic.severity])

    if diagnostic.solution:
        s += click.style("\n  suggestion: " + diagnostic.solution, fg="green")
    return s + "\n"


def _get_suggestions(converter: Converter, query_uri_prefix: str) -> list[Record] | Record:
    # FIXME increaase performance
    suggestions = []
    for record in converter.records:
        if query_uri_prefix == record.uri_prefix or query_uri_prefix in record.uri_prefix_synonyms:
            return record
        elif record.uri_prefix.startswith(query_uri_prefix) or any(
            s.startswith(query_uri_prefix) for s in record.uri_prefix_synonyms
        ):
            suggestions.append(record)
    return suggestions


def iter_diagnostics(
    converter: Converter, inputs: Iterable[Input], unnormalized_severity: Severity | None = None
) -> Iterable[Diagnostic]:
    """Get diagnostics for the given inputs."""
    if unnormalized_severity is None:
        unnormalized_severity = "error"
    for inp in inputs:
        if diagnostic := _get_diagnostic(
            inp, converter, unnormalized_severity=unnormalized_severity
        ):
            yield diagnostic


CLASH_MSG = "CURIE and URI prefixes clash"


def _get_diagnostic(
    inp: Input, converter: Converter, unnormalized_severity: Severity
) -> Diagnostic | None:
    def _diagnostic(
        error: str, *, solution: str | None = None, severity: Severity = "error"
    ) -> Diagnostic:
        return Diagnostic(
            line=inp.line_number,
            prefix=inp.prefix,
            uri_prefix=inp.uri_prefix,
            error=error,
            solution=solution,
            severity=severity,
        )

    record = converter.get_record(inp.prefix, strict=False)
    uri_prefix_record = converter.get_record_by_uri_prefix(inp.uri_prefix, strict=False)

    if record is None:
        if uri_prefix_record is None:
            return _diagnostic("unknown CURIE prefix and URI prefix")
        record = uri_prefix_record
    elif uri_prefix_record is not None and record.prefix != uri_prefix_record.prefix:
        return _diagnostic(CLASH_MSG)

    norm_curie_prefix = converter.standardize_prefix(inp.prefix)
    curie_prefix_already_standardized = norm_curie_prefix == inp.prefix
    norm_uri_prefix = converter.standardize_uri_prefix(inp.uri_prefix)
    uri_prefix_already_standardized = norm_uri_prefix == inp.uri_prefix

    if norm_curie_prefix is None and norm_uri_prefix is None:
        return _diagnostic("unknown CURIE prefix and URI prefix")
    elif norm_curie_prefix is not None and norm_uri_prefix is not None:
        if curie_prefix_already_standardized and uri_prefix_already_standardized:
            return None  # we have a perfect record! no diagnostic emitted
        elif curie_prefix_already_standardized:
            return _diagnostic(
                "non-standard URI prefix",
                solution=f"use URI prefix `{record.uri_prefix}`",
                severity=unnormalized_severity,
            )
        elif uri_prefix_already_standardized:
            return _diagnostic(
                "non-standard CURIE prefix",
                solution=f"use CURIE prefix `{record.prefix}`",
                severity=unnormalized_severity,
            )
        else:
            return _diagnostic(
                "non-standard CURIE and URI prefix",
                solution=f"use CURIE prefix `{record.prefix}` and URI prefix `{record.uri_prefix}`",
                severity=unnormalized_severity,
            )
    elif norm_curie_prefix is None:
        if uri_prefix_already_standardized:
            return _diagnostic(
                "unknown CURIE prefix", solution=f"use CURIE prefix `{record.prefix}`"
            )
        else:
            return _diagnostic(
                "unknown CURIE prefix and non-standard URI prefix",
                solution=f"use CURIE prefix `{record.prefix}` and URI prefix `{record.uri_prefix}`",
            )
    else:  # norm_uri_prefix is None
        if curie_prefix_already_standardized:
            return _diagnostic(
                "unknown URI prefix", solution=f"use URI prefix `{record.uri_prefix}`"
            )
        else:
            return _diagnostic(
                "non-standard CURIE prefix and unknown URI prefix",
                solution=f"use CURIE prefix `{record.prefix}` and URI prefix `{record.uri_prefix}`",
            )


def _get_diagnostic_for_found(
    curie_prefix: str,
    uri_prefix: str,
    *,
    converter: Converter,
    line_number: int | None = None,
) -> Diagnostic:
    suggestions = _get_suggestions(converter, uri_prefix)
    if not suggestions:
        return Diagnostic(
            line=line_number,
            prefix=curie_prefix,
            uri_prefix=uri_prefix,
            error="unknown CURIE prefix",
            severity="error",
        )
    else:
        if isinstance(suggestions, Record):
            solution = f"Switch to CURIE prefix {suggestions.prefix}, inferred from URI prefix"
            severity = "warning"
        else:
            severity = "error"
            if len(suggestions) == 1:
                solution = f"Consider switching to the more specific CURIE/URI prefix pair {suggestions[0].prefix}: `{suggestions[0].uri_prefix}`"
            else:
                solution = (
                    "Consider switching one of these more specific CURIE/URI prefix pairs:\n\n"
                )
                for suggestion in suggestions:
                    solution += f"  {suggestion.prefix}: `{suggestion.uri_prefix}`\n"
        return Diagnostic(
            line=line_number,
            prefix=curie_prefix,
            uri_prefix=uri_prefix,
            error="unknown CURIE prefix",
            solution=solution,
            severity=severity,
        )


def _get_diagnostic_for_missing(
    curie_prefix: str,
    uri_prefix: str,
    *,
    converter: Converter,
    unnormalized_severity: Severity | None = None,
    line_number: int | None = None,
) -> Diagnostic | None:
    norm_prefix = converter.standardize_prefix(curie_prefix, strict=False, passthrough=False)
    if norm_prefix is None:
        return Diagnostic(
            prefix=curie_prefix,
            uri_prefix=uri_prefix,
            error="unknown CURIE prefix",
            severity="error",
            line=line_number,
        )
    elif norm_prefix != curie_prefix:
        return Diagnostic(
            prefix=curie_prefix,
            uri_prefix=uri_prefix,
            error="non-standard CURIE prefix",
            solution=f"Switch to prefix: {norm_prefix}",
            severity=unnormalized_severity or "warning",
            line=line_number,
        )
    else:
        return None


def assert_diagnostics_equal(
    test_case: unittest.TestCase, expected: list[Diagnostic], actual: list[Diagnostic]
) -> None:
    """Assert a list of messages are equal by dumping them from Pydantic to dicts first."""
    test_case.assertEqual(
        [m.model_dump() for m in expected],
        [m.model_dump() for m in actual],
    )
