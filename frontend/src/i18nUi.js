import i18n from './i18n';
import UI_EN from './locales/ui-en';

// Traduce un texto de interfaz escrito en español. En inglés devuelve su traducción si existe;
// en español (o si falta la traducción) devuelve el texto tal cual. Los componentes se
// re-renderizan al cambiar de idioma porque App usa useTranslation().
export function tr(text) {
  if (typeof text !== 'string') return text;
  const lang = (i18n.language || 'es').toLowerCase();
  if (lang.startsWith('en')) return UI_EN[text] ?? UI_EN[text.trim()] ?? text;
  return text;
}

export default tr;
