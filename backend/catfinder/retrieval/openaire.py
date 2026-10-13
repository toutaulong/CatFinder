# SPDX-FileCopyrightText: 2026 Artem Kosianchuk
# SPDX-License-Identifier: GPL-3.0-or-later

"""OpenAIRE provider (ladder position 5) — publications Search API only, no OAI-PMH."""

from __future__ import annotations

import httpx

from catfinder.db.models import Article
from catfinder.retrieval.candidates import FetchCandidate


class OpenaireSource:
    source = "openaire"
    adapter_id = "openaire"

    def enabled(self) -> bool:
        return True

    async def collect_main(
        self, article: Article, client: httpx.AsyncClient
    ) -> list[FetchCandidate]:
        if not article.doi:
            return []
        response = await client.get(
            "https://api.openaire.eu/search/publications",
            params={"doi": article.doi, "format": "json"},
        )
        if response.status_code != 200:
            return []
        try:
            data = response.json()
        except ValueError:
            return []
        meta = data.get("response") if isinstance(data, dict) else None
        if not isinstance(meta, dict):
            return []
        total = meta.get("total")
        if total in (0, "0", None):
            return []
        results = meta.get("results") or {}
        nodes = results.get("result") if isinstance(results, dict) else None
        if isinstance(nodes, dict):
            nodes = [nodes]
        candidates: list[FetchCandidate] = []
        for node in nodes or []:
            if not isinstance(node, dict):
                continue
            if not self._doi_matches(node, article.doi):
                continue
            candidates.extend(self._fulltext_candidates(node))
        return candidates

    def _doi_matches(self, node: dict[str, object], doi: str) -> bool:
        pid_value = node.get("pid")
        if isinstance(pid_value, dict):
            pid_list: list[object] = [pid_value]
        elif isinstance(pid_value, list):
            pid_list = pid_value
        else:
            return False
        for pid in pid_list:
            if not isinstance(pid, dict):
                continue
            if pid.get("@classid") == "doi":
                value = pid.get("$")
                if isinstance(value, str) and value.strip().lower() == doi.strip().lower():
                    return True
        return False

    def _fulltext_candidates(self, node: dict[str, object]) -> list[FetchCandidate]:
        urls: list[str] = []
        urls.extend(self._extract(node.get("fulltext")))
        children = node.get("children") or {}
        if isinstance(children, dict):
            for key in ("result", "instance"):
                child_nodes = children.get(key)
                if isinstance(child_nodes, dict):
                    child_nodes = [child_nodes]
                for child in child_nodes or []:
                    if isinstance(child, dict):
                        urls.extend(self._extract(child.get("fulltext")))
        candidates: list[FetchCandidate] = []
        for url in urls:
            candidates.append(
                FetchCandidate(
                    source=self.source,
                    adapter_id=self.adapter_id,
                    route_id="fulltext",
                    role="main",
                    url=url,
                    discovered_from=[{"source": self.source}],
                )
            )
        return candidates

    @staticmethod
    def _extract(value: object) -> list[str]:
        if isinstance(value, str) and value:
            return [value]
        if isinstance(value, list):
            return [item for item in value if isinstance(item, str) and item]
        if isinstance(value, dict):
            inner = value.get("$")
            return [inner] if isinstance(inner, str) and inner else []
        return []
