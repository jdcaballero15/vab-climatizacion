export function everyText(months: number): string {
  return months === 1 ? "Todos los meses" : `Cada ${months} meses`;
}

// Las del prototipo del cliente (2, 3, 4 y 6) más mensual y anual.
export const EVERY_OPTIONS = [1, 2, 3, 4, 6, 12];

export const SKIP_REASONS: Record<string, string> = {
  equipment_deleted: "el equipo o el cliente está dado de baja",
  work_type_inactive: "el tipo de trabajo está desactivado",
};

// E07-11: los tipos de mantenimiento son filas de la base; el anual es el único con
// frecuencia propia al elegirlo.
export const ANNUAL_CODE = "PREV_ANUAL";

/** "Mantenimiento preventivo anual" -> "Preventivo anual", para pestañas y tablas. */
export function templateLabel(name: string): string {
  const short = name.replace(/^mantenimiento\s+/i, "");
  return short.charAt(0).toUpperCase() + short.slice(1);
}
