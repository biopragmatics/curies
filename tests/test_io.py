"""Test writing I/O."""

import importlib.util
import itertools as itt
import json
import typing
import unittest
from collections.abc import Iterable, Sequence
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import cast

import rdflib

import curies
from curies import Converter, JSONLDVersion

CHEBI_URI_PREFIX = "http://purl.obolibrary.org/obo/CHEBI_"


class _BaseTestCase(unittest.TestCase):
    """Test I/O."""

    def setUp(self) -> None:
        """Set up the test case."""
        self.prefix = "CHEBI"
        self.uri_prefix = CHEBI_URI_PREFIX
        self.prefix_synonym = "p"
        self.uri_prefix_synonym = "u"
        self.pattern = "^\\d{7}$"
        self.converter = Converter.from_extended_prefix_map(
            [
                {
                    "prefix": self.prefix,
                    "prefix_synonyms": [self.prefix_synonym],
                    "uri_prefix": self.uri_prefix,
                    "uri_prefix_synonyms": [self.uri_prefix_synonym],
                    "pattern": self.pattern,
                },
            ]
        )


class TestIO(_BaseTestCase):
    """Test I/O."""

    def test_write_epm(self) -> None:
        """Test writing and reading an extended prefix map."""
        with TemporaryDirectory() as d:
            path = Path(d).joinpath("test.json")
            curies.write_extended_prefix_map(self.converter, path)
            nc = curies.load_extended_prefix_map(path)
        self.assertEqual(self.converter.records, nc.records)
        self.assertEqual({self.prefix: self.pattern}, nc.pattern_map)

    def test_shacl(self) -> None:
        """Test round-tripping SHACL."""
        with TemporaryDirectory() as d:
            path = Path(d).joinpath("test.ttl")
            curies.write_shacl(self.converter, path)
            nc = curies.load_shacl(path)
        self.assertEqual(self.converter.bimap, nc.bimap)
        self.assertEqual({self.prefix: self.pattern}, nc.pattern_map)

    def test_shacl_with_synonyms(self) -> None:
        """Test writing SHACL with synonyms."""
        # note: we don't test loading since loading SHACL with synonyms is undefined
        with TemporaryDirectory() as d:
            path = Path(d).joinpath("test.ttl")
            curies.write_shacl(self.converter, path, include_synonyms=True)
            graph = rdflib.Graph()
            graph.parse(location=path.as_posix(), format="turtle")

        query = """\
            SELECT ?prefix
            WHERE {
                ?bnode sh:declare ?declaration .
                ?declaration sh:prefix ?prefix .
            }
        """
        results = cast(Iterable[tuple[str]], graph.query(query))
        self.assertEqual({self.prefix, self.prefix_synonym}, {str(prefix) for (prefix,) in results})


class TestJSONLD(_BaseTestCase):
    """Test I/O with JSON-LD."""

    def test_get_jsonld_context(self) -> None:
        """Test getting a JSON-LD context."""
        # This example ends in a gen-delim character
        c1 = Converter.from_prefix_map({"pubmed": "https://pubmed.ncbi.nlm.nih.gov/"})
        for jsonld_version in cast(Sequence[JSONLDVersion | None], ["1.0", "1.1", None]):
            self.assertEqual(
                {"pubmed": "https://pubmed.ncbi.nlm.nih.gov/"},
                curies.get_jsonld_context(c1, jsonld_version=jsonld_version),
            )

        # This example ends in a non-gen-delim character
        c2 = Converter.from_prefix_map({"CHMO": "http://purl.obolibrary.org/obo/CHMO_"})
        with self.assertRaises(NotImplementedError):
            curies.get_jsonld_context(
                c2, jsonld_version="1.0", allow_jsonld_10_undefined_behavior=False
            )
        self.assertEqual(
            {"CHMO": "http://purl.obolibrary.org/obo/CHMO_"},
            curies.get_jsonld_context(
                c2, jsonld_version="1.0", allow_jsonld_10_undefined_behavior=True
            ),
        )
        for jsonld_version in cast(Sequence[JSONLDVersion | None], ["1.1", None]):
            self.assertEqual(
                {"CHMO": {"@prefix": True, "@id": "http://purl.obolibrary.org/obo/CHMO_"}},
                curies.get_jsonld_context(c2, jsonld_version=jsonld_version),
            )

    @unittest.skipUnless(importlib.util.find_spec("pyld"), "PyLD not installed")
    def test_pyld(self) -> None:
        """Test PyLD correctly reads."""
        from pyld import jsonld
        from pyld.options import ExpandOptions

        quads = [
            (
                "CHMO",
                "http://purl.obolibrary.org/obo/CHMO_",
                "CHMO:0000595",
                "http://purl.obolibrary.org/obo/CHMO_0000595",
            ),
            (
                "pubmed",
                "http://rdf.ncbi.nlm.nih.gov/pubmed/",
                "pubmed:36402838",
                "http://rdf.ncbi.nlm.nih.gov/pubmed/36402838",
            ),
        ]

        for jsonld_version, (prefix, uri_prefix, curie, uri) in itt.product(
            typing.get_args(JSONLDVersion), quads
        ):
            if jsonld_version == "1.0" and prefix == "CHMO":
                continue  # this doesn't work, just skip

            converter = curies.Converter.from_prefix_map({prefix: uri_prefix})
            context = curies.get_jsonld_context(converter, jsonld_version=jsonld_version)

            with self.subTest(curie=curie, jsonld_version=jsonld_version):
                doc = {
                    "@context": context,
                    "@id": "http://example.org/x",
                    "@type": curie,
                }
                options = cast(ExpandOptions, {"processingMode": f"json-ld-{jsonld_version}"})

                results = jsonld.expand(doc, options=options)
                self.assertEqual(1, len(results[0]["@type"]))
                self.assertEqual(
                    uri,
                    results[0]["@type"][0],
                    msg=f"failed expansion for JSON-LD v{jsonld_version}\n\n"
                    f"Document:\n{json.dumps(doc, indent=2)}\n\n"
                    f"Results:\n{json.dumps(results, indent=2)}\n",
                )

    def test_write_jsonld_with_bimap(self) -> None:
        """Test writing and reading a prefix map via JSON-LD."""
        with TemporaryDirectory() as d:
            path = Path(d).joinpath("test.json")
            curies.write_jsonld_context(self.converter, path.as_posix())
            nc = curies.load_jsonld_context(path)
        self.assertEqual({self.prefix: self.uri_prefix}, nc.prefix_map)
        self.assertEqual(
            {self.uri_prefix: self.prefix},
            nc.reverse_prefix_map,
            msg="the prefix synonym should not survive round trip",
        )
        self.assertEqual({self.prefix: self.uri_prefix}, nc.bimap)

    def test_write_jsonld_with_synonyms(self) -> None:
        """Test writing a JSON-LD with synonyms."""
        # note: we don't test loading since loading a JSON-LD with synonyms is undefined
        with self.subTest():
            with TemporaryDirectory() as d:
                path = Path(d).joinpath("test.json")
                curies.write_jsonld_context(self.converter, path, include_synonyms=True)
                data = json.loads(path.read_text())["@context"]
            self.assertEqual({self.prefix, self.prefix_synonym}, set(data))
