import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { components } from "../../api/schema";
import { EMPTY_DRAFT } from "./closure";
import { memory, storedFor } from "../../test/memoryClosureDrafts";
import type { StoredClosure } from "./closureDrafts";
import { ClosurePage } from "./ClosurePage";

vi.mock("./closureDrafts", () => import("../../test/memoryClosureDrafts"));

// En jsdom no hay canvas: la compresión se prueba en photos.test.ts.
vi.mock("./photos", async (importOriginal) => ({
  ...(await importOriginal<typeof import("./photos")>()),
  compressImage: vi.fn(async (file: File) => new Blob([file.name], { type: "image/jpeg" })),
}));

type Options = components["schemas"]["ClosureOptionsTechnicianOut"];
type ClosureCreate = components["schemas"]["ClosureCreate"];

const ORDER_ID = "6f1c2a9e-0000-4000-8000-000000000001";
const USER_ID = "90000000-0000-4000-8000-000000000001";
const ANA = "a0000000-0000-4000-8000-000000000001";
const LUIS = "a0000000-0000-4000-8000-000000000002";
const TASK = "b0000000-0000-4000-8000-000000000001";
const FAILURE = "c0000000-0000-4000-8000-000000000001";
const REPAIR = "d0000000-0000-4000-8000-000000000001";
const CAPACITOR = "d0000000-0000-4000-8000-000000000002";
const GAS = "e0000000-0000-4000-8000-000000000001";

function options(overrides: Partial<Options> = {}): Options {
  return {
    technicians: [
      { id: ANA, name: "Ana Ficticia" },
      { id: LUIS, name: "Luis Ficticio" },
    ],
    tasks: [{ id: TASK, name: "Limpiar filtros" }],
    requires_failure_repair: true,
    failures: [
      {
        id: FAILURE,
        name: "No enfría",
        repairs: [
          { id: REPAIR, name: "Carga de gas" },
          { id: CAPACITOR, name: "Cambio de capacitor" },
        ],
      },
      { id: "c0000000-0000-4000-8000-000000000002", name: "Pierde agua", repairs: [] },
    ],
    parts: [
      { id: GAS, name: "Gas R410A", unit: "kg" },
      { id: "e0000000-0000-4000-8000-000000000002", name: "Caño de cobre 1/4", unit: "metro" },
    ],
    workshop_stage: null,
    checklist: [],
    ...overrides,
  };
}

const DETAIL = {
  id: ORDER_ID,
  number: 3,
  status: "in_progress",
  work_type_name: "Reparación",
  description: null,
  client_name: "Sanatorio Ficticio",
  scheduled_for: "2026-10-27",
  today: "2026-10-27",
  requester_area: null,
  site: { address: "Calle 1", reference: null, map_url: "https://maps", contact_names: [] },
  equipment: null,
  tasks: ["Limpiar filtros"],
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const CLOSED = {
  id: "e0000000-0000-4000-8000-000000000001",
  outcome: "done",
  order_status: "done",
  closed_at: "2026-10-27T12:00:00Z",
};

const BUCKET = "https://bucket.example";
let uploads = 0;
let calls: string[] = [];

/** Responde la API de archivos y el bucket como si todo anduviera bien. */
function filesOk(request: Request): Response {
  const path = new URL(request.url).pathname;
  if (path.endsWith("/confirm")) {
    return json({ id: path.split("/").at(-2) });
  }
  if (request.method === "PUT") {
    return new Response(null, { status: 200 });
  }
  const id = `f0000000-0000-4000-8000-00000000000${++uploads}`;
  return json({ file_id: id, upload_url: `${BUCKET}/ot-files/${id}`, expires_in: 300 }, 201);
}

/** Simula la API: detalle, listas, archivos y el cierre. Devuelve los cierres enviados. */
function stubApi(
  closure: () => Response | Promise<Response> = () => json(CLOSED, 201),
  closureOptions: () => Response = () => json(options()),
  files: (request: Request) => Response = filesOk,
) {
  const sent: ClosureCreate[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (input: Request | string, init?: RequestInit) => {
      const request = input instanceof Request ? input : new Request(input, init);
      const path = new URL(request.url).pathname;
      if (request.url.startsWith(BUCKET) || path.includes("/files")) {
        calls.push(`${request.method} ${request.url.startsWith(BUCKET) ? "bucket" : path}`);
        return files(request);
      }
      if (request.method === "POST") {
        calls.push("POST closure");
        sent.push((await request.json()) as ClosureCreate);
        return closure();
      }
      if (path.endsWith("/closure-options")) {
        return closureOptions();
      }
      if (path.endsWith("/tech/orders")) {
        return json({ crew: null, today: "2026-10-27", orders: [] });
      }
      return json(DETAIL);
    }),
  );
  return sent;
}

/** Un cierre guardado en el celular, como lo deja el formulario. */
function saved(overrides: Partial<StoredClosure> = {}): StoredClosure {
  return {
    userId: USER_ID,
    orderId: ORDER_ID,
    status: "draft",
    problem: null,
    order: { number: 3, workTypeName: "Reparación", clientName: "Sanatorio Ficticio" },
    draft: {
      ...EMPTY_DRAFT,
      technicianIds: [ANA],
      taskIds: [TASK],
      outcome: "done",
      failure: FAILURE,
      repairs: [REPAIR],
      equipmentCondition: "working",
      observation: "Filtro sucio",
      noSignatureReason: "refused",
    },
    idempotencyKey: "7c000000-0000-4000-8000-000000000001",
    photos: [],
    signature: null,
    ...overrides,
  };
}

const NOT_FOUND = () =>
  json({ detail: { code: "order_not_found", message: "No se encontró la orden." } }, 404);

function OrdersList() {
  const state = useLocation().state as { notice?: string } | null;
  return <h1>Lista: {state?.notice}</h1>;
}

function renderClosure() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={[`/ordenes/${ORDER_ID}/cerrar`]}>
        <Routes>
          <Route path="/" element={<OrdersList />} />
          <Route path="/ordenes/:orderId" element={<h1>Detalle de la orden</h1>} />
          <Route path="/ordenes/:orderId/cerrar" element={<ClosurePage userId={USER_ID} />} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const user = userEvent.setup();
const click = (name: string | RegExp) => user.click(screen.getByRole("button", { name }));

async function fillResolved() {
  await click("Ana Ficticia");
  await click("Limpiar filtros");
  await click("Resuelta");
  await user.selectOptions(screen.getByRole("combobox", { name: /Falla/ }), "No enfría");
  await click("Carga de gas");
  await click("Funcionando bien");
  await click("No quiso firmar");
}

beforeEach(() => {
  memory.clear();
  calls = [];
  uploads = 0;
  let previews = 0;
  // jsdom no trae estas dos funciones.
  URL.createObjectURL = vi.fn(() => `blob:preview-${++previews}`);
  URL.revokeObjectURL = vi.fn();
  // jsdom no tiene canvas: sin contexto, el lienzo de la firma no dibuja.
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(null);
});

afterEach(() => vi.restoreAllMocks());

const jpeg = (name: string) => new File([name], name, { type: "image/jpeg" });

describe("ClosurePage", () => {
  // E05-04, criterios 2, 3 y 5: las listas del cierre.
  it("muestra técnicos, tareas, resultados y las listas de falla y reparación", async () => {
    stubApi();
    renderClosure();

    expect(await screen.findByRole("button", { name: "Ana Ficticia" })).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Cerrar orden N° 3" })).toBeInTheDocument();
    expect(screen.getByText("Reparación · Sanatorio Ficticio")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Luis Ficticio" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Limpiar filtros" })).toBeInTheDocument();
    // E05-08, criterio 1: dos grupos, con los motivos de "No se pudo hacer".
    expect(screen.getByText("Se hizo")).toBeInTheDocument();
    expect(screen.getByText("No se pudo hacer")).toBeInTheDocument();
    for (const name of [
      "Resuelta",
      "Requiere otra visita",
      "Cliente ausente o sin acceso",
      "Falta repuesto o herramienta",
      "El equipo no tiene arreglo",
    ]) {
      expect(screen.getByRole("button", { name })).toBeInTheDocument();
    }
    const failure = screen.getByRole("combobox", { name: /Falla/ });
    expect(
      within(failure)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["Elegí la falla", "No enfría", "Pierde agua", "Otro"]);
    expect(screen.getByText("Elegí primero la falla.")).toBeInTheDocument();
  });

  // E05-16, criterios 1 y 5.
  it("las reparaciones son solo las de la falla elegida y se marcan varias", async () => {
    stubApi();
    renderClosure();

    const failure = await screen.findByRole("combobox", { name: /Falla/ });
    await user.selectOptions(failure, "No enfría");
    const repairs = () => within(screen.getByRole("group", { name: /^Reparación/ }));
    expect(
      repairs()
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["Carga de gas", "Cambio de capacitor", "Otra reparación"]);
    await click("Carga de gas");
    await click("Cambio de capacitor");
    expect(repairs().getByRole("button", { name: "Carga de gas" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(repairs().getByRole("button", { name: "Cambio de capacitor" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    // Cambiar la falla desmarca las reparaciones elegidas.
    await user.selectOptions(failure, "Pierde agua");
    expect(
      repairs()
        .getAllByRole("button")
        .map((b) => [b.textContent, b.getAttribute("aria-pressed")]),
    ).toEqual([["Otra reparación", "false"]]);
  });

  it("manda las reparaciones marcadas en orden", async () => {
    const sent = stubApi();
    renderClosure();
    await user.click(await screen.findByRole("button", { name: "Ana Ficticia" }));
    await click("Resuelta");
    await user.selectOptions(screen.getByRole("combobox", { name: /Falla/ }), "No enfría");
    await click("Cambio de capacitor");
    await click("Carga de gas");
    await click("Funcionando bien");
    await click("No quiso firmar");
    await click("Finalizar orden");

    await screen.findByRole("heading", { name: /Lista/ });
    expect(sent[0]).toMatchObject({ repair_ids: [CAPACITOR, REPAIR], repair_other_text: null });
  });

  // E05-04, criterio 8: se marca qué falta y no se envía.
  it("marca lo que falta y no envía", async () => {
    const sent = stubApi();
    renderClosure();

    await user.click(await screen.findByRole("button", { name: "Finalizar orden" }));

    const missing = screen.getByRole("alert");
    expect(missing).toHaveTextContent("Tildá quiénes fueron.");
    expect(missing).toHaveTextContent("Elegí el resultado.");
    expect(document.activeElement).toHaveAttribute("id", "closure-technicians");
    expect(sent).toEqual([]);

    // E05-04, criterio 4: con Resuelta, falla y reparación son obligatorias.
    await click("Ana Ficticia");
    await click("Resuelta");
    expect(screen.getByRole("alert")).toHaveTextContent("Elegí la falla.");
    expect(screen.getByRole("alert")).toHaveTextContent("Elegí al menos una reparación.");
    expect(screen.getByRole("alert")).toHaveTextContent("Elegí cómo quedó el equipo.");
    expect(screen.getAllByText("(obligatoria)")).toHaveLength(2);
  });

  it("falla y reparación son opcionales si el tipo de trabajo no las pide", async () => {
    const sent = stubApi(undefined, () => json(options({ requires_failure_repair: false })));
    renderClosure();

    await user.click(await screen.findByRole("button", { name: "Ana Ficticia" }));
    await click("Resuelta");
    await click("Funcionando bien");
    await click("No quiso firmar");
    await click("Finalizar orden");

    expect(await screen.findByRole("heading", { name: /Lista/ })).toBeInTheDocument();
    expect(sent[0]).toMatchObject({ outcome: "done", failure_id: null, repair_ids: [] });
  });

  // E05-04, criterios 2 a 4 y 7; E05-08, criterio 2.
  it("envía el cierre resuelto y vuelve a la lista con el aviso", async () => {
    const sent = stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    await fillResolved();
    await click("Finalizar orden");

    expect(
      await screen.findByRole("heading", { name: "Lista: Orden N° 3 cerrada." }),
    ).toBeInTheDocument();
    expect(sent).toHaveLength(1);
    expect(sent[0]).toEqual({
      idempotency_key: expect.stringMatching(/^[0-9a-f-]{36}$/),
      outcome: "done",
      technician_ids: [ANA],
      task_ids: [TASK],
      failure_id: FAILURE,
      failure_other_text: null,
      repair_ids: [REPAIR],
      repair_other_text: null,
      equipment_condition: "working",
      not_done_reason: null,
      observation: null,
      photo_ids: [],
      signature: null,
      no_signature_reason: "refused",
      no_signature_text: null,
      parts: [],
      checklist: [],
    });
  });

  // E05-04, criterio 6.
  it('con "Otro" pide cuál y la observación', async () => {
    const sent = stubApi();
    renderClosure();
    await user.click(await screen.findByRole("button", { name: "Ana Ficticia" }));
    await click("Resuelta");
    await user.selectOptions(screen.getByRole("combobox", { name: /Falla/ }), "Otro");
    await click("Otra reparación");
    await click("Funcionando bien");
    await click("No quiso firmar");
    await click("Finalizar orden");

    const missing = screen.getByRole("alert");
    expect(missing).toHaveTextContent("Escribí cuál es la falla.");
    expect(missing).toHaveTextContent("Escribí cuál es la reparación.");
    expect(missing).toHaveTextContent("Escribí una observación.");

    await user.type(screen.getByRole("textbox", { name: "¿Cuál es la falla?" }), "Ruido");
    await user.type(screen.getByRole("textbox", { name: "¿Cuál es la reparación?" }), "Ajuste");
    await user.type(screen.getByRole("textbox", { name: /Observación/ }), "Ruido en el motor");
    await click("Finalizar orden");

    await screen.findByRole("heading", { name: /Lista/ });
    expect(sent[0]).toMatchObject({
      failure_id: null,
      failure_other_text: "Ruido",
      repair_ids: [],
      repair_other_text: "Ajuste",
      observation: "Ruido en el motor",
    });
  });

  // E05-04, criterio 7: con observaciones, la observación es obligatoria.
  it("funciona con observaciones exige la observación", async () => {
    stubApi(undefined, () => json(options({ requires_failure_repair: false })));
    renderClosure();
    await user.click(await screen.findByRole("button", { name: "Ana Ficticia" }));
    await click("Resuelta");
    await click("Funciona con observaciones");
    await click("Finalizar orden");

    expect(screen.getByRole("alert")).toHaveTextContent("Escribí una observación.");
  });

  // E05-08, criterio 3.
  it("otra visita pide qué falta y devuelve la orden a la oficina", async () => {
    const sent = stubApi(() =>
      json({ ...CLOSED, outcome: "needs_revisit", order_status: "pending" }, 201),
    );
    renderClosure();
    await user.click(await screen.findByRole("button", { name: "Ana Ficticia" }));
    await click("Requiere otra visita");
    await click("Funcionando bien");
    await click("No quiso firmar");
    await click("Finalizar orden");

    expect(screen.getByRole("alert")).toHaveTextContent("Escribí qué falta.");
    expect(screen.getByText("Contá qué falta para terminar el trabajo.")).toBeInTheDocument();

    await user.type(screen.getByRole("textbox", { name: /Observación/ }), "Falta el compresor");
    await click("Finalizar orden");

    expect(
      await screen.findByRole("heading", { name: "Lista: Orden N° 3 devuelta a la oficina." }),
    ).toBeInTheDocument();
    expect(sent[0]).toMatchObject({ outcome: "needs_revisit", observation: "Falta el compresor" });
  });

  // E05-08, criterio 4; E05-04, criterio 7: sin estado del equipo.
  it("no se pudo hacer manda el motivo y no pregunta por el equipo", async () => {
    const sent = stubApi(() =>
      json({ ...CLOSED, outcome: "not_done", order_status: "pending" }, 201),
    );
    renderClosure();
    await user.click(await screen.findByRole("button", { name: "Ana Ficticia" }));
    await click("Funcionando bien");
    await click("Cliente ausente o sin acceso");

    expect(screen.queryByRole("button", { name: "Funcionando bien" })).not.toBeInTheDocument();
    await click("Cerrar como no realizada");

    await screen.findByRole("heading", { name: /devuelta a la oficina/ });
    expect(sent[0]).toMatchObject({
      outcome: "not_done",
      not_done_reason: "client_absent",
      equipment_condition: null,
    });
  });

  // E05-04, criterio 8: el 422 de la API marca el campo.
  it("marca el campo que rechaza la API", async () => {
    stubApi(() =>
      json(
        {
          detail: {
            code: "technician_not_available",
            message: "Uno de los técnicos no está activo.",
            field: "technician_ids",
          },
        },
        422,
      ),
    );
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    await click("Finalizar orden");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Uno de los técnicos no está activo.",
    );
    expect(document.getElementById("closure-technicians")).toHaveClass("closure__section--invalid");
  });

  // E06-02: en una visita, "Requiere retiro" pasa la orden a taller.
  it("una visita puede pedir el retiro al galpón", async () => {
    const sent = stubApi(() =>
      json({ ...CLOSED, outcome: "needs_pickup", order_status: "pending" }, 201),
    );
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await click("Ana Ficticia");
    await click("Requiere retiro al galpón");
    await click("Funcionando bien");
    await click("No quiso firmar");
    await click("Finalizar orden");

    expect(
      await screen.findByRole("heading", { name: /pasa a taller: la oficina asigna el retiro/ }),
    ).toBeInTheDocument();
    expect(sent[0].outcome).toBe("needs_pickup");
  });

  // E06-04: el retiro dice qué etapa es, no pide falla ni estado del equipo y se firma.
  it("en el retiro pide la firma y no ofrece cerrar sin firma", async () => {
    stubApi(undefined, () => json(options({ workshop_stage: "pickup" })));
    renderClosure();
    expect(await screen.findByRole("note")).toHaveTextContent("Taller · Retiro");
    await click("Ana Ficticia");
    await click("Retiro hecho");

    expect(
      screen.queryByRole("button", { name: "Requiere retiro al galpón" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByText("Si no firma, elegí por qué")).not.toBeInTheDocument();
    expect(screen.queryByText("¿Cómo quedó el equipo?")).not.toBeInTheDocument();
    expect(screen.getByText("Firma del cliente (entrega el equipo)")).toBeInTheDocument();
    await click("Terminar la etapa");
    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Pedile la firma al cliente: entrega o recibe el equipo.",
    );
  });

  // E06-05: el trabajo en el galpón no se firma.
  it("en el galpón no hay firma", async () => {
    stubApi(undefined, () => json(options({ workshop_stage: "workshop" })));
    renderClosure();
    expect(await screen.findByRole("note")).toHaveTextContent("Taller · Galpón");

    expect(screen.queryByText(/Firma del cliente/)).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: "Trabajo en el galpón terminado" }),
    ).toBeInTheDocument();
  });

  // E05-12: reintentar después de un corte reusa la clave; no duplica el cierre.
  // E05-13, criterio 3: sin señal queda pendiente y vuelve a la lista con el aviso.
  it("sin señal deja el cierre pendiente y vuelve a la lista", async () => {
    const sent = stubApi(() => {
      throw new TypeError("sin conexión");
    });
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    await click("Finalizar orden");

    expect(
      await screen.findByRole("heading", {
        name: "Lista: Sin señal. El cierre de la orden N° 3 quedó pendiente y se envía solo cuando vuelva la señal.",
      }),
    ).toBeInTheDocument();
    const pending = storedFor(USER_ID, ORDER_ID);
    expect(pending?.status).toBe("pending");
    // El reintento usa la misma clave (E05-12): no duplica el cierre.
    expect(pending?.idempotencyKey).toBe(sent[0].idempotency_key);
    expect(pending?.order).toEqual({
      number: 3,
      workTypeName: "Reparación",
      clientName: "Sanatorio Ficticio",
    });
  });

  it("si el servidor falla no culpa a la señal, y el cierre queda pendiente", async () => {
    stubApi(() => json({ detail: "Internal Server Error" }, 500));
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    await click("Finalizar orden");

    expect(
      await screen.findByRole("heading", { name: /El servidor no pudo recibir el cierre/ }),
    ).toHaveTextContent("avisá a la oficina");
    expect(storedFor(USER_ID, ORDER_ID)?.status).toBe("pending");
  });

  it("una clave usada en otra orden se cambia por una nueva", async () => {
    let calls = 0;
    const sent = stubApi(() => {
      calls += 1;
      if (calls === 1) {
        return json(
          {
            detail: {
              code: "idempotency_key_reused",
              message: "Este cierre ya se usó en otra orden. Volvé a abrir el cierre.",
              field: "idempotency_key",
            },
          },
          422,
        );
      }
      return json(CLOSED, 201);
    });
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    await click("Finalizar orden");

    expect(await screen.findByRole("alert")).toHaveTextContent("Este cierre ya se usó");
    await click("Finalizar orden");
    await screen.findByRole("heading", { name: /Lista/ });
    expect(sent[1].idempotency_key).not.toBe(sent[0].idempotency_key);
  });

  // E05-04, criterio 10: una orden que no está En curso de la escuadrilla.
  it("avisa si la orden ya no está en curso para la escuadrilla", async () => {
    stubApi(undefined, () =>
      json({ detail: { code: "order_not_found", message: "No se encontró la orden." } }, 404),
    );
    renderClosure();

    expect(
      await screen.findByText("Esta orden ya no está en curso para tu escuadrilla."),
    ).toBeInTheDocument();
  });

  // E05-13, criterio 6: la oficina canceló o reasignó mientras se cargaba.
  it("si al enviar la orden ya no está en curso, lo marca rechazado y lo guarda", async () => {
    stubApi(NOT_FOUND);
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    await click("Finalizar orden");

    expect(await screen.findByText("Rechazado: avisale a la oficina")).toBeInTheDocument();
    expect(screen.getByText(/La oficina canceló o reasignó la orden/)).toBeInTheDocument();
    expect(storedFor(USER_ID, ORDER_ID)?.status).toBe("rejected");
  });

  it("vuelve al detalle de la orden", async () => {
    stubApi();
    renderClosure();

    await user.click(await screen.findByRole("link", { name: "Volver a la orden" }));
    expect(screen.getByRole("heading", { name: "Detalle de la orden" })).toBeInTheDocument();
  });

  // E05-06, criterio 1: sacar o elegir, ver en miniatura y quitar antes de enviar.
  it("agrega fotos de la cámara y de la galería, y se pueden quitar", async () => {
    stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    await user.upload(screen.getByLabelText("Sacar foto"), jpeg("camara.jpg"));
    await user.upload(screen.getByLabelText("Elegir de la galería"), [
      jpeg("a.jpg"),
      jpeg("b.jpg"),
    ]);

    expect(await screen.findAllByRole("img", { name: /Foto \d/ })).toHaveLength(3);
    expect(screen.getByLabelText("Sacar foto")).toHaveAttribute("capture", "environment");
    await click("Quitar foto 2");
    expect(screen.getAllByRole("img", { name: /Foto \d/ })).toHaveLength(2);
    expect(URL.revokeObjectURL).toHaveBeenCalledWith("blob:preview-2");
  });

  // E05-06, criterio 2: máximo 5 fotos.
  it("no deja pasar de 5 fotos y lo avisa", async () => {
    stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    await user.upload(
      screen.getByLabelText("Elegir de la galería"),
      ["1", "2", "3", "4", "5", "6"].map((name) => jpeg(`${name}.jpg`)),
    );

    expect(await screen.findAllByRole("img", { name: /Foto \d/ })).toHaveLength(5);
    expect(screen.getByText("Podés adjuntar hasta 5 fotos.")).toBeInTheDocument();
    expect(screen.getByLabelText("Sacar foto")).toBeDisabled();
  });

  // E05-06, criterio 3: primero se suben las fotos y después va el cierre con sus ids.
  it("sube las fotos y envía el cierre con sus ids en orden", async () => {
    const sent = stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    await user.upload(screen.getByLabelText("Elegir de la galería"), [
      jpeg("a.jpg"),
      jpeg("b.jpg"),
    ]);
    await screen.findAllByRole("img", { name: /Foto \d/ });
    await click("Finalizar orden");

    await screen.findByRole("heading", { name: /Lista/ });
    expect(calls).toEqual([
      "POST /api/files",
      "PUT bucket",
      "POST /api/files/f0000000-0000-4000-8000-000000000001/confirm",
      "POST /api/files",
      "PUT bucket",
      "POST /api/files/f0000000-0000-4000-8000-000000000002/confirm",
      "POST closure",
    ]);
    expect(sent[0].photo_ids).toEqual([
      "f0000000-0000-4000-8000-000000000001",
      "f0000000-0000-4000-8000-000000000002",
    ]);
  });

  // E05-06, criterio 5: con mala señal no se pierde ni se duplica la foto.
  it("si falla la subida de una foto, queda pendiente con las que llegaron", async () => {
    let puts = 0;
    const sent = stubApi(undefined, undefined, (request) => {
      if (request.method === "PUT" && ++puts === 2) {
        throw new TypeError("Failed to fetch");
      }
      return filesOk(request);
    });
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    await user.upload(screen.getByLabelText("Elegir de la galería"), [
      jpeg("a.jpg"),
      jpeg("b.jpg"),
    ]);
    await screen.findAllByRole("img", { name: /Foto \d/ });
    await click("Finalizar orden");

    await screen.findByRole("heading", { name: /quedó pendiente/ });
    expect(sent).toHaveLength(0);
    // La primera foto quedó confirmada: el reintento no la vuelve a subir (closureSender).
    expect(storedFor(USER_ID, ORDER_ID)?.photos.map((photo) => photo.uploaded)).toEqual([
      true,
      false,
    ]);
  });

  // E05-06, criterio 4: la API rechaza una foto y se marca en la sección.
  it("marca las fotos si la API las rechaza y el reintento las sube de nuevo", async () => {
    let closures = 0;
    const sent = stubApi(() => {
      closures += 1;
      if (closures === 1) {
        return json(
          {
            detail: {
              code: "photo_not_available",
              message: "Una de las fotos no se subió bien.",
              field: "photo_ids",
            },
          },
          422,
        );
      }
      return json(CLOSED, 201);
    });
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    await user.upload(screen.getByLabelText("Sacar foto"), jpeg("a.jpg"));
    await screen.findByRole("img", { name: "Foto 1" });
    await click("Finalizar orden");

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Una de las fotos no se subió bien.",
    );
    expect(document.getElementById("closure-photos")).toHaveClass("closure__section--invalid");

    await click("Finalizar orden");
    await screen.findByRole("heading", { name: /Lista/ });
    expect(sent[1].photo_ids).toEqual(["f0000000-0000-4000-8000-000000000002"]);
  });

  // E05-13, criterio 1: lo cargado queda en el celular sin tocar ningún botón.
  it("guarda el borrador de la orden a medida que se carga", async () => {
    stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    await click("Ana Ficticia");
    await user.type(screen.getByRole("textbox", { name: /Observación/ }), "Filtro sucio");
    await user.upload(screen.getByLabelText("Elegir de la galería"), jpeg("a.jpg"));
    await screen.findByRole("img", { name: /Foto 1/ });

    const saved = storedFor(USER_ID, ORDER_ID);
    expect(saved?.draft).toMatchObject({ technicianIds: [ANA], observation: "Filtro sucio" });
    expect(saved?.idempotencyKey).toMatch(/^[0-9a-f-]{36}$/);
    expect(saved?.photos).toHaveLength(1);
    expect(saved?.photos[0]).toMatchObject({ fileId: null, uploaded: false });
  });

  it("solo abrir el cierre no deja un borrador", async () => {
    stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    expect(memory.size).toBe(0);
  });

  // E05-13, criterios 2 y 4: al volver, todo sigue ahí y el envío usa la misma clave.
  it("al volver a entrar recupera el borrador, sus fotos y su clave", async () => {
    memory.set(
      `${USER_ID}/${ORDER_ID}`,
      saved({
        photos: [
          {
            key: "foto-1",
            blob: new Blob(["foto"], { type: "image/jpeg" }),
            fileId: "f0000000-0000-4000-8000-000000000009",
            uploaded: true,
          },
        ],
      }),
    );
    const sent = stubApi();
    renderClosure();

    expect(
      await screen.findByText("Se recuperó lo que habías cargado en este celular."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Ana Ficticia" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("textbox", { name: /Observación/ })).toHaveValue("Filtro sucio");
    expect(screen.getByRole("button", { name: "Carga de gas" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getAllByRole("img", { name: /Foto \d/ })).toHaveLength(1);

    await click("Finalizar orden");

    await screen.findByRole("heading", { name: /Lista/ });
    // La foto ya estaba confirmada: no se vuelve a subir.
    expect(calls).toEqual(["POST closure"]);
    expect(sent[0]).toMatchObject({
      idempotency_key: "7c000000-0000-4000-8000-000000000001",
      observation: "Filtro sucio",
      photo_ids: ["f0000000-0000-4000-8000-000000000009"],
    });
  });

  // E05-13, criterio 5.
  it("al enviar con éxito borra el borrador", async () => {
    stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    expect(memory.size).toBe(1);

    await click("Finalizar orden");

    await screen.findByRole("heading", { name: /Lista/ });
    expect(memory.size).toBe(0);
  });

  // Notas técnicas: el borrador de otro usuario del mismo celular no aparece.
  it("no recupera el borrador de otro usuario", async () => {
    memory.set(
      `otro-usuario/${ORDER_ID}`,
      saved({ userId: "otro-usuario", draft: { ...EMPTY_DRAFT, observation: "Ajeno" } }),
    );
    stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    expect(screen.getByRole("textbox", { name: /Observación/ })).toHaveValue("");
    expect(screen.queryByText(/Se recuperó/)).not.toBeInTheDocument();
  });

  // E05-13, criterio 6: el rechazado se ve al volver, aunque la orden ya no tenga cierre.
  it("un cierre rechazado se muestra con el motivo y se descarta con confirmación", async () => {
    memory.set(
      `${USER_ID}/${ORDER_ID}`,
      saved({ status: "rejected", problem: { field: "", message: "La oficina la canceló." } }),
    );
    stubApi(undefined, NOT_FOUND);
    renderClosure();

    expect(await screen.findByText("Rechazado: avisale a la oficina")).toBeInTheDocument();
    expect(screen.getByText("La oficina la canceló.")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "Cerrar orden N° 3" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Volver a la lista" })).toHaveAttribute("href", "/");

    await click("Descartar cierre");
    await click("Cancelar");
    expect(memory.size).toBe(1);

    await click("Descartar cierre");
    await click("Sí, descartar");
    expect(
      await screen.findByRole("heading", { name: "Lista: Cierre descartado." }),
    ).toBeInTheDocument();
    expect(memory.size).toBe(0);
  });

  it("un borrador de una orden que ya no está en curso también se puede descartar", async () => {
    memory.set(`${USER_ID}/${ORDER_ID}`, saved());
    stubApi(undefined, NOT_FOUND);
    renderClosure();

    expect(await screen.findByText("Rechazado: avisale a la oficina")).toBeInTheDocument();
    expect(
      screen.getByText("Esta orden ya no está en curso para tu escuadrilla."),
    ).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Descartar cierre" })).toBeInTheDocument();
  });

  // Criterio 3: un pendiente se ve como tal y se puede mandar en el momento.
  it("un cierre pendiente avisa que se envía solo y se puede enviar ya", async () => {
    memory.set(`${USER_ID}/${ORDER_ID}`, saved({ status: "pending" }));
    const sent = stubApi();
    renderClosure();

    expect(await screen.findByText(/Pendiente de enviar/)).toBeInTheDocument();
    await click("Finalizar orden");

    await screen.findByRole("heading", { name: "Lista: Orden N° 3 cerrada." });
    expect(sent[0].idempotency_key).toBe("7c000000-0000-4000-8000-000000000001");
    expect(memory.size).toBe(0);
  });

  it("cambiar un cierre pendiente lo vuelve borrador", async () => {
    memory.set(`${USER_ID}/${ORDER_ID}`, saved({ status: "pending" }));
    stubApi();
    renderClosure();
    await screen.findByText(/Pendiente de enviar/);

    await user.type(screen.getByRole("textbox", { name: /Observación/ }), " y gas");

    expect(storedFor(USER_ID, ORDER_ID)).toMatchObject({
      status: "draft",
      draft: { observation: "Filtro sucio y gas" },
    });
  });

  // Criterio 7: un 422 del reintento vuelve al formulario con el campo marcado.
  it("un cierre que la API rechazó por un dato abre con el campo marcado", async () => {
    memory.set(
      `${USER_ID}/${ORDER_ID}`,
      saved({
        problem: { field: "technician_ids", message: "Uno de los técnicos no está activo." },
      }),
    );
    stubApi();
    renderClosure();

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Uno de los técnicos no está activo.",
    );
    expect(document.getElementById("closure-technicians")).toHaveClass("closure__section--invalid");
  });
});

// E05-07: firma del cliente o motivo por el que no hay.
describe("ClosurePage, firma del cliente", () => {
  const PAD = "Espacio para la firma del cliente";
  const NAME = "Aclaración (nombre de quien firma)";

  // En jsdom no hay canvas: se simula el contexto y el PNG que exporta.
  function fakeCanvas() {
    const context = {
      clearRect: vi.fn(),
      beginPath: vi.fn(),
      moveTo: vi.fn(),
      lineTo: vi.fn(),
      stroke: vi.fn(),
      drawImage: vi.fn(),
    };
    vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue(
      context as unknown as CanvasRenderingContext2D,
    );
    vi.spyOn(HTMLCanvasElement.prototype, "toBlob").mockImplementation((done) =>
      done(new Blob(["firma"], { type: "image/png" })),
    );
  }

  function sign() {
    const pad = screen.getByRole("img", { name: PAD });
    fireEvent.pointerDown(pad, { clientX: 10, clientY: 10, pointerId: 1 });
    fireEvent.pointerMove(pad, { clientX: 40, clientY: 20, pointerId: 1 });
    fireEvent.pointerUp(pad, { clientX: 40, clientY: 20, pointerId: 1 });
  }

  /** Un cierre resuelto completo, sin firma ni motivo. */
  async function fillUnsigned() {
    await screen.findByRole("button", { name: "Ana Ficticia" });
    await fillResolved();
    // Volver a tocar el motivo lo deselecciona.
    await click("No quiso firmar");
  }

  // Criterio 2.
  it("sin firma ni motivo no envía y lo pide", async () => {
    const sent = stubApi();
    renderClosure();
    await fillUnsigned();

    await click("Finalizar orden");

    expect(screen.getByRole("alert")).toHaveTextContent(
      "Pedile la firma al cliente o elegí por qué no firma.",
    );
    expect(document.activeElement).toHaveAttribute("id", "closure-signature");
    expect(sent).toEqual([]);
  });

  // Criterios 1, 3 y 5.
  it("firma con el dedo, pide el nombre y sube la firma con el cierre", async () => {
    fakeCanvas();
    const sent = stubApi();
    renderClosure();
    await fillUnsigned();

    sign();
    expect(await screen.findByRole("img", { name: "Firma del cliente" })).toBeInTheDocument();
    expect(storedFor(USER_ID, ORDER_ID)?.signature?.blob.type).toBe("image/png");

    await click("Finalizar orden");
    expect(screen.getByRole("alert")).toHaveTextContent("Escribí el nombre de quien firma.");
    expect(sent).toEqual([]);

    await user.type(screen.getByRole("textbox", { name: NAME }), "Rosa Ficticia");
    await click("Finalizar orden");

    await screen.findByRole("heading", { name: /Lista/ });
    expect(calls).toEqual([
      "POST /api/files",
      "PUT bucket",
      expect.stringMatching(/confirm$/),
      "POST closure",
    ]);
    expect(sent[0]).toMatchObject({
      signature: { file_id: "f0000000-0000-4000-8000-000000000001", signer_name: "Rosa Ficticia" },
      no_signature_reason: null,
      no_signature_text: null,
    });
  });

  // Criterio 5: "Borrar" limpia para firmar de nuevo.
  it("borrar limpia la firma", async () => {
    fakeCanvas();
    stubApi();
    renderClosure();
    await fillUnsigned();
    sign();
    await screen.findByRole("img", { name: "Firma del cliente" });

    await click("Borrar");

    expect(screen.getByRole("img", { name: PAD })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Borrar" })).toBeDisabled();
    expect(storedFor(USER_ID, ORDER_ID)?.signature).toBeNull();
  });

  // Criterio 5: la firma vuelve con el borrador.
  it("al volver a entrar recupera la firma y el nombre", async () => {
    memory.set(
      `${USER_ID}/${ORDER_ID}`,
      saved({
        draft: { ...saved().draft, noSignatureReason: null, signerName: "Rosa Ficticia" },
        signature: {
          key: "firma",
          blob: new Blob(["firma"], { type: "image/png" }),
          fileId: null,
          uploaded: false,
        },
      }),
    );
    stubApi();
    renderClosure();

    expect(await screen.findByRole("img", { name: "Firma del cliente" })).toBeInTheDocument();
    expect(screen.getByRole("textbox", { name: NAME })).toHaveValue("Rosa Ficticia");
  });

  // Criterio 4.
  it("con cliente ausente el motivo ya viene elegido y se puede cambiar", async () => {
    stubApi();
    renderClosure();
    await user.click(await screen.findByRole("button", { name: "Cliente ausente o sin acceso" }));

    expect(screen.getByRole("button", { name: "Cliente ausente" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.queryByRole("img", { name: PAD })).not.toBeInTheDocument();

    await click("No quiso firmar");
    expect(screen.getByRole("button", { name: "Cliente ausente" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(screen.getByRole("button", { name: "No quiso firmar" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
  });

  // Criterio 2: "Otro" pide el texto.
  it('con "Otro" pide por qué no firma y lo manda', async () => {
    const sent = stubApi();
    renderClosure();
    await fillUnsigned();
    await click("Otro");

    await click("Finalizar orden");
    expect(screen.getByRole("alert")).toHaveTextContent("Escribí por qué no firma.");

    await user.type(screen.getByRole("textbox", { name: "¿Por qué no firma?" }), "Se fue antes");
    await click("Finalizar orden");

    await screen.findByRole("heading", { name: /Lista/ });
    expect(sent[0]).toMatchObject({
      signature: null,
      no_signature_reason: "other",
      no_signature_text: "Se fue antes",
    });
  });
});

// E05-05: materiales usados, sin precios.
describe("ClosurePage materiales", () => {
  it("busca un material, carga la cantidad con coma y lo manda", async () => {
    const sent = stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    await fillResolved();
    await user.type(screen.getByLabelText("Buscar material"), "gas");
    expect(screen.queryByRole("button", { name: /Caño de cobre/ })).not.toBeInTheDocument();
    await click("Gas R410A · kg");
    await user.type(screen.getByLabelText("Cantidad de Gas R410A (kg)"), "1,5");
    await click("Finalizar orden");

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].parts).toEqual([{ part_id: GAS, other_text: null, quantity: "1.5" }]);
    expect(document.body.textContent).not.toContain("$");
  });

  it("Otro pide qué material es y una cantidad válida", async () => {
    const sent = stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    await fillResolved();
    await click("Otro (no está en la lista)");
    await user.type(screen.getByLabelText("Cantidad del otro material"), "2");
    await click("Finalizar orden");

    expect(await screen.findAllByText("Escribí qué material es.")).not.toHaveLength(0);
    expect(sent).toHaveLength(0);

    await user.type(screen.getByLabelText("¿Qué material es?"), "Cinta aisladora");
    await click("Finalizar orden");

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].parts).toEqual([
      { part_id: null, other_text: "Cinta aisladora", quantity: "2" },
    ]);
  });

  it("una cantidad inválida no deja cerrar", async () => {
    const sent = stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    await fillResolved();
    await user.type(screen.getByLabelText("Buscar material"), "gas");
    await click("Gas R410A · kg");
    await user.type(screen.getByLabelText("Cantidad de Gas R410A (kg)"), "0");
    await click("Finalizar orden");

    expect(await screen.findAllByText("Revisá la cantidad de Gas R410A.")).not.toHaveLength(0);
    expect(sent).toHaveLength(0);
  });

  it("quitar un material lo saca del envío", async () => {
    const sent = stubApi();
    renderClosure();
    await screen.findByRole("button", { name: "Ana Ficticia" });

    await fillResolved();
    await user.type(screen.getByLabelText("Buscar material"), "gas");
    await click("Gas R410A · kg");
    await click("Quitar Gas R410A");
    await click("Finalizar orden");

    await waitFor(() => expect(sent).toHaveLength(1));
    expect(sent[0].parts).toEqual([]);
  });

  // E07-06, E07-08 y E07-11: checklist de una orden de mantenimiento.
  describe("checklist de mantenimiento", () => {
    const FILTROS = "c1000000-0000-4000-8000-000000000001";
    const DRENAJE = "c1000000-0000-4000-8000-000000000002";
    const conChecklist = () =>
      json(
        options({
          requires_failure_repair: false,
          checklist: [
            { id: FILTROS, name: "Limpieza de filtros" },
            { id: DRENAJE, name: "Revisión del drenaje" },
          ],
        }),
      );
    const paso = (name: string) => screen.getByRole("group", { name });

    async function fillMaintenance() {
      await click("Ana Ficticia");
      await click("Resuelta");
      await click("Funcionando bien");
      await click("No quiso firmar");
    }

    // E07-10 y E07-11: el título dice el tipo de mantenimiento de la orden.
    it("titula el checklist con el tipo de mantenimiento", async () => {
      stubApi(undefined, () =>
        json(
          options({
            requires_failure_repair: false,
            maintenance_template_name: "Mantenimiento preventivo anual",
            checklist: [{ id: FILTROS, name: "Limpieza de filtros" }],
          }),
        ),
      );
      renderClosure();

      expect(
        await screen.findByRole("heading", { name: /Checklist · Preventivo anual/ }),
      ).toBeInTheDocument();
    });

    // E07-11: No aplica, y observación opcional en OK y No aplica.
    it("manda No aplica y la observación opcional", async () => {
      const sent = stubApi(undefined, conChecklist);
      renderClosure();
      await screen.findByRole("list", { name: "Checklist de mantenimiento" });

      await fillMaintenance();
      await user.click(within(paso("Limpieza de filtros")).getByRole("button", { name: "OK" }));
      await user.click(
        within(paso("Revisión del drenaje")).getByRole("button", { name: "No aplica" }),
      );
      const item = screen
        .getAllByRole("listitem")
        .find((li) => li.textContent?.startsWith("Limpieza de filtros"));
      await user.click(within(item!).getByRole("button", { name: "+ Agregar observación" }));
      await user.type(within(item!).getByLabelText("Observación (opcional)"), "Mucho polvo");
      await click("Finalizar orden");

      await screen.findByRole("heading", { name: /Lista: Orden N° 3 cerrada/ });
      expect(sent[0]?.checklist).toEqual([
        {
          check_item_id: FILTROS,
          result: "ok",
          observation: "Mucho polvo",
          requires_repair: false,
        },
        {
          check_item_id: DRENAJE,
          result: "not_applicable",
          observation: null,
          requires_repair: false,
        },
      ]);
    });

    it("no deja enviar con pasos sin marcar y marca cuáles faltan", async () => {
      const sent = stubApi(undefined, conChecklist);
      renderClosure();
      await screen.findByRole("list", { name: "Checklist de mantenimiento" });

      await fillMaintenance();
      await user.click(within(paso("Limpieza de filtros")).getByRole("button", { name: "OK" }));
      await click("Finalizar orden");

      expect(screen.getByRole("alert")).toHaveTextContent(
        "Marcá OK, Con falla o No aplica en todos los ítems.",
      );
      const pasos = within(
        screen.getByRole("list", { name: "Checklist de mantenimiento" }),
      ).getAllByRole("listitem");
      expect(pasos[0]).not.toHaveTextContent("Marcá OK, Con falla o No aplica.");
      expect(pasos[1]).toHaveTextContent("Marcá OK, Con falla o No aplica.");
      expect(sent).toHaveLength(0);
    });

    it("sin ítems con falla no pide falla ni reparación", async () => {
      const sent = stubApi(undefined, conChecklist);
      renderClosure();
      await screen.findByRole("list", { name: "Checklist de mantenimiento" });

      await fillMaintenance();
      await user.click(within(paso("Limpieza de filtros")).getByRole("button", { name: "OK" }));
      await user.click(within(paso("Revisión del drenaje")).getByRole("button", { name: "OK" }));
      await click("Finalizar orden");

      await screen.findByRole("heading", { name: /Lista: Orden N° 3 cerrada/ });
      expect(sent[0]?.failure_id).toBeNull();
      expect(sent[0]?.checklist).toEqual([
        { check_item_id: FILTROS, result: "ok", observation: null, requires_repair: false },
        { check_item_id: DRENAJE, result: "ok", observation: null, requires_repair: false },
      ]);
    });

    it("Con falla pide qué encontraron y requiere reparación pide la falla", async () => {
      const sent = stubApi(undefined, conChecklist);
      renderClosure();
      await screen.findByRole("list", { name: "Checklist de mantenimiento" });

      await fillMaintenance();
      await user.click(within(paso("Limpieza de filtros")).getByRole("button", { name: "OK" }));
      await user.click(
        within(paso("Revisión del drenaje")).getByRole("button", { name: "Con falla" }),
      );
      await click("Requiere reparación");
      await click("Finalizar orden");

      const alerta = screen.getByRole("alert");
      expect(alerta).toHaveTextContent("Escribí qué encontraste en cada ítem con falla.");
      expect(alerta).toHaveTextContent("Elegí la falla.");
      expect(sent).toHaveLength(0);

      await user.type(screen.getByLabelText("¿Qué encontraron?"), "Bandeja tapada");
      await user.selectOptions(screen.getByRole("combobox", { name: /Falla/ }), "No enfría");
      await click("Carga de gas");
      await click("Finalizar orden");

      await screen.findByRole("heading", { name: /Lista: Orden N° 3 cerrada/ });
      expect(sent[0]?.failure_id).toBe(FAILURE);
      expect(sent[0]?.checklist).toEqual([
        { check_item_id: FILTROS, result: "ok", observation: null, requires_repair: false },
        {
          check_item_id: DRENAJE,
          result: "not_ok",
          observation: "Bandeja tapada",
          requires_repair: true,
        },
      ]);
    });

    it("con No se pudo hacer no muestra ni manda el checklist", async () => {
      const sent = stubApi(undefined, conChecklist);
      renderClosure();
      await screen.findByRole("list", { name: "Checklist de mantenimiento" });

      await click("Ana Ficticia");
      await click("Cliente ausente o sin acceso");

      expect(
        screen.queryByRole("list", { name: "Checklist de mantenimiento" }),
      ).not.toBeInTheDocument();
      await click("Cerrar como no realizada");
      await screen.findByRole("heading", { name: /Lista:/ });
      expect(sent[0]?.checklist).toEqual([]);
    });
  });
});
