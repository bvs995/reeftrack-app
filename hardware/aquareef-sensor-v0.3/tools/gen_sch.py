"""Genera aquareef-sensor.kicad_sch a partir de design.py.

Cada pin recibe una etiqueta con el nombre de su red (sin cables dibujados); KiCad conecta
las etiquetas iguales. Uso: python3 gen_sch.py <carpeta_simbolos_kicad> <salida.kicad_sch>
"""
import sys
import uuid
from pathlib import Path

from sexpr import Sym, parse, dump, find, first, fmt
from design import PARTS

PROJECT = "aquareef-sensor"
S = Sym


def uid():
    return str(uuid.uuid4())


_libs = {}


def load_symbol(libdir, lib_id):
    lib, name = lib_id.split(":")
    if lib not in _libs:
        _libs[lib] = parse(Path(libdir, lib + ".kicad_sym").read_text())
    tree = _libs[lib]
    syms = {s[1]: s for s in find(tree, "symbol")}
    sym = syms[name]
    ext = first(sym, "extends")
    if ext:  # símbolo derivado: copiar gráficos y pines del padre
        parent = syms[ext[1]]
        own_props = {p[1]: p for p in find(sym, "property")}
        out = [S("symbol"), lib_id]
        for x in parent[2:]:
            if isinstance(x, list) and x[0] == "property":
                out.append(own_props.pop(x[1], x))
            elif isinstance(x, list) and x[0] == "symbol":
                unit = list(x)
                unit[1] = unit[1].replace(ext[1], name, 1)
                out.append(unit)
            else:
                out.append(x)
        out.extend(own_props.values())
        return out
    out = list(sym)
    out[1] = lib_id
    return out


def pins_of(sym):
    """{numero: (x, y, angulo)} en coordenadas de la biblioteca (Y hacia arriba)."""
    res = {}
    for unit in find(sym, "symbol"):
        for p in find(unit, "pin"):
            at = first(p, "at")
            num = first(p, "number")[1]
            res[num] = (float(at[1]), float(at[2]), int(float(at[3])) if len(at) > 3 else 0)
    return res


def prop(name, value, x, y, hide=False):
    eff = [S("effects"), [S("font"), [S("size"), 1.27, 1.27]]]
    if hide:
        eff.append([S("hide"), S("yes")])
    return [S("property"), name, value, [S("at"), x, y, 0], eff]


def main(libdir, out_path):
    root = uid()
    lib_symbols = [S("lib_symbols")]
    seen = set()
    items = []

    col_w, row_h, cols = 55.88, 40.64, 6
    x0, y0 = 30.48, 50.8
    for i, (ref, value, lib_id, fp, pinmap, desc) in enumerate(PARTS):
        sym = load_symbol(libdir, lib_id)
        if lib_id not in seen:
            seen.add(lib_id)
            lib_symbols.append(sym)
        pins = pins_of(sym)
        X = x0 + (i % cols) * col_w
        Y = y0 + (i // cols) * row_h
        inst = [S("symbol"), [S("lib_id"), lib_id], [S("at"), X, Y, 0], [S("unit"), 1],
                [S("exclude_from_sim"), S("no")], [S("in_bom"), S("no") if ref.startswith("H") else S("yes")],
                [S("on_board"), S("yes")], [S("dnp"), S("no")], [S("uuid"), uid()],
                prop("Reference", ref, X + 3.81, Y - 6.35),
                prop("Value", value, X + 3.81, Y + 6.35),
                prop("Footprint", fp, X, Y, True),
                prop("Datasheet", "", X, Y, True),
                prop("Description", desc, X, Y, True)]
        for num in pins:
            inst.append([S("pin"), num, [S("uuid"), uid()]])
        inst.append([S("instances"), [S("project"), PROJECT,
                     [S("path"), "/" + root, [S("reference"), ref], [S("unit"), 1]]]])
        items.append(inst)

        for num, (px, py, ang) in pins.items():
            sx, sy = X + px, Y - py
            net = pinmap.get(int(num)) if num.isdigit() else None
            if net is None:
                items.append([S("no_connect"), [S("at"), sx, sy], [S("uuid"), uid()]])
                continue
            out_ang = (ang + 180) % 360
            just = S("left") if out_ang in (0, 90) else S("right")
            items.append([S("global_label"), net, [S("shape"), S("passive")], [S("at"), sx, sy, out_ang],
                          [S("fields_autoplaced"), S("yes")],
                          [S("effects"), [S("font"), [S("size"), 1.27, 1.27]], [S("justify"), just]],
                          [S("uuid"), uid()],
                          [S("property"), "Intersheetrefs", "${INTERSHEET_REFS}", [S("at"), sx, sy, 0],
                           [S("effects"), [S("font"), [S("size"), 1.27, 1.27]], [S("hide"), S("yes")]]]])

    notas = [
        "AquaReef Sensor v0.3 — placa portadora para Waveshare ESP32-C6-LCD-1.47",
        "GPIO: 0=corte de luz, 1=Trig, 2=fuga, 3=zumbador, 17=silencio, 18=Echo, 19/20=I2C, 23=1-Wire",
        "GPIO16 (TXD) queda libre a propósito: en reposo está en alto y haría sonar el zumbador al arrancar.",
    ]
    for k, t in enumerate(notas):
        items.append([S("text"), t, [S("exclude_from_sim"), S("no")], [S("at"), 25.4, 20.32 + k * 5.08, 0],
                      [S("effects"), [S("font"), [S("size"), 2.0 if k == 0 else 1.5, 2.0 if k == 0 else 1.5]],
                       [S("justify"), S("left"), S("bottom")]], [S("uuid"), uid()]])

    doc = [S("kicad_sch"), [S("version"), 20231120], [S("generator"), "aquareef_gen"],
           [S("generator_version"), "1.0"], [S("uuid"), root], [S("paper"), "A3"],
           [S("title_block"), [S("title"), "AquaReef Sensor"], [S("rev"), "0.3"],
            [S("company"), "Pixel Reef Studio"]],
           lib_symbols, *items,
           [S("sheet_instances"), [S("path"), "/", [S("page"), "1"]]]]
    Path(out_path).write_text(dump(doc) + "\n")
    return root


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
