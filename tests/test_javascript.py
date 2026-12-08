"""Integration coverage for the optional first-party JavaScript adapter."""

import importlib.util
import json
import unittest

from astree import ancestors, walk
from astree.javascript import parse


@unittest.skipUnless(importlib.util.find_spec("parse_js"), "JavaScript extra is not installed")
class JavaScriptTests(unittest.TestCase):
    def test_byte_locations_parent_links_and_fields(self):
        source = "/*😀*/\r\nconst café = obj?.name;"
        tree = parse(source)
        declaration = tree.children[0]
        self.assertEqual((declaration.kind, declaration.type),
                         ("VariableDeclaration", "lexical_declaration"))
        variable = declaration.children[0]
        name = variable.child_by_field_name("name")
        self.assertEqual((name.text, name.start_point, name.end_point),
                         ("café".encode(), (1, 6), (1, 11)))
        self.assertEqual(source.encode()[slice(*name.byte_range)], name.text)
        self.assertEqual(list(ancestors(name)), [variable, declaration, tree])
        self.assertEqual([token.text for token in tree.comments], ["/*😀*/"])
        self.assertIs(name, variable.children[0])
        self.assertEqual(variable.child_by_field_name("value").kind, "ChainExpression")
        self.assertEqual(list(tree.find_all("VariableDeclaration")), [declaration])
        self.assertEqual(list(tree.find_all("lexical_declaration")), [declaration])
        json.dumps(tree.to_estree(), allow_nan=False)

    def test_mode_selection_and_diagnostic_recovery(self):
        self.assertEqual(parse("export const x = 1;").native.source_type, "module")
        self.assertTrue(parse("export const x = 1;", mode="script").has_error)
        tree = parse("const invalid = ;\nconst valid = 1;", filename="sample.js")
        self.assertTrue(tree.has_error)
        self.assertEqual(tree.diagnostics[0].span.start.line, 1)
        self.assertEqual([child.type for child in tree.children], ["ERROR", "lexical_declaration"])
        self.assertFalse(tree.children[-1].has_error)
        self.assertEqual(len([node for node in walk(tree) if node.is_error]), 1)

    def test_template_children_are_in_source_order(self):
        template = next(parse("`first${name}last`").find_all("TemplateLiteral"))
        self.assertEqual([child.text for child in template.children], [b"first", b"name", b"last"])

    def test_unrecoverable_error_has_program_root(self):
        tree = parse("let x; let x;")
        self.assertTrue(tree.has_error)
        self.assertEqual(tree.type, "program")
        self.assertEqual(tree.diagnostics[-1].code, "duplicate-binding")


class JavaScriptOptionalDependencyTests(unittest.TestCase):
    @unittest.skipIf(importlib.util.find_spec("parse_js"), "JavaScript extra is installed")
    def test_optional_extra_error(self):
        with self.assertRaisesRegex(ImportError, r"astree\[javascript\]"):
            parse("const value = 1;")
