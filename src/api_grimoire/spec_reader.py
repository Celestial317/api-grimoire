from typing import List
from urllib.parse import urlparse

import yaml

from .config import ConfigError
from .models import Operation

HTTP_METHODS = ["get", "put", "post", "delete", "patch", "head", "options"]


def read_spec(surface: str, spec_path: str) -> List[Operation]:
    with open(spec_path, encoding="utf-8") as spec_file:
        spec = yaml.safe_load(spec_file)

    if not isinstance(spec, dict) or not isinstance(spec.get("paths"), dict):
        raise ConfigError(f"{spec_path} has no 'paths' section, is it an OpenAPI file?")

    base_path = read_base_path(spec)
    operations = []

    for path, path_item in spec["paths"].items():
        if not isinstance(path_item, dict):
            continue
        for method in HTTP_METHODS:
            details = path_item.get(method)
            if details is None:
                continue
            operation_id = details.get("operationId") if isinstance(details, dict) else None
            operations.append(
                Operation(
                    surface=surface,
                    method=method.upper(),
                    path=path,
                    operation_id=operation_id,
                    base_path=base_path,
                )
            )

    return operations


def read_base_path(spec: dict) -> str:
    servers = spec.get("servers")
    if not isinstance(servers, list) or not servers:
        return ""

    first_server = servers[0]
    if not isinstance(first_server, dict) or not isinstance(first_server.get("url"), str):
        return ""

    return urlparse(first_server["url"]).path.rstrip("/")
