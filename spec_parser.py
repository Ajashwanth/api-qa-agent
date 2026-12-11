import copy
import json
from pathlib import Path
import httpx
import yaml


def load_openapi_spec(source: str) -> dict:
    """
    Loads an OpenAPI/Swagger specification from either a live base URL
    (fetching /openapi.json) or a local .json / .yaml file path.
    """
    if source.startswith(("http://", "https://")):
        url = source if source.endswith(".json") else f"{source.rstrip('/')}/openapi.json"
        with httpx.Client(timeout=15.0) as client:
            resp = client.get(url)
            resp.raise_for_status()
            return resp.json()

    path = Path(source)
    if not path.exists():
        raise FileNotFoundError(f"OpenAPI spec file not found: {source}")

    content = path.read_text(encoding="utf-8")
    if path.suffix.lower() in {".yaml", ".yml"}:
        return yaml.safe_load(content)
    return json.loads(content)


def resolve_ref(schema: dict | list | None, full_spec: dict) -> dict | list | None:
    """Recursively resolves local OpenAPI $ref pointers (e.g., #/components/schemas/...)."""
    if isinstance(schema, list):
        return [resolve_ref(item, full_spec) for item in schema]

    if not isinstance(schema, dict):
        return schema

    if "$ref" in schema:
        ref_path = schema["$ref"]
        if ref_path.startswith("#/"):
            parts = ref_path.lstrip("#/").split("/")
            target = full_spec
            for part in parts:
                target = target.get(part, {})
            return resolve_ref(copy.deepcopy(target), full_spec)
        return schema

    return {key: resolve_ref(value, full_spec) for key, value in schema.items()}


def extract_endpoints(spec: dict) -> list[dict]:
    """
    Extracts structured endpoint definitions (method, path, summary, parameters,
    resolved request schema, and resolved status-code response schemas).
    """
    endpoints = []
    paths = spec.get("paths", {})
    valid_methods = {"get", "post", "put", "delete", "patch"}

    for path, path_item in paths.items():
        if not isinstance(path_item, dict):
            continue

        for method, operation in path_item.items():
            if method.lower() not in valid_methods or not isinstance(operation, dict):
                continue

            # Extract query/path parameters
            parameters = []
            for param in operation.get("parameters", []):
                resolved_param = resolve_ref(param, spec)
                parameters.append({
                    "name": resolved_param.get("name"),
                    "in": resolved_param.get("in"),
                    "required": resolved_param.get("required", False),
                    "schema": resolve_ref(resolved_param.get("schema", {}), spec),
                })

            # Extract JSON request body schema
            request_schema = None
            req_body = resolve_ref(operation.get("requestBody", {}), spec)
            if isinstance(req_body, dict):
                json_content = req_body.get("content", {}).get("application/json", {})
                if "schema" in json_content:
                    request_schema = resolve_ref(json_content["schema"], spec)

            # Extract JSON response schemas keyed by HTTP status code
            response_schemas = {}
            for status_code, resp_obj in operation.get("responses", {}).items():
                resolved_resp = resolve_ref(resp_obj, spec)
                if isinstance(resolved_resp, dict):
                    json_content = resolved_resp.get("content", {}).get("application/json", {})
                    if "schema" in json_content:
                        response_schemas[str(status_code)] = resolve_ref(json_content["schema"], spec)

            endpoints.append({
                "path": path,
                "method": method.upper(),
                "summary": operation.get("summary", ""),
                "description": operation.get("description", ""),
                "parameters": parameters,
                "request_schema": request_schema,
                "response_schemas": response_schemas,
            })

    return endpoints