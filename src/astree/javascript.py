"""Optional first-party JavaScript syntax adapter."""

from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from typing import TYPE_CHECKING

from .structural import descendants

if TYPE_CHECKING:
    from parse_js import Diagnostic, Node, SourceType, Span, Token
    from parse_js.nodes import JSON

_CAMEL_WORD = re.compile(r"(?<!^)(?=[A-Z])")
_FIELDS = {
    "variable_declarator": {"name": "id", "value": "init"},
    "function_declaration": {"name": "id", "parameters": "params"},
    "function_expression": {"name": "id", "parameters": "params"},
    "arrow_function": {"parameters": "params"},
    "class_declaration": {"name": "id"},
    "call_expression": {"function": "callee"},
    "new_expression": {"constructor": "callee"},
    "expression_statement": {"value": "expression"},
}
_TYPES = {
    "ArrowFunctionExpression": "arrow_function",
    "BlockStatement": "statement_block",
    "ClassBody": "class_body",
    "Error": "ERROR",
    "PrivateIdentifier": "private_property_identifier",
}


@dataclass(frozen=True, slots=True)
class _Document:
    source: bytes
    diagnostics: tuple[Diagnostic, ...]
    comments: tuple[Token, ...]


class JavaScriptNode:
    """Astree view of an immutable JavaScript node with byte-oriented locations."""

    __slots__ = ("_children", "_document", "_fields", "_native", "_parent", "_type")

    def __init__(self, native: Node, document: _Document, parent: JavaScriptNode | None = None) -> None:
        self._native = native
        self._document = document
        self._parent = parent
        self._children: tuple[JavaScriptNode, ...] | None = None
        self._fields: dict[str, tuple[JavaScriptNode, ...]] = {}
        self._type = self._node_type()

    def _node_type(self) -> str:
        from parse_js import BigIntLiteral, Literal, RegExpLiteral, VariableDeclaration

        if isinstance(self.native, VariableDeclaration) and self.native.kind != "var":
            return "lexical_declaration"
        if isinstance(self.native, RegExpLiteral):
            return "regex"
        if isinstance(self.native, BigIntLiteral):
            return "number"
        if isinstance(self.native, Literal):
            value = self.native.value
            if value is None:
                return "null"
            if isinstance(value, bool):
                return "true" if value else "false"
            return "string" if isinstance(value, str) else "number"
        return _TYPES.get(self.kind) or _CAMEL_WORD.sub("_", self.kind).lower()

    @property
    def native(self) -> Node:
        return self._native

    @property
    def kind(self) -> str:
        """The native ESTree-style syntax name."""
        return self.native.type

    @property
    def type(self) -> str:
        """The Astree JavaScript syntax name."""
        return self._type

    @property
    def parent(self) -> JavaScriptNode | None:
        return self._parent

    @property
    def children(self) -> tuple[JavaScriptNode, ...]:
        if self._children is None:
            from parse_js import Node

            children = []
            for field, value in self.native.items():
                if isinstance(value, Node):
                    nodes = (value,)
                elif isinstance(value, tuple):
                    nodes = tuple(node for node in value if node is not None)
                else:
                    continue
                views = tuple(JavaScriptNode(node, self._document, self) for node in nodes)
                self._fields[field] = views
                children.extend(views)
            self._children = tuple(sorted(children, key=lambda child: child.start_byte))
        return self._children

    @property
    def named_children(self) -> tuple[JavaScriptNode, ...]:
        return self.children

    @property
    def child_count(self) -> int:
        return len(self.children)

    @property
    def named_child_count(self) -> int:
        return len(self.children)

    def child_by_field_name(self, name: str) -> JavaScriptNode | None:
        return next(iter(self.children_by_field_name(name)), None)

    def children_by_field_name(self, name: str) -> tuple[JavaScriptNode, ...]:
        _ = self.children
        return self._fields.get(_FIELDS.get(self.type, {}).get(name, name), ())

    @property
    def span(self) -> Span:
        return self.native.span

    @property
    def start_byte(self) -> int:
        return self.span.start.byte_offset

    @property
    def end_byte(self) -> int:
        return self.span.end.byte_offset

    @property
    def byte_range(self) -> tuple[int, int]:
        return self.start_byte, self.end_byte

    @property
    def start_point(self) -> tuple[int, int]:
        return self.span.start.line - 1, self.span.start.byte_column

    @property
    def end_point(self) -> tuple[int, int]:
        return self.span.end.line - 1, self.span.end.byte_column

    @property
    def text(self) -> bytes:
        return self._document.source[self.start_byte:self.end_byte]

    @property
    def diagnostics(self) -> tuple[Diagnostic, ...]:
        if self.parent is None:
            return self._document.diagnostics
        return tuple(item for item in self._document.diagnostics
                     if self.start_byte <= item.span.start.byte_offset <= self.end_byte)

    @property
    def comments(self) -> tuple[Token, ...]:
        if self.parent is None:
            return self._document.comments
        return tuple(item for item in self._document.comments
                     if self.start_byte <= item.span.start.byte_offset
                     and item.span.end.byte_offset <= self.end_byte)

    @property
    def has_error(self) -> bool:
        return self.is_error or bool(self.diagnostics)

    @property
    def is_error(self) -> bool:
        return self.kind == "Error"

    def descendants(self) -> Iterator[JavaScriptNode]:
        return descendants(self)

    def find_all(self, name: str) -> Iterator[JavaScriptNode]:
        """Visit descendants matching either syntax name."""
        return (node for node in self.descendants() if name in {node.kind, node.type})

    def to_estree(self) -> dict[str, JSON]:
        return self.native.to_estree()


def parse(source: str, *, mode: SourceType | None = None, filename: str = "<string>") -> JavaScriptNode:
    """Parse JavaScript using the optional ``astree[javascript]`` extra."""
    if not isinstance(source, str):
        raise TypeError("JavaScript input must be a string")
    try:
        from parse_js import Program, Source, SyntaxNode
        from parse_js import parse as analyze
    except ModuleNotFoundError as exc:
        if exc.name != "parse_js":
            raise
        raise ImportError("JavaScript parsing requires the optional astree[javascript] extra") from exc

    selected = "script" if mode is None else mode
    result = analyze(source, mode=selected, filename=filename, recover=True)
    if mode is None and result.diagnostics:
        module = analyze(source, mode="module", filename=filename, recover=True)
        if len(module.diagnostics) < len(result.diagnostics):
            selected, result = "module", module
    root = result.tree
    if root is None:
        errors = tuple(SyntaxNode(item.span, "Error", (("message", item.message),))
                       for item in result.diagnostics)
        root = Program(Source(source).span(0, len(source)), errors, selected)
    document = _Document(source.encode("utf-8", "surrogatepass"), result.diagnostics, result.comments)
    return JavaScriptNode(root, document)


__all__ = ["JavaScriptNode", "parse"]
