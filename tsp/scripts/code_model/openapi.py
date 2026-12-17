"""Read operation and schema inventories together, following only local JSON pointers."""

from __future__ import annotations

import re
from collections import Counter
from urllib.parse import quote, unquote

from .model import Facts, Link, Request
from .snapshot import HelperError, Snapshot
from .syntax import parse

METHODS = ("get", "put", "post", "delete", "options", "head", "patch", "trace")
COMPONENTS = {
    "schemas": "schema",
    "parameters": "parameter",
    "requestBodies": "request-body",
    "responses": "response",
}


class Document:
    def __init__(self, path: str, raw: bytes):
        self.path = path
        self.root, self.locations = parse(path, raw)
        self.facts = Facts()
        self.names: dict[int, str] = {}
        self.work = 0

    def at(self, obj: dict, key: str) -> dict[str, object]:
        return self.locations.get((id(obj), key), {"path": self.path})

    def mapping(self, obj: object) -> dict:
        if not isinstance(obj, dict):
            self.facts.warn("unsupported_syntax", "A declaration is not an object.")
            return {}
        return obj

    def pointer(self, ref: str) -> dict:
        if (
            not isinstance(ref, str)
            or not ref.startswith("#")
            or re.search(r"%(?![0-9A-Fa-f]{2})", ref)
        ):
            raise ValueError
        target = self.root
        path = unquote(ref[1:], errors="strict")
        if not path.startswith("/") or path.count("/") > 80:
            raise ValueError
        for part in path[1:].split("/"):
            if re.search("~(?![01])", part):
                raise ValueError
            token = part.replace("~1", "/").replace("~0", "~")
            if isinstance(target, list) and re.fullmatch("0|[1-9][0-9]*", token):
                target = target[int(token)]
            elif isinstance(target, dict):
                target = target[token]
            else:
                raise ValueError
        if not isinstance(target, dict):
            raise ValueError
        return target

    def resolve(self, obj: dict, *, path_item: bool = False) -> dict | None:
        seen: set[int] = set()
        first = None
        try:
            while "$ref" in obj:
                if id(obj) in seen or len(seen) >= 64:
                    raise ValueError
                seen.add(id(obj))
                if path_item and len(obj) > 1:
                    self.facts.warn(
                        "ambiguous_binding",
                        "A path item overrides a reference.",
                        self.at(obj, "$ref"),
                    )
                    return None
                obj = self.pointer(obj["$ref"])
                if first is None:
                    first = obj
            return obj if path_item else first
        except (KeyError, ValueError, IndexError, OverflowError):
            self.facts.warn(
                "unresolved_reference",
                "A reference could not be resolved inside this document.",
                self.at(obj, "$ref"),
            )
            return None

    def walk(
        self,
        obj: dict,
        owner: str,
        relation: Link = "references",
        status: str | None = None,
        depth: int = 0,
        location: str = "",
    ) -> None:
        self.work += 1
        if depth > 80 or self.work > 500000:
            raise HelperError(
                "INPUT_LIMIT", "Reduce the reference depth or document size."
            )
        if "$ref" in obj:
            target = self.resolve(obj)
            if target is not None:
                key = self.names.get(id(target))
                if key:
                    self.facts.link(relation, owner, key, derived=True, status=status)
                else:
                    self.walk(target, owner, relation, status, depth + 1, location)
        if any(k in obj for k in ("$dynamicRef", "$recursiveRef", "$id", "callbacks")):
            self.facts.warn(
                "incomplete_links", "Some references use unsupported resolution rules."
            )
        for field in (
            "schema",
            "items",
            "additionalProperties",
            "not",
            "if",
            "then",
            "else",
            "contains",
            "propertyNames",
            "unevaluatedProperties",
        ):
            child = obj.get(field)
            if child is not None and not isinstance(child, bool):
                self.walk(
                    self.mapping(child),
                    owner,
                    relation,
                    status,
                    depth + 1,
                    location + ":" + field,
                )
        for field in ("content", "patternProperties", "headers", "$defs", "encoding"):
            for token, child in self.mapping(obj.get(field, {})).items():
                self.walk(
                    self.mapping(child),
                    owner,
                    relation,
                    status,
                    depth + 1,
                    location + ":" + field + ":" + quote(token, safe=""),
                )
        for field in ("oneOf", "allOf", "anyOf", "prefixItems"):
            choices = obj.get(field, [])
            if not isinstance(choices, list):
                self.facts.warn(
                    "unsupported_syntax", "A schema composition is not an array."
                )
                continue
            for index, choice in enumerate(choices):
                child = self.mapping(choice)
                extends = (
                    field == "allOf"
                    and depth == 0
                    and self.facts.entities[owner]["kind"] == "schema"
                    and "$ref" in child
                    and obj.get("type", "object") == "object"
                )
                self.walk(
                    child,
                    owner,
                    "extends" if extends else relation,
                    status,
                    depth + 1,
                    location + f":{field}:{index}",
                )
        props = self.mapping(obj.get("properties", {}))
        for name, value in props.items():
            child = self.mapping(value)
            if depth and self.facts.entities[owner]["kind"] == "schema":
                self.facts.warn(
                    "incomplete_links",
                    "A nested schema has properties without a named owner.",
                    self.at(props, name),
                )
                self.walk(
                    child,
                    owner,
                    relation,
                    status,
                    depth + 1,
                    location + ":properties:" + quote(name, safe=""),
                )
                continue
            member = owner + " " + quote(name, safe="")
            if self.facts.entities[owner]["kind"] != "schema":
                member = owner + ":inline" + location + ":" + quote(name, safe="")
            prop = self.facts.add(
                member, "property", name, self.at(props, name), **display(child)
            )
            self.facts.link("contains", owner, prop)
            self.walk(child, prop, depth=depth + 1)
        values = obj.get("enum", [])
        if isinstance(values, list):
            for value in values:
                if not isinstance(value, (str, bool, int, float)) and value is not None:
                    self.facts.warn(
                        "unsupported_syntax", "An enum value is not a scalar."
                    )
                    continue
                label = str(value)
                child_id = self.facts.add(
                    owner + location + ":value:" + quote(label, safe=""),
                    "value",
                    label,
                    self.at(obj, "enum"),
                )
                self.facts.link("contains", owner, child_id)

    def parameters(self, owner: str, item: dict, op: dict) -> None:
        effective: dict[tuple[str, str], dict] = {}
        for source in (item, op):
            params = source.get("parameters", [])
            if not isinstance(params, list):
                self.facts.warn(
                    "unsupported_syntax", "The parameter list is not an array."
                )
                continue
            for raw in params:
                parameter = self.mapping(raw)
                if "$ref" in parameter:
                    target = self.resolve(parameter)
                    if target is None:
                        continue
                    parameter = target
                name, location = parameter.get("name"), parameter.get("in")
                if (
                    not isinstance(name, str)
                    or not name.strip()
                    or not isinstance(location, str)
                ):
                    if id(parameter) in self.names:
                        self.facts.link(
                            "references", owner, self.names[id(parameter)], derived=True
                        )
                    else:
                        self.facts.warn(
                            "unsupported_syntax", "A parameter has no name or location."
                        )
                    continue
                effective[location, name] = parameter
        for (location, name), parameter in effective.items():
            shared = self.names.get(id(parameter))
            if shared:
                self.facts.link("references", owner, shared, derived=True)
                continue
            key = self.facts.add(
                owner
                + ":parameter:"
                + quote(location, safe="")
                + ":"
                + quote(name, safe=""),
                "parameter",
                name,
                self.at(parameter, "name"),
            )
            self.facts.link("contains", owner, key)
            self.walk(parameter, key)

    def read(self) -> Facts:
        if not re.fullmatch(
            r"3\.[01]\.\d+", str(self.root.get("openapi", ""))
        ) or not any(k in self.root for k in ("paths", "components", "webhooks")):
            raise HelperError(
                "INVALID_DOCUMENT", "Choose an OpenAPI 3.0 or 3.1 document."
            )
        if "paths" in self.root and not isinstance(self.root["paths"], dict):
            raise HelperError("INVALID_DOCUMENT", "OpenAPI paths must be an object.")
        components = self.mapping(self.root.get("components", {}))
        declarations = []
        for section, kind in COMPONENTS.items():
            mapping = self.mapping(components.get(section, {}))
            for name, value in mapping.items():
                obj = self.mapping(value)
                key = self.facts.add(
                    kind + ":" + quote(name, safe=""),
                    kind,
                    name,
                    self.at(mapping, name),
                    **display(obj),
                )
                self.names[id(obj)] = key
                declarations.append((obj, key))
        for obj, key in declarations:
            self.walk(obj, key)
        operations = []
        for section, kind in (("paths", "operation"), ("webhooks", "webhook")):
            for path, value in self.mapping(self.root.get(section, {})).items():
                if path.startswith("x-"):
                    continue
                if kind == "operation" and not path.startswith("/"):
                    self.facts.warn(
                        "unsupported_syntax",
                        "An operation path must start with a slash.",
                    )
                    continue
                item = self.resolve(self.mapping(value), path_item=True)
                if item is None:
                    continue
                for verb in METHODS:
                    if verb in item:
                        op = self.mapping(item[verb])
                        operations.append((kind, path, item, verb, op))
        counts = Counter(o.get("operationId") for *_, o in operations)
        for kind, path, item, verb, op in operations:
            name = op.get("operationId")
            method = verb.upper()
            fields = {"method": method, "path": path}
            if isinstance(name, str) and name:
                fields["operation_id"] = name
            if "operation_id" in fields and counts[name] == 1:
                identifier = kind + ":" + quote(fields["operation_id"], safe="")
            else:
                identifier = f"{kind}-route:{method}:" + quote(path, safe="")
                if name:
                    self.facts.warn(
                        "ambiguous_binding", "Several operations share an operation ID."
                    )
            owner = self.facts.add(
                identifier, kind, method + " " + path, self.at(item, verb), **fields
            )
            self.parameters(owner, item, op)
            if "requestBody" in op:
                self.walk(
                    self.mapping(op["requestBody"]),
                    owner,
                    "accepts",
                    location=":requestBody",
                )
            for code, response in self.mapping(op.get("responses", {})).items():
                if not code.startswith("x-"):
                    self.walk(
                        self.mapping(response),
                        owner,
                        "returns",
                        code,
                        location=":responses:" + quote(code, safe=""),
                    )
        return self.facts


def display(obj: dict) -> dict[str, str]:
    kind = obj.get("type")
    return (
        {"signature": kind}
        if isinstance(kind, str)
        and kind
        in {"object", "array", "string", "number", "integer", "boolean", "null"}
        else {}
    )


def extract(snapshot: Snapshot, request: Request) -> Facts:
    return Document(request.path, snapshot.read([request.path])[request.path]).read()
