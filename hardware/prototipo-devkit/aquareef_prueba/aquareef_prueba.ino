// AquaReef — programa de prueba del prototipo (ESP32 DevKit WROOM-32)//
// Lee temperatura (DS18B20), distancia al agua (JSN-SR04T) y pH (módulo de pH + ADS1115)
// y lo muestra cada 2 s en el Monitor Serie (115200 baudios) y en la pantalla 1602A, con el
// semáforo verde / ámbar / rojo de AquaReef. Con WiFi configurado, cada 5 min manda a tu acuario
// en la app AquaReef la mediana de las lecturas de esos 5 min (unas 150), sin los valores
// imposibles (burbujas, mal contacto, eco demasiado cerca). Conexiones: ver ../conexiones/index.html y ../README.md.
//
// Bibliotecas (Arduino IDE → Herramientas → Administrar bibliotecas):
//   - "OneWire" (Paul Stoffregen)
//   - "DallasTemperature" (Miles Burton)
//   - "Adafruit ADS1X15" (Adafruit)
//   - "LiquidCrystal" (Arduino, Adafruit) — solo si USAR_LCD es 1
//
// Comandos (escríbelos en el Monitor Serie y presiona Enter):
//   cal 6.86 → calibra con la sonda en la solución de ese pH (escribe el valor de tu sobre).
//              Primero la neutra (entre 6 y 8, p. ej. 6.86) y luego otra (4.01 o 9.18).
//              Con la sonda de temperatura en la misma solución, corrige el valor del sobre
//              (que es a 25 °C) a la temperatura real y espera a que la lectura se estabilice.
//              Después, cada lectura de pH se compensa con la temperatura del agua.
//   cal7 / cal4 / cal10 → atajos para soluciones de pH 7.0, 4.0 y 10.0 exactos
//   borrarcal → borra la calibración guardada
//   ajustetemp 2.2 → suma 2.2 °C a la sonda de temperatura 1 (para corregirla: métela en un
//              vaso lleno de hielo con agua de la llave, revuelve y pon lo que le falte para 0.0)
//   ajustetemp → muestra el ajuste actual; ajustetemp 0 lo quita
//   rele on / rele off → prueba el relevador
//   wifi <red> <contraseña> → guarda tu WiFi (la red puede tener espacios; la contraseña no)
//   token <token>      → guarda el token que te da la app al agregar el sensor
//   servidor <url>     → dirección del servidor (la muestra la app junto al token)
//   enviar   → manda una lectura ahora
//   estado   → muestra WiFi, servidor y último envío
//   borrarwifi → borra WiFi, token y servidor
//   ayuda    → muestra esta lista

#include <Wire.h>
#include <OneWire.h>
#include <DallasTemperature.h>
#include <Adafruit_ADS1X15.h>
#include <Preferences.h>
#include <WiFi.h>
#include <HTTPClient.h>
#include <NetworkClientSecure.h>

// ---- Prueba un sensor a la vez: pon 0 en los que todavía no conectas ----
#define USAR_TEMP   1
#define USAR_NIVEL  1
#define USAR_PH     1
#define USAR_LCD    1   // pantalla 1602A conectada directa (modo de 4 bits)
#define USAR_WIFI   1   // manda las lecturas a la app AquaReef

#if USAR_LCD
#include <LiquidCrystal.h>
#endif

// ---- Pines ----
const int PIN_TEMP = 4;    // DS18B20 (con R1 4.7 kΩ a 3V3)
const int PIN_TRIG = 5;    // JSN-SR04T Trig
const int PIN_ECHO = 18;   // JSN-SR04T Echo (con divisor R2 1 kΩ / R3 2 kΩ)
const int PIN_SDA  = 21;   // ADS1115
const int PIN_SCL  = 22;
const int PIN_RELE = 26;   // relevador IN
// Pantalla 1602A (RW va a GND: el ESP32 solo le escribe)
const int PIN_LCD_RS = 13;
const int PIN_LCD_E  = 14;
const int PIN_LCD_D4 = 27;
const int PIN_LCD_D5 = 25;
const int PIN_LCD_D6 = 33;
const int PIN_LCD_D7 = 32;

// La mayoría de los módulos de relevador se activan con LOW. Si el tuyo hace lo contrario, pon false.
const bool RELE_ACTIVO_EN_BAJO = true;

// Divisor R4 (arriba) / R5 (abajo): voltaje del módulo = voltaje en A0 × (R4 + R5) / R5.
// Con 10 kΩ / 20 kΩ ideales es 1.5. Mide las tuyas con el multímetro y pon sus valores (en kΩ).
const float R4_KOHM = 9.83f;
const float R5_KOHM = 21.72f;
const float FACTOR_DIVISOR_PH = (R4_KOHM + R5_KOHM) / R5_KOHM;

const unsigned long INTERVALO_MS = 2000;
const unsigned long ENVIO_MS = 5UL * 60UL * 1000UL;   // cada 5 min (el servidor puede sugerir otro)
const unsigned long REINTENTO_MS = 60UL * 1000UL;     // tras un fallo (p. ej. servidor despertando)
const char* VERSION_FW = "0.4";

OneWire oneWire(PIN_TEMP);
DallasTemperature sondas(&oneWire);
Adafruit_ADS1115 ads;
Preferences prefs;
#if USAR_LCD
LiquidCrystal lcd(PIN_LCD_RS, PIN_LCD_E, PIN_LCD_D4, PIN_LCD_D5, PIN_LCD_D6, PIN_LCD_D7);
#endif

bool adsOk = false;
// Calibración de pH: voltaje a pH 7 y voltaje a un segundo punto (pH 4 o 10)
// Punto neutro (pH calP7, entre 6 y 8) y segundo punto (pH calPB). Ambos con su voltaje.
float calP7 = NAN, calV7 = NAN, calVB = NAN, calPB = NAN;
// Temperatura del agua (°C) cuando se tomó cada punto; NAN si no había sonda.
float calT7 = NAN, calTB = NAN;
// Última temperatura válida de la sonda 1 (para compensar el pH)
float tempAgua = NAN;
// Corrección de la sonda 1 en °C (se suma a la lectura). Se mide con agua con hielo (0 °C).
float ajusteTemp = 0.0f;
String linea;

// WiFi y servidor (se guardan en la memoria del ESP32 con los comandos wifi / token / servidor)
String cfgSsid, cfgPass, cfgToken, cfgUrl;
unsigned long proximoEnvio = 15000;  // primer envío ~15 s después de arrancar
unsigned long intervaloEnvio = ENVIO_MS;
String ultimoEnvio = "ninguno todavía";
bool wifiAvisado = false;
// ---------------- Lecturas acumuladas para el envío ----------------
// Se guardan las lecturas válidas desde el último envío y se manda su mediana: un brinco suelto
// (burbuja en el electrodo, interferencia, eco) no cambia el resultado. Los valores imposibles
// en un acuario no se guardan; se ven en el monitor y en la pantalla, pero no se mandan.
const int MAX_MUESTRAS = 200;                         // ~6.5 min de lecturas cada 2 s
const float TEMP_MIN_VALIDA = 10.0f, TEMP_MAX_VALIDA = 40.0f;
const float PH_MIN_VALIDO = 6.0f, PH_MAX_VALIDO = 10.0f;
const float NIVEL_MIN_VALIDO = 22.0f, NIVEL_MAX_VALIDO = 400.0f;  // abajo de ~22 cm es zona ciega

struct Muestras {
  float v[MAX_MUESTRAS];
  int n = 0;            // cuántas hay (máximo MAX_MUESTRAS; luego se reemplazan las más viejas)
  int pos = 0;          // dónde va la siguiente
  int descartadas = 0;  // fuera de rango desde el último envío
};
Muestras muestrasT, muestrasP, muestrasD;

bool enRango(float x, float lo, float hi) { return !isnan(x) && x >= lo && x <= hi; }

void agregarMuestra(Muestras& m, float x, float lo, float hi) {
  if (isnan(x)) return;
  if (!enRango(x, lo, hi)) { m.descartadas++; return; }
  m.v[m.pos] = x;
  m.pos = (m.pos + 1) % MAX_MUESTRAS;
  if (m.n < MAX_MUESTRAS) m.n++;
}

float mediana(const Muestras& m) {
  if (m.n == 0) return NAN;
  float t[MAX_MUESTRAS];
  for (int i = 0; i < m.n; i++) t[i] = m.v[i];
  for (int i = 1; i < m.n; i++) {  // ordenar (inserción)
    float x = t[i];
    int j = i - 1;
    while (j >= 0 && t[j] > x) { t[j + 1] = t[j]; j--; }
    t[j + 1] = x;
  }
  return (m.n % 2) ? t[m.n / 2] : (t[m.n / 2 - 1] + t[m.n / 2]) / 2.0f;
}

void vaciarMuestras(Muestras& m) { m.n = 0; m.pos = 0; m.descartadas = 0; }

// ---------------- Semáforo (mismos rangos que AquaReef, arrecife) ----------------
const char* estadoTemp(float t) {
  if (t >= 24.0f && t <= 26.5f) return "VERDE";
  if (t >= 23.0f && t <= 27.5f) return "AMBAR";
  return "ROJO";
}

const char* estadoPh(float p) {
  if (p >= 7.95f && p <= 8.35f) return "VERDE";
  if (p >= 7.80f && p <= 8.50f) return "AMBAR";
  return "ROJO";
}

// ---------------- Pantalla ----------------
// Línea 1: "T:25.4V pH:8.12V"   Línea 2: "Nivel: 32.5cm"
// La letra después de cada valor es el semáforo: V = verde, A = ámbar, R = rojo.
// En el pH, "?" significa que todavía no está calibrado.
void mostrarEnPantalla(float t, float d, float p, bool hayPh, bool phCal) {
#if USAR_LCD
  char tp[12], pp[16], tmp[32], l1[17], l2[17];
  if (isnan(t)) snprintf(tp, sizeof(tp), "T:--.- ");
  else snprintf(tp, sizeof(tp), "T:%4.1f%c", t, estadoTemp(t)[0]);
  if (!hayPh) snprintf(pp, sizeof(pp), "pH:--.--");
  else snprintf(pp, sizeof(pp), "pH:%4.2f%c", p, phCal ? estadoPh(p)[0] : '?');
  snprintf(tmp, sizeof(tmp), "%s %s", tp, pp);
  snprintf(l1, sizeof(l1), "%-16.16s", tmp);  // exactamente 16 caracteres: borra lo anterior
  if (isnan(d)) snprintf(tmp, sizeof(tmp), "Nivel: sin eco");
  else snprintf(tmp, sizeof(tmp), "Nivel:%5.1fcm%s", d, d < 25.0f ? "!" : "");
  snprintf(l2, sizeof(l2), "%-16.16s", tmp);
  lcd.setCursor(0, 0);
  lcd.print(l1);
  lcd.setCursor(0, 1);
  lcd.print(l2);
#else
  (void)t; (void)d; (void)p; (void)hayPh; (void)phCal;
#endif
}

// ---------------- Relevador ----------------
void rele(bool encender) {
  bool nivel = encender ? !RELE_ACTIVO_EN_BAJO : RELE_ACTIVO_EN_BAJO;
  digitalWrite(PIN_RELE, nivel ? HIGH : LOW);
  Serial.printf(">> Relevador %s\n", encender ? "ENCENDIDO" : "APAGADO");
}

// ---------------- Nivel (JSN-SR04T) ----------------
// Devuelve la distancia del sensor a la superficie del agua en cm (mediana de 5), o NAN.
float leerDistanciaCm() {
  float v[5];
  int n = 0;
  for (int i = 0; i < 5; i++) {
    digitalWrite(PIN_TRIG, LOW);
    delayMicroseconds(5);
    digitalWrite(PIN_TRIG, HIGH);
    delayMicroseconds(20);
    digitalWrite(PIN_TRIG, LOW);
    unsigned long us = pulseIn(PIN_ECHO, HIGH, 30000UL);  // ~5 m máximo
    if (us > 0) v[n++] = us * 0.0343f / 2.0f;
    delay(60);  // deja que se apague el eco anterior
  }
  if (n == 0) return NAN;
  for (int i = 1; i < n; i++) {  // ordenar (inserción)
    float x = v[i];
    int j = i - 1;
    while (j >= 0 && v[j] > x) { v[j + 1] = v[j]; j--; }
    v[j + 1] = x;
  }
  return v[n / 2];
}

// ---------------- pH ----------------
// Voltaje que entrega el módulo de pH (antes del divisor), promedio de 20 lecturas.
float leerVoltajePh() {
  float suma = 0;
  for (int i = 0; i < 20; i++) {
    suma += ads.computeVolts(ads.readADC_SingleEnded(0));
    delay(5);
  }
  return (suma / 20.0f) * FACTOR_DIVISOR_PH;
}

bool phCalibrado() {
  return !isnan(calP7) && !isnan(calV7) && !isnan(calVB) && !isnan(calPB) && fabsf(calVB - calV7) > 0.05f;
}

// Lee la sonda de temperatura 1 ahora mismo. Si no había sonda, la vuelve a buscar
// (por si se conectó después de arrancar). Devuelve NAN si no hay lectura.
float leerTempAhora() {
#if USAR_TEMP
  if (sondas.getDeviceCount() == 0) sondas.begin();
  if (sondas.getDeviceCount() == 0) return NAN;
  sondas.requestTemperatures();
  float t = sondas.getTempCByIndex(0);
  if (t == DEVICE_DISCONNECTED_C) return NAN;
  t += ajusteTemp;
  if (t < -5.0f || t > 60.0f) return NAN;
  return t;
#else
  return NAN;
#endif
}

// pH real de las soluciones de calibración según la temperatura (tablas DIN 19266 / NIST,
// de 0 a 40 °C cada 5 °C). El valor impreso en el sobre es a 25 °C.
struct TablaSolucion { float nominal; float ph[9]; };
const TablaSolucion SOLUCIONES[] = {
  { 4.01f, { 4.00f, 4.00f, 4.00f, 4.00f, 4.00f, 4.01f, 4.01f, 4.02f, 4.03f } },
  { 4.00f, { 4.00f, 4.00f, 4.00f, 4.00f, 4.00f, 4.00f, 4.01f, 4.02f, 4.03f } },
  { 6.86f, { 6.98f, 6.95f, 6.92f, 6.90f, 6.88f, 6.86f, 6.85f, 6.84f, 6.84f } },
  { 7.00f, { 7.11f, 7.08f, 7.06f, 7.04f, 7.02f, 7.00f, 6.99f, 6.98f, 6.97f } },
  { 9.18f, { 9.46f, 9.39f, 9.33f, 9.28f, 9.23f, 9.18f, 9.14f, 9.10f, 9.07f } },
  { 10.00f, { 10.32f, 10.25f, 10.18f, 10.12f, 10.06f, 10.00f, 9.96f, 9.92f, 9.88f } },
  { 10.01f, { 10.32f, 10.25f, 10.18f, 10.12f, 10.06f, 10.01f, 9.97f, 9.93f, 9.89f } },
};

// Devuelve el pH real de la solución a la temperatura t. Si el valor no está en la tabla
// o no hay temperatura, devuelve el valor tal cual.
float phSolucionATemp(float nominal, float t) {
  if (isnan(t)) return nominal;
  for (const auto& s : SOLUCIONES) {
    if (fabsf(s.nominal - nominal) > 0.005f) continue;
    float x = constrain(t, 0.0f, 40.0f) / 5.0f;
    int i = (int)x;
    if (i >= 8) return s.ph[8];
    float f = x - i;
    return s.ph[i] + (s.ph[i + 1] - s.ph[i]) * f;
  }
  return nominal;
}

// Temperatura promedio de la calibración (para la pendiente), o NAN.
float tempCalibracion() {
  if (!isnan(calT7) && !isnan(calTB)) return (calT7 + calTB) / 2.0f;
  if (!isnan(calT7)) return calT7;
  return calTB;
}

// Convierte el voltaje a pH. La pendiente del electrodo cambia con la temperatura
// (ecuación de Nernst, proporcional a la temperatura absoluta): si se conoce la temperatura
// de la calibración y la del agua ahora, la ajusta.
float voltajeAPh(float v, float t) {
  if (phCalibrado()) {
    float pendiente = (calVB - calV7) / (calPB - calP7);
    float tc = tempCalibracion();
    if (!isnan(t) && !isnan(tc)) pendiente *= (t + 273.15f) / (tc + 273.15f);
    return calP7 + (v - calV7) / pendiente;
  }
  // Sin calibrar: valores típicos del módulo (pH 7 ≈ 2.5 V, ≈ -0.18 V por unidad). Solo orientativo.
  return 7.0f + (2.5f - v) / 0.18f;
}

void cargarCalibracion() {
  prefs.begin("aquareef", true);
  calV7 = prefs.getFloat("v7", NAN);
  calP7 = prefs.getFloat("p7", isnan(calV7) ? NAN : 7.0f);  // calibraciones viejas eran a 7.0
  calVB = prefs.getFloat("vb", NAN);
  calPB = prefs.getFloat("pb", NAN);
  calT7 = prefs.getFloat("t7", NAN);
  calTB = prefs.getFloat("tb", NAN);
  prefs.end();
}

void ajustarTemp(const String& arg) {
  if (arg.length() == 0) {
    Serial.printf(">> Ajuste de la sonda de temperatura 1: %+.2f °C\n", ajusteTemp);
    return;
  }
  float v = arg.toFloat();
  if (v < -5.0f || v > 5.0f) { Serial.println(">> Ajuste no válido (de -5 a 5 °C). Ejemplo: ajustetemp 2.2"); return; }
  ajusteTemp = v;
  prefs.begin("aquareef", false);
  if (v == 0.0f) prefs.remove("toff"); else prefs.putFloat("toff", v);
  prefs.end();
  Serial.printf(">> Guardado: la sonda de temperatura 1 suma %+.2f °C.\n", ajusteTemp);
}

void guardarFloat(const char* k, float v) {
  if (isnan(v)) prefs.remove(k); else prefs.putFloat(k, v);
}

void guardarCalibracion() {
  prefs.begin("aquareef", false);
  guardarFloat("v7", calV7);
  guardarFloat("p7", calP7);
  guardarFloat("vb", calVB);
  guardarFloat("pb", calPB);
  guardarFloat("t7", calT7);
  guardarFloat("tb", calTB);
  prefs.end();
}

// Espera a que el voltaje deje de moverse: lee cada 2 s y acepta cuando 4 lecturas seguidas
// cambian menos de 2 mV (≈ 0.01 de pH). Máximo 3 minutos.
float esperarVoltajeEstable(bool& estable) {
  float prev = leerVoltajePh();
  int quietas = 0;
  unsigned long inicio = millis();
  while (millis() - inicio < 180000UL) {
    delay(2000);
    float v = leerVoltajePh();
    float dif = fabsf(v - prev);
    quietas = dif < 0.002f ? quietas + 1 : 0;
    Serial.printf("   %.3f V (cambio %.1f mV)%s\n", v, dif * 1000.0f, quietas >= 3 ? " - estable" : "");
    prev = v;
    if (quietas >= 3) { estable = true; return v; }
  }
  estable = false;
  return prev;
}

void calibrar(float phSobre) {
  if (!adsOk) { Serial.println(">> No se detecta el ADS1115; no se puede calibrar."); return; }
  if (phSobre < 1.0f || phSobre > 13.0f) { Serial.println(">> Valor de pH no válido. Ejemplo: cal 6.86"); return; }
  float t = leerTempAhora();
  if (isnan(t)) {
    Serial.println(">> OJO: no hay lectura de temperatura. Se calibra con el valor del sobre (a 25 °C)");
    Serial.println("   y sin compensación. Conecta la sonda de temperatura y repite si puedes.");
  }
  Serial.printf(">> Calibrando con la solución de pH %.2f: deja la sonda quieta, esperando que se estabilice...\n", phSobre);
  bool estable = false;
  float v = esperarVoltajeEstable(estable);
  if (!estable) Serial.println(">> OJO: la lectura no se estabilizó en 3 min; se guarda la última. Revisa la sonda.");
  // Temperatura al final de la espera (la solución pudo cambiar un poco)
  float t2 = leerTempAhora();
  if (!isnan(t2)) t = t2;
  float phReal = phSolucionATemp(phSobre, t);
  if (!isnan(t)) {
    if (fabsf(phReal - phSobre) >= 0.005f)
      Serial.printf(">> Agua a %.1f °C: a esa temperatura la solución de %.2f vale pH %.2f.\n", t, phSobre, phReal);
    else
      Serial.printf(">> Agua a %.1f °C.\n", t);
    if (t < 0.0f || t > 40.0f) Serial.println(">> OJO: temperatura fuera de 0-40 °C; la corrección de la solución es aproximada.");
  }
  bool neutra = phSobre >= 6.0f && phSobre <= 8.0f;
  if (neutra) { calV7 = v; calP7 = phReal; calT7 = t; }
  else { calVB = v; calPB = phReal; calTB = t; }
  guardarCalibracion();
  Serial.printf(">> Guardado: pH %.2f = %.3f V (%s)\n", phReal, v, neutra ? "punto neutro" : "segundo punto");
  if (phCalibrado()) {
    float pendiente = (calVB - calV7) / (calPB - calP7);
    float tc = tempCalibracion();
    Serial.printf(">> Calibración completa. Pendiente: %.3f V por unidad de pH", pendiente);
    if (!isnan(tc)) Serial.printf(" a %.1f °C", tc);
    Serial.println(" (depende de la ganancia del módulo; anótala y compárala en la próxima calibración:");
    Serial.println("    si baja más de un 10 %, el electrodo se está gastando)");
    if (!isnan(calT7) && !isnan(calTB) && fabsf(calT7 - calTB) > 2.0f)
      Serial.println(">> OJO: las dos soluciones estaban a más de 2 °C de diferencia; mejor que estén a la misma temperatura.");
  } else if (neutra) {
    Serial.println(">> Falta el segundo punto: enjuaga la sonda y usa cal 4.01 o cal 9.18.");
  } else {
    Serial.println(">> Falta el punto neutro: enjuaga la sonda y usa cal 6.86 (o cal7).");
  }
}

// ---------------- Comandos ----------------
void ayuda() {
  Serial.println("Comandos: cal <pH> (p. ej. cal 6.86) | cal7 | cal4 | cal10 | borrarcal | ajustetemp <°C> | rele on | rele off");
  Serial.println("          wifi <red> <contraseña> | token <token> | servidor <url> | enviar | estado | borrarwifi | ayuda");
}

// ---------------- WiFi y envío a AquaReef ----------------
void cargarRed() {
  prefs.begin("aquareef", true);
  cfgSsid = prefs.getString("ssid", "");
  cfgPass = prefs.getString("pass", "");
  cfgToken = prefs.getString("token", "");
  cfgUrl = prefs.getString("url", "");
  prefs.end();
}

void guardarRed() {
  prefs.begin("aquareef", false);
  prefs.putString("ssid", cfgSsid);
  prefs.putString("pass", cfgPass);
  prefs.putString("token", cfgToken);
  prefs.putString("url", cfgUrl);
  prefs.end();
}

void conectarWifi() {
#if USAR_WIFI
  if (cfgSsid.length() == 0) return;
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.disconnect();
  WiFi.begin(cfgSsid.c_str(), cfgPass.c_str());
  wifiAvisado = false;
  Serial.printf(">> Conectando a la red \"%s\"...\n", cfgSsid.c_str());
#endif
}

String tokenOculto() {
  if (cfgToken.length() < 12) return cfgToken.length() ? "(guardado)" : "(falta)";
  return cfgToken.substring(0, 9) + "..." + cfgToken.substring(cfgToken.length() - 3);
}

void mostrarEstado() {
  Serial.printf(">> WiFi: %s", cfgSsid.length() ? cfgSsid.c_str() : "(sin configurar)");
  if (WiFi.status() == WL_CONNECTED) Serial.printf(" - conectado, IP %s, señal %d dBm\n", WiFi.localIP().toString().c_str(), WiFi.RSSI());
  else Serial.println(" - sin conexión");
  Serial.printf(">> Servidor: %s\n", cfgUrl.length() ? cfgUrl.c_str() : "(falta: usa servidor <url>)");
  Serial.printf(">> Token: %s\n", tokenOculto().c_str());
  Serial.printf(">> Último envío: %s\n", ultimoEnvio.c_str());
  Serial.printf(">> Lecturas válidas para el próximo envío: temp %d, pH %d, nivel %d (descartadas: %d, %d, %d)\n",
                muestrasT.n, muestrasP.n, muestrasD.n, muestrasT.descartadas, muestrasP.descartadas, muestrasD.descartadas);
}

// Manda la mediana de las lecturas válidas desde el último envío. Devuelve true si el servidor la aceptó.
bool enviarLectura() {
#if USAR_WIFI
  if (cfgUrl.length() == 0 || cfgToken.length() == 0) {
    ultimoEnvio = "falta servidor o token";
    return false;
  }
  if (WiFi.status() != WL_CONNECTED) {
    ultimoEnvio = "sin WiFi";
    return false;
  }
  float medT = mediana(muestrasT), medP = mediana(muestrasP), medD = mediana(muestrasD);
  if (isnan(medT) && isnan(medP) && isnan(medD)) {
    ultimoEnvio = "sin lecturas válidas que mandar";
    Serial.printf(">> No se envió: ninguna lectura válida (descartadas: temp %d, pH %d, nivel %d)\n",
                  muestrasT.descartadas, muestrasP.descartadas, muestrasD.descartadas);
    return false;
  }

  String json = "{";
  char num[24];
  bool coma = false;
  if (!isnan(medT)) { snprintf(num, sizeof(num), "%.2f", medT); json += "\"temperature\":"; json += num; coma = true; }
  if (!isnan(medP)) {
    snprintf(num, sizeof(num), "%.2f", medP);
    if (coma) json += ",";
    json += "\"ph\":"; json += num;
    json += ",\"ph_calibrated\":"; json += phCalibrado() ? "true" : "false";
    coma = true;
  }
  if (!isnan(medD)) { snprintf(num, sizeof(num), "%.1f", medD); if (coma) json += ","; json += "\"level_cm\":"; json += num; }
  json += "}";

  String url = cfgUrl;
  while (url.endsWith("/")) url.remove(url.length() - 1);
  url += "/api/device/readings";

  HTTPClient http;
  NetworkClientSecure seguro;
  NetworkClient simple;
  bool ok;
  if (url.startsWith("https://")) {
    seguro.useBuiltinCACertBundle();  // valida el certificado del servidor (paquete de Mozilla)
    ok = http.begin(seguro, url);
  } else {
    ok = http.begin(simple, url);  // solo para pruebas en tu red local
  }
  if (!ok) { ultimoEnvio = "dirección de servidor no válida"; return false; }
  http.setTimeout(20000);
  http.setUserAgent(String("AquaReef-Sensor/") + VERSION_FW);
  http.addHeader("Content-Type", "application/json");
  http.addHeader("Authorization", "Bearer " + cfgToken);
  int code = http.POST(json);
  String resp = code > 0 ? http.getString() : "";
  http.end();

  if (code == 201) {
    int i = resp.indexOf("\"next_report_in_s\":");
    if (i >= 0) {
      long s = resp.substring(i + 19).toInt();
      if (s >= 30 && s <= 3600) intervaloEnvio = (unsigned long)s * 1000UL;
    }
    ultimoEnvio = "OK " + json;
    Serial.printf(">> Enviado a AquaReef (mediana de %d/%d/%d lecturas): %s\n", muestrasT.n, muestrasP.n, muestrasD.n, json.c_str());
    if (muestrasT.descartadas || muestrasP.descartadas || muestrasD.descartadas)
      Serial.printf(">> Descartadas por fuera de rango: temp %d, pH %d, nivel %d\n",
                    muestrasT.descartadas, muestrasP.descartadas, muestrasD.descartadas);
    vaciarMuestras(muestrasT);
    vaciarMuestras(muestrasP);
    vaciarMuestras(muestrasD);
    return true;
  }
  if (code == 401) ultimoEnvio = "token rechazado: genera otro en la app y usa token <token>";
  else if (code == 429) ultimoEnvio = "demasiado seguido (429)";
  else if (code < 0) ultimoEnvio = String("sin respuesta (") + http.errorToString(code) + ")";
  else ultimoEnvio = String("error ") + code + ": " + resp.substring(0, 120);
  Serial.printf(">> No se pudo enviar: %s\n", ultimoEnvio.c_str());
  return false;
#else
  return false;
#endif
}

void revisarEnvio() {
#if USAR_WIFI
  if (cfgSsid.length() && WiFi.status() == WL_CONNECTED && !wifiAvisado) {
    wifiAvisado = true;
    Serial.printf(">> WiFi conectado. IP %s\n", WiFi.localIP().toString().c_str());
  }
  if ((long)(millis() - proximoEnvio) < 0) return;
  if (cfgSsid.length() == 0 || cfgToken.length() == 0 || cfgUrl.length() == 0) {
    proximoEnvio = millis() + REINTENTO_MS;
    return;
  }
  bool ok = enviarLectura();
  proximoEnvio = millis() + (ok ? intervaloEnvio : REINTENTO_MS);
#endif
}

// Comandos que distinguen mayúsculas (contraseña, token, dirección). Devuelve true si lo atendió.
bool comandoDeRed(String c) {
  String min = c;
  min.toLowerCase();
  if (min.startsWith("wifi ")) {
    String resto = c.substring(5);
    resto.trim();
    int sp = resto.lastIndexOf(' ');
    if (sp < 0) { cfgSsid = resto; cfgPass = ""; }
    else { cfgSsid = resto.substring(0, sp); cfgPass = resto.substring(sp + 1); }
    cfgSsid.trim();
    guardarRed();
    Serial.printf(">> WiFi guardado: \"%s\" (contraseña de %d caracteres)\n", cfgSsid.c_str(), cfgPass.length());
    conectarWifi();
    proximoEnvio = millis() + 15000;
    return true;
  }
  if (min.startsWith("token ")) {
    cfgToken = c.substring(6);
    cfgToken.trim();
    guardarRed();
    Serial.printf(">> Token guardado: %s\n", tokenOculto().c_str());
    proximoEnvio = millis() + 3000;
    return true;
  }
  if (min.startsWith("servidor ")) {
    cfgUrl = c.substring(9);
    cfgUrl.trim();
    if (!cfgUrl.startsWith("http://") && !cfgUrl.startsWith("https://")) cfgUrl = "https://" + cfgUrl;
    guardarRed();
    Serial.printf(">> Servidor guardado: %s\n", cfgUrl.c_str());
    proximoEnvio = millis() + 3000;
    return true;
  }
  if (min == "enviar") { proximoEnvio = millis(); return true; }
  if (min == "estado") { mostrarEstado(); return true; }
  if (min == "borrarwifi") {
    cfgSsid = cfgPass = cfgToken = cfgUrl = "";
    guardarRed();
    WiFi.disconnect(true);
    Serial.println(">> WiFi, token y servidor borrados.");
    return true;
  }
  return false;
}

void procesarComando(String c) {
  c.trim();
  if (c.length() == 0) return;
  if (comandoDeRed(c)) return;
  c.toLowerCase();
  c.replace(",", ".");  // acepta "cal 6,86"
  if (c.startsWith("cal ")) calibrar(c.substring(4).toFloat());
  else if (c == "ajustetemp") ajustarTemp("");
  else if (c.startsWith("ajustetemp ")) ajustarTemp(c.substring(11));
  else if (c == "cal7") calibrar(7.0f);
  else if (c == "cal4") calibrar(4.0f);
  else if (c == "cal10") calibrar(10.0f);
  else if (c == "borrarcal") {
    calP7 = calV7 = calVB = calPB = calT7 = calTB = NAN;
    guardarCalibracion();
    Serial.println(">> Calibración borrada.");
  }
  else if (c == "rele on") rele(true);
  else if (c == "rele off") rele(false);
  else ayuda();
}

void leerSerie() {
  while (Serial.available()) {
    char ch = (char)Serial.read();
    if (ch == '\n' || ch == '\r') {
      procesarComando(linea);
      linea = "";
    } else if (linea.length() < 200) {  // cabe "token <token>" (~55 caracteres)
      linea += ch;
    }
  }
}

// ---------------- Arranque ----------------
void setup() {
  // Fija el relevador en APAGADO antes de configurarlo como salida (evita un "clic" al arrancar).
  digitalWrite(PIN_RELE, RELE_ACTIVO_EN_BAJO ? HIGH : LOW);
  pinMode(PIN_RELE, OUTPUT);

  Serial.begin(115200);
  delay(500);
  Serial.println();
  Serial.println("=== AquaReef — prueba del prototipo ===");

#if USAR_LCD
  lcd.begin(16, 2);
  lcd.clear();
  lcd.print("AquaReef");
  lcd.setCursor(0, 1);
  lcd.print("Iniciando...");
#endif

#if USAR_TEMP
  sondas.begin();
  Serial.printf("Sondas de temperatura encontradas: %d\n", sondas.getDeviceCount());
  prefs.begin("aquareef", true);
  ajusteTemp = prefs.getFloat("toff", 0.0f);
  prefs.end();
#endif

#if USAR_NIVEL
  pinMode(PIN_TRIG, OUTPUT);
  digitalWrite(PIN_TRIG, LOW);
  pinMode(PIN_ECHO, INPUT);
#endif

#if USAR_PH
  Wire.begin(PIN_SDA, PIN_SCL);
  adsOk = ads.begin(0x48, &Wire);
  if (adsOk) {
    ads.setGain(GAIN_ONE);  // rango ±4.096 V (la entrada nunca pasa de 3.3 V)
    Serial.println("ADS1115 encontrado.");
  } else {
    Serial.println("ERROR: no se encontró el ADS1115 (revisa SDA=21, SCL=22, VDD a 3V3, ADDR a GND).");
  }
  cargarCalibracion();
  Serial.println(phCalibrado() ? "pH: calibración cargada." : "pH: SIN calibrar (lecturas solo orientativas).");
  if (ajusteTemp != 0.0f) Serial.printf("Temperatura: la sonda 1 tiene un ajuste de %+.2f °C.\n", ajusteTemp);
#endif

#if USAR_WIFI
  cargarRed();
  if (cfgSsid.length()) conectarWifi();
  else Serial.println("WiFi: sin configurar (usa wifi <red> <contraseña>).");
#endif

  ayuda();
}

// ---------------- Ciclo ----------------
unsigned long ultimo = 0;

void loop() {
  leerSerie();
  revisarEnvio();
  if (millis() - ultimo < INTERVALO_MS) return;
  ultimo = millis();

  String salida;
  char buf[96];
  float tPant = NAN, dPant = NAN, pPant = NAN;  // lo que se muestra en la pantalla
  bool hayPh = false;

#if USAR_TEMP
  if (sondas.getDeviceCount() == 0) sondas.begin();  // por si se conectó después de arrancar
  sondas.requestTemperatures();
  int nSondas = sondas.getDeviceCount();
  tempAgua = NAN;
  if (nSondas == 0) {
    salida += "Temp: sin sonda (¿falta R1 4.7 kΩ?)";
  }
  for (int i = 0; i < nSondas; i++) {
    float t = sondas.getTempCByIndex(i);
    if (i == 0 && t != DEVICE_DISCONNECTED_C) t += ajusteTemp;  // corrección guardada de la sonda 1
    if (t == DEVICE_DISCONNECTED_C) snprintf(buf, sizeof(buf), "Temp%d: error", i + 1);
    else {
      snprintf(buf, sizeof(buf), "Temp%d: %.2f C [%s]", i + 1, t, estadoTemp(t));
      if (i == 0) { tPant = t; tempAgua = t; }  // la pantalla y el pH usan la sonda 1
    }
    if (i > 0) salida += "  ";
    salida += buf;
  }
  salida += " | ";
#endif

// El pH se lee antes que el nivel: los pulsos del sensor ultrasónico jalan corriente de los 5 V
// que también alimentan el módulo de pH, y leerlo justo después movía la lectura.
#if USAR_PH
  if (adsOk) {
    float v = leerVoltajePh();
    float p = voltajeAPh(v, tempAgua);
    pPant = p;
    hayPh = true;
    if (!phCalibrado()) snprintf(buf, sizeof(buf), "pH: %.2f [%s] (%.3f V, sin calibrar)", p, estadoPh(p), v);
    else if (isnan(tempAgua) || isnan(tempCalibracion())) snprintf(buf, sizeof(buf), "pH: %.2f [%s] (%.3f V, sin compensar temp.)", p, estadoPh(p), v);
    else snprintf(buf, sizeof(buf), "pH: %.2f [%s] (%.3f V)", p, estadoPh(p), v);
    salida += buf;
    if (!enRango(p, PH_MIN_VALIDO, PH_MAX_VALIDO)) salida += " (fuera de rango: no se envía)";
  } else {
    salida += "pH: sin ADS1115";
  }
  salida += " | ";
#endif

#if USAR_NIVEL
  float d = leerDistanciaCm();
  dPant = d;
  if (isnan(d)) salida += "Distancia: sin eco";
  else {
    snprintf(buf, sizeof(buf), "Distancia: %.1f cm%s", d,
             d < NIVEL_MIN_VALIDO ? " (zona ciega: no se envía, minimo ~25 cm)" : d < 25.0f ? " (muy cerca: minimo ~25 cm)" : "");
    salida += buf;
  }
#endif

  if (!isnan(tPant) && !enRango(tPant, TEMP_MIN_VALIDA, TEMP_MAX_VALIDA)) salida += " | temp. fuera de rango: no se envía";
  Serial.println(salida);
  mostrarEnPantalla(tPant, dPant, pPant, hayPh, phCalibrado());
  agregarMuestra(muestrasT, tPant, TEMP_MIN_VALIDA, TEMP_MAX_VALIDA);
  agregarMuestra(muestrasD, dPant, NIVEL_MIN_VALIDO, NIVEL_MAX_VALIDO);
  if (hayPh) agregarMuestra(muestrasP, pPant, PH_MIN_VALIDO, PH_MAX_VALIDO);
}
