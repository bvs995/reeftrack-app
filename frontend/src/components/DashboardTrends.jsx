import React, { useState, useEffect, useMemo, useRef } from 'react';
import { useTranslation } from 'react-i18next';
import {
  Chart as ChartJS,
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  Filler
} from 'chart.js';
import { Line } from 'react-chartjs-2';
import annotationPlugin from 'chartjs-plugin-annotation';
import {
  TrendingDown,
  TrendingUp,
  AlertTriangle,
  Droplets,
  Calendar,
  Sparkles,
  ShieldCheck,
  ShieldAlert,
  Activity,
  ArrowRight,
  RefreshCw,
  Info,
  Camera
} from 'lucide-react';
import { fetchPredictions, fetchMeasurements, fetchPredictiveAnalysis, fetchTankPredictiveAnalysis, fetchMarineProfiles, fetchSensorReadings, fetchTankEvents, fetchWaterChanges } from '../api';
import { getProfileConfig, getMarineProfile, AQUARIUM_TYPES } from '../utils/marineProfiles';
import ReefAnalysisCard from './ReefAnalysisCard';
import { tr } from '../i18nUi';
import { EVENT_ICONS } from '../utils/tankEvents';

// Registrar plugins requeridos de Chart.js incluyendo annotationPlugin oficial
ChartJS.register(
  CategoryScale,
  LinearScale,
  PointElement,
  LineElement,
  Title,
  Tooltip,
  Legend,
  Filler,
  annotationPlugin
);

// Parámetros que también mide el sensor AquaReef (id del parámetro → campo de la lectura).
const SENSOR_FIELD = { ph: 'ph', temperatura: 'temperature' };
const HOUR_MS = 3_600_000;
const DAY_MS = 24 * HOUR_MS;
const SENSOR_GAP_MS = 15 * 60_000; // más de 15 min sin lecturas corta la línea del sensor
const SENSOR_COLOR = '#a78bfa';
const EVENT_COLOR = '#f472b6';

// Periodos de la gráfica. Con el periodo se elige también cada cuánto se promedian las lecturas
// del sensor: en 24 h se ve cada lectura (5 min); en periodos largos, promedios de 30 min o 2 h
// para que la línea sea legible y no una mancha.
const PERIODS = [
  { key: '24h', label: '24 h', ms: DAY_MS, bucket: 0 },
  { key: '7d', label: '7 días', ms: 7 * DAY_MS, bucket: 30 * 60_000 },
  { key: '30d', label: '30 días', ms: 30 * DAY_MS, bucket: 2 * HOUR_MS },
  { key: 'all', label: 'Todo', ms: null, bucket: 2 * HOUR_MS },
];
const PERIOD_STORAGE_KEY = 'aquareef_trends_period';

// Mediana por bloque de tiempo (bucket ms). Sin bucket, mediana móvil de 3 para quitar picos sueltos.
function smoothSensor(points, bucket) {
  if (points.length < 3) return points;
  const median = arr => { const a = [...arr].sort((x, y) => x - y); const m = a.length >> 1; return a.length % 2 ? a[m] : (a[m - 1] + a[m]) / 2; };
  if (!bucket) {
    return points.map((p, i) => {
      const prev = points[i - 1], next = points[i + 1];
      if (!prev || !next || next.x - prev.x > 3 * SENSOR_GAP_MS) return p;
      return { x: p.x, y: median([prev.y, p.y, next.y]) };
    });
  }
  const groups = new Map();
  for (const p of points) {
    const k = Math.floor(p.x / bucket);
    if (!groups.has(k)) groups.set(k, []);
    groups.get(k).push(p);
  }
  return [...groups.entries()]
    .sort((a, b) => a[0] - b[0])
    .map(([k, ps]) => ({ x: k * bucket + bucket / 2, y: Number(median(ps.map(q => q.y)).toFixed(3)) }));
}

// Marcas del eje de tiempo en horas o días redondos (hora local), como mucho ~8.
function timeAxisTicks(min, max) {
  const steps = [HOUR_MS, 3 * HOUR_MS, 6 * HOUR_MS, 12 * HOUR_MS, DAY_MS, 2 * DAY_MS, 7 * DAY_MS, 14 * DAY_MS, 30 * DAY_MS];
  const step = steps.find(st => (max - min) / st <= 8) || steps[steps.length - 1];
  const offset = new Date(min).getTimezoneOffset() * 60_000;
  const ticks = [];
  for (let v = Math.ceil((min - offset) / step) * step + offset; v <= max; v += step) ticks.push({ value: v });
  return { ticks, step };
}

const fmtDay = ms => { const d = new Date(ms); return `${d.getDate()}/${d.getMonth() + 1}`; };
const fmtTime = ms => new Date(ms).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit' });

export default function DashboardTrends({
  predictions: propPredictions = null,
  measurements: propMeasurements = null,
  onOpenQuickLog = null,
  onOpenWaterChange = null,
  initialParam = 'fosfatos',
  activeTank = null,
  acuarioActual: propAcuarioActual = null
}) {
  const { t, i18n } = useTranslation();
  const [predictions, setPredictions] = useState(propPredictions);
  const [measurements, setMeasurements] = useState(propMeasurements || []);
  const [loading, setLoading] = useState(!propPredictions);
  const [mostrarDiagnosticoIA, setMostrarDiagnosticoIA] = useState(false);
  const [aiLoading, setAiLoading] = useState(false);
  const [aiAnalysis, setAiAnalysis] = useState(null);
  const [userSelectedEcosystem, setUserSelectedEcosystem] = useState(null);
  const [showTraceElements, setShowTraceElements] = useState(false);

  // 6 Opciones Canónicas de Perfiles para la Barra de Tendencias
  const TRENDS_PROFILES = [
    { id: 'sps_reef', label: tr("🪸 Arrecife SPS"), key: 'sps_reef' },
    { id: 'lps_reef', label: tr("🪸 Arrecife LPS"), key: 'lps_reef' },
    { id: 'mixed_reef', label: tr("🌊 Mixto"), key: 'mixed_reef' },
    { id: 'fish_only', label: tr("🐠 Peces Marinos"), key: 'fish_only' },
    { id: 'planted', label: tr("🌿 Plantado"), key: 'planted' },
    { id: 'freshwater', label: tr("🐟 Dulce Peces"), key: 'freshwater' }
  ];

  const [availableProfiles, setAvailableProfiles] = useState(TRENDS_PROFILES);
  // Rangos oficiales del servidor por perfil (ideal y aceptable). La copia local queda como respaldo sin red.
  const [serverProfiles, setServerProfiles] = useState({});

  // Sincronización con catálogo oficial desde GET /api/marine-profiles (Fase 5)
  useEffect(() => {
    let isMounted = true;
    fetchMarineProfiles()
      .then(res => {
        if (isMounted && res?.profiles && Array.isArray(res.profiles)) {
          const profileIconMap = {
            sps_reef: '🪸',
            lps_reef: '🪸',
            soft_reef: '🪸',
            mixed_reef: '🌊',
            fish_only: '🐠',
            planted: '🌿',
            freshwater: '🐟'
          };
          const mapped = res.profiles.map(p => ({
            id: p.id,
            label: `${profileIconMap[p.id] || '🐟'} ${p.short_name || p.name || p.id}`,
            key: p.id
          }));
          if (mapped.length > 0) {
            setAvailableProfiles(mapped);
          }
          setServerProfiles(Object.fromEntries(res.profiles.map(p => [p.id, p])));
        }
      })
      .catch(err => {
        // En caso de modo offline o error de red, mantiene TRENDS_PROFILES canónico
        console.warn('Perfiles marinos cargados desde fallback local:', err);
      });
    return () => { isMounted = false; };
  }, []);

  // Normalización del ecosistema del acuario según perfil unificado
  const rawTank = propAcuarioActual || activeTank || {};
  const effectiveTank = userSelectedEcosystem
    ? {
        ...rawTank,
        tank_type: userSelectedEcosystem,
        reef_profile: ['fish_only', 'mixed_reef', 'lps_reef', 'sps_reef'].includes(userSelectedEcosystem)
          ? userSelectedEcosystem
          : null
      }
    : rawTank;
  const profileConfig = getProfileConfig(effectiveTank);
  const esAguaSalada = profileConfig.isMarine;
  const activeMarineProfile = profileConfig;
  const visibleFields = profileConfig.visibleFields || {};

  const currentTipo = profileConfig.id;
  const acuarioActual = {
    ...rawTank,
    tipo: currentTipo,
    tipoAgua: esAguaSalada ? 'salada' : 'dulce'
  };

  const aquariumAnalysisData = useMemo(() => {
    const alk = predictions?.alkalinity;
    const cal = predictions?.calcium;
    const wc = predictions?.water_change;
    const pRanges = profileConfig.ranges || {};

    return {
      id: effectiveTank.id,
      nombre_acuario: effectiveTank.name || 'Mi Acuario Principal',
      volumen_litros: Number(effectiveTank.volume_liters) || 280,
      tipo: profileConfig.id,
      tank_type: profileConfig.id,
      reef_profile: profileConfig.isMarine ? profileConfig.id : null,
      dosing_method: effectiveTank.dosing_method || (profileConfig.isMarine ? 'water_changes' : null),
      lighting_par: effectiveTank.lighting_par,
      flow_profile: effectiveTank.flow_profile,
      ph: null,
      kh: alk?.latest_value ?? null,
      calcio: profileConfig.id === 'fish_only' || !profileConfig.isMarine ? null : (cal?.latest_value ?? null),
      magnesio: profileConfig.id === 'fish_only' || !profileConfig.isMarine ? null : null,
      nitrato: wc?.current_nitrate_ppm ?? null,
      fosfato: null,
      temperatura: null,
      salinidad: profileConfig.isMarine ? null : null,
      ammonia: null,
      nitrite: null,
      tendencia_reciente: `Biotipo activo: ${profileConfig.name}. Consumo KH: ${alk?.daily_consumption_rate ? alk.daily_consumption_rate.toFixed(2) + ' dKH/d' : tr("Estable")}. Acumulación NO3: ${wc?.daily_accumulation_rate ? wc.daily_accumulation_rate.toFixed(2) + ' ppm/d' : tr("Estable")}.`
    };
  }, [effectiveTank, predictions, profileConfig]);

  // Listas maestras de parámetros especializadas por perfil
  const parametrosFishOnly = [
    { id: 'salinidad', key: 'salinity', nombre: tr("Salinidad"), unidad: '(SG / ppt)' },
    { id: 'temperatura', key: 'temperature', nombre: tr("Temperatura"), unidad: '(°C)' },
    { id: 'ph', key: 'ph', nombre: 'pH', unidad: '' },
    { id: 'nitratos', key: 'nitrate', nombre: tr("Nitratos"), unidad: '(NO3 ppm)' },
    { id: 'fosfatos', key: 'phosphate', nombre: tr("Fosfatos"), unidad: '(PO4 ppm)' },
    { id: 'amoniaco', key: 'ammonia', nombre: tr("Amoníaco"), unidad: '(NH3)' },
    { id: 'nitritos', key: 'nitrite', nombre: tr("Nitritos"), unidad: '(NO2)' },
    { id: 'alcalinidad', key: 'kh', nombre: tr("Alcalinidad"), unidad: tr("(dKH - opcional)") }
  ];

  const parametrosReefBasicos = [
    { id: 'salinidad', key: 'salinity', nombre: tr("Salinidad"), unidad: '(SG / ppt)' },
    { id: 'temperatura', key: 'temperature', nombre: tr("Temperatura"), unidad: '(°C)' },
    { id: 'ph', key: 'ph', nombre: 'pH', unidad: '' },
    { id: 'alcalinidad', key: 'kh', nombre: tr("Alcalinidad"), unidad: '(dKH)' },
    { id: 'calcio', key: 'calcium', nombre: tr("Calcio"), unidad: '(Ca ppm)' },
    { id: 'magnesio', key: 'magnesium', nombre: tr("Magnesio"), unidad: '(Mg ppm)' },
    { id: 'nitratos', key: 'nitrate', nombre: tr("Nitratos"), unidad: '(NO3 ppm)' },
    { id: 'fosfatos', key: 'phosphate', nombre: tr("Fosfatos"), unidad: '(PO4 ppm)' },
    { id: 'amoniaco', key: 'ammonia', nombre: tr("Amoníaco"), unidad: '(NH3)' },
    { id: 'nitritos', key: 'nitrite', nombre: tr("Nitritos"), unidad: '(NO2)' }
  ];

  const parametrosTraza = [
    { id: 'potasio', key: 'potassium', nombre: tr("Potasio"), unidad: '(K ppm)' },
    { id: 'estroncio', key: 'strontium', nombre: tr("Estroncio"), unidad: '(Sr ppm)' },
    { id: 'yodo', key: 'iodine', nombre: tr("Yodo"), unidad: '(I ppm)' },
    { id: 'hierro', key: 'iron', nombre: tr("Hierro"), unidad: '(Fe ppm)' }
  ];

  const parametrosDulcePeces = [
    { id: 'ph', key: 'ph', nombre: 'pH', unidad: '' },
    { id: 'temperatura', key: 'temperature', nombre: tr("Temperatura"), unidad: '(°C)' },
    { id: 'amoniaco', key: 'ammonia', nombre: tr("Amoníaco"), unidad: '(NH3)' },
    { id: 'nitritos', key: 'nitrite', nombre: tr("Nitritos"), unidad: '(NO2)' },
    { id: 'nitratos', key: 'nitrate', nombre: tr("Nitratos"), unidad: '(NO3 ppm)' },
    { id: 'gh', key: 'gh_dgh', nombre: tr("Dureza General"), unidad: '(GH)' }
  ];

  const parametrosPlantado = [
    { id: 'ph', key: 'ph', nombre: 'pH', unidad: '' },
    { id: 'temperatura', key: 'temperature', nombre: tr("Temperatura"), unidad: '(°C)' },
    { id: 'alcalinidad', key: 'kh', nombre: tr("Alcalinidad"), unidad: '(dKH)' },
    { id: 'nitratos', key: 'nitrate', nombre: tr("Nitrógeno"), unidad: '(NO3 ppm)' },
    { id: 'fosfatos', key: 'phosphate', nombre: tr("Fósforo"), unidad: '(PO4 ppm)' },
    { id: 'gh', key: 'gh_dgh', nombre: tr("Dureza (GH)"), unidad: '(dGH)' },
    { id: 'potasio', key: 'potassium', nombre: tr("Potasio"), unidad: '(K ppm)' },
    { id: 'hierro', key: 'iron', nombre: tr("Hierro"), unidad: '(Fe ppm)' },
    { id: 'co2', key: 'co2', nombre: tr("CO2 disuelto"), unidad: '(ppm)' }
  ];

  // Lógica de ruteo estricta según el perfil activo
  let parametrosAMostrar = [];
  if (profileConfig.id === 'fish_only') {
    parametrosAMostrar = parametrosFishOnly;
  } else if (profileConfig.id === 'planted') {
    parametrosAMostrar = parametrosPlantado;
  } else if (profileConfig.id === 'freshwater') {
    parametrosAMostrar = parametrosDulcePeces;
  } else {
    // mixed_reef, lps_reef, sps_reef
    parametrosAMostrar = showTraceElements
      ? [...parametrosReefBasicos, ...parametrosTraza]
      : parametrosReefBasicos;
  }

  const [activeParam, setActiveParam] = useState(() => {
    if (profileConfig.id === 'planted') return 'potasio';
    if (profileConfig.id === 'fish_only') return 'salinidad';
    if (esAguaSalada) return 'alcalinidad';
    return 'ph';
  });

  const parametroActivo = activeParam;
  const setParametroActivo = (id) => {
    triggerHaptic(15);
    setActiveParam(id);
  };

  const handleSelectEcosystem = (newEcosystemId) => {
    triggerHaptic(20);
    setUserSelectedEcosystem(newEcosystemId);
    setAiAnalysis(null);

    // Ajustar parámetro activo inteligentemente según el nuevo perfil
    if (newEcosystemId === 'fish_only') {
      if (['calcio', 'magnesio', 'potasio', 'estroncio', 'yodo', 'hierro', 'gh', 'co2'].includes(activeParam)) {
        setActiveParam('salinidad');
      }
    } else if (newEcosystemId === 'planted') {
      if (['salinidad', 'calcio', 'magnesio', 'estroncio', 'yodo'].includes(activeParam)) {
        setActiveParam('potasio');
      }
    } else if (newEcosystemId === 'freshwater') {
      if (['salinidad', 'alcalinidad', 'calcio', 'magnesio', 'fosfatos', 'potasio', 'estroncio', 'yodo', 'hierro', 'co2'].includes(activeParam)) {
        setActiveParam('ph');
      }
    } else {
      // mixed_reef, lps_reef, sps_reef
      if (['gh', 'co2'].includes(activeParam)) {
        setActiveParam('alcalinidad');
      }
    }
  };

  // Asegurar que el parámetro seleccionado sea coherente con parametrosAMostrar
  useEffect(() => {
    const isCurrentValid = parametrosAMostrar.some(p => p.id === activeParam);
    if (!isCurrentValid && parametrosAMostrar.length > 0) {
      setActiveParam(parametrosAMostrar[0].id);
    }
  }, [profileConfig.id, parametrosAMostrar, activeParam]);

  const triggerHaptic = (ms = 15) => {
    if (typeof navigator !== 'undefined' && navigator.vibrate) {
      navigator.vibrate(ms);
    }
  };

  const handleAnalizarConIA = async () => {
    triggerHaptic(25);
    setMostrarDiagnosticoIA(true);

    if (aiLoading) return;
    setAiLoading(true);
    try {
      const alk = predictions?.alkalinity;
      const cal = predictions?.calcium;
      const wc = predictions?.water_change;
      const pRanges = profileConfig.ranges || {};

      const payload = {
        nombre_acuario: effectiveTank.name || 'Mi Acuario Principal',
        volumen_litros: Number(effectiveTank.volume_liters) || 280,
        tipo: profileConfig.id,
        tank_type: profileConfig.id,
        reef_profile: profileConfig.isMarine ? profileConfig.id : null,
        dosing_method: effectiveTank.dosing_method || (profileConfig.isMarine ? 'water_changes' : null),
        lighting_par: effectiveTank.lighting_par,
        flow_profile: effectiveTank.flow_profile,
        ph: null,
        kh: alk?.latest_value ?? null,
        calcio: profileConfig.id === 'fish_only' || !profileConfig.isMarine ? null : (cal?.latest_value ?? null),
        magnesio: profileConfig.id === 'fish_only' || !profileConfig.isMarine ? null : null,
        nitrato: wc?.current_nitrate_ppm ?? null,
        fosfato: null,
        temperatura: null,
        salinity: profileConfig.isMarine ? null : null,
        ammonia: null,
        nitrite: null,
        tendencia_reciente: `Biotipo activo: ${profileConfig.name}. Consumo KH: ${alk?.daily_consumption_rate ? alk.daily_consumption_rate.toFixed(2) + ' dKH/d' : tr("Estable")}. Acumulación NO3: ${wc?.daily_accumulation_rate ? wc.daily_accumulation_rate.toFixed(2) + ' ppm/d' : tr("Estable")}.`
      };
      // El servidor usa los últimos valores reales del acuario; el payload local queda solo
      // como respaldo si no hay acuario guardado.
      const res = effectiveTank?.id
        ? await fetchTankPredictiveAnalysis(effectiveTank.id)
        : await fetchPredictiveAnalysis(payload);
      if (res?.data) {
        setAiAnalysis(res.data);
      }
    } catch (err) {
      console.error('Error al consultar diagnóstico IA:', err);
    } finally {
      setAiLoading(false);
    }
  };

  useEffect(() => {
    if (!propPredictions || !propMeasurements) {
      loadData();
    } else {
      setPredictions(propPredictions);
      setMeasurements(propMeasurements);
      setLoading(false);
    }
  }, [propPredictions, propMeasurements, activeTank?.id, propAcuarioActual?.id]); // al cambiar de acuario se recargan sus datos

  const loadData = async () => {
    setLoading(true);
    try {
      // Las más recientes primero (con 'asc' y límite llegaban las 50 más viejas); la gráfica las ordena.
      const tankId = activeTank?.id ?? propAcuarioActual?.id ?? null;
      const [preds, meas] = await Promise.all([
        fetchPredictions(tankId),
        fetchMeasurements(200, 'desc', tankId)
      ]);
      setPredictions(preds);
      setMeasurements(meas);
    } catch (err) {
      console.error('Error al cargar datos de tendencias:', err);
    } finally {
      setLoading(false);
    }
  };

  // Parámetros disponibles y sus configuraciones maestras para ambos ecosistemas
  const PARAM_CONFIG = {
    // ---- Parámetros Agua Salada / Arrecife ----
    alcalinidad: {
      key: 'alkalinity_dkh',
      code: 'kh',
      name: tr("Alcalinidad (dKH)"),
      shortName: tr("Alcalinidad"),
      unit: 'dKH',
      safeMin: 7.5,
      safeMax: 9.0,
      step: 0.1,
      color: '#00f2fe',
      predictionData: predictions?.alkalinity
    },
    calcio: {
      key: 'calcium_ppm',
      code: 'calcium',
      name: tr("Calcio (Ca)"),
      shortName: tr("Calcio"),
      unit: 'ppm',
      safeMin: 400.0,
      safeMax: 450.0,
      step: 1.0,
      color: '#10b981',
      predictionData: predictions?.calcium
    },
    magnesio: {
      key: 'magnesium_ppm',
      code: 'magnesium',
      name: tr("Magnesio (Mg)"),
      shortName: tr("Magnesio"),
      unit: 'ppm',
      safeMin: 1280.0,
      safeMax: 1420.0,
      step: 5.0,
      color: '#38bdf8',
      predictionData: null
    },
    salinidad: {
      key: 'salinity_ppt',
      code: 'salinity',
      name: tr("Salinidad (SG / ppt)"),
      shortName: tr("Salinidad"),
      unit: 'SG / ppt',
      safeMin: 1.024,
      safeMax: 1.026,
      step: 0.001,
      color: '#0ea5e9',
      predictionData: null
    },
    fosfatos: {
      key: 'phosphate_ppm',
      code: 'phosphate',
      name: tr("Fosfatos (PO4)"),
      shortName: tr("Fosfatos"),
      unit: 'ppm',
      safeMin: 0.02,
      safeMax: 0.08,
      min: 0, // Bloqueo estricto inferior
      suggestedMax: 0.25, // Da un poco de aire por encima del 0.20 actual
      step: 0.01,
      color: '#c084fc',
      predictionData: null
    },
    nitratos: {
      key: 'nitrate_ppm',
      code: 'nitrate',
      name: tr("Nitratos (NO3)"),
      shortName: tr("Nitratos"),
      unit: 'ppm',
      safeMin: 2.0,
      safeMax: 20.0,
      step: 0.1,
      color: '#f59e0b',
      predictionData: predictions?.water_change
    },
    ph: {
      key: 'ph',
      code: 'ph',
      name: 'pH',
      shortName: 'pH',
      unit: '',
      safeMin: 8.0,
      safeMax: 8.3,
      min: 5.5,
      suggestedMax: 8.8,
      step: 0.01,
      color: '#06b6d4',
      predictionData: null
    },
    amoniaco: {
      key: 'ammonia_ppm',
      code: 'ammonia',
      name: tr("Amoníaco (NH3)"),
      shortName: tr("Amoníaco"),
      unit: 'ppm',
      safeMin: 0.0,
      safeMax: 0.02,
      min: 0,
      suggestedMax: 0.25,
      step: 0.01,
      color: '#ef4444',
      predictionData: null
    },
    nitritos: {
      key: 'nitrite_ppm',
      code: 'nitrite',
      name: tr("Nitritos (NO2)"),
      shortName: tr("Nitritos"),
      unit: 'ppm',
      safeMin: 0.0,
      safeMax: 0.05,
      min: 0,
      suggestedMax: 0.20,
      step: 0.01,
      color: '#f97316',
      predictionData: null
    },
    temperatura: {
      key: 'temperatura',
      code: 'temperature',
      name: tr("Temperatura (°C)"),
      shortName: tr("Temperatura"),
      unit: '°C',
      safeMin: 24.0,
      safeMax: 26.0,
      min: 18.0,
      suggestedMax: 32.0,
      step: 0.1,
      color: '#ec4899',
      predictionData: null
    },

    // ---- Elementos Traza (Arrecife & Plantado) ----
    potasio: {
      key: 'potassium_ppm',
      code: 'k',
      name: tr("Potasio (K ppm)"),
      shortName: tr("Potasio"),
      unit: 'ppm',
      safeMin: 380.0,
      safeMax: 420.0,
      min: 0,
      suggestedMax: 450.0,
      step: 1.0,
      color: '#10b981',
      predictionData: null
    },
    estroncio: {
      key: 'strontium_ppm',
      code: 'sr',
      name: tr("Estroncio (Sr ppm)"),
      shortName: tr("Estroncio"),
      unit: 'ppm',
      safeMin: 8.0,
      safeMax: 10.0,
      min: 0,
      suggestedMax: 15.0,
      step: 0.1,
      color: '#a855f7',
      predictionData: null
    },
    yodo: {
      key: 'iodine_ppm',
      code: 'i',
      name: tr("Yodo (I ppm)"),
      shortName: tr("Yodo"),
      unit: 'ppm',
      safeMin: 0.03,
      safeMax: 0.06,
      min: 0,
      suggestedMax: 0.10,
      step: 0.01,
      color: '#eab308',
      predictionData: null
    },
    hierro: {
      key: 'iron_ppm',
      code: 'fe',
      name: tr("Hierro (Fe ppm)"),
      shortName: tr("Hierro"),
      unit: 'ppm',
      safeMin: 0.001,
      safeMax: 0.005,
      min: 0,
      suggestedMax: 0.02,
      step: 0.001,
      color: '#f43f5e',
      predictionData: null
    },

    // ---- Parámetros Agua Dulce / Plantado ----
    gh: {
      key: 'gh_dgh',
      code: 'gh_dgh',
      name: tr("Dureza General (GH)"),
      shortName: tr("Dureza General"),
      unit: 'dGH',
      safeMin: 4.0,
      safeMax: 10.0,
      min: 0,
      suggestedMax: 15.0,
      step: 0.5,
      color: '#8b5cf6',
      predictionData: null
    },
    kh: {
      key: 'kh',
      code: 'kh',
      name: tr("Dureza (KH)"),
      shortName: 'KH',
      unit: 'dKH',
      safeMin: 3.0,
      safeMax: 8.0,
      min: 0,
      suggestedMax: 12.0,
      step: 0.5,
      color: '#00f2fe',
      predictionData: null
    },
    co2: {
      key: 'co2_ppm',
      code: 'co2',
      name: tr("CO2 disuelto (ppm)"),
      shortName: 'CO2',
      unit: 'ppm',
      safeMin: 15.0,
      safeMax: 35.0,
      min: 0,
      suggestedMax: 50.0,
      step: 1.0,
      color: '#38bdf8',
      predictionData: null
    }
  };

  // Sinónimos para mantener compatibilidad con claves en inglés y abreviaturas
  PARAM_CONFIG.dkh = PARAM_CONFIG.alcalinidad;
  PARAM_CONFIG.calcium = PARAM_CONFIG.calcio;
  PARAM_CONFIG.ca = PARAM_CONFIG.calcio;
  PARAM_CONFIG.magnesium = PARAM_CONFIG.magnesio;
  PARAM_CONFIG.mg = PARAM_CONFIG.magnesio;
  PARAM_CONFIG.salinity = PARAM_CONFIG.salinidad;
  PARAM_CONFIG.phosphate = PARAM_CONFIG.fosfatos;
  PARAM_CONFIG.po4 = PARAM_CONFIG.fosfatos;
  PARAM_CONFIG.nitrate = PARAM_CONFIG.nitratos;
  PARAM_CONFIG.no3 = PARAM_CONFIG.nitratos;
  PARAM_CONFIG.temperature = PARAM_CONFIG.temperatura;
  PARAM_CONFIG.temp = PARAM_CONFIG.temperatura;
  PARAM_CONFIG.ammonia = PARAM_CONFIG.amoniaco;
  PARAM_CONFIG.nh3 = PARAM_CONFIG.amoniaco;
  PARAM_CONFIG.nitrite = PARAM_CONFIG.nitritos;
  PARAM_CONFIG.no2 = PARAM_CONFIG.nitritos;
  PARAM_CONFIG.k = PARAM_CONFIG.potasio;
  PARAM_CONFIG.potassium = PARAM_CONFIG.potasio;
  PARAM_CONFIG.sr = PARAM_CONFIG.estroncio;
  PARAM_CONFIG.strontium = PARAM_CONFIG.estroncio;
  PARAM_CONFIG.i = PARAM_CONFIG.yodo;
  PARAM_CONFIG.iodine = PARAM_CONFIG.yodo;
  PARAM_CONFIG.fe = PARAM_CONFIG.hierro;
  PARAM_CONFIG.iron = PARAM_CONFIG.hierro;

  const currentParam = useMemo(() => {
    const base = PARAM_CONFIG[activeParam] || PARAM_CONFIG[parametrosAMostrar[0]?.id] || PARAM_CONFIG.fosfatos;
    const param = { ...base };

    // Buscar el rango correspondiente: primero el del servidor (fuente oficial), si no la copia local
    const serverKey = effectiveTank?.reef_profile && serverProfiles[effectiveTank.reef_profile]
      ? effectiveTank.reef_profile
      : profileConfig.id;
    const server = serverProfiles[serverKey];
    const ranges = { ...(profileConfig.ranges || {}), ...(server?.targets || {}) };
    const serverTrace = server?.trace_elements && typeof server.trace_elements === 'object' ? server.trace_elements : {};
    const traceRanges = { ...(profileConfig.traceElements || {}), ...serverTrace };

    let targetRange = null;

    if (['potasio', 'k', 'potassium'].includes(activeParam)) {
      targetRange = traceRanges.k || ranges.potassium;
    } else if (['estroncio', 'sr', 'strontium'].includes(activeParam)) {
      targetRange = traceRanges.sr;
    } else if (['yodo', 'i', 'iodine'].includes(activeParam)) {
      targetRange = traceRanges.i;
    } else if (['hierro', 'fe', 'iron'].includes(activeParam)) {
      targetRange = traceRanges.fe || ranges.iron;
    } else if (['alcalinidad', 'kh', 'dkh'].includes(activeParam)) {
      targetRange = ranges.kh;
    } else if (['calcio', 'calcium', 'ca'].includes(activeParam)) {
      targetRange = ranges.calcium;
    } else if (['magnesio', 'magnesium', 'mg'].includes(activeParam)) {
      targetRange = ranges.magnesium;
    } else if (['salinidad', 'salinity'].includes(activeParam)) {
      targetRange = ranges.salinity;
    } else if (['nitratos', 'nitrate', 'no3'].includes(activeParam)) {
      targetRange = ranges.nitrate;
    } else if (['fosfatos', 'phosphate', 'po4'].includes(activeParam)) {
      targetRange = ranges.phosphate;
    } else if (['temperatura', 'temperature', 'temp'].includes(activeParam)) {
      targetRange = ranges.temperature;
    } else if (activeParam === 'ph') {
      targetRange = ranges.ph;
    } else if (['amoniaco', 'ammonia', 'nh3'].includes(activeParam)) {
      targetRange = ranges.ammonia;
    } else if (['nitritos', 'nitrite', 'no2'].includes(activeParam)) {
      targetRange = ranges.nitrite;
    } else if (['gh', 'gh_dgh'].includes(activeParam)) {
      targetRange = ranges.gh_dgh;
    } else if (['co2', 'co2_ppm'].includes(activeParam)) {
      targetRange = ranges.co2;
    }

    if (targetRange) {
      if (targetRange.min !== undefined && targetRange.min !== null) {
        param.safeMin = targetRange.min;
      }
      if (targetRange.max !== undefined && targetRange.max !== null) {
        param.safeMax = targetRange.max;
      }
      if (targetRange.safeMax !== undefined && targetRange.safeMax !== null) {
        param.safeMax = targetRange.safeMax;
      }
      // Rango aceptable del perfil: fuera del ideal pero sin riesgo inmediato (franja ámbar tenue)
      param.okMin = Number.isFinite(targetRange.ok_min) ? targetRange.ok_min : undefined;
      param.okMax = Number.isFinite(targetRange.ok_max) ? targetRange.ok_max : undefined;
      if (targetRange.step) {
        param.step = Number(targetRange.step);
      }
      if (targetRange.unit !== undefined && targetRange.unit !== '' && targetRange.unit !== 'pH') {
        param.unit = targetRange.unit;
      }
      // Ajustar escala visual suggestedMax
      if (param.safeMax !== undefined) {
        param.suggestedMax = Math.max(
          param.safeMax * 1.25,
          param.suggestedMax || (param.safeMax * 1.15)
        );
      }
    }

    return param;
  }, [activeParam, parametrosAMostrar, profileConfig, serverProfiles, effectiveTank?.reef_profile]);

  // Alertas dinámicas especializadas (Oscilación KH 24h, Nutrientes en cero, Fotómetro ULR)
  const marineAlerts = useMemo(() => {
    if (!esAguaSalada || !measurements || measurements.length === 0) return [];
    const alerts = [];
    const profile = activeMarineProfile;
    const enabledRules = profile?.enabled_rules || {};

    const sorted = [...measurements].sort((a, b) => new Date(b.timestamp) - new Date(a.timestamp));
    const latest = sorted[0];

    // 1. Oscilación KH 24h
    if (enabledRules.kh_delta_24h) {
      const latestKh = latest?.kh ?? latest?.alkalinity_dkh;
      const latestTime = latest?.timestamp ? new Date(latest.timestamp).getTime() : 0;

      if (latestKh !== null && latestKh !== undefined) {
        const oneDayAgo = latestTime - 24 * 3600 * 1000;
        const prev24h = sorted.slice(1).find(m => {
          const t = new Date(m.timestamp).getTime();
          const khV = m.kh ?? m.alkalinity_dkh;
          return t >= oneDayAgo && khV !== null && khV !== undefined;
        });

        if (prev24h) {
          const prevKh = prev24h.kh ?? prev24h.alkalinity_dkh;
          const delta = Math.abs(Number(latestKh) - Number(prevKh));
          if (profile.id === 'sps_reef') {
            if (delta >= 0.5) {
              alerts.push({
                type: 'critical',
                title: tr("Alerta Crítica: Oscilación Brusca de KH en SPS"),
                message: `Variación de ${delta.toFixed(2)} dKH en las últimas 24h (de ${prevKh} a ${latestKh}). Alto riesgo de necrosis tisular rápida o lenta (RTN/STN) en corales SPS.`
              });
            } else if (delta >= 0.3) {
              alerts.push({
                type: 'warning',
                title: tr("Advertencia: Inestabilidad de KH en SPS"),
                message: `Variación de ${delta.toFixed(2)} dKH en 24h. La estabilidad diaria es vital para SPS; mantén la fluctuación menor a 0.3 dKH.`
              });
            }
          } else if (profile.id === 'mixed_reef') {
            if (delta >= 0.5) {
              alerts.push({
                type: 'critical',
                title: tr("Alerta Crítica: Oscilación de KH en Arrecife Mixto"),
                message: `Variación de ${delta.toFixed(2)} dKH en 24h (de ${prevKh} a ${latestKh}). Supera el límite de seguridad (0.5 dKH) para corales duros.`
              });
            } else if (delta >= 0.4) {
              alerts.push({
                type: 'warning',
                title: tr("Advertencia: Fluctuación de KH en Arrecife Mixto"),
                message: `Variación de ${delta.toFixed(2)} dKH en 24h. Límite sugerido de 0.4 dKH/día para balancear blandos, LPS y SPS.`
              });
            }
          } else if (profile.id === 'lps_reef') {
            if (delta >= 0.6) {
              alerts.push({
                type: 'warning',
                title: tr("Advertencia: Oscilación de KH en LPS"),
                message: `Variación de ${delta.toFixed(2)} dKH en 24h. Se recomienda no exceder 0.6 dKH/día para proteger los pólipos carnosos.`
              });
            }
          } else if (profile.id === 'soft_reef') {
            if (delta >= 1.0) {
              alerts.push({
                type: 'warning',
                title: tr("Advertencia: Variación diaria de KH en Corales Blandos"),
                message: `Variación de ${delta.toFixed(2)} dKH en 24h. Mantener por debajo de 1.0 dKH/día.`
              });
            }
          }
        }
      }
    }

    // 2. Nutrientes en cero (Piso mínimo)
    if (enabledRules.zero_nutrient_floor && latest) {
      const no3 = latest?.nitrate ?? latest?.nitrate_ppm;
      const po4 = latest?.phosphate ?? latest?.phosphate_ppm;
      const zeroNo3 = no3 !== null && no3 !== undefined && Number(no3) === 0;
      const zeroPo4 = po4 !== null && po4 !== undefined && Number(po4) === 0;

      if (zeroNo3 || zeroPo4) {
        if (profile.id === 'soft_reef') {
          alerts.push({
            type: 'warning',
            title: tr("Aviso: Nutrientes en 0.00 ppm"),
            message: `Nivel detectado en 0 ppm (${zeroNo3 && zeroPo4 ? 'NO3 y PO4' : zeroNo3 ? 'NO3' : 'PO4'}). Los corales blandos prosperan mejor con nutrientes detectables.`
          });
        } else if (profile.id === 'lps_reef') {
          alerts.push({
            type: 'critical',
            title: tr("Alerta de Inanición: Nutrientes en Cero (0.00 ppm)"),
            message: `Se detectó ${zeroNo3 && zeroPo4 ? 'NO3 y PO4 en 0.00 ppm' : zeroNo3 ? 'NO3 en 0.00 ppm' : tr("PO4 en 0.00 ppm")}. Riesgo inminente de encogimiento y pérdida de tejido en corales LPS por inanición.`
          });
        } else {
          alerts.push({
            type: 'critical',
            title: tr("Alerta de Piso Nutricional: Nutrientes en Cero (0.00 ppm)"),
            message: `Se detectó ${zeroNo3 && zeroPo4 ? 'NO3 y PO4 en 0.00 ppm' : zeroNo3 ? 'NO3 en 0.00 ppm' : tr("PO4 en 0.00 ppm")}. Riesgo inminente de blanqueamiento coralino y brote oportunista de dinoflagelados.`
          });
        }
      }
    }

    // 3. Resolución de Test PO4
    if (enabledRules.test_resolution_po4 && latest) {
      const po4Method = latest?.test_methods?.po4;
      if (po4Method === 'drop_kit') {
        alerts.push({
          type: 'info',
          title: tr("Recomendación de Resolución: Fotómetro ULR"),
          message: tr("Has registrado fosfato con kit de gotas. En acuarios de arrecife sensibles, se recomienda fotómetro digital de rango ultra bajo (ej. Hanna ULR HI774/HI736) o test ICP debido a la baja resolución de las gotas por debajo de 0.05 ppm.")
        });
      }
    }

    // 4. Advertencia de flujo para tejido carnoso LPS
    if (enabledRules.flow_tissue_warning && rawTank?.flow_profile === 'high_turbulent') {
      alerts.push({
        type: 'warning',
        title: tr("Precaución de Flujo: Tejido Carnoso LPS"),
        message: tr("El flujo configurado es muy alto/turbulento. En acuarios con predominancia LPS, un chorro laminar directo puede rasgar o retraer permanentemente el tejido carnoso de Euphyllias y Torch.")
      });
    }

    // 5. Sugerencia de dosificación automatizada
    if (enabledRules.automated_dosing_suggestion && ['water_changes', 'manual_dosing'].includes(rawTank?.dosing_method)) {
      alerts.push({
        type: 'info',
        title: tr("Optimización de Estabilidad: Dosificación Automatizada"),
        message: tr("Para acuarios de arrecife con alta demanda de calcificación, se sugiere migrar a bombas peristálticas (Balling) o reactor de calcio para evitar fluctuaciones bruscas de KH y Ca.")
      });
    }

    return alerts;
  }, [measurements, rawTank, esAguaSalada, activeMarineProfile]);

  // Extractor omnicanal de valores de medición para compatibilidad total
  const getReadingValue = (m, key) => {
    if (!m) return null;
    const isValid = (v) => v !== null && v !== undefined && v !== '' && !isNaN(Number(v));
    if (isValid(m[key])) return Number(m[key]);

    const traces = m.trace_elements || {};

    switch (key) {
      case 'temperatura':
      case 'temperature':
      case 'temp':
        if (isValid(m.temperatura)) return Number(m.temperatura);
        if (isValid(m.temperature)) return Number(m.temperature);
        if (isValid(m.temperature_c)) return Number(m.temperature_c);
        break;
      case 'salinidad':
      case 'salinity':
      case 'salinity_ppt':
        if (isValid(m.salinity_ppt)) return Number(m.salinity_ppt);
        if (isValid(m.salinity)) return Number(m.salinity);
        break;
      case 'alcalinidad':
      case 'alkalinity_dkh':
      case 'kh':
      case 'dkh':
        if (isValid(m.alkalinity_dkh)) return Number(m.alkalinity_dkh);
        if (isValid(m.kh)) return Number(m.kh);
        break;
      case 'calcio':
      case 'calcium_ppm':
      case 'calcium':
      case 'ca':
        if (isValid(m.calcium_ppm)) return Number(m.calcium_ppm);
        if (isValid(m.calcium)) return Number(m.calcium);
        if (isValid(m.calcio)) return Number(m.calcio);
        break;
      case 'magnesio':
      case 'magnesium_ppm':
      case 'magnesium':
      case 'mg':
        if (isValid(m.magnesium_ppm)) return Number(m.magnesium_ppm);
        if (isValid(m.magnesium)) return Number(m.magnesium);
        if (isValid(m.magnesio)) return Number(m.magnesio);
        break;
      case 'nitratos':
      case 'nitrate_ppm':
      case 'nitrate':
      case 'no3':
        if (isValid(m.nitrate_ppm)) return Number(m.nitrate_ppm);
        if (isValid(m.nitrate)) return Number(m.nitrate);
        if (isValid(m.nitrato)) return Number(m.nitrato);
        break;
      case 'fosfatos':
      case 'phosphate_ppm':
      case 'phosphate':
      case 'po4':
        if (isValid(m.phosphate_ppm)) return Number(m.phosphate_ppm);
        if (isValid(m.phosphate)) return Number(m.phosphate);
        if (isValid(m.fosfato)) return Number(m.fosfato);
        break;
      case 'amoniaco':
      case 'ammonia_ppm':
      case 'ammonia':
      case 'nh3':
        if (isValid(m.ammonia_ppm)) return Number(m.ammonia_ppm);
        if (isValid(m.ammonia)) return Number(m.ammonia);
        break;
      case 'nitritos':
      case 'nitrite_ppm':
      case 'nitrite':
      case 'no2':
        if (isValid(m.nitrite_ppm)) return Number(m.nitrite_ppm);
        if (isValid(m.nitrite)) return Number(m.nitrite);
        break;
      case 'potasio':
      case 'potassium_ppm':
      case 'potassium':
      case 'k':
        if (isValid(m.potassium_ppm)) return Number(m.potassium_ppm);
        if (isValid(m.potassium)) return Number(m.potassium);
        if (isValid(m.potasio)) return Number(m.potasio);
        if (isValid(traces.k)) return Number(traces.k);
        if (isValid(traces.potassium)) return Number(traces.potassium);
        break;
      case 'estroncio':
      case 'strontium_ppm':
      case 'strontium':
      case 'sr':
        if (isValid(m.strontium_ppm)) return Number(m.strontium_ppm);
        if (isValid(m.strontium)) return Number(m.strontium);
        if (isValid(m.estroncio)) return Number(m.estroncio);
        if (isValid(traces.sr)) return Number(traces.sr);
        if (isValid(traces.strontium)) return Number(traces.strontium);
        break;
      case 'yodo':
      case 'iodine_ppm':
      case 'iodine':
      case 'i':
        if (isValid(m.iodine_ppm)) return Number(m.iodine_ppm);
        if (isValid(m.iodine)) return Number(m.iodine);
        if (isValid(m.yodo)) return Number(m.yodo);
        if (isValid(traces.i)) return Number(traces.i);
        if (isValid(traces.iodine)) return Number(traces.iodine);
        break;
      case 'hierro':
      case 'iron_ppm':
      case 'iron':
      case 'fe':
        if (isValid(m.iron_ppm)) return Number(m.iron_ppm);
        if (isValid(m.iron)) return Number(m.iron);
        if (isValid(m.hierro)) return Number(m.hierro);
        if (isValid(traces.fe)) return Number(traces.fe);
        if (isValid(traces.iron)) return Number(traces.iron);
        break;
      case 'gh':
      case 'gh_dgh':
        if (isValid(m.gh_dgh)) return Number(m.gh_dgh);
        if (isValid(m.gh)) return Number(m.gh);
        break;
      case 'co2':
      case 'co2_ppm':
        if (isValid(m.co2_ppm)) return Number(m.co2_ppm);
        if (isValid(m.co2)) return Number(m.co2);
        break;
      default:
        break;
    }
    return null;
  };

  // Filtrar lecturas válidas para el parámetro activo
  const validReadings = useMemo(() => {
    return measurements
      .filter(m => {
        const val = getReadingValue(m, currentParam.key) ?? getReadingValue(m, activeParam);
        return val !== null && !isNaN(val);
      })
      .sort((a, b) => new Date(a.timestamp) - new Date(b.timestamp));
  }, [measurements, currentParam.key, activeParam]);

  // Lecturas del sensor (solo pH y temperatura). Se dibujan aparte: la tendencia y la proyección
  // siguen usando únicamente las mediciones manuales del acuarista.
  const sensorField = SENSOR_FIELD[activeParam] || null;
  const sensorTankId = effectiveTank?.id ?? null;
  const firstManualTs = validReadings.length ? new Date(validReadings[0].timestamp).getTime() : null;
  const [sensorReadings, setSensorReadings] = useState([]);
  const [sensorTick, setSensorTick] = useState(0);
  const [periodKey, setPeriodKey] = useState(() => {
    try { return localStorage.getItem(PERIOD_STORAGE_KEY) || '7d'; } catch { return '7d'; }
  });
  const period = PERIODS.find(pp => pp.key === periodKey) || PERIODS[1];
  const choosePeriod = (key) => {
    setPeriodKey(key);
    try { localStorage.setItem(PERIOD_STORAGE_KEY, key); } catch { /* sin almacenamiento */ }
  };
  // Inicio del periodo visible (null = todo). Se recalcula al cambiar de periodo o al actualizar.
  const periodStart = useMemo(() => (period.ms ? Date.now() - period.ms : null), [period.ms, sensorTick]);
  useEffect(() => {
    if (!sensorField || !sensorTankId) { setSensorReadings([]); return undefined; }
    // El periodo elegido; en "Todo", desde la primera medición manual (máximo 30 días, lo que guarda el servidor).
    const hours = period.ms
      ? Math.round(period.ms / HOUR_MS)
      : firstManualTs
        ? Math.min(24 * 30, Math.max(24, Math.ceil((Date.now() - firstManualTs) / HOUR_MS) + 1))
        : 24 * 7;
    let cancelled = false;
    fetchSensorReadings(sensorTankId, hours)
      .then(data => { if (!cancelled) setSensorReadings(Array.isArray(data?.readings) ? data.readings : []); })
      .catch(() => { if (!cancelled) setSensorReadings([]); });
    return () => { cancelled = true; };
  }, [sensorField, sensorTankId, firstManualTs, sensorTick, period.ms]);

  // Bitácora y cambios de agua: marcas verticales en la gráfica para relacionar causa y efecto
  const [chartEvents, setChartEvents] = useState([]);
  useEffect(() => {
    if (!sensorTankId) { setChartEvents([]); return undefined; }
    let cancelled = false;
    const days = period.ms ? Math.ceil(period.ms / DAY_MS) + 1 : 365;
    Promise.allSettled([fetchTankEvents(sensorTankId, days), fetchWaterChanges(sensorTankId)]).then(([ev, wc]) => {
      if (cancelled) return;
      const evs = ev.status === 'fulfilled' && Array.isArray(ev.value) ? ev.value : [];
      const wcs = wc.status === 'fulfilled' && Array.isArray(wc.value) ? wc.value : [];
      setChartEvents([
        ...evs.map(e => ({ id: `e${e.id}`, x: new Date(e.occurred_at).getTime(), icon: EVENT_ICONS[e.category] || '•', title: e.title })),
        ...wcs.map(w => ({
          id: `w${w.id}`, x: new Date(w.performed_at).getTime(), icon: EVENT_ICONS.water,
          title: `${tr('Cambio de agua')}: ${Math.round(w.volume_liters)} L${w.percentage ? ` (${Math.round(w.percentage)} %)` : ''}`,
        })),
      ].filter(e => Number.isFinite(e.x)).sort((a, b) => a.x - b.x));
    });
    return () => { cancelled = true; };
  }, [sensorTankId, period.ms, sensorTick]);

  const sensorPoints = useMemo(() => {
    if (!sensorField) return [];
    return sensorReadings
      .filter(r => r[sensorField] !== null && r[sensorField] !== undefined)
      .map(r => ({ x: new Date(r.recorded_at).getTime(), y: Number(r[sensorField]) }))
      .filter(p => periodStart === null || p.x >= periodStart)
      .sort((a, b) => a.x - b.x);
  }, [sensorReadings, sensorField, periodStart]);
  const sensorLine = useMemo(() => smoothSensor(sensorPoints, period.bucket), [sensorPoints, period.bucket]);

  // Tendencia por regresión lineal con R². Solo es "concluyente" con al menos 3 mediciones,
  // un lapso mayor a ~2 horas entre la primera y la última, y R² >= 0.5 (criterio de AquaReef).
  // Si no se cumple, NO se dibuja proyección: una línea plana con un solo punto engaña al usuario.
  const trend = useMemo(() => {
    if (validReadings.length < 3) return { conclusive: false, slope: 0, r2: null, reason: 'insufficient' };
    const recent = validReadings.slice(-5);
    const t0 = new Date(recent[0].timestamp).getTime() / 86400000;
    const tLast = new Date(recent[recent.length - 1].timestamp).getTime() / 86400000;
    if (tLast - t0 < 0.08) return { conclusive: false, slope: 0, r2: null, reason: 'too_close' };

    const points = recent.map(r => [
      (new Date(r.timestamp).getTime() / 86400000) - t0,
      getReadingValue(r, currentParam.key) ?? getReadingValue(r, activeParam) ?? 0
    ]);
    const n = points.length;
    const sumX = points.reduce((acc, p) => acc + p[0], 0);
    const sumY = points.reduce((acc, p) => acc + p[1], 0);
    const sumXY = points.reduce((acc, p) => acc + p[0] * p[1], 0);
    const sumX2 = points.reduce((acc, p) => acc + p[0] ** 2, 0);
    const den = (n * sumX2 - sumX ** 2);
    if (Math.abs(den) < 1e-9) return { conclusive: false, slope: 0, r2: null, reason: 'too_close' };
    const rawSlope = (n * sumXY - sumX * sumY) / den;

    const meanY = sumY / n;
    const intercept = meanY - rawSlope * (sumX / n);
    const ssTot = points.reduce((acc, p) => acc + (p[1] - meanY) ** 2, 0);
    const ssRes = points.reduce((acc, p) => acc + (p[1] - (intercept + rawSlope * p[0])) ** 2, 0);
    const r2 = ssTot < 1e-12 ? 1 : 1 - ssRes / ssTot; // valores idénticos = parámetro estable
    if (r2 < 0.5) return { conclusive: false, slope: 0, r2, reason: 'noisy' };

    // Límites biológicos de variación máxima por día para amortiguar ruido
    const maxDailyChange = {
      phosphate_ppm: 0.15,
      alkalinity_dkh: 2.0,
      calcium_ppm: 50.0,
      magnesium_ppm: 100.0,
      nitrate_ppm: 15.0,
      ph: 0.5,
      ammonia_ppm: 0.2,
      nitrite_ppm: 0.2,
      gh_dgh: 2.0,
      potassium_ppm: 30.0,
      strontium_ppm: 2.0,
      iodine_ppm: 0.02,
      iron_ppm: 0.01,
      temperature: 3.0,
      temperatura: 3.0
    };
    const maxLimit = maxDailyChange[currentParam.key] || 5.0;
    return { conclusive: true, slope: Math.max(-maxLimit, Math.min(maxLimit, rawSlope)), r2, reason: 'ok' };
  }, [validReadings, currentParam.key, activeParam]);

  const localSlope = trend.slope;
  const trendMessage =
    trend.reason === 'insufficient' ? `${tr('Faltan mediciones')} (${validReadings.length}/3)` :
    trend.reason === 'noisy' ? tr('Tendencia no concluyente') :
    trend.reason === 'too_close' ? tr('Mediciones muy juntas') : '--';

  // Datasets de Chart.js sobre un eje de tiempo real (ms): mediciones manuales, proyección punteada
  // a 3 días (calculada solo con las manuales) y, en pH y temperatura, la línea del sensor.
  const chartData = useMemo(() => {
    if (validReadings.length === 0 && sensorPoints.length === 0) return null;

    const allReal = validReadings.map(r => ({
      x: new Date(r.timestamp).getTime(),
      y: getReadingValue(r, currentParam.key) ?? getReadingValue(r, activeParam) ?? 0,
    }));
    // Solo las mediciones del periodo; la proyección sigue saliendo de la última medición real.
    const realPoints = periodStart === null ? allReal : allReal.filter(p => p.x >= periodStart);

    const pendienteDiaria = localSlope;
    const projPoints = [];
    if (trend.conclusive && allReal.length) {
      const last = allReal[allReal.length - 1];
      projPoints.push(last); // conecta la línea real con la punteada
      for (let day = 1; day <= 3; day++) {
        projPoints.push({ x: last.x + day * DAY_MS, y: Number(Math.max(0, last.y + pendienteDiaria * day).toFixed(3)) });
      }
    }

    return {
      datasets: [
        // Medición Real del Acuarista
        {
          label: `Medición Real (${currentParam.unit})`,
          data: realPoints,
          borderColor: currentParam.color,
          backgroundColor: currentParam.color,
          borderWidth: 3,
          pointBackgroundColor: currentParam.color,
          pointBorderColor: '#ffffff',
          pointBorderWidth: 2,
          pointRadius: 6,
          pointHoverRadius: 8,
          tension: 0.1,
          fill: false,
          order: 0,
        },
        // Línea Punteada de Proyección a 3 Días
        {
          label: `Proyección 3 Días (${pendienteDiaria >= 0 ? '+' : ''}${pendienteDiaria.toFixed(2)} ${currentParam.unit}/día)`,
          data: projPoints,
          hidden: !trend.conclusive,
          borderColor: '#38bdf8', // Cyan
          borderDash: [6, 6], // Define el estilo punteado
          borderWidth: 2.5,
          pointBackgroundColor: '#38bdf8',
          pointBorderColor: '#ffffff',
          pointBorderWidth: 1.5,
          pointRadius: 4.5,
          pointHoverRadius: 7,
          tension: 0.1,
          fill: false,
          order: 1,
        },
        // Lecturas del sensor en vivo (no entran en la tendencia ni en la proyección)
        {
          label: tr('Sensor en vivo'),
          data: sensorLine,
          hidden: sensorLine.length === 0,
          borderColor: SENSOR_COLOR,
          backgroundColor: SENSOR_COLOR,
          borderWidth: 2,
          pointRadius: sensorLine.length === 1 ? 3 : 0,
          pointHoverRadius: 4,
          spanGaps: Math.max(SENSOR_GAP_MS, period.bucket * 2.5),
          cubicInterpolationMode: 'monotone',
          fill: false,
          order: 2, // se dibuja detrás de las mediciones manuales
        },
      ]
    };
  }, [validReadings, sensorPoints, sensorLine, currentParam, localSlope, activeParam, trend, periodStart, period.bucket]);

  // Límites del eje de tiempo: de la primera a la última lectura (manual, proyección o sensor).
  const xRange = useMemo(() => {
    const xs = chartData ? chartData.datasets.flatMap(ds => (ds.hidden ? [] : ds.data.map(p => p.x))) : [];
    if (!xs.length && periodStart === null) return {};
    // Con periodo, el eje va del inicio del periodo hasta ahora (o hasta el fin de la proyección)
    let min = periodStart !== null ? periodStart : Math.min(...xs);
    let max = Math.max(Date.now(), ...(xs.length ? xs : [Date.now()]));
    // Con periodo, la proyección solo asoma un poco a la derecha (12 % del periodo) para no aplastar los datos
    if (periodStart !== null) max = Math.min(max, Date.now() + period.ms * 0.12);
    if (max - min < HOUR_MS) { min -= HOUR_MS / 2; max += HOUR_MS / 2; } // un solo punto: margen visible
    return { min, max };
  }, [chartData, periodStart, period.ms]);

  // Rango del eje Y: datos + proyección + sensor + zona segura, con un margen. No se fuerza a empezar en 0.
  const yRange = useMemo(() => {
    const nums = chartData ? chartData.datasets.flatMap(ds => (ds.hidden ? [] : ds.data
      .filter(p => periodStart === null || p.x >= periodStart)
      .map(p => Number(p.y)))) : [];
    const finite = nums.filter(Number.isFinite);
    if (finite.length === 0) return {};
    if (Number.isFinite(currentParam.safeMin)) finite.push(currentParam.safeMin);
    if (Number.isFinite(currentParam.safeMax)) finite.push(currentParam.safeMax);
    const lo = Math.min(...finite);
    const hi = Math.max(...finite);
    const span = hi - lo;
    const pad = span > 0 ? span * 0.2 : (Math.abs(hi) * 0.05 || 0.1);
    return { min: lo >= 0 ? Math.max(0, lo - pad) : lo - pad, max: hi + pad };
  }, [chartData, currentParam, periodStart]);

  const visibleEvents = useMemo(() => (
    xRange.min === undefined ? [] : chartEvents.filter(e => e.x >= xRange.min && e.x <= xRange.max)
  ), [chartEvents, xRange]);

  const isPhosphate = currentParam.key === 'phosphate_ppm' || activeParam === 'phosphate';
  const isSalinity = currentParam.key === 'salinity_ppt' || currentParam.key === 'salinity' || activeParam === 'salinidad';

  const chartOptions = {
    responsive: true,
    maintainAspectRatio: false,
    parsing: false,
    interaction: { mode: 'nearest', axis: 'x', intersect: false },
    scales: {
      y: {
        min: yRange.min,
        max: yRange.max,
        grid: {
          color: 'rgba(255, 255, 255, 0.05)',
        },
        ticks: { color: '#94a3b8', font: { size: 11, weight: '600' } },
        // (el rango del eje Y se calcula en yRange)
      },
      x: {
        type: 'linear',
        min: xRange.min,
        max: xRange.max,
        afterBuildTicks: axis => {
          if (xRange.min === undefined) return;
          axis.ticks = timeAxisTicks(xRange.min, xRange.max).ticks;
        },
        grid: {
          color: 'rgba(255, 255, 255, 0.05)',
        },
        ticks: {
          color: '#94a3b8',
          font: { size: 11, weight: '600' },
          maxRotation: 0,
          callback: value => {
            if (xRange.min === undefined) return '';
            const { step } = timeAxisTicks(xRange.min, xRange.max);
            return step < DAY_MS ? fmtTime(value) : fmtDay(value);
          },
        }
      }
    },
    plugins: {
      legend: {
        display: false, // Oculta la leyenda por defecto si usas la tuya personalizada
      },
      tooltip: {
        backgroundColor: '#0f172a',
        titleColor: '#00f2fe',
        bodyColor: '#f8fafc',
        borderColor: '#334155',
        borderWidth: 1.5,
        padding: 12,
        callbacks: {
          title: (items) => (items.length ? `${fmtDay(items[0].parsed.x)} ${fmtTime(items[0].parsed.x)}` : ''),
          label: (context) => {
            if (context.parsed.y === null) return null;
            return `${context.dataset.label}: ${context.parsed.y} ${currentParam.unit}`;
          }
        }
      },
      annotation: {
        annotations: {
          zonaSegura: {
            type: 'box',
            yMin: currentParam.safeMin !== undefined ? currentParam.safeMin : 0,
            yMax: currentParam.safeMax !== undefined ? currentParam.safeMax : 0.08,
            backgroundColor: 'rgba(16, 185, 129, 0.15)', // Verde translúcido (#10b981 al 15%)
            borderWidth: 0,
            drawTime: 'beforeDatasetsDraw', // Pinta la caja de fondo, detrás de las líneas
          },
          ...Object.fromEntries(visibleEvents.map(e => [`ev_${e.id}`, {
            type: 'line', xMin: e.x, xMax: e.x,
            borderColor: 'rgba(244, 114, 182, 0.55)', borderWidth: 1.5, borderDash: [3, 3],
            drawTime: 'beforeDatasetsDraw',
            label: {
              display: true, content: e.icon, position: 'start',
              backgroundColor: 'rgba(15, 23, 42, 0.85)', padding: 2, font: { size: 11 },
            },
          }])),
          ...(Number.isFinite(currentParam.okMin) && currentParam.okMin < currentParam.safeMin ? {
            aceptableAbajo: {
              type: 'box', yMin: currentParam.okMin, yMax: currentParam.safeMin,
              backgroundColor: 'rgba(245, 158, 11, 0.08)', borderWidth: 0, drawTime: 'beforeDatasetsDraw',
            },
          } : {}),
          ...(Number.isFinite(currentParam.okMax) && currentParam.okMax > currentParam.safeMax ? {
            aceptableArriba: {
              type: 'box', yMin: currentParam.safeMax, yMax: currentParam.okMax,
              backgroundColor: 'rgba(245, 158, 11, 0.08)', borderWidth: 0, drawTime: 'beforeDatasetsDraw',
            },
          } : {}),
        }
      }
    }
  };

  // Datos para las tarjetas predictivas superiores
  const alk = predictions?.alkalinity;
  const wc = predictions?.water_change_prediction;

  // Formatear recomendación de próxima medición para dKH
  const formatNextTestRecommendation = () => {
    if (!alk?.latest_value) {
      return t('trends.noMeasurementsYet');
    }
    if (alk?.days_remaining_safe === null || alk?.days_remaining_safe === undefined) {
      return t('trends.routineIn14Days');
    }
    const days = Number(alk.days_remaining_safe);
    const testDay = new Date();
    testDay.setDate(testDay.getDate() + Math.max(1, Math.floor(days * 0.7)));
    const weekday = testDay.toLocaleDateString(i18n.language || 'es', { weekday: 'long' });
    const dayDate = testDay.toLocaleDateString(i18n.language || 'es', { day: 'numeric', month: 'short' });
    const capitalizedWeekday = weekday.charAt(0).toUpperCase() + weekday.slice(1);
    if (days <= 1) {
      return t('trends.measureToday');
    }
    return t('trends.measureDate', { date: `${capitalizedWeekday}, ${dayDate}` });
  };

  return (
    <div className="space-y-6 max-w-7xl mx-auto px-3 sm:px-6 py-4 pb-28">
      {/* Banner de Estado de Confianza Estadística para Nuevas Bases de Datos */}
      {predictions && (predictions.confidence_level === 'low' || (predictions.total_measurements || 0) < 3) && (
        <div className="p-3.5 rounded-2xl bg-amber-500/15 border border-amber-500/40 text-amber-200 text-xs font-semibold flex flex-col sm:flex-row sm:items-center justify-between gap-3 animate-in fade-in">
          <div className="flex items-center gap-2.5 min-w-0">
            <Info className="w-4 h-4 text-amber-400 shrink-0" />
            <span>
              {predictions.confidence_message || t('trends.confidenceNotice')}
            </span>
          </div>
          {onOpenQuickLog && (
            <button
              type="button"
              onClick={onOpenQuickLog}
              className="px-3 py-1 bg-amber-400 hover:bg-amber-300 text-marine-950 font-black rounded-lg text-[11px] self-start sm:self-auto shrink-0 active:scale-95 transition"
            >
              {t('dashboard.quickLogCTA')}
            </button>
          )}
        </div>
      )}

      {/* Alertas dinámicas marinas especializadas (KH 24h, Nutrientes en cero, Fotómetro ULR) */}
      {marineAlerts && marineAlerts.length > 0 && (
        <div className="space-y-2.5">
          {marineAlerts.map((alert, idx) => {
            const isCrit = alert.type === 'critical';
            const isWarn = alert.type === 'warning';
            return (
              <div
                key={idx}
                className={`p-4 rounded-2xl border flex items-start gap-3 shadow-lg animate-in fade-in ${
                  isCrit
                    ? 'bg-rose-950/40 border-rose-500/50 text-rose-200 shadow-rose-950/30'
                    : isWarn
                    ? 'bg-amber-950/40 border-amber-500/50 text-amber-200 shadow-amber-950/30'
                    : 'bg-cyan-950/40 border-cyan-500/50 text-cyan-200 shadow-cyan-950/30'
                }`}
              >
                <div className={`p-2 rounded-xl shrink-0 ${
                  isCrit ? 'bg-rose-500/20 text-rose-400 border border-rose-500/40' :
                  isWarn ? 'bg-amber-500/20 text-amber-400 border border-amber-500/40' :
                  'bg-cyan-500/20 text-cyan-400 border border-cyan-500/40'
                }`}>
                  {isCrit ? <ShieldAlert className="w-5 h-5 stroke-[2.2]" /> : <AlertTriangle className="w-5 h-5 stroke-[2.2]" />}
                </div>
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-extrabold text-sm text-white">{alert.title}</span>
                    <span className={`text-[10px] font-black uppercase px-2 py-0.5 rounded-full ${
                      isCrit ? 'bg-rose-500/20 text-rose-300 border border-rose-500/40' :
                      isWarn ? 'bg-amber-500/20 text-amber-300 border border-amber-500/40' :
                      'bg-cyan-500/20 text-cyan-300 border border-cyan-500/40'
                    }`}>
                      {isCrit ? 'Alerta Crítica' : isWarn ? 'Advertencia' : tr("Recomendación")}
                    </span>
                  </div>
                  <p className="text-xs text-slate-300 mt-1 leading-relaxed">{alert.message}</p>
                </div>
              </div>
            );
          })}
        </div>
      )}

      {/* ---------------- 1. TARJETAS DE ALERTA PREDICTIVA (ARRIBA) ---------------- */}
      <div className={`grid grid-cols-1 gap-4 ${profileConfig.id === 'fish_only' ? '' : 'md:grid-cols-2'}`}>
        {/* Tarjeta 1: Consumo Diario de Alcalinidad / Buffer (no se muestra en solo peces: no hay consumo) */}
        {profileConfig.id !== 'fish_only' && (
        <div className="glass-panel rounded-3xl p-5 border border-cyan-500/40 bg-gradient-to-br from-marine-900/95 via-marine-850 to-marine-900 shadow-neon-cyan relative overflow-hidden flex flex-col justify-between">
          <div className="absolute -right-8 -bottom-8 w-36 h-36 bg-cyan-500/10 rounded-full blur-2xl pointer-events-none" />

          {profileConfig.id === 'fish_only' ? (
            <div className="space-y-3 relative z-10">
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <div className="w-8 h-8 rounded-xl bg-slate-800 text-slate-400 flex items-center justify-center border border-slate-700">
                    <Activity className="w-4 h-4" />
                  </div>
                  <span className="text-xs font-black uppercase tracking-wider text-slate-400">
                    {t('trends.alkConsumption')}
                  </span>
                </div>
                <span className="text-xs px-2.5 py-0.5 rounded-full bg-slate-800 border border-slate-700 text-slate-400 font-bold">
                  {tr("No Aplicable")}
                </span>
              </div>
              <div className="bg-marine-950/80 p-3.5 rounded-2xl border border-marine-800 space-y-1">
                <p className="text-xs sm:text-sm text-slate-300 font-medium leading-relaxed">
                  {tr("En acuarios de")} <strong>{tr("Solo Peces (FOWLR)")}</strong> {tr("no hay consumo de carbonatos por corales duros.")}
                </p>
                <p className="text-xs text-slate-400">
                  {tr("La alcalinidad actúa únicamente como colchón buffer para estabilizar el pH entre 8.0 y 8.3. No se requiere dosificación calculada de KH.")}
                </p>
              </div>
            </div>
          ) : (
            <div className="space-y-3 relative z-10">
              {/* Header con tasa de consumo */}
              <div className="flex items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <div className="w-8 h-8 rounded-xl bg-cyan-500/20 text-cyan-400 flex items-center justify-center border border-cyan-500/30">
                    <Activity className="w-4 h-4" />
                  </div>
                  <span className="text-xs font-black uppercase tracking-wider text-cyan-300">
                    {t('trends.alkConsumption')}
                  </span>
                </div>

                {/* Tasa calculada en formato destacado */}
                <div className="flex items-center gap-1.5 px-3 py-1 rounded-xl bg-marine-950 border border-marine-700/80">
                  {alk?.daily_slope !== null && alk?.daily_slope !== undefined && alk.daily_slope < 0 ? (
                    <TrendingDown className="w-4 h-4 text-amber-400" />
                  ) : (
                    <TrendingUp className="w-4 h-4 text-cyan-400" />
                  )}
                  <span className="text-xs sm:text-sm font-black text-white">
                    {alk?.daily_consumption_rate !== null && alk?.daily_consumption_rate !== undefined
                      ? `${t('trends.consumption')} -${alk.daily_consumption_rate} dKH ${t('common.perDay')}`
                      : `${t('trends.consumption')} ${t('trends.noSufficientData')}`}
                  </span>
                </div>
              </div>

              {/* Mensaje Predictivo Dinámico */}
              <div className="bg-marine-950/80 p-3.5 rounded-2xl border border-marine-800 space-y-1.5">
                <p className="text-xs sm:text-sm text-slate-200 font-semibold leading-relaxed">
                  {alk?.latest_value === null || alk?.latest_value === undefined ? (
                    t('trends.noMeasurementsYet')
                  ) : alk?.days_remaining_safe !== null && alk?.days_remaining_safe !== undefined ? (
                    <>
                      {t('trends.alkSafeMessage', {
                        limit: `${profileConfig.ranges?.kh?.min || 7.5} dKH`,
                        days: alk.days_remaining_safe,
                        unit: alk.days_remaining_safe === 1 ? t('common.day') : t('common.days')
                      })}
                      {alk?.uncertainty && (
                        <span className="text-cyan-300 ml-1.5 font-bold text-xs">
                          (Margen: ±{alk.uncertainty} dKH)
                        </span>
                      )}
                    </>
                  ) : alk?.status === 'inconclusive_trend' ? (
                    <span className="text-amber-300 font-semibold">
                      {alk.alert_message || 'Tendencia no concluyente (R² < 0.50). Dispersión en mediciones.'}
                    </span>
                  ) : alk?.status === 'insufficient_data' ? (
                    t('trends.alkNeedConsecutive')
                  ) : (
                    t('trends.alkNormal')
                  )}
                </p>

                <div className="pt-1 flex items-center gap-1.5 text-xs font-extrabold text-cyan-400">
                  <Sparkles className="w-3.5 h-3.5 shrink-0" />
                  <span>{t('trends.recommendation')} {formatNextTestRecommendation()}</span>
                </div>
              </div>
            </div>
          )}

          <div className="mt-4 pt-3 border-t border-marine-800 flex items-center justify-between text-xs">
            <span className="text-slate-400 font-medium">
              {t('trends.lastReading')}{' '}
              <strong className="text-white">
                {alk?.latest_value !== null && alk?.latest_value !== undefined ? `${alk.latest_value} dKH` : t('common.noPriorRecord')}
              </strong>
            </span>
            <button
              onClick={() => {
                triggerHaptic();
                setActiveParam('alcalinidad');
              }}
              className="text-cyan-400 hover:text-cyan-300 font-bold flex items-center gap-1"
            >
              {t('trends.viewCurve')} <ArrowRight className="w-3 h-3" />
            </button>
          </div>
        </div>
        )}

        {/* Tarjeta 2: Predicción de Nitratos & Cambio de Agua */}
        <div className="glass-panel rounded-3xl p-5 border border-amber-500/40 bg-gradient-to-br from-marine-900/95 via-marine-850 to-marine-900 shadow-lg relative overflow-hidden flex flex-col justify-between">
          <div className="absolute -right-8 -bottom-8 w-36 h-36 bg-amber-500/10 rounded-full blur-2xl pointer-events-none" />

          <div className="space-y-3 relative z-10">
            {/* Header */}
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <div className="w-8 h-8 rounded-xl bg-amber-500/20 text-amber-400 flex items-center justify-center border border-amber-500/30">
                  <Droplets className="w-4 h-4" />
                </div>
                <span className="text-xs font-black uppercase tracking-wider text-amber-300">
                  {t('trends.nitrateAccumulation')}
                </span>
              </div>

              {wc?.daily_accumulation_rate !== null && wc?.daily_accumulation_rate !== undefined ? (
                <div className="flex items-center gap-1.5 px-3 py-1 rounded-xl bg-marine-950 border border-marine-700/80">
                  <TrendingUp className="w-4 h-4 text-amber-400" />
                  <span className="text-xs sm:text-sm font-black text-amber-300">
                    +{Number((wc.daily_accumulation_rate * 7).toFixed(1))} ppm {t('common.perWeek')}
                  </span>
                </div>
              ) : (
                <div className="flex items-center gap-1.5 px-3 py-1 rounded-xl bg-marine-950 border border-marine-700/80 text-xs text-slate-400 font-semibold">
                  <span>{t('trends.noTrend')}</span>
                </div>
              )}
            </div>

            {/* Mensaje de Alerta de Cambio de Agua */}
            <div className="bg-marine-950/80 p-3.5 rounded-2xl border border-marine-800 space-y-1.5">
              <p className="text-xs sm:text-sm text-slate-200 font-semibold leading-relaxed">
                {wc?.current_nitrate_ppm === null || wc?.current_nitrate_ppm === undefined ? (
                  t('trends.noNitrateData')
                ) : wc?.urgency === 'immediate' || wc.current_nitrate_ppm >= (wc.threshold_ppm ?? 20) ? (
                  (wc.suggested_changes_count || 1) > 1
                    ? t('trends.nitrateImmediatePlan', { val: wc.current_nitrate_ppm, limit: wc.threshold_ppm ?? 20, pct: wc.suggested_percentage || 25, count: wc.suggested_changes_count, goal: wc.target_ppm })
                    : t('trends.nitrateImmediate', { val: wc.current_nitrate_ppm, limit: wc.threshold_ppm ?? 20, pct: wc.suggested_percentage || 25 })
                ) : wc?.days_until_threshold !== null && wc?.days_until_threshold !== undefined ? (
                  <>
                    {t('trends.nitrateRising', {
                      rate: Number(((wc.daily_accumulation_rate || 0) * 7).toFixed(1)),
                      days: wc.days_until_threshold,
                      unit: wc.days_until_threshold === 1 ? t('common.day') : t('common.days')
                    })}{' '}
                    {wc.suggested_water_change_date ? `(${wc.suggested_water_change_date})` : ''}.
                  </>
                ) : wc?.urgency === 'insufficient_data' ? (
                  t('trends.nitrateNeedMore', { val: wc.current_nitrate_ppm, limit: wc.threshold_ppm ?? 20 })
                ) : (
                  t('trends.nitrateSafe', { limit: wc.threshold_ppm ?? 20 })
                )}
              </p>

              <div className="pt-1 flex items-center gap-1.5 text-xs font-extrabold text-amber-400">
                <Calendar className="w-3.5 h-3.5 shrink-0" />
                <span>
                  {t('trends.estimatedDate')}{' '}
                  {wc?.suggested_water_change_date
                    ? wc.suggested_water_change_date
                    : wc?.current_nitrate_ppm !== null && wc?.current_nitrate_ppm !== undefined
                    ? t('trends.routineIn14Days')
                    : t('trends.pendingMeasurements')}
                </span>
              </div>
            </div>
          </div>

          <div className="mt-4 pt-3 border-t border-marine-800 flex items-center justify-between text-xs">
            <span className="text-slate-400 font-medium">
              {t('trends.currentReading')}{' '}
              <strong className="text-white">
                {wc?.current_nitrate_ppm !== null && wc?.current_nitrate_ppm !== undefined
                  ? `${wc.current_nitrate_ppm} ppm`
                  : t('trends.noSufficientData')}
              </strong>
            </span>
            <button
              onClick={() => {
                triggerHaptic();
                setActiveParam('nitratos');
              }}
              className="text-amber-400 hover:text-amber-300 font-bold flex items-center gap-1"
            >
              {t('trends.viewAccumulation')} <ArrowRight className="w-3 h-3" />
            </button>
          </div>
        </div>
      </div>

      {/* ---------------- 2. SELECTOR DE ECOSISTEMA (6 OPCIONES) Y PARÁMETROS DINÁMICOS ---------------- */}
      <div className="space-y-4 mb-6">
        {/* Barra Superior con los Perfiles Dinámicos / Canónicos */}
        <div className="flex items-center gap-2 p-1.5 rounded-2xl bg-marine-950/90 border border-marine-800 overflow-x-auto scrollbar-none flex-nowrap sm:flex-wrap">
          {(availableProfiles || TRENDS_PROFILES).map((tipoItem) => {
            const isSelected = profileConfig.id === tipoItem.id;
            return (
              <button
                key={tipoItem.id}
                type="button"
                onClick={() => handleSelectEcosystem(tipoItem.id)}
                className={`flex items-center gap-1.5 px-3.5 py-2 rounded-xl text-xs sm:text-sm font-bold transition-all whitespace-nowrap shrink-0 active:scale-95 ${
                  isSelected
                    ? 'bg-cyan-500/20 text-cyan-300 border border-cyan-500/50 shadow-neon-cyan'
                    : 'text-slate-400 hover:text-slate-200 hover:bg-marine-900/60 border border-transparent'
                }`}
              >
                <span>{tr(tipoItem.label)}</span>
              </button>
            );
          })}
        </div>

        {/* Chips de Parámetros Dinámicos filtrados por el perfil activo + Toggle de Elementos Traza */}
        <div className="flex flex-wrap items-center gap-2 sm:gap-2.5">
          {parametrosAMostrar.map((parametro) => {
            const isSelected = activeParam === parametro.id;
            return (
              <button
                key={parametro.id}
                type="button"
                onClick={() => setParametroActivo(parametro.id)}
                className={`px-3 sm:px-4 py-2 rounded-xl border text-xs sm:text-sm font-bold transition-all active:scale-95 flex items-center gap-1.5 ${
                  isSelected
                    ? 'bg-cyan-500/20 border-cyan-400 text-cyan-300 shadow-neon-cyan'
                    : 'bg-marine-900/80 border-marine-800 text-slate-300 hover:bg-marine-850 hover:text-white'
                }`}
              >
                <span>{parametro.nombre}</span>
                {parametro.unidad && (
                  <span className="text-[11px] font-normal opacity-70">{parametro.unidad}</span>
                )}
              </button>
            );
          })}

          {/* Botón especial para alternar Elementos Traza (K, Sr, I, Fe) en perfiles de arrecife */}
          {['sps_reef', 'lps_reef', 'mixed_reef'].includes(profileConfig.id) && (
            <button
              type="button"
              onClick={() => {
                triggerHaptic(15);
                setShowTraceElements(prev => !prev);
              }}
              className={`px-3 sm:px-4 py-2 rounded-xl border text-xs sm:text-sm font-bold transition-all active:scale-95 flex items-center gap-1.5 ${
                showTraceElements
                  ? 'bg-purple-500/25 border-purple-400 text-purple-300 shadow-lg shadow-purple-950/40'
                  : 'bg-purple-950/30 border-purple-500/30 text-purple-300/80 hover:bg-purple-900/40 hover:text-purple-200'
              }`}
            >
              <Sparkles className="w-3.5 h-3.5 text-purple-400" />
              <span>{showTraceElements ? 'Ocultar Traza' : tr("✨ Elementos Traza (K, Sr, I, Fe)")}</span>
            </button>
          )}
        </div>
      </div>

      {/* ---------------- 3. GRÁFICA INTERACTIVA CON ZONA SEGURA & PROYECCIÓN ---------------- */}
      <div className="glass-panel rounded-3xl p-5 sm:p-7 border border-marine-700/80 space-y-4 shadow-2xl">
        {/* Cabecera Superior (Título y Botones) */}
        <div className="flex flex-col md:flex-row justify-between items-start md:items-center mb-6 gap-4 pb-4 border-b border-marine-800">
          <div>
            <h2 className="text-2xl font-bold text-white flex items-center flex-wrap gap-y-2">
              {currentParam.name}{' '}
              <span className="ml-3 text-xs bg-emerald-900/50 text-emerald-400 px-2.5 py-1 rounded-lg border border-emerald-800 font-semibold">
                {tr('Ideal:')}{' '}
                {currentParam.safeMax === 0
                  ? tr('0 (sin trazas)')
                  : currentParam.safeMin !== undefined && currentParam.safeMin !== null
                  ? `${currentParam.safeMin} - ${currentParam.safeMax}`
                  : `< ${currentParam.safeMax}`}{' '}
                {currentParam.unit}
              </span>
              {Number.isFinite(currentParam.okMin) && Number.isFinite(currentParam.okMax) && (
                <span className="ml-2 text-xs bg-amber-900/30 text-amber-300 px-2.5 py-1 rounded-lg border border-amber-800/60 font-semibold">
                  {tr('Aceptable:')} {currentParam.okMin} - {currentParam.okMax} {currentParam.unit}
                </span>
              )}
            </h2>
            <p className="text-sm text-gray-400 mt-1">{tr("Franja verde: rango ideal. Franja ámbar: aceptable, sin riesgo inmediato. Línea punteada: proyección a 3 días.")}</p>
          </div>
          
          {/* Grupo de Acciones */}
          <div className="flex items-center flex-wrap gap-3">
            <button
              type="button"
              onClick={() => {
                triggerHaptic(25);
                if (onOpenQuickLog) onOpenQuickLog(currentParam?.code || currentParam?.key || activeParam, effectiveTank);
              }}
              className="bg-emerald-400 hover:bg-emerald-300 text-slate-900 font-bold py-2 px-4 rounded-lg flex items-center transition-colors active:scale-95"
            >
              <span>{tr("📷 Escanear / Registrar")}</span>
            </button>
            
            {/* NUEVO: Botón de IA integrado en la cabecera */}
            <button 
              type="button"
              onClick={handleAnalizarConIA} /* Usa la función que ya tenías */
              className="bg-cyan-500 hover:bg-cyan-400 text-slate-900 font-bold py-2 px-4 rounded-lg flex items-center shadow-[0_0_15px_rgba(6,182,212,0.4)] transition-all active:scale-95"
            >
              <img src="/robot-fish.jpg" alt="IA" className="w-5 h-5 mr-2 rounded border border-slate-900/20 object-cover" />
              {tr("Analizar con IA")}
            </button>

            <div className="bg-marine-950 px-3.5 py-2 rounded-xl border border-marine-800 text-right hidden lg:block">
              <span className="block text-[10px] font-black uppercase text-slate-400">{tr("Pendiente Diaria")}</span>
              <span className={`text-sm font-black flex items-center justify-end gap-1 ${
                localSlope < 0 ? 'text-amber-400' : 'text-cyan-400'
              }`}>
                {trend.conclusive ? (
                  <>
                    {localSlope < 0 ? <TrendingDown className="w-3.5 h-3.5" /> : <TrendingUp className="w-3.5 h-3.5" />}
                    {localSlope > 0 ? '+' : ''}{localSlope.toFixed(3)} {currentParam.unit}/d
                  </>
                ) : (
                  <span className="text-slate-400">—</span>
                )}
              </span>
            </div>

            <div className="bg-marine-950 px-3.5 py-2 rounded-xl border border-marine-800 text-right hidden lg:block">
              <span className="block text-[10px] font-black uppercase text-slate-400">{tr("Proyección +3 Días")}</span>
              <span className="text-sm font-black text-white">
                {trend.conclusive && validReadings.length > 0
                  ? `${Math.max(0, (getReadingValue(validReadings[validReadings.length - 1], currentParam.key) ?? getReadingValue(validReadings[validReadings.length - 1], activeParam) ?? 0) + localSlope * 3).toFixed(2)} ${currentParam.unit}`
                  : trendMessage}
              </span>
            </div>
          </div>
        </div>

        {/* Panel de IA y Verificación con Margen y Disclaimer Oficial (Fase 4 & 5) */}
        {mostrarDiagnosticoIA && (
          <div className="mb-6 animate-fade-in">
            <ReefAnalysisCard aquariumData={aquariumAnalysisData} tankId={effectiveTank?.id} />
          </div>
        )}

        {/* Selector de periodo */}
        <div className="flex items-center justify-end gap-1 mb-2" role="group" aria-label={tr('Periodo de la gráfica')}>
          {PERIODS.map(pp => (
            <button
              key={pp.key}
              type="button"
              onClick={() => choosePeriod(pp.key)}
              aria-pressed={periodKey === pp.key}
              className={`min-h-[32px] px-3 rounded-lg text-xs font-bold border transition ${
                periodKey === pp.key
                  ? 'bg-cyan-500/20 border-cyan-400/60 text-cyan-200'
                  : 'bg-slate-900/50 border-slate-700 text-slate-400 hover:text-slate-200'
              }`}
            >
              {tr(pp.label)}
            </button>
          ))}
        </div>

        {/* Gráfica Original */}
        <div className="h-64 sm:h-80 w-full bg-slate-900/50 rounded-xl p-4 border border-slate-800">
          {loading ? (
            <div className="h-full flex items-center justify-center text-slate-400 gap-2">
              <Activity className="w-6 h-6 animate-spin text-cyan-400" />
              <span className="text-xs font-semibold">{tr("Cargando…")}</span>
            </div>
          ) : !chartData ? (
            <div className="h-full flex flex-col items-center justify-center text-slate-400 gap-2">
              <Info className="w-8 h-8 text-slate-500" />
              <p className="text-xs font-semibold">{tr('No hay mediciones registradas para')} {currentParam.name}.</p>
            </div>
          ) : (
            <Line data={chartData} options={chartOptions} />
          )}
        </div>

        {/* Leyenda Explicativa de la Gráfica */}
        <div className="pt-3 border-t border-marine-800 flex flex-wrap items-center justify-between gap-3 text-xs text-slate-400">
          <div className="flex items-center gap-4 flex-wrap">
            <div className="flex items-center gap-1.5">
              <span className="w-3 h-3 rounded-full bg-cyan-400" />
              <span className="text-slate-300 font-semibold">{tr("Medición Real")}</span>
            </div>
            {trend.conclusive && (
              <div className="flex items-center gap-1.5">
                <span className="w-3 h-0.5 border-t-2 border-dashed border-amber-400" />
                <span className="text-slate-300 font-semibold">{tr("Proyección Punteada (+3 días)")}</span>
              </div>
            )}
            {sensorPoints.length > 0 && (
              <div className="flex items-center gap-1.5">
                <span className="w-3 h-0.5 rounded" style={{ backgroundColor: SENSOR_COLOR }} />
                <span className="text-slate-300 font-semibold">{tr("Sensor en vivo")}</span>
              </div>
            )}
            <div className="flex items-center gap-1.5">
              <span className="w-3 h-3 rounded bg-emerald-500/20 border border-emerald-500/40" />
              <span className="text-slate-300 font-semibold">{tr("Ideal")}</span>
            </div>
            {(Number.isFinite(currentParam.okMin) || Number.isFinite(currentParam.okMax)) && (
              <div className="flex items-center gap-1.5">
                <span className="w-3 h-3 rounded bg-amber-500/15 border border-amber-500/40" />
                <span className="text-slate-300 font-semibold">{tr("Aceptable")}</span>
              </div>
            )}
            {visibleEvents.length > 0 && (
              <div className="flex items-center gap-1.5">
                <span className="w-0 h-3 border-l-2 border-dashed" style={{ borderColor: EVENT_COLOR }} />
                <span className="text-slate-300 font-semibold">{tr("Eventos")}</span>
              </div>
            )}
          </div>

          <button
            onClick={() => { loadData(); setSensorTick(n => n + 1); }}
            className="flex items-center gap-1 text-[11px] font-bold text-slate-400 hover:text-cyan-300 transition"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            <span>{tr("Actualizar Gráfica")}</span>
          </button>
        </div>
        {visibleEvents.length > 0 && (
          <div className="pt-3">
            <p className="text-[11px] font-black uppercase tracking-wider text-slate-500 mb-1.5">{tr("Eventos en este periodo")}</p>
            <ul className="flex flex-col gap-1 max-h-32 overflow-y-auto pr-1">
              {[...visibleEvents].reverse().map(e => (
                <li key={e.id} className="text-xs text-slate-300 flex gap-2">
                  <span className="text-slate-500 tabular-nums shrink-0">{fmtDay(e.x)} {fmtTime(e.x)}</span>
                  <span className="shrink-0">{e.icon}</span>
                  <span className="truncate">{e.title}</span>
                </li>
              ))}
            </ul>
          </div>
        )}
        {sensorPoints.length > 0 && (
          <p className="pt-2 text-[11px] text-slate-500 font-semibold">
            {tr("La tendencia y la proyección usan solo tus mediciones manuales; el sensor se muestra aparte como referencia.")}
          </p>
        )}
      </div>
    </div>
  );
}
