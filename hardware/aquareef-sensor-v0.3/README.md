# AquaReef Sensor v0.3 — proyecto KiCad

Placa portadora de 2 capas, **90 × 62 mm**, para la **Waveshare ESP32-C6-LCD-1.47-M**, hecha en
KiCad 10. Incluye todo lo de la v0.1 y la v0.2 (segunda sonda de temperatura, zumbador con botón,
detección de corte de luz) y cambia el sensor de nivel al **ultrasónico JSN-SR04T**.

![Placa en 3D](imagenes/placa-3d.png)

| Revisión | Resultado |
| :--- | :--- |
| ERC (esquemático) | 0 errores, 0 advertencias — [`informes/erc.txt`](informes/erc.txt) |
| DRC (placa) | 0 violaciones, 0 pads sin conectar, 0 diferencias con el esquemático — [`informes/drc.txt`](informes/drc.txt) |

## Archivos

| Archivo | Qué es |
| :--- | :--- |
| `aquareef-sensor.kicad_pro` | Proyecto: ábrelo con KiCad |
| `aquareef-sensor.kicad_sch` | Esquemático (PDF en [`imagenes/esquematico.pdf`](imagenes/esquematico.pdf)) |
| `aquareef-sensor.kicad_pcb` | Placa con pistas y planos de GND en ambas caras |
| [`fabricacion/aquareef-sensor-v0.3-gerbers.zip`](fabricacion/) | **Lo que se sube a JLCPCB / PCBWay** |
| [`fabricacion/lista-de-materiales.csv`](fabricacion/lista-de-materiales.csv) | Lista de piezas |
| `imagenes/` | Vistas 3D arriba/abajo, pistas en SVG |
| `tools/` | Generadores: `sh tools/build.sh` rehace todo y vuelve a correr ERC y DRC |

> El esquemático y la placa se generan desde `tools/design.py` (piezas y conexiones) y
> `tools/gen_pcb.py` (posiciones). Si editas a mano en KiCad, ya no corras `build.sh`,
> porque sobrescribe los archivos.

## Cambios respecto a v0.2

1. **Zumbador a GPIO3 (antes GPIO16).** GPIO16 es el TX de la consola serie: en reposo está en
   alto, así que el zumbador habría sonado al encender la placa.
2. **Nivel con JSN-SR04T:** J3 ahora es de 4 polos (5V · TRIG · ECHO · GND). Trig en GPIO1,
   Echo en GPIO18 a través del divisor R2 1 kΩ / R8 2 kΩ (5 V → 3.3 V).
3. C1 se movió lejos del extremo USB del módulo (mide ~11 mm y el módulo queda a ~8.5 mm).

## Pines

| Función | GPIO | Conector |
| :--- | :--- | :--- |
| Corte de luz (divisor R4/R5 + C3) | 0 | J7 SENSOR RED |
| Nivel: Trig | 1 | J3 pin 2 |
| Fuga (R3 1 kΩ en serie) | 2 | J4 FUGA |
| Zumbador (Q1 BC547, R6, R7, D2) | 3 | BZ1 |
| Botón silenciar | 17 (RXD) | SW1 |
| Nivel: Echo (divisor R2/R8) | 18 | J3 pin 3 |
| I2C SDA / SCL | 19 / 20 | J5 |
| Temperatura 1 y 2 (R1 4.7 kΩ) | 23 | J2 y J6 |
| Libre (no usar para salidas) | 16 (TXD) | — |

## Antes de mandar a fabricar

1. **Comprueba la orientación del módulo.** Imprime `imagenes/pistas.svg` al 100 % y apoya el módulo encima:
   el pin **5V** debe caer en el pad cuadrado marcado "5V" de J8, con el USB hacia la izquierda ("<- USB").
   Las medidas del módulo salen del plano de Waveshare; el tamaño exacto de su placa no está en el
   diseño, por eso conviene esta prueba.
2. Abre el proyecto en KiCad y revisa la vista 3D (Ver → Visor 3D).
3. En JLCPCB: sube el .zip, deja 2 capas, 1.6 mm, y los valores por defecto. El diseño usa pistas de
   0.3 mm o más, separación de 0.2 mm o más y vías de 0.8/0.4 mm, dentro de lo estándar.

## Notas

- J5 (I2C) es para el ADS1115 con pH y salinidad. Esos módulos van **con aisladores** y se conectan
  por aquí; no están en esta placa.
- La placa fue ruteada por un script (ruteador de rejilla) y verificada con el DRC de KiCad.
  Funciona eléctricamente, pero algunas pistas no son tan cortas como las haría una persona.
