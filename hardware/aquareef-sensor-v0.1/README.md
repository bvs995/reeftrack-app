# AquaReef Sensor v0.1 — placa portadora para Waveshare ESP32-C6-LCD-1.47-M

Borrador de PCB de 2 capas, 64 × 52 mm, componentes de inserción (fáciles de soldar a mano).
Vista y rotulado: [`pcb-preview.svg`](pcb-preview.svg) (escala 1:1 en mm).

> **Estado: borrador sin verificar con DRC.** Antes de fabricar: pásalo a KiCad, ejecuta el
> revisor de reglas (DRC) y comprueba la orientación del módulo con una impresión 1:1.

## Módulo y orientación

- Placa: **Waveshare ESP32-C6-LCD-1.47-M** (con pines). Dos filas de 9 pines, paso 2.54 mm,
  separación entre filas **17.78 mm**. Datos tomados del plano oficial de Waveshare.
- Se monta con la **pantalla hacia arriba** y el **USB-C hacia el borde izquierdo** de la placa.
- Vista desde arriba (lado pantalla):
  - Fila superior: `5V · GND · 3V3 · 0 · 1 · 2 · 3 · 4 · 5`
  - Fila inferior: `TXD · RXD · 13 · 12 · 23 · 20 · 19 · 18 · 9`
- El pin **5V** queda junto al USB. **Verifica esto** imprimiendo el SVG a escala 1:1 y apoyando
  el módulo encima antes de mandar a fabricar.
- Pines que usa la propia placa (no usar): 4 y 5 (microSD), 6 y 7 (bus de pantalla/SD),
  8 (LED RGB), 9 (BOOT), 12 y 13 (USB), 14, 15, 21 y 22 (pantalla).

## Asignación de pines (para el firmware)

| Función | GPIO | Notas |
| :--- | :--- | :--- |
| Temperatura DS18B20 (1-Wire) | **23** | Pull-up R1 4.7 kΩ a 3V3 en la placa |
| Sensor de nivel | **18** | Entrada con `INPUT_PULLUP`; el flotador cierra a GND. R2 1 kΩ en serie |
| Sensor de fuga | **2** | `INPUT_PULLUP` (digital) o ADC (analógico). R3 1 kΩ en serie |
| I2C SDA | **19** | Para ADS1115 / Atlas Scientific (fase 2). Pull-ups en el módulo externo |
| I2C SCL | **20** | |
| Libres para futuro | 0, 1, 3 | 0–3 admiten ADC |

## Lista de materiales (BOM)

| Ref. | Componente | Valor / modelo | Cant. |
| :--- | :--- | :--- | :--- |
| U1 | Conector hembra 1×9, paso 2.54 mm (zócalo para el módulo) | — | 2 |
| J1 | Bornera de tornillo, paso 5.08 mm, 2 polos | 5V IN | 1 |
| J2 | Bornera de tornillo, paso 5.08 mm, 3 polos | TEMP | 1 |
| J3 | Bornera de tornillo, paso 5.08 mm, 2 polos | NIVEL | 1 |
| J4 | Bornera de tornillo, paso 5.08 mm, 2 polos | FUGA | 1 |
| J5 | Tira de pines macho 1×4, paso 2.54 mm | I2C | 1 |
| D1 | Diodo Schottky axial | 1N5819 | 1 |
| C1 | Capacitor electrolítico radial, paso 2.5 mm, ≤ 6.3 mm de diámetro | 100 µF / 16 V | 1 |
| R1 | Resistencia 1/4 W | 4.7 kΩ | 1 |
| R2, R3 | Resistencia 1/4 W | 1 kΩ | 2 |
| — | Tornillos y separadores M3 | — | 4 |

## Alimentación

- **Opción A:** alimentar por el USB-C del módulo (lo más simple).
- **Opción B:** 5 V por la bornera **J1** (respeta `+` y `−`). D1 protege contra polaridad
  invertida y evita que el USB alimente la fuente externa.
- No conectes una fuente de más de 5 V en J1.

## Notas de diseño

- Pistas: 1.0 mm para 5 V, 0.8 mm para GND, 0.4–0.6 mm para señales y 3V3.
- Pad cuadrado = pin 1 / positivo.
- La electrónica va en una caja estanca; solo las sondas van al agua.
- Fase 2 (pH, salinidad): se conectan por **J5 (I2C)** con sus aisladores eléctricos.
