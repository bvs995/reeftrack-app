/**
 * Valor para un <input type="datetime-local"> con la hora LOCAL del dispositivo.
 * toISOString() devuelve UTC, así que en México (UTC−6) el campo mostraba
 * 6 horas de más y el registro se guardaba en el futuro.
 */
export function localDateTimeValue(date = new Date()) {
  const pad = (n) => String(n).padStart(2, '0');
  return (
    `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}` +
    `T${pad(date.getHours())}:${pad(date.getMinutes())}`
  );
}

export default localDateTimeValue;
