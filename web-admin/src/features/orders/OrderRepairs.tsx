import { useState, type FormEvent } from "react";

import { useRepairs } from "../repairs/useRepairs";
import { formatDate, formatMoney } from "./labels";
import type { OrderRepairs as Repairs, RepairLine } from "./types";
import { useAddRepairLine, useOrderRepairs, useRemoveRepairLine } from "./useOrderRepairs";

interface OrderRepairsProps {
  orderId: string;
  orderNumber: number;
  /** Mano de obra cargada a mano: con reparaciones con precio, puede cobrarse dos veces. */
  laborAmount: string;
  /** Cancelada, facturada o cobrada: la API ya no deja corregirla. */
  locked?: boolean;
}

/**
 * Reparaciones de la orden con su precio de lista y el total (E04-16). Hasta aprobarla,
 * administración las saca o agrega una de la falla de cada visita; al aprobar el precio
 * queda fijo, como los materiales.
 */
export function OrderRepairs({
  orderId,
  orderNumber,
  laborAmount,
  locked = false,
}: OrderRepairsProps) {
  const repairs = useOrderRepairs(orderId);

  if (repairs.isLoading) {
    return <p>Cargando reparaciones…</p>;
  }
  if (repairs.isError || !repairs.data) {
    return <p role="alert">No se pudieron cargar las reparaciones.</p>;
  }
  const { approved, lines, others, total } = repairs.data;
  const editable = !approved && !locked;
  // Decisión del 2026-11-30: no se descuenta nada solo; se avisa para que lo revisen.
  const doubleCharge = editable && Number(laborAmount) > 0 && Number(total) > 0;

  return (
    <section
      className="order-materials order-materials--embedded"
      aria-label={`Reparaciones de la orden N° ${orderNumber}`}
    >
      <h5>Reparaciones</h5>
      {lines.length === 0 && others.length === 0 ? (
        <p className="muted">La escuadrilla no cargó reparaciones.</p>
      ) : (
        <div className="order-materials__wrap">
          <table
            className="order-materials__table"
            aria-label={`Reparaciones de la orden N° ${orderNumber}`}
          >
            <thead>
              <tr>
                <th scope="col">Reparación</th>
                <th scope="col">Precio</th>
                {editable && <th scope="col">Acciones</th>}
              </tr>
            </thead>
            <tbody>
              {lines.map((line) => (
                <RepairRow key={line.id} orderId={orderId} line={line} editable={editable} />
              ))}
              {others.map((other) => (
                <tr key={`${other.closure_id}-other`} className="order-materials__other">
                  <th scope="row">
                    <span className="badge badge--other">Otro</span> {other.text}
                    <span className="order-materials__visit">
                      Visita del {formatDate(other.visit_closed_at)}
                    </span>
                  </th>
                  <td>Sin precio</td>
                  {editable && <td />}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
      <p className="order-materials__total">
        Total reparaciones: <strong>{formatMoney(total)}</strong>
      </p>
      {doubleCharge && (
        <p className="order-materials__warning">
          Esta orden tiene mano de obra cargada a mano y reparaciones con precio: revisá que no se
          cobre dos veces.
        </p>
      )}
      {editable && repairs.data.visits.length > 0 && (
        <AddRepairForm orderId={orderId} repairs={repairs.data} />
      )}
    </section>
  );
}

function RepairRow({
  orderId,
  line,
  editable,
}: {
  orderId: string;
  line: RepairLine;
  editable: boolean;
}) {
  const remove = useRemoveRepairLine(orderId, line.id);
  return (
    <tr>
      <th scope="row">
        {line.name}
        <span className="order-materials__visit">
          Visita del {formatDate(line.visit_closed_at)}
        </span>
      </th>
      <td>{formatMoney(line.unit_price)}</td>
      {editable && (
        <td>
          <div className="order-materials__actions">
            <button
              type="button"
              aria-label={`Sacar ${line.name} de la visita del ${formatDate(line.visit_closed_at)}`}
              disabled={remove.isPending}
              onClick={() => remove.mutate()}
            >
              Sacar
            </button>
          </div>
          {remove.isError && (
            <p className="clients__error" role="alert">
              {remove.error.message}
            </p>
          )}
        </td>
      )}
    </tr>
  );
}

/** Agrega una reparación de la lista a una visita: solo las de su falla que no estén ya. */
function AddRepairForm({ orderId, repairs }: { orderId: string; repairs: Repairs }) {
  const add = useAddRepairLine(orderId);
  const [closureId, setClosureId] = useState("");
  const [repairId, setRepairId] = useState("");
  const visit = repairs.visits.find((item) => item.closure_id === closureId);
  const options = useRepairs(null, visit?.failure_id ?? null, false);
  const taken = new Set(
    repairs.lines.filter((line) => line.closure_id === closureId).map((line) => line.repair_id),
  );
  const available = visit ? (options.data ?? []).filter((repair) => !taken.has(repair.id)) : [];

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!closureId || !repairId) {
      return;
    }
    add.mutate(
      { closure_id: closureId, repair_id: repairId },
      { onSuccess: () => setRepairId("") },
    );
  }

  return (
    <form className="order-materials__add" onSubmit={handleSubmit}>
      <label>
        Visita{" "}
        <select
          value={closureId}
          onChange={(event) => {
            setClosureId(event.target.value);
            setRepairId("");
          }}
        >
          <option value="">Elegí la visita</option>
          {repairs.visits.map((item) => (
            <option key={item.closure_id} value={item.closure_id}>
              {formatDate(item.visit_closed_at)} · {item.failure_name}
            </option>
          ))}
        </select>
      </label>
      <label>
        Reparación{" "}
        <select
          value={repairId}
          disabled={!visit}
          onChange={(event) => setRepairId(event.target.value)}
        >
          <option value="">{visit ? "Elegí la reparación" : "Elegí primero la visita"}</option>
          {available.map((repair) => (
            <option key={repair.id} value={repair.id}>
              {repair.name}
            </option>
          ))}
        </select>
      </label>
      <button type="submit" disabled={add.isPending || !closureId || !repairId}>
        Agregar reparación
      </button>
      {add.isError && (
        <p className="clients__error" role="alert">
          {add.error.message}
        </p>
      )}
    </form>
  );
}
