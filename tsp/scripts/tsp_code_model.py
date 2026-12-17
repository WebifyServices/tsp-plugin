"""Preview a committed code model locally or submit its exact bytes to TSP."""

from __future__ import annotations

import argparse
from collections.abc import Callable
import gzip
import hashlib
import json
import os
import re
import sys
import tempfile
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path


sys.path.insert(0, str(Path(__file__).resolve().parent))
from code_model.model import FORMAT, MAX_RAW_BYTES, Facts, Request, canonical, unique
from code_model.snapshot import HelperError, Snapshot

MAX_DIAGNOSTIC_CHARS = 512
MAX_COMPRESSED_BYTES = 32 * 1024 * 1024
CODE_MODEL_SHARING_DISABLED_CODE = "CODE_MODEL_SHARING_DISABLED"
MAX_REPORTED_SKIPS = 6
_COMMIT_SHA_RE = re.compile(r"^(?:[0-9a-f]{40}|[0-9a-f]{64})$")
_DIGEST_HEX_RE = re.compile(r"^[0-9a-f]{64}$")
_REPOSITORY_SEGMENT_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
_PYTHON_PACKAGE_RE = re.compile(
    r"^[A-Za-z_][A-Za-z0-9_]*(?:\.[A-Za-z_][A-Za-z0-9_]*)*$"
)


@dataclass(frozen=True)
class UploadDirective:
    """Normalized instruction parsed from a prepare_upload response."""

    already_present: bool
    code_model_id: str
    upload_url: str | None = None
    wire_digest: str | None = None
    max_raw_bytes: int = MAX_RAW_BYTES
    max_compressed_bytes: int = MAX_COMPRESSED_BYTES


def validate_revision(revision: str) -> str:
    """Require an explicit full Git commit SHA."""
    normalized = revision.strip().lower()
    if not _COMMIT_SHA_RE.fullmatch(normalized):
        raise HelperError(
            "INVALID_REVISION",
            "Revision must be a full 40- or 64-character hexadecimal Git commit SHA.",
        )
    return normalized


def validate_document_path(document_path: str) -> str:
    """Require a safe repository-relative document path."""
    if not document_path or len(document_path) > 1024:
        raise HelperError(
            "INVALID_DOCUMENT_PATH",
            "Document path must be non-empty and at most 1024 characters.",
        )
    parts = document_path.split("/")
    if (
        document_path.startswith("/")
        or "\x00" in document_path
        or "\\" in document_path
        or "://" in document_path
        or (len(document_path) > 1 and document_path[1] == ":")
        or any(part in ("", ".", "..") for part in parts)
    ):
        raise HelperError(
            "INVALID_DOCUMENT_PATH",
            "Document path must be relative to the repository root, such as openapi.json.",
        )
    return document_path


def parse_repository(repository: str) -> dict[str, str]:
    """Split host/owner/name into the repository object prepare_upload takes."""
    text = repository.strip().removesuffix(".git")
    parts = text.split("/")
    if (
        "://" in text
        or len(parts) < 3
        or not all(_REPOSITORY_SEGMENT_RE.fullmatch(part) for part in parts)
        or any(part in (".", "..") for part in parts)
    ):
        raise HelperError(
            "INVALID_REPOSITORY",
            "Name the repository as host/owner/name, such as github.com/acme/api.",
        )
    return {"host": parts[0].lower(), "owner": "/".join(parts[1:-1]), "name": parts[-1]}


def validate_upload_url(upload_url: str) -> str:
    """Accept only http or https upload endpoints with a host."""
    parsed = urllib.parse.urlsplit(upload_url.strip())
    if (
        parsed.scheme not in ("http", "https")
        or not parsed.hostname
        or parsed.username is not None
    ):
        raise HelperError(
            "INVALID_UPLOAD_URL",
            "Upload URL must use http or https and include a host.",
        )
    return upload_url.strip()


def resolve_upload_path(upload_path: str, api_base: str | None) -> str:
    """Resolve prepare_upload's upload_path on the TSP API host it was prepared on."""
    if api_base is None:
        raise HelperError(
            "MISSING_API_BASE",
            "The prepare_upload response names a path; pass --api-base with the TSP API host that prepared it.",
        )
    base = urllib.parse.urlsplit(validate_upload_url(api_base))
    path = urllib.parse.urlsplit(upload_path.strip())
    if path.scheme or path.netloc or not path.path.startswith("/"):
        raise HelperError(
            "INVALID_UPLOAD_PATH",
            "The upload path must be a path on the TSP API host, such as /api/v1/code-models/uploads/cm_0123456789ab.",
        )
    return urllib.parse.urlunsplit(
        (base.scheme, base.netloc, path.path, path.query, "")
    )


def validate_python_manifest_path(document_path: str) -> str:
    """Require pyproject.toml at the repository root or inside a subdirectory."""
    validated = validate_document_path(document_path)
    if validated != "pyproject.toml" and not validated.endswith("/pyproject.toml"):
        raise HelperError(
            "INVALID_DOCUMENT_PATH",
            "Python public API extraction locates a project by pyproject.toml (such as pyproject.toml or sdk/python/pyproject.toml).",
        )
    return validated


def validate_python_packages(packages: tuple[str, ...]) -> tuple[str, ...]:
    """Validate optional Python import package names."""
    seen: list[str] = []
    for raw in packages:
        name = raw.strip()
        if not _PYTHON_PACKAGE_RE.fullmatch(name):
            raise HelperError(
                "INVALID_PACKAGE",
                f"Package {raw!r} must be a Python import name such as acme or acme.client.",
            )
        if name not in seen:
            seen.append(name)
    return tuple(seen)


def validate_tsconfig(document_path: str) -> str:
    """Accept one package tsconfig, never a command or a list of projects."""
    path = validate_document_path(document_path)
    if not re.fullmatch(r"tsconfig[^/]*\.json", Path(path).name):
        raise HelperError(
            "INVALID_DOCUMENT_PATH", "Use a tsconfig JSON file such as tsconfig.json."
        )
    return path


@dataclass(frozen=True)
class Reader:
    id: str
    kinds: tuple[str, ...]
    default_document: str
    validate: Callable[[str], str]
    extract: Callable[[Snapshot, Request], Facts]
    packages: bool = False
    version: str = "1"
    release: str = "1.0.0"

    def request(self, path: str | None, packages: tuple[str, ...]) -> Request:
        if packages and not self.packages:
            raise HelperError(
                "INVALID_PACKAGE", "Use --package only for Python checks."
            )
        return Request(
            self.validate(self.default_document if path is None else path),
            tuple(sorted(validate_python_packages(packages))),
        )

    def descriptor(self, request: Request) -> dict[str, object]:
        result: dict[str, object] = {
            "id": self.id,
            "version": self.version,
            "release": self.release,
        }
        if self.packages:
            result["packages"] = list(request.packages)
        return result


def read_api(snapshot: Snapshot, request: Request) -> Facts:
    from code_model.openapi import extract

    return extract(snapshot, request)


def read_python(snapshot: Snapshot, request: Request) -> Facts:
    from code_model.python_api import extract

    return extract(snapshot, request)


def read_typescript(snapshot: Snapshot, request: Request) -> Facts:
    from code_model.typescript import extract

    return extract(snapshot, request)


READERS = (
    Reader(
        "tsp/openapi",
        ("tsp/openapi-operation@1", "tsp/openapi-schema@1"),
        "openapi.json",
        validate_document_path,
        read_api,
    ),
    Reader(
        "tsp/python",
        ("tsp/python-public-api@1",),
        "pyproject.toml",
        validate_python_manifest_path,
        read_python,
        True,
    ),
    Reader(
        "tsp/typescript",
        ("tsp/typescript-public-api@1",),
        "tsconfig.json",
        validate_tsconfig,
        read_typescript,
    ),
)
EXTRACTORS = {reader.id: reader for reader in READERS}
CHECK_KIND_EXTRACTORS = {kind: reader.id for reader in READERS for kind in reader.kinds}


def preview(
    raw: bytes,
    output_path: Path,
    reader: Reader,
    request: Request,
    repository: dict[str, str],
    revision: str,
    plan_id: str | None,
    idempotency_key: str | None,
) -> dict[str, object]:
    model = json.loads(raw, object_pairs_hook=unique)
    expected = reader.descriptor(request)
    if reader.id == "tsp/typescript":
        compiler_version = model["extractor"]["compiler_version"]
        if (
            not isinstance(compiler_version, str)
            or not re.fullmatch(r"\d+\.\d+\.\d+", compiler_version)
            or int(compiler_version.split(".")[0]) < 5
        ):
            raise HelperError(
                "PAYLOAD_MISMATCH", "Extract again with TypeScript 5.0 or newer."
            )
        expected["compiler_version"] = compiler_version
    if (
        set(model)
        != {
            "format",
            "extractor",
            "repository",
            "revision",
            "fidelity",
            "config_digests",
            "inventory",
            "entities",
            "relationships",
            "document_path",
        }
        or model["format"] != FORMAT
        or model["revision"]["dirty"] is not False
        or model["extractor"] != expected
        or model["document_path"] != request.path
        or model["repository"] != repository
        or model["revision"]
        != {"kind": "commit", "commit_sha": revision, "dirty": False}
        or model["fidelity"] != "exact"
        or canonical(model) != raw
    ):
        raise HelperError(
            "PAYLOAD_MISMATCH",
            "Extract the selected document again at the landing commit with the current plugin.",
        )
    inventory = model["inventory"]
    if (
        set(inventory)
        != {"presence", "finished", "truncated", "missing_inputs", "diagnostics"}
        or inventory["presence"] not in ("present", "absent", "unknown")
        or not isinstance(inventory["finished"], bool)
        or not isinstance(inventory["truncated"], bool)
        or not isinstance(inventory["missing_inputs"], list)
        or not isinstance(inventory["diagnostics"], list)
        or len(inventory["diagnostics"]) > 256
        or len(inventory["missing_inputs"]) > 256
        or len(model["entities"]) > 250000
        or len(model["relationships"]) > 500000
    ):
        raise HelperError(
            "INVALID_EXTRACTION", "Check the model inventory and extract again."
        )
    diagnostics = inventory["diagnostics"]
    skips = [
        item["message"]
        for item in diagnostics
        if item["severity"] != "info" or item["code"] != "execution_note"
    ]
    limited = bool(
        skips
        or inventory["missing_inputs"]
        or inventory["truncated"]
        or not inventory["finished"]
    )
    presence = inventory["presence"]
    digest = hashlib.sha256(raw).hexdigest()
    key = (
        "v1:"
        + hashlib.sha256(canonical([plan_id, idempotency_key or digest])).hexdigest()
    )
    prepare = {
        "repository": repository,
        "document_path": request.path,
        "wire_digest": digest,
        "max_raw_bytes": len(raw),
        "skip_diagnostics": skips[:MAX_REPORTED_SKIPS],
        "diagnostics_truncated": len(skips) > MAX_REPORTED_SKIPS,
        "idempotency_key": key,
    }
    if plan_id:
        prepare["plan_id"] = plan_id
    return {
        "payload_path": str(output_path),
        "extractor": reader.id,
        "version": reader.version,
        "document_path": request.path,
        "revision": revision,
        "presence": presence,
        "coverage_status": "partial"
        if limited
        else "complete"
        if presence == "present"
        else "unknown",
        "skip_diagnostics": skips,
        "diagnostics": [item["message"] for item in diagnostics],
        "wire_digest": digest,
        "raw_bytes": len(raw),
        "idempotency_key": key,
        "prepare_upload_request": prepare,
    }


def extract_code_model(
    *,
    repo: Path,
    revision: str,
    document_path: str | None,
    output_path: Path,
    repository: str,
    check_kind: str | None = None,
    packages: tuple[str, ...] = (),
    plan_id: str | None = None,
    idempotency_key: str | None = None,
) -> dict[str, object]:
    revision = validate_revision(revision)
    ref = parse_repository(repository)
    reader = EXTRACTORS[CHECK_KIND_EXTRACTORS[check_kind or "tsp/openapi-operation@1"]]
    request = reader.request(document_path, packages)
    snapshot = Snapshot.open(repo, revision)
    if snapshot.regular(request.path) or reader.id == "tsp/typescript":
        facts = reader.extract(snapshot, request)
    else:
        facts = Facts()
        facts.missing.add(request.path)
        facts.warn(
            "missing_input",
            "The selected document is missing from this commit.",
            {"path": request.path},
        )
    raw = facts.encode(request, reader.descriptor(request), ref, revision)
    if len(gzip.compress(raw, mtime=0)) > MAX_COMPRESSED_BYTES:
        raise HelperError(
            "COMPRESSED_PAYLOAD_TOO_LARGE",
            "The compressed model exceeds the upload limit.",
        )
    summary = preview(
        raw, output_path, reader, request, ref, revision, plan_id, idempotency_key
    )
    summary["omitted_diagnostics"] = facts.omitted
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=output_path.parent, delete=False) as tmp:
        try:
            tmp.write(raw)
            tmp.close()
            os.replace(tmp.name, output_path)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    return summary


def _as_dict(value: object, label: str) -> dict[str, object]:
    if not isinstance(value, dict):
        raise HelperError("INVALID_EXTRACTION", f"Expected JSON object for {label}.")
    return value


def _optional_str(mapping: dict[str, object], *keys: str) -> str | None:
    for key in keys:
        value = mapping.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _optional_positive_int(mapping: dict[str, object], key: str, default: int) -> int:
    value = mapping.get(key)
    if value is None:
        return default
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise HelperError(
            "INVALID_PREPARE_RESPONSE", f"Expected positive integer for {key}."
        )
    return value


def _extract_refusal(mapping: dict[str, object]) -> tuple[str, str] | None:
    """Read a structured server refusal from MCP or REST error JSON."""
    error = mapping.get("error")
    if isinstance(error, dict):
        code = _optional_str(error, "code")
        message = _optional_str(error, "message")
        if code is not None and message is not None:
            return code, message
    code = _optional_str(mapping, "code")
    message = _optional_str(mapping, "message")
    if code is not None and message is not None:
        return code, message
    if mapping.get("isError") is True:
        content = mapping.get("content")
        if isinstance(content, list):
            for item in content:
                if not isinstance(item, dict):
                    continue
                text = _optional_str(item, "text")
                if text is None:
                    continue
                try:
                    nested = json.loads(text)
                except json.JSONDecodeError:
                    continue
                if isinstance(nested, dict):
                    found = _extract_refusal(nested)
                    if found is not None:
                        return found
    return None


def _parse_http_refusal(body_text: str) -> tuple[str, str] | None:
    try:
        parsed = json.loads(body_text)
    except json.JSONDecodeError:
        return None
    if not isinstance(parsed, dict):
        return None
    return _extract_refusal(parsed)


def parse_prepare_response(
    prepare_response: dict[str, object], api_base: str | None = None
) -> UploadDirective:
    """Interpret the JSON returned by tsp.code_model.prepare_upload."""
    refusal = _extract_refusal(prepare_response)
    if refusal is not None:
        raise HelperError(refusal[0], refusal[1])
    status = _optional_str(prepare_response, "status")
    code_model_id = _optional_str(prepare_response, "code_model_id")
    if code_model_id is None or not re.fullmatch(r"cm_[0-9a-f]{12}", code_model_id):
        raise HelperError(
            "INVALID_PREPARE_RESPONSE",
            "Update the TSP plugin and prepare the upload again to get a code_model_id.",
        )
    if status == "already_present":
        return UploadDirective(already_present=True, code_model_id=code_model_id)
    path = _optional_str(prepare_response, "upload_path")
    if (
        status != "upload_required"
        or path != f"/api/v1/code-models/uploads/{code_model_id}"
    ):
        raise HelperError(
            "INVALID_UPLOAD_PATH",
            "Update the TSP plugin and prepare the upload again. The path must match the reserved code_model_id.",
        )
    return UploadDirective(
        already_present=False,
        code_model_id=code_model_id,
        upload_url=resolve_upload_path(path, api_base),
        wire_digest=_optional_str(prepare_response, "wire_digest"),
        max_raw_bytes=min(
            _optional_positive_int(prepare_response, "max_raw_bytes", MAX_RAW_BYTES),
            MAX_RAW_BYTES,
        ),
        max_compressed_bytes=min(
            _optional_positive_int(
                prepare_response, "max_compressed_bytes", MAX_COMPRESSED_BYTES
            ),
            MAX_COMPRESSED_BYTES,
        ),
    )


def upload_payload(
    *,
    payload_path: Path,
    prepare_response: dict[str, object],
    expected_wire_digest: str | None = None,
    timeout_seconds: float = 60.0,
    api_base: str | None = None,
) -> dict[str, object]:
    """Deliver the exact extraction to its reserved receipt on the preparing host."""
    directive = parse_prepare_response(prepare_response, api_base)

    try:
        with payload_path.open("rb") as stream:
            payload_bytes = stream.read(MAX_RAW_BYTES + 1)
    except OSError as exc:
        raise HelperError(
            "PAYLOAD_READ_ERROR", f"Unable to read payload file: {exc}"
        ) from exc

    raw_bytes = len(payload_bytes)
    wire_digest = hashlib.sha256(payload_bytes).hexdigest()

    if expected_wire_digest is not None:
        normalized_expected = expected_wire_digest.strip().lower()
        if not _DIGEST_HEX_RE.fullmatch(normalized_expected):
            raise HelperError(
                "INVALID_DIGEST",
                "Expected wire digest must be a 64-character lowercase hexadecimal SHA-256.",
            )
        if normalized_expected != wire_digest:
            raise HelperError(
                "DIGEST_MISMATCH",
                f"Payload digest {wire_digest} did not match expected {normalized_expected}.",
            )

    if (
        directive.wire_digest is not None
        and directive.wire_digest.lower() != wire_digest
    ):
        raise HelperError(
            "DIGEST_MISMATCH",
            f"Payload digest {wire_digest} did not match prepare_upload digest {directive.wire_digest}.",
        )

    if directive.already_present:
        return {
            "status": "already_present",
            "uploaded": False,
            "code_model_id": directive.code_model_id,
            "wire_digest": wire_digest,
            "raw_bytes": raw_bytes,
        }

    assert directive.upload_url is not None
    if raw_bytes > directive.max_raw_bytes:
        raise HelperError(
            "PAYLOAD_TOO_LARGE",
            f"Payload ({raw_bytes} bytes) exceeds max_raw_bytes ({directive.max_raw_bytes}).",
        )

    compressed = gzip.compress(payload_bytes, mtime=0)
    compressed_bytes = len(compressed)
    if compressed_bytes > directive.max_compressed_bytes:
        raise HelperError(
            "COMPRESSED_PAYLOAD_TOO_LARGE",
            f"Compressed payload ({compressed_bytes} bytes) exceeds max_compressed_bytes ({directive.max_compressed_bytes}).",
        )

    request = urllib.request.Request(
        directive.upload_url,
        data=compressed,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Content-Encoding": "gzip",
            "Accept": "application/json",
            "Content-Length": str(compressed_bytes),
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            http_status = int(response.status)
            body_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace")
        refusal = _parse_http_refusal(body_text)
        if refusal is not None and refusal[0] == CODE_MODEL_SHARING_DISABLED_CODE:
            raise HelperError(refusal[0], refusal[1]) from exc
        raise HelperError(
            "UPLOAD_HTTP_ERROR",
            f"Upload failed with HTTP {exc.code}: {body_text[:MAX_DIAGNOSTIC_CHARS]}",
        ) from exc
    except urllib.error.URLError as exc:
        raise HelperError(
            "UPLOAD_NETWORK_ERROR",
            f"Upload request failed: {exc.reason}",
        ) from exc

    parsed_body: object
    try:
        parsed_body = json.loads(body_text) if body_text.strip() else {}
    except json.JSONDecodeError:
        parsed_body = {"raw": body_text[:MAX_DIAGNOSTIC_CHARS]}

    code_model_id: str | None = None
    if isinstance(parsed_body, dict):
        code_model_id = _optional_str(parsed_body, "code_model_id")

    if code_model_id != directive.code_model_id:
        raise HelperError(
            "INVALID_RECEIPT",
            "The returned receipt does not match the prepared code model.",
        )
    return {
        "status": "uploaded",
        "uploaded": True,
        "http_status": http_status,
        "code_model_id": code_model_id,
        "wire_digest": wire_digest,
        "raw_bytes": raw_bytes,
        "compressed_bytes": compressed_bytes,
    }


def _ci_idempotency_key(
    check_kind: str,
    landing_branch: str,
    document_path: str,
    revision: str,
    wire_digest: str,
    retry_key: str | None,
) -> str:
    if retry_key and retry_key.strip():
        return (
            "v1:ci:"
            + hashlib.sha256(f"{check_kind}\0{retry_key.strip()}".encode()).hexdigest()
        )
    material = f"{check_kind}\0{landing_branch}\0{document_path}\0{wire_digest}".encode(
        "utf-8"
    )
    tag = hashlib.sha256(material).hexdigest()[:16]
    return f"v1:ci:{revision}:{tag}"


def validate_landing_line_ref(ref: str, landing_branch: str) -> str:
    """Require an explicit ref naming the configured landing branch."""
    candidate = ref.strip()
    branch = landing_branch.strip()
    if branch.startswith("refs/heads/"):
        branch = branch.removeprefix("refs/heads/")
    if not branch:
        raise HelperError(
            "INVALID_BRANCH",
            "Landing branch must be a non-empty Git branch name, such as main.",
        )
    if candidate not in {branch, f"refs/heads/{branch}"}:
        raise HelperError(
            "NON_LANDING_BRANCH",
            f"Ref {candidate!r} is not the configured landing branch {branch!r}. "
            "CI drift accepts landing-branch commits only.",
        )
    return f"refs/heads/{branch}"


def prepare_ci_upload(
    *,
    api_base: str,
    ci_token: str,
    check_kind: str,
    plan_id: str,
    repository: dict[str, str],
    document_path: str,
    commit_sha: str,
    ref: str,
    wire_digest: str,
    raw_bytes: int,
    idempotency_key: str,
    skip_diagnostics: list[str],
    diagnostics_truncated: bool,
    timeout_seconds: float = 60.0,
) -> dict[str, object]:
    """Call TSP's CI prepare endpoint using a workspace-minted CI bearer token."""
    token = ci_token.strip()
    if not token:
        raise HelperError("MISSING_TOKEN", "CI bearer token must be non-empty.")
    prepare_url = resolve_upload_path("/api/v1/code-models/ci/prepare", api_base)
    payload_bytes = json.dumps(
        {
            "plan_id": plan_id.strip(),
            "check_kind": check_kind,
            "idempotency_key": idempotency_key,
            "repository": repository,
            "document_path": document_path,
            "commit_sha": commit_sha,
            "ref": ref,
            "wire_digest": wire_digest,
            "max_raw_bytes": raw_bytes,
            "skip_diagnostics": skip_diagnostics,
            "diagnostics_truncated": diagnostics_truncated,
        },
        ensure_ascii=False,
        separators=(",", ":"),
    ).encode("utf-8")
    request = urllib.request.Request(
        prepare_url,
        data=payload_bytes,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
            "Content-Length": str(len(payload_bytes)),
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            body_text = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body_text = exc.read().decode("utf-8", errors="replace")
        refusal = _parse_http_refusal(body_text)
        if refusal is not None:
            raise HelperError(refusal[0], refusal[1]) from exc
        raise HelperError(
            "PREPARE_HTTP_ERROR",
            f"CI prepare failed with HTTP {exc.code}: {body_text[:MAX_DIAGNOSTIC_CHARS]}",
        ) from exc
    except urllib.error.URLError as exc:
        raise HelperError(
            "PREPARE_NETWORK_ERROR",
            f"CI prepare request failed: {exc.reason}",
        ) from exc

    try:
        parsed = json.loads(body_text) if body_text.strip() else {}
    except json.JSONDecodeError as exc:
        raise HelperError(
            "INVALID_PREPARE_RESPONSE",
            f"CI prepare response was not valid JSON: {exc}",
        ) from exc
    return _as_dict(parsed, "prepare_response")


def _format_token_expiry_warning(
    prepare_response: dict[str, object],
) -> tuple[str | None, str | None]:
    token_expires_at = _optional_str(prepare_response, "token_expires_at")
    if prepare_response.get("token_expiring_soon") is not True:
        return token_expires_at, None
    if token_expires_at is not None:
        warning = (
            f"TSP CI token expires within 14 days (at {token_expires_at}). "
            "Mint a replacement CI token in workspace settings, confirm its first upload, "
            "and revoke the old token."
        )
    else:
        warning = (
            "TSP CI token expires within 14 days. "
            "Mint a replacement CI token in workspace settings, confirm its first upload, "
            "and revoke the old token."
        )
    return token_expires_at, warning


def _emit_ci_warning(message: str) -> None:
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::warning::{message}", file=sys.stderr)
    else:
        print(f"Warning: {message}", file=sys.stderr)


def run_ci_upload(
    *,
    repo: Path,
    revision: str,
    ref: str,
    landing_branch: str,
    check_kind: str,
    document_path: str | None,
    repository: str,
    plan_id: str,
    api_base: str,
    ci_token: str,
    payload: Path | None = None,
    idempotency_key: str | None = None,
    timeout_seconds: float = 60.0,
) -> dict[str, object]:
    """Extract a landing-branch commit and submit it to TSP via CI auth."""
    cleaned_plan_id = plan_id.strip()
    if not cleaned_plan_id:
        raise HelperError("MISSING_PLAN_ID", "Plan id must be non-empty.")
    if not ci_token.strip():
        raise HelperError("MISSING_TOKEN", "CI bearer token must be non-empty.")
    validated_api_base = validate_upload_url(api_base)
    normalized_ref = validate_landing_line_ref(ref, landing_branch)
    validated_revision = validate_revision(revision)
    repository_ref = parse_repository(repository)

    with tempfile.TemporaryDirectory(prefix="tsp-code-model-ci-") as tmp_dir:
        payload_path = Path(tmp_dir) / "extraction.json"
        if payload is None:
            extracted = extract_code_model(
                check_kind=check_kind,
                repo=repo,
                revision=validated_revision,
                document_path=document_path,
                output_path=payload_path,
                repository=repository,
                plan_id=cleaned_plan_id,
            )
        else:
            reader = EXTRACTORS[CHECK_KIND_EXTRACTORS[check_kind]]
            with payload.open("rb") as stream:
                raw = stream.read(MAX_RAW_BYTES + 1)
            if (
                len(raw) > MAX_RAW_BYTES
                or len(gzip.compress(raw)) > MAX_COMPRESSED_BYTES
            ):
                raise HelperError(
                    "PAYLOAD_TOO_LARGE", "The code model exceeds the upload limit."
                )
            extracted = preview(
                raw,
                payload,
                reader,
                reader.request(document_path, ()),
                repository_ref,
                validated_revision,
                cleaned_plan_id,
                None,
            )
            payload_path.write_bytes(raw)
        ci_key = _ci_idempotency_key(
            check_kind,
            normalized_ref.removeprefix("refs/heads/"),
            str(extracted["document_path"]),
            validated_revision,
            str(extracted["wire_digest"]),
            idempotency_key,
        )
        prepare_req = _as_dict(
            extracted.get("prepare_upload_request"), "prepare_upload_request"
        )
        raw_skips = prepare_req.get("skip_diagnostics")
        skip_list = (
            [str(item) for item in raw_skips] if isinstance(raw_skips, list) else []
        )
        raw_bytes = extracted["raw_bytes"]
        assert isinstance(raw_bytes, int)
        prepare_response = prepare_ci_upload(
            api_base=validated_api_base,
            ci_token=ci_token,
            check_kind=check_kind,
            plan_id=cleaned_plan_id,
            repository=repository_ref,
            document_path=str(extracted["document_path"]),
            commit_sha=validated_revision,
            ref=normalized_ref,
            wire_digest=str(extracted["wire_digest"]),
            raw_bytes=raw_bytes,
            idempotency_key=ci_key,
            skip_diagnostics=skip_list,
            diagnostics_truncated=bool(prepare_req.get("diagnostics_truncated")),
            timeout_seconds=timeout_seconds,
        )
        token_expires_at, token_expiry_warning = _format_token_expiry_warning(
            prepare_response
        )
        if token_expiry_warning is not None:
            _emit_ci_warning(token_expiry_warning)
        uploaded = upload_payload(
            payload_path=payload_path,
            prepare_response=prepare_response,
            expected_wire_digest=str(extracted["wire_digest"]),
            timeout_seconds=timeout_seconds,
            api_base=validated_api_base,
        )

    summary: dict[str, object] = {
        "status": uploaded["status"],
        "uploaded": uploaded["uploaded"],
        "code_model_id": uploaded["code_model_id"],
        "plan_id": cleaned_plan_id,
        "repository": repository,
        "document_path": extracted["document_path"],
        "revision": validated_revision,
        "ref": normalized_ref,
        "check_kind": check_kind,
        "presence": extracted["presence"],
        "coverage_status": extracted["coverage_status"],
        "wire_digest": extracted["wire_digest"],
        "raw_bytes": raw_bytes,
        "idempotency_key": ci_key,
    }
    if token_expires_at is not None:
        summary["token_expires_at"] = token_expires_at
    if token_expiry_warning is not None:
        summary["token_expiry_warning"] = token_expiry_warning
    return summary


def _read_json_source(source: str) -> dict[str, object]:
    try:
        raw_text = (
            sys.stdin.read()
            if source == "-"
            else Path(source).read_text(encoding="utf-8")
        )
    except OSError as exc:
        raise HelperError(
            "INPUT_READ_ERROR", f"Unable to read {source}: {exc}"
        ) from exc
    try:
        parsed = json.loads(raw_text)
    except json.JSONDecodeError as exc:
        raise HelperError(
            "INVALID_PREPARE_RESPONSE", f"Prepare response was not valid JSON: {exc}"
        ) from exc
    return _as_dict(parsed, "prepare_response")


def _resolve_cli_token(args: argparse.Namespace) -> str | None:
    if args.token is not None:
        return str(args.token)
    if args.token_env is not None:
        value = os.environ.get(str(args.token_env))
        if value is None or not value.strip():
            raise HelperError(
                "MISSING_TOKEN",
                f"Environment variable {args.token_env} is not set or empty.",
            )
        return value.strip()
    if args.token_file is not None:
        try:
            return Path(args.token_file).read_text(encoding="utf-8").strip()
        except OSError as exc:
            raise HelperError(
                "TOKEN_READ_ERROR", f"Unable to read token file: {exc}"
            ) from exc
    return None


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="tsp_code_model",
        description="Preview a code model at a Git commit or upload it to TSP.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    extract_parser = subparsers.add_parser(
        "extract", help="Save a local preview without uploading it."
    )
    extract_parser.add_argument(
        "--check-kind",
        choices=tuple(CHECK_KIND_EXTRACTORS),
        default="tsp/openapi-operation@1",
    )
    extract_parser.add_argument(
        "--repo",
        type=lambda path: Path(path).resolve(),
        default=".",
        help="Path inside the target Git repository (default: current directory).",
    )
    extract_parser.add_argument(
        "--revision",
        required=True,
        help="Full 40- or 64-character Git commit SHA to extract.",
    )
    extract_parser.add_argument(
        "--document",
        default=None,
        help="Repository-relative document or manifest path (for example openapi.json or pyproject.toml).",
    )
    extract_parser.add_argument(
        "--package",
        action="append",
        default=[],
        dest="packages",
        help="Python import package to extract (repeatable; python-public-api only).",
    )

    extract_parser.add_argument(
        "--repository",
        required=True,
        help="Repository holding the document, as host/owner/name (for example github.com/acme/api).",
    )
    extract_parser.add_argument(
        "--output",
        required=True,
        help="File path to write the uncompressed extraction JSON payload.",
    )
    extract_parser.add_argument(
        "--plan-id",
        default=None,
        help="Optional TSP plan id included in prepare_upload_request.",
    )
    extract_parser.add_argument(
        "--idempotency-key",
        default=None,
        help="Optional retry key; defaults to a deterministic key for document, revision, and digest.",
    )

    upload_parser = subparsers.add_parser(
        "upload",
        help="Send the exact file named by prepare_upload using its code_model_id.",
    )
    upload_parser.add_argument(
        "--payload",
        required=True,
        help="Path to the uncompressed extraction JSON file created by extract.",
    )
    target = upload_parser.add_mutually_exclusive_group()
    target.add_argument(
        "--code-model-id", help="Receipt ID returned by prepare_upload."
    )
    target.add_argument(
        "--prepare-response",
        help="Read the prepare_upload result as JSON from a file or '-' for stdin.",
    )
    upload_parser.add_argument(
        "--api-base",
        default=None,
        help="TSP API host that prepared the upload (for example https://tsp.example.com); its upload_path is resolved there.",
    )
    upload_parser.add_argument(
        "--expected-wire-digest",
        default=None,
        help="Optional SHA-256 hex digest to verify against the payload before upload.",
    )
    upload_parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="HTTP upload timeout in seconds (default: 60).",
    )

    ci_parser = subparsers.add_parser(
        "ci",
        help="Extract a landing-branch commit and upload it with a workspace CI token.",
    )
    ci_parser.add_argument(
        "--repo",
        type=lambda path: Path(path).resolve(),
        default=".",
        help="Path inside the target Git repository (default: current directory).",
    )
    ci_parser.add_argument(
        "--revision",
        default=os.environ.get("GITHUB_SHA"),
        help="Full 40- or 64-character Git commit SHA (default: GITHUB_SHA).",
    )
    ci_parser.add_argument(
        "--ref",
        default=os.environ.get("GITHUB_REF"),
        help="Git ref that triggered CI, such as refs/heads/main (default: GITHUB_REF).",
    )
    ci_parser.add_argument(
        "--landing-branch",
        default="main",
        help="Configured repository landing branch name (default: main).",
    )
    ci_parser.add_argument(
        "--check-kind",
        default="tsp/openapi-operation@1",
        choices=tuple(CHECK_KIND_EXTRACTORS),
        help="Run one CI step per check kind and document.",
    )
    ci_parser.add_argument(
        "--document",
        help="Repository-relative document path. Defaults to the selected extractor’s document.",
    )
    ci_parser.add_argument(
        "--repository",
        required=True,
        help="Repository holding the document, as host/owner/name (for example github.com/acme/api).",
    )
    ci_parser.add_argument(
        "--plan-id",
        required=True,
        help="TSP plan id that stores CI code models for this repository.",
    )
    ci_parser.add_argument(
        "--api-base",
        default=os.environ.get("TSP_API_BASE"),
        help="TSP API base URL (default: TSP_API_BASE).",
    )
    ci_parser.add_argument(
        "--token",
        default=None,
        help="Explicit workspace CI bearer token (prefer --token-env in CI).",
    )
    ci_parser.add_argument(
        "--token-env",
        default=None,
        help="Environment variable holding the CI token (default: TSP_CI_TOKEN when --token/--token-file are omitted).",
    )
    ci_parser.add_argument(
        "--token-file",
        default=None,
        help="File containing the workspace CI bearer token.",
    )
    ci_parser.add_argument(
        "--idempotency-key",
        default=None,
        help="Optional retry key scoped to the selected kind. Defaults to a deterministic CI key.",
    )
    ci_parser.add_argument(
        "--payload",
        type=Path,
        help="Submit the model saved by extract without running a reader.",
    )
    ci_parser.add_argument(
        "--timeout",
        type=float,
        default=60.0,
        help="HTTP request timeout in seconds (default: 60).",
    )
    return parser


def _resolve_ci_token(args: argparse.Namespace) -> str:
    token = _resolve_cli_token(args)
    if token is not None:
        return token
    default_env = "TSP_CI_TOKEN"
    value = os.environ.get(default_env)
    if value is None or not value.strip():
        raise HelperError(
            "MISSING_TOKEN",
            f"Set {default_env} or pass --token-env / --token-file with a workspace CI token.",
        )
    return value.strip()


def run(argv: list[str] | None = None) -> int:
    """Execute the CLI and write structured JSON to stdout or errors to stderr."""
    parser = _build_parser()
    args, unknown = parser.parse_known_args(argv)
    if args.command == "upload" and (
        unknown or not (args.prepare_response or args.code_model_id)
    ):
        parser.error("Update the TSP plugin and use upload with --code-model-id.")
    if unknown:
        parser.error("Unrecognized arguments.")
    try:
        if args.command == "extract":
            result = extract_code_model(
                repo=args.repo,
                revision=str(args.revision),
                document_path=str(args.document) if args.document is not None else None,
                output_path=Path(args.output),
                repository=str(args.repository),
                check_kind=(
                    str(args.check_kind) if args.check_kind is not None else None
                ),
                packages=tuple(str(item) for item in args.packages),
                plan_id=str(args.plan_id) if args.plan_id else None,
                idempotency_key=(
                    str(args.idempotency_key) if args.idempotency_key else None
                ),
            )
        elif args.command == "ci":
            if not args.revision:
                raise HelperError(
                    "MISSING_REVISION",
                    "Pass --revision or set GITHUB_SHA to the landing commit SHA.",
                )
            if not args.ref:
                raise HelperError(
                    "MISSING_REF",
                    "Pass --ref or set GITHUB_REF to the landing branch ref.",
                )
            if not args.api_base:
                raise HelperError(
                    "MISSING_API_BASE",
                    "Pass --api-base or set TSP_API_BASE to the TSP API host.",
                )
            result = run_ci_upload(
                repo=args.repo,
                revision=str(args.revision),
                ref=str(args.ref),
                landing_branch=str(args.landing_branch),
                document_path=args.document,
                check_kind=args.check_kind,
                repository=str(args.repository),
                plan_id=str(args.plan_id),
                api_base=str(args.api_base),
                ci_token=_resolve_ci_token(args),
                payload=args.payload,
                idempotency_key=(
                    str(args.idempotency_key) if args.idempotency_key else None
                ),
                timeout_seconds=float(args.timeout),
            )
        else:
            prepare_data = (
                _read_json_source(str(args.prepare_response))
                if args.prepare_response is not None
                else {
                    "status": "upload_required",
                    "code_model_id": args.code_model_id,
                    "upload_path": f"/api/v1/code-models/uploads/{args.code_model_id}",
                }
            )
            result = upload_payload(
                payload_path=Path(args.payload),
                prepare_response=prepare_data,
                expected_wire_digest=(
                    str(args.expected_wire_digest)
                    if args.expected_wire_digest
                    else None
                ),
                timeout_seconds=float(args.timeout),
                api_base=str(args.api_base) if args.api_base else None,
            )
    except (
        HelperError,
        OSError,
        ValueError,
        RecursionError,
        TypeError,
        KeyError,
    ) as error:
        exc = (
            error
            if isinstance(error, HelperError)
            else HelperError(
                "INVALID_INPUT",
                "Check the committed inputs and extract again with the current plugin.",
            )
        )
        print(
            json.dumps(
                {"error": {"code": exc.code, "message": exc.message}},
                ensure_ascii=False,
            ),
            file=sys.stderr,
        )
        return 1

    print(json.dumps(result, ensure_ascii=False))
    return 0


def main() -> None:
    raise SystemExit(run())


if __name__ == "__main__":
    main()
