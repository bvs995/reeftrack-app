#!/usr/bin/env python3
"""Genera un diagrama de conexiones por cada dispositivo del prototipo (ESP32 DevKit).

Salida: ../conexiones/1-temperatura.svg ... 4-relevador.svg y ../conexiones/index.html
Uso:    python3 tools/gen_conexiones_por_sensor.py
"""
from pathlib import Path
from html import escape

OUT = Path(__file__).resolve().parent.parent / "conexiones"

C = {
    "5v": "#d32f2f", "3v3": "#ef6c00", "gnd": "#212121",
    "amarillo": "#f9a825", "azul": "#1e88e5", "verde": "#2e7d32",
    "morado": "#8e24aa", "cian": "#00838f", "gris": "#757575",
}
BG = "#fbfaf7"


def t(x, y, s, size=14, anchor="start", weight="normal", fill="#222"):
    return (f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
            f'font-weight="{weight}" fill="{fill}">{escape(s)}</text>')


def wire(pts, color):
    p = " ".join(f"{x},{y}" for x, y in pts)
    return (f'<polyline points="{p}" fill="none" stroke="#fff" stroke-width="8" '
            f'stroke-linejoin="round" stroke-linecap="round"/>'
            f'<polyline points="{p}" fill="none" stroke="{color}" stroke-width="4" '
            f'stroke-linejoin="round" stroke-linecap="round"/>')


def dot(x, y, color="#222"):
    return f'<circle cx="{x}" cy="{y}" r="6" fill="{color}" stroke="#fff" stroke-width="2"/>'


def block(x, y, w, h, title, sub, fill):
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="12" fill="{fill}" stroke="#333" stroke-width="2"/>'
    s += t(x + w / 2, y - 26, title, 17, "middle", "bold")
    if sub:
        s += t(x + w / 2, y - 8, sub, 12, "middle", fill="#555")
    return s


def pin(x, y, label, side, color, note=""):
    """Pin en el borde de un bloque. side='r' → borde derecho, 'l' → borde izquierdo."""
    s = f'<rect x="{x - 7}" y="{y - 7}" width="14" height="14" rx="3" fill="{color}" stroke="#fff" stroke-width="2"/>'
    if side == "r":
        s += t(x - 16, y + 5, label, 14, "end", "bold", "#fff")
        if note:
            s += t(x - 16, y + 20, note, 11, "end", fill="#cfd8dc")
    else:
        s += t(x + 16, y + 5, label, 14, "start", "bold", "#fff")
        if note:
            s += t(x + 16, y + 20, note, 11, "start", fill="#cfd8dc")
    return s


def res_h(cx, y, name, value):
    return (f'<rect x="{cx - 30}" y="{y - 11}" width="60" height="22" rx="5" fill="#e8d3a8" stroke="#5d4037" stroke-width="2"/>'
            f'<rect x="{cx - 18}" y="{y - 11}" width="5" height="22" fill="#8d6e63"/>'
            f'<rect x="{cx - 5}" y="{y - 11}" width="5" height="22" fill="#212121"/>'
            f'<rect x="{cx + 8}" y="{y - 11}" width="5" height="22" fill="#d32f2f"/>'
            + t(cx, y - 18, f"{name}  {value}", 13, "middle", "bold", "#5d4037"))


def res_v(x, cy, name, value, label_side="r"):
    s = (f'<rect x="{x - 11}" y="{cy - 28}" width="22" height="56" rx="5" fill="#e8d3a8" stroke="#5d4037" stroke-width="2"/>'
         f'<rect x="{x - 11}" y="{cy - 16}" width="22" height="5" fill="#8d6e63"/>'
         f'<rect x="{x - 11}" y="{cy - 3}" width="22" height="5" fill="#212121"/>'
         f'<rect x="{x - 11}" y="{cy + 10}" width="22" height="5" fill="#d32f2f"/>')
    if label_side == "r":
        s += t(x + 18, cy - 2, name, 13, "start", "bold", "#5d4037") + t(x + 18, cy + 14, value, 13, "start", "bold", "#5d4037")
    else:
        s += t(x - 18, cy - 2, name, 13, "end", "bold", "#5d4037") + t(x - 18, cy + 14, value, 13, "end", "bold", "#5d4037")
    return s


def steps(x, y, title, lines, width):
    s = f'<rect x="{x}" y="{y}" width="{width}" height="{40 + 26 * len(lines)}" rx="10" fill="#fff" stroke="#ddd"/>'
    s += t(x + 18, y + 28, title, 15, weight="bold")
    for i, ln in enumerate(lines):
        s += t(x + 18, y + 56 + 26 * i, f"{i + 1}.  {ln}", 14)
    return s


def note_box(x, y, w, lines, fill="#fff3e0", stroke="#ef6c00"):
    h = 18 + 20 * len(lines)
    s = f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="{fill}" stroke="{stroke}" stroke-width="1.5"/>'
    for i, ln in enumerate(lines):
        s += t(x + 12, y + 24 + 20 * i, ln, 13, weight="bold" if i == 0 else "normal")
    return s


def doc(w, h, title, sub, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'font-family="Helvetica, Arial, sans-serif">'
            f'<rect width="{w}" height="{h}" fill="{BG}"/>'
            + t(w / 2, 36, title, 22, "middle", "bold")
            + t(w / 2, 60, sub, 13, "middle", fill="#555")
            + body + "</svg>\n")


ESP = "#263238"
MOD = "#1b5e20"


def esp_block(x, y, w, h):
    return block(x, y, w, h, "ESP32 DevKit", "en su placa de expansión", ESP)


# ---------------------------------------------------------------- 1. DS18B20
def temperatura():
    W, top, st = 940, 170, 80
    r = [top + st * i for i in range(3)]
    ex, sx = 270, 660
    b = esp_block(40, 120, ex - 40, 230)
    b += block(sx, 120, 240, 230, "Sonda DS18B20", "cable de 3 hilos", "#37474f")
    b += wire([(ex, r[0]), (sx, r[0])], C["3v3"])
    b += wire([(ex, r[1]), (sx, r[1])], C["amarillo"])
    b += wire([(ex, r[2]), (sx, r[2])], C["gnd"])
    rx = 470
    b += wire([(rx, r[0]), (rx, r[1])], C["gris"])
    b += res_v(rx, (r[0] + r[1]) / 2, "R1", "4.7 kΩ")
    b += dot(rx, r[0], C["3v3"]) + dot(rx, r[1], C["amarillo"])
    b += pin(ex, r[0], "3V3", "r", C["3v3"])
    b += pin(ex, r[1], "GPIO4", "r", C["amarillo"], "datos")
    b += pin(ex, r[2], "GND", "r", C["gnd"])
    b += pin(sx, r[0], "rojo", "l", C["3v3"], "VCC")
    b += pin(sx, r[1], "amarillo", "l", C["amarillo"], "DATOS")
    b += pin(sx, r[2], "negro", "l", C["gnd"], "GND")
    b += steps(40, 400, "Pasos", [
        "Cable rojo de la sonda → pin 3V3 (no a 5V).",
        "Cable amarillo (datos) → GPIO4.",
        "Cable negro → GND.",
        "R1 de 4.7 kΩ: una pata en el cable amarillo (GPIO4) y la otra en 3V3.",
        "Sin R1 la sonda no responde y el Monitor Serie dice «Temp1: error».",
    ], W - 80)
    b += note_box(40, 590, W - 80, [
        "Si tu sonda trae otros colores",
        "Suele ser rojo = VCC, negro = GND y blanco o amarillo = datos.",
        "Si la sonda se calienta al conectarla, desconéctala de inmediato: está al revés.",
    ])
    return doc(W, 700, "1 · Temperatura — sonda DS18B20", "Solo esta pieza conectada al ESP32", b)


# ---------------------------------------------------------------- 2. JSN-SR04T
def nivel():
    W, top, st = 940, 170, 80
    r = [top + st * i for i in range(4)]
    ex, sx = 270, 660
    b = esp_block(40, 120, ex - 40, 310)
    b += block(sx, 120, 240, 310, "JSN-SR04T", "placa del sensor ultrasónico", MOD)
    b += wire([(ex, r[0]), (sx, r[0])], C["5v"])
    b += wire([(ex, r[1]), (sx, r[1])], C["azul"])
    b += wire([(ex, r[2]), (sx, r[2])], C["verde"])
    b += wire([(ex, r[3]), (sx, r[3])], C["gnd"])
    b += res_h(560, r[2], "R2", "1 kΩ")
    nx = 430
    b += wire([(nx, r[2]), (nx, r[3])], C["gris"])
    b += res_v(nx, (r[2] + r[3]) / 2, "R3", "2 kΩ", "l")
    b += dot(nx, r[2], C["verde"]) + dot(nx, r[3], C["gnd"])
    b += pin(ex, r[0], "VIN (5V)", "r", C["5v"])
    b += pin(ex, r[1], "GPIO5", "r", C["azul"], "Trig")
    b += pin(ex, r[2], "GPIO18", "r", C["verde"], "Echo")
    b += pin(ex, r[3], "GND", "r", C["gnd"])
    b += pin(sx, r[0], "5V", "l", C["5v"])
    b += pin(sx, r[1], "Trig", "l", C["azul"])
    b += pin(sx, r[2], "Echo", "l", C["verde"])
    b += pin(sx, r[3], "GND", "l", C["gnd"])
    # sonda impermeable
    b += f'<line x1="900" y1="275" x2="922" y2="275" stroke="#333" stroke-width="5"/>'
    b += f'<circle cx="928" cy="275" r="10" fill="#555" stroke="#222" stroke-width="2"/>'
    b += t(888, 300, "sonda impermeable →", 11, "end", fill="#c8e6c9")
    b += t(888, 314, "va en su conector", 11, "end", fill="#c8e6c9")
    b += steps(40, 470, "Pasos", [
        "5V de la placa del sensor → VIN (5V) del ESP32.",
        "Trig → GPIO5.",
        "Echo → R2 de 1 kΩ → GPIO18.",
        "Del lado de GPIO18 (entre R2 y el ESP32), R3 de 2 kΩ a GND. Si no tienes 2 kΩ, usa dos de 1 kΩ en serie.",
        "GND → GND.",
    ], W - 80)
    b += note_box(40, 660, W - 80, [
        "Por qué R2 y R3",
        "Echo sale a 5 V y el ESP32 solo aguanta 3.3 V. R2 y R3 bajan la señal a unos 3.3 V.",
        "Coloca la sonda al menos a 25 cm del agua: más cerca no mide (zona ciega).",
    ])
    return doc(W, 770, "2 · Nivel — sensor ultrasónico JSN-SR04T", "Solo esta pieza conectada al ESP32", b)


# ---------------------------------------------------------------- 3. pH
def ph():
    W, top, st = 1120, 170, 64
    r = [top + st * i for i in range(8)]
    ex, ax, ax2, px = 250, 420, 590, 820
    b = esp_block(40, 120, ex - 40, r[7] + 40 - 120)
    b += block(ax, 120, ax2 - ax, r[4] + 40 - 120, "ADS1115", "convertidor analógico", "#0d47a1")
    b += block(px, r[0] - 40, 200, r[7] + 40 - (r[0] - 40), "Módulo de pH", "placa con conector BNC", MOD)
    # ESP -> ADS
    b += wire([(ex, r[0]), (ax, r[0])], C["3v3"])
    b += wire([(ex, r[1]), (ax, r[1])], C["morado"])
    b += wire([(ex, r[2]), (ax, r[2])], C["cian"])
    b += wire([(ex, r[4]), (ax, r[4])], C["gnd"])
    # ADDR -> GND del ADS
    jx = 385
    b += wire([(ax, r[3]), (jx, r[3]), (jx, r[4])], C["gnd"])
    b += dot(jx, r[4], C["gnd"])
    # ESP -> módulo de pH
    b += wire([(ex, r[6]), (px, r[6])], C["gnd"])
    b += wire([(ex, r[7]), (px, r[7])], C["5v"])
    # Po -> R4 -> A0, R5 a GND
    b += wire([(px, r[2]), (ax2, r[2])], C["amarillo"])
    b += res_h(745, r[2], "R4", "10 kΩ")
    nx = 650
    b += wire([(nx, r[2]), (nx, r[6])], C["gris"])
    b += res_v(nx, (r[2] + r[6]) / 2, "R5", "20 kΩ")
    b += dot(nx, r[2], C["amarillo"]) + dot(nx, r[6], C["gnd"])
    # pines ESP
    b += pin(ex, r[0], "3V3", "r", C["3v3"])
    b += pin(ex, r[1], "GPIO22", "r", C["morado"], "SCL")
    b += pin(ex, r[2], "GPIO21", "r", C["cian"], "SDA")
    b += pin(ex, r[4], "GND", "r", C["gnd"])
    b += pin(ex, r[6], "GND", "r", C["gnd"], "otro pin GND")
    b += pin(ex, r[7], "VIN (5V)", "r", C["5v"])
    # pines ADS
    b += pin(ax, r[0], "VDD", "l", C["3v3"])
    b += pin(ax, r[1], "SCL", "l", C["morado"])
    b += pin(ax, r[2], "SDA", "l", C["cian"])
    b += pin(ax, r[3], "ADDR", "l", C["gnd"])
    b += pin(ax, r[4], "GND", "l", C["gnd"])
    b += pin(ax2, r[2], "A0", "r", C["amarillo"])
    b += t((ax + ax2) / 2, r[3] + 26, "A1–A3 libres", 11, "middle", fill="#bbdefb")
    # pines pH
    b += pin(px, r[0], "To", "l", C["gris"], "sin conectar")
    b += pin(px, r[1], "Do", "l", C["gris"], "sin conectar")
    b += pin(px, r[2], "Po", "l", C["amarillo"], "señal de pH")
    b += pin(px, r[6], "G", "l", C["gnd"], "GND")
    b += pin(px, r[7], "V+", "l", C["5v"], "5V")
    # electrodo BNC
    ey = r[4]
    b += f'<rect x="{px + 200}" y="{ey - 14}" width="22" height="28" rx="4" fill="#b0bec5" stroke="#333" stroke-width="2"/>'
    b += f'<polyline points="{px + 222},{ey} {px + 250},{ey} {px + 250},{ey + 60}" fill="none" stroke="#333" stroke-width="5"/>'
    b += f'<rect x="{px + 240}" y="{ey + 60}" width="20" height="90" rx="9" fill="#e0f2f1" stroke="#333" stroke-width="2"/>'
    b += t(px + 250, ey + 170, "electrodo", 12, "middle", "bold")
    b += t(px + 211, ey - 22, "BNC", 11, "middle", "bold")
    sy = r[7] + 80
    b += steps(40, sy, "Pasos", [
        "ADS1115: VDD → 3V3 (¡no a 5V!), GND → GND.",
        "ADS1115: SCL → GPIO22, SDA → GPIO21.",
        "ADS1115: ADDR → su propio pin GND (así queda en la dirección 0x48).",
        "Módulo de pH: V+ → VIN (5V), G → GND.",
        "Po → R4 de 10 kΩ → A0 del ADS1115.",
        "Del lado de A0, R5 de 20 kΩ a GND (o dos de 10 kΩ en serie).",
        "To y Do sin conectar. Enrosca el electrodo en el conector BNC.",
    ], W - 80)
    b += note_box(40, sy + 240, W - 80, [
        "Por qué R4 y R5",
        "Po puede llegar a 5 V y el ADS1115, alimentado a 3.3 V, no aguanta más de 3.3 V. R4 y R5 la reducen a 2/3.",
        "El orden de los pines en tu módulo puede ser distinto: guíate por el nombre impreso. Si trae dos G, usa cualquiera.",
    ])
    return doc(W, sy + 340, "3 · pH — módulo de pH + ADS1115", "El módulo de pH no va directo al ESP32: pasa por el ADS1115", b)


# ---------------------------------------------------------------- 4. Relevador
def relevador():
    W, top, st = 940, 170, 80
    r = [top + st * i for i in range(3)]
    ex, sx = 270, 620
    b = esp_block(40, 120, ex - 40, 230)
    b += block(sx, 120, 220, 230, "Relevador 1 canal", "módulo de 5 V", "#0d47a1")
    b += wire([(ex, r[0]), (sx, r[0])], C["5v"])
    b += wire([(ex, r[1]), (sx, r[1])], C["gnd"])
    b += wire([(ex, r[2]), (sx, r[2])], C["azul"])
    b += pin(ex, r[0], "VIN (5V)", "r", C["5v"])
    b += pin(ex, r[1], "GND", "r", C["gnd"])
    b += pin(ex, r[2], "GPIO26", "r", C["azul"])
    b += pin(sx, r[0], "VCC", "l", C["5v"])
    b += pin(sx, r[1], "GND", "l", C["gnd"])
    b += pin(sx, r[2], "IN", "l", C["azul"])
    # bornes de carga
    for i, name in enumerate(["NO", "COM", "NC"]):
        y = r[0] + i * st
        b += f'<rect x="{sx + 206}" y="{y - 14}" width="28" height="28" rx="4" fill="#90caf9" stroke="#333" stroke-width="2"/>'
        b += f'<circle cx="{sx + 220}" cy="{y}" r="7" fill="#cfd8dc" stroke="#333" stroke-width="1.5"/>'
        b += f'<line x1="{sx + 215}" y1="{y}" x2="{sx + 225}" y2="{y}" stroke="#333" stroke-width="2"/>'
        b += t(sx + 196, y + 5, name, 14, "end", "bold", "#fff")
    b += t(sx + 110, 372, "lado de carga: déjalo libre al probar", 12, "middle", fill="#555")
    b += steps(40, 400, "Pasos", [
        "VCC → VIN (5V).",
        "GND → GND.",
        "IN → GPIO26.",
        "En el Monitor Serie escribe «rele on» y «rele off»: debe sonar un clic y prender su LED.",
        "Si funciona al revés, cambia RELE_ACTIVO_EN_BAJO a false en el programa.",
    ], W - 80)
    b += note_box(40, 590, W - 80, [
        "Seguridad",
        "Para probar no conectes nada en NO, COM y NC: basta con oír el clic.",
        "No conectes 127 V en la mesa. Eso va después, dentro de una caja cerrada y con fusible.",
    ], fill="#ffebee", stroke="#c62828")
    return doc(W, 700, "4 · Relevador de 1 canal", "Solo esta pieza conectada al ESP32", b)


# ---------------------------------------------------------------- 5. Pantalla 1602A
def tag(x, y, label, color):
    w = 12 + 9 * len(label)
    return (f'<rect x="{x - w / 2}" y="{y - 12}" width="{w}" height="24" rx="6" fill="{color}"/>'
            + t(x, y + 5, label, 13, "middle", "bold", "#fff"))


def pantalla():
    W = 960
    ys = {1: 170, 2: 210, 3: 250}
    y = 350
    for n in range(4, 17):
        ys[n] = y
        y += 40
    ex, lx = 270, 680
    bot = ys[16] + 34
    b = esp_block(40, 130, ex - 40, bot - 130)
    b += block(lx, 130, 240, bot - 130, "Pantalla 1602A", "pines 1 a 16, de arriba abajo", "#33691e")
    # (pin LCD, nombre, nota, pin ESP o None, nota ESP, color)
    filas = [
        (1, "1 VSS", "GND", "GND", "", C["gnd"]),
        (2, "2 VDD", "5V", "VIN (5V)", "", C["5v"]),
        (4, "4 RS", "", "GPIO13", "RS", C["azul"]),
        (5, "5 RW", "a GND", "GND", "otro pin GND", C["gnd"]),
        (6, "6 E", "", "GPIO14", "E", C["morado"]),
        (11, "11 D4", "", "GPIO27", "D4", C["verde"]),
        (12, "12 D5", "", "GPIO25", "D5", C["amarillo"]),
        (13, "13 D6", "", "GPIO33", "D6", C["cian"]),
        (14, "14 D7", "", "GPIO32", "D7", "#6d4c41"),
        (15, "15 A", "luz +", "VIN (5V)", "otro pin 5V", C["5v"]),
        (16, "16 K", "luz −", "GND", "otro pin GND", C["gnd"]),
    ]
    for n, lname, lnote, ename, enote, col in filas:
        b += wire([(ex, ys[n]), (lx, ys[n])], col)
    b += res_h(560, ys[15], "R6", "220 Ω")
    # potenciómetro de contraste
    py = ys[3] + 48
    b += wire([(470, ys[3]), (lx, ys[3])], C["gris"])
    b += wire([(400, py), (370, py)], C["gnd"]) + wire([(540, py), (570, py)], C["5v"])
    b += f'<rect x="400" y="{py - 13}" width="140" height="26" rx="6" fill="#455a64" stroke="#222" stroke-width="2"/>'
    b += f'<circle cx="470" cy="{py}" r="9" fill="#cfd8dc" stroke="#222" stroke-width="2"/>'
    b += f'<line x1="470" y1="{py - 13}" x2="470" y2="{ys[3]}" stroke="#757575" stroke-width="4"/>'
    b += dot(470, ys[3], C["gris"])
    b += tag(345, py, "GND", C["gnd"]) + tag(592, py, "5V", C["5v"])
    b += t(470, py + 32, "potenciómetro 10 kΩ (pata central → V0)", 12, "middle", "bold", "#455a64")
    for n, lname, lnote, ename, enote, col in filas:
        b += pin(ex, ys[n], ename, "r", col, enote)
        b += pin(lx, ys[n], lname, "l", col, lnote)
    b += pin(lx, ys[3], "3 V0", "l", C["gris"], "contraste")
    for n, name in [(7, "7 D0"), (8, "8 D1"), (9, "9 D2"), (10, "10 D3")]:
        b += pin(lx, ys[n], name, "l", "#9e9e9e", "sin conectar")
    sy = bot + 40
    b += steps(40, sy, "Pasos (con el USB desconectado)", [
        "Pin 1 VSS → GND y pin 2 VDD → VIN (5V). A 3.3 V casi no se ve.",
        "Potenciómetro de 10 kΩ: patas de los extremos a 5V y GND; la del centro al pin 3 V0.",
        "Pin 4 RS → GPIO13 y pin 6 E → GPIO14.",
        "Pin 5 RW → GND. Así el ESP32 solo escribe y la pantalla nunca le manda 5 V.",
        "Pines 11 a 14 (D4–D7) → GPIO27, GPIO25, GPIO33 y GPIO32. D0–D3 sin conectar.",
        "Pin 15 A → R6 de 220 Ω → VIN (5V). Pin 16 K → GND.",
        "Conecta el USB y gira el potenciómetro hasta ver letras (o una fila de cuadros).",
    ], W - 80)
    b += note_box(40, sy + 240, W - 80, [
        "Si no ves nada",
        "Casi siempre es el contraste: gira el potenciómetro de un extremo al otro despacio.",
        "Cuadros llenos en la línea 1 = tiene corriente pero no recibe datos: revisa RS, E y D4–D7.",
        "Sin potenciómetro: prueba una resistencia de 1 kΩ a 2.2 kΩ de V0 a GND.",
    ])
    return doc(W, sy + 360, "5 · Pantalla 1602A (16 × 2), conexión directa",
               "Modo de 4 bits: 6 cables de datos. Los pines de tu pantalla ya traen tira soldada: usa cables dupont hembra", b)


DIAGRAMAS = [
    ("1-temperatura.svg", "1 · Temperatura (DS18B20)", temperatura),
    ("2-nivel.svg", "2 · Nivel (JSN-SR04T)", nivel),
    ("3-ph.svg", "3 · pH (módulo de pH + ADS1115)", ph),
    ("4-relevador.svg", "4 · Relevador", relevador),
    ("5-pantalla.svg", "5 · Pantalla 1602A", pantalla),
]


def main():
    OUT.mkdir(exist_ok=True)
    for fname, _, fn in DIAGRAMAS:
        (OUT / fname).write_text(fn(), encoding="utf-8")
    nav = "".join(f'<a href="#{f}">{escape(n)}</a>' for f, n, _ in DIAGRAMAS)
    secs = "".join(f'<section id="{f}"><img src="{f}" alt="{escape(n)}"></section>' for f, n, _ in DIAGRAMAS)
    html = f"""<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>AquaReef — conexiones por dispositivo</title>
<style>
body{{margin:0;background:#eceff1;font-family:Helvetica,Arial,sans-serif;color:#222}}
header{{position:sticky;top:0;background:#263238;color:#fff;padding:12px 20px;display:flex;flex-wrap:wrap;gap:10px;align-items:center;z-index:1}}
header h1{{font-size:17px;margin:0 16px 0 0}}
header a{{color:#fff;background:#37474f;padding:6px 12px;border-radius:16px;text-decoration:none;font-size:14px}}
header a:hover{{background:#546e7a}}
p.tip{{max-width:1120px;margin:16px auto 0;padding:0 16px;font-size:14px;color:#455a64}}
section{{max-width:1120px;margin:16px auto;padding:0 16px;scroll-margin-top:64px}}
section img{{width:100%;height:auto;background:#fff;border-radius:12px;box-shadow:0 1px 4px rgba(0,0,0,.15)}}
@media print{{header,p.tip{{display:none}}section{{page-break-after:always;box-shadow:none}}}}
</style></head><body>
<header><h1>AquaReef · conexiones por dispositivo</h1>{nav}</header>
<p class="tip">Conecta y prueba un dispositivo a la vez, con el ESP32 desconectado del USB mientras cableas. Todos los GND van unidos.</p>
{secs}
</body></html>
"""
    (OUT / "index.html").write_text(html, encoding="utf-8")
    print("ok:", ", ".join(f for f, _, _ in DIAGRAMAS), "+ index.html")


if __name__ == "__main__":
    main()
