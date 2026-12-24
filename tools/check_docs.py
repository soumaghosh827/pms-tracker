"""Compare the code defaults listed in docs/rules.md with the code. Reads files only; imports nothing from them."""
import ast
import re
import sys
from pathlib import Path

ROW = re.compile(r"^\|[^|]*\|\s*`([^`:]+\.py):([^`]+)`\s*\|\s*`([^`]*)`\s*\|", re.MULTILINE)
MISSING = object()


def literal(node):
    try:
        return ast.literal_eval(node)
    except ValueError:  # not a plain value
        return MISSING


def lookup(tree, target):
    """target: CONSTANT, function.parameter or --command-line-option."""
    if target.startswith("--"):
        for n in ast.walk(tree):
            if (isinstance(n, ast.Call) and getattr(n.func, "attr", "") == "add_argument"
                    and n.args and literal(n.args[0]) == target):
                return next((literal(k.value) for k in n.keywords if k.arg == "default"), MISSING)
        return MISSING
    name, _, param = target.partition(".")
    for n in tree.body:
        if param and isinstance(n, ast.FunctionDef) and n.name == name:
            args = n.args.posonlyargs + n.args.args
            pairs = list(zip(args[len(args) - len(n.args.defaults):], n.args.defaults))
            pairs += [(a, d) for a, d in zip(n.args.kwonlyargs, n.args.kw_defaults) if d]
            return next((literal(d) for a, d in pairs if a.arg == param), MISSING)
        if not param and isinstance(n, ast.Assign) and any(getattr(t, "id", "") == name for t in n.targets):
            return literal(n.value)
    return MISSING


def check(text, root):
    rows = ROW.findall(text)
    if not rows:
        return ["no code defaults table found"]
    problems, trees = [], {}
    for file, target, expected in rows:
        path = Path(root) / file
        if file not in trees:
            trees[file] = ast.parse(path.read_text(encoding="utf-8-sig")) if path.is_file() else None
        actual = MISSING if trees[file] is None else lookup(trees[file], target)
        if actual is MISSING:
            problems.append(f"{file}:{target}: not found in the code")
        elif str(actual) != expected:
            problems.append(f"{file}:{target}: doc says {expected}, code has {actual}")
    return problems


def main():
    root = Path(__file__).resolve().parents[1]
    found = check((root / "docs" / "rules.md").read_text(encoding="utf-8"), root)
    print("\n".join(found) if found else "Docs match the code defaults.")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())
