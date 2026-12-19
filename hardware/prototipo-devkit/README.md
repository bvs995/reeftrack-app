# AquaReef — primer prototipo en ESP32 DevKit

Prototipo de mesa, sin soldar, con las piezas que ya tienes: ESP32 DevKit (WROOM-32) en su placa de
expansión, sonda DS18B20, sensor ultrasónico JSN-SR04T, módulo de pH con electrodo, ADS1115 y
relevador de 1 canal. Opcional: pantalla 1602A (16 × 2) conectada directa.

- Diagrama: [`conexiones.svg`](conexiones.svg)
- Un diagrama por dispositivo (para conectar y probar uno a la vez): [`conexiones/index.html`](conexiones/index.html)
- Programa de prueba: [`aquareef_prueba/aquareef_prueba.ino`](aquareef_prueba/aquareef_prueba.ino)

> Este prototipo usa **otros pines** que la placa diseñada para la Waveshare ESP32-C6
> (`../aquareef-sensor-v0.1`). Cuando todo funcione aquí, se pasa a la Waveshare con pantalla.

## Qué necesitas además de lo que ya tienes

| Pieza | Para qué |
| :--- | :--- |
| Resistencia **4.7 kΩ** (R1) | Indispensable para que lea la DS18B20 |
| Resistencias **1 kΩ** (R2) y **2 kΩ** (R3) | Bajan a 3.3 V la señal Echo del ultrasónico |
| Resistencias **10 kΩ** (R4) y **20 kΩ** (R5) | Bajan la señal del pH a un nivel seguro. R5 puede ser dos de 10 kΩ en serie |
| Protoboard pequeña y cables dupont (hembra-hembra y macho-hembra) | Unir todo sin soldar |
| Potenciómetro **10 kΩ** y resistencia **220 Ω** (R6) | Contraste y luz de la pantalla 1602A (solo si la usas) |
| Soluciones de calibración **pH 7.0** y **pH 4.0** (o 10.0) | Calibrar el pH |

Si no tienes una de 2 kΩ, sirven dos de 1 kΩ en serie.

## Tabla de conexiones

Todos los **GND** van unidos. En la placa de expansión, la fila de pines junto a cada GPIO suele
ser GND (negro o amarillo) y voltaje (rojo). Revisa la serigrafía de tu placa.

| Sensor | Pin del sensor | Va a |
| :--- | :--- | :--- |
| **DS18B20** | rojo | 3V3 |
| | amarillo (datos) | **GPIO4**, y R1 4.7 kΩ entre este cable y 3V3 |
| | negro | GND |
| **JSN-SR04T** | 5V | 5V (VIN) |
| | Trig | **GPIO5** |
| | Echo | R2 1 kΩ → **GPIO18**; del lado de GPIO18, R3 2 kΩ a GND |
| | GND | GND |
| **ADS1115** | VDD | **3V3** (no a 5 V) |
| | GND | GND |
| | SCL | **GPIO22** |
| | SDA | **GPIO21** |
| | ADDR | GND |
| | A0 | punto medio entre R4 y R5 |
| **Módulo de pH** | V+ | 5V (VIN) |
| | G | GND |
| | Po | R4 10 kΩ → A0 del ADS1115; del lado de A0, R5 20 kΩ a GND |
| | To, Do | sin conectar |
| **Relevador** | VCC | 5V (VIN) |
| | GND | GND |
| | IN | **GPIO26** |
| **Pantalla 1602A** | 1 VSS | GND |
| | 2 VDD | 5V (VIN) |
| | 3 V0 | pata central del potenciómetro de 10 kΩ (extremos a 5V y GND) |
| | 4 RS | **GPIO13** |
| | 5 RW | GND |
| | 6 E | **GPIO14** |
| | 7–10 D0–D3 | sin conectar |
| | 11 D4 / 12 D5 / 13 D6 / 14 D7 | **GPIO27** / **GPIO25** / **GPIO33** / **GPIO32** |
| | 15 A | R6 220 Ω → 5V (VIN) |
| | 16 K | GND |

**Si tu sonda DS18B20 trae otros colores:** a veces son rojo = VCC, negro = GND y blanco o
amarillo = datos. Si al conectarla se calienta, desconéctala de inmediato: está al revés.

## Instalar el programa (Arduino IDE)

1. Instala **Arduino IDE 2** desde arduino.cc.
2. **Archivo → Preferencias → URLs adicionales de gestor de placas**, agrega:
   `https://espressif.github.io/arduino-esp32/package_esp32_index.json`
3. **Herramientas → Placa → Gestor de placas**: busca **esp32** (de Espressif) e instálalo.
4. **Herramientas → Administrar bibliotecas**: instala **OneWire**, **DallasTemperature** y
   **Adafruit ADS1X15** (acepta instalar sus dependencias). Si usas la pantalla, también
   **LiquidCrystal** (de Arduino y Adafruit).
5. Abre `aquareef_prueba/aquareef_prueba.ino`.
6. **Herramientas → Placa → esp32 → ESP32 Dev Module** y elige el puerto USB.
7. Sube el programa (flecha →). Si se queda en "Connecting…", mantén presionado el botón **BOOT**
   de la ESP32 hasta que empiece a cargar.
8. Abre **Herramientas → Monitor Serie** a **115200** baudios.

## Probar un sensor a la vez (recomendado)

Al inicio del programa están estas líneas:

```cpp
#define USAR_TEMP   1
#define USAR_NIVEL  1
#define USAR_PH     1
#define USAR_LCD    1
```

Pon `0` en los sensores que todavía no conectas. Orden sugerido:

1. **Temperatura**: debe decir `Sondas de temperatura encontradas: 1` y una lectura cercana a la
   del cuarto. Tómala con la mano: debe subir. Si dice `sin sonda`, revisa R1 y el cable de datos.
2. **Nivel**: apunta el sensor a una pared o a una cubeta con agua a más de 25 cm. Al acercar o
   alejar, la distancia debe cambiar. El JSN-SR04T **no mide a menos de unos 25 cm**.
3. **pH**: primero sin la sonda en el agua debe decir `ADS1115 encontrado`. Luego calibra.
4. **Relevador**: escribe `rele on` y `rele off`; debe hacer clic y prender su LED.
   Si funciona al revés, cambia `RELE_ACTIVO_EN_BAJO` a `false`.
5. **Pantalla**: al encender debe decir `AquaReef / Iniciando...`. Si no ves nada, gira el
   potenciómetro de contraste. Puedes probarla sola, con los demás sensores en `0`.

## Calibrar el pH

Escribe en el Monitor Serie `cal` seguido del pH **impreso en tu sobre** de solución: por ejemplo
`cal 6.86`, `cal 4.01` o `cal 9.18`. Primero la neutra (entre 6 y 8) y luego otra.
(`cal7`, `cal4` y `cal10` son atajos para soluciones de 7.0, 4.0 y 10.0 exactos.)

1. Disuelve cada sobre en **250 ml de agua destilada** (no de la llave), en vasos limpios y
   rotulados. Para un acuario de arrecife conviene usar **6.86 y 9.18**: el pH del agua (~8.2)
   queda entre los dos.
2. Quita el capuchón de la sonda y enjuágala con agua destilada.
3. Métela en la solución **6.86**, espera 1–2 minutos y escribe `cal 6.86`.
4. Enjuágala, métela en la **9.18** (o la 4.01), espera y escribe `cal 9.18` (o `cal 4.01`).
5. El programa muestra la **pendiente**; un valor entre −0.13 y −0.20 V por unidad es normal (depende de la ganancia del módulo).
   La calibración queda guardada aunque desconectes la ESP32.

Los valores de los sobres son a 25 °C. A unos 20 °C cambian un poco: 6.86 → 6.88, 4.01 → 4.00 y
9.18 → 9.23. Si el cuarto está frío, escribe esos valores.

Recalibra cada 1–2 meses. Guarda la sonda siempre húmeda, en su capuchón con solución de KCl
(no en agua destilada).

**Antes de calibrar**, con la sonda en pH 7.0, gira poco a poco uno de los potenciómetros azules
mientras miras el voltaje en el Monitor Serie (antes de calibrar, con la sonda en 6.86). El que mueve el voltaje es el de "offset":
déjalo cerca de **2.5 V**. El otro potenciómetro es para la salida Do (alarma), que no usamos;
no lo muevas.

## Lo que verás en el Monitor Serie

```
Temp1: 25.31 C [VERDE] | Distancia: 34.2 cm | pH: 8.12 [VERDE] (2.341 V)
```

En la pantalla 1602A se ve así (la sonda de temperatura 1, el pH y el nivel):

```
T:25.3V pH:8.12V
Nivel: 34.2cm
```

La letra tras cada valor es el semáforo: **V** verde, **A** ámbar, **R** rojo. En el pH, **?**
significa que todavía no está calibrado. Un **!** después del nivel indica que está a menos de
25 cm, donde el sensor no mide bien.

Los colores usan los mismos rangos de AquaReef (arrecife): temperatura verde 24–26.5 °C,
pH verde 7.95–8.35; ámbar cerca del límite y rojo fuera de rango.

## Conectar el sensor a la app AquaReef

1. En la app, abre tu acuario → tarjeta **Sensor en vivo** → **Agregar sensor**. Copia el token
   (solo se muestra una vez) y la dirección del servidor que aparece debajo.
2. En el Monitor Serie escribe, uno por uno:
   - `wifi <red> <contraseña>` — red de **2.4 GHz** (el ESP32 no usa 5 GHz). La red puede tener
     espacios; la contraseña no.
   - `token <token>`
   - `servidor <dirección>`
3. Verás `>> WiFi conectado` y, a los ~15 s, `>> Enviado a AquaReef: {...}`. Después manda una
   lectura cada 5 min (temperatura de la sonda 1, pH y distancia al agua; la salinidad todavía no).
4. Otros comandos: `estado` (WiFi, servidor y último envío), `enviar` (manda una lectura ya),
   `borrarwifi` (borra WiFi, token y servidor).

Si borras el sensor en la app, su token deja de funcionar (`token rechazado`): agrega uno nuevo
y vuelve a usar `token`. Con `https://` el ESP32 valida el certificado del servidor; `http://`
solo sirve para pruebas en tu red local.

## Avisos de seguridad

- **No conectes el relevador a 127 V cerca del agua** en el prototipo. Pruébalo con un LED o algo
  de 12 V. Para bombas y calentadores, mejor un enchufe inteligente.
- Prueba el pH en un **vaso**, no en el acuario: las bombas meten ruido eléctrico en la lectura.
  Para el acuario hará falta un aislador.
- Solo las sondas van al agua; la ESP32 y los módulos, en una caja seca.
