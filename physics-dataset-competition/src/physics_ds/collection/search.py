# SPDX-License-Identifier: GPL-3.0-or-later
"""Поиск метаданных по одному источнику или по основным трём."""

import re
from itertools import zip_longest
from urllib.parse import unquote

from . import arxiv, crossref, internet_archive, ntrs, openalex
from .download import download_policy

CORE_SERVICES = ("openalex", "arxiv", "crossref")
ADAPTERS = {
    "openalex": openalex,
    "arxiv": arxiv,
    "crossref": crossref,
    "ntrs": ntrs,
    "internet_archive": internet_archive,
}


_DOI_PREFIX = re.compile(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)")


def _identity(row: dict) -> tuple | None:
    doi = unquote(str(row.get("doi") or "")).strip().lower()
    doi = _DOI_PREFIX.sub("", doi)
    if re.fullmatch(r"10\.\d{4,9}/\S+", doi):
        return "doi", doi
    if row.get("service") and row.get("service_id"):
        return "service_id", row["service"], str(row["service_id"])
    return None


def search(service: str, domain: str, query: str, limit: int) -> list[dict]:
    services = CORE_SERVICES if service == "all" else (service,)
    results = []
    for name in services:
        adapter = ADAPTERS.get(name)
        if adapter is None:
            raise ValueError(f"неизвестный сервис: {name!r}")
        results.append(adapter.search(query, domain=domain, limit=limit))

    # Порядок групп определяется первым попаданием при обходе по кругу.
    groups: dict[tuple, list[dict]] = {}
    for batch in zip_longest(*results):
        for row in batch:
            if row is not None:
                key = _identity(row) or ("unknown", len(groups))
                groups.setdefault(key, []).append(row)

    unique = []
    for group in list(groups.values())[:limit]:
        # Лицензия и URL должны принадлежать одной записи.
        preferred = group[0]
        if len(group) > 1:
            preferred = min(group, key=lambda row: bool(download_policy(row)[2]))
            alternatives = [
                {field: row.get(field) for field in ("service", "service_id", "source_url")}
                for row in group
                if row is not preferred
            ]
            preferred = {**preferred, "duplicate_sources": alternatives}
        unique.append(preferred)
    return unique
