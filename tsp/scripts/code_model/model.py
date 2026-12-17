"""Shared facts, inventory and canonical v1 encoding for the local readers."""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field
from typing import Literal

from .snapshot import HelperError

FORMAT = "tsp/code-model/1"
MAX_RAW_BYTES = 128 << 20
Code = Literal[
    "missing_input",
    "parse_failure",
    "unsupported_syntax",
    "unresolved_reference",
    "ambiguous_binding",
    "incomplete_signature",
    "incomplete_links",
    "limit",
    "execution_note",
]
Link = Literal["contains", "accepts", "returns", "references", "extends", "implements"]


def bounded_json(value: object) -> bytes:
    raw = json.dumps(
        value,
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    ).encode()
    if len(raw) > MAX_RAW_BYTES:
        raise HelperError(
            "INVALID_EXTRACTION", "The encoded input exceeds the size limit."
        )
    return raw


def canonical(value: object) -> bytes:
    raw = bounded_json(value)
    if b"\\u0000" in raw:
        raise HelperError(
            "INVALID_EXTRACTION",
            "The model contains an invalid character.",
        )
    return raw


def unique(pairs: list[tuple[str, object]]) -> dict[str, object]:
    result = dict(pairs)
    if len(pairs) != len(result):
        raise HelperError(
            "DUPLICATE_KEY", "Remove duplicate JSON keys before extracting."
        )
    return result


def identity(value: str) -> str:
    if len(value) <= 512:
        return value
    return value[:447] + "~" + hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class Request:
    path: str
    packages: tuple[str, ...]


@dataclass
class Facts:
    entities: dict[str, dict[str, object]] = field(default_factory=dict)
    links: dict[tuple[str, str, str], dict[str, object]] = field(default_factory=dict)
    diagnostics: list[dict[str, object]] = field(default_factory=list)
    omitted: int = 0
    missing: set[str] = field(default_factory=set)
    config: dict[str, str] = field(default_factory=dict)
    compiler_version: str | None = None

    def warn(
        self, code: Code, message: str, source: dict[str, object] | None = None
    ) -> None:
        if len(self.diagnostics) >= 256:
            self.omitted += 1
            return
        item: dict[str, object] = {
            "severity": "warning",
            "code": code,
            "message": message[:512],
        }
        if source:
            item["source"] = source
        self.diagnostics.append(item)

    def add(
        self,
        key: str,
        kind: str,
        label: str,
        source: dict[str, object],
        **details: object,
    ) -> str:
        key = identity(key)
        if (
            key in self.entities
            or len(self.entities) >= 250000
            or not label.strip()
            or len(label) > 512
        ):
            raise HelperError(
                "INVALID_ENTITY",
                "A declaration has an ambiguous identity or exceeds the model limits.",
            )
        row = {"id": key, "kind": kind, "label": label, "source": source, **details}
        if len(canonical(row)) > 480 << 10:
            raise HelperError("ITEM_LIMIT", "A declaration exceeds the size limit.")
        self.entities[key] = row
        return key

    def link(
        self,
        kind: Link,
        start: str,
        end: str,
        *,
        derived: bool = False,
        status: str | None = None,
    ) -> None:
        triple = (kind, start, end)
        row = self.links.setdefault(
            triple,
            {"kind": kind, "from_id": start, "to_id": end, "confidence": "derived"},
        )
        if not derived:
            row["confidence"] = "authoritative"
        if status is not None:
            values = row.setdefault("statuses", [])
            if isinstance(values, list) and status not in values:
                values.append(status)
                values.sort()
        if len(self.links) > 500000:
            raise HelperError("LINK_LIMIT", "The model has too many relationships.")

    def encode(
        self,
        request: Request,
        descriptor: dict[str, object],
        repository: dict[str, str],
        revision: str,
    ) -> bytes:
        if any(
            a not in self.entities or b not in self.entities for _, a, b in self.links
        ):
            raise HelperError("INVALID_LINK", "A relationship has an unknown endpoint.")
        if self.compiler_version:
            descriptor["compiler_version"] = self.compiler_version
        return canonical(
            {
                "format": FORMAT,
                "extractor": descriptor,
                "document_path": request.path,
                "repository": repository,
                "revision": {"kind": "commit", "commit_sha": revision, "dirty": False},
                "fidelity": "exact",
                "config_digests": [
                    {"path": k, "sha256": v} for k, v in sorted(self.config.items())
                ],
                "inventory": {
                    "presence": "absent" if request.path in self.missing else "present",
                    "finished": True,
                    "truncated": len(self.missing) > 256,
                    "missing_inputs": sorted(self.missing)[:256],
                    "diagnostics": sorted(self.diagnostics, key=canonical),
                },
                "entities": [self.entities[k] for k in sorted(self.entities)],
                "relationships": [self.links[k] for k in sorted(self.links)],
            }
        )
