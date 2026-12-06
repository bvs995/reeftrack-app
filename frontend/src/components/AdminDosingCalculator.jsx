import React, { useEffect, useState } from 'react';
import { Calculator, AlertTriangle } from 'lucide-react';
import { fetchDosingProducts, calculateDosing } from '../api';
import { tr } from '../i18nUi';

// Calculadora de dosis según la etiqueta del producto. Solo se muestra dentro del panel de
// administrador y el backend rechaza a cualquier otro usuario. No usa IA: aplica la fórmula
// del fabricante y reparte la dosis para no superar su aumento máximo diario.
export default function AdminDosingCalculator({ defaultVolume }) {
  const [products, setProducts] = useState([]);
  const [form, setForm] = useState({
    product: 'aquaforest_kh_buffer',
    volume_liters: defaultVolume ? String(defaultVolume) : '120',
    current_value: '',
    target_value: '',
  });
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    fetchDosingProducts().then(setProducts).catch((e) => setError(e.message));
  }, []);

  const selected = products.find((p) => p.key === form.product);

  const onChange = (field) => (e) => {
    setForm((f) => ({ ...f, [field]: e.target.value }));
    setResult(null);
  };

  const onSubmit = async (e) => {
    e.preventDefault();
    setError(null);
    setResult(null);
    setLoading(true);
    try {
      const res = await calculateDosing({
        product: form.product,
        volume_liters: parseFloat(form.volume_liters),
        current_value: parseFloat(form.current_value),
        target_value: parseFloat(form.target_value),
      });
      setResult(res);
    } catch (err) {
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  const input = 'mt-1 w-full rounded-xl bg-marine-950 border border-marine-700 px-3 py-2 text-white text-sm focus:outline-none focus:border-cyan-400';

  return (
    <section className="glass-panel rounded-3xl border border-cyan-500/30 bg-marine-950/80 p-5 sm:p-6 space-y-4">
      <div className="flex items-center gap-2">
        <Calculator className="w-5 h-5 text-cyan-400" />
        <h3 className="text-lg font-black text-white">{tr("Calculadora de dosis")}</h3>
        <span className="text-[10px] font-bold uppercase tracking-wide text-amber-300 border border-amber-400/40 rounded-full px-2 py-0.5">{tr("Solo admin")}</span>
      </div>
      <p className="text-xs text-slate-400">
        {tr("Según la etiqueta del fabricante, respetando su aumento máximo por día. Mide siempre antes de dosificar.")}
      </p>

      <form onSubmit={onSubmit} className="grid grid-cols-1 sm:grid-cols-4 gap-3">
        <label className="block sm:col-span-4">
          <span className="text-xs font-bold text-slate-300">{tr("Producto")}</span>
          <select value={form.product} onChange={onChange('product')} className={input}>
            {products.map((p) => (
              <option key={p.key} value={p.key}>{p.name} ({p.unit})</option>
            ))}
          </select>
        </label>
        <label className="block">
          <span className="text-xs font-bold text-slate-300">{tr("Volumen (L)")}</span>
          <input type="number" step="any" min="1" required value={form.volume_liters} onChange={onChange('volume_liters')} className={input} />
        </label>
        <label className="block">
          <span className="text-xs font-bold text-slate-300">{tr('Valor actual')} {selected ? `(${selected.unit})` : ''}</span>
          <input type="number" step="any" min="0" required value={form.current_value} onChange={onChange('current_value')} className={input} />
        </label>
        <label className="block">
          <span className="text-xs font-bold text-slate-300">{tr('Meta')} {selected ? `(${selected.unit})` : ''}</span>
          <input type="number" step="any" min="0" required value={form.target_value} onChange={onChange('target_value')} className={input}
            placeholder={selected ? `${selected.recommended[0]}–${selected.recommended[1]}` : ''} />
        </label>
        <div className="flex items-end">
          <button type="submit" disabled={loading || !products.length}
            className="w-full rounded-xl bg-gradient-to-r from-cyan-500 to-emerald-400 text-marine-950 font-black text-sm py-2.5 disabled:opacity-50">
            {loading ? 'Calculando…' : tr("Calcular")}
          </button>
        </div>
      </form>

      {error && <p className="text-xs text-rose-300">{error}</p>}

      {result && (
        <div className="space-y-3">
          {result.days > 0 ? (
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
              <div className="rounded-2xl bg-marine-900 border border-marine-700 p-4">
                <p className="text-[11px] font-bold uppercase text-slate-400">{tr("Polvo seco por día")}</p>
                <p className="text-2xl font-black text-white">{result.dry_grams_per_day} g</p>
                <p className="text-[11px] text-slate-400">Total: {result.dry_grams_total} g</p>
              </div>
              <div className="rounded-2xl bg-marine-900 border border-marine-700 p-4">
                <p className="text-[11px] font-bold uppercase text-slate-400">{tr("O solución por día")}</p>
                <p className="text-2xl font-black text-white">{result.solution_ml_per_day} ml</p>
                <p className="text-[11px] text-slate-400">Solución: {result.solution_recipe}</p>
              </div>
              <div className="rounded-2xl bg-marine-900 border border-marine-700 p-4">
                <p className="text-[11px] font-bold uppercase text-slate-400">{tr("Durante")}</p>
                <p className="text-2xl font-black text-white">{result.days} {result.days === 1 ? tr('día') : tr("días")}</p>
                <p className="text-[11px] text-slate-400">
                  +{result.increase_per_day} {result.unit}/día (máx. {result.max_daily}) · total +{result.total_increase} {result.unit}
                </p>
              </div>
            </div>
          ) : null}

          {result.warnings.map((w, i) => (
            <p key={i} className="flex gap-2 text-xs text-amber-200">
              <AlertTriangle className="w-4 h-4 shrink-0 text-amber-400" /> {w}
            </p>
          ))}
          <p className="text-xs text-slate-400">{result.notes}</p>
        </div>
      )}
    </section>
  );
}
