"""Normalize committed package locks for the TypeScript declaration reader."""

import json
import posixpath
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from .model import unique
from .snapshot import HelperError
from .syntax import parse

LOCKS = ("npm-shrinkwrap.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock")


@dataclass
class DependencyLock:
    directory: str
    manager: Literal["npm", "pnpm", "yarn", "unknown"]
    packages: dict[str, dict[str, str]] = field(default_factory=dict)
    workspaces: dict[str, str | None] = field(default_factory=dict)
    names: dict[str, str] = field(default_factory=dict)
    resolutions: dict[str, str] = field(default_factory=dict)
    specifiers: dict[str, str] = field(default_factory=dict)
    snapshots: dict[str, dict[str, str]] = field(default_factory=dict)
    importers: list[str] = field(default_factory=list)
    installed: dict[str, dict[str, str]] | None = None
    problem: str = ""

    def add(self, name: str, version: object, integrity: object) -> None:
        if name and isinstance(version, str) and version:
            self.packages.setdefault(name, {})[version] = (
                integrity if isinstance(integrity, str) else ""
            )


def yarn_entry(
    lock: DependencyLock,
    descriptors: list[str],
    name: str,
    version: str,
    integrity: str,
) -> None:
    if not name or not version:
        return
    lock.add(name, version, integrity)
    for descriptor in descriptors:
        lock.resolutions[descriptor] = f"{name}@{version}"


def classic(lock: DependencyLock, text: str) -> None:
    descriptors: list[str] = []
    name = version = integrity = ""
    for line in text.splitlines():
        if line and not line.startswith((" ", "#")) and line.endswith(":"):
            yarn_entry(lock, descriptors, name, version, integrity)
            descriptors = [part.strip('"') for part in line[:-1].split(", ")]
            match = re.match(r"((?:@[^/@]+/)?[^@]+)@", descriptors[0])
            name = match[1] if match else ""
            version = integrity = ""
        elif line.startswith("  version "):
            version = line.removeprefix("  version ").strip('"')
        elif line.startswith("  integrity "):
            integrity = line.removeprefix("  integrity ").strip('"')
    yarn_entry(lock, descriptors, name, version, integrity)


def dependencies(package: dict) -> dict[str, str]:
    return {
        name: version
        for group in ("dependencies", "optionalDependencies")
        if isinstance(values := package.get(group), dict)
        for name, version in values.items()
        if isinstance(version, str)
    }


def pnpm_workspaces(lock: DependencyLock, entries: dict) -> None:
    importers = entries.get("importers", {".": entries})
    if not isinstance(importers, dict):
        return
    lock.importers = list(importers)
    for directory, importer in importers.items():
        if not isinstance(importer, dict):
            continue
        for group in ("dependencies", "devDependencies", "optionalDependencies"):
            dependencies = importer.get(group)
            if not isinstance(dependencies, dict):
                continue
            for name, spec in dependencies.items():
                version = (
                    spec.get("version", spec.get("specifier"))
                    if isinstance(spec, dict)
                    else spec
                )
                if not isinstance(version, str):
                    continue
                protocol, _, target = version.partition(":")
                location = posixpath.normpath(
                    posixpath.join(directory, "node_modules", name)
                )
                if (
                    protocol == "workspace"
                    and "/" not in target
                    and target not in (".", "..")
                ):
                    lock.workspaces[location] = None
                elif protocol in ("link", "workspace"):
                    lock.workspaces[location] = posixpath.join(directory, target)
                else:
                    lock.resolutions[location] = version
                    specs = importer.get("specifiers")
                    selector = (
                        spec.get("specifier")
                        if isinstance(spec, dict)
                        else specs.get(name)
                        if isinstance(specs, dict)
                        else None
                    )
                    if isinstance(selector, str):
                        lock.specifiers[location] = selector


def read_lock(path: Path, raw: bytes) -> DependencyLock:
    directory = path.parent.as_posix()
    if path.suffix == ".json":
        lock = DependencyLock(directory, "npm")
        data = json.loads(raw, object_pairs_hook=unique)
        packages = data.get("packages") if isinstance(data, dict) else None
        if isinstance(packages, dict):
            for location, package in packages.items():
                if isinstance(package, dict):
                    target = package.get("resolved")
                    if package.get("link") is True and isinstance(target, str):
                        lock.workspaces[location] = target
                    else:
                        if isinstance(package.get("name"), str):
                            lock.names[location] = package["name"]
                        lock.add(
                            location, package.get("version"), package.get("integrity")
                        )
        return lock
    if path.name == "yarn.lock":
        lock = DependencyLock(directory, "yarn")
        text = raw.decode("utf-8-sig")
        if not re.search(r"^__metadata:", text, re.MULTILINE):
            classic(lock, text)
            return lock
        entries, _ = parse(path.name, raw)
        for descriptors, package in entries.items():
            if not isinstance(package, dict):
                continue
            resolution = package.get("resolution")
            if not isinstance(resolution, str):
                continue
            if "@workspace:" in resolution:
                name, target = resolution.split("@workspace:", 1)
                lock.workspaces[f"node_modules/{name}"] = target
                for dependency, spec in dependencies(package).items():
                    if spec.startswith("npm:"):
                        location = posixpath.normpath(
                            posixpath.join(target, "node_modules", dependency)
                        )
                        lock.specifiers[location] = spec
            elif "@npm:" in resolution:
                name, version = resolution.split("@npm:", 1)
                if version == package.get("version"):
                    yarn_entry(
                        lock,
                        descriptors.split(", "),
                        name,
                        version,
                        package.get("checksum", ""),
                    )
                    lock.snapshots[f"{name}@{version}"] = dependencies(package)
        return lock
    lock = DependencyLock(directory, "pnpm")
    entries, _ = parse(path.name, raw)
    pnpm_workspaces(lock, entries)
    packages = entries.get("packages")
    snapshots = entries.get("snapshots", packages)
    if isinstance(snapshots, dict):
        lock.snapshots = {
            key.lstrip("/"): dependencies(package)
            for key, package in snapshots.items()
            if isinstance(package, dict)
        }
    if isinstance(packages, dict):
        for key, package in packages.items():
            spec = key.lstrip("/").split("(", 1)[0]
            name, _, version = spec.rpartition("@")
            if not name:
                name, _, version = spec.rpartition("/")
            resolution = (
                package.get("resolution") if isinstance(package, dict) else None
            )
            integrity = (
                resolution.get("integrity") if isinstance(resolution, dict) else None
            )
            lock.add(name, version.split("_", 1)[0], integrity)
    return lock


def verified_lock(root: Path, path: Path, blob: bytes) -> DependencyLock:
    actual = root / path
    try:
        lock = read_lock(path, blob)
    except (ValueError, RecursionError, HelperError):
        return DependencyLock(
            path.parent.as_posix(), "unknown", problem="invalid lockfile"
        )
    try:
        if (
            actual.resolve() != actual
            or not actual.is_file()
            or actual.stat().st_size != len(blob)
            or actual.read_bytes() != blob
        ):
            lock.problem = "working lockfile differs from this commit"
        elif lock.manager == "pnpm":
            local = actual.parent / "node_modules/.pnpm/lock.yaml"
            if local.exists():
                lock.installed = {}
                if (
                    local.is_file()
                    and local.resolve() == local
                    and local.stat().st_size <= 32 << 20
                ):
                    lock.installed = read_lock(path, local.read_bytes()).packages
    except (OSError, RuntimeError, ValueError):
        lock.problem = "could not read the installed lockfile"
    return lock
