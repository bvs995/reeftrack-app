import React, { useCallback, useEffect, useState } from 'react';
import { BookOpen, Fish, Plus, Trash2, X } from 'lucide-react';
import {
  addInhabitant, createTankEvent, deleteInhabitant, deleteTankEvent,
  fetchInhabitants, fetchTankEvents, removeInhabitant, startCycling,
} from '../api';
import { tr } from '../i18nUi';
import { EVENT_CATEGORIES, EVENT_ICONS, INHABITANT_KINDS } from '../utils/tankEvents';

const fmtDate = (iso) => {
  const d = new Date(iso);
  return d.toLocaleDateString([], { day: 'numeric', month: 'short' }) + ' ' +
    d.toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });
};

// datetime-local espera hora local sin zona
const nowLocalInput = () => {
  const d = new Date();
  d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 16);
};

const inputCls = 'w-full bg-marine-950/70 border border-marine-700 rounded-xl px-3 py-2 text-sm text-white placeholder-slate-500 focus:outline-none focus:border-cyan-500';

function EventForm({ tankId, onSaved, onCancel }) {
  const [category, setCategory] = useState('note');
  const [title, setTitle] = useState('');
  const [notes, setNotes] = useState('');
  const [when, setWhen] = useState(nowLocalInput);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const submit = async (e) => {
    e.preventDefault();
    if (!title.trim()) return;
    setSaving(true); setError('');
    try {
      await createTankEvent(tankId, {
        category, title: title.trim(), notes: notes.trim() || null,
        occurred_at: when ? new Date(when).toISOString() : null,
      });
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-2.5 p-3 rounded-2xl bg-marine-950/50 border border-marine-800">
      <div className="flex flex-wrap gap-1.5">
        {EVENT_CATEGORIES.filter(c => c.id !== 'livestock').map(c => (
          <button key={c.id} type="button" onClick={() => setCategory(c.id)}
            className={`px-2.5 py-1 rounded-full text-xs font-bold border transition ${category === c.id ? 'bg-cyan-400 text-slate-900 border-cyan-400' : 'border-marine-700 text-slate-300 hover:border-cyan-600'}`}>
            {EVENT_ICONS[c.id]} {tr(c.label)}
          </button>
        ))}
      </div>
      <input className={inputCls} maxLength={120} value={title} onChange={e => setTitle(e.target.value)}
        placeholder={tr('¿Qué pasó? (ej. Cambié el filtro, dosis de calcio)')} required />
      <textarea className={inputCls} rows={2} maxLength={1000} value={notes} onChange={e => setNotes(e.target.value)}
        placeholder={tr('Notas (opcional)')} />
      <input type="datetime-local" className={inputCls} value={when} onChange={e => setWhen(e.target.value)} />
      {error && <p className="text-xs text-coral-400">{error}</p>}
      <div className="flex gap-2 justify-end">
        <button type="button" onClick={onCancel} className="px-3 py-2 text-xs font-bold text-slate-400 hover:text-white">{tr('Cancelar')}</button>
        <button type="submit" disabled={saving || !title.trim()}
          className="px-4 py-2 rounded-xl bg-cyan-400 text-slate-900 text-xs font-black disabled:opacity-50">
          {saving ? tr('Guardando…') : tr('Guardar')}
        </button>
      </div>
    </form>
  );
}

function InhabitantForm({ tankId, onSaved, onCancel }) {
  const [kind, setKind] = useState('fish');
  const [name, setName] = useState('');
  const [quantity, setQuantity] = useState(1);
  const [when, setWhen] = useState(nowLocalInput);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');

  const submit = async (e) => {
    e.preventDefault();
    if (!name.trim()) return;
    setSaving(true); setError('');
    try {
      await addInhabitant(tankId, {
        kind, name: name.trim(), quantity: Math.max(1, Number(quantity) || 1),
        added_at: when ? new Date(when).toISOString() : null,
      });
      onSaved();
    } catch (err) {
      setError(err.message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <form onSubmit={submit} className="space-y-2.5 p-3 rounded-2xl bg-marine-950/50 border border-marine-800">
      <div className="flex flex-wrap gap-1.5">
        {INHABITANT_KINDS.map(k => (
          <button key={k.id} type="button" onClick={() => setKind(k.id)}
            className={`px-2.5 py-1 rounded-full text-xs font-bold border transition ${kind === k.id ? 'bg-cyan-400 text-slate-900 border-cyan-400' : 'border-marine-700 text-slate-300 hover:border-cyan-600'}`}>
            {k.icon} {tr(k.label)}
          </button>
        ))}
      </div>
      <div className="flex gap-2">
        <input className={inputCls} maxLength={80} value={name} onChange={e => setName(e.target.value)}
          placeholder={tr('Nombre o especie (ej. Pez payaso)')} required />
        <input type="number" min={1} max={999} className={`${inputCls} w-20 shrink-0`} value={quantity}
          onChange={e => setQuantity(e.target.value)} aria-label={tr('Cantidad')} />
      </div>
      <label className="block text-[11px] text-slate-400 font-semibold">
        {tr('Fecha de ingreso')}
        <input type="datetime-local" className={`${inputCls} mt-1`} value={when} onChange={e => setWhen(e.target.value)} />
      </label>
      {error && <p className="text-xs text-coral-400">{error}</p>}
      <div className="flex gap-2 justify-end">
        <button type="button" onClick={onCancel} className="px-3 py-2 text-xs font-bold text-slate-400 hover:text-white">{tr('Cancelar')}</button>
        <button type="submit" disabled={saving || !name.trim()}
          className="px-4 py-2 rounded-xl bg-cyan-400 text-slate-900 text-xs font-black disabled:opacity-50">
          {saving ? tr('Guardando…') : tr('Agregar')}
        </button>
      </div>
    </form>
  );
}

export default function TankJournal({ tankId, cyclingActive, onCyclingChanged }) {
  const [tab, setTab] = useState('journal');
  const [events, setEvents] = useState([]);
  const [inhabitants, setInhabitants] = useState([]);
  const [showForm, setShowForm] = useState(false);
  const [removing, setRemoving] = useState(null);
  const [error, setError] = useState('');

  const load = useCallback(async () => {
    if (!tankId) return;
    const [ev, inh] = await Promise.allSettled([fetchTankEvents(tankId, 365), fetchInhabitants(tankId)]);
    setEvents(ev.status === 'fulfilled' ? ev.value : []);
    setInhabitants(inh.status === 'fulfilled' ? inh.value : []);
  }, [tankId]);

  useEffect(() => { load(); }, [load]);
  useEffect(() => { setShowForm(false); setRemoving(null); }, [tab, tankId]);

  const run = async (fn) => {
    setError('');
    try { await fn(); await load(); } catch (err) { setError(err.message); }
  };

  const totalLiving = inhabitants.reduce((n, i) => n + (i.quantity || 1), 0);

  return (
    <div className="glass-panel rounded-3xl p-5 border border-marine-800 bg-marine-900/60">
      <div className="flex items-center justify-between gap-3 mb-4">
        <div className="flex bg-marine-950/60 rounded-xl p-1 border border-marine-800">
          <button type="button" onClick={() => setTab('journal')}
            className={`px-3 py-1.5 rounded-lg text-xs font-black flex items-center gap-1.5 transition ${tab === 'journal' ? 'bg-cyan-400 text-slate-900' : 'text-slate-400 hover:text-white'}`}>
            <BookOpen className="w-3.5 h-3.5" /> {tr('Bitácora')}
          </button>
          <button type="button" onClick={() => setTab('livestock')}
            className={`px-3 py-1.5 rounded-lg text-xs font-black flex items-center gap-1.5 transition ${tab === 'livestock' ? 'bg-cyan-400 text-slate-900' : 'text-slate-400 hover:text-white'}`}>
            <Fish className="w-3.5 h-3.5" /> {tr('Habitantes')}{totalLiving ? ` (${totalLiving})` : ''}
          </button>
        </div>
        {!showForm && (
          <button type="button" onClick={() => setShowForm(true)}
            className="px-3 py-1.5 rounded-xl border border-cyan-500/50 text-cyan-300 text-xs font-black flex items-center gap-1 hover:bg-cyan-500/10">
            <Plus className="w-3.5 h-3.5" /> {tab === 'journal' ? tr('Anotar') : tr('Agregar')}
          </button>
        )}
      </div>

      {error && <p className="text-xs text-coral-400 mb-2">{error}</p>}

      {tab === 'journal' && (
        <div className="space-y-3">
          {showForm && <EventForm tankId={tankId} onSaved={() => { setShowForm(false); load(); }} onCancel={() => setShowForm(false)} />}
          {events.length === 0 && !showForm && (
            <p className="text-xs text-slate-400">
              {tr('Anota lo que haces en el acuario (dosis, equipo nuevo, peces nuevos). Aparecerá como una marca en las gráficas de Tendencias para que veas qué provocó cada cambio.')}
            </p>
          )}
          <ul className="space-y-1.5 max-h-72 overflow-y-auto pr-1">
            {events.slice(0, 50).map(ev => (
              <li key={ev.id} className="flex items-start gap-2.5 p-2.5 rounded-xl bg-marine-950/40 border border-marine-800/70 group">
                <span className="text-base leading-5">{EVENT_ICONS[ev.category] || '•'}</span>
                <div className="flex-1 min-w-0">
                  <p className="text-sm text-slate-100 font-semibold break-words">{ev.title}</p>
                  {ev.notes && <p className="text-xs text-slate-400 break-words">{ev.notes}</p>}
                  <p className="text-[11px] text-slate-500">{fmtDate(ev.occurred_at)}</p>
                </div>
                <button type="button" aria-label={tr('Borrar')}
                  onClick={() => { if (window.confirm(tr('¿Borrar esta entrada de la bitácora?'))) run(() => deleteTankEvent(tankId, ev.id)); }}
                  className="p-1 text-slate-500 hover:text-coral-400">
                  <Trash2 className="w-3.5 h-3.5" />
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}

      {tab === 'livestock' && (
        <div className="space-y-3">
          {showForm && <InhabitantForm tankId={tankId} onSaved={() => { setShowForm(false); load(); }} onCancel={() => setShowForm(false)} />}
          {inhabitants.length === 0 && !showForm && (
            <p className="text-xs text-slate-400">{tr('Registra tus peces, corales e invertebrados. Cada alta y baja queda en la bitácora.')}</p>
          )}
          <ul className="space-y-1.5 max-h-72 overflow-y-auto pr-1">
            {inhabitants.map(inh => {
              const kind = INHABITANT_KINDS.find(k => k.id === inh.kind) || INHABITANT_KINDS[4];
              const days = Math.max(0, Math.floor((Date.now() - new Date(inh.added_at).getTime()) / 86400000));
              return (
                <li key={inh.id} className="p-2.5 rounded-xl bg-marine-950/40 border border-marine-800/70">
                  <div className="flex items-center gap-2.5">
                    <span className="text-base">{kind.icon}</span>
                    <div className="flex-1 min-w-0">
                      <p className="text-sm text-slate-100 font-semibold truncate">
                        {inh.quantity > 1 ? `${inh.quantity} × ` : ''}{inh.name}
                      </p>
                      <p className="text-[11px] text-slate-500">
                        {tr(kind.label)} · {days === 0 ? tr('desde hoy') : `${days} ${days === 1 ? tr('día') : tr('días')}`}
                      </p>
                    </div>
                    {removing === inh.id ? (
                      <button type="button" onClick={() => setRemoving(null)} className="p-1 text-slate-400 hover:text-white" aria-label={tr('Cancelar')}>
                        <X className="w-4 h-4" />
                      </button>
                    ) : (
                      <button type="button" onClick={() => setRemoving(inh.id)}
                        className="px-2 py-1 text-[11px] font-bold rounded-lg border border-marine-700 text-slate-300 hover:border-coral-500 hover:text-coral-300">
                        {tr('Dar de baja')}
                      </button>
                    )}
                  </div>
                  {removing === inh.id && (
                    <div className="flex flex-wrap gap-1.5 mt-2 justify-end">
                      <button type="button" onClick={() => run(() => removeInhabitant(tankId, inh.id, 'died'))}
                        className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-coral-500/20 text-coral-300 border border-coral-500/40">{tr('Murió')}</button>
                      <button type="button" onClick={() => run(() => removeInhabitant(tankId, inh.id, 'rehomed'))}
                        className="px-2.5 py-1 text-[11px] font-bold rounded-lg bg-marine-800 text-slate-200 border border-marine-700">{tr('Salió del acuario')}</button>
                      <button type="button" onClick={() => { if (window.confirm(tr('¿Borrar este registro? Úsalo solo si lo agregaste por error.'))) run(() => deleteInhabitant(tankId, inh.id)); }}
                        className="px-2.5 py-1 text-[11px] font-bold rounded-lg text-slate-400 hover:text-coral-300">{tr('Borrar (error)')}</button>
                    </div>
                  )}
                </li>
              );
            })}
          </ul>
          {!cyclingActive && (
            <button type="button"
              onClick={() => run(async () => { await startCycling(tankId); onCyclingChanged?.(); })}
              className="w-full text-left text-xs text-cyan-300 hover:text-cyan-200 font-semibold pt-1">
              {tr('¿Acuario nuevo sin peces todavía? Activa el modo ciclado →')}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
