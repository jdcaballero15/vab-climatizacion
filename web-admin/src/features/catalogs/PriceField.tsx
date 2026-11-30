import type { UseMutationResult } from "@tanstack/react-query";
import { useState, type FormEvent } from "react";

import { formatDateTime, toAmount } from "../orders/labels";

interface PriceFieldProps {
  /** Nombre del material o la reparación, para el campo accesible. */
  name: string;
  listPrice: string;
  updatedAt: string;
  /** Recibe el precio con punto decimal, como lo espera la API ("1800.5"). */
  setPrice: UseMutationResult<unknown, Error, string>;
}

/** Precio de lista editable en la fila, con la fecha del último cambio (E02-06, E02-12). */
export function PriceField({ name, listPrice, updatedAt, setPrice }: PriceFieldProps) {
  const [price, setPriceText] = useState(listPrice.replace(".", ","));
  const [invalid, setInvalid] = useState(false);
  // Si el precio cambia desde afuera (aumento en bloque), el campo muestra el nuevo.
  const [shownPrice, setShownPrice] = useState(listPrice);
  if (shownPrice !== listPrice) {
    setShownPrice(listPrice);
    setPriceText(listPrice.replace(".", ","));
  }

  function handleSave(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const amount = toAmount(price);
    setInvalid(amount === null);
    if (amount !== null) {
      setPrice.mutate(amount);
    }
  }

  return (
    <>
      <form className="parts__price" onSubmit={handleSave}>
        <input
          aria-label={`Precio de ${name}`}
          inputMode="decimal"
          value={price}
          onChange={(event) => setPriceText(event.target.value)}
        />
        <button type="submit" disabled={setPrice.isPending}>
          Guardar precio
        </button>
      </form>
      {invalid && (
        <p className="catalog__error" role="alert">
          Revisá el precio: solo números, con hasta dos decimales.
        </p>
      )}
      {setPrice.isSuccess && !invalid && <p role="status">Precio guardado.</p>}
      {setPrice.isError && (
        <p className="catalog__error" role="alert">
          No se pudo guardar el precio.
        </p>
      )}
      <p className="muted">Actualizado: {formatDateTime(updatedAt)}</p>
    </>
  );
}
