"""Fuente única del diseño AquaReef Sensor v0.3: piezas, símbolos, huellas y conexiones.

Lo usan gen_sch.py (esquemático) y gen_pcb.py (placa), así ambos quedan iguales.
Pines de símbolo -> red. Un pin sin red se marca como "sin conectar".
"""

# Pines del módulo Waveshare ESP32-C6-LCD-1.47 (vista superior, USB a la izquierda)
#   fila superior J8: 5V GND 3V3 IO0 IO1 IO2 IO3 IO4 IO5
#   fila inferior J9: TXD(IO16) RXD(IO17) IO13 IO12 IO23 IO20 IO19 IO18 IO9

R_AXIAL = "Resistor_THT:R_Axial_DIN0207_L6.3mm_D2.5mm_P10.16mm_Horizontal"
TB = "TerminalBlock_Phoenix:TerminalBlock_Phoenix_MKDS-1,5-{n}-5.08_1x0{n}_P5.08mm_Horizontal"

PARTS = [
    # ref, valor, símbolo, huella, {pin: red}, descripción
    ("J8", "ESP32-C6-LCD-1.47 (fila sup.)", "Connector:Conn_01x09_Socket",
     "Connector_PinSocket_2.54mm:PinSocket_1x09_P2.54mm_Vertical",
     {1: "+5V", 2: "GND", 3: "+3V3", 4: "PWR_SENSE", 5: "TRIG", 6: "LEAK", 7: "BUZ", 8: None, 9: None},
     "Zócalo del módulo ESP32-C6, fila superior"),
    ("J9", "ESP32-C6-LCD-1.47 (fila inf.)", "Connector:Conn_01x09_Socket",
     "Connector_PinSocket_2.54mm:PinSocket_1x09_P2.54mm_Vertical",
     {1: None, 2: "MUTE", 3: None, 4: None, 5: "ONEWIRE", 6: "SCL", 7: "SDA", 8: "ECHO", 9: None},
     "Zócalo del módulo ESP32-C6, fila inferior"),

    # Alimentación
    ("J1", "5V IN", "Connector:Screw_Terminal_01x02", TB.format(n=2), {1: "+5V_IN", 2: "GND"}, "Entrada 5 V (desde el UPS)"),
    ("D1", "1N5819", "Diode:1N5819", "Diode_THT:D_DO-41_SOD81_P10.16mm_Horizontal",
     {1: "+5V", 2: "+5V_IN"}, "Protección de polaridad"),
    ("C1", "100uF 16V", "Device:C_Polarized", "Capacitor_THT:CP_Radial_D6.3mm_P2.50mm",
     {1: "+5V", 2: "GND"}, "Filtro de 5 V"),

    # Temperatura (dos sondas en el mismo bus 1-Wire)
    ("J2", "TEMP 1", "Connector:Screw_Terminal_01x03", TB.format(n=3),
     {1: "+3V3", 2: "ONEWIRE", 3: "GND"}, "Sonda DS18B20 1"),
    ("J6", "TEMP 2", "Connector:Screw_Terminal_01x03", TB.format(n=3),
     {1: "+3V3", 2: "ONEWIRE", 3: "GND"}, "Sonda DS18B20 2"),
    ("R1", "4.7k", "Device:R", R_AXIAL, {1: "ONEWIRE", 2: "+3V3"}, "Pull-up 1-Wire"),

    # Nivel: JSN-SR04T (5V, Trig, Echo, GND)
    ("J3", "NIVEL", "Connector:Screw_Terminal_01x04", TB.format(n=4),
     {1: "+5V", 2: "TRIG", 3: "ECHO_5V", 4: "GND"}, "Sensor ultrasónico JSN-SR04T"),
    ("R2", "1k", "Device:R", R_AXIAL, {1: "ECHO_5V", 2: "ECHO"}, "Divisor Echo (arriba)"),
    ("R8", "2k", "Device:R", R_AXIAL, {1: "ECHO", 2: "GND"}, "Divisor Echo (abajo)"),

    # Fuga
    ("J4", "FUGA", "Connector:Screw_Terminal_01x02", TB.format(n=2), {1: "LEAK_EXT", 2: "GND"}, "Sensor de fuga"),
    ("R3", "1k", "Device:R", R_AXIAL, {1: "LEAK_EXT", 2: "LEAK"}, "Protección entrada de fuga"),

    # I2C (ADS1115 / pH / salinidad, fase 2)
    ("J5", "I2C", "Connector:Conn_01x04_Pin", "Connector_PinHeader_2.54mm:PinHeader_1x04_P2.54mm_Vertical",
     {1: "+3V3", 2: "GND", 3: "SDA", 4: "SCL"}, "Bus I2C"),

    # Zumbador
    ("BZ1", "Zumbador 3V activo", "Device:Buzzer", "Buzzer_Beeper:Buzzer_12x9.5RM7.6",
     {1: "+3V3", 2: "BUZ_C"}, "Alarma local (pin 1 = +)"),
    ("D2", "1N4148", "Diode:1N4148", "Diode_THT:D_DO-35_SOD27_P7.62mm_Horizontal",
     {1: "+3V3", 2: "BUZ_C"}, "Diodo de rueda libre"),
    ("Q1", "BC547", "Transistor_BJT:BC547", "Package_TO_SOT_THT:TO-92_Inline",
     {1: "BUZ_C", 2: "Q1_B", 3: "GND"}, "Excita el zumbador"),
    ("R6", "1k", "Device:R", R_AXIAL, {1: "BUZ", 2: "Q1_B"}, "Base Q1"),
    ("R7", "10k", "Device:R", R_AXIAL, {1: "Q1_B", 2: "GND"}, "Mantiene Q1 apagado al arrancar"),
    ("SW1", "SILENCIAR", "Switch:SW_Push", "Button_Switch_THT:SW_PUSH_6mm",
     {1: "MUTE", 2: "GND"}, "Botón de silencio"),

    # Detección de corte de luz
    ("J7", "SENSOR RED", "Connector:Screw_Terminal_01x02", TB.format(n=2),
     {1: "VSENSE_IN", 2: "GND"}, "5 V del adaptador antes del UPS"),
    ("R4", "10k", "Device:R", R_AXIAL, {1: "VSENSE_IN", 2: "PWR_SENSE"}, "Divisor corte de luz (arriba)"),
    ("R5", "15k", "Device:R", R_AXIAL, {1: "PWR_SENSE", 2: "GND"}, "Divisor corte de luz (abajo)"),
    ("C3", "100nF", "Device:C", "Capacitor_THT:C_Disc_D5.0mm_W2.5mm_P5.00mm",
     {1: "PWR_SENSE", 2: "GND"}, "Filtro"),

    # Agujeros de montaje
    ("H1", "M3", "Mechanical:MountingHole", "MountingHole:MountingHole_3.2mm_M3", {}, ""),
    ("H2", "M3", "Mechanical:MountingHole", "MountingHole:MountingHole_3.2mm_M3", {}, ""),
    ("H3", "M3", "Mechanical:MountingHole", "MountingHole:MountingHole_3.2mm_M3", {}, ""),
    ("H4", "M3", "Mechanical:MountingHole", "MountingHole:MountingHole_3.2mm_M3", {}, ""),
]


def nets():
    s = set()
    for p in PARTS:
        s.update(n for n in p[4].values() if n)
    return sorted(s)
