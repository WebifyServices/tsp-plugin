"""Compose syntax nodes without constructing YAML objects or applying implicit YAML types."""

import json
import sys
from pathlib import Path

from .model import unique
from .snapshot import HelperError

sys.path.insert(0, str(Path(__file__).with_name("parser.zip")))
from tsp_yaml.composer import Composer
from tsp_yaml.error import YAMLError
from tsp_yaml.nodes import MappingNode, Node, ScalarNode, SequenceNode
from tsp_yaml.parser import Parser
from tsp_yaml.reader import Reader
from tsp_yaml.resolver import BaseResolver
from tsp_yaml.scanner import Scanner


class Syntax(Reader, Scanner, Parser, Composer, BaseResolver):
    def __init__(self, text: str) -> None:
        Reader.__init__(self, text)
        Scanner.__init__(self)
        Parser.__init__(self)
        Composer.__init__(self)
        BaseResolver.__init__(self)


def parse(
    path: str, raw: bytes
) -> tuple[dict, dict[tuple[int, str], dict[str, object]]]:
    locations = {}
    remaining = 500000
    volume = 64 << 20

    def visit(node: Node, depth: int = 0) -> object:
        nonlocal remaining, volume
        remaining -= 1
        if depth > 80 or remaining < 0 or volume < 0:
            raise HelperError(
                "INPUT_LIMIT", "Reduce the document depth or alias expansion."
            )
        prefix = "tag:yaml.org,2002:"
        if isinstance(node, MappingNode) and node.tag == prefix + "map":
            result: dict[str, object] = {}
            for key, value in node.value:
                if (
                    not isinstance(key, ScalarNode)
                    or key.tag != prefix + "str"
                    or key.value in result
                    or (key.value == "<<" and not key.style)
                ):
                    raise ValueError
                volume -= len(key.value)
                locations[id(result), key.value] = {
                    "path": path,
                    "line": key.start_mark.line + 1,
                    "column": key.start_mark.column + 1,
                }
                result[key.value] = visit(value, depth + 1)
            return result
        if isinstance(node, SequenceNode) and node.tag == prefix + "seq":
            return [visit(child, depth + 1) for child in node.value]
        if isinstance(node, ScalarNode) and node.tag == prefix + "str":
            volume -= len(node.value)
            if not node.style and node.value in ("true", "false", "null"):
                return json.loads(node.value)
            return node.value
        raise ValueError

    try:
        text = raw.decode("utf-8-sig")
        if path.lower().endswith(".json"):
            json.loads(
                text,
                object_pairs_hook=unique,
                parse_constant=lambda _: float("invalid"),
            )
            text = text.replace("\t", " ")
        root = visit(Syntax(text).get_single_node())
        if not isinstance(root, dict):
            raise ValueError
        return root, locations
    except (YAMLError, ValueError, RecursionError, AttributeError) as exc:
        raise HelperError(
            "INVALID_DOCUMENT",
            "Use a valid OpenAPI JSON or YAML object without duplicate keys, custom tags or merge keys.",
        ) from exc
