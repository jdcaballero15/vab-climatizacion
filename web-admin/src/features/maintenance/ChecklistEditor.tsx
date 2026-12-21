import { useState } from "react";

import { CatalogItem } from "../catalogs/CatalogItem";
import { NewNameForm } from "../catalogs/NewNameForm";
import { templateLabel } from "./labels";
import type { CheckStep } from "./types";
import {
  useCheckSteps,
  useCreateCheckStep,
  useMaintenanceTemplates,
  useReorderCheckSteps,
  useUpdateCheckStep,
} from "./useChecklist";

const NAME_TAKEN = "Ya hay un paso con ese nombre en esta lista (puede estar desactivado).";

/**
 * Checklists de mantenimiento (E07-01), uno por tipo (E07-10). Los tipos salen de la base
 * (E07-11): uno nuevo aparece como pestaña sin tocar código. La escuadrilla marca cada ítem
 * OK, Con falla o No aplica. Cada orden se lleva los pasos activos de su tipo al crearse;
 * cambiarlos acá no toca las ya creadas.
 */
export function ChecklistEditor() {
  const templates = useMaintenanceTemplates();
  const [selected, setSelected] = useState("");
  const templateId = selected || templates.data?.[0]?.id || "";
  const [showInactive, setShowInactive] = useState(false);
  const steps = useCheckSteps(templateId, showInactive);
  const create = useCreateCheckStep(templateId);
  const reorder = useReorderCheckSteps(templateId);
  const active = steps.data?.filter((step) => step.is_active) ?? [];

  function move(stepId: string, offset: -1 | 1) {
    const ids = active.map((step) => step.id);
    const from = ids.indexOf(stepId);
    const to = from + offset;
    [ids[from], ids[to]] = [ids[to], ids[from]];
    reorder.mutate(ids);
  }

  return (
    <section className="catalog" aria-label="Checklist de mantenimiento">
      <h2>Checklist de mantenimiento</h2>
      <p className="muted">
        Los ítems que la escuadrilla marca OK, Con falla o No aplica en cada visita. Los cambios
        valen para las órdenes que se creen desde ahora.
      </p>
      {templates.isError && <p role="alert">No se pudieron cargar los tipos de mantenimiento.</p>}
      <div className="tabs" role="tablist" aria-label="Tipo de mantenimiento">
        {templates.data?.map((item) => (
          <button
            key={item.id}
            type="button"
            role="tab"
            id={`checklist-tab-${item.id}`}
            aria-selected={templateId === item.id}
            aria-controls="checklist-tab-panel"
            className={`tabs__tab${templateId === item.id ? " active" : ""}`}
            onClick={() => {
              // Un error de la otra lista no corresponde a esta.
              create.reset();
              reorder.reset();
              setSelected(item.id);
            }}
          >
            {templateLabel(item.name)}
          </button>
        ))}
      </div>
      <div id="checklist-tab-panel" role="tabpanel" aria-labelledby={`checklist-tab-${templateId}`}>
        <NewNameForm
          key={templateId}
          label="Paso nuevo"
          submitLabel="Agregar paso"
          isPending={create.isPending}
          error={create.error}
          nameTakenMessage={NAME_TAKEN}
          onCreate={(name, reset) => create.mutate(name, { onSuccess: reset })}
        />
        <label className="catalog__toggle">
          <input
            type="checkbox"
            checked={showInactive}
            onChange={(event) => setShowInactive(event.target.checked)}
          />
          Ver también los desactivados
        </label>
        {steps.isLoading && <p>Cargando el checklist…</p>}
        {steps.isError && <p role="alert">No se pudo cargar el checklist.</p>}
        {reorder.isError && <p role="alert">{reorder.error.message}</p>}
        {steps.data?.length === 0 && <p>Sin pasos: las visitas se cierran sin checklist.</p>}
        <ol className="catalog__list" aria-label="Pasos del checklist">
          {steps.data?.map((step) => {
            const index = active.indexOf(step);
            return (
              <StepItem
                key={step.id}
                step={step}
                canMoveUp={index > 0}
                canMoveDown={index >= 0 && index < active.length - 1}
                moving={reorder.isPending}
                onMove={(offset) => move(step.id, offset)}
              />
            );
          })}
        </ol>
      </div>
    </section>
  );
}

interface StepItemProps {
  step: CheckStep;
  canMoveUp: boolean;
  canMoveDown: boolean;
  moving: boolean;
  onMove: (offset: -1 | 1) => void;
}

function StepItem({ step, canMoveUp, canMoveDown, moving, onMove }: StepItemProps) {
  const update = useUpdateCheckStep(step.id);
  return (
    <CatalogItem
      name={step.name}
      isActive={step.is_active}
      isPending={update.isPending}
      error={update.error}
      nameTakenMessage={NAME_TAKEN}
      onSave={(changes) => update.mutate(changes)}
    >
      {step.is_active && (
        <div className="users__actions">
          <button
            type="button"
            aria-label={`Subir ${step.name}`}
            disabled={!canMoveUp || moving}
            onClick={() => onMove(-1)}
          >
            Subir
          </button>
          <button
            type="button"
            aria-label={`Bajar ${step.name}`}
            disabled={!canMoveDown || moving}
            onClick={() => onMove(1)}
          >
            Bajar
          </button>
        </div>
      )}
    </CatalogItem>
  );
}
