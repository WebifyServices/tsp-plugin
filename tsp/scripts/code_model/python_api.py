"""Index declarations first, then resolve public bindings, base classes and annotations."""

from __future__ import annotations

import ast
import builtins

from .model import Facts, Request, Link, identity
from .snapshot import Snapshot, HelperError
from .packages import discover
from .python_modules import Module, assigned_names, conditional_names
from .python_signatures import Parameter, decorators, dotted, generated, parameters


class Index:
    def __init__(self, modules: dict[str, Module], facts: Facts):
        self.modules = modules
        self.facts = facts
        self.ids: dict[str, str] = {}
        self.aliases: dict[str, set[str]] = {}
        self.work = 0

    def resolve(self, path: str) -> str | None:
        for _ in range(64):
            self.work += 1
            if self.work > 2000000 or len(path) > 4096 or path.count(".") > 100:
                raise HelperError(
                    "INPUT_LIMIT", "Reduce the Python import graph or select a package."
                )
            parts = path.split(".")
            for i in range(len(parts) - 1, 0, -1):
                module = self.modules.get(".".join(parts[:i]))
                if not module:
                    continue
                name = parts[i]
                if name in module.ambiguous:
                    return None
                if name in module.definitions:
                    return path if i == len(parts) - 1 else None
                if target := module.imports.get(name):
                    path = ".".join([target, *parts[i + 1 :]])
                    break
                return None
            else:
                return None
        return None

    def module_paths(self) -> dict[str, set[str]]:
        paths = {name: {name} for name in self.modules}
        pending: list[tuple[str, str, tuple[str, ...]]] = [
            (name, name, (name,)) for name in self.modules
        ]
        while pending:
            canonical, prefix, chain = pending.pop()
            module = self.modules[canonical]
            for name, target in module.imports.items():
                if (
                    target not in paths
                    or not module.exported(name)
                    or name in module.ambiguous
                ):
                    continue
                alias = prefix + "." + name
                if alias in paths[target]:
                    continue
                if len(paths[target]) >= 256 or len(alias) > 512 or target in chain:
                    self.facts.warn(
                        "incomplete_links",
                        "A module alias is cyclic or exceeds the public path limits.",
                        module.source(),
                    )
                    continue
                paths[target].add(alias)
                pending.append((target, alias, (*chain, target)))
        return paths

    def bind(self) -> None:
        module_paths = self.module_paths()
        for module in self.modules.values():
            prefixes = module_paths[module.name]
            parent, _, declared_name = module.name.rpartition(".")
            key = self.facts.add(
                "python:" + module.name,
                "module",
                module.name,
                module.source(),
                paths=sorted(prefixes),
                inventory_complete=module.complete,
                package_complete=module.package_complete,
                uncertain_names=sorted(filter(module.exported, module.ambiguous))
                if module.complete
                else [],
                declared_name=declared_name,
            )
            if parent in self.modules:
                self.facts.link(
                    "contains", identity("python:" + parent), key, derived=True
                )
            names = (
                module.public
                if module.public is not None
                else set(module.definitions) | set(module.imports)
            )
            for name in sorted(names - module.ambiguous):
                if not module.exported(name) or not name.isidentifier():
                    continue
                public = module.name + "." + name
                path = self.resolve(public)
                if path:
                    self.aliases.setdefault(path, set()).update(
                        prefix + "." + name for prefix in prefixes
                    )
                elif module.imports.get(name) not in self.modules and (
                    public not in self.modules or name in module.imports
                ):
                    export = self.facts.add(
                        "python:"
                        + (
                            module.name + ":" + name
                            if public in self.modules
                            else public
                        ),
                        "export",
                        name,
                        module.source(),
                        paths=sorted(prefix + "." + name for prefix in prefixes),
                        declared_name=name,
                    )
                    self.facts.link("contains", key, export)
                    if name not in module.imports:
                        self.facts.warn(
                            "unresolved_reference",
                            "A public export has no known declaration.",
                            module.source(),
                        )
        for path, aliases in sorted(self.aliases.items()):
            best = min(aliases, key=lambda n: (len(n), n))
            if best in self.modules:
                prefix, _, name = best.rpartition(".")
                best = prefix + ":" + name
            self.ids[path] = identity("python:" + best)

    def declaration(
        self,
        module: Module,
        path: str,
        nodes: list[ast.stmt],
        owner: str,
        names: list[str],
        member: bool = False,
    ) -> None:
        node = nodes[0]
        name = path.split(".")[-1]
        key = self.ids.get(path, identity(owner + "." + name))
        source = module.source(node)
        details: dict[str, object] = {"paths": sorted(names), "declared_name": name}

        association_owner = key

        def associate(expr: ast.expr | None, kind: Link) -> str | None:
            if expr is None:
                return None

            def scan(item: ast.expr, depth: int = 0) -> str:
                if depth > 32:
                    raise ValueError
                if isinstance(item, (ast.Name, ast.Attribute)):
                    text = dotted(item)
                    resolved = self.resolve(module.name + "." + text)
                    if resolved in self.ids:
                        self.facts.link(
                            kind, association_owner, self.ids[resolved], derived=True
                        )
                    elif resolved or (
                        text.split(".")[0] not in vars(builtins)
                        and module.imports.get(text.split(".")[0], "").split(".")[0]
                        not in {
                            "typing",
                            "collections",
                            "dataclasses",
                            "enum",
                            "typing_extensions",
                        }
                    ):
                        self.facts.warn(
                            "incomplete_links",
                            "A type refers to a declaration outside the public surface.",
                            source,
                        )
                    return text
                if isinstance(item, ast.Subscript):
                    base = scan(item.value, depth + 1)
                    origin = module.imports.get(base, base).split(".")[-1]
                    if origin == "Literal":
                        return base + "[...]"
                    sub = item.slice
                    if origin == "Annotated" and isinstance(sub, ast.Tuple):
                        sub = sub.elts[0]
                    return base + "[" + scan(sub, depth + 1) + "]"
                if isinstance(item, (ast.Tuple, ast.List)):
                    return ", ".join(scan(e, depth + 1) for e in item.elts)
                if isinstance(item, ast.BinOp) and isinstance(item.op, ast.BitOr):
                    return (
                        scan(item.left, depth + 1) + " | " + scan(item.right, depth + 1)
                    )
                if isinstance(item, ast.Constant):
                    if isinstance(item.value, str):
                        annotation = ast.parse(item.value, mode="eval").body
                        for part in ast.walk(annotation):
                            if (
                                isinstance(part, ast.Name)
                                and part.id not in vars(builtins)
                                and part.id not in module.imports
                                and part.id not in module.definitions
                                and part.id not in module.ambiguous
                            ):
                                raise ValueError
                        return scan(annotation, depth + 1)
                    if item.value is None:
                        return "None"
                    if item.value is Ellipsis:
                        return "..."
                raise ValueError

            try:
                return scan(expr)[:512]
            except (ValueError, SyntaxError):
                self.facts.warn(
                    "incomplete_links",
                    "A type annotation could not be resolved.",
                    source,
                )
                return None

        def signature(
            params: list[Parameter], returns: ast.expr | None
        ) -> dict[str, object]:
            result: dict[str, object] = {
                "parameters": [
                    p.wire(lambda a: associate(a, "accepts")) for p in params
                ]
            }
            if text := associate(returns, "returns"):
                result["returns"] = text
            return result

        if isinstance(node, ast.ClassDef):
            kind = (
                "enum"
                if any(
                    dotted(b).split(".")[-1]
                    in ("Enum", "IntEnum", "StrEnum", "Flag", "IntFlag")
                    for b in node.bases
                )
                else "class"
            )
            bases = []
            for base in node.bases:
                target = self.resolve(module.name + "." + dotted(base))
                if target in self.ids:
                    bases.append({"kind": "local", "entity_id": self.ids[target]})
                    self.facts.link("extends", key, self.ids[target])
                elif dotted(base) == "object":
                    bases.append({"kind": "object"})
                else:
                    bases.append({"kind": "unresolved"})
                    if dotted(base) not in (
                        "Enum",
                        "Exception",
                        "IntEnum",
                        "Flag",
                        "IntFlag",
                        "StrEnum",
                    ):
                        self.facts.warn(
                            "unresolved_reference",
                            "A base class is unresolved.",
                            source,
                        )
            children: dict[str, list[ast.stmt]] = {}
            shadowed: set[str] = set()
            for child in node.body:
                if isinstance(
                    child, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                ) and (
                    not child.name.startswith("_")
                    or child.name in ("__init__", "__new__")
                ):
                    children.setdefault(child.name, []).append(child)
                elif isinstance(child, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                    for overwritten in assigned_names(child).intersection(
                        set(children) | {"__init__", "__new__"}
                    ):
                        children.pop(overwritten, None)
                        shadowed.add(overwritten)
                elif isinstance(
                    child,
                    (
                        ast.If,
                        ast.Try,
                        ast.TryStar,
                        ast.For,
                        ast.With,
                        ast.Match,
                        ast.While,
                    ),
                ):
                    for overwritten in conditional_names(child).intersection(
                        {"__init__", "__new__"}
                    ):
                        children.pop(overwritten, None)
                        shadowed.add(overwritten)
                    self.facts.warn(
                        "ambiguous_binding",
                        "A class has conditional declarations.",
                        source,
                    )
            if shadowed:
                self.facts.warn(
                    "ambiguous_binding",
                    "Couldn’t tell how some class members are defined.",
                    source,
                )
            opaque = bool(
                shadowed.intersection({"__init__", "__new__"})
                or node.keywords
                or "__new__" in children
                or decorators(node) - {"dataclass", "final", "unique"}
                or len(nodes) > 1
            )
            if opaque:
                self.facts.warn(
                    "incomplete_signature",
                    "The class constructor cannot be determined statically.",
                    source,
                )
            details.update(
                bases=bases, opaque_constructor=opaque, signature="class " + name
            )
            for child_name, group in children.items():
                self.declaration(
                    module,
                    path + "." + child_name,
                    group,
                    key,
                    [n + "." + child_name for n in names],
                    True,
                )
            if "__init__" not in children and "__init__" not in shadowed:
                fields, complete = generated(node)
                if fields is not None:
                    init = identity(key + ".__init__")
                    association_owner = init
                    if not complete:
                        self.facts.warn(
                            "incomplete_signature",
                            "Some generated constructor fields are unknown.",
                            source,
                        )
                    self.facts.add(
                        init,
                        "method",
                        "__init__",
                        source,
                        declared_name="__init__",
                        paths=[n + ".__init__" for n in names],
                        generated_dataclass=True,
                        signatures=[signature(fields, None)],
                        signature_status="complete" if complete else "partial",
                    )
                    self.facts.link("contains", key, init)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            kind = "method" if member else "function"
            functions = [
                n
                for n in nodes
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
            ]
            overloads = [n for n in functions if "overload" in decorators(n)]
            if member and "property" in decorators(node):
                kind = "property"
                if text := associate(node.returns, "references"):
                    details["signature"] = name + ": " + text
            else:
                signatures = []
                complete = bool(overloads or len(nodes) == 1) and all(
                    not decorators(fn)
                    - {
                        "overload",
                        "staticmethod",
                        "classmethod",
                        "abstractmethod",
                        "final",
                        "override",
                    }
                    for fn in functions
                )
                for fn in overloads or functions:
                    params, known = parameters(fn, member)
                    complete = complete and known
                    signatures.append(signature(params, fn.returns))
                if not complete:
                    self.facts.warn(
                        "incomplete_signature",
                        "The callable signature may be incomplete.",
                        source,
                    )
                details.update(
                    signatures=signatures,
                    signature_status="complete" if complete else "partial",
                )
                if name == "__init__":
                    details["generated_dataclass"] = False
                details["signature"] = (
                    ("async " if isinstance(node, ast.AsyncFunctionDef) else "")
                    + "def "
                    + name
                    + "("
                    + ", ".join(p.name + ("=..." if p.optional else "") for p in params)
                    + ")"
                )
        else:
            kind = "type"
            if isinstance(node, ast.AnnAssign):
                associate(node.value, "references")
        self.facts.add(key, kind, name, source, **details)
        self.facts.link("contains", owner, key)


def extract(snapshot: Snapshot, request: Request) -> Facts:
    facts = Facts()
    discovery = discover(snapshot, request, facts)
    paths = discovery.files
    blobs = snapshot.read(sorted(paths.values())) if paths else {}
    modules: dict[str, Module] = {}
    for name, path in sorted(paths.items()):
        module = Module(
            name,
            path,
            package_complete=name in discovery.complete
            and path.rsplit("/", 1)[-1] in {"__init__.py", "__init__.pyi"},
        )
        modules[name] = module
        try:
            module.collect(ast.parse(blobs[path]).body, facts)
        except (SyntaxError, ValueError, RecursionError):
            module.complete = False
            facts.warn(
                "parse_failure", "A module could not be parsed.", module.source()
            )
    for name in sorted(discovery.directories.keys() - paths.keys()):
        parent, _, child = name.rpartition(".")
        package = modules.get(parent)
        complete = name in discovery.complete and (
            package is None
            or (
                package.complete
                and package.package_complete
                and child not in package.ambiguous
                and child not in package.definitions
                and package.imports.get(child, name) == name
            )
        )
        modules[name] = Module(
            name,
            discovery.directories[name] or request.path,
            complete=complete,
            package_complete=complete,
        )
    index = Index(modules, facts)
    index.bind()
    for path, aliases in sorted(index.aliases.items()):
        module_name, _, name = path.rpartition(".")
        module = modules[module_name]
        index.declaration(
            module,
            path,
            module.definitions[name],
            identity("python:" + module_name),
            sorted(aliases),
        )
    return facts
