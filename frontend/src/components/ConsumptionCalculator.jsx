import React, { useCallback, useEffect, useMemo, useState } from 'react';
import { Calculator, AlertTriangle, Info, ShieldCheck } from 'lucide-react';
import { acceptDosingConsent, fetchConsumption, fetchDosingConsent, fetchPublicDosingProducts } from '../api';
import { tr } from '../i18nUi';

// Calculadora de consumo diario de KH, calcio y magnesio para acuarios de arrecife.
// El acuarista indica qué dosis usa hoy; el servidor separa los tramos entre cambios de agua,
// calcula cuánto cambia cada parámetro por día y lo traduce a la dosis que repone el consumo.
const PARAMS = [
  { key: 'kh', label: 'KH (alcalinidad)' },
  { key: 'calcium', label: 'Calcio' },
  { key: 'magnesium', label: 'Magnesio' },
];
const WINDOWS = [14, 21, 30, 60];
const storageKey = (tankId) => `aquareef-consumption-${tankId}`;

const emptyDoses = () => Object.fromEntries(PARAMS.map(p => [p.key, { amount: '', unit: 'solution_ml', product: '', rise: '' }]));

const sign = (v) => (v > 0 ? `+${v}` : `${v}`);

const STATUS_STYLE = {
  consume: 'border-cyan-500/40',
  estable: 'border-emerald-500/40',
  sube: 'border-amber-500/50',
  sin_datos: 'border-marine-800',
  revisar: 'border-coral-500/60',
};

const OTHER_SOURCES = { kalkwasser: 'kalkwasser', calcium_reactor: 'reactor de calcio' };

// Aviso que hay que aceptar antes del primer uso. El texto viene del servidor, que registra
// la versión y la huella del texto aceptado.
function ConsentGate({ consent, onAccepted }) {
  const [checked, setChecked] = useState(false);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const accept = async () => {
    setSaving(true); setError('');
    try { await acceptDosingConsent(consent.version); onAccepted(); }
    catch (err) { setError(err.message); }
    finally { setSaving(false); }
  };
  return (
    <div className="glass-panel rounded-3xl p-5 border border-amber-500/50 bg-marine-900/80 space-y-4">
      <h3 className="font-black text-lg text-white flex items-center gap-2">
        <ShieldCheck className="w-5 h-5 text-amber-400" /> {tr(consent.title)}
      </h3>
      <ul className="space-y-2 list-disc pl-5">
        {consent.points.map((p, i) => <li key={i} className="text-sm text-slate-200">{tr(p)}</li>)}
      </ul>
      <p className="text-xs text-slate-400">
        {tr('Lee los')} <a href="/terminos" target="_blank" rel="noopener noreferrer" className="text-cyan-300 underline">{tr('Términos de Uso')}</a> ({tr('secciones 4 y 11')}).
      </p>
      <label className="flex items-start gap-2.5 text-sm text-slate-100 cursor-pointer">
        <input type="checkbox" className="mt-1 w-4 h-4 accent-cyan-400" checked={checked} onChange={e => setChecked(e.target.checked)} />
        <span>{tr('Leí y entiendo el aviso. Revisaré la etiqueta de mi producto antes de añadir cualquier cantidad.')}</span>
      </label>
      {error && <p className="text-xs text-coral-400">{error}</p>}
      <button type="button" disabled={!checked || saving} onClick={accept}
        className="w-full px-4 py-3 rounded-xl bg-cyan-400 text-slate-900 text-sm font-black disabled:opacity-40">
        {saving ? tr('Guardando…') : tr('Acepto y quiero usar la calculadora')}
      </button>
    </div>
  );
}

const inputCls = 'w-full bg-marine-950/70 border border-marine-700 rounded-xl px-3 py-2 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cyan-500';

export default function ConsumptionCalculator({ tank }) {
  const tankId = tank?.id;
  const [products, setProducts] = useState([]);
  const [windowDays, setWindowDays] = useState(21);
  const [doses, setDoses] = useState(emptyDoses);
  const [result, setResult] = useState(null);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);
  const [consent, setConsent] = useState(null);

  useEffect(() => { fetchPublicDosingProducts().then(setProducts).catch(() => setProducts([])); }, []);
  useEffect(() => {
    fetchDosingConsent().then(setConsent).catch(err => setError(err.message));
  }, []);

  // Las dosis que usa el acuarista se recuerdan por acuario en este dispositivo
  useEffect(() => {
    if (!tankId) return;
    try {
      const saved = JSON.parse(localStorage.getItem(storageKey(tankId)) || 'null');
      setDoses(saved?.doses ? { ...emptyDoses(), ...saved.doses } : emptyDoses());
      setWindowDays(saved?.windowDays || 21);
    } catch { setDoses(emptyDoses()); }
    setResult(null);
  }, [tankId]);

  const body = useMemo(() => {
    const out = {};
    for (const p of PARAMS) {
      const d = doses[p.key];
      const amount = Number(d.amount);
      if (!amount || amount <= 0) continue;
      if (d.unit === 'custom_ml') {
        const rise = Number(d.rise);
        if (rise > 0) out[p.key] = { amount, unit: 'custom_ml', rise_per_ml_100l: rise };
      } else {
        out[p.key] = { amount, unit: d.unit, ...(d.product ? { product: d.product } : {}) };
      }
    }
    return { window_days: windowDays, doses: out };
  }, [doses, windowDays]);

  const calculate = useCallback(async () => {
    if (!tankId) return;
    setLoading(true); setError('');
    try {
      setResult(await fetchConsumption(tankId, body));
      try { localStorage.setItem(storageKey(tankId), JSON.stringify({ doses, windowDays })); } catch { /* sin almacenamiento */ }
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  }, [tankId, body, doses, windowDays]);

  // Primer cálculo al abrir (con las dosis guardadas), solo con el aviso aceptado
  const accepted = Boolean(consent?.accepted);
  useEffect(() => { if (tankId && accepted) calculate(); }, [tankId, accepted]); // eslint-disable-line react-hooks/exhaustive-deps

  const setDose = (key, field, value) => setDoses(prev => ({ ...prev, [key]: { ...prev[key], [field]: value } }));

  if (!consent) {
    return error ? <p className="text-sm text-coral-400">{error}</p> : <p className="text-sm text-slate-400">{tr('Cargando…')}</p>;
  }
  if (!consent.accepted) {
    return <ConsentGate consent={consent} onAccepted={() => setConsent(c => ({ ...c, accepted: true }))} />;
  }

  return (
    <div className="space-y-5">
      <div className="glass-panel rounded-3xl p-5 border border-marine-800 bg-marine-900/60 space-y-4">
        <div>
          <h3 className="font-black text-lg text-white flex items-center gap-2">
            <Calculator className="w-5 h-5 text-cyan-400" /> {tr('Consumo diario')}
          </h3>
          <p className="text-xs text-slate-400 mt-1">
            {tr('Calcula cuánto KH, calcio y magnesio consume tu acuario por día con tus mediciones. Indica la dosis diaria que usas hoy (deja 0 si no dosificas).')}
          </p>
          <p className="text-xs text-amber-200 mt-2">
            {tr('Volumen configurado')}: <strong>{tank?.volume_liters} L</strong>. {tr('Debe ser el volumen neto de agua (sin roca, arena ni espacio vacío); si no lo es, corrígelo antes de usar los resultados.')}
          </p>
        </div>

        <div className="space-y-3">
          {PARAMS.map(p => {
            const d = doses[p.key];
            const options = products.filter(pr => pr.parameter === p.key);
            return (
              <div key={p.key} className="p-3 rounded-2xl bg-marine-950/40 border border-marine-800 space-y-2">
                <p className="text-xs font-black text-slate-200">{tr(p.label)}</p>
                <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
                  <input type="number" min="0" step="any" inputMode="decimal" className={inputCls}
                    value={d.amount} onChange={e => setDose(p.key, 'amount', e.target.value)}
                    placeholder={tr('Dosis al día')} aria-label={`${tr('Dosis al día')} ${tr(p.label)}`} />
                  <select className={inputCls} value={d.unit} onChange={e => setDose(p.key, 'unit', e.target.value)}
                    aria-label={tr('Unidad')}>
                    <option value="solution_ml">{tr('ml de solución')}</option>
                    <option value="dry_g">{tr('g de polvo')}</option>
                    <option value="custom_ml">{tr('ml (otro producto)')}</option>
                  </select>
                  {d.unit === 'custom_ml' ? (
                    <input type="number" min="0" step="any" inputMode="decimal" className={`${inputCls} col-span-2`}
                      value={d.rise} onChange={e => setDose(p.key, 'rise', e.target.value)}
                      placeholder={tr('Cuánto sube 1 ml en 100 L (etiqueta)')} />
                  ) : (
                    <select className={`${inputCls} col-span-2`} value={d.product}
                      onChange={e => setDose(p.key, 'product', e.target.value)} aria-label={tr('Producto')}>
                      {options.map(o => <option key={o.key} value={o.key}>{o.name}</option>)}
                    </select>
                  )}
                </div>
              </div>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <span className="text-xs text-slate-400 font-semibold">{tr('Analizar los últimos')}</span>
          {WINDOWS.map(w => (
            <button key={w} type="button" onClick={() => setWindowDays(w)}
              className={`px-2.5 py-1 rounded-lg text-xs font-bold border ${windowDays === w ? 'bg-cyan-400 text-slate-900 border-cyan-400' : 'border-marine-700 text-slate-300'}`}>
              {w} {tr('días')}
            </button>
          ))}
          <button type="button" onClick={calculate} disabled={loading}
            className="ml-auto px-4 py-2 rounded-xl bg-cyan-400 text-slate-900 text-xs font-black disabled:opacity-50">
            {loading ? tr('Calculando…') : tr('Calcular')}
          </button>
        </div>
        {error && <p className="text-xs text-coral-400">{error}</p>}
      </div>

      {result && (
        <div className="space-y-3">
          {result.parameters.map(row => (
            <div key={row.parameter} className={`glass-panel rounded-3xl p-5 border bg-marine-900/60 ${STATUS_STYLE[row.status] || STATUS_STYLE.sin_datos}`}>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-xs font-black uppercase tracking-wider text-slate-400">{tr(row.label)}</p>
                  {row.status === 'consume' ? (
                    <p className="text-2xl font-black text-white mt-1">
                      {row.consumption_per_day} <span className="text-sm text-slate-400">{row.unit}/{tr('día')}</span>
                    </p>
                  ) : (
                    <p className="text-sm font-bold text-slate-200 mt-1">
                      {row.status === 'sin_datos' ? tr('Sin datos suficientes') : row.status === 'estable' ? tr('Estable') : row.status === 'revisar' ? tr('Revisa tus datos') : tr('Está subiendo')}
                    </p>
                  )}
                </div>
                {row.confidence && (
                  <span className={`text-[11px] font-bold px-2 py-0.5 rounded-full border ${row.confidence === 'alta' ? 'border-emerald-500/50 text-emerald-300' : row.confidence === 'media' ? 'border-amber-500/50 text-amber-300' : 'border-marine-600 text-slate-400'}`}>
                    {tr('Confianza')} {tr(row.confidence)}
                  </span>
                )}
              </div>

              <p className="text-sm text-slate-300 mt-2">{tr(row.message)}</p>

              {row.status !== 'sin_datos' && (
                <div className="grid grid-cols-3 gap-2 mt-3 text-center">
                  <div className="rounded-xl bg-marine-950/50 border border-marine-800 py-2">
                    <p className="text-[10px] text-slate-500 font-bold">{tr('Cambio medido')}</p>
                    <p className="text-sm font-black text-slate-100">{sign(row.observed_per_day)}</p>
                  </div>
                  <div className="rounded-xl bg-marine-950/50 border border-marine-800 py-2">
                    <p className="text-[10px] text-slate-500 font-bold">{tr('Aporta tu dosis')}</p>
                    <p className="text-sm font-black text-slate-100">+{row.dose_per_day}</p>
                  </div>
                  <div className="rounded-xl bg-marine-950/50 border border-marine-800 py-2">
                    <p className="text-[10px] text-slate-500 font-bold">{tr('Margen de error')}</p>
                    <p className="text-sm font-black text-slate-100">±{row.uncertainty_per_day}</p>
                  </div>
                </div>
              )}

              {row.dose_plan && (
                <div className="mt-3 p-3 rounded-2xl bg-cyan-950/40 border border-cyan-500/30 space-y-1">
                  {row.dose_plan.keep ? (
                    <>
                      <p className="text-[11px] font-black uppercase tracking-wider text-cyan-400">{tr('Tu dosis actual ya repone el consumo')}</p>
                      <p className="text-lg font-black text-white">{row.dose_plan.current_amount} {row.dose_plan.unit}/{tr('día')}</p>
                      <p className="text-[11px] text-slate-400">{tr('Mantenla y sigue midiendo.')}</p>
                    </>
                  ) : (
                    <>
                      <p className="text-[11px] font-black uppercase tracking-wider text-cyan-400">{tr('Primer paso sugerido')}</p>
                      <p className="text-lg font-black text-white">
                        {row.dose_plan.current_amount} → {row.dose_plan.start_amount} {row.dose_plan.unit}/{tr('día')}
                        {row.dose_plan.product && <span className="text-xs text-slate-400 font-semibold"> · {row.dose_plan.product}</span>}
                      </p>
                      <p className="text-[11px] text-slate-300">
                        {tr('Dosis que repondría el consumo')}: ~{row.dose_plan.target_amount} {row.dose_plan.unit}/{tr('día')}. {tr('No saltes directo: haz este primer paso, vuelve a medir en 3–4 días y recalcula.')}
                      </p>
                    </>
                  )}
                  {row.dose_plan.recipe && <p className="text-[11px] text-slate-400">{tr('Solución según la etiqueta')}: {row.dose_plan.recipe}</p>}
                  <p className="text-[11px] text-amber-200 font-semibold">{tr('Compara esta cantidad con la etiqueta de tu producto antes de añadirla. Si no coincide, sigue la etiqueta.')}</p>
                </div>
              )}

              {row.dose_blocked?.length > 0 && (
                <div className="mt-3 p-3 rounded-2xl bg-amber-950/40 border border-amber-500/40">
                  <p className="text-[11px] font-black uppercase tracking-wider text-amber-300">{tr('No sugerimos una dosis porque')}</p>
                  <ul className="list-disc pl-4 mt-1 space-y-0.5">
                    {row.dose_blocked.map((b, i) => <li key={i} className="text-xs text-amber-100">{tr(b)}</li>)}
                  </ul>
                </div>
              )}

              {row.days_to_limit !== undefined && (
                <p className="text-xs text-amber-300 font-semibold mt-2">
                  {tr('Con lo que haces hoy, llega a')} {row.limit} {row.unit} {tr('en unos')} {row.days_to_limit} {tr('días')}.
                </p>
              )}
              {row.warnings?.map((w, i) => (
                <p key={i} className="text-[11px] text-slate-500 mt-1">{tr(w)}</p>
              ))}
              {row.status !== 'sin_datos' && (
                <p className="text-[11px] text-slate-500 mt-1">{row.points} {tr('mediciones en')} {row.span_days} {tr('días')}</p>
              )}
            </div>
          ))}

          {result.ratio_note && (
            <div className="p-3 rounded-2xl bg-amber-950/40 border border-amber-500/40 text-amber-200 text-xs flex gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" /> <span>{tr(result.ratio_note)}</span>
            </div>
          )}
          {OTHER_SOURCES[result.dosing_method] && (
            <div className="p-3 rounded-2xl bg-amber-950/40 border border-amber-500/40 text-amber-200 text-xs flex gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0" />
              <span>{tr('Tu acuario usa')} {tr(OTHER_SOURCES[result.dosing_method])}: {tr('su aporte de KH y calcio no se puede calcular aquí, así que no se sugieren dosis para esos dos parámetros.')}</span>
            </div>
          )}
          <p className="text-[11px] text-slate-500 flex gap-1.5">
            <Info className="w-3.5 h-3.5 shrink-0" /> {tr(result.assumption)} {tr('Los cambios de agua se excluyen del cálculo.')}
          </p>
          <p className="text-[11px] text-slate-500">
            {tr('Estimación orientativa con tus datos y los de la etiqueta del fabricante; no es asesoría profesional. Tú decides qué añades a tu acuario.')} {tr('AquaReef no está afiliada a los fabricantes mencionados; sus marcas pertenecen a sus titulares.')}
          </p>
        </div>
      )}
    </div>
  );
}
