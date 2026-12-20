from pathlib import Path


def extract_import_dependencies(
    parsed_file: dict,
    repository_root: str,
) -> list[dict]:
    dependencies = []

    source_path = Path(parsed_file["path"])
    root = Path(repository_root)

    for imported_module in parsed_file["imports"]:
        if not imported_module.startswith("app."):
            continue

        module_parts = imported_module.split(".")

        # Try treating the final part as a symbol/function/class.
        # Example: app.tasks.process_order_task -> app/tasks.py
        module_parts_without_symbol = module_parts[:-1]

        possible_modules = [
            module_parts,
            module_parts_without_symbol,
        ]

        target_file = None

        for parts in possible_modules:
            module_path = root.joinpath(*parts)

            possible_files = [
                module_path.with_suffix(".py"),
                module_path / "__init__.py",
            ]

            for possible_file in possible_files:
                if possible_file.exists():
                    target_file = possible_file
                    break

            if target_file:
                break

        if target_file is None:
            continue

        dependencies.append(
            {
                "type": "import",
                "source": str(source_path),
                "target": str(target_file),
                "module": imported_module,
            }
        )

    return dependencies


def _find_module_file(module: str, all_parsed_files: list[dict]) -> dict | None:
    """Find the parsed file for a dotted module path like app.services.vendor."""
    relative = module.replace(".", "/")

    for parsed in all_parsed_files:
        path = Path(parsed["path"]).as_posix()
        if path.endswith(f"/{relative}.py") or path.endswith(f"/{relative}/__init__.py"):
            return parsed

    return None


def _defines_function(parsed_file: dict, name: str) -> bool:
    return any(f["name"] == name for f in parsed_file["functions"])


def extract_function_relationships(
    parsed_file: dict,
    all_parsed_files: list[dict],
) -> list[dict]:
    relationships = []

    imported_symbols = {}

    for imported in parsed_file["imports"]:
        parts = imported.split(".")

        if len(parts) < 2:
            continue

        imported_symbols[parts[-1]] = imported

    for function in parsed_file["functions"]:
        for call in function["calls"]:
            call_name = call["name"]
            parts = call_name.split(".")

            if len(parts) > 2:
                continue

            head = parts[0]
            target = None  # (parsed_file, function_name)

            if head in imported_symbols:
                full = imported_symbols[head]

                # from app.x import func  ->  func(...) or func.delay(...)
                module_file = _find_module_file(full.rsplit(".", 1)[0], all_parsed_files)
                if module_file and _defines_function(module_file, head):
                    target = (module_file, head)

                # from app.pkg import module  ->  module.func(...)
                elif len(parts) == 2:
                    module_file = _find_module_file(full, all_parsed_files)
                    if module_file and _defines_function(module_file, parts[1]):
                        target = (module_file, parts[1])

            # Call to a function defined in the same file
            elif len(parts) == 1 and head != function["name"] and _defines_function(parsed_file, head):
                target = (parsed_file, head)

            if target is None:
                continue

            relationships.append(
                {
                    "type": "function_call",
                    "source_file": parsed_file["path"],
                    "source_function": function["name"],
                    "target_file": target[0]["path"],
                    "target_function": target[1],
                    "call": call_name,
                    "line": call["line"],
                }
            )

    return relationships


def extract_resource_relationships(
    parsed_file: dict,
) -> list[dict]:
    relationships = []

    resource_names = set()

    for imported in parsed_file["imports"]:
        if imported.startswith("app.database."):
            resource_names.add(imported.split(".")[-1])

    for function in parsed_file["functions"]:
        for call in function["calls"]:
            call_name = call["name"]

            if "." not in call_name:
                continue

            object_name, method_name = call_name.rsplit(".", 1)

            if object_name not in resource_names:
                continue

            relationships.append(
                {
                    "type": "resource_call",
                    "source_file": parsed_file["path"],
                    "source_function": function["name"],
                    "resource": object_name,
                    "operation": method_name,
                    "line": call["line"],
                }
            )

    return relationships