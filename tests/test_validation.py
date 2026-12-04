"""Test for validation utilities."""

import unittest

from curies import Converter, Record
from curies.validate import (
    Diagnostic,
    assert_diagnostics_equal,
    format_diagnostics,
    tabulate_diagnostics,
    validate_jsonld,
    validate_prefix_map,
)
from curies.validate.utils import CLASH_MSG

TEST_CONTEXT = {
    "@context": {
        "go": "http://purl.obolibrary.org/obo/GO_",
        "nope": "https://example.org/nope/",
    }
}
CONVERTER = Converter(
    [
        Record(
            prefix="GO",
            prefix_synonyms=["go"],
            uri_prefix="http://purl.obolibrary.org/obo/GO_",
            uri_prefix_synonyms=["https://identifiers.org/GO:"],
            pattern=None,
        ),
        Record(
            prefix="CHEBI",
            prefix_synonyms=["chebi"],
            uri_prefix="http://purl.obolibrary.org/obo/CHEBI_",
            uri_prefix_synonyms=["https://identifiers.org/CHEBI:"],
            pattern=None,
        ),
    ]
)


class TestValidation(unittest.TestCase):
    """Test case for validation utilities."""

    def assert_diagnostics_equal(
        self, expected: list[Diagnostic], actual: list[Diagnostic]
    ) -> None:
        """Assert a list of diagnostics are equal by dumping them from Pydantic to dicts first."""
        assert_diagnostics_equal(self, expected, actual)

    def _assert_diagnostic(self, diagnostic: Diagnostic, actual: list[Diagnostic]) -> None:
        self.assert_diagnostics_equal([diagnostic], actual)

    def test_str(self) -> None:
        """Test making table strings."""
        diagnostics = [
            Diagnostic(
                prefix="CHEBI",
                uri_prefix="http://purl.obolibrary.org/obo/GO_",
                error=CLASH_MSG,
                solution="use CURIE prefix `GO`",
            )
        ]
        self.assertEqual(
            "CHEBI: http://purl.obolibrary.org/obo/GO_\n"
            "  \x1b[31missue: CURIE and URI prefixes clash\x1b[0m\x1b[32m\n"
            "  suggestion: use CURIE prefix `GO`\x1b[0m\n",
            format_diagnostics(diagnostics),
        )
        self.assertEqual(
            "| prefix   | uri_prefix                         | issue                        | solution              |\n"
            "|----------|------------------------------------|------------------------------|-----------------------|\n"
            "| CHEBI    | http://purl.obolibrary.org/obo/GO_ | CURIE and URI prefixes clash | use CURIE prefix `GO` |\n",
            tabulate_diagnostics(diagnostics),
        )

    def test_correct(self) -> None:
        """Test a correct prefix map."""
        prefix_map = {"GO": "http://purl.obolibrary.org/obo/GO_"}
        diagnostics = validate_prefix_map(CONVERTER, prefix_map)
        self.assert_diagnostics_equal([], diagnostics)

    def test_clash(self) -> None:
        """Test a non-standard CURIE prefix."""
        prefix_map = {"CHEBI": "http://purl.obolibrary.org/obo/GO_"}
        diagnostics = validate_prefix_map(CONVERTER, prefix_map)
        self._assert_diagnostic(
            Diagnostic(
                prefix="CHEBI",
                uri_prefix="http://purl.obolibrary.org/obo/GO_",
                error=CLASH_MSG,
                solution="use CURIE prefix `GO`",
            ),
            diagnostics,
        )

    def test_nonstandard_curie_prefix(self) -> None:
        """Test a non-standard CURIE prefix."""
        prefix_map = {"go": "http://purl.obolibrary.org/obo/GO_"}
        diagnostics = validate_prefix_map(CONVERTER, prefix_map)
        self._assert_diagnostic(
            Diagnostic(
                prefix="go",
                uri_prefix="http://purl.obolibrary.org/obo/GO_",
                error="non-standard CURIE prefix",
                solution="use CURIE prefix `GO`",
            ),
            diagnostics,
        )

    def test_resolved_curie_prefix(self) -> None:
        """Test a missing prefix that is resolvable due to the URI prefix."""
        prefix_map = {"nope": "http://purl.obolibrary.org/obo/GO_"}
        diagnostics = validate_prefix_map(CONVERTER, prefix_map)
        self._assert_diagnostic(
            Diagnostic(
                prefix="nope",
                uri_prefix="http://purl.obolibrary.org/obo/GO_",
                error="unknown CURIE prefix",
                solution="use CURIE prefix `GO`",
            ),
            diagnostics,
        )

    def test_resolved_curie_prefix_2(self) -> None:
        """Test a missing prefix that is resolvable due to the URI prefix synonym."""
        prefix_map = {"nope": "https://identifiers.org/GO:"}
        diagnostics = validate_prefix_map(CONVERTER, prefix_map)
        self.assert_diagnostics_equal(
            [
                Diagnostic(
                    prefix="nope",
                    uri_prefix="https://identifiers.org/GO:",
                    error="unknown CURIE prefix and non-standard URI prefix",
                    solution="use CURIE prefix `GO` and URI prefix `http://purl.obolibrary.org/obo/GO_`",
                )
            ],
            diagnostics,
        )

    def test_unknown(self) -> None:
        """Test a missing prefix."""
        prefix_map = {"ex": "https://example.org/"}
        diagnostics = validate_prefix_map(CONVERTER, prefix_map)
        self.assert_diagnostics_equal(
            [
                Diagnostic(
                    prefix="ex",
                    uri_prefix="https://example.org/",
                    error="unknown CURIE prefix and URI prefix",
                )
            ],
            diagnostics,
        )

    def test_nonstandard_uri_prefix(self) -> None:
        """Test a non-standard URI prefix."""
        prefix_map = {"GO": "https://identifiers.org/GO:"}
        diagnostics = validate_prefix_map(CONVERTER, prefix_map)
        self.assert_diagnostics_equal(
            [
                Diagnostic(
                    prefix="GO",
                    uri_prefix="https://identifiers.org/GO:",
                    error="non-standard URI prefix",
                    solution="use URI prefix `http://purl.obolibrary.org/obo/GO_`",
                )
            ],
            diagnostics,
        )

    def test_unknown_uri_prefix(self) -> None:
        """Test an unknown URI prefix."""
        prefix_map = {"GO": "https://example.org/GO:"}
        diagnostics = validate_prefix_map(CONVERTER, prefix_map)
        self.assert_diagnostics_equal(
            [
                Diagnostic(
                    prefix="GO",
                    uri_prefix="https://example.org/GO:",
                    error="unknown URI prefix",
                    solution="use URI prefix `http://purl.obolibrary.org/obo/GO_`",
                )
            ],
            diagnostics,
        )

    def test_validate_jsonld(self) -> None:
        """Test validating JSON-LD."""
        messages = validate_jsonld(CONVERTER, TEST_CONTEXT, unnormalized_severity="error")
        self.assert_diagnostics_equal(
            [
                Diagnostic(
                    prefix="go",
                    uri_prefix="http://purl.obolibrary.org/obo/GO_",
                    solution="use CURIE prefix `GO`",
                    error="non-standard CURIE prefix",
                ),
                Diagnostic(
                    prefix="nope",
                    uri_prefix="https://example.org/nope/",
                    error="unknown CURIE prefix and URI prefix",
                ),
            ],
            messages,
        )

    def test_json_ld_non_strict(self) -> None:
        """Test non-strict validation of JSON-LD."""
        diagnostics = validate_jsonld(CONVERTER, TEST_CONTEXT, unnormalized_severity="warning")
        self.assert_diagnostics_equal(
            [
                Diagnostic(
                    prefix="go",
                    uri_prefix="http://purl.obolibrary.org/obo/GO_",
                    solution="use CURIE prefix `GO`",
                    error="non-standard CURIE prefix",
                    severity="warning",
                ),
                Diagnostic(
                    prefix="nope",
                    uri_prefix="https://example.org/nope/",
                    error="unknown CURIE prefix and URI prefix",
                ),
            ],
            diagnostics,
        )
