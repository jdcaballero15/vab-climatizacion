import { useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { PageHeader } from "../../app/PageHeader";
import { NameTakenError } from "../catalogs/errors";
import { PriceAdjustmentForm } from "../catalogs/PriceAdjustmentForm";
import { PriceField } from "../catalogs/PriceField";
import { findSimilar, matchesSearch } from "./similar";
import type { Part } from "./types";
import {
  useAdjustPrices,
  useCreatePart,
  useParts,
  useSetPartPrice,
  useUpdatePart,
} from "./useParts";

const UNIT_SUGGESTIONS = ["unidad", "kg", "metro", "litro"];
const NAME_TAKEN = "Ya existe un material con ese nombre (puede estar desactivado).";

/**
 * Lista de materiales que eligen las escuadrillas y su precio de lista (E02-05, E02-06).
 * Cada precio nuevo queda guardado con fecha; las órdenes aprobadas conservan el suyo.
 */
export function PartsPage() {
  const [showInactive, setShowInactive] = useState(false);
  // El tablero manda acá con ?buscar=<material> para cargarle el precio.
  const [params] = useSearchParams();
  const [search, setSearch] = useState(params.get("buscar") ?? "");
  const parts = useParts(showInactive);
  const adjustPrices = useAdjustPrices();
  const visible = (parts.data ?? []).filter((part) => matchesSearch(part.name, search));

  return (
    <section className="catalog">
      <PageHeader
        eyebrow="Catálogos"
        title="Materiales y precios"
        subtitle="Los materiales que eligen las escuadrillas al cerrar. Los precios los ve solo administración."
      />

      <NewPartForm existing={parts.data ?? []} />

      {parts.data && (
        <PriceAdjustmentForm
          items={parts.data}
          adjust={adjustPrices}
          noun={{
            one: "material",
            many: "materiales",
            article: "los",
            activeMany: "materiales activos",
          }}
        />
      )}

      <div className="parts__filters">
        <input
          aria-label="Buscar material"
          placeholder="Buscar material"
          value={search}
          onChange={(event) => setSearch(event.target.value)}
        />
        <label className="catalog__toggle">
          <input
            type="checkbox"
            checked={showInactive}
            onChange={(event) => setShowInactive(event.target.checked)}
          />
          Mostrar desactivados
        </label>
      </div>

      {parts.isLoading && <p>Cargando materiales…</p>}
      {parts.isError && <p role="alert">No se pudieron cargar los materiales.</p>}
      {parts.data && visible.length === 0 && <p>No hay materiales para mostrar.</p>}
      {visible.length > 0 && (
        <div className="parts__table-wrap">
          <table className="parts__table">
            <thead>
              <tr>
                <th scope="col">Material</th>
                <th scope="col">Unidad</th>
                <th scope="col">Precio ($)</th>
                <th scope="col">Estado</th>
              </tr>
            </thead>
            <tbody>
              {visible.map((part) => (
                <PartRow key={part.id} part={part} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

function NewPartForm({ existing }: { existing: Part[] }) {
  const create = useCreatePart();
  const [name, setName] = useState("");
  const [unit, setUnit] = useState("");
  const similar = findSimilar(name, existing);

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    create.mutate(
      { name, unit: unit.trim() || "unidad" },
      {
        onSuccess: () => {
          setName("");
          setUnit("");
        },
      },
    );
  }

  return (
    <form className="catalog__new parts__new" onSubmit={handleSubmit}>
      <input
        aria-label="Nuevo material"
        placeholder="Nuevo material"
        value={name}
        onChange={(event) => setName(event.target.value)}
        required
      />
      <input
        aria-label="Unidad"
        placeholder="unidad"
        list="part-units"
        value={unit}
        maxLength={20}
        onChange={(event) => setUnit(event.target.value)}
      />
      <datalist id="part-units">
        {UNIT_SUGGESTIONS.map((suggestion) => (
          <option key={suggestion} value={suggestion} />
        ))}
      </datalist>
      <button type="submit" disabled={create.isPending}>
        Agregar material
      </button>
      {similar && (
        <p className="muted parts__similar">
          Ya hay uno parecido: {similar.name}. Si es otro material, guardalo igual.
        </p>
      )}
      {create.error && (
        <p className="catalog__error" role="alert">
          {create.error instanceof NameTakenError ? NAME_TAKEN : "No se pudo guardar."}
        </p>
      )}
    </form>
  );
}

function PartRow({ part }: { part: Part }) {
  const update = useUpdatePart(part.id);
  const setPrice = useSetPartPrice(part.id);
  const [editing, setEditing] = useState(false);
  const [name, setName] = useState(part.name);
  const [unit, setUnit] = useState(part.unit);
  const [invalid, setInvalid] = useState<string | null>(null);

  function startEditing() {
    setName(part.name);
    setUnit(part.unit);
    setInvalid(null);
    update.reset();
    setEditing(true);
  }

  // Cambia el nombre en todas las órdenes y el stock: apuntan al material, no copian el texto.
  function save() {
    if (!name.trim()) {
      setInvalid("Escribí el nombre del material.");
      return;
    }
    setInvalid(null);
    update.mutate(
      { name: name.trim(), unit: unit.trim() || "unidad" },
      { onSuccess: () => setEditing(false) },
    );
  }

  if (editing) {
    const error =
      invalid ??
      (update.error
        ? update.error instanceof NameTakenError
          ? NAME_TAKEN
          : "No se pudo guardar."
        : null);
    return (
      <tr className={part.is_active ? undefined : "catalog__inactive"}>
        <th scope="row">
          <input
            aria-label={`Nombre de ${part.name}`}
            value={name}
            maxLength={255}
            onChange={(event) => setName(event.target.value)}
          />
          {error && (
            <p className="catalog__error" role="alert">
              {error}
            </p>
          )}
        </th>
        <td>
          <input
            aria-label={`Unidad de ${part.name}`}
            list="part-units"
            value={unit}
            maxLength={20}
            onChange={(event) => setUnit(event.target.value)}
          />
        </td>
        <td>
          <PriceField
            name={part.name}
            listPrice={part.list_price}
            updatedAt={part.price_updated_at}
            setPrice={setPrice}
          />
        </td>
        <td>
          <button type="button" className="btn--primary" disabled={update.isPending} onClick={save}>
            Guardar
          </button>
          <button type="button" disabled={update.isPending} onClick={() => setEditing(false)}>
            Cancelar
          </button>
        </td>
      </tr>
    );
  }

  return (
    <tr className={part.is_active ? undefined : "catalog__inactive"}>
      <th scope="row">{part.name}</th>
      <td>{part.unit}</td>
      <td>
        <PriceField
          name={part.name}
          listPrice={part.list_price}
          updatedAt={part.price_updated_at}
          setPrice={setPrice}
        />
      </td>
      <td>
        <button type="button" onClick={startEditing}>
          Editar
        </button>
        <button
          type="button"
          disabled={update.isPending}
          onClick={() => update.mutate({ is_active: !part.is_active })}
        >
          {part.is_active ? "Desactivar" : "Reactivar"}
        </button>
      </td>
    </tr>
  );
}
