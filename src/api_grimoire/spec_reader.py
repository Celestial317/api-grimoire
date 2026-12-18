import json
import os
from typing import Dict, List, Optional, Tuple
from urllib.parse import urlparse

import yaml

from .config import ConfigError, first_line
from .models import BodyShape, Field, Operation, Parameter

YAML_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
HTTP_METHODS = ["get", "put", "post", "delete", "patch", "head", "options"]
SPEC_EXTENSIONS = (".yaml", ".yml", ".json")
MAX_REF_DEPTH = 12


class SpecLoader:
    """Reads one or more OpenAPI files and follows $ref links, also into other files."""

    def __init__(self) -> None:
        self.documents: Dict[str, object] = {}

    def load_file(self, path: str) -> object:
        path = os.path.abspath(path)
        if path not in self.documents:
            try:
                with open(path, encoding="utf-8") as spec_file:
                    self.documents[path] = json.load(spec_file) if path.endswith(".json") else yaml.load(spec_file, Loader=YAML_LOADER)
            except (ValueError, yaml.YAMLError, OSError) as error:
                raise ConfigError(f"{path} could not be read as an OpenAPI file: {first_line(error)}") from error
        return self.documents[path]

    def resolve(self, node: object, file_path: str, depth: int = 0) -> Tuple[object, str]:
        """Follow $ref until a real node is reached. Returns the node and the file it lives in."""
        while isinstance(node, dict) and isinstance(node.get("$ref"), str) and depth < MAX_REF_DEPTH:
            target_file, pointer = split_reference(node["$ref"], file_path)
            document = self.load_file(target_file) if target_file != file_path else self.load_file(file_path)
            node = follow_pointer(document, pointer)
            file_path = target_file
            depth += 1
        return node, file_path


def split_reference(reference: str, current_file: str) -> Tuple[str, str]:
    file_part, _, pointer = reference.partition("#")
    if not file_part:
        return current_file, pointer
    return os.path.abspath(os.path.join(os.path.dirname(current_file), file_part)), pointer


def follow_pointer(document: object, pointer: str) -> object:
    node = document
    for part in [item for item in pointer.split("/") if item]:
        part = part.replace("~1", "/").replace("~0", "~")
        if isinstance(node, dict) and part in node:
            node = node[part]
        else:
            return {}
    return node


def list_spec_files(spec: str) -> List[str]:
    if os.path.isdir(spec):
        found = []
        for folder, subfolders, names in os.walk(spec):
            subfolders[:] = sorted(subfolders)
            found.extend(os.path.join(folder, name) for name in sorted(names) if name.endswith(SPEC_EXTENSIONS))
        return found
    return [spec]


def read_spec(surface: str, spec_path: str) -> List[Operation]:
    """Reads a spec file, or every OpenAPI file inside a folder, into a list of operations."""
    loader = SpecLoader()
    operations: List[Operation] = []
    read_any = False

    for file_path in list_spec_files(spec_path):
        document = loader.load_file(file_path)
        if not isinstance(document, dict) or not isinstance(document.get("paths"), dict):
            if os.path.isdir(spec_path):
                continue
            raise ConfigError(f"{file_path} has no 'paths' section, is it an OpenAPI file?")
        read_any = True
        operations.extend(read_document(surface, document, file_path, loader))

    if not read_any:
        raise ConfigError(f"{spec_path} holds no OpenAPI file with a 'paths' section.")
    return operations


def read_document(surface: str, document: dict, file_path: str, loader: SpecLoader) -> List[Operation]:
    base_path = read_base_path(document)
    operations = []

    for path, raw_item in document["paths"].items():
        path_item, item_file = loader.resolve(raw_item, file_path)
        if not isinstance(path_item, dict):
            continue
        shared_parameters = path_item.get("parameters", [])

        for method in HTTP_METHODS:
            details, details_file = loader.resolve(path_item.get(method), item_file)
            if details is None:
                continue
            if not isinstance(details, dict):
                details = {}

            operations.append(
                Operation(
                    surface=surface,
                    method=method.upper(),
                    path=path,
                    operation_id=details.get("operationId"),
                    base_path=base_path,
                    deprecated=bool(details.get("deprecated", False)),
                    tags=tuple(str(tag) for tag in details.get("tags", []) if isinstance(tag, str)),
                    parameters=read_parameters(shared_parameters, details.get("parameters", []), item_file, loader),
                    body=read_request_body(details.get("requestBody"), details_file, loader),
                    response=read_response(details.get("responses"), details_file, loader),
                )
            )

    return operations


def read_parameters(shared: object, own: object, file_path: str, loader: SpecLoader) -> Tuple[Parameter, ...]:
    by_key: Dict[Tuple[str, str], Parameter] = {}

    for entry in list(shared if isinstance(shared, list) else []) + list(own if isinstance(own, list) else []):
        parameter, parameter_file = loader.resolve(entry, file_path)
        if not isinstance(parameter, dict) or "name" not in parameter:
            continue
        schema, _ = loader.resolve(parameter.get("schema", {}), parameter_file)
        schema = schema if isinstance(schema, dict) else {}
        location = str(parameter.get("in", ""))
        by_key[(location, str(parameter["name"]))] = Parameter(
            name=str(parameter["name"]),
            location=location,
            required=bool(parameter.get("required", False)) or location == "path",
            type=str(schema.get("type", "")),
            format=str(schema.get("format", "")),
        )

    return tuple(by_key.values())


def read_request_body(request_body: object, file_path: str, loader: SpecLoader) -> Optional[BodyShape]:
    body, body_file = loader.resolve(request_body, file_path)
    if not isinstance(body, dict):
        return None
    return read_content_shape(body.get("content"), body_file, loader)


def read_response(responses: object, file_path: str, loader: SpecLoader) -> Optional[BodyShape]:
    if not isinstance(responses, dict):
        return None
    for code in ("200", 200, "201", 201, "default"):
        if code in responses:
            response, response_file = loader.resolve(responses[code], file_path)
            if isinstance(response, dict):
                return read_content_shape(response.get("content"), response_file, loader)
    return None


def read_content_shape(content: object, file_path: str, loader: SpecLoader) -> Optional[BodyShape]:
    if not isinstance(content, dict) or not content:
        return None

    media = content.get("application/json")
    if media is None:
        media = next((value for key, value in content.items() if "json" in str(key)), None)
    if not isinstance(media, dict) or "schema" not in media:
        return None

    return read_schema_shape(media["schema"], file_path, loader)


def read_schema_shape(schema: object, file_path: str, loader: SpecLoader, depth: int = 0) -> Optional[BodyShape]:
    """The top-level properties of an object schema. Returns None when it is not an object."""
    resolved, schema_file = loader.resolve(schema, file_path)
    if not isinstance(resolved, dict) or depth > MAX_REF_DEPTH:
        return None

    fields: Dict[str, Field] = {}
    required = set(resolved.get("required", [])) if isinstance(resolved.get("required"), list) else set()
    is_open = resolved.get("additionalProperties") not in (None, False)

    if "oneOf" in resolved or "anyOf" in resolved:
        is_open = True

    for part in resolved.get("allOf", []) if isinstance(resolved.get("allOf"), list) else []:
        inner = read_schema_shape(part, schema_file, loader, depth + 1)
        if inner is None:
            is_open = True
            continue
        is_open = is_open or inner.open
        for item in inner.fields:
            fields[item.name] = item

    properties = resolved.get("properties")
    if isinstance(properties, dict):
        for name, details in properties.items():
            property_schema, _ = loader.resolve(details, schema_file)
            read_only = isinstance(property_schema, dict) and bool(property_schema.get("readOnly", False))
            fields[str(name)] = Field(str(name), required=str(name) in required, read_only=read_only)

    for name in required:
        if name in fields:
            existing = fields[name]
            fields[name] = Field(existing.name, True, existing.read_only)

    if resolved.get("type") not in (None, "object") and not fields:
        return None
    if not fields and not is_open and "properties" not in resolved and "allOf" not in resolved:
        return None
    return BodyShape(fields=tuple(fields.values()), open=is_open)


def read_base_path(spec: dict) -> str:
    servers = spec.get("servers")
    if not isinstance(servers, list) or not servers:
        return ""

    first_server = servers[0]
    if not isinstance(first_server, dict) or not isinstance(first_server.get("url"), str):
        return ""

    return urlparse(first_server["url"]).path.rstrip("/")
