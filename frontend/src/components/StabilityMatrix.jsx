import React from 'react';
import { X, Info } from 'lucide-react';
import { tr } from '../i18nUi';

// Matriz de estabilidad biológica: cómo se calcula el porcentaje del panel.
// Los datos vienen de analytics.stability (backend/stability.py).

const STATUS = {
  en_rango: { label: 'En rango', cls: 'text-emerald-300' },
  en_margen: { label: 'En el límite (margen del kit)', cls: 'text-amber-300' },
  aceptable: { label: 'Aceptable', cls: 'text-amber-300' },
  fuera: { label: 'Fuera de rango', cls: 'text-coral-400' },
  sin_medir: { label: 'Sin medir', cls: 'text-slate-500' },
  desactualizado: { label: 'Más de 30 días', cls: 'text-slate-500' },
};

const CONFIDENCE = { alta: 'Alta', media: 'Media', baja: 'Baja' };

function scoreCls(s) {
  if (s === null || s === undefined) return 'text-slate-500';
  if (s >= 85) return 'text-emerald-300';
  if (s >= 70) return 'text-amber-300';
  return 'text-coral-400';
}

function fmt(v, unit, showUnit = true) {
  if (v === null || v === undefined) return '—';
  const n = Number(v);
  const dec = unit === 'SG' ? 3 : Math.abs(n) < 1 && n !== 0 ? 2 : Number.isInteger(n) ? 0 : 1;
  return `${n.toFixed(dec)}${showUnit && unit ? ` ${unit}` : ''}`;
}

export default function StabilityMatrix({ stability, onClose }) {
  if (!stability) return null;
  const rows = stability.rows || [];

  return (
    <div className="mt-4 rounded-2xl border border-marine-700/80 bg-marine-950/90 p-4 space-y-3 animate-in fade-in">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h3 className="text-sm font-black text-white">{tr('Matriz de estabilidad biológica')}</h3>
          <p className="text-xs text-slate-400">
            {tr('Confianza')}: <span className="font-bold text-slate-200">{tr(CONFIDENCE[stability.confidence] || stability.confidence)}</span>
            {' · '}
            {stability.measured}/{stability.expected} {tr('parámetros medidos en los últimos 30 días')}
          </p>
        </div>
        {onClose && (
          <button
            type="button"
            onClick={onClose}
            className="w-8 h-8 rounded-lg bg-marine-800 text-slate-400 hover:text-white flex items-center justify-center shrink-0"
            aria-label={tr('Cerrar')}
          >
            <X className="w-4 h-4" />
          </button>
        )}
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-[11px] sm:text-xs">
          <thead>
            <tr className="text-slate-400 text-left">
              <th className="py-1.5 pr-2 font-semibold">{tr('Parámetro')}</th>
              <th className="py-1.5 pr-2 font-semibold">{tr('Última')}</th>
              <th className="py-1.5 pr-2 font-semibold">{tr('Ideal')}</th>
              <th className="py-1.5 pr-2 font-semibold text-right">{tr('Rango')}</th>
              <th className="py-1.5 pr-2 font-semibold text-right">{tr('Var.')}</th>
              <th className="hidden sm:table-cell py-1.5 pr-2 font-semibold text-right">{tr('Peso')}</th>
              <th className="py-1.5 font-semibold text-right">{tr('Total')}</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const st = STATUS[r.status] || STATUS.sin_medir;
              return (
                <tr key={r.parameter} className="border-t border-marine-800/80 align-top">
                  <td className="py-1.5 pr-2">
                    <span className="font-semibold text-slate-200 block">{tr(r.name)}</span>
                    <span className={`text-[10px] ${st.cls}`}>{tr(st.label)}</span>
                  </td>
                  <td className="py-1.5 pr-2 text-slate-200 whitespace-nowrap">
                    {fmt(r.value, r.unit)}
                    {r.free_nh3 !== undefined && r.free_nh3 !== null && (
                      <span
                        className={`block text-[10px] ${r.evaluated_as === 'free_nh3' ? 'text-cyan-300' : 'text-slate-500'}`}
                        title={tr('Parte tóxica del amoníaco total, calculada con tu pH y temperatura.')}
                      >
                        {tr('NH3 libre')} ≈ {Number(r.free_nh3).toFixed(3)}
                      </span>
                    )}
                  </td>
                  <td className="py-1.5 pr-2 text-slate-400 whitespace-nowrap">
                    {fmt(r.min, r.unit, false)} – {fmt(r.max, r.unit)}
                    {(r.ok_min !== null && r.ok_min !== undefined) && (
                      <span className="block text-[10px] text-slate-500">
                        {tr('aceptable')} {fmt(r.ok_min, r.unit, false)} – {fmt(r.ok_max, r.unit, false)}
                      </span>
                    )}
                  </td>
                  <td className={`py-1.5 pr-2 text-right ${scoreCls(r.range_score)}`}>{r.range_score ?? '—'}</td>
                  <td className={`py-1.5 pr-2 text-right ${scoreCls(r.variation_score)}`} title={r.readings ? `${r.readings} ${tr('lecturas en 14 días')}` : ''}>
                    {r.variation_score ?? '—'}
                  </td>
                  <td className="hidden sm:table-cell py-1.5 pr-2 text-right text-slate-400">×{r.weight}</td>
                  <td className={`py-1.5 text-right font-black ${scoreCls(r.score)}`}>{r.score ?? '—'}</td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      {stability.caps?.length > 0 && (
        <ul className="text-xs text-coral-300 space-y-0.5">
          {stability.caps.map((c, i) => <li key={i}>• {tr(c)}</li>)}
        </ul>
      )}

      <div className="flex gap-2 text-[11px] text-slate-400 leading-relaxed bg-marine-900/60 rounded-xl p-2.5 border border-marine-800">
        <Info className="w-3.5 h-3.5 shrink-0 mt-0.5 text-cyan-400" />
        <p>
          {tr('Cómo se calcula: cada parámetro vale 75 % por qué tan cerca está de la meta de tu perfil (100 en la meta, 85 en el borde del ideal, de 80 a 60 en el rango aceptable y menos de 55 fuera) y 25 % por cuánto varió en los últimos 14 días. Se descuenta el margen de error del kit. El total es el promedio ponderado: amoníaco, nitrito, temperatura y salinidad pesan más. Los parámetros sin medir no bajan el puntaje, pero sí la confianza.')}
        </p>
      </div>
    </div>
  );
}
