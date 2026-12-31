#!/usr/bin/env python3
"""Enforce the backend dependency boundaries described in docs/design/engineering.md."""

from __future__ import annotations

import ast
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PACKAGE_ROOT = ROOT / "backend" / "sekira"
FRAMEWORK_MODULES = {
    "fastapi",
    "sqlalchemy",
    "alembic",
    "redis",
    "neo4j",
    "litellm",
    "docker",
    "psycopg",
    "uvicorn",
}
INTERNAL_MODULE_PARTS = {"adapters", "application", "domain"}


def module_name(path: Path) -> str:
    rel = path.relative_to(ROOT / "backend").with_suffix("")
    parts = list(rel.parts)
    if parts[-1] == "__init__":
        parts.pop()
    return ".".join(parts)


def imported_names(tree: ast.AST) -> list[tuple[str, tuple[str, ...], int]]:
    names: list[tuple[str, tuple[str, ...], int]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                names.append((alias.name, (), node.lineno))
        elif isinstance(node, ast.ImportFrom) and node.module:
            imported = tuple(alias.name for alias in node.names)
            names.append((node.module, imported, node.lineno))
    return names


def check_file(path: Path) -> list[str]:
    errors: list[str] = []
    current = module_name(path)
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    rel = path.relative_to(PACKAGE_ROOT)
    parts = rel.parts
    is_domain = len(parts) >= 4 and parts[0] == "modules" and parts[2] == "domain"
    is_application = (
        len(parts) >= 4 and parts[0] == "modules" and parts[2] == "application"
    )
    is_platform = parts[0] == "platform"
    is_module = parts[0] == "modules" and len(parts) >= 2
    current_module = parts[1] if is_module else None

    for name, imported, lineno in imported_names(tree):
        root = name.split(".")[0]
        if is_domain and root in FRAMEWORK_MODULES:
            errors.append(
                f"{current}:{lineno}: domain dilarang mengimpor framework/DB/LLM '{name}'"
            )
        if is_platform and (
            name == "sekira.modules" or name.startswith("sekira.modules.")
        ):
            errors.append(
                f"{current}:{lineno}: platform dilarang mengimpor modules ('{name}')"
            )
        if is_platform and (name == "sekira.app" or name.startswith("sekira.app.")):
            errors.append(
                f"{current}:{lineno}: platform dilarang mengimpor app ('{name}')"
            )
        if is_module and (name == "sekira.app" or name.startswith("sekira.app.")):
            errors.append(
                f"{current}:{lineno}: modules dilarang mengimpor app ('{name}')"
            )
        if is_module and (
            name == "sekira.modules" or name.startswith("sekira.modules.")
        ):
            target_parts = name.split(".")
            if len(target_parts) <= 2:
                errors.append(
                    f"{current}:{lineno}: impor harus lewat port publik modul, bukan '{name}'"
                )
                continue
            if target_parts[2] != current_module:
                if len(target_parts) > 3:
                    errors.append(
                        f"{current}:{lineno}: modul tidak boleh mengimpor internal modul lain "
                        f"('{name}')"
                    )
                elif any(part in INTERNAL_MODULE_PARTS for part in imported):
                    errors.append(
                        f"{current}:{lineno}: modul tidak boleh mengimpor internal modul lain "
                        f"lewat '{name}'"
                    )
        if is_domain and name.startswith("sekira.modules."):
            target_parts = name.split(".")
            if len(target_parts) >= 4 and target_parts[3] in {
                "adapters",
                "application",
            }:
                errors.append(
                    f"{current}:{lineno}: domain tidak boleh mengimpor adapter/application "
                    f"('{name}')"
                )
        if is_application and name.startswith("sekira.modules."):
            target_parts = name.split(".")
            if (
                len(target_parts) >= 4
                and target_parts[2] == current_module
                and target_parts[3] == "adapters"
            ):
                errors.append(
                    f"{current}:{lineno}: application tidak boleh mengimpor adapter "
                    f"('{name}')"
                )
    return errors


def main() -> int:
    errors: list[str] = []
    for path in sorted(PACKAGE_ROOT.rglob("*.py")):
        errors.extend(check_file(path))
    if errors:
        print("\n".join(errors), file=sys.stderr)
        return 1
    print("OK: batas dependensi backend valid")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
