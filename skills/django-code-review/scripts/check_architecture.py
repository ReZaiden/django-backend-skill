#!/usr/bin/env python3
"""Static AST & pattern checker for Django architecture standard compliance."""

from __future__ import annotations

import argparse
import ast
import json
import sys
from dataclasses import asdict, dataclass
from pathlib import Path

FORBIDDEN_VIEW_BASES = frozenset(
    {
        "ModelViewSet",
        "ReadOnlyModelViewSet",
        "GenericViewSet",
        "ViewSet",
        "CreateAPIView",
        "ListAPIView",
        "RetrieveAPIView",
        "DestroyAPIView",
        "UpdateAPIView",
        "ListCreateAPIView",
        "RetrieveUpdateAPIView",
        "RetrieveDestroyAPIView",
        "RetrieveUpdateDestroyAPIView",
    }
)

FORBIDDEN_TEST_BASES = frozenset(
    {
        "TestCase",
        "APITestCase",
        "TransactionTestCase",
        "SimpleTestCase",
        "LiveServerTestCase",
        "APISimpleTestCase",
    }
)

HTTP_METHOD_NAMES = frozenset({"get", "post", "put", "patch", "delete"})


@dataclass(frozen=True)
class Violation:
    file: str
    line: int
    code: str
    severity: str
    message: str


def _name_of(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        return node.attr
    if isinstance(node, ast.Subscript):
        return _name_of(node.value)
    return ""


def _full_attr(node: ast.AST) -> str:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        prefix = _full_attr(node.value)
        return f"{prefix}.{node.attr}" if prefix else node.attr
    return ""


def _decorator_names(decorators: list[ast.expr]) -> set[str]:
    names: set[str] = set()
    for dec in decorators:
        if isinstance(dec, ast.Call):
            names.add(_name_of(dec.func))
        else:
            names.add(_name_of(dec))
    return names


def _is_abstract_model(class_node: ast.ClassDef) -> bool:
    for item in class_node.body:
        if isinstance(item, ast.ClassDef) and item.name == "Meta":
            for stmt in item.body:
                if isinstance(stmt, ast.Assign):
                    for target in stmt.targets:
                        if (
                            isinstance(target, ast.Name)
                            and target.id == "abstract"
                            and isinstance(stmt.value, ast.Constant)
                            and stmt.value.value is True
                        ):
                            return True
    return False


def _is_core_path(rel_parts: tuple[str, ...]) -> bool:
    return "core" in rel_parts


def _is_in_tests(rel_parts: tuple[str, ...], filename: str) -> bool:
    return "tests" in rel_parts or filename.startswith("test_") or filename.endswith("_test.py")


def _is_in_migrations(rel_parts: tuple[str, ...]) -> bool:
    return "migrations" in rel_parts


def _collect_on_commit_calls(tree: ast.AST) -> set[int]:
    """Collect AST node ids of Call nodes nested inside transaction.on_commit(...)."""
    protected: set[int] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and _full_attr(node.func) in {
            "transaction.on_commit",
            "on_commit",
        }:
            for sub in ast.walk(node):
                if isinstance(sub, ast.Call):
                    protected.add(id(sub))
    return protected


def check_file(path: Path, root: Path) -> list[Violation]:
    rel = path.relative_to(root)
    rel_str = rel.as_posix()
    parts = rel.parts
    filename = path.name
    violations: list[Violation] = []

    if _is_in_migrations(parts):
        return violations

    try:
        source = path.read_text(encoding="utf-8")
        tree = ast.parse(source, filename=rel_str)
    except (OSError, SyntaxError) as exc:
        violations.append(
            Violation(
                file=rel_str,
                line=1,
                code="ARCH000",
                severity="HIGH",
                message=f"Could not parse file: {exc}",
            )
        )
        return violations

    is_core = _is_core_path(parts)
    is_tests = _is_in_tests(parts, filename)

    # 1. Disallow selectors.py / selectors/
    if not is_tests and (filename == "selectors.py" or "selectors" in parts):
        violations.append(
            Violation(
                file=rel_str,
                line=1,
                code="ARCH001",
                severity="HIGH",
                message="Use 1:1 Repositories (repositories/) instead of selectors modules.",
            )
        )

    # 2. Tests must use pure pytest (no unittest.TestCase / APITestCase)
    if is_tests:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                for base in node.bases:
                    base_name = _name_of(base)
                    if base_name in FORBIDDEN_TEST_BASES:
                        violations.append(
                            Violation(
                                file=rel_str,
                                line=node.lineno,
                                code="TEST001",
                                severity="HIGH",
                                message=f"Class '{node.name}' inherits '{base_name}'; use pure pytest functions.",
                            )
                        )
        return violations

    # 3. API Views checks
    in_api_views = "api" in parts and (filename == "views.py" or "views" in parts)
    if in_api_views:
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                bases = {_name_of(b) for b in node.bases}
                for forbidden in bases & FORBIDDEN_VIEW_BASES:
                    violations.append(
                        Violation(
                            file=rel_str,
                            line=node.lineno,
                            code="API001",
                            severity="HIGH",
                            message=f"View '{node.name}' uses '{forbidden}'; inherit plain APIView instead.",
                        )
                    )
                if "APIView" in bases and not is_core:
                    cls_decs = _decorator_names(node.decorator_list)
                    has_cls_schema = "extend_schema_view" in cls_decs
                    for item in node.body:
                        if isinstance(item, ast.FunctionDef) and item.name in HTTP_METHOD_NAMES:
                            fn_decs = _decorator_names(item.decorator_list)
                            if not has_cls_schema and "extend_schema" not in fn_decs:
                                violations.append(
                                    Violation(
                                        file=rel_str,
                                        line=item.lineno,
                                        code="API002",
                                        severity="MEDIUM",
                                        message=f"Handler '{node.name}.{item.name}' is missing @extend_schema.",
                                    )
                                )
            elif isinstance(node, (ast.Import, ast.ImportFrom)):
                mod = node.module or "" if isinstance(node, ast.ImportFrom) else ""
                if ".repositories" in mod or mod.endswith("repositories"):
                    violations.append(
                        Violation(
                            file=rel_str,
                            line=node.lineno,
                            code="API003",
                            severity="HIGH",
                            message="Views must never import Repositories directly; call a Service instead.",
                        )
                    )
            elif isinstance(node, ast.Attribute) and node.attr == "objects":
                violations.append(
                    Violation(
                        file=rel_str,
                        line=node.lineno,
                        code="API004",
                        severity="HIGH",
                        message="Direct ORM access ('.objects') in API views is forbidden; delegate to Service -> Repository.",
                    )
                )

    # 4. Services checks (class-based only, no top-level public functions)
    in_services = (
        ("services" in parts or filename == "services.py")
        and filename != "__init__.py"
        and not is_core
    )
    if in_services:
        for item in tree.body:
            if isinstance(item, ast.FunctionDef) and not item.name.startswith("_"):
                violations.append(
                    Violation(
                        file=rel_str,
                        line=item.lineno,
                        code="SVC001",
                        severity="HIGH",
                        message=f"Function-based service '{item.name}' is forbidden; use a class-based Service with DI.",
                    )
                )

    # 5. Models checks (BaseModel inheritance & no deprecated check=/NullBooleanField)
    in_models = ("models" in parts or filename == "models.py") and filename != "__init__.py"
    if in_models and not is_core:
        for item in tree.body:
            if isinstance(item, ast.ClassDef) and not _is_abstract_model(item):
                bases = {_name_of(b) for b in item.bases}
                if bases & {
                    "TextChoices",
                    "IntegerChoices",
                    "Manager",
                    "BaseUserManager",
                    "QuerySet",
                }:
                    continue
                if "Meta" == item.name or item.name.endswith(("Manager", "QuerySet")):
                    continue
                if "BaseModel" not in bases:
                    violations.append(
                        Violation(
                            file=rel_str,
                            line=item.lineno,
                            code="MDL001",
                            severity="MEDIUM",
                            message=f"Model '{item.name}' does not inherit BaseModel directly.",
                        )
                    )

    # 6. Deprecated Django 5+ patterns anywhere
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            fn_name = _name_of(node.func)
            if fn_name == "CheckConstraint":
                for kw in node.keywords:
                    if kw.arg == "check":
                        violations.append(
                            Violation(
                                file=rel_str,
                                line=node.lineno,
                                code="MDL002",
                                severity="MEDIUM",
                                message="CheckConstraint(check=...) is deprecated in Django 5.1+; use condition=...",
                            )
                        )
            elif fn_name == "NullBooleanField":
                violations.append(
                    Violation(
                        file=rel_str,
                        line=node.lineno,
                        code="API005",
                        severity="MEDIUM",
                        message="NullBooleanField is deprecated; use BooleanField(allow_null=True).",
                    )
                )

    # 7. Celery checks
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef):
            fn_decs = _decorator_names(node.decorator_list)
            if "shared_task" in fn_decs:
                violations.append(
                    Violation(
                        file=rel_str,
                        line=node.lineno,
                        code="CEL001",
                        severity="MEDIUM",
                        message=f"Task '{node.name}' uses @shared_task directly; use two-phase shared_task(...)(_fn) for Pyright.",
                    )
                )

    in_services_or_signals = in_services or filename == "signals.py"
    if in_services_or_signals:
        protected_calls = _collect_on_commit_calls(tree)
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and node.func.attr in {"delay", "apply_async"}
                and id(node) not in protected_calls
            ):
                violations.append(
                    Violation(
                        file=rel_str,
                        line=node.lineno,
                        code="CEL002",
                        severity="HIGH",
                        message=f"Celery '.{node.func.attr}()' outside transaction.on_commit(...) risks race conditions.",
                    )
                )

    return violations


def scan_directory(target: Path) -> list[Violation]:
    violations: list[Violation] = []
    for py_file in sorted(target.rglob("*.py")):
        violations.extend(check_file(py_file, target))
    return violations


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Check Django apps/ directory for architectural standard compliance.",
    )
    parser.add_argument(
        "target",
        nargs="?",
        default="apps",
        help="Path to the Django apps directory (default: apps).",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="Output violations as JSON.",
    )
    args = parser.parse_args(argv)

    target = Path(args.target)
    if not target.exists():
        print(f"Error: target path '{target}' does not exist.", file=sys.stderr)
        return 2

    violations = scan_directory(target)

    if args.json:
        print(json.dumps([asdict(v) for v in violations], indent=2))
    elif not violations:
        print(f"OK: No architecture violations found in '{target}'.")
    else:
        for v in violations:
            print(f"[{v.severity}] {v.file}:{v.line} ({v.code}) {v.message}")
        print(f"\nFound {len(violations)} violation(s).")

    return 1 if violations else 0


if __name__ == "__main__":
    raise SystemExit(main())
