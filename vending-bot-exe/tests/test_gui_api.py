"""Static check that every CustomTkinter widget call in ``host/gui`` is legal.

Tk cannot be imported in this container (no ``libtk``), so the CustomTkinter
package source is parsed instead: for each ``ctk.CTkXxx(...)`` call in our GUI
code every keyword must appear in that widget's ``__init__`` signature (or in
the ``_valid_tk_*_attributes`` set the class forwards to the underlying tkinter
widget), and every ``ctk.Name`` we touch must be exported by the package.

This is what catches an API drift such as a renamed option before the user ever
sees an empty window.
"""

from __future__ import annotations

import ast
import site
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GUI_DIR = ROOT / "host" / "gui"


def customtkinter_root() -> Path | None:
    candidates: list[Path] = []
    for entry in list(getattr(site, "getsitepackages", lambda: [])()) + [site.getusersitepackages()]:
        if entry:
            candidates.append(Path(entry) / "customtkinter")
    candidates.append(Path(sys.prefix) / "Lib" / "site-packages" / "customtkinter")
    candidates.append(Path(sys.prefix) / "lib" / "site-packages" / "customtkinter")
    for path in candidates:
        if path.is_dir() and (path / "__init__.py").exists():
            return path
    return None


def exports(root: Path) -> set[str]:
    """Names ``import customtkinter as ctk`` actually provides."""
    tree = ast.parse((root / "__init__.py").read_text(encoding="utf-8"))
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                names.add(alias.asname or alias.name)
        elif isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name):
                    names.add(target.id)
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            names.add(node.name)
    return names


def class_spec(root: Path) -> dict[str, dict]:
    specs: dict[str, dict] = {}
    for path in (root / "windows").rglob("*.py"):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError:
            continue
        for cls in [n for n in tree.body if isinstance(n, ast.ClassDef) and n.name.startswith("CTk")]:
            init = next((n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "__init__"), None)
            if init is None:
                continue
            params = {a.arg for a in init.args.args[1:]}
            params |= {a.arg for a in init.args.kwonlyargs}
            if init.args.kwarg is not None:
                params.add("**")
            tk_attrs: set[str] = set()
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Assign)
                    and isinstance(node.targets[0], ast.Name)
                    and node.targets[0].id.startswith("_valid_tk")
                ):
                    try:
                        tk_attrs |= set(ast.literal_eval(node.value))
                    except Exception:
                        pass
            specs[cls.name] = {"params": params, "tk_attrs": tk_attrs, "file": path.name}
    return specs


BASE = {"master", "bg_color", "width", "height", "**"}


def gui_calls() -> list[tuple[str, str, set[str], int]]:
    calls = []
    for path in sorted(GUI_DIR.glob("*.py")):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Attribute)
                and isinstance(node.func.value, ast.Name)
                and node.func.value.id == "ctk"
            ):
                kwargs = {kw.arg for kw in node.keywords if kw.arg}
                calls.append((path.name, node.func.attr, kwargs, node.lineno))
    return calls


def test_ctk_exports_exist() -> None:
    root = customtkinter_root()
    if root is None:
        print("skip: customtkinter is not installed")
        return
    available = exports(root)
    used = set()
    for path in GUI_DIR.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "ctk":
                used.add(node.attr)
    missing = sorted(name for name in used if name not in available)
    assert not missing, f"customtkinter has no {missing} (available sample: {sorted(available)[:10]})"
    print(f"ok: {len(used)} ctk names used, all exported")


def test_constructor_kwargs_are_supported() -> None:
    root = customtkinter_root()
    if root is None:
        print("skip: customtkinter is not installed")
        return
    specs = class_spec(root)
    assert specs, "could not parse any CTk classes"
    problems: list[str] = []
    checked = 0
    for filename, name, kwargs, lineno in gui_calls():
        spec = specs.get(name)
        if spec is None:
            continue  # helper classes (CTkCanvas) or non-widget callables
        allowed = spec["params"] | spec["tk_attrs"] | BASE
        if "**" not in spec["params"] or "**" not in allowed:
            # strict signature: every keyword must be named
            unknown = kwargs - allowed
        else:
            unknown = kwargs - allowed
        if unknown:
            problems.append(f"{filename}:{lineno} ctk.{name}() unknown kwargs {sorted(unknown)}")
        checked += 1
    assert not problems, "\n".join(problems)
    print(f"ok: {checked} widget constructor calls match the installed customtkinter API")


def _run_all() -> int:
    failures = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
            except AssertionError as exc:
                failures += 1
                print(f"FAIL {name}: {exc}")
            else:
                pass
    print(f"\n{'PASSED' if not failures else 'FAILED'} - {failures} failure(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(_run_all())
