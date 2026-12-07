import React from 'react';

/** Globo rojo con la cantidad de notificaciones; no se muestra si es 0. */
export default function NotificationBadge({ count, className = '' }) {
  if (!count || count <= 0) return null;
  const label = count > 9 ? '9+' : String(count);
  return (
    <span
      className={`min-w-[18px] h-[18px] px-1 rounded-full bg-rose-500 text-white text-[10px] font-black leading-[18px] text-center shadow-[0_0_8px_rgba(244,63,94,0.7)] ${className}`}
      aria-hidden="true"
    >
      {label}
    </span>
  );
}
