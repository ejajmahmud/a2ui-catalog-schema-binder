"""A2UI Catalog Schema Binder: component validation and JSON Pointer binding."""
from .core import (
    A2UiBindingError,
    A2UiCatalog,
    A2UiCatalogBinder,
    BindingIssue,
    BoundSurface,
    CatalogComponentSpec,
    PropSpec,
    Severity,
    resolve_json_pointer,
)

__version__ = "0.1.0"
__all__ = [
    "A2UiBindingError",
    "A2UiCatalog",
    "A2UiCatalogBinder",
    "BindingIssue",
    "BoundSurface",
    "CatalogComponentSpec",
    "PropSpec",
    "Severity",
    "resolve_json_pointer",
]
