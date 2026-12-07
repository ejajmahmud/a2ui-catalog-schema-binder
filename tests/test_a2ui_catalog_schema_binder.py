import contextlib
import io
import json
import os
import tempfile
import unittest
from a2ui_catalog_schema_binder import (
    A2UiBindingError,
    A2UiCatalog,
    A2UiCatalogBinder,
    resolve_json_pointer,
)
from a2ui_catalog_schema_binder.cli import main


class TestA2UiCatalogSchemaBinder(unittest.TestCase):
    def test_valid_surface_and_bound_values(self):
        surface = {
            "surfaceId": "profile-card",
            "root": "card-1",
            "components": [
                {"id": "card-1", "component": {"Card": {"child": "col-1", "elevation": 3}}},
                {"id": "col-1", "component": {"Column": {"children": ["txt-1", "badge-1"], "gap": 8}}},
                {"id": "txt-1", "component": {"Text": {"text": {"path": "/user/name"}, "usageHint": "h1"}}},
                {"id": "badge-1", "component": {"Badge": {"label": {"literalString": "Pro"}, "tone": "info"}}},
            ],
            "dataModel": {"user": {"name": "Ada Lovelace"}},
        }
        res = A2UiCatalogBinder.default().bind_surface(surface)
        self.assertTrue(res.valid)
        self.assertEqual(res.node_count, 4)
        self.assertEqual(res.max_depth, 3)
        self.assertEqual(res.resolved_bindings["txt-1.text"], "Ada Lovelace")
        self.assertEqual(res.bound_components["badge-1"]["Badge"]["label"], "Pro")

    def test_rfc6901_pointer_escaping_and_array_index(self):
        doc = {"a/b": {"c~d": ["zero", {"item": 42}]}}
        self.assertEqual(resolve_json_pointer(doc, "/a~1b/c~0d/1/item"), 42)
        self.assertEqual(resolve_json_pointer(doc, ""), doc)

    def test_rejects_unknown_component_missing_prop_and_bad_type(self):
        surface = {
            "surfaceId": "bad-types",
            "root": "r",
            "components": [
                {"id": "r", "component": {"Column": {"children": ["w", "t"]}}},
                {"id": "w", "component": {"UnknownWidget": {"foo": 1}}},
                {"id": "t", "component": {"Text": {"usageHint": "h1"}}},
            ],
        }
        res = A2UiCatalogBinder.default().bind_surface(surface)
        self.assertFalse(res.valid)
        codes = {e.code for e in res.errors}
        self.assertIn("UNKNOWN_COMPONENT_TYPE", codes)
        self.assertIn("MISSING_REQUIRED_PROP", codes)

    def test_detects_cycles_and_dangling_children(self):
        surface = {
            "surfaceId": "cyclic",
            "root": "a",
            "components": [
                {"id": "a", "component": {"Card": {"child": "b"}}},
                {"id": "b", "component": {"Column": {"children": ["a", "missing"]}}},
            ],
        }
        res = A2UiCatalogBinder.default().bind_surface(surface)
        self.assertFalse(res.valid)
        codes = {e.code for e in res.errors}
        self.assertIn("COMPONENT_CYCLE", codes)
        self.assertIn("DANGLING_CHILD_REF", codes)

    def test_enforces_tree_depth_and_node_limits(self):
        surface = {
            "surfaceId": "deep",
            "root": "n1",
            "components": [
                {"id": "n1", "component": {"Card": {"child": "n2"}}},
                {"id": "n2", "component": {"Card": {"child": "n3"}}},
                {"id": "n3", "component": {"Text": {"text": "leaf"}}},
            ],
        }
        binder = A2UiCatalogBinder(A2UiCatalog.standard(), max_depth=2, max_nodes=2)
        res = binder.bind_surface(surface)
        self.assertFalse(res.valid)
        codes = {e.code for e in res.errors}
        self.assertIn("TREE_DEPTH_EXCEEDED", codes)
        self.assertIn("NODE_LIMIT_EXCEEDED", codes)
        with self.assertRaises(A2UiBindingError):
            binder.bind_surface(surface, strict=True)

    def test_cli_demo_and_custom_catalog(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            rc = main([])
        self.assertEqual(rc, 0)
        self.assertTrue(json.loads(buf.getvalue())["valid"])

        with tempfile.TemporaryDirectory() as tmp:
            cat_path = os.path.join(tmp, "catalog.json")
            pay_path = os.path.join(tmp, "surface.json")
            with open(cat_path, "w", encoding="utf-8") as cf:
                json.dump({"components": {"Pill": {"required": ["text"], "properties": {"text": {"type": "string"}}}}}, cf)
            with open(pay_path, "w", encoding="utf-8") as pf:
                json.dump({"surfaceId": "s1", "root": "p1", "components": [{"id": "p1", "component": {"Pill": {"text": "OK"}}}]}, pf)
            buf2 = io.StringIO()
            with contextlib.redirect_stdout(buf2):
                rc2 = main(["--catalog", cat_path, "--payload", pay_path])
            self.assertEqual(rc2, 0)
