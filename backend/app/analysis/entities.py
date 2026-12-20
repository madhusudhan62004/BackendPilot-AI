import ast
from pathlib import Path


def detect_entity_type(file_path: str) -> str | None:
    path = Path(file_path)

    if "app" in path.parts:
        app_index = path.parts.index("app")
        repository_parts = set(path.parts[app_index:])

        filename = path.stem.lower()

        if "routes" in repository_parts or "routers" in repository_parts:
            return "route"

        if "services" in repository_parts or "service" in filename:
            return "service"

        if "tasks" in repository_parts or "task" in filename:
            return "task"

        if "models" in repository_parts or "model" in filename:
            return "model"

        if (
            "database" in filename
            or "db" in repository_parts
            or "repositories" in repository_parts
            or "dao" in repository_parts
        ):
            return "database"

    return None


HTTP_METHODS = {"get", "post", "put", "delete", "patch", "options", "head"}


def _parse_route_decorator(decorator: str) -> tuple[str, str] | None:
    """Return (method, path) for decorators like @router.post("/x", ...)."""
    try:
        node = ast.parse(decorator, mode="eval").body
    except SyntaxError:
        return None

    if not (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Attribute)
        and node.func.attr.lower() in HTTP_METHODS
    ):
        return None

    path_node = node.args[0] if node.args else None
    if path_node is None:
        for keyword in node.keywords:
            if keyword.arg == "path":
                path_node = keyword.value

    if not (isinstance(path_node, ast.Constant) and isinstance(path_node.value, str)):
        return None

    return node.func.attr.upper(), path_node.value


def extract_endpoints(parsed_file: dict) -> list[dict]:
    endpoints = []

    for function in parsed_file["functions"]:
        for decorator in function["decorators"]:
            route = _parse_route_decorator(decorator)
            if route is None:
                continue

            method, path = route
            endpoints.append(
                {
                    "type": "endpoint",
                    "method": method,
                    "path": path,
                    "function": function["name"],
                    "file": parsed_file["path"],
                }
            )

    return endpoints


def extract_file_entity(parsed_file: dict) -> dict | None:
    entity_type = detect_entity_type(parsed_file["path"])

    if entity_type is None:
        return None

    entity = {
        "type": entity_type,
        "file": parsed_file["path"],
    }

    if entity_type == "service":
        entity["functions"] = [
            function["name"]
            for function in parsed_file["functions"]
        ]

    elif entity_type == "model":
        entity["classes"] = parsed_file["classes"]

    elif entity_type == "database":
        entity["imports"] = parsed_file["imports"]

    elif entity_type == "task":
        entity["functions"] = [
            function["name"]
            for function in parsed_file["functions"]
        ]

    return entity