"""Test mixins."""

import unittest
from typing import Self

from pydantic import BaseModel

import curies
from curies import Converter, Reference
from curies.mixins import (
    ContainsPrefixes,
    ContainsReferences,
    SemanticallyProcessable,
    SemanticallyStandardizable,
    process_many,
    standardize_many,
)


class TestMixins(unittest.TestCase):
    """Test mixins."""

    def test_semantically_processable(self) -> None:
        """Test processing."""

        class Processed(BaseModel):
            """A processed model, with a reference."""

            reference: Reference

        class Raw(BaseModel, SemanticallyProcessable[Processed]):
            """A raw model, with a URI."""

            uri: str

            def process(self, converter: Converter) -> Processed:
                """Process the raw model."""
                return Processed(reference=converter.parse(self.uri, strict=True).to_pydantic())

        converter = Converter.from_prefix_map({"GO": "http://purl.obolibrary.org/obo/GO_"})
        initial = Raw(uri="http://purl.obolibrary.org/obo/GO_1234567")
        actual = initial.process(converter)
        self.assertIsInstance(actual, Processed)
        expected = Processed(reference=Reference(prefix="GO", identifier="1234567"))
        self.assertEqual(expected, actual)
        self.assertEqual([expected], process_many([initial], converter))

        # check none handling
        self.assertIsNone(process_many(None, converter))

    def test_standardizable(self) -> None:
        """Test standardizable."""

        class HoldsReference(BaseModel, SemanticallyStandardizable):
            """A test class with a reference."""

            reference: Reference

            def standardize(self, converter: Converter) -> Self:
                """Standardize the reference in the object."""
                return self.model_copy(
                    update={
                        "reference": converter.standardize_reference(self.reference, strict=True),
                    }
                )

        converter = Converter(
            [
                curies.Record(
                    prefix="TEST", prefix_synonyms=["test"], uri_prefix="https://example.org/"
                )
            ]
        )
        initial = HoldsReference(reference=Reference(prefix="test", identifier="1234567"))
        actual = initial.standardize(converter)
        expected = HoldsReference(reference=Reference(prefix="TEST", identifier="1234567"))
        self.assertEqual(expected, actual)
        self.assertEqual([expected], standardize_many([initial], converter))

        # check none handling
        self.assertIsNone(standardize_many(None, converter))

    def test_contains_prefixes(self) -> None:
        """Test the :class:`ContainsPrefixes` mixin."""
        self.assertIs(curies.ContainsPrefixes, ContainsPrefixes)

        with self.assertRaises(TypeError):
            ContainsPrefixes()  # type: ignore[abstract]

        class Incomplete(ContainsPrefixes):
            """A subclass missing ``get_prefixes``."""

        with self.assertRaises(TypeError):
            Incomplete()  # type: ignore[abstract]

        class HoldsPrefixes(BaseModel, ContainsPrefixes):
            """A test class containing prefixes."""

            prefixes: list[str]

            def get_prefixes(self) -> set[str]:
                """Return the prefixes."""
                return set(self.prefixes)

        holder = HoldsPrefixes(prefixes=["GO", "CHEBI", "GO"])
        self.assertIsInstance(holder, ContainsPrefixes)
        self.assertEqual({"GO", "CHEBI"}, holder.get_prefixes())

    def test_contains_references(self) -> None:
        """Test the :class:`ContainsReferences` mixin."""
        self.assertIs(curies.ContainsReferences, ContainsReferences)
        self.assertTrue(issubclass(ContainsReferences, ContainsPrefixes))

        with self.assertRaises(TypeError):
            ContainsReferences()  # type: ignore[abstract]

        class Incomplete(ContainsReferences):
            """A subclass missing ``get_references``."""

        with self.assertRaises(TypeError):
            Incomplete()  # type: ignore[abstract]

        class HoldsReferences(BaseModel, ContainsReferences):
            """A test class containing references."""

            references: list[Reference]

            def get_references(self) -> set[Reference]:
                """Return the references."""
                return set(self.references)

        r1 = Reference(prefix="GO", identifier="0000001")
        r2 = Reference(prefix="GO", identifier="0000002")
        r3 = Reference(prefix="CHEBI", identifier="1234")
        holder = HoldsReferences(references=[r1, r2, r3, r1])
        self.assertIsInstance(holder, ContainsReferences)
        self.assertIsInstance(holder, ContainsPrefixes)
        self.assertEqual({r1, r2, r3}, holder.get_references())
        self.assertEqual({"GO", "CHEBI"}, holder.get_prefixes())

        empty = HoldsReferences(references=[])
        self.assertEqual(set(), empty.get_references())
        self.assertEqual(set(), empty.get_prefixes())

        class PlainReferenceHolder(ContainsReferences):
            """A non-Pydantic test class containing references."""

            def __init__(self, references: set[Reference]) -> None:
                """Initialize with references."""
                self.references = references

            def get_references(self) -> set[Reference]:
                """Return the references."""
                return self.references

        plain = PlainReferenceHolder({r1, r3})
        self.assertEqual({r1, r3}, plain.get_references())
        self.assertEqual({"GO", "CHEBI"}, plain.get_prefixes())
