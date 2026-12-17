"""Collect declaration shapes without evaluating annotations, decorators or defaults."""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import dataclass

Function = ast.FunctionDef | ast.AsyncFunctionDef
Annotation = Callable[[ast.expr | None], str | None]


def dotted(node: ast.expr) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return dotted(node.value) + "." + node.attr
    if isinstance(node, ast.Subscript):
        return dotted(node.value)
    if isinstance(node, ast.Call):
        return dotted(node.func)
    return ""


def decorators(node: Function | ast.ClassDef) -> set[str]:
    return {dotted(d).split(".")[-1] for d in node.decorator_list}


@dataclass(frozen=True)
class Parameter:
    name: str
    optional: bool
    variadic: bool
    passing: str
    annotation: ast.expr | None

    def wire(self, describe: Annotation) -> dict[str, object]:
        result: dict[str, object] = {
            "name": self.name,
            "optional": self.optional,
            "variadic": self.variadic,
            "passing": self.passing,
        }
        if text := describe(self.annotation):
            result["type"] = text
        return result


def parameters(node: Function, member: bool) -> tuple[list[Parameter], bool]:
    args = node.args
    ordered = [*args.posonlyargs, *args.args]
    skip = member and "staticmethod" not in decorators(node)
    result = []
    for index, arg in enumerate(ordered):
        if index == 0 and skip:
            continue
        result.append(
            Parameter(
                arg.arg,
                index >= len(ordered) - len(args.defaults),
                False,
                "positional_only"
                if index < len(args.posonlyargs)
                else "positional_or_keyword",
                arg.annotation,
            )
        )
    if args.vararg:
        result.append(
            Parameter(
                args.vararg.arg, True, True, "positional_only", args.vararg.annotation
            )
        )
    for arg, default in zip(args.kwonlyargs, args.kw_defaults, strict=True):
        result.append(
            Parameter(
                arg.arg, default is not None, False, "keyword_only", arg.annotation
            )
        )
    if args.kwarg:
        result.append(
            Parameter(args.kwarg.arg, True, True, "keyword_only", args.kwarg.annotation)
        )
    return result, not (skip and not ordered)


def options(node: ast.expr) -> dict[str, bool]:
    if not isinstance(node, ast.Call):
        return {}
    result = {}
    for kw in node.keywords:
        if kw.arg in ("default", "default_factory"):
            result["optional"] = True
        elif (
            kw.arg in ("init", "kw_only")
            and isinstance(kw.value, ast.Constant)
            and isinstance(kw.value.value, bool)
        ):
            result[kw.arg] = kw.value.value
        elif kw.arg in (None, "init", "kw_only"):
            raise ValueError
    return result


def generated(node: ast.ClassDef) -> tuple[list[Parameter] | None, bool]:
    decorator = next(
        (d for d in node.decorator_list if dotted(d).split(".")[-1] == "dataclass"),
        None,
    )
    if decorator is None:
        return None, True
    try:
        settings = options(decorator)
        if not settings.get("init", True):
            return None, True
        keyword = settings.get("kw_only", False)
        complete = not node.bases
        fields = []
        for declaration in node.body:
            if isinstance(
                declaration,
                (ast.If, ast.Try, ast.TryStar, ast.For, ast.With, ast.Match, ast.While),
            ):
                complete = False
            if not isinstance(declaration, ast.AnnAssign) or not isinstance(
                declaration.target, ast.Name
            ):
                continue
            annotation = declaration.annotation
            if isinstance(annotation, ast.Constant) and isinstance(
                annotation.value, str
            ):
                annotation = ast.parse(annotation.value, mode="eval").body
            name = dotted(annotation).split(".")[-1]
            if name == "KW_ONLY":
                keyword = True
                continue
            if name == "ClassVar":
                continue
            value = declaration.value
            if isinstance(value, ast.Call) and dotted(value).split(".")[-1] == "field":
                opts = options(value)
                if not opts.get("init", True):
                    continue
            else:
                opts = {"optional": value is not None}
            fields.append(
                Parameter(
                    declaration.target.id,
                    opts.get("optional", False),
                    False,
                    "keyword_only"
                    if opts.get("kw_only", keyword)
                    else "positional_or_keyword",
                    declaration.annotation,
                )
            )
        return sorted(fields, key=lambda f: f.passing == "keyword_only"), complete
    except (ValueError, SyntaxError):
        return [], False
