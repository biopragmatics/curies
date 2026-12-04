"""Validators for various sources."""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from textwrap import dedent
from typing import IO, Any, NotRequired, TypedDict, Unpack, cast

from .utils import Diagnostic, Input, Severity, iter_diagnostics
from ..api import Converter, LocationOr, _get_jsonld

__all__ = [
    "ValidateKwargs",
    "validate_jsonld",
    "validate_linkml",
    "validate_prefix_map",
    "validate_ttl",
    "validate_virtuoso",
]

#: The SPARQL query to run to get namespace declarations
SHACL_SPARQL_QUERY = dedent("""\
    PREFIX sh: <http://www.w3.org/ns/shacl#>

    SELECT DISTINCT ?prefix ?namespace
    WHERE {
        ?shapesGraph sh:declare [
            sh:prefix ?prefix ;
            sh:namespace ?namespace
        ] .
    }
    ORDER BY ?prefix
""")


class ValidateKwargs(TypedDict):
    """Keyword arguments for validation."""

    unnormalized_severity: NotRequired[Severity | None]


def validate_prefix_map(
    converter: Converter, prefix_map: dict[str, str], **kwargs: Unpack[ValidateKwargs]
) -> list[Diagnostic]:
    """Validate a prefix map.

    :param converter: The converter used for validation
    :param prefix_map: The prefix map to validate
    :param kwargs: Keyword arguments

    :returns: A list of diagnostics
    """
    inputs = (Input(k, v, None) for k, v in prefix_map.items())
    return list(iter_diagnostics(inputs=inputs, converter=converter, **kwargs))


def validate_jsonld(
    converter: Converter, obj: LocationOr[dict[str, Any]], **kwargs: Unpack[ValidateKwargs]
) -> list[Diagnostic]:
    """Validate a JSON-LD object.

    :param converter: The converter used for validation
    :param obj: The local file path or URL to a JSON-LD file, or an in-memory JSON-LD
        object
    :param kwargs: Keyword arguments

    :returns: A list of diagnostics
    """
    return validate_prefix_map(converter, _get_jsonld(obj), **kwargs)


def validate_ttl(
    converter: Converter, url: str, **kwargs: Unpack[ValidateKwargs]
) -> list[Diagnostic]:
    """Validate a remote Turtle file.

    :param converter: The converter used for validation
    :param url: The path to a remote Turtle file
    :param kwargs: Keyword arguments

    :returns: A list of diagnostics
    """
    return list(iter_diagnostics(converter=converter, inputs=_get_ttl_inputs(url), **kwargs))


def _get_ttl_inputs(url: str) -> Iterable[Input]:
    import requests

    with requests.get(url, stream=True, timeout=15) as res:
        for line_number, line in enumerate(res.iter_lines(decode_unicode=True), start=1):
            if not line.startswith("@"):
                break

            # skip @base, or other
            if not line.startswith("@prefix"):
                continue
            line = line.removeprefix("@prefix ")

            curie_prefix, uri_prefix = line.split(":", 1)
            uri_prefix = uri_prefix.strip().rstrip(".").strip().strip("<>")
            yield Input(curie_prefix, uri_prefix, line_number)


def validate_virtuoso(
    converter: Converter, url: str, **kwargs: Unpack[ValidateKwargs]
) -> list[Diagnostic]:
    """Validate a Virtuoso SPARQL endpoint's prefix map.

    :param converter: The converter used for validation
    :param url: The path to a Virtuoso SPARQL endpoint
    :param kwargs: Keyword arguments

    :returns: A list of diagnostics

    >>> import bioregistry
    >>> converter = bioregistry.get_preferred_converter()
    >>> validate_virtuoso(converter, "https://nfdi4culture.de/sparql")
    """
    prefix_map = get_virtuoso_prefix_map(url)
    return validate_prefix_map(converter, prefix_map, **kwargs)


def get_virtuoso_prefix_map(url: str) -> dict[str, str]:
    """Get the internal prefix map from a Virtuoso service.

    :param url: The URL for the SPARQL endpoint, for example:

        - https://nfdi4culture.de/sparql
        - https://dbpedia.org/sparql

    :returns: The prefix map returned by the Virtuoso service.
    """
    from bs4 import Tag
    from pystow.utils import get_soup

    if "nsdecl" not in url:
        url = url + "?nsdecl"

    soup = get_soup(url)
    table_body_tag = soup.find("tbody")
    if not isinstance(table_body_tag, Tag):
        raise TypeError(
            f"could not find table body tag, are you sure this is a Virtuoso "
            f"SPARQL endpoint? Error from {url}"
        )
    rv = {left.text: right.text for left, right in table_body_tag.find_all("tr")}
    return rv


def validate_linkml(
    converter: Converter, path_or_url: str | Path | IO[str], **kwargs: Unpack[ValidateKwargs]
) -> list[Diagnostic]:
    """Validate a LinkML YAML configuration's prefix map.

    :param converter: The converter used for validation
    :param path_or_url: The local file path or URL for a LinkML schema
    :param kwargs: Keyword arguments

    :returns: A list of diagnostics
    """
    prefix_map = get_linkml_prefix_map(path_or_url)
    return validate_prefix_map(converter, prefix_map, **kwargs)


def get_linkml_prefix_map(path_or_url: str | Path | IO[str]) -> dict[str, str]:
    """Get the prefix map from a LinkML YAML configuration.

    :param path_or_url: The URL for the LinkML YAML configuration. Examples:

        - https://github.com/HendrikBorgelt/CatCore/raw/refs/heads/main/src/catcore/schema/catcore.yaml
        - https://github.com/mapping-commons/sssom/raw/refs/heads/master/src/sssom_schema/schema/sssom_schema.yaml

    :returns: The prefix map defined in the LinkML configuration
    """
    from pystow.utils import safe_open_yaml

    data = safe_open_yaml(path_or_url)
    return cast(dict[str, str], data["prefixes"])


def get_sparql_shacl_prefix_map(endpoint: str) -> dict[str, str]:
    """Get all prefixes defined by SHACL via a SPARQL endpoint.

    :param endpoint: The URL for a SPARQL endpoint

    :returns: A prefix map
    """
    import requests

    res = requests.get(
        endpoint,
        params={"query": SHACL_SPARQL_QUERY},
        headers={"Accept": "application/sparql-results+json"},
        timeout=5,
    )
    rv = {}
    for record in res.json()["results"]["bindings"]:
        rv[record["prefix"]["value"]] = record["namespace"]["value"]
    return rv
