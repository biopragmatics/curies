"""Validators for various sources."""

from __future__ import annotations

import json
from collections.abc import Mapping
from pathlib import Path
from textwrap import dedent
from typing import IO, NotRequired, TypedDict, Unpack, cast

from .utils import Diagnostic, Input, Inputs, Severity, iter_diagnostics
from ..api import Converter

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
    """Validate a prefix map."""
    inputs = (Input(k, v, None) for k, v in prefix_map.items())
    return list(iter_diagnostics(inputs=inputs, converter=converter, **kwargs))


def validate_jsonld(
    converter: Converter,
    obj: str | Mapping[str, Mapping[str, str]],
    **kwargs: Unpack[ValidateKwargs],
) -> list[Diagnostic]:
    """Validate a JSON-LD object."""
    return validate_prefix_map(converter, _get_jsonld(obj), **kwargs)


def _get_jsonld(obj: str | Mapping[str, Mapping[str, str]]) -> dict[str, str]:
    if isinstance(obj, str):
        if obj.startswith(("http://", "https://")):
            import requests

            res = requests.get(obj, timeout=15)
            res.raise_for_status()
            obj = res.json()
        else:
            path = Path(obj).resolve()
            if not path.is_file():
                raise ValueError
            obj = json.loads(path.read_text())

    if not isinstance(obj, dict):
        raise TypeError("data is not a dictionary")
    context_inner = obj.get("@context")
    if context_inner is None:
        raise TypeError("data is missing a @context field")
    if not isinstance(context_inner, dict):
        raise TypeError(f"@context is not a dictionary: {context_inner}")

    # TODO reuse from curies package
    # TODO unpack prefixes with "@prefix": true
    return context_inner


def validate_ttl(
    converter: Converter, url: str, **kwargs: Unpack[ValidateKwargs]
) -> list[Diagnostic]:
    """Validate a remote Turtle file."""
    return list(iter_diagnostics(converter=converter, inputs=_get_ttl_inputs(url), **kwargs))


def _get_ttl_inputs(url: str) -> Inputs:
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
    """Validate a Virtuoso SPARQL endpoint's prefix map."""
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
    """Validate a LinkML YAML configuration's prefix map."""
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
    """Get all prefixes defined by SHACL."""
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
