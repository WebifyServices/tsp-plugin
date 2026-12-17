"""Track module-level bindings separately from signature and relationship discovery."""

from __future__ import annotations

import ast
from dataclasses import dataclass, field

from .model import Facts
from .python_signatures import decorators, dotted


def literal_exports(value: ast.expr | None) -> set[str] | None:
    if not isinstance(value, (ast.List, ast.Tuple)):
        return None
    names: set[str] = set()
    for item in value.elts:
        if not isinstance(item, ast.Constant) or not isinstance(item.value, str):
            return None
        names.add(item.value)
    return names


def assigned_names(stmt: ast.Assign | ast.AnnAssign | ast.AugAssign) -> set[str]:
    if stmt.value is None:
        return set()
    targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
    return {
        node.id
        for target in targets
        for node in ast.walk(target)
        if isinstance(node, ast.Name) and isinstance(node.ctx, ast.Store)
    }


def expression_effects(stmt: ast.stmt) -> set[str]:
    names: set[str] = set()
    pending: list[ast.AST] = [stmt]
    while pending:
        node = pending.pop()
        if isinstance(node, ast.NamedExpr):
            names.add(node.target.id)
        elif isinstance(node, ast.Call):
            function = dotted(node.func)
            if function in {"globals", "locals", "vars", "exec", "setattr", "delattr"}:
                names.add("*")
            elif function.startswith(("__all__.", "__path__.")):
                names.add(function.partition(".")[0])
        elif isinstance(node, (ast.Attribute, ast.Subscript)) and isinstance(
            node.ctx, (ast.Store, ast.Del)
        ):
            target = dotted(node.value)
            if target in {"__all__", "__path__"}:
                names.add(target)
            elif target == "sys.modules":
                names.add("*")
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
        ):
            pending.extend(
                child
                for child in ast.iter_child_nodes(node)
                if not isinstance(child, ast.stmt) and child is not node.body
            )
        else:
            pending.extend(ast.iter_child_nodes(node))
    return names


def conditional_names(stmt: ast.stmt) -> set[str]:
    names: set[str] = set()
    pending: list[ast.AST] = [stmt]
    while pending:
        node = pending.pop()
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            names.add(node.name)
            continue
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            names.add(node.id)
        elif isinstance(node, ast.alias):
            names.add(node.asname or node.name.split(".")[0])
        elif (
            isinstance(node, (ast.MatchAs, ast.MatchStar, ast.ExceptHandler))
            and node.name
        ):
            names.add(node.name)
        elif isinstance(node, ast.MatchMapping) and node.rest:
            names.add(node.rest)
        pending.extend(ast.iter_child_nodes(node))
    return names


@dataclass
class Module:
    name: str
    path: str
    complete: bool = True
    package_complete: bool = False
    public: set[str] | None = None
    imports: dict[str, str] = field(default_factory=dict)
    definitions: dict[str, list[ast.stmt]] = field(default_factory=dict)
    ambiguous: set[str] = field(default_factory=set)

    def source(self, node: ast.AST | None = None) -> dict[str, object]:
        result: dict[str, object] = {"path": self.path}
        if node and hasattr(node, "lineno"):
            result["line"] = node.lineno
        return result

    def exported(self, name: str) -> bool:
        return (
            name in self.public if self.public is not None else not name.startswith("_")
        )

    def collect(self, body: list[ast.stmt], facts: Facts) -> None:
        for stmt in body:
            self.ambiguous.update(expression_effects(stmt))
            if isinstance(stmt, (ast.Import, ast.ImportFrom)):
                prefix = ""
                if isinstance(stmt, ast.ImportFrom):
                    package = self.name.split(".")
                    if not self.path.rsplit("/", 1)[-1].startswith("__init__."):
                        package.pop()
                    if stmt.level > len(package):
                        self.ambiguous.update(conditional_names(stmt))
                        facts.warn(
                            "unresolved_reference",
                            "A relative import leaves the package.",
                            self.source(stmt),
                        )
                        continue
                    prefix = ".".join(
                        filter(
                            None,
                            [
                                *(
                                    package[: len(package) + 1 - stmt.level]
                                    if stmt.level
                                    else []
                                ),
                                stmt.module,
                            ],
                        )
                    )
                for alias in stmt.names:
                    name = alias.asname or alias.name.split(".")[0]
                    if name == "*":
                        self.complete = False
                        facts.warn(
                            "unsupported_syntax",
                            "A wildcard import limits export discovery.",
                            self.source(stmt),
                        )
                        continue
                    import_path = ".".join(filter(None, [prefix, alias.name]))
                    if isinstance(stmt, ast.Import) and not alias.asname:
                        import_path = name
                    if (
                        name in self.imports
                        and self.imports[name] != import_path
                        or name in self.definitions
                    ):
                        self.ambiguous.add(name)
                    self.imports[name] = import_path
            elif isinstance(
                stmt, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
            ):
                if stmt.name in self.imports:
                    self.ambiguous.add(stmt.name)
                self.definitions.setdefault(stmt.name, []).append(stmt)
            elif isinstance(stmt, (ast.Assign, ast.AnnAssign, ast.AugAssign)):
                rebound = assigned_names(stmt)
                self.ambiguous.update(rebound.intersection(self.definitions))
                self.ambiguous.update(rebound.intersection(self.imports))
                targets = (
                    stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
                )
                self.ambiguous.update(
                    rebound.difference(
                        target.id for target in targets if isinstance(target, ast.Name)
                    )
                )
                for target in targets:
                    if not isinstance(target, ast.Name) or stmt.value is None:
                        continue
                    if target.id == "__all__":
                        names = literal_exports(stmt.value)
                        if names is not None and (
                            not isinstance(stmt, ast.AugAssign)
                            or (
                                isinstance(stmt.op, ast.Add) and self.public is not None
                            )
                        ):
                            if (
                                isinstance(stmt, ast.AugAssign)
                                and self.public is not None
                            ):
                                self.public.update(names)
                            else:
                                self.public = names
                        else:
                            self.complete = False
                            facts.warn(
                                "unsupported_syntax",
                                "The public export list is computed.",
                                self.source(stmt),
                            )
                    elif target.id in self.ambiguous:
                        continue
                    elif isinstance(
                        stmt.value, (ast.Name, ast.Attribute)
                    ) and not isinstance(stmt, ast.AugAssign):
                        self.imports[target.id] = self.name + "." + dotted(stmt.value)
                    elif isinstance(stmt, ast.AnnAssign) and dotted(
                        stmt.annotation
                    ).endswith("TypeAlias"):
                        self.definitions[target.id] = [stmt]
                    else:
                        self.ambiguous.add(target.id)
            else:
                self.ambiguous.update(conditional_names(stmt))
        for name, group in self.definitions.items():
            if len(group) > 1 and not all(
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
                and "overload" in decorators(node)
                for node in group[:-1]
            ):
                self.ambiguous.add(name)
        if (
            "__path__" in self.ambiguous
            or "__path__" in self.imports
            or "__path__" in self.definitions
        ):
            self.package_complete = False
        if "__getattr__" in self.definitions or "__getattr__" in self.imports:
            self.complete = False
            facts.warn(
                "unsupported_syntax",
                "The module provides dynamic attributes.",
                self.source(),
            )
        if "__all__" in self.imports or "__all__" in self.definitions:
            self.ambiguous.add("__all__")
        if (
            self.ambiguous.intersection({"*", "__all__", "__getattr__"})
            or len(self.ambiguous) > 256
            or any(
                not n.isascii() or not n.isidentifier() or len(n) > 512
                for n in self.ambiguous
            )
        ):
            self.complete = False
        if self.ambiguous:
            facts.warn(
                "ambiguous_binding",
                "Couldn’t tell how some Python names are defined.",
                self.source(),
            )
