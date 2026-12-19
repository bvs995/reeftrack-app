# AquaReef Sensor v0.2 — tres agregados sobre v0.1

Parte de [v0.1](../aquareef-sensor-v0.1/README.md) (mismo módulo, mismas borneras y pines) y suma:

1. **Segunda sonda de temperatura** (acuario y sump, o respaldo).
2. **Zumbador con botón de silencio** (alarma local).
3. **Detección de corte de luz con batería de respaldo.**

Esquema eléctrico: [`esquema-agregados.svg`](esquema-agregados.svg).

> **Estado:** esquema definido. El ruteo de pistas de v0.2 se hace en **KiCad** con el revisor de
> reglas (DRC), junto con el proyecto de v0.1. No mandes a fabricar el dibujo de v0.1 si quieres
> estos agregados.

## Pines (v0.1 + v0.2)

| Función | GPIO | Cambio |
| :--- | :--- | :--- |
| Temperatura 1 y 2 (DS18B20, 1-Wire) | 23 | **J6** nuevo en paralelo con J2; mismo R1 4.7 kΩ |
| Nivel | 18 | igual |
| Fuga | 2 | igual |
| I2C SDA / SCL | 19 / 20 | igual |
| **Zumbador** | **16** (TXD) | nuevo: HIGH = suena |
| **Botón de silencio** | **17** (RXD) | nuevo: `INPUT_PULLUP`, presionado = LOW |
| **Sensor de corte de luz** | **0** | nuevo: HIGH (≈ 3.0 V) = hay luz; LOW = apagón |
| Libres | 1, 3 | para un sensor de flujo |

GPIO16/17 están libres porque la consola de esta placa va por el USB (USB-Serial-JTAG).

## Circuitos nuevos

### A) Segunda sonda
- **J6**: bornera 3 polos (3V3 · DAT · GND) en paralelo con J2. Las DS18B20 comparten el bus;
  el firmware las identifica por su dirección única de 64 bits.
- Con cables largos (> 3 m en total) puede hacer falta bajar R1 a 3.3 kΩ.

### B) Zumbador y botón
- **BZ1**: zumbador **activo de 3 V** (suena solo al recibir voltaje), entre 3V3 y el colector de Q1.
- **Q1**: NPN BC547 o 2N2222 (TO-92). Emisor a GND.
- **R6** 1 kΩ: GPIO16 → base. **R7** 10 kΩ: base → GND (mantiene callado el zumbador al arrancar).
- **D2** 1N4148 en paralelo con BZ1 (cátodo a 3V3): protege si el zumbador es magnético.
- **SW1**: botón táctil 6 × 6 mm entre GPIO17 y GND.

### C) Corte de luz con batería
- **Módulo UPS 18650 de 5 V** (comprado hecho): el adaptador lo alimenta y su salida va a **J1 5V IN**.
  Elige uno que **entregue 5 V mientras carga** y que **no se apague solo con poca carga**.
- **Celda 18650 con protección** (no celdas sin marca ni sin circuito de protección).
- **J7** (SENSOR RED): bornera 2 polos que recibe los 5 V del adaptador **antes** del UPS.
- **R4** 10 kΩ / **R5** 15 kΩ: divisor 5 V → 3.0 V hacia GPIO0. **C3** 100 nF filtra ruido.
- Autonomía aproximada con una 18650 de 3000 mAh: **10–15 h** (ESP32 + pantalla, según brillo).
  Bajar el brillo de la pantalla durante el apagón alarga la batería.

**Ojo:** durante un apagón, el aviso por internet solo sale si el **módem/router** también tiene
respaldo (un no-break pequeño). Si no, el zumbador suena en el cuarto y la ESP32 avisa a AquaReef
"hubo un corte de luz de X minutos" en cuanto vuelve la conexión.

## Materiales adicionales

| Ref. | Componente | Valor / modelo | Cant. | Aprox. (MXN) |
| :--- | :--- | :--- | :--- | :--- |
| J6 | Bornera de tornillo 5.08 mm, 3 polos | TEMP 2 | 1 | 10–20 |
| — | Sonda DS18B20 sumergible | — | 1 | 60–120 |
| BZ1 | Zumbador activo | 3 V | 1 | 10–25 |
| Q1 | Transistor NPN TO-92 | BC547 / 2N2222 | 1 | 2–5 |
| R6 | Resistencia 1/4 W | 1 kΩ | 1 | 1 |
| R7 | Resistencia 1/4 W | 10 kΩ | 1 | 1 |
| D2 | Diodo de señal | 1N4148 | 1 | 1–2 |
| SW1 | Botón táctil | 6 × 6 mm | 1 | 2–5 |
| J7 | Bornera de tornillo 5.08 mm, 2 polos | SENSOR RED | 1 | 10–20 |
| R4, R5 | Resistencias 1/4 W | 10 kΩ, 15 kΩ | 2 | 2 |
| C3 | Capacitor cerámico | 100 nF | 1 | 1–2 |
| — | Módulo UPS 18650, salida 5 V | — | 1 | 120–250 |
| — | Celda 18650 con protección | ~3000 mAh | 1 | 100–200 |
| **Total agregado** | | | | **≈ 320 – 650** |

## Para el firmware (resumen)

- Al detectar GPIO0 en LOW durante unos segundos → estado **"sin luz"**: zumbador intermitente,
  pantalla con aviso, intento de notificación y registro de la hora.
- El botón SW1 silencia el zumbador hasta que cambie el estado (o 30 min).
- El zumbador también suena para alertas **rojas** (temperatura, pH, salinidad, nivel, fuga);
  las **ámbar** solo se muestran en pantalla.
