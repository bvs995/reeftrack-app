// En producción (ej: Vercel -> Render), puede definirse VITE_API_URL en las variables de entorno.
// Si no está definida o se usan los rewrites en vercel.json / proxy local, se mantiene '/api'.
const rawUrl = import.meta.env?.VITE_API_URL ? String(import.meta.env.VITE_API_URL).trim() : '';
const API_BASE = rawUrl
  ? (rawUrl.endsWith('/api') ? rawUrl : `${rawUrl.replace(/\/+$/, '')}/api`)
  : '/api';

// ----------------- CONECTIVIDAD REAL -----------------
// navigator.onLine puede quedarse en "sin conexión" aunque haya red (cambio de WiFi, VPN, la Mac
// al despertar). Cualquier respuesta del servidor demuestra que sí hay conexión: el service
// worker nunca sirve /api desde caché, así que una respuesta de /api siempre viene del servidor.
export const SERVER_REACHABLE_EVENT = 'aquareef-server-reachable';

function markServerReachable() {
  if (typeof window !== 'undefined') window.dispatchEvent(new Event(SERVER_REACHABLE_EVENT));
}

// Pregunta al servidor si responde. Devuelve true si contestó (con cualquier código HTTP).
export async function checkServerReachable(timeoutMs = 5000) {
  const ctrl = typeof AbortController !== 'undefined' ? new AbortController() : null;
  const timer = ctrl ? setTimeout(() => ctrl.abort(), timeoutMs) : null;
  try {
    await fetch(`${API_BASE}/health`, { cache: 'no-store', signal: ctrl?.signal });
    markServerReachable();
    return true;
  } catch {
    return false;
  } finally {
    if (timer) clearTimeout(timer);
  }
}

// ----------------- GESTIÓN DE TOKEN Y AUTENTICACIÓN (EN MEMORIA - P1.8) -----------------
let inMemoryAccessToken = null;

export function getAuthToken() {
  return inMemoryAccessToken;
}

export function setAuthToken(token) {
  inMemoryAccessToken = token || null;
}

export function getAuthHeaders(customHeaders = {}) {
  const headers = { ...customHeaders };
  const token = getAuthToken();
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  return headers;
}

export async function refreshSession() {
  try {
    const res = await fetch(`${API_BASE}/auth/refresh`, {
      method: 'POST',
      credentials: 'include',
    });
    if (!res.ok) {
      setAuthToken(null);
      return null;
    }
    const data = await res.json();
    if (data.access_token) {
      setAuthToken(data.access_token);
    }
    return data;
  } catch (err) {
    setAuthToken(null);
    return null;
  }
}

export async function logoutUser() {
  setAuthToken(null);
  try {
    await fetch(`${API_BASE}/auth/logout`, {
      method: 'POST',
      credentials: 'include',
    });
  } catch (e) {
    // ignorar error de red al cerrar sesión
  }
}

async function authFetch(endpoint, options = {}) {
  const url = `${API_BASE}${endpoint.startsWith('/') ? endpoint : `/${endpoint}`}`;
  const headers = getAuthHeaders(options.headers || {});
  let res = await fetch(url, { ...options, headers, credentials: options.credentials || 'include' });
  markServerReachable();

  if (res.status === 401) {
    // Si no es endpoint de auth, intentar refresco transparente de sesión
    if (!endpoint.includes('/auth/')) {
      try {
        const refreshed = await refreshSession();
        if (refreshed && refreshed.access_token) {
          const retryHeaders = getAuthHeaders(options.headers || {});
          res = await fetch(url, { ...options, headers: retryHeaders, credentials: options.credentials || 'include' });
          if (res.status !== 401) {
            return res;
          }
        }
      } catch (e) {
        // Falló refresco
      }
    }
    if (typeof window !== 'undefined') {
      window.dispatchEvent(new CustomEvent('aquapulse:unauthorized'));
    }
  }

  return res;
}

// ----------------- ENDPOINTS DE AUTENTICACIÓN -----------------

// Error de autenticación con lo que el servidor indique: captcha pendiente o cuenta bloqueada.
async function authError(res, fallback) {
  const data = await res.json().catch(() => ({}));
  const err = new Error(data.detail || fallback);
  err.captchaSiteKey = data.captcha_required ? data.captcha_site_key : null;
  err.lockedSeconds = data.locked ? data.retry_after : 0;
  return err;
}

export async function loginUser(email, password, captchaToken = null) {
  const cleanEmail = (email || '').trim().toLowerCase();
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: cleanEmail, password, ...(captchaToken && { captcha_token: captchaToken }) }),
    credentials: 'include',
  });
  if (!res.ok) {
    throw await authError(res, 'Error al iniciar sesión');
  }
  const data = await res.json();
  if (data.access_token) {
    setAuthToken(data.access_token);
  }
  return data;
}

export async function registerUser(email, password, fullName = null, captchaToken = null) {
  const cleanEmail = (email || '').trim().toLowerCase();
  const res = await fetch(`${API_BASE}/auth/register`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: cleanEmail, password, full_name: fullName ? fullName.trim() : null, ...(captchaToken && { captcha_token: captchaToken }) }),
    credentials: 'include',
  });
  if (!res.ok) {
    throw await authError(res, 'Error al registrar la cuenta');
  }
  const data = await res.json();
  if (data.access_token) {
    setAuthToken(data.access_token);
  }
  return data;
}

export async function requestPasswordReset(email, captchaToken = null) {
  const cleanEmail = (email || '').trim().toLowerCase();
  const res = await fetch(`${API_BASE}/auth/forgot-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: cleanEmail, ...(captchaToken && { captcha_token: captchaToken }) }),
  });
  if (!res.ok) {
    throw await authError(res, 'Error al solicitar restablecimiento de contraseña');
  }
  return res.json();
}

export async function confirmPasswordReset(token, newPassword) {
  const res = await fetch(`${API_BASE}/auth/reset-password`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token: token.trim(), new_password: newPassword }),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al restablecer la contraseña');
  }
  return res.json();
}

export async function verifyEmailToken(token) {
  const cleanToken = (token || '').trim();
  const res = await fetch(`${API_BASE}/auth/verify-email`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ token: cleanToken }),
    credentials: 'include',
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al verificar el correo electrónico');
  }
  const data = await res.json();
  if (data.access_token) {
    setAuthToken(data.access_token);
  }
  return data;
}

export async function resendVerificationEmail(email) {
  const cleanEmail = (email || '').trim().toLowerCase();
  const res = await fetch(`${API_BASE}/auth/resend-verification`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ email: cleanEmail }),
    credentials: 'include',
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    if (res.status === 429) {
      throw new Error(errData.detail || 'Has agotado el límite de intentos para este correo. Por favor espera unos minutos antes de volver a solicitar un enlace.');
    }
    throw new Error(errData.detail || 'Error al reenviar correo de verificación');
  }
  return res.json();
}

export async function fetchUserProfile() {
  const res = await authFetch('/auth/me');
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener perfil de usuario');
  }
  return res.json();
}

export async function updateUserProfile(profileData) {
  const res = await authFetch('/auth/me', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(profileData),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al actualizar perfil');
  }
  return res.json();
}

// ----------------- ENDPOINTS DIRECTOS SOLICITADOS -----------------

// ----------------- DERECHOS SOBRE TUS DATOS (exportar / eliminar cuenta) -----------------

export async function exportUserData() {
  const res = await authFetch('/user/export');
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'No se pudieron exportar tus datos');
  }
  return res.json();
}

export async function deleteUserAccount(password) {
  const res = await authFetch('/user/account', {
    method: 'DELETE',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ password, grace_period_days: 0 }),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(typeof errData.detail === 'string' ? errData.detail : 'No se pudo eliminar la cuenta');
  }
  return res.json();
}

// Usa el mismo camino que recordMeasurement para que la pestaña de tarjetas también
// funcione sin conexión (cola en IndexedDB con client_uuid idempotente).
export async function saveMeasurement(data) {
  return recordMeasurement(data?.tank_id, data);
}

export async function fetchMeasurements(limit = 100, order = 'desc', tankId = null) {
  const tankQ = tankId ? `&tank_id=${encodeURIComponent(tankId)}` : '';
  const res = await authFetch(`/measurements?limit=${limit}&order=${order}${tankQ}`);
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener historial de mediciones');
  }
  return res.json();
}

export async function fetchPredictions(tankId = null) {
  // Con el acuario: usa su perfil (límites de nitrato, KH, Ca) y no mezcla mediciones de otros acuarios
  const res = await authFetch(tankId ? `/predictions?tank_id=${encodeURIComponent(tankId)}` : '/predictions');
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener cálculo de consumo y predicciones');
  }
  return res.json();
}

export async function fetchCorrectiveActions(tankId) {
  const res = await authFetch(`/tanks/${tankId}/corrective-actions`);
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener acciones correctoras anti-colapso');
  }
  return res.json();
}

export async function fetchScanQuota() {
  const res = await authFetch('/scan-quota');
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener la cuota de escaneos IA');
  }
  return res.json();
}

export async function scanMeasurement(imageBase64, preferredParameter = null, saveImage = false) {
  const res = await authFetch('/scan-measurement', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      image_base64: imageBase64,
      preferred_parameter: preferredParameter,
      save_image: saveImage
    }),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al analizar la fotografía del test');
  }
  return res.json();
}

export async function analyzeAquariumAI(aquariumData) {
  const res = await authFetch('/analizar-ia', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(aquariumData),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al solicitar análisis clínico con IA');
  }
  return res.json();
}

export async function fetchPredictiveAnalysis(aquariumData) {
  const res = await authFetch('/analisis-predictivo', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(aquariumData),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al solicitar análisis predictivo JSON');
  }
  return res.json();
}

export async function fetchTankPredictiveAnalysis(tankId) {
  const res = await authFetch(`/tanks/${tankId}/analisis-predictivo`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener análisis predictivo del acuario');
  }
  return res.json();
}

// ----------------- MÉTODOS DE ACUARIOS Y COMPATIBILIDAD -----------------

export async function fetchTanks() {
  const res = await authFetch('/tanks');
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener acuarios');
  }
  return res.json();
}

export async function createTank(data) {
  const res = await authFetch('/tanks', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al crear acuario');
  }
  return res.json();
}

export async function updateAquariumVolume(tankId, newVolume) {
  const res = await authFetch(`/aquariums/${tankId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ volume_liters: newVolume })
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al actualizar litraje del acuario');
  }
  return res.json();
}

export const updateTankVolume = updateAquariumVolume;

export async function updateTank(tankId, data) {
  const res = await authFetch(`/tanks/${tankId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data)
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al actualizar el acuario');
  }
  return res.json();
}

export const updateAquarium = updateTank;

export async function deleteTank(tankId) {
  const res = await authFetch(`/tanks/${tankId}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al eliminar acuario');
  }
  return true;
}

export async function fetchTankAnalytics(tankId) {
  const res = await authFetch(`/tanks/${tankId}/analytics`);
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener análisis y predicciones');
  }
  return res.json();
}

export async function fetchTankParameters(tankId) {
  const res = await authFetch(`/tanks/${tankId}/parameters`);
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener parámetros del acuario');
  }
  return res.json();
}

export async function fetchChartData(tankId, parameterCode = null) {
  const url = parameterCode
    ? `/tanks/${tankId}/chart-data?parameter_code=${parameterCode}`
    : `/tanks/${tankId}/chart-data`;
  const res = await authFetch(url);
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener datos históricos para gráficas');
  }
  return res.json();
}

// fetch() lanza TypeError cuando no hay red (el texto varía: "Failed to fetch",
// "Load failed", "NetworkError when attempting to fetch resource").
export function isNetworkError(err) {
  if (!err) return false;
  if (err.name === 'TypeError') return true;
  const msg = String(err.message || '');
  return msg.includes('fetch') || msg.includes('Network') || msg.includes('Load failed');
}

// Envía una medición al backend SIN caer a la cola offline: la usa la propia cola al
// sincronizar. Lanza TypeError si no hay red, o Error con .status si el servidor la rechaza.
export async function sendQueuedMeasurement(tankId, payload) {
  const targetUrl = tankId ? `/tanks/${tankId}/measurements` : '/measurements';
  const res = await authFetch(targetUrl, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    const detail = typeof errData.detail === 'string' ? errData.detail : 'Error al registrar medición';
    const error = new Error(detail);
    error.status = res.status;
    throw error;
  }
  return res.json();
}

export async function recordMeasurement(tankId, data) {
  // Asegurar inclusión explícita del ID del acuario
  const payload = { ...data };
  if (tankId && !payload.tank_id) {
    payload.tank_id = tankId;
  }

  // Mapear código de parámetro numérico si viene en formato individual
  if (payload.parameter_code && payload.value !== undefined) {
    const codeMap = {
      dkh: 'alkalinity_dkh',
      alkalinity: 'alkalinity_dkh',
      alkalinity_dkh: 'alkalinity_dkh',
      ca: 'calcium_ppm',
      calcium: 'calcium_ppm',
      calcium_ppm: 'calcium_ppm',
      mg: 'magnesium_ppm',
      magnesium: 'magnesium_ppm',
      magnesium_ppm: 'magnesium_ppm',
      no3: 'nitrate_ppm',
      nitrate: 'nitrate_ppm',
      nitrate_ppm: 'nitrate_ppm',
      po4: 'phosphate_ppm',
      phosphate: 'phosphate_ppm',
      phosphate_ppm: 'phosphate_ppm',
      salinity: 'salinity_ppt',
      salinity_ppt: 'salinity_ppt',
      temp: 'temperature',
      temperatura: 'temperature',
      temperature: 'temperature'
    };
    const field = codeMap[payload.parameter_code] || payload.parameter_code;
    payload[field] = parseFloat(payload.value);
  }

  if (payload.temperature !== undefined && payload.temperature !== null) {
    payload.temperature = parseFloat(payload.temperature);
  } else if (payload.temperatura !== undefined && payload.temperatura !== null) {
    payload.temperature = parseFloat(payload.temperatura);
  }

  // ID idempotente desde el primer intento: si la petición llega al servidor pero la
  // respuesta se pierde, el reintento desde la cola no crea un duplicado.
  if (!payload.client_uuid) {
    const { generateClientUUID } = await import('./utils/offlineQueue');
    payload.client_uuid = generateClientUUID();
  }

  // Se intenta siempre el envío (navigator.onLine puede decir "sin conexión" por error). Si de
  // verdad no hay red, fetch falla al instante y la medición se encola en IndexedDB.
  try {
    return await sendQueuedMeasurement(tankId, payload);
  } catch (err) {
    if (isNetworkError(err)) {
      const { enqueueOfflineMeasurement } = await import('./utils/offlineQueue');
      const queued = await enqueueOfflineMeasurement(tankId, payload);
      return { ...queued.payload, id: queued.client_uuid, is_offline_pending: true };
    }
    throw err;
  }
}

export async function recordBatchMeasurements(tankId, batchData) {
  const res = await authFetch(`/tanks/${tankId}/measurements/batch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(batchData),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al registrar lote de mediciones');
  }
  return res.json();
}

export async function deleteMeasurement(measurementId) {
  const res = await authFetch(`/measurements/${measurementId}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al eliminar medición');
  }
  return true;
}

export async function fetchWaterChanges(tankId) {
  const res = await authFetch(`/tanks/${tankId}/water-changes`);
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener cambios de agua');
  }
  return res.json();
}

export async function recordWaterChange(tankId, data) {
  const res = await authFetch(`/tanks/${tankId}/water-changes`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al registrar cambio de agua');
  }
  return res.json();
}

export async function updateWaterChange(tankId, waterChangeId, data) {
  const res = await authFetch(`/tanks/${tankId}/water-changes/${waterChangeId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al guardar el cambio de agua');
  }
  return res.json();
}

export async function deleteWaterChange(tankId, waterChangeId) {
  const res = await authFetch(`/tanks/${tankId}/water-changes/${waterChangeId}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al eliminar el cambio de agua');
  }
  return true;
}

// ----------------- SENSORES AQUAREEF (ESP32) -----------------

async function jsonOrThrow(res, fallback) {
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error((typeof errData.detail === 'string' && errData.detail) || fallback);
  }
  return res.json();
}

export async function fetchSensorDevices(tankId) {
  const res = await authFetch(`/devices?tank_id=${encodeURIComponent(tankId)}`);
  return jsonOrThrow(res, 'Error al obtener los sensores');
}

// Devuelve el dispositivo con su token. El token solo llega esta vez.
export async function createSensorDevice(tankId, name) {
  const res = await authFetch('/devices', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ tank_id: tankId, name }),
  });
  return jsonOrThrow(res, 'Error al registrar el sensor');
}

export async function revokeSensorDevice(deviceId) {
  const res = await authFetch(`/devices/${deviceId}`, { method: 'DELETE' });
  return jsonOrThrow(res, 'Error al dar de baja el sensor');
}

export async function fetchSensorReadings(tankId, hours = 24) {
  const res = await authFetch(`/tanks/${tankId}/sensor-readings?hours=${hours}`);
  return jsonOrThrow(res, 'Error al obtener las lecturas del sensor');
}

// ----------------- BITÁCORA, HABITANTES Y MODO CICLADO -----------------

const jsonBody = (method, data) => ({
  method,
  headers: { 'Content-Type': 'application/json' },
  body: JSON.stringify(data ?? {}),
});

export async function fetchTankEvents(tankId, days = 90) {
  const res = await authFetch(`/tanks/${tankId}/events?days=${days}`);
  return jsonOrThrow(res, 'Error al obtener la bitácora');
}

export async function createTankEvent(tankId, data) {
  const res = await authFetch(`/tanks/${tankId}/events`, jsonBody('POST', data));
  return jsonOrThrow(res, 'Error al guardar en la bitácora');
}

export async function deleteTankEvent(tankId, eventId) {
  const res = await authFetch(`/tanks/${tankId}/events/${eventId}`, { method: 'DELETE' });
  if (!res.ok) await jsonOrThrow(res, 'Error al borrar la entrada');
  return true;
}

export async function fetchInhabitants(tankId, includeRemoved = false) {
  const res = await authFetch(`/tanks/${tankId}/inhabitants?include_removed=${includeRemoved}`);
  return jsonOrThrow(res, 'Error al obtener los habitantes');
}

export async function addInhabitant(tankId, data) {
  const res = await authFetch(`/tanks/${tankId}/inhabitants`, jsonBody('POST', data));
  return jsonOrThrow(res, 'Error al agregar el habitante');
}

export async function removeInhabitant(tankId, inhabitantId, reason) {
  const res = await authFetch(`/tanks/${tankId}/inhabitants/${inhabitantId}/remove`, jsonBody('POST', { reason }));
  return jsonOrThrow(res, 'Error al actualizar el habitante');
}

export async function deleteInhabitant(tankId, inhabitantId) {
  const res = await authFetch(`/tanks/${tankId}/inhabitants/${inhabitantId}`, { method: 'DELETE' });
  if (!res.ok) await jsonOrThrow(res, 'Error al borrar el habitante');
  return true;
}

export async function startCycling(tankId) {
  const res = await authFetch(`/tanks/${tankId}/cycling/start`, { method: 'POST' });
  return jsonOrThrow(res, 'Error al activar el modo ciclado');
}

export async function completeCycling(tankId) {
  const res = await authFetch(`/tanks/${tankId}/cycling/complete`, { method: 'POST' });
  return jsonOrThrow(res, 'Error al completar el ciclado');
}

export async function cancelCycling(tankId) {
  const res = await authFetch(`/tanks/${tankId}/cycling`, { method: 'DELETE' });
  return jsonOrThrow(res, 'Error al desactivar el modo ciclado');
}

export async function fetchConsumption(tankId, body) {
  const res = await authFetch(`/tanks/${tankId}/consumption`, jsonBody('POST', body));
  return jsonOrThrow(res, 'Error al calcular el consumo');
}

export async function fetchDosingConsent() {
  const res = await authFetch('/dosing/consent');
  return jsonOrThrow(res, 'Error al obtener el aviso de la calculadora');
}

export async function acceptDosingConsent(version) {
  const res = await authFetch('/dosing/consent', jsonBody('POST', { version }));
  return jsonOrThrow(res, 'Error al registrar la aceptación');
}

export async function fetchPublicDosingProducts() {
  const res = await authFetch('/dosing/products');
  return jsonOrThrow(res, 'Error al obtener los productos');
}

// ----------------- MANTENIMIENTO MECÁNICO Y EQUIPO -----------------

export async function fetchMaintenanceTasks(tankId, includeDisabled = true) {
  const res = await authFetch(`/tanks/${tankId}/maintenance?include_disabled=${includeDisabled}`);
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener tareas de mantenimiento');
  }
  return res.json();
}

export async function createMaintenanceTask(tankId, data) {
  const res = await authFetch(`/tanks/${tankId}/maintenance`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al crear tarea de mantenimiento');
  }
  return res.json();
}

export async function updateMaintenanceTask(taskId, data) {
  const res = await authFetch(`/maintenance/${taskId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al actualizar tarea de mantenimiento');
  }
  return res.json();
}

export async function completeMaintenanceTask(taskId, notes = null) {
  const res = await authFetch(`/maintenance/${taskId}/complete`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ notes }),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al marcar tarea como completada');
  }
  return res.json();
}

export async function deleteMaintenanceTask(taskId) {
  const res = await authFetch(`/maintenance/${taskId}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al eliminar tarea de mantenimiento');
  }
  return true;
}

// ----------------- PANEL DE CONTROL DE ADMINISTRADOR -----------------

export async function fetchAdminUsers() {
  const res = await authFetch('/admin/users');
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener usuarios para administración');
  }
  return res.json();
}

export async function updateAdminUser(userId, data) {
  const res = await authFetch(`/admin/users/${userId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al actualizar usuario');
  }
  return res.json();
}

export async function deleteAdminUser(userId) {
  const res = await authFetch(`/admin/users/${userId}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al eliminar usuario');
  }
  return res.json();
}

// Calculadora de dosis según etiqueta (el backend la restringe al administrador)
export async function fetchDosingProducts() {
  const res = await authFetch('/admin/dosing/products');
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(typeof errData.detail === 'string' ? errData.detail : 'No se pudieron cargar los productos');
  }
  return res.json();
}

export async function calculateDosing(data) {
  const res = await authFetch('/admin/dosing/calculate', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(typeof errData.detail === 'string' ? errData.detail : 'Revisa los valores ingresados');
  }
  return res.json();
}

// ----------------- NOTIFICACIONES PUSH (VAPID) -----------------

export async function fetchVapidPublicKey() {
  const res = await fetch(`${API_BASE}/push/vapid-public-key`);
  if (!res.ok) {
    throw new Error('Error al obtener la clave pública VAPID');
  }
  return res.json();
}

export async function registerPushSubscription(data) {
  const res = await authFetch('/push/subscribe', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al registrar suscripción push');
  }
  return res.json();
}

export async function unregisterPushSubscription(endpoint) {
  const res = await authFetch('/push/unsubscribe', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ endpoint }),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al desuscribir notificaciones push');
  }
  return res.json();
}

export async function updatePushPreferences(preferences) {
  const res = await authFetch('/push/preferences', {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(preferences),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al actualizar preferencias push');
  }
  return res.json();
}

export async function sendTestPush() {
  const res = await authFetch('/push/test', {
    method: 'POST',
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al enviar notificación de prueba');
  }
  return res.json();
}

export async function fetchMarineProfiles() {
  const res = await authFetch('/marine-profiles');
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al obtener perfiles marinos');
  }
  return res.json();
}

export async function sendDiagnosticFeedback(feedbackData) {
  const res = await authFetch('/diagnostics/feedback', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(feedbackData),
  });
  if (!res.ok) {
    const errData = await res.json().catch(() => ({}));
    throw new Error(errData.detail || 'Error al enviar reporte de feedback');
  }
  return res.json();
}
