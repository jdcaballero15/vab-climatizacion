import { useState, type FormEvent } from "react";

import type { ClientSummary } from "../clients/types";
import { useSites } from "../clients/useClients";
import { templateLabel } from "../maintenance/labels";
import { useMaintenanceTemplates } from "../maintenance/useChecklist";
import { useWorkTypes } from "../work-types/useWorkTypes";
import { ClientPicker } from "./ClientPicker";
import { EquipmentSelect } from "./EquipmentSelect";
import { activeSites, EMPTY_ORDER, missingFields, type OrderFormValues } from "./formValues";
import { CHANNEL_LABELS } from "./labels";
import { SitePicker } from "./SitePicker";
import type { OrderKind, OrderChannel } from "./types";
import { useCreateOrder } from "./useOrders";

/** Alta de una orden a partir del pedido de un cliente. Queda Pendiente. */
export function OrderForm() {
  const [client, setClient] = useState<ClientSummary | null>(null);
  const [draft, setDraft] = useState<OrderFormValues>(EMPTY_ORDER);
  const [missing, setMissing] = useState<string | null>(null);
  const [created, setCreated] = useState<number | null>(null);
  const sites = useSites(client?.id ?? "", { enabled: client !== null });
  const workTypes = useWorkTypes(false);
  const templates = useMaintenanceTemplates();
  const createOrder = useCreateOrder();
  const active = activeSites(sites.data);
  // Con un solo domicilio activo se usa ese; con varios, el elegido (sin valor por defecto).
  const values: OrderFormValues = {
    ...draft,
    clientId: client?.id ?? null,
    siteId: active.length === 1 ? active[0].id : draft.siteId,
  };
  const set = (changes: Partial<OrderFormValues>) => setDraft({ ...draft, ...changes });

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const problem = missingFields(values);
    setMissing(problem);
    if (problem || !values.clientId || !values.channel) {
      return;
    }
    createOrder.mutate(
      {
        client_id: values.clientId,
        client_site_id: values.siteId,
        work_type_id: values.workTypeId,
        channel: values.channel,
        description: values.description,
        requester_name: values.requesterName || null,
        requester_area: values.requesterArea || null,
        equipment_id: values.equipmentId || null,
        kind: values.kind,
        maintenance_template_id:
          values.kind === "on_site" && values.maintenanceTemplateId
            ? values.maintenanceTemplateId
            : null,
      },
      {
        onSuccess: (orden) => {
          setCreated(orden.number);
          setClient(null);
          setDraft(EMPTY_ORDER);
        },
      },
    );
  }

  return (
    <section className="orders__new" aria-label="Nueva orden">
      <h3>Nueva orden</h3>
      {created !== null && <p role="status">Orden N° {created} creada.</p>}

      <ClientPicker
        selected={client}
        onSelect={(elegido) => {
          setClient(elegido);
          set({ siteId: "", equipmentId: "" });
          setCreated(null);
        }}
      />
      {client && (
        <SitePicker
          clientId={client.id}
          sites={sites}
          value={values.siteId}
          // El equipo es del domicilio: al cambiarlo, se vuelve a elegir (E04-12).
          onChange={(siteId) => set({ siteId, equipmentId: "" })}
        />
      )}

      <form className="clients__form" onSubmit={handleSubmit} aria-label="Datos del pedido">
        {client && values.siteId && (
          <EquipmentSelect
            id="order-equipment"
            clientId={client.id}
            siteId={values.siteId}
            value={values.equipmentId}
            onChange={(equipmentId) => set({ equipmentId })}
          />
        )}
        <label htmlFor="order-work-type">Tipo de trabajo</label>
        <select
          id="order-work-type"
          value={values.workTypeId}
          onChange={(event) => set({ workTypeId: event.target.value })}
        >
          <option value="">Elegí un tipo</option>
          {(workTypes.data ?? []).map((type) => (
            <option key={type.id} value={type.id}>
              {type.name}
            </option>
          ))}
        </select>
        <label htmlFor="order-kind">Tipo de orden</label>
        <select
          id="order-kind"
          value={values.kind}
          onChange={(event) => set({ kind: event.target.value as OrderKind })}
        >
          <option value="on_site">En el lugar</option>
          <option value="workshop">Taller: retiro, galpón y devolución</option>
        </select>
        {values.kind === "on_site" && (
          <>
            <label htmlFor="order-maintenance">Checklist de mantenimiento</label>
            <select
              id="order-maintenance"
              value={values.maintenanceTemplateId}
              onChange={(event) => set({ maintenanceTemplateId: event.target.value })}
            >
              <option value="">Sin checklist</option>
              {(templates.data ?? []).map((template) => (
                <option key={template.id} value={template.id}>
                  {templateLabel(template.name)}
                </option>
              ))}
            </select>
          </>
        )}
        <label htmlFor="order-channel">Canal</label>
        <select
          id="order-channel"
          value={values.channel}
          onChange={(event) => set({ channel: event.target.value as OrderChannel | "" })}
        >
          <option value="">Por dónde llegó el pedido</option>
          {Object.entries(CHANNEL_LABELS).map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>
        <label htmlFor="order-description">Descripción del pedido</label>
        <textarea
          id="order-description"
          value={values.description}
          onChange={(event) => set({ description: event.target.value })}
          placeholder="Qué pasa y qué pide el cliente"
          maxLength={2000}
        />
        <label htmlFor="order-requester-name">Quién pidió</label>
        <input
          id="order-requester-name"
          value={values.requesterName}
          onChange={(event) => set({ requesterName: event.target.value })}
          placeholder="Nombre y cargo (opcional)"
          maxLength={255}
        />
        <label htmlFor="order-requester-area">Dónde</label>
        <input
          id="order-requester-area"
          value={values.requesterArea}
          onChange={(event) => set({ requesterArea: event.target.value })}
          placeholder="Sector, piso o ala (opcional)"
          maxLength={255}
        />
        {missing && (
          <p className="clients__error" role="alert">
            {missing}
          </p>
        )}
        {createOrder.isError && (
          <p className="clients__error" role="alert">
            {createOrder.error.message}
          </p>
        )}
        <button type="submit" disabled={createOrder.isPending}>
          Crear orden
        </button>
      </form>
    </section>
  );
}
