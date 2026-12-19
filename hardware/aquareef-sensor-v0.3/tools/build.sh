#!/bin/sh
# Regenera el esquemático y la placa, y corre ERC y DRC. Uso: sh tools/build.sh [carpeta_informes]
set -e
cd "$(dirname "$0")/.."
K=/Applications/KiCad/KiCad.app/Contents
CLI=$K/MacOS/kicad-cli
PY=$K/Frameworks/Python.framework/Versions/Current/bin/python3
OUT=${1:-informes}
mkdir -p "$OUT"

python3 tools/gen_sch.py "$K/SharedSupport/symbols" aquareef-sensor.kicad_sch
"$CLI" sch erc --severity-all --format report -o "$OUT/erc.txt" aquareef-sensor.kicad_sch 2>/dev/null
"$PY" tools/gen_pcb.py "$K/SharedSupport/footprints" aquareef-sensor.kicad_sch aquareef-sensor.kicad_pcb 2>/dev/null
"$CLI" pcb drc --refill-zones --save-board --schematic-parity --severity-all --format report \
    -o "$OUT/drc.txt" aquareef-sensor.kicad_pcb 2>/dev/null
grep -E '^\*\* Found' "$OUT/erc.txt" "$OUT/drc.txt" || true
grep -E '^\[' "$OUT/erc.txt" "$OUT/drc.txt" | sed 's/\]:.*/]/' | sort | uniq -c || true

# ---- Archivos de fabricación e imágenes ----
mkdir -p fabricacion/gerbers imagenes
rm -f fabricacion/gerbers/* fabricacion/*.zip
"$CLI" pcb export gerbers --layers F.Cu,B.Cu,F.Mask,B.Mask,F.SilkS,B.SilkS,Edge.Cuts --no-protel-ext \
    -o fabricacion/gerbers/ aquareef-sensor.kicad_pcb >/dev/null 2>&1
"$CLI" pcb export drill --format excellon --excellon-separate-th -o fabricacion/gerbers/ aquareef-sensor.kicad_pcb >/dev/null 2>&1
(cd fabricacion/gerbers && zip -q ../aquareef-sensor-v0.3-gerbers.zip ./*)
"$CLI" sch export bom -o fabricacion/lista-de-materiales.csv \
    --fields 'Reference,Value,Footprint,${QUANTITY},Description' --group-by Value,Footprint \
    aquareef-sensor.kicad_sch >/dev/null 2>&1
"$CLI" sch export pdf -o imagenes/esquematico.pdf aquareef-sensor.kicad_sch >/dev/null 2>&1
"$CLI" pcb export svg --mode-single --fit-page-to-board --layers F.Cu,B.Cu,F.SilkS,Edge.Cuts \
    -o imagenes/pistas.svg aquareef-sensor.kicad_pcb >/dev/null 2>&1
for v in "top placa-arriba" "bottom placa-abajo"; do
  set -- $v
  "$CLI" pcb render --side "$1" --width 1600 --height 1100 --quality high -o "imagenes/$2.png" aquareef-sensor.kicad_pcb >/dev/null 2>&1
done
"$CLI" pcb render --width 1600 --height 1100 --quality high --rotate '-40,0,25' --zoom 1.1 \
    -o imagenes/placa-3d.png aquareef-sensor.kicad_pcb >/dev/null 2>&1
echo "Listo: fabricacion/ e imagenes/ actualizados"
