"""Inventory broad Python exception handlers without importing product modules."""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
from collections import Counter
from collections.abc import Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "docs/audits/broad-exceptions-baseline.json"
BROAD = {"Exception", "BaseException"}


@dataclass(frozen=True)
class Handler:
    path: str
    symbol: str
    line: int
    caught: str
    fingerprint: str


def _broad(node: ast.expr | None) -> bool:
    match node:
        case None:
            return True  # bare except
        case ast.Name(id=name):
            return name in BROAD
        case ast.Attribute(value=ast.Name(id="builtins"), attr=name):
            return name in BROAD
        case ast.Tuple(elts=items):
            return any(_broad(item) for item in items)
        case _:
            return False


def scan_source(source: str, path: str) -> Iterator[Handler]:
    def visit(node: ast.AST, scope: tuple[str, ...] = ()) -> Iterator[Handler]:
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            scope = (*scope, node.name)
        if isinstance(node, ast.ExceptHandler) and _broad(node.type):
            # Ignore files and line numbers so moving an unchanged handler during a
            # refactor is not flagged; count identical handlers rather than deduping.
            digest = hashlib.sha256(ast.dump(node, include_attributes=False).encode()).hexdigest()
            yield Handler(
                path,
                ".".join(scope) or "<module>",
                node.lineno,
                ast.unparse(node.type) if node.type is not None else "bare",
                digest,
            )
        for child in ast.iter_child_nodes(node):
            yield from visit(child, scope)

    yield from visit(ast.parse(source, filename=path))


def scan_tree(root: Path) -> list[Handler]:
    product = root / "control_lab"
    if not product.is_dir():
        raise FileNotFoundError(f"Pacote Python ausente: {product}")
    return [
        handler
        for path in sorted(product.rglob("*.py"))
        for handler in scan_source(
            path.read_text(encoding="utf-8"), path.relative_to(root).as_posix()
        )
    ]


def unreviewed(current: list[Handler], baseline: list[dict[str, object]]) -> list[Handler]:
    remaining = Counter(str(item["fingerprint"]) for item in baseline)
    result = []
    for handler in current:
        if remaining[handler.fingerprint]:
            remaining[handler.fingerprint] -= 1
        else:
            result.append(handler)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--json", action="store_true", help="Emite o inventário bruto, sem alterar o baseline."
    )
    args = parser.parse_args()
    current = scan_tree(ROOT)
    if args.json:
        print(json.dumps([asdict(h) for h in current], indent=2))
        return 0
    baseline = json.loads(BASELINE.read_text(encoding="utf-8"))
    extra = unreviewed(current, baseline["handlers"])
    for h in extra:
        print(f"{h.path}:{h.line}: {h.symbol}: captura abrangente não revisada ({h.caught})")
    if extra:
        print("Prefira uma exceção específica ou registre diagnóstico e revisão F9.")
        return 1
    print(f"{len(current)} capturas abrangentes inventariadas; nenhuma nova ou modificada.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
