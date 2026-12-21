import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ClientSummary, Equipment, Site } from "../clients/types";
import type { Crew } from "../crews/types";
import { businessToday, nextDay } from "./labels";
import { OrdersPage } from "./OrdersPage";
import type { ClosureDetail, OrderListItem, WorkOrder } from "./types";

const SANATORIO: ClientSummary = {
  id: "c1",
  number: "10642",
  name: "Sanatorio Ficticio",
  segment: "healthcare",
};
const HOTEL: ClientSummary = { id: "c2", number: "7", name: "Hotel Inventado", segment: "hotel" };
const CLIENTES = [HOTEL, SANATORIO];
const MAPS = "https://www.google.com/maps/search/?api=1&query=";
const CENTRAL: Site = {
  id: "s1",
  client_id: "c1",
  label: "Central",
  address: "Av. Belgrano 123",
  reference: null,
  is_active: true,
  equipment_count: 0,
  map_url: `${MAPS}x`,
};
const ANEXO: Site = { ...CENTRAL, id: "s2", label: "Anexo", address: "Ruta 9" };
const VIEJO: Site = { ...CENTRAL, id: "s3", label: "Viejo", is_active: false };
// Equipos de Central (E04-12): la API los filtra por domicilio.
const EQUIPO_1: Equipment = {
  id: "e1",
  client_site_id: "s1",
  equipment_type_id: "t1",
  internal_code: "EA1064201",
  location_note: "Sala de máquinas",
  brand: "Marca Ficticia",
  model: "X1",
  serial_number: null,
  notes: null,
  capacity_frigorias: null,
  refrigerant: null,
  power_supply: null,
};
const EQUIPO_2: Equipment = {
  ...EQUIPO_1,
  id: "e2",
  internal_code: "EA1064202",
  location_note: "Cocina",
  brand: null,
  model: null,
};
const TIPOS_EQUIPO = [{ id: "t1", name: "Aire acondicionado", is_active: true }];
const TIPOS = [
  { id: "w1", name: "Reparación", is_active: true },
  { id: "w2", name: "Service", is_active: true },
];
const PENDIENTE: OrderListItem = {
  id: "o1",
  number: 7,
  status: "pending",
  workshop_stage: null,
  client_id: "c1",
  client_name: "Sanatorio Ficticio",
  client_site_id: "s1",
  site_label: "Central",
  site_address: "Av. Belgrano 123",
  work_type_name: "Reparación",
  description: "No enfría",
  created_at: "2026-10-05T13:00:00Z",
  returned: null,
  assignment: null,
  cancellation: null,
  completed: null,
  billing_overdue: false,
  equipment: null,
};
const OTRA_PENDIENTE: OrderListItem = {
  ...PENDIENTE,
  id: "o2",
  number: 8,
  site_label: null,
  site_address: "Ruta 9",
  work_type_name: "Service",
  created_at: "2026-10-20T13:00:00Z",
};
// La API devuelve solo las activas, ya ordenadas (E02-09).
const ESCUADRILLAS: Crew[] = [
  {
    id: "c1",
    name: "Escuadrilla 1",
    is_active: true,
    app_user: { id: "u1", full_name: "Celular 1", email: "c1@ot-demo.com", is_active: true },
  },
  { id: "c2", name: "Escuadrilla 2", is_active: true, app_user: null },
];
const CREADA: WorkOrder = {
  id: "o9",
  number: 9,
  kind: "on_site",
  source: "manual",
  status: "pending",
  client_id: "c1",
  client_site_id: "s1",
  work_type_id: "w1",
  channel: "whatsapp",
  description: "Pierde agua",
  requester_name: null,
  requester_area: null,
  equipment_id: null,
  workshop_stage: null,
  created_at: "2026-10-26T13:00:00Z",
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const EN_CURSO: OrderListItem = {
  ...PENDIENTE,
  id: "o4",
  number: 4,
  status: "in_progress",
  assignment: { crew_name: "Escuadrilla 1", scheduled_for: "2026-10-27", return_reason: null },
};
const ASIGNADA: OrderListItem = {
  ...EN_CURSO,
  id: "o5",
  number: 5,
  status: "assigned",
  assignment: { crew_name: "Escuadrilla 2", scheduled_for: "2026-10-29", return_reason: null },
};
const TERMINADA: OrderListItem = {
  ...PENDIENTE,
  id: "o3",
  number: 3,
  status: "done",
  completed: { crew_name: "Escuadrilla 1", closed_at: "2026-10-26T18:00:00Z" },
};
const IMPORTES = {
  parts_amount: "1500.50",
  repairs_amount: "800.00",
  labor_amount: "0.00",
  charges_amount: "0.00",
  total: "1500.50",
  updated_by_name: null,
  updated_at: null,
  invoice: null,
  payment: null,
};
const FACTURA = {
  id: "f1",
  number: "A-0001-00000123",
  issued_on: "2026-11-10",
  created_by_name: "Admin Ficticia",
  order_numbers: [8],
};
const FACTURADA: OrderListItem = {
  ...TERMINADA,
  id: "o8",
  number: 8,
  status: "invoiced",
  billing: { ...IMPORTES, invoice: FACTURA },
};
const CIERRE: ClosureDetail = {
  outcome: "done",
  closed_at: "2026-10-26T18:00:00Z",
  closed_by_name: "Celular 1",
  crew_name: "Escuadrilla 1",
  technicians: ["Ana Ficticia", "Beto Inventado"],
  tasks: ["Carga de gas", "Limpieza de filtros"],
  failure: "Pérdida de gas",
  failure_is_other: false,
  repairs: [{ name: "Soldadura en la cañería", is_other: false }],
  equipment_condition: "working_with_notes",
  not_done_reason: null,
  observation: "Revisar en un mes.",
  photos: [],
  signature: null,
  no_signature_reason: null,
  no_signature_text: null,
  checklist: [],
};
const CANCELADA: OrderListItem = {
  ...PENDIENTE,
  id: "o6",
  number: 6,
  status: "cancelled",
  cancellation: {
    reason: "other",
    reason_text: "Se mudó el local",
    cancelled_by_name: "Admin Ficticia",
    cancelled_at: "2026-10-26T15:00:00Z",
  },
};

function pendingPage(items: OrderListItem[], total = items.length, offset = 0) {
  return { items, total, limit: 50, offset };
}

type Handler = (request: Request, url: URL) => Response | Promise<Response | undefined> | undefined;

/** Mock de fetch con lo mínimo para el alta; cada test pisa lo que necesita. */
function mockApi(handler: Handler = () => undefined, sites: Site[] = [CENTRAL]) {
  const fetchMock = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    const response = await handler(request, url);
    if (response) {
      return response;
    }
    if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
      const q = (url.searchParams.get("q") ?? "").toLowerCase();
      const items = CLIENTES.filter((c) => c.name.toLowerCase().includes(q) || c.number === q);
      return json({ items, total: items.length, limit: 20, offset: 0 });
    }
    if (url.pathname.endsWith("/sites")) {
      return json(sites);
    }
    if (url.pathname.endsWith("/admin/work-types")) {
      return json(TIPOS);
    }
    if (url.pathname.endsWith("/admin/crews")) {
      return json(ESCUADRILLAS);
    }
    if (url.pathname.endsWith("/equipment") && request.method === "GET") {
      return json(url.searchParams.get("site_id") === "s1" ? [EQUIPO_1, EQUIPO_2] : []);
    }
    if (url.pathname.endsWith("/admin/equipment-types")) {
      return json(TIPOS_EQUIPO);
    }
    if (url.pathname.endsWith("/admin/maintenance/templates")) {
      return json([
        { id: "t-mensual", code: "PREV_MENSUAL", name: "Mantenimiento preventivo mensual" },
        { id: "t-anual", code: "PREV_ANUAL", name: "Mantenimiento preventivo anual" },
      ]);
    }
    if (url.pathname.endsWith("/admin/orders") && request.method === "GET") {
      return json(pendingPage([]));
    }
    return json({}, 404);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function calls(fetchMock: ReturnType<typeof mockApi>, method: string, pathEnd: string) {
  return fetchMock.mock.calls
    .map(([request]) => request as Request)
    .filter((request) => request.method === method)
    .filter((request) => new URL(request.url).pathname.endsWith(pathEnd));
}

/** Pedidos del listado de un estado, sin contar los de las cifras (que piden una sola orden). */
function listados(fetchMock: ReturnType<typeof mockApi>, status: string) {
  return calls(fetchMock, "GET", "/admin/orders").filter((request) => {
    const params = new URL(request.url).searchParams;
    return params.get("status") === status && params.get("limit") !== "1";
  });
}

function renderOrders() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <OrdersPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

const ESTADOS: Record<string, string> = {
  pending: "Pendientes",
  assigned: "Asignadas",
  in_progress: "En curso",
  done: "Terminadas",
  cancelled: "Canceladas",
};

/** El alta está detrás del botón "Nueva orden". */
async function abrirAlta() {
  await userEvent.click(screen.getByRole("button", { name: "Nueva orden" }));
}

/** Las acciones secundarias están en el menú de tres puntos de la tarjeta. */
async function abrirMenu(user: ReturnType<typeof userEvent.setup>, numero: number) {
  await user.click(
    await screen.findByRole("button", { name: `Más acciones de la orden N° ${numero}` }),
  );
}

// Sección y no formulario: adentro va también el alta de domicilio, que es otro formulario.
function formulario() {
  return screen.getByRole("region", { name: "Nueva orden" });
}

async function elegirCliente(user: ReturnType<typeof userEvent.setup>) {
  await user.type(within(formulario()).getByLabelText("Cliente"), "sanatorio");
  await user.click(await screen.findByRole("button", { name: /Elegir Sanatorio Ficticio/ }));
}

async function completarPedido(user: ReturnType<typeof userEvent.setup>) {
  const form = formulario();
  await user.selectOptions(await within(form).findByLabelText("Tipo de trabajo"), "w1");
  await user.selectOptions(within(form).getByLabelText("Canal"), "whatsapp");
  await user.type(within(form).getByLabelText("Descripción del pedido"), "Pierde agua");
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("OrdersPage", () => {
  it("lista las pendientes con número, cliente, domicilio, tipo y fecha", async () => {
    mockApi((request, url) =>
      url.pathname.endsWith("/admin/orders") && request.method === "GET"
        ? json(pendingPage([PENDIENTE, OTRA_PENDIENTE]))
        : undefined,
    );
    renderOrders();

    const tabla = await screen.findByRole("list", { name: "Órdenes pendientes" });
    const filas = within(tabla).getAllByRole("listitem");
    expect(filas).toHaveLength(2);
    expect(within(filas[0]).getByText("N° 7")).toBeInTheDocument();
    expect(within(filas[0]).getByText("Sanatorio Ficticio")).toBeInTheDocument();
    expect(within(filas[0]).getByText("Central")).toBeInTheDocument();
    expect(within(filas[0]).getByText("Reparación")).toBeInTheDocument();
    expect(within(filas[0]).getByText("05/10/2026")).toBeInTheDocument();
    expect(within(filas[1]).getByText("Ruta 9")).toBeInTheDocument();
  });

  it("indica por qué volvió de la escuadrilla", async () => {
    const otraVisita: OrderListItem = {
      ...PENDIENTE,
      returned: {
        crew_id: "c1",
        crew_name: "Escuadrilla 1",
        closed_at: "2026-10-27T14:00:00Z",
        outcome: "needs_revisit",
        not_done_reason: null,
        observation: "Falta el capacitor.",
      },
    };
    const noSePudo: OrderListItem = {
      ...OTRA_PENDIENTE,
      returned: {
        crew_id: "c2",
        crew_name: "Escuadrilla 2",
        closed_at: "2026-10-26T14:00:00Z",
        outcome: "not_done",
        not_done_reason: "client_absent",
        observation: null,
      },
    };
    mockApi((request, url) =>
      url.pathname.endsWith("/admin/orders") && request.method === "GET"
        ? json(pendingPage([otraVisita, noSePudo, { ...PENDIENTE, id: "o3", number: 9 }]))
        : undefined,
    );
    renderOrders();

    const tabla = await screen.findByRole("list", { name: "Órdenes pendientes" });
    expect(
      within(tabla).getByText(
        "Volvió de Escuadrilla 1 el 27/10/2026: Requiere otra visita. Falta el capacitor.",
      ),
    ).toBeInTheDocument();
    expect(
      within(tabla).getByText(
        "Volvió de Escuadrilla 2 el 26/10/2026: No se pudo hacer. Cliente ausente o sin acceso",
      ),
    ).toBeInTheDocument();
    // Tres órdenes y dos con el motivo: la que nunca salió no tiene.
    expect(within(tabla).getAllByRole("listitem")).toHaveLength(3);
  });

  it("avisa cuando no hay pendientes", async () => {
    mockApi();
    renderOrders();

    expect(await screen.findByText("No hay órdenes pendientes.")).toBeInTheDocument();
  });

  it("al entrar al campo despliega los clientes sin escribir nada", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi();
    renderOrders();
    await abrirAlta();

    await user.click(within(formulario()).getByLabelText("Cliente"));

    expect(await screen.findByRole("button", { name: /Elegir Hotel Inventado/ })).toBeVisible();
    expect(screen.getByRole("button", { name: /Elegir Sanatorio Ficticio/ })).toBeVisible();
    const [pedido] = calls(fetchMock, "GET", "/admin/clients");
    expect(new URL(pedido.url).searchParams.get("q")).toBeNull();
  });

  it("filtra la lista mientras se escribe, también por número", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi();
    renderOrders();
    await abrirAlta();
    const campo = within(formulario()).getByLabelText("Cliente");

    await user.type(campo, "hot");
    await waitFor(() =>
      expect(screen.queryByRole("button", { name: /Elegir Sanatorio/ })).not.toBeInTheDocument(),
    );
    expect(screen.getByRole("button", { name: /Elegir Hotel Inventado/ })).toBeVisible();

    await user.clear(campo);
    await user.type(campo, "10642");
    expect(await screen.findByRole("button", { name: /Elegir Sanatorio/ })).toBeVisible();
    const pedidos = calls(fetchMock, "GET", "/admin/clients");
    expect(new URL(pedidos[pedidos.length - 1].url).searchParams.get("q")).toBe("10642");
  });

  it("avisa cuando hay más clientes que los que se muestran", async () => {
    const user = userEvent.setup();
    mockApi((request, url) =>
      url.pathname.endsWith("/admin/clients") && request.method === "GET"
        ? json({ items: CLIENTES, total: 45, limit: 20, offset: 0 })
        : undefined,
    );
    renderOrders();
    await abrirAlta();

    await user.click(within(formulario()).getByLabelText("Cliente"));

    expect(
      await screen.findByText("Hay 43 clientes más: seguí escribiendo para encontrarlo."),
    ).toBeInTheDocument();
  });

  it("crea el cliente desde la orden y queda elegido", async () => {
    const user = userEvent.setup();
    const NUEVO = { ...SANATORIO, id: "c9", number: "11", name: "Bar Nuevo" };
    const fetchMock = mockApi((request, url) =>
      url.pathname.endsWith("/admin/clients") && request.method === "POST"
        ? json({ ...NUEVO, tax_id: null, tax_condition: null, notes: null }, 201)
        : undefined,
    );
    renderOrders();
    await abrirAlta();

    await user.type(within(formulario()).getByLabelText("Cliente"), "Bar Nuevo");
    expect(await screen.findByText("No hay clientes con ese nombre.")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Crear cliente nuevo" }));
    expect(screen.getByLabelText("Nombre o razón social")).toHaveValue("Bar Nuevo");
    await user.click(screen.getByRole("button", { name: "Crear cliente" }));

    expect(await screen.findByText("Bar Nuevo")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Cambiar cliente" })).toBeInTheDocument();
    const [post] = calls(fetchMock, "POST", "/admin/clients");
    expect(await post.json()).toMatchObject({ name: "Bar Nuevo" });
  });

  it("crea una orden con un cliente de un solo domicilio, que se completa solo", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi((request, url) =>
      url.pathname.endsWith("/admin/orders") && request.method === "POST"
        ? json(CREADA, 201)
        : undefined,
    );
    renderOrders();
    await abrirAlta();

    await elegirCliente(user);
    const form = formulario();
    expect(await within(form).findByText("Domicilio: Central")).toBeInTheDocument();
    await completarPedido(user);
    await user.type(within(form).getByLabelText("Quién pidió"), "Jefa de mantenimiento");
    await user.type(within(form).getByLabelText("Dónde"), "Piso 3");
    await user.click(within(form).getByRole("button", { name: "Crear orden" }));

    expect(await screen.findByText("Orden N° 9 creada.")).toBeInTheDocument();
    const [post] = calls(fetchMock, "POST", "/admin/orders");
    expect(await post.json()).toEqual({
      client_id: "c1",
      client_site_id: "s1",
      work_type_id: "w1",
      channel: "whatsapp",
      description: "Pierde agua",
      requester_name: "Jefa de mantenimiento",
      requester_area: "Piso 3",
      equipment_id: null,
      kind: "on_site",
      maintenance_template_id: null,
    });
    // Se refresca el listado de pendientes.
    await waitFor(() => expect(listados(fetchMock, "pending")).toHaveLength(2));
    // El formulario queda listo para el próximo pedido, sin la búsqueda anterior.
    expect(within(form).getByLabelText("Cliente")).toHaveValue("");
    expect(within(form).queryByRole("button", { name: /Elegir/ })).not.toBeInTheDocument();
    expect(within(form).getByLabelText("Descripción del pedido")).toHaveValue("");
  });

  // E06-01: la oficina crea una orden de taller.
  it("crea una orden de taller", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi((request, url) =>
      url.pathname.endsWith("/admin/orders") && request.method === "POST"
        ? json({ ...CREADA, kind: "workshop", workshop_stage: "pickup" }, 201)
        : undefined,
    );
    renderOrders();
    await abrirAlta();
    const form = formulario();
    await elegirCliente(user);
    await within(form).findByText("Domicilio: Central");
    await completarPedido(user);
    await user.selectOptions(within(form).getByLabelText("Tipo de orden"), "workshop");
    await user.click(within(form).getByRole("button", { name: "Crear orden" }));

    await screen.findByText(/creada\./);
    const [post] = calls(fetchMock, "POST", "/admin/orders");
    expect((await post.json()).kind).toBe("workshop");
  });

  // E07-11: un mantenimiento cargado a mano elige su tipo y lleva ese checklist.
  it("crea una orden de mantenimiento con su checklist", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi((request, url) =>
      url.pathname.endsWith("/admin/orders") && request.method === "POST"
        ? json(CREADA, 201)
        : undefined,
    );
    renderOrders();
    await abrirAlta();
    const form = formulario();
    await elegirCliente(user);
    await within(form).findByText("Domicilio: Central");
    await completarPedido(user);
    const checklist = within(form).getByLabelText("Checklist de mantenimiento");
    expect(checklist).toHaveValue("");
    await within(form).findByRole("option", { name: "Preventivo anual" });
    await user.selectOptions(checklist, "t-anual");
    await user.click(within(form).getByRole("button", { name: "Crear orden" }));

    await screen.findByText(/creada\./);
    const [post] = calls(fetchMock, "POST", "/admin/orders");
    expect((await post.json()).maintenance_template_id).toBe("t-anual");
  });

  // Una de taller no lleva checklist: el campo no se ofrece.
  it("una orden de taller no ofrece checklist", async () => {
    const user = userEvent.setup();
    mockApi();
    renderOrders();
    await abrirAlta();
    const form = formulario();
    await elegirCliente(user);
    await within(form).findByText("Domicilio: Central");
    await user.selectOptions(within(form).getByLabelText("Tipo de orden"), "workshop");

    expect(within(form).queryByLabelText("Checklist de mantenimiento")).not.toBeInTheDocument();
  });

  it("con varios domicilios hay que elegir uno; los inactivos no se ofrecen", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi(
      (request, url) =>
        url.pathname.endsWith("/admin/orders") && request.method === "POST"
          ? json(CREADA, 201)
          : undefined,
      [CENTRAL, ANEXO, VIEJO],
    );
    renderOrders();
    await abrirAlta();

    await elegirCliente(user);
    const form = formulario();
    const domicilio = await within(form).findByLabelText("Domicilio");
    expect(domicilio).toHaveValue("");
    expect(within(domicilio).queryByRole("option", { name: "Viejo" })).not.toBeInTheDocument();
    await completarPedido(user);
    await user.click(within(form).getByRole("button", { name: "Crear orden" }));

    expect(await within(form).findByRole("alert")).toHaveTextContent("Falta el domicilio.");
    expect(calls(fetchMock, "POST", "/admin/orders")).toHaveLength(0);

    await user.selectOptions(domicilio, "s2");
    await user.click(within(form).getByRole("button", { name: "Crear orden" }));
    await screen.findByText("Orden N° 9 creada.");
    const [post] = calls(fetchMock, "POST", "/admin/orders");
    expect((await post.json()).client_site_id).toBe("s2");
  });

  it("sin domicilio activo, deja agregarlo sin salir de la pantalla", async () => {
    const user = userEvent.setup();
    let sitios: Site[] = [VIEJO];
    const fetchMock = mockApi((request, url) => {
      if (url.pathname.endsWith("/sites") && request.method === "POST") {
        sitios = [VIEJO, CENTRAL];
        return json(CENTRAL, 201);
      }
      if (url.pathname.endsWith("/sites")) {
        return json(sitios);
      }
      return undefined;
    });
    renderOrders();
    await abrirAlta();

    await elegirCliente(user);
    const form = formulario();
    expect(await within(form).findByText(/El cliente no tiene domicilios activos/)).toBeVisible();
    const alta = screen.getByRole("form", { name: "Agregar domicilio" });
    await user.type(within(alta).getByLabelText("Dirección"), "Av. Belgrano 123");
    await user.click(within(alta).getByRole("button", { name: "Agregar domicilio" }));

    expect(await within(form).findByText("Domicilio: Central")).toBeInTheDocument();
    const [post] = calls(fetchMock, "POST", "/admin/clients/c1/sites");
    expect((await post.json()).address).toBe("Av. Belgrano 123");
  });

  it("indica todos los datos que faltan", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi();
    renderOrders();
    await abrirAlta();

    await user.click(within(formulario()).getByRole("button", { name: "Crear orden" }));

    expect(await within(formulario()).findByRole("alert")).toHaveTextContent(
      "Falta el cliente, el tipo de trabajo, el canal y la descripción.",
    );
    expect(calls(fetchMock, "POST", "/admin/orders")).toHaveLength(0);
  });

  it("muestra el error del backend", async () => {
    const user = userEvent.setup();
    mockApi((request, url) =>
      url.pathname.endsWith("/admin/orders") && request.method === "POST"
        ? json(
            {
              detail: {
                code: "work_type_inactive",
                message: "El tipo de trabajo está desactivado.",
              },
            },
            422,
          )
        : undefined,
    );
    renderOrders();
    await abrirAlta();

    await elegirCliente(user);
    await within(formulario()).findByText("Domicilio: Central");
    await completarPedido(user);
    await user.click(within(formulario()).getByRole("button", { name: "Crear orden" }));

    expect(await within(formulario()).findByRole("alert")).toHaveTextContent(
      "El tipo de trabajo está desactivado.",
    );
  });

  it("deja cambiar el cliente elegido", async () => {
    const user = userEvent.setup();
    mockApi();
    renderOrders();
    await abrirAlta();

    await elegirCliente(user);
    await user.click(within(formulario()).getByRole("button", { name: "Cambiar cliente" }));

    expect(within(formulario()).getByLabelText("Cliente")).toHaveValue("");
    expect(within(formulario()).queryByText("Domicilio: Central")).not.toBeInTheDocument();
  });

  describe("asignar", () => {
    function conPendiente(post?: (request: Request) => Response) {
      let asignada = false;
      return mockApi((request, url) => {
        if (url.pathname.endsWith("/assignment") && request.method === "POST") {
          const response = post
            ? post(request)
            : json(
                {
                  id: "a1",
                  work_order_id: "o1",
                  crew_id: "c2",
                  scheduled_for: "2099-01-15",
                  assigned_at: "2026-10-26T13:00:00Z",
                },
                201,
              );
          asignada = response.ok;
          return response;
        }
        if (url.pathname.endsWith("/admin/orders") && request.method === "GET") {
          return json(pendingPage(asignada ? [] : [PENDIENTE]));
        }
        return undefined;
      });
    }

    async function abrirAsignar(user: ReturnType<typeof userEvent.setup>) {
      await user.click(await screen.findByRole("button", { name: "Asignar la orden N° 7" }));
      return screen.getByRole("form", { name: "Asignar la orden N° 7" });
    }

    it("ofrece las escuadrillas activas y marca las que no tienen celular", async () => {
      const user = userEvent.setup();
      conPendiente();
      renderOrders();

      const form = await abrirAsignar(user);
      const escuadrilla = within(form).getByLabelText("Escuadrilla");
      await waitFor(() =>
        expect(
          within(escuadrilla)
            .getAllByRole("option")
            .map((o) => o.textContent),
        ).toEqual(["Elegí una escuadrilla", "Escuadrilla 1", "Escuadrilla 2 (sin celular)"]),
      );
      expect(within(form).getByLabelText("Fecha prevista")).toHaveAttribute("min");
    });

    it("asigna con escuadrilla y fecha y la orden sale del listado", async () => {
      const user = userEvent.setup();
      const fetchMock = conPendiente();
      renderOrders();

      const form = await abrirAsignar(user);
      await user.selectOptions(await within(form).findByLabelText("Escuadrilla"), "c2");
      await user.type(within(form).getByLabelText("Fecha prevista"), "2099-01-15");
      await user.click(within(form).getByRole("button", { name: "Confirmar asignación" }));

      expect(
        await screen.findByText("Orden N° 7 asignada a Escuadrilla 2 para el 15/01/2099."),
      ).toBeInTheDocument();
      const [post] = calls(fetchMock, "POST", "/admin/orders/o1/assignment");
      expect(await post.json()).toEqual({ crew_id: "c2", scheduled_for: "2099-01-15" });
      expect(await screen.findByText("No hay órdenes pendientes.")).toBeInTheDocument();
    });

    it("indica lo que falta sin llamar a la API", async () => {
      const user = userEvent.setup();
      const fetchMock = conPendiente();
      renderOrders();

      const form = await abrirAsignar(user);
      await user.click(within(form).getByRole("button", { name: "Confirmar asignación" }));

      expect(within(form).getByRole("alert")).toHaveTextContent(
        "Falta la escuadrilla y la fecha prevista.",
      );
      expect(calls(fetchMock, "POST", "/assignment")).toHaveLength(0);
    });

    it("muestra el error del backend", async () => {
      const user = userEvent.setup();
      conPendiente(() =>
        json(
          {
            detail: {
              code: "scheduled_date_in_past",
              message: "La fecha prevista no puede ser anterior a hoy.",
            },
          },
          422,
        ),
      );
      renderOrders();

      const form = await abrirAsignar(user);
      await user.selectOptions(await within(form).findByLabelText("Escuadrilla"), "c1");
      await user.type(within(form).getByLabelText("Fecha prevista"), "2099-01-15");
      await user.click(within(form).getByRole("button", { name: "Confirmar asignación" }));

      expect(await within(form).findByRole("alert")).toHaveTextContent(
        "La fecha prevista no puede ser anterior a hoy.",
      );
    });

    // E07-04: la de mantenimiento trae la escuadrilla del plan y el día de la visita.
    it("una de mantenimiento viene con la escuadrilla y el día del plan", async () => {
      const user = userEvent.setup();
      mockApi((request, url) =>
        url.pathname.endsWith("/admin/orders") && request.method === "GET"
          ? json(
              pendingPage([
                {
                  ...PENDIENTE,
                  maintenance: {
                    due_on: "2099-01-15",
                    every_months: 12,
                    crew_id: "c1",
                    template_name: "Mantenimiento preventivo anual",
                  },
                },
              ]),
            )
          : undefined,
      );
      renderOrders();

      // E07-10: con su tipo.
      expect(
        await screen.findByText("Mantenimiento preventivo anual · para el 15/01/2099"),
      ).toBeInTheDocument();
      const form = await abrirAsignar(user);
      await waitFor(() => expect(within(form).getByLabelText("Escuadrilla")).toHaveValue("c1"));
      expect(within(form).getByLabelText("Fecha prevista")).toHaveValue("2099-01-15");
    });

    it("se puede cancelar", async () => {
      const user = userEvent.setup();
      conPendiente();
      renderOrders();

      const form = await abrirAsignar(user);
      await user.click(within(form).getByRole("button", { name: "Cancelar" }));

      expect(screen.queryByRole("form", { name: "Asignar la orden N° 7" })).not.toBeInTheDocument();
    });
  });
  describe("listado por estado", () => {
    function porEstado(cierre: ClosureDetail = CIERRE) {
      return mockApi((request, url) => {
        if (url.pathname.endsWith("/admin/orders/o3/closure")) {
          return json(cierre);
        }
        if (url.pathname.endsWith("/billing") && request.method === "GET") {
          return json(IMPORTES);
        }
        if (url.pathname.endsWith("/charges") && request.method === "GET") {
          return json([]);
        }
        if (url.pathname.endsWith("/admin/orders/o3/repairs")) {
          return json({
            approved: false,
            visits: [],
            lines: [
              {
                id: "rl1",
                repair_id: "r1",
                name: "Carga de gas",
                closure_id: "c1",
                visit_closed_at: "2026-10-26T18:00:00Z",
                unit_price: "800.00",
                added_by_name: "Celular 1",
              },
            ],
            others: [],
            total: "800.00",
          });
        }
        if (url.pathname.endsWith("/admin/orders/o3/materials")) {
          return json({
            approved: true,
            approved_at: "2026-10-30T15:00:00Z",
            lines: [],
            total: "1500.50",
          });
        }
        if (!(url.pathname.endsWith("/admin/orders") && request.method === "GET")) {
          return undefined;
        }
        const items: Record<string, OrderListItem[]> = {
          pending: [PENDIENTE],
          assigned: [ASIGNADA],
          in_progress: [EN_CURSO],
          done: [TERMINADA],
          invoiced: [FACTURADA],
          cancelled: [CANCELADA],
        };
        return json(pendingPage(items[url.searchParams.get("status") ?? ""] ?? []));
      });
    }

    it("muestra asignadas y en curso con escuadrilla y fecha, y solo se pueden cancelar", async () => {
      const user = userEvent.setup();
      const fetchMock = porEstado();
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Asignadas" }));

      const tabla = await screen.findByRole("list", { name: "Órdenes asignadas" });
      const [fila] = within(tabla).getAllByRole("listitem");
      expect(within(fila).getByText("Escuadrilla 2")).toBeInTheDocument();
      expect(within(fila).getByText("29/10/2026")).toBeInTheDocument();
      expect(
        within(fila).getByRole("button", { name: "Más acciones de la orden N° 5" }),
      ).toBeVisible();
      expect(within(fila).queryByRole("button", { name: /Asignar/ })).not.toBeInTheDocument();
      const [ultima] = listados(fetchMock, "assigned").slice(-1);
      expect(new URL(ultima.url).searchParams.get("status")).toBe("assigned");

      await user.click(screen.getByRole("button", { name: "En curso" }));
      const enCurso = await screen.findByRole("list", { name: "Órdenes en curso" });
      expect(within(enCurso).getByText("Escuadrilla 1")).toBeInTheDocument();
    });

    // E04-06: el número de la tarjeta abre el detalle de la orden.
    it("el número de la orden lleva a su detalle", async () => {
      porEstado();
      renderOrders();

      const link = await screen.findByRole("link", { name: "Ver el detalle de la orden N° 7" });
      expect(link).toHaveAttribute("href", `/ordenes/${PENDIENTE.id}`);
    });

    // E06-07: los equipos en el galpón, con su etapa.
    it("muestra los equipos en el galpón con su etapa", async () => {
      const user = userEvent.setup();
      const fetchMock = mockApi((_request, url) =>
        url.pathname.endsWith("/admin/orders/in-workshop")
          ? json(pendingPage([{ ...PENDIENTE, workshop_stage: "workshop" }]))
          : undefined,
      );
      renderOrders();

      await user.click(await screen.findByRole("button", { name: "En el galpón" }));

      const lista = await screen.findByRole("list", { name: "Órdenes en el galpón" });
      expect(within(lista).getByText("Taller · Galpón")).toBeInTheDocument();
      // Pendiente para la etapa siguiente: se asigna como cualquier otra.
      expect(
        within(lista).getByRole("button", { name: "Asignar la orden N° 7" }),
      ).toBeInTheDocument();
      expect(calls(fetchMock, "GET", "/admin/orders/in-workshop").length).toBeGreaterThan(0);
    });

    it("muestra cuántas hay en cada estado y las escuadrillas activas", async () => {
      porEstado();
      renderOrders();

      for (const nombre of ["Pendientes", "Asignadas", "En curso", "Terminadas"]) {
        expect(await screen.findByLabelText(`${nombre}: 1`)).toBeInTheDocument();
      }
      const escuadrillas = within(screen.getByRole("region", { name: "Escuadrillas activas" }));
      expect(await escuadrillas.findByText("Escuadrilla 1")).toBeInTheDocument();
      expect(escuadrillas.getByText("Celular 1")).toBeInTheDocument();
      expect(escuadrillas.getByText("Sin celular")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Pendientes" })).toHaveAttribute(
        "aria-pressed",
        "true",
      );
    });

    it("muestra las terminadas con escuadrilla y fecha de cierre, sin cancelar", async () => {
      const user = userEvent.setup();
      porEstado();
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Terminadas" }));

      const tabla = await screen.findByRole("list", { name: "Órdenes terminadas" });
      const [fila] = within(tabla).getAllByRole("listitem");
      expect(within(fila).getByText("Escuadrilla 1")).toBeInTheDocument();
      expect(within(fila).getByText("26/10/2026")).toBeInTheDocument();
      expect(within(fila).queryByRole("button", { name: /Cancelar/ })).not.toBeInTheDocument();
    });

    // E04-09: las terminadas sin facturar; las de más de una semana se destacan (E04-05).
    it("la terminada figura sin facturar y la demorada se destaca", async () => {
      const user = userEvent.setup();
      const fetchMock = porEstado();
      const original = fetchMock.getMockImplementation()!;
      fetchMock.mockImplementation(async (request: Request) => {
        const url = new URL(request.url);
        if (url.pathname.endsWith("/admin/orders") && url.searchParams.get("status") === "done") {
          return json(
            pendingPage([TERMINADA, { ...TERMINADA, id: "o9", number: 9, billing_overdue: true }]),
          );
        }
        return original(request);
      });
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Terminadas" }));

      const tabla = await screen.findByRole("list", { name: "Órdenes terminadas" });
      const [fila, demorada] = within(tabla).getAllByRole("listitem");
      expect(within(fila).getByText("Sin facturar")).toBeInTheDocument();
      expect(
        within(demorada).getByText("Terminada sin facturar hace más de una semana"),
      ).toBeInTheDocument();
    });

    it("filtra el panel por escuadrilla y período", async () => {
      const user = userEvent.setup();
      const fetchMock = porEstado();
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.selectOptions(await screen.findByLabelText("Escuadrilla"), "c1");
      await user.type(screen.getByLabelText("Creada desde"), "2026-11-01");

      await waitFor(() => {
        const [ultima] = listados(fetchMock, "pending").slice(-1);
        const params = new URL(ultima.url).searchParams;
        expect(params.get("crew_id")).toBe("c1");
        expect(params.get("created_from")).toBe("2026-11-01");
      });
    });

    it("factura varias terminadas juntas y descarga el detalle", async () => {
      const user = userEvent.setup();
      Object.assign(URL, { createObjectURL: () => "blob:x", revokeObjectURL: () => undefined });
      const fetchMock = porEstado();
      const original = fetchMock.getMockImplementation()!;
      fetchMock.mockImplementation(async (request: Request) => {
        const url = new URL(request.url);
        if (url.pathname.endsWith(`/admin/invoices/${FACTURA.id}/pdf`)) {
          return new Response(new Blob(["%PDF"]), {
            headers: { "Content-Type": "application/pdf" },
          });
        }
        if (url.pathname.endsWith("/admin/invoices") && request.method === "POST") {
          return json({ ...FACTURA, order_numbers: [3, 9] }, 201);
        }
        if (url.pathname.endsWith("/admin/orders") && url.searchParams.get("status") === "done") {
          return json(pendingPage([TERMINADA, { ...TERMINADA, id: "o9", number: 9 }]));
        }
        return original(request);
      });
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Terminadas" }));
      await user.click(
        await screen.findByRole("checkbox", { name: "Elegir la orden N° 3 para facturar" }),
      );
      await user.click(
        screen.getByRole("checkbox", { name: "Elegir la orden N° 9 para facturar" }),
      );
      await user.click(screen.getByRole("button", { name: "Facturar elegidas" }));
      await user.type(screen.getByLabelText("N° de factura"), "A-0001-00000123");
      await user.click(screen.getByRole("button", { name: "Registrar factura" }));

      expect(await screen.findByText(/Factura A-0001-00000123 registrada/)).toBeInTheDocument();
      const [post] = calls(fetchMock, "POST", "/admin/invoices");
      expect(await post.json()).toEqual({
        number: "A-0001-00000123",
        issued_on: businessToday(),
        order_ids: ["o3", "o9"],
      });
      await waitFor(() =>
        expect(calls(fetchMock, "GET", `/admin/invoices/${FACTURA.id}/pdf`)).toHaveLength(1),
      );
    });

    it("registra el cobro de una facturada con fecha y medio", async () => {
      const user = userEvent.setup();
      const fetchMock = porEstado();
      const original = fetchMock.getMockImplementation()!;
      fetchMock.mockImplementation(async (request: Request) =>
        request.method === "POST" && new URL(request.url).pathname.endsWith("/payment")
          ? json(IMPORTES)
          : original(request),
      );
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Facturadas" }));
      const tabla = await screen.findByRole("list", { name: "Órdenes facturadas" });
      expect(within(tabla).getByText("Factura A-0001-00000123 del 10/11/2026")).toBeInTheDocument();
      await user.click(screen.getByRole("button", { name: "Registrar el cobro de la orden N° 8" }));
      await user.selectOptions(screen.getByLabelText("Medio de pago"), "transfer");
      await user.click(screen.getByRole("button", { name: "Registrar cobro" }));

      expect(await screen.findByText("Orden N° 8 cobrada.")).toBeInTheDocument();
      const [post] = calls(fetchMock, "POST", "/admin/orders/o8/payment");
      expect(await post.json()).toEqual({ paid_on: businessToday(), method: "transfer" });
    });

    it("guarda la mano de obra y agrega un cargo desde el cierre", async () => {
      const user = userEvent.setup();
      const fetchMock = porEstado();
      const original = fetchMock.getMockImplementation()!;
      fetchMock.mockImplementation(async (request: Request) => {
        const url = new URL(request.url);
        if (request.method === "PUT" && url.pathname.endsWith("/billing")) {
          return json({ ...IMPORTES, labor_amount: "2000.00", total: "3500.50" });
        }
        if (request.method === "POST" && url.pathname.endsWith("/charges")) {
          return json(
            [
              {
                id: "g1",
                description: "Visita nocturna",
                amount: "500.00",
                created_by_name: "Admin Ficticia",
                created_at: "2026-11-10T15:00:00Z",
              },
            ],
            201,
          );
        }
        return original(request);
      });
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Terminadas" }));
      await user.click(
        await screen.findByRole("button", { name: "Ver el cierre de la orden N° 3" }),
      );
      const form = await screen.findByRole("form", { name: "Mano de obra de la orden N° 3" });
      // E05-05: los materiales van arriba, en el mismo bloque de importes; no se escriben.
      const importes = screen.getByRole("region", { name: "Importes de la orden N° 3" });
      expect(within(importes).getByRole("heading", { name: "Materiales" })).toBeInTheDocument();
      // E04-16: las reparaciones van en el mismo bloque, con su total.
      const reparaciones = await within(importes).findByRole("region", {
        name: "Reparaciones de la orden N° 3",
      });
      expect(within(reparaciones).getByText(/Total reparaciones/)).toHaveTextContent(/800,00/);
      await user.type(within(form).getByLabelText("Mano de obra ($)"), "2000");
      await user.click(within(form).getByRole("button", { name: "Guardar mano de obra" }));
      expect(await within(form).findByText("Mano de obra guardada.")).toBeInTheDocument();
      const [put] = calls(fetchMock, "PUT", "/admin/orders/o3/billing");
      expect(await put.json()).toEqual({ labor_amount: "2000" });

      const cargo = screen.getByRole("form", { name: "Agregar cargo" });
      await user.type(within(cargo).getByLabelText("Descripción"), "Visita nocturna");
      await user.type(within(cargo).getByLabelText("Importe ($)"), "500");
      await user.click(within(cargo).getByRole("button", { name: "Agregar cargo" }));
      const [post] = calls(fetchMock, "POST", "/admin/orders/o3/charges");
      expect(await post.json()).toEqual({ description: "Visita nocturna", amount: "500" });
    });

    it("no envía una mano de obra inválida", async () => {
      const user = userEvent.setup();
      const fetchMock = porEstado();
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Terminadas" }));
      await user.click(
        await screen.findByRole("button", { name: "Ver el cierre de la orden N° 3" }),
      );
      const form = await screen.findByRole("form", { name: "Mano de obra de la orden N° 3" });
      await user.type(within(form).getByLabelText("Mano de obra ($)"), "-5");
      await user.click(within(form).getByRole("button", { name: "Guardar mano de obra" }));

      expect(within(form).getByRole("alert")).toHaveTextContent("Revisá el importe");
      expect(calls(fetchMock, "PUT", "/billing")).toHaveLength(0);
    });

    // E04-13: la orden de reparación sale con cliente, domicilio y la observación.
    it("abre una orden de reparación desde el cierre", async () => {
      const user = userEvent.setup();
      const fetchMock = porEstado();
      const original = fetchMock.getMockImplementation()!;
      fetchMock.mockImplementation(async (request: Request) =>
        request.method === "POST" && new URL(request.url).pathname.endsWith("/admin/orders")
          ? json({ ...CREADA, number: 12 }, 201)
          : original(request),
      );
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Terminadas" }));
      await screen.findByRole("list", { name: "Órdenes terminadas" });
      await abrirMenu(user, 3);
      await user.click(
        screen.getByRole("button", { name: "Abrir una orden de reparación desde la orden N° 3" }),
      );
      const form = await screen.findByRole("form", { name: "Orden de reparación desde la N° 3" });
      await waitFor(() =>
        expect(within(form).getByLabelText("Descripción")).toHaveValue("Revisar en un mes."),
      );
      await user.selectOptions(within(form).getByLabelText("Tipo de trabajo"), "w1");
      await user.selectOptions(within(form).getByLabelText("Canal"), "phone");
      await user.click(within(form).getByRole("button", { name: "Crear orden de reparación" }));

      expect(
        await screen.findByText("Orden de reparación N° 12 creada desde la N° 3."),
      ).toBeInTheDocument();
      const [post] = calls(fetchMock, "POST", "/admin/orders");
      expect(await post.json()).toMatchObject({
        client_id: "c1",
        client_site_id: "s1",
        description: "Revisar en un mes.",
        source_order_id: "o3",
      });
    });

    it("muestra lo que cargó la escuadrilla al cerrar", async () => {
      const user = userEvent.setup();
      porEstado();
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Terminadas" }));
      const ver = await screen.findByRole("button", { name: "Ver el cierre de la orden N° 3" });
      await user.click(ver);

      const detalle = await screen.findByLabelText("Cierre de la orden N° 3");
      const textos = within(detalle)
        .getAllByRole("definition")
        .map((dd) => dd.textContent);
      expect(textos).toEqual([
        "Resuelta",
        "Escuadrilla 1",
        "26/10/2026 por Celular 1",
        "Ana Ficticia, Beto Inventado",
        "Carga de gas, Limpieza de filtros",
        "Pérdida de gas",
        "Soldadura en la cañería",
        "Funciona con observaciones",
        "Revisar en un mes.",
      ]);
      expect(ver).toHaveTextContent("Ocultar cierre e importes");

      await user.click(ver);
      expect(screen.queryByLabelText("Cierre de la orden N° 3")).not.toBeInTheDocument();
    });

    // E05-06, criterio 6: las fotos del cierre, en miniatura y para abrir grandes.
    it("muestra las fotos del cierre con su URL firmada", async () => {
      const user = userEvent.setup();
      const url = (n: number) =>
        `http://bucket.test/ot-files/closures/photos/${n}?X-Amz-Signature=s`;
      porEstado({
        ...CIERRE,
        photos: [
          { id: "f1", content_type: "image/jpeg", url: url(1) },
          { id: "f2", content_type: "image/jpeg", url: url(2) },
        ],
      });
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Terminadas" }));
      await user.click(
        await screen.findByRole("button", { name: "Ver el cierre de la orden N° 3" }),
      );

      const detalle = await screen.findByLabelText("Cierre de la orden N° 3");
      const fotos = within(detalle).getAllByRole("img");
      expect(fotos.map((img) => img.getAttribute("alt"))).toEqual([
        "Foto 1 del cierre",
        "Foto 2 del cierre",
      ]);
      expect(fotos[1]).toHaveAttribute("src", url(2));
      const link = within(detalle).getByRole("link", { name: "Foto 1 del cierre" });
      expect(link).toHaveAttribute("href", url(1));
      expect(link).toHaveAttribute("target", "_blank");
    });

    async function verCierre(cierre: ClosureDetail) {
      const user = userEvent.setup();
      porEstado(cierre);
      renderOrders();
      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Terminadas" }));
      await user.click(
        await screen.findByRole("button", { name: "Ver el cierre de la orden N° 3" }),
      );
      return screen.findByLabelText("Cierre de la orden N° 3");
    }

    // E07-06, E07-08 y E07-11: el checklist con su estado, la observación y si requiere
    // reparación, junto a la falla.
    it("muestra el checklist del mantenimiento", async () => {
      const detalle = await verCierre({
        ...CIERRE,
        checklist: [
          { name: "Limpieza de filtros", result: "ok", observation: null, requires_repair: false },
          {
            name: "Revisión del drenaje",
            result: "not_ok",
            observation: "Bandeja tapada",
            requires_repair: true,
          },
          {
            name: "Control de gas refrigerante",
            result: "not_applicable",
            observation: null,
            requires_repair: false,
          },
        ],
      });

      const pasos = within(
        within(detalle).getByRole("list", { name: "Checklist del mantenimiento" }),
      ).getAllByRole("listitem");
      expect(pasos[0]).toHaveTextContent("OK Limpieza de filtros");
      expect(pasos[1]).toHaveTextContent(
        "Con falla Revisión del drenaje: Bandeja tapadaRequiere reparación",
      );
      expect(pasos[2]).toHaveTextContent("No aplica Control de gas refrigerante");
      expect(within(detalle).getByText("Pérdida de gas")).toBeInTheDocument();
    });

    it("sin checklist no muestra la fila", async () => {
      const detalle = await verCierre(CIERRE);
      expect(within(detalle).queryByText("Checklist")).not.toBeInTheDocument();
    });

    // E05-07, criterio 6: la firma con el nombre y la hora, con su URL firmada.
    it("muestra la firma del cliente con el nombre y la hora", async () => {
      const url = "http://bucket.test/ot-files/closures/signatures/1?X-Amz-Signature=s";
      const detalle = await verCierre({
        ...CIERRE,
        signature: {
          signer_name: "Rosa Ficticia",
          signed_at: "2026-10-28T20:18:01Z",
          url,
        },
      });

      const firma = within(detalle).getByRole("img", { name: "Firma de Rosa Ficticia" });
      expect(firma).toHaveAttribute("src", url);
      expect(within(detalle).getByRole("link", { name: "Firma de Rosa Ficticia" })).toHaveAttribute(
        "href",
        url,
      );
      // 20:18 UTC son las 17:18 en la hora de la empresa.
      expect(within(detalle).getByText("Rosa Ficticia · 28/10/2026 17:18")).toBeInTheDocument();
      expect(within(detalle).queryByText("Sin firma")).not.toBeInTheDocument();
    });

    it("muestra por qué no hay firma, con el texto si es Otro", async () => {
      const ausente = await verCierre({ ...CIERRE, no_signature_reason: "client_absent" });
      expect(within(ausente).getByText("Sin firma").nextSibling).toHaveTextContent(
        "Cliente ausente",
      );
      expect(within(ausente).queryByRole("img")).not.toBeInTheDocument();
    });

    it('con "Otro" muestra el texto de por qué no firma', async () => {
      const otro = await verCierre({
        ...CIERRE,
        no_signature_reason: "other",
        no_signature_text: "Se fue antes de terminar",
      });
      expect(within(otro).getByText("Sin firma").nextSibling).toHaveTextContent(
        "Se fue antes de terminar",
      );
    });

    // E04-08, criterio 5: lo escrito a mano en "Otro" se destaca al revisar.
    // E05-16: varias reparaciones en una fila, con la de "Otro" destacada.
    it('destaca la falla o la reparación escrita en "Otro"', async () => {
      const detalle = await verCierre({
        ...CIERRE,
        repairs: [
          { name: "Carga de gas", is_other: false },
          { name: "Soldadura en la cañería", is_other: true },
        ],
      });

      const reparacion = within(detalle).getByText("Reparaciones").parentElement!;
      expect(reparacion).toHaveClass("orders__closure-other");
      expect(within(reparacion).getByRole("definition")).toHaveTextContent(
        "Carga de gas, Otro Soldadura en la cañería",
      );
      const falla = within(detalle).getByText("Falla").parentElement!;
      expect(falla).not.toHaveClass("orders__closure-other");
    });

    // E04-08, criterio 3: devolver la terminada a la escuadrilla que la cerró.
    describe("devolver a la escuadrilla", () => {
      function conDevolucion(respuesta: () => Response) {
        const fetchMock = porEstado();
        const original = fetchMock.getMockImplementation()!;
        fetchMock.mockImplementation(async (request: Request) =>
          request.method === "POST" && request.url.endsWith("/admin/orders/o3/return")
            ? respuesta()
            : original(request),
        );
        return fetchMock;
      }

      async function abrirDevolver(user: ReturnType<typeof userEvent.setup>) {
        renderOrders();
        await screen.findByRole("list", { name: "Órdenes pendientes" });
        await user.click(screen.getByRole("button", { name: "Terminadas" }));
        await abrirMenu(user, 3);
        await user.click(
          screen.getByRole("button", { name: "Devolver la orden N° 3 a la escuadrilla" }),
        );
        return screen.findByRole("form", {
          name: "Devolver la orden N° 3 a la escuadrilla",
        });
      }

      it("pide el motivo y la devuelve para hoy a la misma escuadrilla", async () => {
        const user = userEvent.setup();
        const hoy = businessToday();
        const fetchMock = conDevolucion(() =>
          json(
            {
              id: "a9",
              work_order_id: "o3",
              crew_id: "e1",
              scheduled_for: hoy,
              assigned_at: "2026-11-03T12:00:00Z",
              return_reason: "Falta la foto del equipo.",
            },
            201,
          ),
        );
        const form = await abrirDevolver(user);
        expect(form).toHaveTextContent("Vuelve a Asignadas a Escuadrilla 1");
        expect(within(form).getByLabelText("Fecha prevista")).toHaveValue(hoy);

        await user.click(within(form).getByRole("button", { name: "Confirmar devolución" }));
        expect(within(form).getByRole("alert")).toHaveTextContent("Falta el motivo.");
        expect(calls(fetchMock, "POST", "/return")).toHaveLength(0);

        await user.type(within(form).getByLabelText("Motivo"), "  Falta la foto del equipo. ");
        await user.click(within(form).getByRole("button", { name: "Confirmar devolución" }));

        expect(await screen.findByRole("status")).toHaveTextContent(
          /Orden N° 3 devuelta a Escuadrilla 1 para el/,
        );
        const [post] = calls(fetchMock, "POST", "/admin/orders/o3/return");
        expect(await post.json()).toEqual({
          reason: "Falta la foto del equipo.",
          scheduled_for: hoy,
        });
      });

      it("muestra el mensaje de la API si ya está aprobada", async () => {
        const user = userEvent.setup();
        conDevolucion(() =>
          json(
            {
              detail: {
                code: "order_approved",
                message: "La orden ya está aprobada: no se puede devolver.",
              },
            },
            409,
          ),
        );
        const form = await abrirDevolver(user);
        await user.type(within(form).getByLabelText("Motivo"), "Revisar");
        await user.click(within(form).getByRole("button", { name: "Confirmar devolución" }));

        expect(await within(form).findByRole("alert")).toHaveTextContent(
          "La orden ya está aprobada: no se puede devolver.",
        );
      });
    });

    it("una asignada devuelta por la oficina muestra el motivo", async () => {
      const user = userEvent.setup();
      mockApi((request, url) =>
        url.pathname.endsWith("/admin/orders") && request.method === "GET"
          ? json(
              pendingPage(
                url.searchParams.get("status") === "assigned"
                  ? [
                      {
                        ...ASIGNADA,
                        assignment: { ...ASIGNADA.assignment!, return_reason: "Falta la firma." },
                      },
                    ]
                  : [],
              ),
            )
          : undefined,
      );
      renderOrders();

      await user.click(await screen.findByRole("button", { name: "Asignadas" }));

      expect(
        await screen.findByText("Devuelta por la oficina: Falta la firma."),
      ).toBeInTheDocument();
    });

    it("un cierre anterior a la firma no muestra firma ni motivo", async () => {
      const detalle = await verCierre(CIERRE);
      expect(within(detalle).queryByText("Firma")).not.toBeInTheDocument();
      expect(within(detalle).queryByText("Sin firma")).not.toBeInTheDocument();
    });

    it("muestra las canceladas con motivo, quién y cuándo, sin acciones", async () => {
      const user = userEvent.setup();
      porEstado();
      renderOrders();

      await screen.findByRole("list", { name: "Órdenes pendientes" });
      await user.click(screen.getByRole("button", { name: "Canceladas" }));

      const tabla = await screen.findByRole("list", { name: "Órdenes canceladas" });
      const [fila] = within(tabla).getAllByRole("listitem");
      expect(within(fila).getByText("Se mudó el local")).toBeInTheDocument();
      expect(within(fila).getByText("Admin Ficticia")).toBeInTheDocument();
      expect(within(fila).getByText("26/10/2026")).toBeInTheDocument();
      expect(within(tabla).queryByRole("button")).not.toBeInTheDocument();
    });
  });

  describe("cancelar", () => {
    function conOrden(orden: OrderListItem, post?: (request: Request) => Response) {
      let cancelada = false;
      return mockApi((request, url) => {
        if (url.pathname.endsWith("/cancellation") && request.method === "POST") {
          const response = post
            ? post(request)
            : json(
                {
                  reason: "duplicate",
                  reason_text: null,
                  cancelled_by_name: "Admin Ficticia",
                  cancelled_at: "2026-10-27T13:00:00Z",
                },
                201,
              );
          cancelada = response.ok;
          return response;
        }
        if (url.pathname.endsWith("/admin/orders") && request.method === "GET") {
          const status = url.searchParams.get("status");
          return json(pendingPage(!cancelada && status === orden.status ? [orden] : []));
        }
        return undefined;
      });
    }

    async function abrirCancelar(user: ReturnType<typeof userEvent.setup>, numero = 7) {
      await abrirMenu(user, numero);
      await user.click(
        await screen.findByRole("button", { name: `Cancelar la orden N° ${numero}` }),
      );
      return screen.getByRole("form", { name: `Cancelar la orden N° ${numero}` });
    }

    it("cancela con un motivo de la lista y la orden sale del listado", async () => {
      const user = userEvent.setup();
      const fetchMock = conOrden(PENDIENTE);
      renderOrders();

      const form = await abrirCancelar(user);
      expect(
        within(within(form).getByLabelText("Motivo"))
          .getAllByRole("option")
          .map((o) => o.textContent),
      ).toEqual([
        "Elegí el motivo",
        "Cargada por error",
        "Duplicada",
        "El cliente la canceló",
        "Otro",
      ]);
      await user.selectOptions(within(form).getByLabelText("Motivo"), "duplicate");
      await user.click(within(form).getByRole("button", { name: "Confirmar cancelación" }));

      expect(await screen.findByText("Orden N° 7 cancelada.")).toBeInTheDocument();
      const [post] = calls(fetchMock, "POST", "/admin/orders/o1/cancellation");
      expect(await post.json()).toEqual({ reason: "duplicate", reason_text: null });
      expect(await screen.findByText("No hay órdenes pendientes.")).toBeInTheDocument();
    });

    it("sin motivo, o con Otro sin texto, no llama a la API", async () => {
      const user = userEvent.setup();
      const fetchMock = conOrden(PENDIENTE);
      renderOrders();

      const form = await abrirCancelar(user);
      await user.click(within(form).getByRole("button", { name: "Confirmar cancelación" }));
      expect(within(form).getByRole("alert")).toHaveTextContent("Falta el motivo.");

      await user.selectOptions(within(form).getByLabelText("Motivo"), "other");
      await user.type(within(form).getByLabelText("Cuál es el motivo"), "   ");
      await user.click(within(form).getByRole("button", { name: "Confirmar cancelación" }));
      expect(within(form).getByRole("alert")).toHaveTextContent("Falta escribir el motivo.");
      expect(calls(fetchMock, "POST", "/cancellation")).toHaveLength(0);
    });

    it("con Otro manda el texto escrito", async () => {
      const user = userEvent.setup();
      const fetchMock = conOrden(PENDIENTE);
      renderOrders();

      const form = await abrirCancelar(user);
      await user.selectOptions(within(form).getByLabelText("Motivo"), "other");
      await user.type(within(form).getByLabelText("Cuál es el motivo"), " Se mudó el local ");
      await user.click(within(form).getByRole("button", { name: "Confirmar cancelación" }));

      await screen.findByText("Orden N° 7 cancelada.");
      const [post] = calls(fetchMock, "POST", "/cancellation");
      expect(await post.json()).toEqual({ reason: "other", reason_text: "Se mudó el local" });
    });

    it("en curso avisa que la escuadrilla la está trabajando", async () => {
      const user = userEvent.setup();
      conOrden(EN_CURSO);
      renderOrders();

      await screen.findByText("No hay órdenes pendientes.");
      await user.click(screen.getByRole("button", { name: "En curso" }));
      const form = await abrirCancelar(user, 4);

      expect(within(form).getByRole("alert")).toHaveTextContent(
        "Escuadrilla 1 la está trabajando.",
      );
    });

    it("una pendiente no muestra el aviso de en curso", async () => {
      const user = userEvent.setup();
      conOrden(PENDIENTE);
      renderOrders();

      const form = await abrirCancelar(user);
      expect(within(form).queryByRole("alert")).not.toBeInTheDocument();
    });

    it("muestra el error del backend", async () => {
      const user = userEvent.setup();
      conOrden(PENDIENTE, () =>
        json(
          {
            detail: {
              code: "order_status_conflict",
              message: "Otra persona cambió la orden recién. Actualizá y probá de nuevo.",
            },
          },
          409,
        ),
      );
      renderOrders();

      const form = await abrirCancelar(user);
      await user.selectOptions(within(form).getByLabelText("Motivo"), "duplicate");
      await user.click(within(form).getByRole("button", { name: "Confirmar cancelación" }));

      expect(await within(form).findByRole("alert")).toHaveTextContent(
        "Otra persona cambió la orden recién.",
      );
    });

    it("se puede volver sin cancelar", async () => {
      const user = userEvent.setup();
      const fetchMock = conOrden(PENDIENTE);
      renderOrders();

      const form = await abrirCancelar(user);
      await user.click(within(form).getByRole("button", { name: "Volver" }));

      expect(
        screen.queryByRole("form", { name: "Cancelar la orden N° 7" }),
      ).not.toBeInTheDocument();
      expect(calls(fetchMock, "POST", "/cancellation")).toHaveLength(0);
    });
  });
  describe("reasignar, desasignar y reprogramar", () => {
    const ASIGNACION = {
      id: "a2",
      work_order_id: "o5",
      crew_id: "c1",
      scheduled_for: "2099-01-20",
      assigned_at: "2026-10-28T13:00:00Z",
    };
    const VOLVIO: OrderListItem = {
      ...PENDIENTE,
      returned: {
        crew_id: "c2",
        crew_name: "Escuadrilla 2",
        closed_at: "2026-10-27T14:00:00Z",
        outcome: "not_done",
        not_done_reason: "client_absent",
        observation: null,
      },
    };

    function conOrden(orden: OrderListItem, post?: (request: Request) => Response) {
      return mockApi((request, url) => {
        if (request.method === "POST" && /\/(re|un)?assignment$/.test(url.pathname)) {
          return post
            ? post(request)
            : url.pathname.endsWith("/unassignment")
              ? new Response(null, { status: 204 })
              : json({ ...ASIGNACION, work_order_id: orden.id }, 201);
        }
        if (url.pathname.endsWith("/admin/orders") && request.method === "GET") {
          return json(pendingPage(url.searchParams.get("status") === orden.status ? [orden] : []));
        }
        return undefined;
      });
    }

    async function verEstado(user: ReturnType<typeof userEvent.setup>, status: string) {
      await screen.findByRole("heading", { name: "Órdenes pendientes" });
      if (status !== "pending") {
        await user.click(screen.getByRole("button", { name: ESTADOS[status] }));
      }
    }

    it("una asignada se reasigna a otra escuadrilla con motivo", async () => {
      const user = userEvent.setup();
      const fetchMock = conOrden(ASIGNADA);
      renderOrders();

      await verEstado(user, "assigned");
      await user.click(await screen.findByRole("button", { name: "Reasignar la orden N° 5" }));
      const form = screen.getByRole("form", { name: "Reasignar la orden N° 5" });
      expect(within(form).getByText("Ahora: Escuadrilla 2, 29/10/2026.")).toBeInTheDocument();
      expect(within(form).queryByRole("alert")).not.toBeInTheDocument();
      await user.selectOptions(await within(form).findByLabelText("Escuadrilla"), "c1");
      await user.type(within(form).getByLabelText("Fecha prevista"), "2099-01-20");
      await user.type(within(form).getByLabelText("Motivo (opcional)"), "Se rompió la camioneta");
      await user.click(within(form).getByRole("button", { name: "Confirmar reasignación" }));

      expect(
        await screen.findByText("Orden N° 5 reasignada a Escuadrilla 1 para el 20/01/2099."),
      ).toBeInTheDocument();
      const [post] = calls(fetchMock, "POST", "/admin/orders/o5/reassignment");
      expect(await post.json()).toEqual({
        crew_id: "c1",
        scheduled_for: "2099-01-20",
        reason: "Se rompió la camioneta",
      });
    });

    it("una en curso se reasigna con aviso y no se puede desasignar", async () => {
      const user = userEvent.setup();
      conOrden(EN_CURSO);
      renderOrders();

      await verEstado(user, "in_progress");
      await user.click(await screen.findByRole("button", { name: "Reasignar la orden N° 4" }));

      const form = screen.getByRole("form", { name: "Reasignar la orden N° 4" });
      expect(within(form).getByRole("alert")).toHaveTextContent(
        "Escuadrilla 1 la está trabajando.",
      );
      expect(
        screen.queryByRole("button", { name: "Desasignar la orden N° 4" }),
      ).not.toBeInTheDocument();
    });

    it("muestra el error de la API", async () => {
      const user = userEvent.setup();
      conOrden(ASIGNADA, () =>
        json(
          {
            detail: {
              code: "same_assignment",
              message: "Ya está asignada a esa escuadrilla para ese día.",
              field: "crew_id",
            },
          },
          422,
        ),
      );
      renderOrders();

      await verEstado(user, "assigned");
      await user.click(await screen.findByRole("button", { name: "Reasignar la orden N° 5" }));
      const form = screen.getByRole("form", { name: "Reasignar la orden N° 5" });
      await user.selectOptions(await within(form).findByLabelText("Escuadrilla"), "c2");
      await user.type(within(form).getByLabelText("Fecha prevista"), "2099-01-20");
      await user.click(within(form).getByRole("button", { name: "Confirmar reasignación" }));

      expect(await within(form).findByRole("alert")).toHaveTextContent(
        "Ya está asignada a esa escuadrilla para ese día.",
      );
    });

    it("una asignada se desasigna y vuelve a pendientes", async () => {
      const user = userEvent.setup();
      const fetchMock = conOrden(ASIGNADA);
      renderOrders();

      await verEstado(user, "assigned");
      await abrirMenu(user, 5);
      await user.click(await screen.findByRole("button", { name: "Desasignar la orden N° 5" }));
      const form = screen.getByRole("form", { name: "Desasignar la orden N° 5" });
      expect(form).toHaveTextContent("desaparece del celular de Escuadrilla 2");
      await user.type(within(form).getByLabelText("Motivo (opcional)"), "Lo resolvió el cliente");
      await user.click(within(form).getByRole("button", { name: "Confirmar desasignación" }));

      expect(
        await screen.findByText("Orden N° 5 desasignada: volvió a Pendientes."),
      ).toBeInTheDocument();
      const [post] = calls(fetchMock, "POST", "/admin/orders/o5/unassignment");
      expect(await post.json()).toEqual({ reason: "Lo resolvió el cliente" });
    });

    it("una que volvió se reprograma con la misma escuadrilla y mañana", async () => {
      const user = userEvent.setup();
      const fetchMock = conOrden(VOLVIO);
      renderOrders();

      await user.click(await screen.findByRole("button", { name: "Reprogramar la orden N° 7" }));
      expect(
        screen.queryByRole("button", { name: "Asignar la orden N° 7" }),
      ).not.toBeInTheDocument();
      const form = screen.getByRole("form", { name: "Reprogramar la orden N° 7" });
      await waitFor(() => expect(within(form).getByLabelText("Escuadrilla")).toHaveValue("c2"));
      const manana = nextDay(businessToday());
      expect(within(form).getByLabelText("Fecha prevista")).toHaveValue(manana);
      await user.click(within(form).getByRole("button", { name: "Confirmar asignación" }));

      expect(
        await screen.findByText(/Orden N° 7 reprogramada a Escuadrilla 2/),
      ).toBeInTheDocument();
      const [post] = calls(fetchMock, "POST", "/admin/orders/o1/assignment");
      expect(await post.json()).toEqual({ crew_id: "c2", scheduled_for: manana });
    });
  });
});

// E04-12: el equipo de la orden.
describe("OrdersPage, totales de las cerradas (E04-15)", () => {
  it("en Facturadas muestra la cantidad y la suma de todas las páginas", async () => {
    const user = userEvent.setup();
    mockApi((request, url) => {
      if (!(url.pathname.endsWith("/admin/orders") && request.method === "GET")) {
        return undefined;
      }
      return url.searchParams.get("status") === "invoiced"
        ? json({ ...pendingPage([FACTURADA], 3), amount_total: "35000.50" })
        : json({ ...pendingPage([]), amount_total: null });
    });
    renderOrders();

    expect(await screen.findByText("0 en total")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: "Facturadas" }));

    await screen.findByRole("list", { name: "Órdenes facturadas" });
    expect(screen.getByText(/3 en total/)).toHaveTextContent(/3 en total · \$\s35\.000,50/);
  });
});

describe("OrdersPage, equipo de la orden", () => {
  // Criterio 1: al crear, los equipos del domicilio elegido.
  it("al crear ofrece los equipos del domicilio y manda el elegido", async () => {
    const user = userEvent.setup();
    const fetchMock = mockApi((request, url) =>
      url.pathname.endsWith("/admin/orders") && request.method === "POST"
        ? json({ ...CREADA, equipment_id: "e1" }, 201)
        : undefined,
    );
    renderOrders();
    await abrirAlta();
    await elegirCliente(user);
    const form = formulario();
    await within(form).findByText("Domicilio: Central");
    await completarPedido(user);

    const equipo = await within(form).findByLabelText("Equipo (opcional)");
    await waitFor(() =>
      expect(
        within(equipo)
          .getAllByRole("option")
          .map((option) => option.textContent),
      ).toEqual([
        "Sin equipo",
        "EA1064201 · Aire acondicionado · Sala de máquinas · Marca Ficticia X1",
        "EA1064202 · Aire acondicionado · Cocina",
      ]),
    );
    expect(equipo).toHaveValue("");
    await user.selectOptions(equipo, "e1");
    await user.click(within(form).getByRole("button", { name: "Crear orden" }));

    expect(await screen.findByText("Orden N° 9 creada.")).toBeInTheDocument();
    const [post] = calls(fetchMock, "POST", "/admin/orders");
    expect(await post.json()).toMatchObject({ client_site_id: "s1", equipment_id: "e1" });
  });

  // Criterio 1: el equipo es del domicilio; al cambiar de domicilio se vuelve a elegir.
  it("al cambiar de domicilio se borra el equipo elegido", async () => {
    const user = userEvent.setup();
    mockApi(undefined, [CENTRAL, ANEXO]);
    renderOrders();
    await abrirAlta();
    await elegirCliente(user);
    const form = formulario();

    await user.selectOptions(await within(form).findByLabelText("Domicilio"), "s1");
    await user.selectOptions(await within(form).findByLabelText("Equipo (opcional)"), "e1");
    await user.selectOptions(within(form).getByLabelText("Domicilio"), "s2");

    const equipo = await within(form).findByLabelText("Equipo (opcional)");
    expect(equipo).toHaveValue("");
    expect(
      await within(form).findByText("Este domicilio no tiene equipos cargados."),
    ).toBeVisible();
  });

  function conOrden(orden: OrderListItem, put?: (request: Request) => Response) {
    let guardado: OrderListItem = orden;
    return mockApi((request, url) => {
      if (url.pathname.endsWith(`/admin/orders/${orden.id}/equipment`)) {
        const response = put ? put(request) : json({ ...CREADA, id: orden.id }, 200);
        if (response.ok) {
          guardado = {
            ...orden,
            equipment: { id: "e2", internal_code: "EA1064202", location_note: "Cocina" },
          };
        }
        return response;
      }
      if (url.pathname.endsWith("/admin/orders") && request.method === "GET") {
        return json(pendingPage(url.searchParams.get("status") === orden.status ? [guardado] : []));
      }
      return undefined;
    });
  }

  // Criterio 5: el listado muestra el equipo.
  it("la tarjeta muestra el equipo de la orden", async () => {
    conOrden({
      ...PENDIENTE,
      equipment: { id: "e1", internal_code: "EA1064201", location_note: "Sala de máquinas" },
    });
    renderOrders();

    expect(await screen.findByText("Equipo EA1064201 · Sala de máquinas")).toBeInTheDocument();
  });

  // Criterio 3: se agrega, cambia o saca en Pendientes y Asignadas.
  it("cambia el equipo desde el menú de la tarjeta", async () => {
    const user = userEvent.setup();
    const fetchMock = conOrden({
      ...PENDIENTE,
      equipment: { id: "e1", internal_code: "EA1064201", location_note: "Sala de máquinas" },
    });
    renderOrders();

    await abrirMenu(user, 7);
    await user.click(screen.getByRole("button", { name: "Cambiar el equipo de la orden N° 7" }));
    const form = screen.getByRole("form", { name: "Equipo de la orden N° 7" });
    const equipo = await within(form).findByLabelText("Equipo (opcional)");
    await waitFor(() => expect(equipo).toHaveValue("e1"));
    await user.selectOptions(equipo, "e2");
    await user.click(within(form).getByRole("button", { name: "Guardar equipo" }));

    expect(await screen.findByText("Equipo de la orden N° 7 guardado.")).toBeInTheDocument();
    const [put] = calls(fetchMock, "PUT", "/admin/orders/o1/equipment");
    expect(await put.json()).toEqual({ equipment_id: "e2" });
    expect(await screen.findByText("Equipo EA1064202 · Cocina")).toBeInTheDocument();
  });

  it('sin equipo ofrece agregarlo, y "Sin equipo" lo saca', async () => {
    const user = userEvent.setup();
    const fetchMock = conOrden(PENDIENTE);
    renderOrders();

    await abrirMenu(user, 7);
    await user.click(screen.getByRole("button", { name: "Agregar el equipo de la orden N° 7" }));
    const form = screen.getByRole("form", { name: "Equipo de la orden N° 7" });
    await within(form).findByRole("option", { name: /EA1064201/ });
    await user.click(within(form).getByRole("button", { name: "Guardar equipo" }));

    const [put] = calls(fetchMock, "PUT", "/admin/orders/o1/equipment");
    expect(await put.json()).toEqual({ equipment_id: null });
  });

  it("muestra el error del backend al cambiar el equipo", async () => {
    const user = userEvent.setup();
    conOrden(PENDIENTE, () =>
      json(
        {
          detail: {
            code: "order_not_editable",
            message: "El equipo se cambia solo antes de que se inicie la orden.",
          },
        },
        409,
      ),
    );
    renderOrders();

    await abrirMenu(user, 7);
    await user.click(screen.getByRole("button", { name: "Agregar el equipo de la orden N° 7" }));
    const form = screen.getByRole("form", { name: "Equipo de la orden N° 7" });
    await user.click(within(form).getByRole("button", { name: "Guardar equipo" }));

    expect(await within(form).findByRole("alert")).toHaveTextContent(
      "El equipo se cambia solo antes de que se inicie la orden.",
    );
  });

  // Criterio 3: en curso ya no se cambia.
  it("en curso no ofrece cambiar el equipo", async () => {
    const user = userEvent.setup();
    conOrden({
      ...PENDIENTE,
      status: "in_progress",
      assignment: { crew_name: "Escuadrilla 1", scheduled_for: "2026-10-28", return_reason: null },
    });
    renderOrders();
    await user.click(await screen.findByRole("button", { name: /En curso/ }));

    await abrirMenu(user, 7);
    expect(screen.queryByRole("button", { name: /equipo de la orden/ })).not.toBeInTheDocument();
  });
});
