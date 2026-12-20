import React from 'react';
import { useTranslation } from 'react-i18next';
import { BellRing, X, AlertTriangle, ArrowRight, CheckCircle2, Wrench, Trash2 } from 'lucide-react';
import PushNotificationSettings from './PushNotificationSettings';
import NotificationBadge from './NotificationBadge';
import { tr } from '../i18nUi';

export default function NotificationModal({ isOpen, onClose, alerts = [], tankName, onViewAlert, onDismiss, onDismissAll }) {
  const { t } = useTranslation();

  if (!isOpen) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-end sm:items-center justify-center p-0 sm:p-4 bg-black/80 backdrop-blur-md animate-in fade-in duration-200">
      <div className="relative w-full max-w-lg bg-marine-900 border-t sm:border border-marine-700/80 rounded-t-3xl sm:rounded-3xl shadow-2xl overflow-hidden max-h-[90vh] flex flex-col">
        {/* Header */}
        <div className="flex items-center justify-between p-4 sm:p-5 border-b border-marine-800 bg-marine-950/80 shrink-0">
          <div className="flex items-center gap-3">
            <div className="relative w-10 h-10 rounded-2xl bg-cyan-500/20 text-cyan-400 border border-cyan-500/30 flex items-center justify-center shadow-neon-cyan">
              <BellRing className="w-5 h-5" />
              <NotificationBadge count={alerts.length} className="absolute -top-1.5 -right-1.5" />
            </div>
            <div>
              <h3 className="font-black text-white text-base sm:text-lg">{tr("Notificaciones")}</h3>
              {tankName && <p className="text-xs text-slate-400">{tankName}</p>}
            </div>
          </div>
          <button
            onClick={onClose}
            className="w-10 h-10 rounded-xl bg-marine-800 text-slate-400 hover:text-white flex items-center justify-center transition active:scale-90"
            aria-label={tr("Cerrar")}
          >
            <X className="w-5 h-5" />
          </button>
        </div>

        {/* Contenido con Scroll */}
        <div className="p-4 sm:p-6 overflow-y-auto space-y-5">
          {/* Alertas activas */}
          <section className="space-y-2.5">
            {alerts.length > 1 && onDismissAll && (
              <div className="flex justify-end">
                <button
                  type="button"
                  onClick={onDismissAll}
                  className="min-h-[36px] px-3 text-xs font-bold text-slate-400 hover:text-white inline-flex items-center gap-1.5 rounded-xl border border-marine-700 hover:border-slate-500 active:scale-95"
                >
                  <Trash2 className="w-3.5 h-3.5" /> {tr("Borrar todas")}
                </button>
              </div>
            )}
            {alerts.length === 0 ? (
              <div className="flex items-center gap-3 p-4 rounded-2xl bg-emerald-950/30 border border-emerald-500/30 text-emerald-200">
                <CheckCircle2 className="w-5 h-5 shrink-0 text-emerald-400" />
                <p className="text-sm font-semibold">{tr("Sin notificaciones pendientes.")}</p>
              </div>
            ) : (
              alerts.map((alert, idx) => {
                const isDanger = alert.type === 'danger';
                const Icon = alert.kind === 'maintenance' ? Wrench : AlertTriangle;
                return (
                  <div
                    key={alert.id || idx}
                    className={`rounded-2xl p-3.5 border ${
                      isDanger
                        ? 'bg-rose-950/40 border-rose-500/50 text-rose-100'
                        : 'bg-amber-950/40 border-amber-500/50 text-amber-100'
                    }`}
                  >
                    <div className="flex items-start gap-3">
                      <Icon className={`w-5 h-5 mt-0.5 shrink-0 ${isDanger ? 'text-rose-400' : 'text-amber-400'}`} />
                      <div className="flex-1 min-w-0 space-y-1">
                        <h4 className="font-extrabold text-sm text-white leading-tight">{alert.title}</h4>
                        <p className="text-xs text-slate-300 leading-relaxed">{alert.message}</p>
                        {onViewAlert && (
                          <button
                            type="button"
                            onClick={() => onViewAlert(alert)}
                            className="min-h-[36px] text-xs font-bold text-cyan-400 hover:text-cyan-300 inline-flex items-center gap-1 active:scale-95"
                          >
                            {alert.kind === 'maintenance' ? tr("Ver mantenimiento") : alert.parameter ? t('trends.viewCurve') : tr("Ver en el panel")} <ArrowRight className="w-3.5 h-3.5" />
                          </button>
                        )}
                      </div>
                      {onDismiss && (
                        <button
                          type="button"
                          onClick={() => onDismiss(alert)}
                          className="w-9 h-9 -mr-1 -mt-1 rounded-xl text-slate-400 hover:text-white hover:bg-black/20 flex items-center justify-center shrink-0 active:scale-90"
                          aria-label={tr("Borrar notificación")}
                          title={tr("Borrar notificación")}
                        >
                          <X className="w-4 h-4" />
                        </button>
                      )}
                    </div>
                  </div>
                );
              })
            )}
          </section>

          {/* Configuración de avisos push */}
          <section className="pt-4 border-t border-marine-800">
            <PushNotificationSettings compact={false} />
          </section>
        </div>

        {/* Footer */}
        <div className="p-4 sm:p-5 border-t border-marine-800 bg-marine-950/80 flex items-center justify-end safe-bottom shrink-0">
          <button
            type="button"
            onClick={onClose}
            className="btn-touch-primary w-full sm:w-auto"
          >
            {t('nav.close') || tr("Cerrar")}
          </button>
        </div>
      </div>
    </div>
  );
}
