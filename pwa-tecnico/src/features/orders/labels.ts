import type { components } from "../../api/schema";
import { isOverdue, relativeDay } from "./dates";

type Order = components["schemas"]["OrderTechnicianOut"];

const STATUS_LABELS: Partial<Record<Order["status"], string>> = {
  assigned: "Asignada",
  in_progress: "En curso",
};

export function statusLabel(status: Order["status"]): string {
  return STATUS_LABELS[status] ?? status;
}

/** Fecha prevista relativa a hoy ("Hoy", "Mañana"...), con "Vencida" si ya pasó. */
export function dueLabel(scheduledFor: string, today: string): { text: string; overdue: boolean } {
  const overdue = isOverdue(scheduledFor, today);
  const day = relativeDay(scheduledFor, today);
  return { text: overdue ? `Vencida · ${day}` : day, overdue };
}

type NotDoneReason = components["schemas"]["NotDoneReason"];
type EquipmentCondition = components["schemas"]["EquipmentCondition"];

/** Motivos de "No se pudo hacer", como en el prototipo del cliente (E05-08). */
export const NOT_DONE_REASONS: [NotDoneReason, string][] = [
  ["client_absent", "Cliente ausente o sin acceso"],
  ["missing_part", "Falta repuesto o herramienta"],
  ["beyond_repair", "El equipo no tiene arreglo"],
];

export const EQUIPMENT_CONDITIONS: [EquipmentCondition, string][] = [
  ["working", "Funcionando bien"],
  ["working_with_notes", "Funciona con observaciones"],
  ["not_working", "No funciona"],
];

type NoSignatureReason = components["schemas"]["NoSignatureReason"];

/** Por qué no hay firma del cliente (E05-07, D-011). */
export const NO_SIGNATURE_REASONS: [NoSignatureReason, string][] = [
  ["client_absent", "Cliente ausente"],
  ["refused", "No quiso firmar"],
  ["other", "Otro"],
];

type ClosureOutcome = components["schemas"]["ClosureOutcome"];

const OUTCOME_LABELS: Record<ClosureOutcome, string> = {
  done: "Resuelta",
  needs_revisit: "Requiere otra visita",
  needs_pickup: "Retiro a taller",
  not_done: "No se pudo hacer",
};

/** Resultado de un cierre en "Hechas esta semana" (E05-14). */
export function outcomeLabel(outcome: ClosureOutcome): string {
  return OUTCOME_LABELS[outcome];
}

/** Motivo de "No se pudo hacer", como se eligió al cerrar. */
export function notDoneReasonLabel(reason: NotDoneReason): string {
  return NOT_DONE_REASONS.find(([value]) => value === reason)?.[1] ?? reason;
}

type WorkshopStage = components["schemas"]["WorkshopStage"];

const WORKSHOP_STAGE_LABELS: Record<WorkshopStage, string> = {
  pickup: "Retiro",
  workshop: "Galpón",
  delivery: "Devolución",
};

/** "Taller · Retiro": qué etapa de taller le toca a la escuadrilla (E06). */
export function workshopStageText(stage: WorkshopStage): string {
  return `Taller · ${WORKSHOP_STAGE_LABELS[stage]}`;
}

/** Cómo se dice "terminé" en cada etapa de taller (E06). */
export const STAGE_DONE_LABELS: Record<WorkshopStage, string> = {
  pickup: "Retiro hecho",
  workshop: "Trabajo en el galpón terminado",
  delivery: "Devolución hecha",
};

type OrderEquipment = NonNullable<Order["equipment"]>;

/** "3.000 frigorías · Gas R410A · 220 V", con lo que tenga cargado (E03-10); null si nada. */
export function equipmentTechnical(
  equipment: Pick<OrderEquipment, "capacity_frigorias" | "refrigerant" | "power_supply">,
): string | null {
  const parts = [
    equipment.capacity_frigorias != null &&
      `${equipment.capacity_frigorias.toLocaleString("es-AR")} frigorías`,
    equipment.refrigerant &&
      `Gas ${equipment.refrigerant === "other" ? "otro" : equipment.refrigerant}`,
    equipment.power_supply && `${equipment.power_supply} V`,
  ].filter((part): part is string => Boolean(part));
  return parts.length ? parts.join(" · ") : null;
}

/** "Mantenimiento preventivo anual" -> "Preventivo anual", para titular el checklist. */
export function templateLabel(name: string): string {
  const short = name.replace(/^mantenimiento\s+/i, "");
  return short.charAt(0).toUpperCase() + short.slice(1);
}
