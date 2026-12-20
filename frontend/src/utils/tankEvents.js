// Categorías de la bitácora del acuario (deben coincidir con EVENT_CATEGORIES del backend)
export const EVENT_ICONS = {
  water: '💧', note: '📝', livestock: '🐠', dosing: '🧪', feeding: '🍤',
  equipment: '🔧', treatment: '💊', other: '•',
};

export const EVENT_CATEGORIES = [
  { id: 'note', label: 'Nota' },
  { id: 'dosing', label: 'Dosificación' },
  { id: 'feeding', label: 'Alimentación' },
  { id: 'equipment', label: 'Equipo' },
  { id: 'treatment', label: 'Tratamiento' },
  { id: 'water', label: 'Agua / reposición' },
  { id: 'livestock', label: 'Habitantes' },
  { id: 'other', label: 'Otro' },
];

export const INHABITANT_KINDS = [
  { id: 'fish', label: 'Pez', icon: '🐠' },
  { id: 'coral', label: 'Coral', icon: '🪸' },
  { id: 'invertebrate', label: 'Invertebrado', icon: '🦐' },
  { id: 'plant', label: 'Planta', icon: '🌿' },
  { id: 'other', label: 'Otro', icon: '•' },
];
