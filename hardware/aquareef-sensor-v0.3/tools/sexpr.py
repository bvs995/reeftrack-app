"""Lector/escritor mínimo de S-expressions (formato de archivos KiCad)."""
import re

_TOKEN = re.compile(r'\s*(?:(\()|(\))|("(?:[^"\\]|\\.)*")|([^\s()"]+))')


class Sym(str):
    """Átomo sin comillas (palabra clave o número)."""


def parse(text):
    pos, stack, cur = 0, [], []
    while True:
        m = _TOKEN.match(text, pos)
        if not m or m.end() == pos:
            break
        pos = m.end()
        op, cl, st, at = m.groups()
        if op:
            stack.append(cur)
            cur = []
        elif cl:
            done = cur
            cur = stack.pop()
            cur.append(done)
        elif st is not None:
            cur.append(st[1:-1].replace('\\"', '"').replace("\\\\", "\\"))
        elif at is not None:
            cur.append(Sym(at))
    return cur[0] if len(cur) == 1 else cur


def dump(node, indent=0):
    if isinstance(node, list):
        if not node:
            return "()"
        simple = all(not isinstance(x, list) for x in node)
        if simple:
            return "(" + " ".join(dump(x) for x in node) + ")"
        parts = [dump(node[0])]
        out = "(" + parts[0]
        for x in node[1:]:
            if isinstance(x, list):
                out += "\n" + "  " * (indent + 1) + dump(x, indent + 1)
            else:
                out += " " + dump(x)
        return out + ")"
    if isinstance(node, Sym):
        return str(node)
    if isinstance(node, (int, float)):
        return fmt(node)
    s = str(node).replace("\\", "\\\\").replace('"', '\\"')
    return f'"{s}"'


def fmt(v):
    if isinstance(v, float):
        s = f"{v:.4f}".rstrip("0").rstrip(".")
        return "0" if s in ("-0", "") else s
    return str(v)


def find(node, key):
    for x in node:
        if isinstance(x, list) and x and x[0] == key:
            yield x


def first(node, key):
    return next(find(node, key), None)
