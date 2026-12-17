"""Feed immutable source files to the local project's compiler in a separate process."""

import hashlib
import json
import os
import re
import shutil
from dataclasses import asdict
from pathlib import Path

from .dependency_lock import LOCKS, DependencyLock, verified_lock
from .model import Facts, Request, bounded_json, unique
from .snapshot import HelperError, Snapshot, bounded_command

SETUP = "Install Node.js 22 or newer and TypeScript 5.0 or newer in your project, or point TSP_TYPESCRIPT_HOME at an installed TypeScript directory."


def compiler(root: Path, document: Path) -> tuple[Path, str]:
    home = os.environ.get("TSP_TYPESCRIPT_HOME")
    if home:
        base = Path(home).resolve()
        candidates = [base, base / "typescript", base / "node_modules/typescript"]
    else:
        candidates = [
            root / path / "node_modules/typescript" for path in document.parents
        ]
    for folder in candidates:
        manifest = folder / "package.json"
        if not manifest.is_file():
            continue
        data = json.loads(manifest.read_bytes(), object_pairs_hook=unique)
        if data.get("name") != "typescript":
            continue
        version = data["version"]
        entry = folder / "lib/typescript.js"
        if (
            re.fullmatch(r"\d+\.\d+\.\d+", version)
            and int(version.split(".")[0]) >= 5
            and entry.is_file()
        ):
            return entry.resolve(), version
        break
    raise HelperError("MISSING_COMPILER", SETUP)


def selected_lock(
    root: Path,
    document: Path,
    blobs: dict[str, bytes],
    facts: Facts,
    entry: Path,
    version: str,
) -> DependencyLock | None:
    path = next(
        (
            folder / name
            for folder in document.parents
            for name in LOCKS
            if (folder / name).as_posix() in blobs
        ),
        None,
    )
    if path is None:
        return None
    key = path.as_posix()
    facts.config[key] = hashlib.sha256(blobs[key]).hexdigest()
    lock = verified_lock(root, path, blobs[key])
    if lock.manager == "npm" and not os.environ.get("TSP_TYPESCRIPT_HOME"):
        for parent in document.parents:
            if not parent.is_relative_to(path.parent):
                break
            installed = parent / "node_modules/typescript"
            if (root / installed / "lib/typescript.js").resolve() != entry:
                continue
            versions = lock.packages.get(installed.relative_to(path.parent).as_posix())
            if versions and version not in versions:
                raise HelperError(
                    "LOCK_MISMATCH",
                    "Reinstall TypeScript from the committed lock with scripts disabled.",
                )
            break
    return lock


def extract(snapshot: Snapshot, request: Request) -> Facts:
    node = shutil.which("node")
    if node is None:
        raise HelperError("MISSING_RUNTIME", SETUP)
    entry, version = compiler(snapshot.root, Path(request.path))
    facts = Facts(compiler_version=version)
    if not snapshot.regular(request.path):
        facts.missing.add(request.path)
        facts.warn(
            "missing_input",
            "The selected document is missing from this commit.",
            {"path": request.path},
        )
        return facts
    files = sorted(
        path
        for path in snapshot.entries
        if "node_modules" not in Path(path).parts
        and (
            path.endswith(
                (".ts", ".tsx", ".mts", ".cts", ".json", ".js", ".jsx", ".mjs", ".cjs")
            )
            or Path(path).name in LOCKS
        )
    )
    blobs = snapshot.read(files)
    lock = selected_lock(
        snapshot.root, Path(request.path), blobs, facts, entry, version
    )
    text = {
        path: blob.decode("utf-8-sig")
        for path, blob in blobs.items()
        if Path(path).name not in LOCKS
    }
    worker = Path(__file__).with_name("worker.cjs")
    payload = bounded_json(
        {
            "lock": asdict(lock) if lock else None,
            "compiler": str(entry),
            "version": version,
            "files": text,
            "blocked": sorted(snapshot.blocked),
            "config": request.path,
        }
    )
    raw = bounded_command(
        [node, "--max-old-space-size=1024", str(worker)],
        snapshot.root,
        payload,
        128 << 20,
    )
    result = json.loads(raw, object_pairs_hook=unique)
    if "error" in result:
        message = {
            "setup": SETUP,
            "config": "Choose a committed tsconfig with a named package and public entry points.",
        }.get(result["error"], "The TypeScript compiler could not read this project.")
        raise HelperError("TYPESCRIPT_FAILED", message)
    for path in result["configs"]:
        facts.config[path] = hashlib.sha256(blobs[path]).hexdigest()
    for item in result["entities"]:
        key = item.pop("id")
        facts.add(key, **item)
    for link in result["relationships"]:
        facts.link(
            link["kind"],
            link["from_id"],
            link["to_id"],
            derived=link["kind"] in ("references", "accepts", "returns"),
        )
    facts.omitted += result.get("omitted", 0)
    for diagnostic in result["diagnostics"]:
        facts.warn(diagnostic["code"], diagnostic["message"])
    return facts
