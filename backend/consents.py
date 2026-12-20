"""
AquaReef - Avisos que el usuario debe aceptar antes de usar ciertas herramientas.

El texto vive aquí para que lo que se muestra y lo que queda registrado sean lo mismo: al aceptar se
guarda la versión y el SHA-256 del texto exacto. Si el texto cambia hay que subir la versión, y la
herramienta vuelve a pedir la aceptación.
"""
import hashlib

DOSING_KIND = "dosing_calculator"
DOSING_VERSION = "1.0-2026-12-19"
DOSING_TITLE = "Antes de usar la calculadora de consumo"
DOSING_POINTS = [
    "Los resultados son una estimación hecha con los datos que tú registras (mediciones, volumen y dosis) "
    "y con los datos de la etiqueta del fabricante. Un error en esos datos produce un resultado equivocado.",
    "No es asesoría profesional ni garantiza resultados. Los organismos vivos dependen de factores que esta "
    "herramienta no mide.",
    "Antes de añadir cualquier producto compara la cantidad con la etiqueta y las instrucciones del fabricante "
    "de tu producto. Si no coinciden, sigue la etiqueta.",
    "Usa el volumen neto de agua (sin roca, arena ni espacio vacío) y cambia la dosis poco a poco, midiendo "
    "de nuevo entre cada cambio.",
    "Tú decides qué añades a tu acuario y en qué cantidad, y eres responsable de esa decisión, conforme a los "
    "Términos de Uso (sección 4).",
    "AquaReef no está afiliada a los fabricantes de los productos mencionados; sus marcas pertenecen a sus titulares.",
]


def dosing_text() -> str:
    return DOSING_TITLE + "\n" + "\n".join(f"- {p}" for p in DOSING_POINTS)


def dosing_text_sha256() -> str:
    return hashlib.sha256(dosing_text().encode("utf-8")).hexdigest()
