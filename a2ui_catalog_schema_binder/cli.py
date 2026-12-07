"""CLI for A2UI Catalog Schema Binder."""
import argparse
import json
from typing import List, Optional
from .core import A2UiCatalog, A2UiCatalogBinder

_DEMO_SURFACE = {
    "surfaceId": "flight-summary",
    "root": "main-card",
    "components": [
        {"id": "main-card", "component": {"Card": {"child": "layout-col", "elevation": 2}}},
        {"id": "layout-col", "component": {"Column": {"children": ["heading", "status-badge"], "gap": 12}}},
        {"id": "heading", "component": {"Text": {"text": {"path": "/flight/route"}, "usageHint": "h2"}}},
        {"id": "status-badge", "component": {"Badge": {"label": {"path": "/flight/status"}, "tone": "success"}}},
    ],
    "dataModel": {
        "flight": {"route": "SFO -> NRT", "status": "On Time"},
    },
}


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Validate and bind A2UI surface JSON payloads")
    parser.add_argument("--payload", help="Path to A2UI surface JSON file")
    parser.add_argument("--catalog", help="Path to custom catalog.json file")
    parser.add_argument("--max-depth", type=int, default=16, help="Maximum component tree depth")
    parser.add_argument("--max-nodes", type=int, default=500, help="Maximum total components")
    args = parser.parse_args(argv)

    if args.catalog:
        with open(args.catalog, "r", encoding="utf-8") as cf:
            catalog = A2UiCatalog.from_dict(json.load(cf))
    else:
        catalog = A2UiCatalog.standard()

    if args.payload:
        with open(args.payload, "r", encoding="utf-8") as pf:
            surface = json.load(pf)
    else:
        surface = _DEMO_SURFACE

    binder = A2UiCatalogBinder(catalog, max_depth=args.max_depth, max_nodes=args.max_nodes)
    result = binder.bind_surface(surface)
    print(json.dumps({
        "surfaceId": result.surface_id,
        "valid": result.valid,
        "nodeCount": result.node_count,
        "maxDepth": result.max_depth,
        "resolvedBindings": result.resolved_bindings,
        "issues": [
            {"code": i.code, "severity": i.severity.value, "componentId": i.component_id, "message": i.message}
            for i in result.issues
        ],
    }, indent=2))
    return 0 if result.valid else 1


if __name__ == "__main__":
    raise SystemExit(main())
