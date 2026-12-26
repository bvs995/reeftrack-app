import { useEffect, useRef, useState } from 'react';
import i18n from '../i18n';
import { tr } from '../i18nUi';

const SCRIPT_SRC = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
let scriptPromise = null;

// El script de Cloudflare se descarga solo cuando el servidor pide el captcha.
function loadTurnstile() {
  if (window.turnstile) return Promise.resolve(window.turnstile);
  if (!scriptPromise) {
    scriptPromise = new Promise((resolve, reject) => {
      const el = document.createElement('script');
      el.src = SCRIPT_SRC;
      el.async = true;
      el.onload = () => (window.turnstile ? resolve(window.turnstile) : reject(new Error('turnstile')));
      el.onerror = () => { el.remove(); reject(new Error('turnstile')); };
      document.head.appendChild(el);
    }).catch((err) => { scriptPromise = null; throw err; });
  }
  return scriptPromise;
}

// Captcha de Cloudflare Turnstile. Cada token sirve una sola vez: para pedir otro, el componente
// se vuelve a montar cambiando su `key`.
export default function TurnstileWidget({ siteKey, onToken }) {
  const boxRef = useRef(null);
  const onTokenRef = useRef(onToken);
  const [failed, setFailed] = useState(false);
  const [retry, setRetry] = useState(0);
  onTokenRef.current = onToken;

  useEffect(() => {
    let cancelled = false;
    let widgetId = null;
    setFailed(false);
    loadTurnstile()
      .then((turnstile) => {
        if (cancelled || !boxRef.current) return;
        widgetId = turnstile.render(boxRef.current, {
          sitekey: siteKey,
          theme: 'dark',
          size: 'flexible',
          language: (i18n.language || 'es').slice(0, 2),
          callback: (token) => onTokenRef.current(token),
          'expired-callback': () => onTokenRef.current(null),
          'error-callback': () => { onTokenRef.current(null); setFailed(true); return true; },
        });
      })
      .catch(() => { if (!cancelled) setFailed(true); });
    return () => {
      cancelled = true;
      if (widgetId !== null) window.turnstile?.remove(widgetId);
    };
  }, [siteKey, retry]);

  return (
    <div>
      <div ref={boxRef} className="min-h-[65px]" data-testid="captcha" />
      {failed && (
        <div className="mt-2 text-xs text-amber-300 font-semibold flex items-center justify-between gap-2">
          <span>{tr('No se pudo cargar la verificación. Revisa tu conexión.')}</span>
          <button type="button" onClick={() => setRetry((n) => n + 1)} className="text-cyan-400 underline shrink-0">
            {tr('Reintentar')}
          </button>
        </div>
      )}
    </div>
  );
}
