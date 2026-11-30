import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { PartsPage } from "./PartsPage";
import type { Part } from "./types";

const GAS: Part = {
  id: "p1",
  name: "Gas R410A",
  unit: "kg",
  is_active: true,
  list_price: "0.00",
  price_updated_at: "2026-11-02T13:00:00Z",
};
const CANO: Part = {
  id: "p2",
  name: "Caño de cobre 1/4",
  unit: "metro",
  is_active: true,
  list_price: "1500.50",
  price_updated_at: "2026-11-02T13:00:00Z",
};
const VIEJO: Part = { ...GAS, id: "p3", name: "Filtro viejo", is_active: false };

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

function stubApi(handler?: (call: Call) => Response | undefined) {
  const calls: Call[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const url = new URL(request.url);
      const body = request.method === "GET" ? null : await request.clone().json();
      const call = { method: request.method, path: url.pathname, query: url.search, body };
      calls.push(call);
      const custom = handler?.(call);
      if (custom) {
        return custom;
      }
      if (call.method === "GET") {
        const all = call.query.includes("include_inactive=true");
        return json(all ? [CANO, VIEJO, GAS] : [CANO, GAS]);
      }
      return json({ ...GAS, ...(call.body as object) });
    }),
  );
  return calls;
}

function renderPage(path = "/catalogos/materiales") {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[path]}>
        <PartsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function row(name: string) {
  return screen.getByRole("row", { name: new RegExp(name) });
}

afterEach(() => vi.restoreAllMocks());

describe("PartsPage", () => {
  it("lista los materiales con unidad y precio en pesos", async () => {
    stubApi();
    renderPage();

    await screen.findByText("Gas R410A");
    expect(within(row("Gas R410A")).getByText("kg")).toBeInTheDocument();
    expect(within(row("Caño de cobre")).getByLabelText("Precio de Caño de cobre 1/4")).toHaveValue(
      "1500,50",
    );
    expect(screen.queryByText("Filtro viejo")).not.toBeInTheDocument();
  });

  it("guarda un precio nuevo escrito con coma", async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();

    const precio = await screen.findByLabelText("Precio de Gas R410A");
    await user.clear(precio);
    await user.type(precio, "1800,5");
    await user.click(within(row("Gas R410A")).getByRole("button", { name: "Guardar precio" }));

    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: "PUT",
          path: "/api/admin/parts/p1/price",
          body: { list_price: "1800.5" },
        }),
      ),
    );
    expect(await within(row("Gas R410A")).findByText("Precio guardado.")).toBeInTheDocument();
  });

  it("no manda un precio inválido", async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();

    const precio = await screen.findByLabelText("Precio de Gas R410A");
    await user.clear(precio);
    await user.type(precio, "12,345");
    await user.click(within(row("Gas R410A")).getByRole("button", { name: "Guardar precio" }));

    expect(await screen.findByText(/solo números, con hasta dos decimales/)).toBeInTheDocument();
    expect(calls.some((c) => c.method === "PUT")).toBe(false);
  });

  it("da de alta un material con su unidad y avisa si hay uno parecido", async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.type(screen.getByLabelText("Nuevo material"), "Cano de cobre");
    expect(screen.getByText(/Ya hay uno parecido: Caño de cobre 1\/4/)).toBeInTheDocument();
    await user.type(screen.getByLabelText("Unidad"), "metro");
    await user.click(screen.getByRole("button", { name: "Agregar material" }));

    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: "POST",
          path: "/api/admin/parts",
          body: { name: "Cano de cobre", unit: "metro" },
        }),
      ),
    );
  });

  it("muestra el mensaje del nombre repetido", async () => {
    stubApi((call) =>
      call.method === "POST"
        ? json({ detail: { code: "part_name_already_exists" } }, 409)
        : undefined,
    );
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.type(screen.getByLabelText("Nuevo material"), "Gas R410A");
    await user.click(screen.getByRole("button", { name: "Agregar material" }));

    expect(await screen.findByText(/Ya existe un material con ese nombre/)).toBeInTheDocument();
  });

  it("desactiva un material y muestra los desactivados al pedirlo", async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.click(within(row("Gas R410A")).getByRole("button", { name: "Desactivar" }));
    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: "PATCH",
          path: "/api/admin/parts/p1",
          body: { is_active: false },
        }),
      ),
    );

    await user.click(screen.getByLabelText("Mostrar desactivados"));
    expect(await screen.findByText("Filtro viejo")).toBeInTheDocument();
  });

  it("edita el nombre y la unidad de un material", async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.click(within(row("Gas R410A")).getByRole("button", { name: "Editar" }));
    const name = screen.getByLabelText("Nombre de Gas R410A");
    await user.clear(name);
    await user.type(name, "Gas R410A garrafa");
    const unit = screen.getByLabelText("Unidad de Gas R410A");
    await user.clear(unit);
    await user.type(unit, "unidad");
    await user.click(screen.getByRole("button", { name: "Guardar" }));

    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: "PATCH",
          path: "/api/admin/parts/p1",
          body: { name: "Gas R410A garrafa", unit: "unidad" },
        }),
      ),
    );
    await waitFor(() => expect(screen.queryByLabelText("Nombre de Gas R410A")).toBeNull());
  });

  it("al editar no manda un nombre vacío y se puede cancelar", async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.click(within(row("Gas R410A")).getByRole("button", { name: "Editar" }));
    await user.clear(screen.getByLabelText("Nombre de Gas R410A"));
    await user.click(screen.getByRole("button", { name: "Guardar" }));

    expect(await screen.findByText("Escribí el nombre del material.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(screen.queryByLabelText("Nombre de Gas R410A")).toBeNull();
    expect(screen.getByText("Gas R410A")).toBeInTheDocument();
    expect(calls.filter((call) => call.method === "PATCH")).toHaveLength(0);
  });

  it("al editar muestra el mensaje del nombre repetido", async () => {
    stubApi((call) =>
      call.method === "PATCH"
        ? json({ detail: { code: "part_name_already_exists" } }, 409)
        : undefined,
    );
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.click(within(row("Gas R410A")).getByRole("button", { name: "Editar" }));
    const name = screen.getByLabelText("Nombre de Gas R410A");
    await user.clear(name);
    await user.type(name, "Caño de cobre 1/4");
    await user.click(screen.getByRole("button", { name: "Guardar" }));

    expect(await screen.findByText(/Ya existe un material con ese nombre/)).toBeInTheDocument();
  });

  it("filtra por nombre", async () => {
    stubApi();
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.type(screen.getByLabelText("Buscar material"), "caño");

    expect(screen.queryByText("Gas R410A")).not.toBeInTheDocument();
    expect(screen.getByText("Caño de cobre 1/4")).toBeInTheDocument();
  });

  it("llega desde el tablero con el material ya buscado", async () => {
    stubApi();
    renderPage("/catalogos/materiales?buscar=Gas%20R410A");

    expect(await screen.findByText("Gas R410A")).toBeInTheDocument();
    expect(screen.getByLabelText("Buscar material")).toHaveValue("Gas R410A");
    expect(screen.queryByText("Caño de cobre 1/4")).not.toBeInTheDocument();
  });

  it("aplica un aumento en bloque después de confirmar y muestra los precios nuevos", async () => {
    let aumentado = false;
    const calls = stubApi((call) => {
      if (call.method === "POST" && call.path === "/api/admin/parts/price-adjustment") {
        aumentado = true;
        return json({ updated: 1 });
      }
      if (call.method === "GET" && aumentado) {
        return json([{ ...CANO, list_price: "1650.55" }, GAS]);
      }
      return undefined;
    });
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.type(screen.getByLabelText("Aumento en bloque (%)"), "10");
    await user.click(screen.getByRole("button", { name: "Aplicar a toda la lista" }));

    // Gas está en $0: solo cambia el caño.
    const confirmar = screen.getByRole("group", { name: "Confirmar aumento" });
    expect(confirmar).toHaveTextContent("Vas a subir un 10% el precio de 1 material.");
    expect(calls.some((c) => c.method === "POST")).toBe(false);
    await user.click(within(confirmar).getByRole("button", { name: "Confirmar" }));

    await waitFor(() =>
      expect(calls).toContainEqual(
        expect.objectContaining({
          method: "POST",
          path: "/api/admin/parts/price-adjustment",
          body: { percent: "10" },
        }),
      ),
    );
    expect(
      await screen.findByText("Listo: se actualizó el precio de 1 material."),
    ).toBeInTheDocument();
    await waitFor(() =>
      expect(screen.getByLabelText("Precio de Caño de cobre 1/4")).toHaveValue("1650,55"),
    );
  });

  it("baja con porcentaje negativo y se puede cancelar", async () => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.type(screen.getByLabelText("Aumento en bloque (%)"), "-5,5");
    await user.click(screen.getByRole("button", { name: "Aplicar a toda la lista" }));

    const confirmar = screen.getByRole("group", { name: "Confirmar aumento" });
    expect(confirmar).toHaveTextContent("Vas a bajar un 5,5% el precio de 1 material.");
    await user.click(within(confirmar).getByRole("button", { name: "Cancelar" }));

    expect(screen.queryByRole("group", { name: "Confirmar aumento" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it.each(["0", "-100", "1001", "10,123", "diez"])("no acepta el porcentaje %s", async (valor) => {
    const calls = stubApi();
    renderPage();
    const user = userEvent.setup();

    await screen.findByText("Gas R410A");
    await user.type(screen.getByLabelText("Aumento en bloque (%)"), valor);
    await user.click(screen.getByRole("button", { name: "Aplicar a toda la lista" }));

    expect(await screen.findByText(/Revisá el porcentaje/)).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Confirmar aumento" })).not.toBeInTheDocument();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
});
