# 🚀 Guía de Despliegue y Operación en Producción (AquaReef)

**Versión**: 1.0 (Hardening para Play Store y SaaS Multi-usuario)

---

## 1. Requisitos Críticos de Hosting (Sin Pausa por Inactividad)

> [!IMPORTANT]
> **Plan de Hosting Sin Pausa Obligatorio**: AquaReef **no debe** desplegarse en planes gratuitos con suspensión por inactividad (como Render Free Web Service).

### 1.1 Razón Técnica y de Bioseguridad
* **Arranques en frío (Cold Starts)**: Los planes gratuitos pausan los contenedores tras 15 minutos sin tráfico, ocasionando retardos de arranque de más de 50 segundos. Esto provoca errores de timeout en la cola offline de la PWA móvil y degradación del servicio.
* **Cron Jobs y Recordatorios Diarios**: La ejecución programada de `/api/cron/send-reminders` requiere que el backend esté disponible para despachar alertas de mantenimiento y desvíos biológicos críticos a los dispositivos de los usuarios.

### 1.2 Proveedores Recomendados
* **Render**: Plan `Starter` o superior (garantiza `minInstances: 1`, sin auto-sleep).
* **Railway / Fly.io / VPS**: Configurado con un mínimo de 1 réplica siempre activa y 512 MB a 1 GB de RAM.
* **Workers Uvicorn**: Configurar variable `WORKERS=2` para 512 MB de RAM o `WORKERS=4` para 1 GB de RAM.

---

## 2. Base de Datos en Producción (PostgreSQL)

* **Proveedor**: Supabase PostgreSQL o Render Managed PostgreSQL.
* **Conexión Cifrada**: Usar siempre cadena de conexión con SSL obligatorio (`sslmode=require`).
* **Migraciones Automáticas**: El arranque del contenedor ejecuta automáticamente `alembic upgrade head` para sincronizar el esquema sin pérdida de datos.

---

## 3. Backups Automáticos y Recuperación ante Desastres (Disaster Recovery)

AquaReef implementa un protocolo riguroso de respaldos con paridad comprobada al 100%:

### 3.1 Backups Diarios Automatizados
* El workflow `.github/workflows/backup.yml` se ejecuta diariamente a las **03:00 UTC**.
* Ejecuta un volcado completo de la base de datos y realiza un simulacro de restauración en base de datos aislada temporal para certificar paridad de filas (`COUNT(*)` idéntico en todas las tablas críticas).

### 3.2 CLI de Respaldo y Restauración
El módulo `backend/backup.py` provee una interfaz de línea de comandos para operaciones de contingencia:

```bash
# 1. Ejecutar simulacro completo de respaldo, restauración y paridad:
python -m backend.backup --drill

# 2. Generar un respaldo SQL manual:
python -m backend.backup --backup /ruta/segura/respaldo_manual.sql

# 3. Restaurar un respaldo en una base de datos de contingencia:
python -m backend.backup --restore /ruta/segura/respaldo_manual.sql --target postgresql://usuario:pass@host:5432/aquapulse_db
```

---

## 4. Configuración de Variables de Entorno en Producción

Configurar estrictamente las siguientes variables en el panel del proveedor:

| Variable | Valor Requerido | Descripción |
| :--- | :--- | :--- |
| `ENVIRONMENT` | `production` | Desactiva `/docs`, activa CSP estricta, HSTS y validaciones de seguridad |
| `DATABASE_URL` | `postgresql://...` | Cadena de conexión PostgreSQL con SSL |
| `SECRET_KEY` | `openssl rand -hex 32` | Llave criptográfica para firmas JWT y tokens |
| `GEMINI_API_KEY` | `AIzaSy...` | Clave de Google Gemini vinculada a cuenta de facturación |
| `GEMINI_TIER` | `pay-as-you-go` | **Obligatorio**: Nivel de pago para impedir uso de datos de usuarios en entrenamiento de modelos |
| `GEMINI_MODEL` | `gemini-3.8-flash` | Modelo multimodal de alta velocidad y precisión |
| `ALLOWED_ORIGINS` | `https://tu-dominio.com` | Lista blanca estricta de dominios permitidos para CORS (nunca `*`) |
| `TRUSTED_PROXY_HOPS` | `1` | Proxies que no se pueden saltar delante de la app (en Render: su balanceador). Ver §5 |
| `PROXY_SHARED_SECRET` | `openssl rand -hex 32` | Mismo valor que `ORIGIN_SECRET` en Vercel; identifica el salto de Vercel. Ver §5 |
| `FORWARDED_ALLOW_IPS` | **no definir** | uvicorn también la lee; con `*` o la red del balanceador reescribe la IP con la primera entrada de `X-Forwarded-For` (falsificable). Ver §5 |
| `TURNSTILE_SITE_KEY` / `TURNSTILE_SECRET_KEY` | Panel de Cloudflare → Turnstile | Captcha tras 5 contraseñas incorrectas. Sin las dos, la cuenta se bloquea 15 min a los 5 fallos en vez de pedir captcha |
| `CRON_SECRET` | `openssl rand -hex 24` | Token secreto para invocar `/api/cron/send-reminders` |
| `VAPID_PUBLIC_KEY` | Clave pública VAPID | Clave pública para notificaciones Web Push |
| `VAPID_PRIVATE_KEY` | Clave privada VAPID | Clave privada del servidor para firma Web Push |
| `VAPID_CLAIMS_SUB` | `mailto:soporte@tu-dominio.com` | Correo de contacto del operador VAPID |
| `SMTP_HOST` / `SMTP_USER` | Proveedor transaccional | Resend, SendGrid o SMTP para enlaces de recuperación y verificación |

## 5. IP real del cliente detrás de Vercel y Render (rate limits y cuotas)

Los límites de login (`AUTH_RATE_LIMIT_IP_MAX`) y el burst por IP de las cuotas de IA usan
`get_client_ip` (`backend/rate_limits.py`). En producción la petición pasa por dos proxies:

```
navegador ──► Vercel (/api/* → reeftrack-api.onrender.com) ──► balanceador de Render ──► uvicorn
```

### 5.1 Qué cabeceras llegan

- **Render** recibe todo su tráfico público a través de **Cloudflare**, que escribe
  `CF-Connecting-IP` con la IP que se conectó. No se puede falsificar: si la petición ya trae esa
  cabecera, Cloudflare la rechaza con un 403 (comprobado el 25/12/2026).
- Render añade además una IP interna (`10.x`) al final de `X-Forwarded-For`, y no limpia lo que
  mande el cliente. Por eso contar un solo salto daba una IP interna compartida por todos.
- **Vercel** manda en `x-forwarded-for` la IP pública del visitante y sobrescribe lo que este envíe.

| Camino | `CF-Connecting-IP` | `X-Forwarded-For` |
| :--- | :--- | :--- |
| Vercel → Render | IP de salida de Vercel | `<visitante>, <salida de Vercel>, <10.x>` |
| Directo a Render | IP real del cliente | `<lo que invente el cliente>, <IP real>, <10.x>` |

### 5.2 Estrategia

1. **En Render se usa `CF-Connecting-IP`** (Render define `RENDER=true`; no hay que configurar nada).
2. **Secreto compartido para el salto de Vercel.** Solo con la regla 1, todos los que entran por la
   web compartirían las pocas IP de salida de Vercel. Vercel añade `X-Proxy-Secret` (operación `set`,
   que pisa lo que mande el visitante). Si coincide con `PROXY_SHARED_SECRET`, la app toma la entrada
   de `X-Forwarded-For` que está justo a la izquierda de la IP de Vercel: la del visitante.
3. Si algo falla, se equivoca hacia el lado estricto: sin secreto válido agrupa por la IP de Vercel;
   nunca acepta una IP inventada por el cliente.
4. En IPv6 los intentos se cuentan por red `/64`, porque cada conexión recibe una entera.

### 5.3 Variables

| Dónde | Variable | Valor |
| :--- | :--- | :--- |
| Vercel (Production) | `ORIGIN_SECRET` | `openssl rand -hex 32`, marcada como *Sensitive* |
| Render | `PROXY_SHARED_SECRET` | El mismo valor |
| Render | `FORWARDED_ALLOW_IPS` | Eliminarla si existe: con `*`, uvicorn toma la primera IP, que es falsificable |

Tras crear `ORIGIN_SECRET` hay que volver a desplegar en Vercel. Para rotarlo: poner
`PROXY_SHARED_SECRET=viejo,nuevo` en Render, cambiar `ORIGIN_SECRET` en Vercel y redesplegar, y luego
dejar solo `nuevo`.

### 5.4 Regla en Vercel

Está en `routes` de `vercel.json`, porque `rewrites` no permite añadir cabeceras a la petición. Si
falta `ORIGIN_SECRET`, llega un valor que no coincide y la app agrupa por la IP de Vercel.

### 5.5 Comprobación tras desplegar

Desde dos redes distintas, fallar el login 5 veces desde una: la otra debe poder seguir
intentando. Y llamando directo a `https://reeftrack-api.onrender.com/api/auth/login` con
`X-Forwarded-For: 1.2.3.4` cambiante en cada intento, el sexto debe devolver 429.
