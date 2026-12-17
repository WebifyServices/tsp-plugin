"""Static Python import roots, ordered from explicit scope to manifest to discovery."""

import re
import tomllib
from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import PurePosixPath

from .model import Facts, Request
from .snapshot import Snapshot, HelperError


def configured(tool: dict) -> list[tuple[str, str]]:
    setuptools = tool.get("setuptools", {})
    directories = setuptools.get("package-dir", {})
    packages = setuptools.get("packages")
    if packages is not None and not isinstance(packages, (list, dict)):
        raise ValueError
    if isinstance(packages, list):
        return [
            (
                directories.get(
                    name,
                    "/".join(
                        filter(None, (directories.get("", ""), name.replace(".", "/")))
                    ),
                ),
                name,
            )
            for name in packages
        ]
    if isinstance(packages, dict):
        find = packages["find"]
        if not isinstance(find, dict) or find.keys() - {"where", "include"}:
            raise ValueError
        for options in find.values():
            if (
                not isinstance(options, list)
                or not options
                or not all(isinstance(value, str) for value in options)
            ):
                raise ValueError
        return [(base, "") for base in find.get("where", [""])]
    if directories:
        return [(path, name) for name, path in directories.items()]
    hatch = tool.get("hatch", {}).get("build", {})
    paths = (
        hatch.get("targets", {})
        .get("wheel", {})
        .get("packages", hatch.get("packages", []))
    )
    if paths:
        return [(path, PurePosixPath(path).name) for path in paths]
    poetry = tool.get("poetry", {}).get("packages", [])
    if poetry:
        return [
            (
                (PurePosixPath(item.get("from", "")) / item["include"]).as_posix(),
                item["include"].replace("/", "."),
            )
            for item in poetry
        ]
    flit = tool.get("flit", {}).get("module", {}).get("name")
    uv = tool.get("uv", {}).get("build-backend", {})
    maturin = tool.get("maturin", {})
    if name := flit or uv.get("module-name") or maturin.get("module-name"):
        base = uv.get("module-root", maturin.get("python-source"))
        return [
            ((PurePosixPath(where) / n.replace(".", "/")).as_posix(), n)
            for n in ([name] if isinstance(name, str) else name)
            for where in ([base] if base is not None else ["src", ""])
        ]
    pdm = tool.get("pdm", {}).get("build", {})
    if pdm.get("includes"):
        return [(path, PurePosixPath(path).name) for path in pdm["includes"]]
    if (
        base := pdm.get("package-dir")
        or maturin.get("python-source")
        or uv.get("module-root")
    ):
        return [(base, "")]
    return []


@dataclass(frozen=True)
class Discovery:
    files: dict[str, str]
    directories: dict[str, str]
    complete: set[str]


def discover(snapshot: Snapshot, request: Request, facts: Facts) -> Discovery:
    manifest = tomllib.loads(snapshot.read([request.path])[request.path].decode())
    tool = manifest.get("tool", {})
    prefix = request.path.removesuffix("pyproject.toml")
    paths = {
        path.removeprefix(prefix): path
        for path in snapshot.entries
        if path.startswith(prefix) and path.endswith((".py", ".pyi"))
    }
    if len(paths) > 20000:
        raise HelperError("INPUT_LIMIT", "Choose a smaller package tree.")
    understood = True
    include = ["*"]
    try:
        roots = configured(tool)
        packages = tool.get("setuptools", {}).get("packages")
        if isinstance(packages, dict):
            include = packages["find"].get("include", ["*"])
    except (ValueError, KeyError, TypeError, AttributeError):
        facts.warn("unsupported_syntax", "Some package settings could not be read.")
        roots = []
        understood = False
    if not roots:
        project = manifest.get("project", {}).get("name") or tool.get("poetry", {}).get(
            "name", ""
        )
        name = re.sub(r"[-.]+", "_", project).lower()
        roots = [
            (base + name, name)
            for base in ("src/", "")
            if name
            and any(
                p.startswith(base + name + "/")
                or p in (base + name + ".py", base + name + ".pyi")
                for p in paths
            )
        ]
        if not roots or request.packages:
            roots = [("src", ""), ("", "")]
    paths.update(
        (path.removeprefix(prefix), path)
        for path in snapshot.blocked
        if path.startswith(prefix)
    )
    if len(roots) * len(paths) > 2000000:
        raise HelperError("INPUT_LIMIT", "Choose a smaller package scope.")
    modules: dict[str, str] = {}
    directories: dict[str, str] = {}
    incomplete: set[str] = set()
    ambiguous: set[str] = set()
    for raw, name in sorted(roots):
        root = PurePosixPath(raw)
        if root.is_absolute() or ".." in root.parts or "*" in raw or "\\" in raw:
            raise HelperError(
                "UNSAFE_INPUT", "Use literal repository-relative package paths."
            )
        base = "" if raw in ("", ".") else root.as_posix()
        for path, full in sorted(paths.items()):
            suffix = path.rsplit(".", 1)[0] if path.endswith((".py", ".pyi")) else path
            if base and suffix != base and not suffix.startswith(base + "/"):
                continue
            if (
                not base
                and not name
                and suffix.startswith("src/")
                and ("src", "") in roots
            ):
                continue
            tail = suffix.removeprefix(base).strip("/").split("/")
            initializer = tail[-1] == "__init__"
            if initializer:
                tail.pop()
            parts = list(filter(None, [*name.split("."), *tail]))
            module = ".".join(parts)
            if request.packages and not any(
                module == pkg
                or module.startswith(pkg + ".")
                or (full in snapshot.blocked and pkg.startswith(module + "."))
                for pkg in request.packages
            ):
                continue
            if full in snapshot.blocked:
                incomplete.update(".".join(parts[:i]) for i in range(1, len(parts) + 1))
                facts.warn(
                    "incomplete_links",
                    "The package tree contains a link or submodule.",
                    {"path": full},
                )
                continue
            if not parts or any(
                not part.isidentifier()
                or part.startswith("_")
                or part in ("test", "tests", "setup", "conftest")
                or part.startswith("test_")
                for part in parts
            ):
                continue
            package = module if initializer else module.rpartition(".")[0]
            if not any(fnmatchcase(package, pattern) for pattern in include):
                incomplete.add(package.rpartition(".")[0])
                continue
            if package and (
                not request.packages
                or any(
                    package == pkg or package.startswith(pkg + ".")
                    for pkg in request.packages
                )
            ):
                directory = full.rpartition("/")[0]
                if directories.setdefault(package, directory) != directory:
                    incomplete.add(package)
            prior = modules.get(module)
            if prior and prior.rsplit(".", 1)[0] != full.rsplit(".", 1)[0]:
                ambiguous.add(module)
            elif not prior or full.endswith(".pyi"):
                modules[module] = full
    for module in ambiguous:
        modules.pop(module, None)
        directories.pop(module, None)
        incomplete.add(module.rpartition(".")[0])
        facts.warn("ambiguous_binding", "Several files define the same module.")
    for pkg in request.packages:
        if not any(name == pkg or name.startswith(pkg + ".") for name in modules):
            facts.warn("missing_input", "A requested package could not be located.")
    if not modules:
        facts.warn(
            "missing_input",
            "No public Python modules were found. Specify a package with --package.",
        )
    complete = set(directories) - incomplete if understood else set()
    return Discovery(modules, directories, complete)
