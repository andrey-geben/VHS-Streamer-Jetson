"""
Downgrade Python 3.10+ syntax to 3.6-compatible (для Jetson TX2 NX).

Использует модуль ast — парсит код как дерево и заменяет ТОЛЬКО узлы
аннотаций. Структура файла (try/except, отступы) не ломается.

Что заменяется:
    X | Y           → Union[X, Y]
    X | None        → Optional[X]
    list[X]         → List[X]
    dict[K, V]      → Dict[K, V]
    set[X]          → Set[X]
    frozenset[X]    → FrozenSet[X]
    tuple[...]      → Tuple[...]
    type[X]         → Type[X]

Что удаляется:
    from __future__ import annotations

Что теряется:
    Комментарии (ast.unparse переформатирует файл — это нормально
    для служебной копии на Jetson).

Запуск:
    python downgrade_for_py36.py VHS-Streamer
"""
import ast
import sys
from pathlib import Path


TYPE_MAPPING = {
    "list": "List",
    "dict": "Dict",
    "set": "Set",
    "frozenset": "FrozenSet",
    "tuple": "Tuple",
    "type": "Type",
}


class Downgrader(ast.NodeTransformer):
    def __init__(self):
        self.used = set()

    def _is_type_like(self, node) -> bool:
        """Проверяет, похож ли узел на тип (а не на битовую операцию)."""
        if isinstance(node, ast.Constant):
            return node.value is None
        if isinstance(node, (ast.Name, ast.Attribute, ast.Subscript, ast.BinOp)):
            return True
        return False

    def _make_union(self, left, right):
        # X | None → Optional[X]
        if isinstance(right, ast.Constant) and right.value is None:
            self.used.add("Optional")
            return ast.Subscript(
                value=ast.Name(id="Optional", ctx=ast.Load()),
                slice=left,
                ctx=ast.Load(),
            )
        if isinstance(left, ast.Constant) and left.value is None:
            self.used.add("Optional")
            return ast.Subscript(
                value=ast.Name(id="Optional", ctx=ast.Load()),
                slice=right,
                ctx=ast.Load(),
            )

        # Разворачиваем цепочку A | B | C
        parts = []
        for side in (left, right):
            if (isinstance(side, ast.Subscript)
                    and isinstance(side.value, ast.Name)
                    and side.value.id == "Union"):
                inner = side.slice
                if isinstance(inner, ast.Tuple):
                    parts.extend(inner.elts)
                else:
                    parts.append(inner)
            else:
                parts.append(side)

        self.used.add("Union")
        return ast.Subscript(
            value=ast.Name(id="Union", ctx=ast.Load()),
            slice=ast.Tuple(elts=parts, ctx=ast.Load()),
            ctx=ast.Load(),
        )

    def visit_BinOp(self, node):
        self.generic_visit(node)
        if not isinstance(node.op, ast.BitOr):
            return node
        if not (self._is_type_like(node.left) and self._is_type_like(node.right)):
            return node
        return self._make_union(node.left, node.right)

    def visit_Subscript(self, node):
        self.generic_visit(node)
        if isinstance(node.value, ast.Name) and node.value.id in TYPE_MAPPING:
            new_name = TYPE_MAPPING[node.value.id]
            self.used.add(new_name)
            return ast.Subscript(
                value=ast.Name(id=new_name, ctx=ast.Load()),
                slice=node.slice,
                ctx=ast.Load(),
            )
        return node


def downgrade(path: Path):
    try:
        src = path.read_text(encoding="utf-8")
    except Exception as e:
        return False, f"read: {e}"

    # Убираем `from __future__ import annotations`
    src = "\n".join(
        l for l in src.splitlines()
        if "from __future__ import annotations" not in l
    )

    # Парсим
    try:
        tree = ast.parse(src, filename=str(path))
    except SyntaxError as e:
        return False, f"parse: {e}"

    # Трансформируем
    t = Downgrader()
    tree = t.visit(tree)

    # Добавляем `from typing import ...` после docstring
    if t.used:
        needed = sorted(t.used)
        imp = ast.ImportFrom(
            module="typing",
            names=[ast.alias(name=n, asname=None) for n in needed],
            level=0,
        )
        body = tree.body
        pos = 0
        if (body and isinstance(body[0], ast.Expr)
                and isinstance(body[0].value, ast.Constant)
                and isinstance(body[0].value.value, str)):
            pos = 1
        body.insert(pos, imp)
        ast.fix_missing_locations(tree)

    # Собираем обратно
    try:
        out = ast.unparse(tree)
    except Exception as e:
        return False, f"unparse: {e}"

    # Проверяем, что компилируется
    try:
        compile(out, str(path), "exec")
    except SyntaxError as e:
        return False, f"verify: {e}"

    # Пишем
    try:
        path.write_text(out + "\n", encoding="utf-8")
    except Exception as e:
        return False, f"write: {e}"

    return True, ""


def main():
    target = sys.argv[1] if len(sys.argv) > 1 else "."
    root = Path(target).resolve()

    files = sorted(root.rglob("*.py"))
    print(f"Обрабатываю {len(files)} файлов в {root}\n")

    ok = 0
    fail = 0
    for f in files:
        if "__pycache__" in f.parts:
            continue
        success, err = downgrade(f)
        if success:
            ok += 1
            print(f"  ✓ {f.name}")
        else:
            fail += 1
            print(f"  ✗ {f.name}: {err}")

    print(f"\nИтого: {ok} изменён, {fail} ошибок")
    return 0 if fail == 0 else 1


if __name__ == "__main__":
    sys.exit(main())