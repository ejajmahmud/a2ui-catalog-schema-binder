"""Core validator and RFC 6901 data-model binder for A2UI surfaces."""
import copy
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Sequence, Set, Tuple


class Severity(str, Enum):
    ERROR = "error"
    WARNING = "warning"


class A2UiBindingError(ValueError):
    """Raised when strict A2UI surface validation or binding fails."""


@dataclass(frozen=True)
class PropSpec:
    name: str
    prop_type: str  # "string", "number", "integer", "boolean", "array", "object", "component_id", "component_id_list", "any"
    required: bool = False
    enum: Optional[Tuple[Any, ...]] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    pattern: Optional[str] = None
    allow_binding: bool = True


@dataclass(frozen=True)
class CatalogComponentSpec:
    name: str
    props: Dict[str, PropSpec] = field(default_factory=dict)
    allow_additional_props: bool = False


@dataclass(frozen=True)
class BindingIssue:
    code: str
    severity: Severity
    component_id: str
    message: str


@dataclass
class BoundSurface:
    surface_id: str
    root_id: str
    valid: bool
    node_count: int
    max_depth: int
    bound_components: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    resolved_bindings: Dict[str, Any] = field(default_factory=dict)
    issues: List[BindingIssue] = field(default_factory=list)

    @property
    def errors(self) -> List[BindingIssue]:
        return [i for i in self.issues if i.severity == Severity.ERROR]

    @property
    def warnings(self) -> List[BindingIssue]:
        return [i for i in self.issues if i.severity == Severity.WARNING]


_POINTER_MISSING = object()


def resolve_json_pointer(doc: Any, pointer: str) -> Any:
    """Resolve an RFC 6901 JSON Pointer against doc; returns _POINTER_MISSING if absent."""
    if pointer == "":
        return doc
    if not isinstance(pointer, str) or not pointer.startswith("/"):
        return _POINTER_MISSING
    current = doc
    for raw_token in pointer.split("/")[1:]:
        token = raw_token.replace("~1", "/").replace("~0", "~")
        if isinstance(current, dict):
            if token not in current:
                return _POINTER_MISSING
            current = current[token]
        elif isinstance(current, list):
            if not token.isdigit():
                return _POINTER_MISSING
            idx = int(token)
            if idx < 0 or idx >= len(current):
                return _POINTER_MISSING
            current = current[idx]
        else:
            return _POINTER_MISSING
    return current


def _is_bound_value(val: Any) -> bool:
    if not isinstance(val, dict):
        return False
    bound_keys = {"path", "literalString", "literalNumber", "literalBoolean", "literalArray"}
    return any(k in val for k in bound_keys)


class A2UiCatalog:
    """Registry of allowed A2UI client component specifications."""

    def __init__(self, components: Dict[str, CatalogComponentSpec]) -> None:
        self.components = components

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "A2UiCatalog":
        raw_comps = data.get("components", {})
        if not isinstance(raw_comps, dict):
            raise A2UiBindingError("catalog.json 'components' must be an object mapping component names to specs")
        parsed: Dict[str, CatalogComponentSpec] = {}
        for comp_name, spec_dict in raw_comps.items():
            if not isinstance(spec_dict, dict):
                raise A2UiBindingError(f"Catalog spec for '{comp_name}' must be an object")
            required_set = set(spec_dict.get("required", []))
            props_raw = spec_dict.get("properties", {})
            prop_specs: Dict[str, PropSpec] = {}
            for p_name, p_meta in props_raw.items():
                if not isinstance(p_meta, dict):
                    continue
                prop_specs[p_name] = PropSpec(
                    name=p_name,
                    prop_type=str(p_meta.get("type", "any")),
                    required=(p_name in required_set) or bool(p_meta.get("required", False)),
                    enum=tuple(p_meta["enum"]) if "enum" in p_meta else None,
                    min_value=p_meta.get("minimum"),
                    max_value=p_meta.get("maximum"),
                    pattern=p_meta.get("pattern"),
                    allow_binding=bool(p_meta.get("allowBinding", True)),
                )
            for req_name in required_set:
                if req_name not in prop_specs:
                    prop_specs[req_name] = PropSpec(name=req_name, prop_type="any", required=True)
            parsed[comp_name] = CatalogComponentSpec(
                name=comp_name,
                props=prop_specs,
                allow_additional_props=bool(spec_dict.get("additionalProperties", False)),
            )
        return cls(parsed)

    @classmethod
    def standard(cls) -> "A2UiCatalog":
        """Build a standard A2UI v0.8/v0.9 core client component catalog."""
        return cls.from_dict({
            "components": {
                "Column": {
                    "required": ["children"],
                    "properties": {
                        "children": {"type": "component_id_list", "allowBinding": False},
                        "alignment": {"type": "string", "enum": ["start", "center", "end", "stretch"]},
                        "gap": {"type": "number", "minimum": 0, "maximum": 128},
                    },
                },
                "Row": {
                    "required": ["children"],
                    "properties": {
                        "children": {"type": "component_id_list", "allowBinding": False},
                        "alignment": {"type": "string", "enum": ["start", "center", "end", "spaceBetween"]},
                        "gap": {"type": "number", "minimum": 0, "maximum": 128},
                    },
                },
                "Card": {
                    "required": ["child"],
                    "properties": {
                        "child": {"type": "component_id", "allowBinding": False},
                        "elevation": {"type": "integer", "minimum": 0, "maximum": 12},
                    },
                },
                "Text": {
                    "required": ["text"],
                    "properties": {
                        "text": {"type": "string"},
                        "usageHint": {"type": "string", "enum": ["h1", "h2", "h3", "body", "caption"]},
                    },
                },
                "Button": {
                    "required": ["child", "action"],
                    "properties": {
                        "child": {"type": "component_id", "allowBinding": False},
                        "action": {"type": "object", "allowBinding": False},
                        "primary": {"type": "boolean"},
                    },
                },
                "TextField": {
                    "required": ["label"],
                    "properties": {
                        "label": {"type": "string"},
                        "text": {"type": "string"},
                        "obscureText": {"type": "boolean"},
                    },
                },
                "Image": {
                    "required": ["url"],
                    "properties": {
                        "url": {"type": "string", "pattern": r"^https?://"},
                        "altText": {"type": "string"},
                    },
                },
                "Badge": {
                    "required": ["label"],
                    "properties": {
                        "label": {"type": "string"},
                        "tone": {"type": "string", "enum": ["neutral", "info", "success", "warning", "danger"]},
                    },
                },
                "Divider": {
                    "properties": {
                        "axis": {"type": "string", "enum": ["horizontal", "vertical"]},
                    },
                },
            }
        })


class A2UiCatalogBinder:
    """Validates A2UI component trees against a catalog and binds JSON Pointers."""

    def __init__(
        self,
        catalog: A2UiCatalog,
        max_depth: int = 16,
        max_nodes: int = 500,
        require_data_model_paths: bool = True,
    ) -> None:
        self.catalog = catalog
        self.max_depth = max_depth
        self.max_nodes = max_nodes
        self.require_data_model_paths = require_data_model_paths

    @classmethod
    def default(cls) -> "A2UiCatalogBinder":
        return cls(A2UiCatalog.standard())

    def _matches_type(self, value: Any, expected: str) -> bool:
        if expected == "any":
            return True
        if expected == "string":
            return isinstance(value, str)
        if expected == "boolean":
            return isinstance(value, bool)
        if expected == "integer":
            return isinstance(value, int) and not isinstance(value, bool)
        if expected == "number":
            return isinstance(value, (int, float)) and not isinstance(value, bool)
        if expected == "array":
            return isinstance(value, list)
        if expected == "object":
            return isinstance(value, dict)
        if expected == "component_id":
            return isinstance(value, str) and bool(value.strip())
        if expected == "component_id_list":
            if isinstance(value, dict) and "explicitList" in value:
                value = value["explicitList"]
            return isinstance(value, list) and all(isinstance(item, str) and item.strip() for item in value)
        return False

    def _extract_child_ids(self, comp_props: Dict[str, Any], spec: CatalogComponentSpec) -> List[str]:
        children: List[str] = []
        for p_name, p_val in comp_props.items():
            p_spec = spec.props.get(p_name)
            if not p_spec:
                continue
            if p_spec.prop_type == "component_id" and isinstance(p_val, str):
                children.append(p_val)
            elif p_spec.prop_type == "component_id_list":
                raw_list = p_val.get("explicitList", []) if isinstance(p_val, dict) else p_val
                if isinstance(raw_list, list):
                    children.extend(item for item in raw_list if isinstance(item, str))
        return children

    def _resolve_prop_value(
        self,
        comp_id: str,
        prop_spec: PropSpec,
        raw_val: Any,
        data_model: Dict[str, Any],
        resolved_bindings: Dict[str, Any],
        issues: List[BindingIssue],
    ) -> Any:
        if _is_bound_value(raw_val):
            if not prop_spec.allow_binding:
                issues.append(BindingIssue(
                    "BINDING_NOT_ALLOWED",
                    Severity.ERROR,
                    comp_id,
                    f"Property '{prop_spec.name}' does not allow BoundValue objects",
                ))
                return raw_val
            if "path" in raw_val:
                ptr = raw_val["path"]
                if not isinstance(ptr, str) or not ptr.startswith("/"):
                    issues.append(BindingIssue(
                        "INVALID_JSON_POINTER",
                        Severity.ERROR,
                        comp_id,
                        f"Property '{prop_spec.name}' has invalid JSON Pointer '{ptr}'",
                    ))
                    return None
                resolved = resolve_json_pointer(data_model, ptr)
                if resolved is _POINTER_MISSING:
                    sev = Severity.ERROR if self.require_data_model_paths else Severity.WARNING
                    issues.append(BindingIssue(
                        "UNRESOLVED_DATA_BINDING",
                        sev,
                        comp_id,
                        f"Pointer '{ptr}' for '{prop_spec.name}' not found in dataModel",
                    ))
                    return None
                resolved_bindings[f"{comp_id}.{prop_spec.name}"] = resolved
                return resolved
            for lit_key in ("literalString", "literalNumber", "literalBoolean", "literalArray"):
                if lit_key in raw_val:
                    return raw_val[lit_key]
        return raw_val

    def bind_surface(self, surface: Dict[str, Any], strict: bool = False) -> BoundSurface:
        """Validate surface structure, catalog conformance, tree bounds, and data bindings."""
        issues: List[BindingIssue] = []
        surface_id = str(surface.get("surfaceId", ""))
        root_id = str(surface.get("root", ""))
        data_model = surface.get("dataModel", {})
        if not isinstance(data_model, dict):
            issues.append(BindingIssue("INVALID_DATA_MODEL", Severity.ERROR, "surface", "dataModel must be a JSON object"))
            data_model = {}

        if not surface_id:
            issues.append(BindingIssue("MISSING_SURFACE_ID", Severity.ERROR, "surface", "surfaceId is required"))
        if not root_id:
            issues.append(BindingIssue("MISSING_ROOT_ID", Severity.ERROR, "surface", "root component ID is required"))

        raw_components = surface.get("components", [])
        comp_map: Dict[str, Dict[str, Any]] = {}
        if isinstance(raw_components, list):
            for entry in raw_components:
                if not isinstance(entry, dict) or "id" not in entry or "component" not in entry:
                    issues.append(BindingIssue("INVALID_COMPONENT_ENTRY", Severity.ERROR, "surface", "Component entry must contain 'id' and 'component'"))
                    continue
                cid = str(entry["id"])
                if cid in comp_map:
                    issues.append(BindingIssue("DUPLICATE_COMPONENT_ID", Severity.ERROR, cid, f"Duplicate component id '{cid}'"))
                    continue
                comp_map[cid] = entry["component"]
        elif isinstance(raw_components, dict):
            comp_map = dict(raw_components)
        else:
            issues.append(BindingIssue("INVALID_COMPONENTS_CONTAINER", Severity.ERROR, "surface", "components must be a list or mapping"))

        if len(comp_map) > self.max_nodes:
            issues.append(BindingIssue(
                "NODE_LIMIT_EXCEEDED",
                Severity.ERROR,
                "surface",
                f"Component count {len(comp_map)} exceeds max_nodes={self.max_nodes}",
            ))

        if root_id and root_id not in comp_map:
            issues.append(BindingIssue("MISSING_ROOT_NODE", Severity.ERROR, root_id, f"Root component '{root_id}' does not exist"))

        adjacency: Dict[str, List[str]] = {}
        bound_components: Dict[str, Dict[str, Any]] = {}
        resolved_bindings: Dict[str, Any] = {}

        for cid, wrapper in comp_map.items():
            if not isinstance(wrapper, dict) or len(wrapper) != 1:
                issues.append(BindingIssue("MALFORMED_COMPONENT_WRAPPER", Severity.ERROR, cid, "Component wrapper must have exactly one component type key"))
                continue
            comp_type, raw_props = next(iter(wrapper.items()))
            if comp_type not in self.catalog.components:
                issues.append(BindingIssue("UNKNOWN_COMPONENT_TYPE", Severity.ERROR, cid, f"Component '{comp_type}' is not in catalog"))
                continue
            if not isinstance(raw_props, dict):
                issues.append(BindingIssue("INVALID_COMPONENT_PROPS", Severity.ERROR, cid, f"Properties for '{comp_type}' must be an object"))
                continue

            spec = self.catalog.components[comp_type]
            for p_name, p_spec in spec.props.items():
                if p_spec.required and p_name not in raw_props:
                    issues.append(BindingIssue("MISSING_REQUIRED_PROP", Severity.ERROR, cid, f"{comp_type} missing required property '{p_name}'"))

            bound_props: Dict[str, Any] = {}
            for p_name, p_val in raw_props.items():
                p_spec = spec.props.get(p_name)
                if p_spec is None:
                    if not spec.allow_additional_props:
                        issues.append(BindingIssue("UNKNOWN_PROPERTY", Severity.ERROR, cid, f"{comp_type} does not allow property '{p_name}'"))
                    else:
                        bound_props[p_name] = copy.deepcopy(p_val)
                    continue

                resolved_val = self._resolve_prop_value(cid, p_spec, p_val, data_model, resolved_bindings, issues)
                if resolved_val is not None:
                    if not self._matches_type(resolved_val, p_spec.prop_type):
                        issues.append(BindingIssue(
                            "INVALID_PROP_TYPE",
                            Severity.ERROR,
                            cid,
                            f"{comp_type}.{p_name} expected {p_spec.prop_type}, got {type(resolved_val).__name__}",
                        ))
                    else:
                        if p_spec.enum is not None and resolved_val not in p_spec.enum:
                            issues.append(BindingIssue(
                                "ENUM_VIOLATION",
                                Severity.ERROR,
                                cid,
                                f"{comp_type}.{p_name} value {resolved_val!r} not in {p_spec.enum}",
                            ))
                        if p_spec.min_value is not None and isinstance(resolved_val, (int, float)) and resolved_val < p_spec.min_value:
                            issues.append(BindingIssue("BELOW_MINIMUM", Severity.ERROR, cid, f"{comp_type}.{p_name} below minimum {p_spec.min_value}"))
                        if p_spec.max_value is not None and isinstance(resolved_val, (int, float)) and resolved_val > p_spec.max_value:
                            issues.append(BindingIssue("ABOVE_MAXIMUM", Severity.ERROR, cid, f"{comp_type}.{p_name} exceeds maximum {p_spec.max_value}"))
                        if p_spec.pattern and isinstance(resolved_val, str) and not re.search(p_spec.pattern, resolved_val):
                            issues.append(BindingIssue("PATTERN_MISMATCH", Severity.ERROR, cid, f"{comp_type}.{p_name} failed regex '{p_spec.pattern}'"))
                bound_props[p_name] = resolved_val

            bound_components[cid] = {comp_type: bound_props}
            adjacency[cid] = self._extract_child_ids(raw_props, spec)
            for child_id in adjacency[cid]:
                if child_id not in comp_map:
                    issues.append(BindingIssue("DANGLING_CHILD_REF", Severity.ERROR, cid, f"Referenced child '{child_id}' does not exist"))

        visited: Set[str] = set()
        visiting: Set[str] = set()
        max_depth = 0

        def dfs(node_id: str, depth: int) -> None:
            nonlocal max_depth
            if node_id in visiting:
                issues.append(BindingIssue("COMPONENT_CYCLE", Severity.ERROR, node_id, f"Cycle detected at component '{node_id}'"))
                return
            if node_id not in comp_map:
                return
            if depth > max_depth:
                max_depth = depth
            if depth > self.max_depth:
                issues.append(BindingIssue("TREE_DEPTH_EXCEEDED", Severity.ERROR, node_id, f"Tree depth {depth} exceeds max_depth={self.max_depth}"))
                return
            if node_id in visited:
                return
            visiting.add(node_id)
            for ch in adjacency.get(node_id, []):
                dfs(ch, depth + 1)
            visiting.remove(node_id)
            visited.add(node_id)

        if root_id and root_id in comp_map:
            dfs(root_id, 1)
            orphans = sorted(set(comp_map.keys()) - visited)
            for orph in orphans:
                issues.append(BindingIssue("ORPHAN_COMPONENT", Severity.WARNING, orph, f"Component '{orph}' is unreachable from root '{root_id}'"))

        valid = not any(i.severity == Severity.ERROR for i in issues)
        result = BoundSurface(
            surface_id=surface_id,
            root_id=root_id,
            valid=valid,
            node_count=len(comp_map),
            max_depth=max_depth,
            bound_components=bound_components,
            resolved_bindings=resolved_bindings,
            issues=issues,
        )
        if strict and not valid:
            err = result.errors[0]
            raise A2UiBindingError(f"[{err.code}] {err.component_id}: {err.message}")
        return result
