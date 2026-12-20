import React, { useState } from 'react';
import { RefreshCcw } from 'lucide-react';
import { cancelCycling, completeCycling } from '../api';
import { tr } from '../i18nUi';

const STEPS = [
  { id: 'amoniaco', label: 'Amoníaco' },
  { id: 'nitrito', label: 'Nitrito' },
  { id: 'listo', label: 'Listo' },
];
const STEP_INDEX = { sin_datos: -1, en_proceso: 0, amoniaco: 0, nitrito: 1, confirmar: 1, casi: 2, listo: 2 };

const fmt = (v) => (v === null || v === undefined ? '—' : Number(v).toLocaleString([], { maximumFractionDigits: 2 }));

export default function CyclingCard({ tankId, cycling, onChanged }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  if (!cycling) return null;
  const idx = STEP_INDEX[cycling.stage] ?? -1;
  const ready = cycling.ready;

  const act = async (fn) => {
    setBusy(true); setError('');
    try { await fn(); onChanged?.(); } catch (err) { setError(err.message); } finally { setBusy(false); }
  };

  return (
    <div className={`glass-panel rounded-3xl p-5 border ${ready ? 'border-emerald-500/50 bg-emerald-950/20' : 'border-cyan-500/40 bg-marine-900/70'}`}>
      <div className="flex items-start justify-between gap-3">
        <div>
          <p className="text-[11px] font-black uppercase tracking-wider text-cyan-400 flex items-center gap-1.5">
            <RefreshCcw className="w-3.5 h-3.5" /> {tr('Modo ciclado')} · {tr('día')} {cycling.days}
          </p>
          <h3 className={`text-lg font-black mt-1 ${ready ? 'text-emerald-300' : 'text-white'}`}>{tr(cycling.title)}</h3>
        </div>
        <span className="text-[11px] text-slate-500 text-right">{tr('Suele tardar')}<br />{tr(cycling.typical)}</span>
      </div>

      <div className="flex items-center gap-1.5 mt-4" aria-label={tr('Etapas del ciclo')}>
        {STEPS.map((s, i) => (
          <div key={s.id} className="flex-1">
            <div className={`h-1.5 rounded-full ${i < idx || (i === idx && ready) ? 'bg-emerald-400' : i === idx ? 'bg-cyan-400' : 'bg-marine-800'}`} />
            <p className={`text-[11px] mt-1 font-bold ${i === idx ? 'text-slate-100' : 'text-slate-500'}`}>{tr(s.label)}</p>
          </div>
        ))}
      </div>

      <div className="grid grid-cols-3 gap-2 mt-4 text-center">
        {[['NH₃/NH₄', cycling.last?.ammonia], ['NO₂', cycling.last?.nitrite], ['NO₃', cycling.last?.nitrate]].map(([k, v]) => (
          <div key={k} className="rounded-xl bg-marine-950/50 border border-marine-800 py-2">
            <p className="text-[10px] text-slate-500 font-bold">{k}</p>
            <p className="text-sm font-black text-slate-100">{fmt(v)} <span className="text-[10px] text-slate-500 font-semibold">ppm</span></p>
          </div>
        ))}
      </div>

      <p className="text-sm text-slate-300 mt-4">{tr(cycling.message)}</p>
      <p className="text-sm text-cyan-200 font-semibold mt-1">{tr(cycling.next_step)}</p>

      {error && <p className="text-xs text-coral-400 mt-2">{error}</p>}
      <div className="flex flex-wrap gap-2 mt-4 justify-end">
        <button type="button" disabled={busy}
          onClick={() => { if (window.confirm(tr('¿Desactivar el modo ciclado?'))) act(() => cancelCycling(tankId)); }}
          className="px-3 py-2 text-xs font-bold text-slate-400 hover:text-white">
          {tr('Desactivar')}
        </button>
        {ready && (
          <button type="button" disabled={busy} onClick={() => act(() => completeCycling(tankId))}
            className="px-4 py-2 rounded-xl bg-emerald-400 text-slate-900 text-xs font-black">
            {tr('Terminar modo ciclado')}
          </button>
        )}
      </div>
    </div>
  );
}
