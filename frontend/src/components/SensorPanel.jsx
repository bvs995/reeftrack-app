import React, { useCallback, useEffect, useState } from 'react';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Tooltip,
  Legend,
} from 'chart.js';
import { Line } from 'react-chartjs-2';
import { Cpu, Plus, Copy, Check, Trash2, Thermometer, Droplet, Ruler, X, RefreshCw } from 'lucide-react';
import {
  fetchSensorReadings,
  createSensorDevice,
  revokeSensorDevice,
} from '../api';
import { tr } from '../i18nUi';

ChartJS.register(CategoryScale, LinearScale, PointElement, LineElement, Tooltip, Legend);

const REFRESH_MS = 60_000;
const WAITING_REFRESH_MS = 10_000; // mientras un sensor recién agregado no manda su primera lectura
const ONLINE_WINDOW_MIN = 15; // el sensor reporta cada 5 min; 3 envíos perdidos = sin conexión

// Dirección a la que el ESP32 manda sus lecturas: la del backend (no la de la PWA en Vercel).
function serverUrl() {
  const raw = import.meta.env?.VITE_API_URL ? String(import.meta.env.VITE_API_URL).trim() : '';
  const base = raw ? raw.replace(/\/+$/, '').replace(/\/api$/, '') : window.location.origin;
  return base;
}

function minutesAgo(iso) {
  if (!iso) return null;
  return Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
}

function agoLabel(iso) {
  const m = minutesAgo(iso);
  if (m === null) return tr('nunca');
  if (m < 1) return tr('hace un momento');
  const ago = (s) => tr('hace %s').replace('%s', s);
  if (m < 60) return ago(`${m} min`);
  const h = Math.round(m / 60);
  if (h < 48) return ago(`${h} h`);
  return ago(`${Math.round(h / 24)} ${tr('días')}`);
}

function CopyButton({ text, label }) {
  const [copied, setCopied] = useState(false);
  return (
    <button
      type="button"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(text);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        } catch {
          /* el usuario puede seleccionar el texto a mano */
        }
      }}
      className="shrink-0 px-3 py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-300 border border-cyan-500/40 text-xs font-bold flex items-center gap-1.5 active:scale-95 transition cursor-pointer"
    >
      {copied ? <Check className="w-4 h-4" /> : <Copy className="w-4 h-4" />}
      {copied ? tr('Copiado') : label}
    </button>
  );
}

function Stat({ icon: Icon, label, value, unit, note, warn }) {
  return (
    <div className={`rounded-2xl p-3.5 border ${warn ? 'border-amber-500/40 bg-amber-950/20' : 'border-marine-800 bg-marine-950/70'}`}>
      <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wider text-slate-400">
        <Icon className="w-3.5 h-3.5 text-cyan-400" />
        {label}
      </div>
      <div className="mt-1 flex items-baseline gap-1">
        <span className="text-2xl sm:text-3xl font-black text-white">{value ?? '--'}</span>
        {value != null && <span className="text-xs font-bold text-cyan-400">{unit}</span>}
      </div>
      {note && <p className={`mt-0.5 text-[11px] font-semibold ${warn ? 'text-amber-300' : 'text-slate-500'}`}>{note}</p>}
    </div>
  );
}

export default function SensorPanel({ tankId }) {
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [managing, setManaging] = useState(false);
  const [newName, setNewName] = useState('Sensor AquaReef');
  const [creating, setCreating] = useState(false);
  const [created, setCreated] = useState(null); // { name, token } recién creado: el token solo se ve aquí
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    if (!tankId) return;
    try {
      setData(await fetchSensorReadings(tankId, 24));
      setError('');
    } catch (e) {
      setError(e.message);
    }
  }, [tankId]);

  useEffect(() => {
    setData(null);
    setCreated(null);
    setManaging(false);
    load();
  }, [load]);

  // Si hay un sensor que todavía no se ha reportado, se consulta más seguido para que
  // aparezca su primera lectura sin recargar la página.
  const waitingFirstReading = (data?.devices || []).some(d => !d.last_seen_at);
  useEffect(() => {
    const id = setInterval(load, waitingFirstReading ? WAITING_REFRESH_MS : REFRESH_MS);
    return () => clearInterval(id);
  }, [load, waitingFirstReading]);

  const handleRefresh = async () => {
    setRefreshing(true);
    await load();
    setRefreshing(false);
  };

  const handleCreate = async (e) => {
    e.preventDefault();
    setCreating(true);
    setError('');
    try {
      const dev = await createSensorDevice(tankId, newName.trim() || 'Sensor AquaReef');
      setCreated({ name: dev.name, token: dev.token });
      await load();
    } catch (err) {
      setError(err.message);
    } finally {
      setCreating(false);
    }
  };

  const handleRevoke = async (device) => {
    if (!window.confirm(`${tr('¿Dar de baja')} "${device.name}"? ${tr('Su token dejará de funcionar. Las lecturas guardadas se conservan.')}`)) return;
    try {
      await revokeSensorDevice(device.id);
      await load();
    } catch (err) {
      setError(err.message);
    }
  };

  if (!tankId || !data) return null;

  const devices = data.devices || [];
  const latest = data.latest;
  const lastSeen = devices.map(d => d.last_seen_at).filter(Boolean).sort().pop() || null;
  const online = lastSeen && minutesAgo(lastSeen) <= ONLINE_WINDOW_MIN;
  const readings = data.readings || [];

  // Invitación compacta si este acuario aún no tiene sensor ni lecturas
  if (!devices.length && !latest && !managing && !created) {
    return (
      <div className="rounded-2xl p-4 border border-dashed border-marine-700 bg-marine-950/40 flex items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <Cpu className="w-5 h-5 text-cyan-400 shrink-0" />
          <p className="text-xs text-slate-300 font-semibold">
            {tr('¿Tienes un sensor AquaReef? Conéctalo para ver temperatura, pH y nivel en tiempo real.')}
          </p>
        </div>
        <button
          type="button"
          onClick={() => setManaging(true)}
          className="shrink-0 px-3.5 py-2 rounded-xl bg-cyan-500/20 hover:bg-cyan-500/30 text-cyan-300 border border-cyan-500/40 text-xs font-bold flex items-center gap-1.5 active:scale-95 transition cursor-pointer"
        >
          <Plus className="w-4 h-4" /> {tr('Agregar sensor')}
        </button>
      </div>
    );
  }

  const labels = readings.map(r => new Date(r.recorded_at).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' }));
  const chartData = {
    labels,
    datasets: [
      {
        label: `${tr('Temperatura')} (°C)`,
        data: readings.map(r => r.temperature),
        borderColor: '#22d3ee',
        backgroundColor: '#22d3ee',
        yAxisID: 'yT',
        pointRadius: 0,
        borderWidth: 2,
        spanGaps: true,
        tension: 0.3,
      },
      {
        label: 'pH',
        data: readings.map(r => r.ph),
        borderColor: '#34d399',
        backgroundColor: '#34d399',
        yAxisID: 'yP',
        pointRadius: 0,
        borderWidth: 2,
        spanGaps: true,
        tension: 0.3,
      },
    ],
  };
  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    interaction: { mode: 'index', intersect: false },
    plugins: { legend: { labels: { color: '#cbd5e1', boxWidth: 12, font: { size: 11 } } } },
    scales: {
      x: { ticks: { color: '#64748b', maxTicksLimit: 6, font: { size: 10 } }, grid: { color: 'rgba(100,116,139,0.15)' } },
      yT: { position: 'left', ticks: { color: '#22d3ee', font: { size: 10 } }, grid: { color: 'rgba(100,116,139,0.15)' } },
      yP: { position: 'right', ticks: { color: '#34d399', font: { size: 10 } }, grid: { display: false } },
    },
  };

  return (
    <div className="glass-panel rounded-3xl p-4 sm:p-5 border border-marine-700/80 space-y-4">
      <div className="flex items-center justify-between gap-2">
        <h2 className="text-xs sm:text-sm font-black uppercase tracking-wider text-slate-400 flex items-center gap-2">
          <Cpu className="w-4 h-4 text-cyan-400" />
          {tr('Sensor en vivo')}
          {devices.length > 0 && (
            <span className={`ml-1 text-[10px] font-black px-2 py-0.5 rounded-full border normal-case tracking-normal ${
              online ? 'bg-emerald-500/20 text-emerald-300 border-emerald-500/40' : 'bg-slate-700/40 text-slate-400 border-slate-600/60'
            }`}>
              {online ? tr('Conectado') : tr('Sin conexión')}
            </span>
          )}
        </h2>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onClick={handleRefresh}
            disabled={refreshing}
            className="p-1.5 rounded-lg text-slate-400 hover:text-cyan-300 disabled:opacity-60 cursor-pointer"
            aria-label={tr('Actualizar lecturas')}
            title={tr('Actualizar lecturas')}
          >
            <RefreshCw className={`w-4 h-4 ${refreshing ? 'animate-spin' : ''}`} />
          </button>
          <button
            type="button"
            onClick={() => { setManaging(m => !m); setCreated(null); }}
            className="text-xs font-bold text-slate-400 hover:text-cyan-300 px-2 py-1 rounded-lg cursor-pointer"
          >
            {managing ? tr('Cerrar') : tr('Administrar')}
          </button>
        </div>
      </div>

      {latest && (
        <>
          <div className="grid grid-cols-3 gap-2.5">
            <Stat icon={Thermometer} label={tr('Temperatura')} value={latest.temperature != null ? latest.temperature.toFixed(1) : null} unit="°C" />
            <Stat
              icon={Droplet}
              label="pH"
              value={latest.ph != null ? latest.ph.toFixed(2) : null}
              unit=""
              warn={latest.ph != null && latest.ph_calibrated === false}
              note={latest.ph != null && latest.ph_calibrated === false ? tr('Sin calibrar') : null}
            />
            <Stat icon={Ruler} label={tr('Nivel')} value={latest.level_cm != null ? latest.level_cm.toFixed(1) : null} unit="cm" note={latest.level_cm != null ? tr('al agua') : null} />
          </div>
          <p className="text-[11px] text-slate-500 font-semibold">
            {tr('Última lectura')}: {agoLabel(latest.recorded_at)}
          </p>
          {readings.length > 1 && (
            <div className="h-40 sm:h-48">
              <Line data={chartData} options={chartOptions} />
            </div>
          )}
        </>
      )}

      {!latest && devices.length > 0 && (
        <p className="text-xs text-slate-400">{tr('Esperando la primera lectura del sensor… se actualiza sola cada 10 s.')}</p>
      )}

      {error && <p className="text-xs font-semibold text-coral-300">{error}</p>}

      {managing && (
        <div className="space-y-3 pt-3 border-t border-marine-800">
          {created ? (
            <div className="space-y-3 rounded-2xl p-3.5 border border-cyan-500/40 bg-cyan-950/20">
              <div className="flex items-start justify-between gap-2">
                <p className="text-xs font-bold text-cyan-200">
                  {tr('Token de')} "{created.name}". {tr('Cópialo ahora: no se volverá a mostrar.')}
                </p>
                <button type="button" onClick={() => setCreated(null)} aria-label={tr('Cerrar')} className="text-slate-400 hover:text-white cursor-pointer">
                  <X className="w-4 h-4" />
                </button>
              </div>
              <div className="flex items-center gap-2">
                <code className="flex-1 min-w-0 break-all text-[11px] text-slate-100 bg-marine-950 border border-marine-800 rounded-xl px-3 py-2 select-all">{created.token}</code>
                <CopyButton text={created.token} label={tr('Copiar')} />
              </div>
              <div className="text-[11px] text-slate-300 space-y-1.5">
                <p className="font-bold text-slate-200">{tr('En el monitor serie del ESP32 escribe:')}</p>
                <code className="block break-all bg-marine-950 border border-marine-800 rounded-lg px-2.5 py-1.5">wifi {tr('<red>')} {tr('<contraseña>')}</code>
                <code className="block break-all bg-marine-950 border border-marine-800 rounded-lg px-2.5 py-1.5">token {created.token}</code>
                <code className="block break-all bg-marine-950 border border-marine-800 rounded-lg px-2.5 py-1.5">servidor {serverUrl()}</code>
              </div>
            </div>
          ) : (
            <form onSubmit={handleCreate} className="flex items-center gap-2">
              <input
                type="text"
                value={newName}
                maxLength={80}
                onChange={e => setNewName(e.target.value)}
                placeholder={tr('Nombre del sensor')}
                aria-label={tr('Nombre del sensor')}
                className="flex-1 min-w-0 bg-marine-950 border border-marine-700 rounded-xl px-3 py-2 text-sm text-white focus:outline-none focus:border-cyan-500"
              />
              <button
                type="submit"
                disabled={creating}
                className="shrink-0 px-3.5 py-2 rounded-xl bg-cyan-500 hover:bg-cyan-400 text-marine-950 text-xs font-black flex items-center gap-1.5 active:scale-95 transition disabled:opacity-50 cursor-pointer"
              >
                <Plus className="w-4 h-4" /> {creating ? tr('Creando…') : tr('Agregar sensor')}
              </button>
            </form>
          )}

          {devices.length > 0 && (
            <ul className="space-y-2">
              {devices.map(d => (
                <li key={d.id} className="flex items-center justify-between gap-2 rounded-xl px-3 py-2 bg-marine-950/70 border border-marine-800">
                  <div className="min-w-0">
                    <p className="text-sm font-bold text-slate-100 truncate">{d.name}</p>
                    <p className="text-[11px] text-slate-500">{tr('Último contacto')}: {agoLabel(d.last_seen_at)}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleRevoke(d)}
                    className="shrink-0 p-2 rounded-lg text-slate-400 hover:text-coral-300 hover:bg-coral-500/10 cursor-pointer"
                    aria-label={`${tr('Dar de baja')} ${d.name}`}
                    title={tr('Dar de baja')}
                  >
                    <Trash2 className="w-4 h-4" />
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
