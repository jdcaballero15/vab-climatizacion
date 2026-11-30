import type { UseMutationResult } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

// Con signo, coma o punto y hasta dos decimales. El rango lo revisa toPercent.
const PERCENT = /^-?\d{1,4}([.,]\d{1,2})?$/;

/** Porcentaje escrito ("-5,5") como lo espera la API ("-5.5"), o null si no vale. */
function toPercent(text: string): string | null {
  const clean = text.trim();
  if (!PERCENT.test(clean)) {
    return null;
  }
  const value = Number(clean.replace(",", "."));
  return value !== 0 && value > -100 && value <= 1000 ? clean.replace(",", ".") : null;
}

interface PriceAdjustmentFormProps {
  /** Toda la lista, sin filtros: el aumento se aplica a toda. */
  items: { is_active: boolean; list_price: string }[];
  adjust: UseMutationResult<number, Error, string>;
  /** Por ejemplo "material", "materiales", "los", "materiales activos". */
  noun: { one: string; many: string; article: string; activeMany: string };
}

/**
 * Aumento (o baja) de toda la lista en un solo paso (E02-11, E02-12). Pide confirmar antes,
 * con la cantidad que va a cambiar: no hay deshacer.
 */
export function PriceAdjustmentForm({ items, adjust, noun }: PriceAdjustmentFormProps) {
  const [text, setText] = useState("");
  const [percent, setPercent] = useState<string | null>(null);
  const [invalid, setInvalid] = useState(false);
  // Los desactivados y los que están en $0 no cambian: es la misma regla que la API.
  const affected = items.filter((item) => item.is_active && Number(item.list_price) > 0).length;

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const value = toPercent(text);
    setInvalid(value === null);
    setPercent(value);
    adjust.reset();
  }

  function handleConfirm() {
    if (percent === null) {
      return;
    }
    adjust.mutate(percent, {
      onSuccess: () => {
        setText("");
        setPercent(null);
      },
    });
  }

  const shown = percent?.replace(".", ",") ?? "";
  return (
    <div className="parts__adjust">
      <form className="parts__adjust-form" onSubmit={handleSubmit}>
        <label>
          Aumento en bloque (%){" "}
          <input
            inputMode="decimal"
            placeholder="10"
            value={text}
            onChange={(event) => {
              setText(event.target.value);
              setPercent(null);
            }}
          />
        </label>
        <button type="submit" disabled={adjust.isPending}>
          Aplicar a toda la lista
        </button>
      </form>
      <p className="muted">
        Cambia el precio de {noun.article} {noun.activeMany}. Lo que está en $0 no se toca. Para
        bajar, poné el porcentaje con signo menos.
      </p>
      {invalid && (
        <p className="catalog__error" role="alert">
          Revisá el porcentaje: un número distinto de cero, mayor que -100 y hasta 1000, con hasta
          dos decimales.
        </p>
      )}
      {percent !== null && affected === 0 && (
        <p role="status">No hay {noun.activeMany} con precio para cambiar.</p>
      )}
      {percent !== null && affected > 0 && (
        <div className="parts__adjust-confirm" role="group" aria-label="Confirmar aumento">
          <p>
            Vas a {Number(percent) > 0 ? "subir" : "bajar"} un {shown.replace("-", "")}% el precio
            de {affected} {affected === 1 ? noun.one : noun.many}. No se puede deshacer, pero las
            órdenes ya aprobadas conservan su precio.
          </p>
          <button
            type="button"
            className="btn--primary"
            disabled={adjust.isPending}
            onClick={handleConfirm}
          >
            Confirmar
          </button>{" "}
          <button type="button" disabled={adjust.isPending} onClick={() => setPercent(null)}>
            Cancelar
          </button>
        </div>
      )}
      {adjust.isSuccess && (
        <p role="status">
          Listo: se actualizó el precio de {adjust.data} {adjust.data === 1 ? noun.one : noun.many}.
        </p>
      )}
      {adjust.isError && (
        <p className="catalog__error" role="alert">
          No se pudo aplicar el aumento.
        </p>
      )}
    </div>
  );
}
