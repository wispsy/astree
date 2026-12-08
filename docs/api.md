# astree API Reference

`astree` provides shared structural traversal plus specialized HTML, JSON,
Markdown, Python, and optional JavaScript adapters. Python 3.14+ is required.

## 1. Shared Structural Protocol

The top-level helpers are intentionally small and do not require one universal
node representation:

- `walk(node, include_root=True)`: depth-first preorder traversal.
- `descendants(node)`: traversal excluding the receiver.
- `ancestors(node, include_self=False)`: nearest parent first.
- `transform(node, visit)`: post-order transformation for supported adapters.

HTML nodes expose `children` and `parent`; Python nodes are standard `ast.AST`
instances; JSON and Markdown nodes provide immutable adapter-specific models.

## 2. Document & Node Model

### `Document`

Constructed via:
- `Document.from_html(html: str, **limits) -> Document`: Convenience factory parsing the full HTML string.
- Or via `DocumentParser`.

#### Methods & Properties
- `title: str | None`: Returns the text of the `<title>` tag, if present.
- `text: str`: Normalized text across all descendants (excluding script/style/comments).
- `get_text(separator: str = '', strip: bool = False) -> str`: Concatenates text nodes with a separator and optional whitespace stripping.
- `select(selector: str) -> list[Node]`: Queries descendant elements using CSS selectors in document order.
- `select_one(selector: str) -> Node | None`: Returns the first matching element, or `None`.
- `find(tag: str | None = None, attrs: Mapping[str, Any] | None = None, **kwargs) -> Node | None`: Searches for matching descendant element.
- `find_all(tag: str | None = None, attrs: Mapping[str, Any] | None = None, **kwargs) -> list[Node]`: Finds all matching descendant elements.
- `descendants() -> Iterator[Node]`: Iterates over all descendant nodes in depth-first preorder.

### `Node`

Represents a DOM node.
- `kind`: One of `document`, `element`, `text`, `comment`, `declaration`, or `processing_instruction`.
- `tag: str | None`: Tag name for elements (e.g. `'div'`, `'a'`).
- `attrs: Mapping[str, str | None]`: Read-only attributes dictionary.
- `parent: Node | None`: Parent node.
- `children: tuple[Node, ...]`: Direct child nodes.
- `data: str`: Text content for text/comment/declaration nodes.

## 3. JSON, Markdown, Python, and JavaScript

### JSON

`astree.json.parse` returns a `JsonNode` whose `value`, `kind`, `key`, `parent`,
and `children` retain JSON's object/array/value semantics. `dumps` serializes
the root value.

### Markdown

`astree.markdown.parse` returns a `MarkdownNode` tree for headings, paragraphs,
lists, and fenced code blocks. Each node includes `start_line` and `end_line`
source spans; it is deliberately not a full CommonMark implementation.

### Python

`astree.python.parse` is `ast.parse`, so callers retain the complete standard
library AST API and can use `ast.walk`, `ast.NodeTransformer`, or astree's
shared helpers.

### JavaScript

Install `astree[javascript]` to enable the first-party `parse-js` adapter.

```python
from astree import walk
from astree.javascript import parse

tree = parse("export const café = config?.name;", mode="module")
declaration = next(node for node in walk(tree) if node.type == "lexical_declaration")
binding = declaration.children[0].child_by_field_name("name")
assert binding.text == "café".encode()
assert binding.parent.type == "variable_declarator"
```

`parse(source, mode=None, filename="<string>")` tries script mode first and
selects module mode when it produces fewer diagnostics. Use an explicit
`mode="script"` or `mode="module"` when the file type is known. Invalid input
returns a program view with `has_error`, structured `diagnostics` and, where
recovery can resume, subsequent statements.

Views expose `children`, `parent`, byte ranges, zero-based byte points and
UTF-8 `text`. `span` exposes the parser's additional coordinate systems.
`find_all` accepts familiar Astree names such as `lexical_declaration` and
native names such as `VariableDeclaration`. `native` exposes the typed parser
node, `comments` exposes source trivia and `to_estree()` serializes the tree.

This adapter exposes semantic children. Code that previously used concrete
punctuation nodes, Tree-sitter query objects, cursor APIs or incremental edits
must migrate to the Astree or native parser APIs. See the
[parse-js compatibility report](https://github.com/wispsy/parse-js/blob/main/docs/compatibility.md)
for syntax coverage and known early-error gaps.

## 4. Streaming Parsers & Collectors

### `DocumentParser`

Subclasses `html.parser.HTMLParser`. Incrementally feeds HTML chunks.

```python
parser = DocumentParser(max_depth=512, max_nodes=50_000, max_chars=10_000_000)
parser.feed(chunk)
parser.close()
doc = parser.document
```

### `LinkCollector`

Streaming anchor tag extractor:
```python
collector = LinkCollector(base_url='https://example.com/', collect=True, on_link=callback)
collector.feed(chunk)
collector.close()
for link in collector.links:
    print(link.url, link.text)
```

### `TextCollector`

Streaming text extractor ignoring non-visible tags:
```python
collector = TextCollector()
collector.feed(chunk)
collector.close()
print(collector.text)
```

## 5. Structured Record Extraction

Extracts typed dictionaries or dataclass records from HTML elements:

```python
from astree import Document, Field, extract_all

doc = Document.from_html(html)
records = extract_all(doc, 'article.item', {
    'id': Field(attribute='data-id', convert=int),
    'title': Field('h2'),
    'link': Field('a', attribute='href'),
    'tags': Field('span.tag', many=True),
})
```

- `Field(selector=None, attribute=None, default=..., required=True, many=False, convert=None)`: Defines how a record field is extracted from a scoped element.
- `extract(node, schema, factory=dict)`: Extracts a single record from a node.
- `extract_all(node, row_selector, schema, factory=dict)`: Scopes and extracts records for all elements matching `row_selector`.
- `ExtractionError`: Raised when extraction fails due to missing required fields, cardinality mismatch, or conversion errors.
