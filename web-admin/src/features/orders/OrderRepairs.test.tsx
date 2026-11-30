import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import { OrderRepairs } from "./OrderRepairs";
import type { OrderRepairs as Repairs } from "./types";

const VISITA = {
  closure_id: "c1",
  visit_closed_at: "2026-10-28T15:00:00Z",
  failure_id: "f1",
  failure_name: "Falla del sistema de gas",
};
const CARGA = {
  id: "l1",
  repair_id: "r1",
  name: "Carga de gas",
  closure_id: "c1",
  visit_closed_at: "2026-10-28T15:00:00Z",
  unit_price: "1000.00",
  added_by_name: "Celular 1",
};
const REPARACIONES: Repairs = {
  approved: false,
  visits: [VISITA],
  lines: [CARGA],
  others: [
    { closure_id: "c1", visit_closed_at: "2026-10-28T15:00:00Z", text: "Ajuste de paletas" },
  ],
  total: "1000.00",
};
const SOLDAR = {
  id: "r2",
  failure_id: "f1",
  equipment_type_id: null,
  name: "Soldar virola",
  is_active: true,
  list_price: "500.00",
  price_updated_at: "2026-11-30T13:00:00Z",
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

interface Call {
  method: string;
  path: string;
  query: string;
  body: unknown;
}

function stubApi(repairs: Repairs = REPARACIONES) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const text = request.method === "GET" ? "" : await request.clone().text();
      calls.push({
        method: request.method,
        path: url.pathname,
        query: url.search,
        body: text ? JSON.parse(text) : null,
      });
      if (url.pathname.endsWith("/admin/repairs")) {
        return json([{ ...SOLDAR, id: "r1", name: "Carga de gas" }, SOLDAR]);
      }
      return json(
        repairs,
        request.method === "POST" && url.pathname.endsWith("/repairs") ? 201 : 200,
      );
    }),
  );
  return calls;
}

function renderRepairs(laborAmount = "0.00", locked = false) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <OrderRepairs orderId="o3" orderNumber={3} laborAmount={laborAmount} locked={locked} />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("OrderRepairs", () => {
  // E04-16, criterios 1 y 4.
  it("muestra cada reparación con su visita y precio, el Otro sin precio y el total", async () => {
    stubApi();
    renderRepairs();

    const tabla = await screen.findByRole("table", { name: "Reparaciones de la orden N° 3" });
    const carga = within(tabla).getByRole("row", { name: /Carga de gas/ });
    expect(within(carga).getByText(/28\/10\/2026/)).toBeInTheDocument();
    expect(within(carga).getByText(/1\.000,00/)).toBeInTheDocument();
    const otro = within(tabla).getByRole("row", { name: /Ajuste de paletas/ });
    expect(within(otro).getByText("Otro")).toBeInTheDocument();
    expect(within(otro).getByText("Sin precio")).toBeInTheDocument();
    expect(screen.getByText(/Total reparaciones/)).toHaveTextContent(/1\.000,00/);
  });

  // E04-16, criterio 8.
  it("saca una reparación", async () => {
    const calls = stubApi();
    renderRepairs();
    const user = userEvent.setup();

    await user.click(
      await screen.findByRole("button", { name: "Sacar Carga de gas de la visita del 28/10/2026" }),
    );

    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: "POST",
          path: "/api/admin/orders/o3/repairs/l1/removal",
        }),
      ),
    );
  });

  it("agrega una reparación de la falla de la visita elegida", async () => {
    const calls = stubApi();
    renderRepairs();
    const user = userEvent.setup();

    const visita = await screen.findByLabelText("Visita");
    await user.selectOptions(visita, "c1");
    const reparacion = await screen.findByRole("option", { name: "Soldar virola" });
    await user.selectOptions(screen.getByLabelText("Reparación"), reparacion);
    await user.click(screen.getByRole("button", { name: "Agregar reparación" }));

    expect(calls).toContainEqual(
      expect.objectContaining({
        path: "/api/admin/repairs",
        query: expect.stringContaining("failure_id=f1"),
      }),
    );
    // La que ya está en esa visita no se ofrece.
    expect(screen.queryByRole("option", { name: "Carga de gas" })).not.toBeInTheDocument();
    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: "POST",
          path: "/api/admin/orders/o3/repairs",
          body: { closure_id: "c1", repair_id: "r2" },
        }),
      ),
    );
  });

  it("aprobada no se edita", async () => {
    stubApi({ ...REPARACIONES, approved: true });
    renderRepairs();

    await screen.findByRole("table", { name: "Reparaciones de la orden N° 3" });
    expect(screen.queryByRole("button", { name: /Sacar/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Visita")).not.toBeInTheDocument();
  });

  it("cancelada sin aprobar no se edita ni avisa doble cobro", async () => {
    stubApi();
    renderRepairs("20000.00", true);

    await screen.findByRole("table", { name: "Reparaciones de la orden N° 3" });
    expect(screen.queryByRole("button", { name: /Sacar/ })).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Visita")).not.toBeInTheDocument();
    expect(screen.queryByText(/se cobre dos veces/)).not.toBeInTheDocument();
  });

  // Decisión del 2026-11-30, opción A.
  it("avisa si hay mano de obra a mano y reparaciones con precio", async () => {
    stubApi();
    renderRepairs("20000.00");

    expect(
      await screen.findByText(
        "Esta orden tiene mano de obra cargada a mano y reparaciones con precio: revisá que no se cobre dos veces.",
      ),
    ).toBeInTheDocument();
  });

  it("sin mano de obra no avisa", async () => {
    stubApi();
    renderRepairs("0.00");

    await screen.findByRole("table", { name: "Reparaciones de la orden N° 3" });
    expect(screen.queryByText(/se cobre dos veces/)).not.toBeInTheDocument();
  });
});
