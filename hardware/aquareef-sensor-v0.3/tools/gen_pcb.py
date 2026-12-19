"""Genera aquareef-sensor.kicad_pcb: coloca las huellas, traza las pistas y agrega planos de GND.

Se ejecuta con el Python de KiCad (trae el módulo pcbnew):
  /Applications/KiCad/KiCad.app/Contents/Frameworks/Python.framework/Versions/Current/bin/python3 \
      gen_pcb.py <carpeta_huellas> <esquematico.kicad_sch> <salida.kicad_pcb>

El ruteo lo hace un ruteador de rejilla (A*) de dos capas escrito aquí: respeta la separación
mínima contra todo el cobre de otras redes y usa vías para cambiar de capa. Al final se rellenan
planos de GND en ambas caras. La verificación final la hace el DRC de KiCad.
"""
import heapq
import math
import sys
from pathlib import Path

import pcbnew

sys.path.insert(0, str(Path(__file__).parent))
from design import PARTS  # noqa: E402
from sexpr import parse, find, first  # noqa: E402

# ---------------- Tablero y reglas ----------------
BW, BH = 90.0, 62.0            # mm
G = 0.254                      # paso de la rejilla de ruteo (mm)
CLR = 0.3                      # separación usada por el ruteador (la regla de KiCad es 0.2)
EDGE = 0.6                     # cobre a no menos de esto del borde
VIA_D, VIA_DRILL = 0.8, 0.4
POWER = {"+5V": 0.8, "+5V_IN": 0.8, "+3V3": 0.6, "GND": 0.6}
SIGNAL_W = 0.3

# ---------------- Colocación (x, y en mm, rotación en grados) ----------------
PLACE = {
    "J8": (14.0, 10.0, 90), "J9": (14.0, 27.78, 90),
    "C1": (4.45, 38.0, 90), "D1": (10.16, 33.0, 270),
    "J1": (5.08, 55.0, 0), "J7": (17.78, 55.0, 0), "J2": (29.21, 55.0, 0),
    "J6": (46.99, 55.0, 0), "J3": (63.5, 55.0, 0), "J4": (84.5, 43.18, 90),
    "BZ1": (67.31, 10.16, 0), "J5": (86.36, 12.7, 0), "D2": (74.93, 19.05, 180),
    "SW1": (68.58, 25.4, 0), "Q1": (57.15, 20.32, 0),
    "R6": (40.64, 17.78, 0), "R7": (40.64, 22.86, 0), "R3": (55.88, 12.7, 180),
    "R1": (30.48, 40.64, 0), "R4": (13.97, 40.64, 0), "R5": (13.97, 45.72, 0),
    "C3": (29.21, 45.72, 0), "R2": (45.72, 40.64, 0), "R8": (45.72, 45.72, 0),
    "H1": (4.0, 4.0, 0), "H2": (86.0, 4.0, 0), "H3": (3.5, 44.0, 0), "H4": (86.36, 54.61, 0),
}

# Orden de ruteo: primero las redes cortas y locales, al final las largas y GND
ORDER = ["Q1_B", "BUZ_C", "ECHO_5V", "ECHO", "LEAK_EXT", "VSENSE_IN", "PWR_SENSE", "LEAK", "BUZ",
         "MUTE", "SDA", "SCL", "TRIG", "ONEWIRE", "+5V_IN", "+5V", "+3V3", "GND"]

mm = pcbnew.FromMM
NX, NY = int(BW / G) + 1, int(BH / G) + 1
LAYERS = [pcbnew.F_Cu, pcbnew.B_Cu]


def symbol_uuids(sch_path):
    tree = parse(Path(sch_path).read_text())
    out = {}
    for s in find(tree, "symbol"):
        if first(s, "lib_id") is None:
            continue
        ref = next(p[2] for p in find(s, "property") if p[1] == "Reference")
        out[ref] = first(s, "uuid")[1]
    return out, first(tree, "uuid")[1]


def disc(r_cells):
    r = int(math.ceil(r_cells))
    return [(dx, dy) for dx in range(-r, r + 1) for dy in range(-r, r + 1) if dx * dx + dy * dy <= r_cells * r_cells]


class Grid:
    """Cobre por capa: 0 libre, -1 prohibido (borde, agujeros, pads sin red), >0 número de red."""

    def __init__(self):
        self.cu = [[0] * (NX * NY) for _ in LAYERS]

    def idx(self, x, y):
        return y * NX + x

    def stamp(self, layer, cx, cy, offsets, val):
        cu = self.cu[layer]
        for dx, dy in offsets:
            x, y = cx + dx, cy + dy
            if 0 <= x < NX and 0 <= y < NY:
                i = y * NX + x
                if cu[i] == 0 or val == -1:
                    cu[i] = val

    def blocked_map(self, layer, net, radius_mm):
        """Celdas donde el centro de una pista/vía de la red 'net' violaría la separación."""
        offs = disc(radius_mm / G)
        cu = self.cu[layer]
        blk = bytearray(NX * NY)
        # solo los bordes de las zonas ocupadas necesitan dilatarse
        for i, v in enumerate(cu):
            if v == 0 or v == net:
                continue
            x, y = i % NX, i // NX
            edge = False
            for nx_, ny_ in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
                if not (0 <= nx_ < NX and 0 <= ny_ < NY) or cu[ny_ * NX + nx_] != v:
                    edge = True
                    break
            if not edge:
                blk[i] = 1
                continue
            for dx, dy in offs:
                xx, yy = x + dx, y + dy
                if 0 <= xx < NX and 0 <= yy < NY:
                    blk[yy * NX + xx] = 1
        return blk


def cell(xmm, ymm):
    return int(round(xmm / G)), int(round(ymm / G))


def main(fp_dir, sch_path, out_path):
    uuids, root = symbol_uuids(sch_path)
    board = pcbnew.BOARD()
    ds = board.GetDesignSettings()
    ds.SetCopperLayerCount(2)

    # redes
    netnames = sorted({n for p in PARTS for n in p[4].values() if n})
    nc = {}  # pads sin conectar del módulo: KiCad espera una red propia "unconnected-(...)"
    for ref, _v, _l, _f, pinmap, _d in PARTS:
        for num, n in pinmap.items():
            if n is None:
                nc[(ref, str(num))] = f"unconnected-({ref}-Pin_{num}-Pad{num})"
    netnames += sorted(nc.values())
    netinfo = {}
    for n in netnames:
        ni = pcbnew.NETINFO_ITEM(board, n)
        board.Add(ni)
        netinfo[n] = ni
    netid = {n: k + 1 for k, n in enumerate(netnames)}

    # huellas
    fps = {}
    for ref, value, lib_id, fpid, pinmap, desc in PARTS:
        lib, name = fpid.split(":")
        fp = pcbnew.FootprintLoad(f"{fp_dir}/{lib}.pretty", name)
        fp.SetReference(ref)
        fp.SetValue(value)
        fp.SetFPID(pcbnew.LIB_ID(lib, name))
        x, y, rot = PLACE[ref]
        fp.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        fp.SetOrientationDegrees(rot)
        fp.SetPath(pcbnew.KIID_PATH(f"/{uuids[ref]}"))
        fp.SetSheetname("Root")
        fp.SetSheetfile("aquareef-sensor.kicad_sch")
        try:
            fp.GetField(pcbnew.FIELD_T_DESCRIPTION).SetText(desc)
        except Exception:
            fp.SetLibDescription(desc)
        for pad in fp.Pads():
            num = pad.GetNumber()
            net = pinmap.get(int(num)) if num.isdigit() else None
            if net:
                pad.SetNet(netinfo[net])
            elif (ref, num) in nc:
                pad.SetNet(netinfo[nc[(ref, num)]])
        if ref.startswith("H") or ref.startswith("J") and ref not in ("J5", "J8", "J9"):
            fp.Reference().SetVisible(False)
        if ref == "C1":
            fp.Reference().SetPosition(pcbnew.VECTOR2I_MM(4.45, 32.6))
            fp.Reference().SetTextAngleDegrees(0)
        board.Add(fp)
        fps[ref] = fp

    # borde
    rect = pcbnew.PCB_SHAPE(board)
    rect.SetShape(pcbnew.SHAPE_T_RECT)
    rect.SetStart(pcbnew.VECTOR2I_MM(0, 0))
    rect.SetEnd(pcbnew.VECTOR2I_MM(BW, BH))
    rect.SetLayer(pcbnew.Edge_Cuts)
    rect.SetWidth(mm(0.1))
    board.Add(rect)

    # ---------------- rejilla de obstáculos ----------------
    grid = Grid()
    edge_cells = int(math.ceil(EDGE / G))
    for L in range(2):
        cu = grid.cu[L]
        for y in range(NY):
            for x in range(NX):
                if x < edge_cells or y < edge_cells or x >= NX - edge_cells or y >= NY - edge_cells:
                    cu[y * NX + x] = -1

    pad_cells = {}  # net -> lista de (L, x, y) de cada pad (para fuentes/destinos)
    pads_by_net = {}
    for ref, fp in fps.items():
        for pad in fp.Pads():
            bb = pad.GetBoundingBox()
            x0, y0 = pcbnew.ToMM(bb.GetLeft()), pcbnew.ToMM(bb.GetTop())
            x1, y1 = pcbnew.ToMM(bb.GetRight()), pcbnew.ToMM(bb.GetBottom())
            name = pad.GetNetname()
            val = netid.get(name, -1)
            cells, inner = [], []
            for yy in range(int(math.floor(y0 / G)) - 1, int(math.ceil(y1 / G)) + 2):
                for xx in range(int(math.floor(x0 / G)) - 1, int(math.ceil(x1 / G)) + 2):
                    if 0 <= xx < NX and 0 <= yy < NY:
                        p = pcbnew.VECTOR2I(mm(xx * G), mm(yy * G))
                        # obstáculo: celda cuyo cuadrado toca el pad
                        if pad.HitTest(p, mm(G * 0.72)):
                            cells.append((xx, yy))
                        # destino: celda claramente dentro del cobre del pad
                        if pad.HitTest(p, 0) and all(pad.HitTest(pcbnew.VECTOR2I(mm(xx * G + ox), mm(yy * G + oy)), 0)
                                                     for ox, oy in ((0.2, 0), (-0.2, 0), (0, 0.2), (0, -0.2))):
                            inner.append((xx, yy))
            for L in range(2):
                for xx, yy in cells:
                    grid.cu[L][yy * NX + xx] = val
            if val > 0:
                pads_by_net.setdefault(name, []).append(inner)

    # ---------------- ruteo ----------------
    via_offs = disc((VIA_D / 2 + G * 0.6) / G)
    log = []
    for net in ORDER:  # las redes "unconnected-(...)" no se rutean
        if net not in pads_by_net:
            continue
        nid = netid[net]
        w = POWER.get(net, SIGNAL_W)
        trace_offs = disc((w / 2 + G * 0.6) / G)  # margen extra por los tramos diagonales
        blk = [grid.blocked_map(L, nid, w / 2 + CLR) for L in range(2)]
        vblk = [grid.blocked_map(L, nid, VIA_D / 2 + CLR) for L in range(2)]
        groups = pads_by_net[net]
        tree = set()
        for L in range(2):
            for c in groups[0]:
                tree.add((L, c[0], c[1]))
        remaining = groups[1:]
        # ordenar por cercanía al primer pad
        gx, gy = groups[0][0]
        remaining.sort(key=lambda g: abs(g[0][0] - gx) + abs(g[0][1] - gy))
        for tgt in remaining:
            tset = {(L, c[0], c[1]) for L in range(2) for c in tgt}
            if tset & tree:
                tree |= tset
                continue
            path = astar(tree, tset, blk, vblk, tgt)
            if path is None:
                log.append(f"SIN RUTA: {net} hacia pad en {tgt[0][0] * G:.2f},{tgt[0][1] * G:.2f}")
                continue
            emit(board, netinfo[net], path, w)
            for i, (L, x, y) in enumerate(path):
                grid.stamp(L, x, y, trace_offs, nid)
                if i > 0 and path[i - 1][0] != L:
                    for LL in range(2):
                        grid.stamp(LL, x, y, via_offs, nid)
                tree.add((L, x, y))
            tree |= tset
            # recalcular obstáculos no hace falta: el cobre nuevo es de esta misma red
        log.append(f"ok {net}")

    # ---------------- planos de GND ----------------
    for layer in LAYERS:
        z = pcbnew.ZONE(board)
        z.SetLayer(layer)
        z.SetNet(netinfo["GND"])
        z.SetLocalClearance(mm(0.3))
        z.SetMinThickness(mm(0.25))
        z.SetPadConnection(pcbnew.ZONE_CONNECTION_THERMAL)
        z.SetIslandRemovalMode(pcbnew.ISLAND_REMOVAL_MODE_ALWAYS)
        ol = z.Outline()
        ol.NewOutline()
        for px, py in [(0.3, 0.3), (BW - 0.3, 0.3), (BW - 0.3, BH - 0.3), (0.3, BH - 0.3)]:
            ol.Append(mm(px), mm(py))
        board.Add(z)

    add_silk(board)
    filler = pcbnew.ZONE_FILLER(board)
    filler.Fill(board.Zones())
    board.Save(out_path)
    print("\n".join(log))


def astar(sources, targets, blk, vblk, tgt_cells):
    tx = sum(c[0] for c in tgt_cells) / len(tgt_cells)
    ty = sum(c[1] for c in tgt_cells) / len(tgt_cells)

    def h(x, y):
        dx, dy = abs(x - tx), abs(y - ty)
        return (dx + dy) + (math.sqrt(2) - 2) * min(dx, dy)

    VIA_COST = 12.0
    moves = [(1, 0, 1.0), (-1, 0, 1.0), (0, 1, 1.0), (0, -1, 1.0),
             (1, 1, 1.4142), (1, -1, 1.4142), (-1, 1, 1.4142), (-1, -1, 1.4142)]
    openh, came, gbest = [], {}, {}
    for s in sources:
        L, x, y = s
        gbest[s] = 0.0
        heapq.heappush(openh, (h(x, y), 0.0, s, None))
    tgt = targets
    while openh:
        f, gcost, node, d = heapq.heappop(openh)
        if gcost > gbest.get(node, 1e18):
            continue
        if node in tgt:
            path = [node]
            while path[-1] in came:
                path.append(came[path[-1]])
            return path[::-1]
        L, x, y = node
        for dx, dy, c in moves:
            nx_, ny_ = x + dx, y + dy
            if not (0 <= nx_ < NX and 0 <= ny_ < NY):
                continue
            i = ny_ * NX + nx_
            nb = (L, nx_, ny_)
            if blk[L][i] and nb not in tgt:
                continue
            if dx and dy:  # diagonal: no cortar esquinas
                if blk[L][y * NX + nx_] or blk[L][ny_ * NX + x]:
                    if nb not in tgt:
                        continue
            pen = 0.3 if (d is not None and d != (dx, dy)) else 0.0
            ng = gcost + c + pen
            if ng < gbest.get(nb, 1e18):
                gbest[nb] = ng
                came[nb] = node
                heapq.heappush(openh, (ng + h(nx_, ny_), ng, nb, (dx, dy)))
        # vía
        i = y * NX + x
        if not vblk[0][i] and not vblk[1][i]:
            nb = (1 - L, x, y)
            ng = gcost + VIA_COST
            if ng < gbest.get(nb, 1e18):
                gbest[nb] = ng
                came[nb] = node
                heapq.heappush(openh, (ng + h(x, y), ng, nb, None))
    return None


def emit(board, ni, path, w):
    """Convierte la ruta de celdas en segmentos rectos y vías."""
    def pt(c):
        return pcbnew.VECTOR2I(mm(c[1] * G), mm(c[2] * G))

    start = path[0]
    prev = path[0]
    direction = None
    for cur in path[1:]:
        if cur[0] != prev[0]:  # cambio de capa
            if prev != start:
                add_track(board, ni, start, prev, w)
            via = pcbnew.PCB_VIA(board)
            via.SetPosition(pt(cur))
            via.SetWidth(mm(VIA_D))
            via.SetDrill(mm(VIA_DRILL))
            via.SetNet(ni)
            board.Add(via)
            start, prev, direction = cur, cur, None
            continue
        d = (cur[1] - prev[1], cur[2] - prev[2])
        if direction is not None and d != direction:
            add_track(board, ni, start, prev, w)
            start = prev
        direction = d
        prev = cur
    if prev != start:
        add_track(board, ni, start, prev, w)


def add_track(board, ni, a, b, w):
    t = pcbnew.PCB_TRACK(board)
    t.SetStart(pcbnew.VECTOR2I(mm(a[1] * G), mm(a[2] * G)))
    t.SetEnd(pcbnew.VECTOR2I(mm(b[1] * G), mm(b[2] * G)))
    t.SetWidth(mm(w))
    t.SetLayer(LAYERS[a[0]])
    t.SetNet(ni)
    board.Add(t)


def add_silk(board):
    def text(s, x, y, size=1.0, layer=pcbnew.F_SilkS, bold=False):
        t = pcbnew.PCB_TEXT(board)
        t.SetText(s)
        t.SetPosition(pcbnew.VECTOR2I_MM(x, y))
        t.SetLayer(layer)
        t.SetTextSize(pcbnew.VECTOR2I_MM(size, size))
        t.SetTextThickness(mm(size * 0.15))
        t.SetBold(bold)
        board.Add(t)

    text("AquaReef Sensor v0.3", 45.0, 1.6, 1.2, bold=True)
    for s, x in [("J1 5V IN", 7.6), ("J7 RED", 20.3), ("J2 TEMP 1", 34.3), ("J6 TEMP 2", 52.1), ("J3 NIVEL", 71.1)]:
        text(s, x, 48.6, 1.0)
    text("J4 FUGA", 82.5, 34.0, 1.0)
    text("5V", 14.0, 7.4, 0.9)
    text("TXD", 14.0, 30.6, 0.9)
    text("<- USB", 6.0, 18.9, 1.0)
    text("I2C", 86.4, 23.2, 1.0)
    text("Pantalla arriba - USB a la izquierda", 24.0, 7.0, 0.8, layer=pcbnew.F_Fab)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2], sys.argv[3])
