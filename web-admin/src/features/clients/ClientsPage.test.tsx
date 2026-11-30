import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ClientsPage } from "./ClientsPage";
import type { ClosureDetail } from "../orders/types";
import type { Client, ClientOrder, ClientSummary, Contact, Equipment, Site } from "./types";

const HOTEL: Client = {
  id: "c1",
  number: "10642",
  name: "Hotel Ficticio",
  segment: "hotel",
  tax_id: null,
  tax_condition: null,
  notes: null,
};
const PANADERIA: ClientSummary = {
  id: "c2",
  number: "10643",
  name: "Panadería El Trigal",
  segment: "unclassified",
};
const ANA: Contact = {
  id: "k1",
  client_id: "c1",
  client_site_id: null,
  name: "Ana Pérez",
  phone: null,
  email: "ana@ejemplo.com",
  receives_monthly_report: true,
};
const MAPS = "https://www.google.com/maps/search/?api=1&query=";
const SEDE: Site = {
  id: "s1",
  client_id: "c1",
  label: "Sede central",
  address: "Av. Belgrano 123",
  reference: "Piso 2",
  is_active: true,
  equipment_count: 2,
  map_url: `${MAPS}Av.%20Belgrano%20123%2C%20Santiago%20del%20Estero`,
};
const DEPOSITO: Site = {
  id: "s2",
  client_id: "c1",
  label: null,
  address: "Calle Falsa 742",
  reference: null,
  is_active: false,
  equipment_count: 0,
  map_url: `${MAPS}Calle%20Falsa%20742%2C%20Santiago%20del%20Estero`,
};
const OTRA_SEDE: Site = {
  ...SEDE,
  id: "s3",
  label: "Depósito",
  address: "Ruta 9",
  equipment_count: 1,
};
const TIPOS = [
  { id: "t1", name: "Aire acondicionado", is_active: true },
  { id: "t2", name: "Freezer", is_active: true },
  { id: "t3", name: "Tipo viejo", is_active: false },
];
const SPLIT: Equipment = {
  id: "e1",
  client_site_id: "s1",
  equipment_type_id: "t1",
  internal_code: "EA1064201",
  location_note: "Habitación 12",
  brand: "Marca Ficticia",
  model: "Split 3000",
  serial_number: null,
  notes: null,
  capacity_frigorias: null,
  refrigerant: null,
  power_supply: null,
};
const FREEZER: Equipment = {
  ...SPLIT,
  id: "e2",
  client_site_id: "s3",
  equipment_type_id: "t2",
  internal_code: "EF1064202",
  location_note: "Cocina",
  brand: null,
  model: null,
};

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function page(items: ClientSummary[], total = items.length, offset = 0) {
  return { items, total, limit: 50, offset };
}

type Handler = (request: Request, url: URL) => Response | Promise<Response | undefined> | undefined;

/** Mock de fetch: cada handler responde lo suyo; lo que no se atiende es un listado vacío. */
function mockApi(handler: Handler) {
  const fetchMock = vi.fn(async (request: Request) => {
    const url = new URL(request.url);
    const response = await handler(request, url);
    if (response) {
      return response;
    }
    if (
      ["/contacts", "/sites", "/equipment", "/equipment-types", "/work-types"].some((end) =>
        url.pathname.endsWith(end),
      )
    ) {
      return json([]);
    }
    return json(page([]));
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

function renderClients() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter>
        <ClientsPage />
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

function nuevoCliente() {
  return within(screen.getByRole("form", { name: "Nuevo cliente" }));
}

async function abrirAlta() {
  await userEvent.click(screen.getByRole("button", { name: "Nuevo cliente" }));
}

/** Pasa a una pestaña de la ficha y devuelve su sección. */
async function seccion(nombre: string) {
  await userEvent.click(await screen.findByRole("tab", { name: new RegExp(`^${nombre}`) }));
  return within(await screen.findByRole("region", { name: nombre }));
}

const PESTAÑA = { domicilio: "Domicilios", equipo: "Equipos", contacto: "Contactos" };

/** Abre el alta de un domicilio, equipo o contacto desde su pestaña. */
async function abrirNuevo(cosa: keyof typeof PESTAÑA) {
  await seccion(PESTAÑA[cosa]);
  await userEvent.click(screen.getByRole("button", { name: `Nuevo ${cosa}` }));
  return within(screen.getByRole("form", { name: `Agregar ${cosa}` }));
}

afterEach(() => vi.restoreAllMocks());

describe("ClientsPage", () => {
  // Criterio 10: listado con número, nombre y segmento, paginado.
  it("lista los clientes con número, nombre y segmento y pasa de página", async () => {
    const fetchMock = mockApi((request, url) => {
      if (request.method === "GET" && url.pathname.endsWith("/admin/clients")) {
        const offset = Number(url.searchParams.get("offset"));
        return json(page(offset === 0 ? [HOTEL] : [PANADERIA], 51, offset));
      }
      return undefined;
    });
    renderClients();

    expect(await screen.findByRole("cell", { name: "Hotel Ficticio" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "10642" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Hotel" })).toBeInTheDocument();
    expect(screen.getByText("1 a 1 de 51")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Siguiente" }));

    expect(await screen.findByRole("cell", { name: "Panadería El Trigal" })).toBeInTheDocument();
    expect(screen.getByRole("cell", { name: "Sin clasificar" })).toBeInTheDocument();
    const ultima = calls(fetchMock, "GET", "/admin/clients").at(-1);
    expect(new URL(ultima!.url).searchParams.get("offset")).toBe("50");
    expect(screen.getByRole("button", { name: "Siguiente" })).toBeDisabled();
  });

  // Criterio 10: filtro por segmento.
  it("filtra por segmento", async () => {
    const fetchMock = mockApi(() => undefined);
    renderClients();

    await userEvent.selectOptions(screen.getByLabelText("Filtrar por segmento"), "hotel");

    await waitFor(() => {
      const ultima = calls(fetchMock, "GET", "/admin/clients").at(-1);
      expect(new URL(ultima!.url).searchParams.get("segment")).toBe("hotel");
    });
  });

  // Criterio 1: alcanza con el nombre; el segmento por defecto es "Sin clasificar".
  it("crea un cliente solo con el nombre", async () => {
    const fetchMock = mockApi((request, url) => {
      if (url.pathname.endsWith("/similar")) {
        return json([]);
      }
      if (request.method === "POST") {
        return json({ ...HOTEL, id: "c9", number: "1", name: "Cliente Nuevo" }, 201);
      }
      if (url.pathname.endsWith("/admin/clients/c9")) {
        return json({ ...HOTEL, id: "c9", number: "1", name: "Cliente Nuevo" });
      }
      return undefined;
    });
    renderClients();

    await abrirAlta();
    await userEvent.type(nuevoCliente().getByLabelText("Nombre o razón social"), "Cliente Nuevo");
    await userEvent.click(nuevoCliente().getByRole("button", { name: "Crear cliente" }));

    await waitFor(() => expect(calls(fetchMock, "POST", "/admin/clients")).toHaveLength(1));
    const body = await calls(fetchMock, "POST", "/admin/clients")[0].json();
    expect(body).toEqual({
      name: "Cliente Nuevo",
      segment: "unclassified",
      tax_id: null,
      tax_condition: null,
      notes: null,
    });
    // El cliente recién creado se abre para cargarle contactos.
    expect(await screen.findByRole("heading", { name: "Cliente Nuevo" })).toBeInTheDocument();
    expect(screen.getByText("Cliente N° 1")).toBeInTheDocument();
    // El alta se cierra hasta que se pida otro.
    expect(screen.queryByRole("form", { name: "Nuevo cliente" })).not.toBeInTheDocument();
  });

  // Criterio 7: un nombre parecido se advierte; se puede guardar igual o cancelar.
  it("advierte de un nombre parecido y deja cancelar o guardar igual", async () => {
    const fetchMock = mockApi((request, url) => {
      if (url.pathname.endsWith("/similar")) {
        return json([{ ...PANADERIA, name: "Farmacia Del Sol", number: "77" }]);
      }
      if (request.method === "POST") {
        return json({ ...HOTEL, id: "c9", name: "Farmacia del Sol Termas" }, 201);
      }
      return undefined;
    });
    renderClients();

    await abrirAlta();
    const nombre = nuevoCliente().getByLabelText("Nombre o razón social");
    await userEvent.type(nombre, "Farmacia del Sol Termas");
    await userEvent.click(nuevoCliente().getByRole("button", { name: "Crear cliente" }));

    expect(await screen.findByText("Farmacia Del Sol (N° 77)")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(calls(fetchMock, "POST", "/admin/clients")).toHaveLength(0);

    await userEvent.click(nuevoCliente().getByRole("button", { name: "Crear cliente" }));
    await userEvent.click(await screen.findByRole("button", { name: "Guardar igual" }));

    await waitFor(() => expect(calls(fetchMock, "POST", "/admin/clients")).toHaveLength(1));
  });

  // Criterio 3: editar los datos del cliente.
  it("edita un cliente desde su ficha", async () => {
    const fetchMock = mockApi((request, url) => {
      if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
        return json(page([HOTEL]));
      }
      if (url.pathname.endsWith("/admin/clients/c1") && request.method === "GET") {
        return json(HOTEL);
      }
      if (url.pathname.endsWith("/admin/clients/c1") && request.method === "PATCH") {
        return json({ ...HOTEL, segment: "business", tax_condition: "monotributo" });
      }
      return undefined;
    });
    renderClients();

    await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
    await userEvent.click(await screen.findByRole("button", { name: "Editar datos" }));
    const ficha = within(screen.getByRole("form", { name: "Editar datos del cliente" }));
    await userEvent.selectOptions(ficha.getByLabelText("Segmento"), "business");
    await userEvent.selectOptions(ficha.getByLabelText("Condición fiscal"), "monotributo");
    await userEvent.click(ficha.getByRole("button", { name: "Guardar cambios" }));

    await waitFor(() => expect(calls(fetchMock, "PATCH", "/admin/clients/c1")).toHaveLength(1));
    const body = await calls(fetchMock, "PATCH", "/admin/clients/c1")[0].json();
    expect(body).toMatchObject({ segment: "business", tax_condition: "monotributo" });
    // Sin cambiar el nombre no se consulta por parecidos.
    expect(calls(fetchMock, "GET", "/similar")).toHaveLength(0);
  });

  // Criterio 4: contactos del cliente, con el informe mensual.
  it("muestra y agrega contactos", async () => {
    const fetchMock = mockApi((request, url) => {
      if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
        return json(page([HOTEL]));
      }
      if (url.pathname.endsWith("/admin/clients/c1")) {
        return json(HOTEL);
      }
      if (url.pathname.endsWith("/contacts") && request.method === "GET") {
        return json([ANA]);
      }
      if (url.pathname.endsWith("/contacts") && request.method === "POST") {
        return json({ ...ANA, id: "k2", name: null, phone: "3855000000", email: null }, 201);
      }
      return undefined;
    });
    renderClients();

    await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
    await seccion("Contactos");
    expect(await screen.findByText("Ana Pérez")).toBeInTheDocument();
    expect(screen.getByText("Informe mensual")).toBeInTheDocument();

    const alta = await abrirNuevo("contacto");
    await userEvent.type(alta.getByLabelText("Teléfono"), "3855000000");
    await userEvent.click(alta.getByRole("button", { name: "Agregar contacto" }));

    await waitFor(() => expect(calls(fetchMock, "POST", "/contacts")).toHaveLength(1));
    expect(await calls(fetchMock, "POST", "/contacts")[0].json()).toEqual({
      client_site_id: null,
      name: null,
      phone: "3855000000",
      email: null,
      receives_monthly_report: false,
    });
  });

  // Criterio 5: el mensaje del backend se muestra tal cual.
  it("muestra el error del backend si el contacto del informe no tiene email", async () => {
    mockApi((request, url) => {
      if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
        return json(page([HOTEL]));
      }
      if (url.pathname.endsWith("/admin/clients/c1")) {
        return json(HOTEL);
      }
      if (url.pathname.endsWith("/contacts") && request.method === "POST") {
        return json(
          {
            detail: {
              code: "monthly_report_requires_email",
              message: "Para recibir el informe mensual, el contacto necesita un email.",
            },
          },
          422,
        );
      }
      return undefined;
    });
    renderClients();

    await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
    const alta = await abrirNuevo("contacto");
    await userEvent.type(alta.getByLabelText("Nombre del contacto"), "Beto");
    await userEvent.click(alta.getByLabelText("Recibe el informe mensual"));
    await userEvent.click(alta.getByRole("button", { name: "Agregar contacto" }));

    expect(
      await screen.findByText("Para recibir el informe mensual, el contacto necesita un email."),
    ).toBeInTheDocument();
  });

  // Al editar un contacto se mandan solo los campos editables.
  it("edita un contacto sin mandar id ni client_id", async () => {
    const fetchMock = mockApi((request, url) => {
      if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
        return json(page([HOTEL]));
      }
      if (url.pathname.endsWith("/admin/clients/c1")) {
        return json(HOTEL);
      }
      if (url.pathname.endsWith("/contacts") && request.method === "GET") {
        return json([ANA]);
      }
      if (url.pathname.endsWith("/contacts/k1") && request.method === "PATCH") {
        return json({ ...ANA, phone: "123" });
      }
      return undefined;
    });
    renderClients();

    await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
    await seccion("Contactos");
    await userEvent.click(await screen.findByRole("button", { name: "Editar Ana Pérez" }));
    const edicion = within(screen.getByRole("form", { name: "Editar Ana Pérez" }));
    await userEvent.type(edicion.getByLabelText("Teléfono"), "123");
    await userEvent.click(edicion.getByRole("button", { name: "Guardar" }));

    await waitFor(() => expect(calls(fetchMock, "PATCH", "/contacts/k1")).toHaveLength(1));
    expect(await calls(fetchMock, "PATCH", "/contacts/k1")[0].json()).toEqual({
      client_site_id: null,
      name: "Ana Pérez",
      phone: "123",
      email: "ana@ejemplo.com",
      receives_monthly_report: true,
    });
  });

  describe("domicilios (E03-02)", () => {
    function conDomicilios(extra: Handler = () => undefined) {
      return mockApi(async (request, url) => {
        const propio = await extra(request, url);
        if (propio) {
          return propio;
        }
        if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
          return json(page([HOTEL]));
        }
        if (url.pathname.endsWith("/admin/clients/c1")) {
          return json(HOTEL);
        }
        if (url.pathname.endsWith("/c1/sites") && request.method === "GET") {
          return json([SEDE, DEPOSITO]);
        }
        return undefined;
      });
    }

    async function abrirFicha() {
      renderClients();
      await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
      return await seccion("Domicilios");
    }

    // Criterios 3 y 5: todos los domicilios, con etiqueta, dirección, referencia y mapa.
    it("lista activos e inactivos con su enlace al mapa", async () => {
      conDomicilios();
      const domicilios = await abrirFicha();

      const sede = within(await domicilios.findByRole("listitem", { name: "Sede central" }));
      expect(sede.getByText("Av. Belgrano 123")).toBeInTheDocument();
      expect(sede.getByText("Piso 2")).toBeInTheDocument();
      expect(sede.getByRole("link", { name: "Ver en el mapa" })).toHaveAttribute(
        "href",
        SEDE.map_url,
      );
      const deposito = within(domicilios.getByRole("listitem", { name: "Calle Falsa 742" }));
      expect(deposito.getByText("Inactivo")).toBeInTheDocument();
    });

    // Criterio 1: alcanza con la dirección; etiqueta y referencia opcionales.
    it("agrega un domicilio", async () => {
      const fetchMock = conDomicilios((request, url) =>
        url.pathname.endsWith("/c1/sites") && request.method === "POST"
          ? json({ ...SEDE, id: "s3" }, 201)
          : undefined,
      );
      await abrirFicha();

      const alta = await abrirNuevo("domicilio");
      await userEvent.type(alta.getByLabelText("Etiqueta"), "Depósito");
      await userEvent.type(alta.getByLabelText("Dirección"), "Ruta 9 km 5, La Banda");
      await userEvent.click(alta.getByRole("button", { name: "Agregar domicilio" }));

      await waitFor(() => expect(calls(fetchMock, "POST", "/c1/sites")).toHaveLength(1));
      expect(await calls(fetchMock, "POST", "/c1/sites")[0].json()).toEqual({
        label: "Depósito",
        address: "Ruta 9 km 5, La Banda",
        reference: null,
      });
    });

    // Criterio 8: la dirección es obligatoria, también en el cliente.
    it("no manda un domicilio sin dirección", async () => {
      const fetchMock = conDomicilios();
      await abrirFicha();

      const alta = await abrirNuevo("domicilio");
      await userEvent.type(alta.getByLabelText("Dirección"), "   ");
      await userEvent.click(alta.getByRole("button", { name: "Agregar domicilio" }));

      expect(await alta.findByText("La dirección es obligatoria.")).toBeInTheDocument();
      expect(calls(fetchMock, "POST", "/c1/sites")).toHaveLength(0);
    });

    // Criterio 2: se editan dirección, etiqueta y referencia, sin mandar campos de más.
    it("edita un domicilio", async () => {
      const fetchMock = conDomicilios((request, url) =>
        url.pathname.endsWith("/admin/sites/s1") && request.method === "PATCH"
          ? json({ ...SEDE, reference: "Piso 3" })
          : undefined,
      );
      const domicilios = await abrirFicha();

      await userEvent.click(await domicilios.findByRole("button", { name: "Editar Sede central" }));
      const edicion = within(domicilios.getByRole("form", { name: "Editar Sede central" }));
      await userEvent.clear(edicion.getByLabelText("Referencia"));
      await userEvent.type(edicion.getByLabelText("Referencia"), "Piso 3");
      await userEvent.click(edicion.getByRole("button", { name: "Guardar" }));

      await waitFor(() => expect(calls(fetchMock, "PATCH", "/admin/sites/s1")).toHaveLength(1));
      expect(await calls(fetchMock, "PATCH", "/admin/sites/s1")[0].json()).toEqual({
        label: "Sede central",
        address: "Av. Belgrano 123",
        reference: "Piso 3",
      });
    });

    // Criterio 4: se desactiva y se reactiva; no hay borrar.
    it("desactiva y reactiva domicilios", async () => {
      const fetchMock = conDomicilios((request, url) => {
        if (request.method !== "PATCH") {
          return undefined;
        }
        if (url.pathname.endsWith("/admin/sites/s1")) {
          return json({ ...SEDE, is_active: false });
        }
        if (url.pathname.endsWith("/admin/sites/s2")) {
          return json({ ...DEPOSITO, is_active: true });
        }
        return undefined;
      });
      const domicilios = await abrirFicha();

      await userEvent.click(
        await domicilios.findByRole("button", { name: "Desactivar Sede central" }),
      );
      await userEvent.click(domicilios.getByRole("button", { name: "Reactivar Calle Falsa 742" }));

      await waitFor(() => expect(calls(fetchMock, "PATCH", "/admin/sites/s2")).toHaveLength(1));
      expect(await calls(fetchMock, "PATCH", "/admin/sites/s1")[0].json()).toEqual({
        is_active: false,
      });
      expect(await calls(fetchMock, "PATCH", "/admin/sites/s2")[0].json()).toEqual({
        is_active: true,
      });
      expect(domicilios.queryByRole("button", { name: /Borrar/ })).not.toBeInTheDocument();
    });

    // Criterio 6: el contacto se asocia a un domicilio activo o queda como general.
    it("asocia un contacto a un domicilio y lo muestra en la lista", async () => {
      const fetchMock = conDomicilios((request, url) => {
        if (url.pathname.endsWith("/contacts") && request.method === "GET") {
          return json([{ ...ANA, client_site_id: "s1" }]);
        }
        if (url.pathname.endsWith("/contacts") && request.method === "POST") {
          return json({ ...ANA, id: "k2", name: "Beto", client_site_id: "s1" }, 201);
        }
        return undefined;
      });
      await abrirFicha();
      await seccion("Contactos");

      const ana = within(await screen.findByRole("listitem", { name: "Ana Pérez" }));
      expect(await ana.findByText("Sede central")).toBeInTheDocument();

      const alta = await abrirNuevo("contacto");
      const selector = alta.getByLabelText("Domicilio");
      // Los domicilios inactivos no se ofrecen para asociar contactos nuevos.
      expect(
        within(selector).queryByRole("option", { name: "Calle Falsa 742" }),
      ).not.toBeInTheDocument();
      await userEvent.selectOptions(selector, "s1");
      await userEvent.type(alta.getByLabelText("Nombre del contacto"), "Beto");
      await userEvent.click(alta.getByRole("button", { name: "Agregar contacto" }));

      await waitFor(() => expect(calls(fetchMock, "POST", "/contacts")).toHaveLength(1));
      expect(await calls(fetchMock, "POST", "/contacts")[0].json()).toMatchObject({
        client_site_id: "s1",
        name: "Beto",
      });
    });
  });

  describe("equipos (E03-03)", () => {
    function conEquipos(extra: Handler = () => undefined) {
      return mockApi(async (request, url) => {
        const propio = await extra(request, url);
        if (propio) {
          return propio;
        }
        if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
          return json(page([HOTEL]));
        }
        if (url.pathname.endsWith("/admin/clients/c1")) {
          return json(HOTEL);
        }
        if (url.pathname.endsWith("/c1/sites") && request.method === "GET") {
          return json([SEDE, DEPOSITO, OTRA_SEDE]);
        }
        if (url.pathname.endsWith("/admin/equipment-types")) {
          return json(TIPOS);
        }
        if (url.pathname.endsWith("/c1/equipment") && request.method === "GET") {
          const siteId = url.searchParams.get("site_id");
          return json([FREEZER, SPLIT].filter((e) => !siteId || e.client_site_id === siteId));
        }
        return undefined;
      });
    }

    async function abrirEquipos() {
      renderClients();
      await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
      return await seccion("Equipos");
    }

    // Criterio 6: ubicación y tipo primero, después código, domicilio, marca y modelo.
    it("lista los equipos del cliente con ubicación, tipo, código y domicilio", async () => {
      conEquipos();
      const equipos = await abrirEquipos();

      const split = within(await equipos.findByRole("listitem", { name: "EA1064201" }));
      expect(split.getByText("Habitación 12")).toBeInTheDocument();
      expect(await split.findByText("Aire acondicionado")).toBeInTheDocument();
      expect(await split.findByText("Sede central")).toBeInTheDocument();
      expect(split.getByText("Marca Ficticia")).toBeInTheDocument();
      expect(split.getByText("Split 3000")).toBeInTheDocument();
      expect(equipos.getByRole("listitem", { name: "EF1064202" })).toBeInTheDocument();
    });

    // Criterio 6: filtro por domicilio.
    it("filtra los equipos por domicilio", async () => {
      const fetchMock = conEquipos();
      const equipos = await abrirEquipos();
      await equipos.findByRole("listitem", { name: "EF1064202" });

      await userEvent.selectOptions(await equipos.findByLabelText("Filtrar por domicilio"), "s1");

      await waitFor(() =>
        expect(equipos.queryByRole("listitem", { name: "EF1064202" })).not.toBeInTheDocument(),
      );
      const ultima = calls(fetchMock, "GET", "/c1/equipment").at(-1);
      expect(new URL(ultima!.url).searchParams.get("site_id")).toBe("s1");
    });

    // Criterio 7: cada domicilio muestra su cantidad de equipos.
    it("muestra la cantidad de equipos de cada domicilio", async () => {
      conEquipos();
      renderClients();
      await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
      const domicilios = await seccion("Domicilios");

      const sede = within(await domicilios.findByRole("listitem", { name: "Sede central" }));
      expect(sede.getByText("2 equipos")).toBeInTheDocument();
      const deposito = within(domicilios.getByRole("listitem", { name: "Depósito" }));
      expect(deposito.getByText("1 equipo")).toBeInTheDocument();
    });

    // Criterios 1 y 8: alta con lo mínimo; solo se ofrecen domicilios y tipos activos.
    it("agrega un equipo con domicilio, tipo y ubicación", async () => {
      const fetchMock = conEquipos((request, url) =>
        url.pathname.endsWith("/c1/equipment") && request.method === "POST"
          ? json({ ...SPLIT, id: "e3", internal_code: "EA1064203" }, 201)
          : undefined,
      );
      await abrirEquipos();

      const alta = await abrirNuevo("equipo");
      const domicilio = await alta.findByLabelText("Domicilio");
      await within(domicilio).findByRole("option", { name: "Sede central" });
      expect(
        within(domicilio).queryByRole("option", { name: "Calle Falsa 742" }),
      ).not.toBeInTheDocument();
      const tipo = alta.getByLabelText("Tipo de equipo");
      await within(tipo).findByRole("option", { name: "Freezer" });
      expect(within(tipo).queryByRole("option", { name: "Tipo viejo" })).not.toBeInTheDocument();

      await userEvent.selectOptions(domicilio, "s3");
      await userEvent.selectOptions(tipo, "t2");
      await userEvent.type(alta.getByLabelText("Ubicación"), "Cámara 2");
      await userEvent.click(alta.getByRole("button", { name: "Agregar equipo" }));

      await waitFor(() => expect(calls(fetchMock, "POST", "/c1/equipment")).toHaveLength(1));
      expect(await calls(fetchMock, "POST", "/c1/equipment")[0].json()).toEqual({
        client_site_id: "s3",
        equipment_type_id: "t2",
        location_note: "Cámara 2",
        brand: null,
        model: null,
        serial_number: null,
        notes: null,
        capacity_frigorias: null,
        refrigerant: null,
        power_supply: null,
      });
    });

    // Criterio 9: la ubicación es obligatoria, también en el cliente.
    it("no manda un equipo sin ubicación ni tipo", async () => {
      const fetchMock = conEquipos();
      await abrirEquipos();

      const alta = await abrirNuevo("equipo");
      await userEvent.type(alta.getByLabelText("Ubicación"), "   ");
      await userEvent.click(alta.getByRole("button", { name: "Agregar equipo" }));

      expect(await alta.findByText("Falta el tipo de equipo y la ubicación.")).toBeInTheDocument();
      expect(calls(fetchMock, "POST", "/c1/equipment")).toHaveLength(0);
    });

    // E03-10: frigorías, gas y alimentación.
    it("carga los datos técnicos y los muestra en la lista", async () => {
      const fetchMock = conEquipos((request, url) =>
        url.pathname.endsWith("/admin/equipment/e1") && request.method === "PATCH"
          ? json({ ...SPLIT, capacity_frigorias: 3000, refrigerant: "R410A", power_supply: "220" })
          : undefined,
      );
      const equipos = await abrirEquipos();

      await userEvent.click(await equipos.findByRole("button", { name: "Editar EA1064201" }));
      const edicion = within(equipos.getByRole("form", { name: "Editar EA1064201" }));
      await userEvent.type(edicion.getByLabelText("Frigorías"), "3000");
      await userEvent.selectOptions(edicion.getByLabelText("Gas"), "R410A");
      await userEvent.selectOptions(edicion.getByLabelText("Alimentación"), "220");
      await userEvent.click(edicion.getByRole("button", { name: "Guardar" }));

      await waitFor(() => expect(calls(fetchMock, "PATCH", "/admin/equipment/e1")).toHaveLength(1));
      expect(await calls(fetchMock, "PATCH", "/admin/equipment/e1")[0].json()).toMatchObject({
        capacity_frigorias: 3000,
        refrigerant: "R410A",
        power_supply: "220",
      });
    });

    it("muestra los datos técnicos en la lista", async () => {
      conEquipos((request, url) =>
        url.pathname.endsWith("/c1/equipment") && request.method === "GET"
          ? json([
              { ...SPLIT, capacity_frigorias: 3000, refrigerant: "R410A", power_supply: "220" },
            ])
          : undefined,
      );
      const equipos = await abrirEquipos();

      expect(await equipos.findByText("3.000 frigorías · Gas R410A · 220 V")).toBeInTheDocument();
    });

    // Criterio 5: editar y mudar sin mandar el código ni campos de más.
    it("edita y muda un equipo a otro domicilio", async () => {
      const fetchMock = conEquipos((request, url) =>
        url.pathname.endsWith("/admin/equipment/e1") && request.method === "PATCH"
          ? json({ ...SPLIT, client_site_id: "s3", location_note: "Depósito norte" })
          : undefined,
      );
      const equipos = await abrirEquipos();

      await userEvent.click(await equipos.findByRole("button", { name: "Editar EA1064201" }));
      const edicion = within(equipos.getByRole("form", { name: "Editar EA1064201" }));
      await userEvent.selectOptions(edicion.getByLabelText("Domicilio"), "s3");
      await userEvent.clear(edicion.getByLabelText("Ubicación"));
      await userEvent.type(edicion.getByLabelText("Ubicación"), "Depósito norte");
      await userEvent.click(edicion.getByRole("button", { name: "Guardar" }));

      await waitFor(() => expect(calls(fetchMock, "PATCH", "/admin/equipment/e1")).toHaveLength(1));
      expect(await calls(fetchMock, "PATCH", "/admin/equipment/e1")[0].json()).toEqual({
        client_site_id: "s3",
        equipment_type_id: "t1",
        location_note: "Depósito norte",
        brand: "Marca Ficticia",
        model: "Split 3000",
        serial_number: null,
        notes: null,
        capacity_frigorias: null,
        refrigerant: null,
        power_supply: null,
      });
    });

    it("muestra el error del backend al guardar", async () => {
      conEquipos((request, url) =>
        url.pathname.endsWith("/c1/equipment") && request.method === "POST"
          ? json(
              { detail: { code: "site_inactive", message: "El domicilio está desactivado." } },
              422,
            )
          : undefined,
      );
      await abrirEquipos();

      const alta = await abrirNuevo("equipo");
      await within(await alta.findByLabelText("Domicilio")).findByRole("option", {
        name: "Sede central",
      });
      await userEvent.selectOptions(alta.getByLabelText("Domicilio"), "s1");
      await userEvent.selectOptions(alta.getByLabelText("Tipo de equipo"), "t1");
      await userEvent.type(alta.getByLabelText("Ubicación"), "Oficina");
      await userEvent.click(alta.getByRole("button", { name: "Agregar equipo" }));

      expect(await alta.findByText("El domicilio está desactivado.")).toBeInTheDocument();
    });
  });

  describe("historial (E03-04)", () => {
    const TERMINADA: ClientOrder = {
      id: "o1",
      number: 12,
      created_at: "2026-10-20T15:00:00Z",
      status: "done",
      work_type_name: "Reparación",
      site_label: "Sede central",
      site_address: "Av. Siempre Viva 742",
      equipment: { id: "e1", internal_code: "EA1064201", location_note: "Habitación 12" },
      crew_name: "Escuadrilla 1",
      has_closure: true,
      imported: false,
    };
    const PENDIENTE: ClientOrder = {
      ...TERMINADA,
      id: "o2",
      number: 9,
      created_at: "2026-10-18T15:00:00Z",
      status: "pending",
      equipment: null,
      crew_name: null,
      has_closure: false,
    };
    const CIERRE = {
      outcome: "done",
      closed_at: "2026-10-21T18:00:00Z",
      closed_by_name: "Celular 1",
      crew_name: "Escuadrilla 1",
      technicians: ["Ana Ficticia"],
      tasks: [],
      failure: "Pérdida de gas",
      repairs: [{ name: "Soldadura en la cañería", is_other: false }],
      equipment_condition: "working",
      not_done_reason: null,
      observation: null,
      photos: [],
      signature: null,
      no_signature_reason: null,
      no_signature_text: null,
      checklist: [],
    } as unknown as ClosureDetail;

    function conHistorial(ordenes: (url: URL) => Response) {
      return mockApi((request, url) => {
        if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
          return json(page([HOTEL]));
        }
        if (url.pathname.endsWith("/admin/clients/c1")) {
          return json(HOTEL);
        }
        if (url.pathname.endsWith("/c1/orders")) {
          return ordenes(url);
        }
        if (url.pathname.endsWith("/admin/orders/o1/closure")) {
          return json(CIERRE);
        }
        return undefined;
      });
    }

    async function abrirHistorial() {
      renderClients();
      await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
      return await seccion("Historial");
    }

    function pagina(items: ClientOrder[], total = items.length, offset = 0) {
      return json({ items, total, limit: 20, offset });
    }

    // Criterios 1 y 2: cada orden con lo suyo y, si tiene cierre, "Ver cierre".
    it("lista las órdenes del cliente y abre el cierre", async () => {
      conHistorial(() => pagina([TERMINADA, PENDIENTE]));
      const historial = await abrirHistorial();

      const [, primera, segunda] = await historial.findAllByRole("row");
      expect(
        within(primera)
          .getAllByRole("cell")
          .map((td) => td.textContent),
      ).toEqual([
        "12",
        "20/10/2026",
        "Terminada",
        "Reparación",
        "Sede central",
        "EA1064201",
        "Escuadrilla 1",
        "Ver cierre",
      ]);
      expect(within(segunda).getByText("Pendiente")).toBeInTheDocument();
      expect(within(segunda).queryByRole("button")).not.toBeInTheDocument();

      await userEvent.click(
        historial.getByRole("button", { name: "Ver el cierre de la orden N° 12" }),
      );
      const cierre = await historial.findByLabelText("Cierre de la orden N° 12");
      expect(within(cierre).getByText("Soldadura en la cañería")).toBeInTheDocument();
    });

    // Criterio 3: de a 20, con filtros que vuelven a la primera página.
    it("pagina de a 20 y filtra por tipo de trabajo y período", async () => {
      const fetchMock = conHistorial((url) =>
        url.searchParams.get("offset") === "20"
          ? pagina([PENDIENTE], 21, 20)
          : pagina([TERMINADA], 21),
      );
      const historial = await abrirHistorial();

      expect(await historial.findByText("1 a 1 de 21")).toBeInTheDocument();
      await userEvent.click(historial.getByRole("button", { name: "Siguiente" }));
      expect(await historial.findByText("21 a 21 de 21")).toBeInTheDocument();

      await userEvent.type(historial.getByLabelText("Creadas desde"), "2026-10-01");
      await waitFor(() => {
        const [ultimo] = calls(fetchMock, "GET", "/c1/orders").slice(-1);
        const params = new URL(ultimo.url).searchParams;
        expect(params.get("created_from")).toBe("2026-10-01");
        expect(params.get("offset")).toBe("0");
        expect(params.get("limit")).toBe("20");
      });
    });

    // Criterio 5: sin órdenes o sin resultados, un mensaje y no una tabla vacía.
    it("avisa si el cliente no tiene órdenes", async () => {
      conHistorial(() => pagina([]));
      const historial = await abrirHistorial();

      expect(
        await historial.findByText("Este cliente todavía no tiene órdenes."),
      ).toBeInTheDocument();
      expect(historial.queryByRole("table")).not.toBeInTheDocument();
    });

    it("avisa si ninguna orden coincide con los filtros", async () => {
      conHistorial((url) =>
        url.searchParams.get("created_to") ? pagina([]) : pagina([TERMINADA]),
      );
      const historial = await abrirHistorial();
      await historial.findByRole("table");

      await userEvent.type(historial.getByLabelText("Hasta"), "2026-01-01");

      expect(
        await historial.findByText("Ninguna orden coincide con los filtros."),
      ).toBeInTheDocument();
      await userEvent.click(historial.getByRole("button", { name: "Limpiar filtros" }));
      expect(await historial.findByRole("table")).toBeInTheDocument();
    });

    // E11-03: el historial de Persat se marca y deja ver su detalle.
    it("marca las importadas de Persat y muestra su detalle", async () => {
      mockApi((request, url) => {
        if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
          return json(page([HOTEL]));
        }
        if (url.pathname.endsWith("/admin/clients/c1")) {
          return json(HOTEL);
        }
        if (url.pathname.endsWith("/c1/orders")) {
          return json({
            items: [
              {
                ...TERMINADA,
                has_closure: false,
                imported: true,
                description: "Persat N° 5001 · cerrada\nNo enfría",
              },
            ],
            total: 1,
            limit: 20,
            offset: 0,
          });
        }
        return undefined;
      });
      renderClients();
      await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
      await seccion("Historial");

      expect(await screen.findByText("Importada de Persat")).toBeInTheDocument();
      await userEvent.click(
        screen.getByRole("button", { name: "Ver el detalle de Persat de la orden N° 12" }),
      );
      expect(screen.getByText(/Persat N° 5001 · cerrada/)).toBeInTheDocument();
    });
  });

  describe("búsqueda (E03-06)", () => {
    const RESULTADOS = {
      clients: [
        { id: "c1", number: "10642", name: "Hotel Ficticio", address: "Calle 1", deleted: false },
      ],
      equipment: [
        {
          id: "e9",
          internal_code: "EA1064201",
          location_note: "Habitación 12",
          equipment_type_name: "Aire acondicionado",
          brand: "Marca Ficticia",
          model: null,
          client_id: "c1",
          client_name: "Hotel Ficticio",
          site_label: "Sede central",
          site_address: "Calle 1",
          deleted: true,
        },
      ],
    };

    function conBusqueda(resultados = RESULTADOS) {
      return mockApi((_request, url) => {
        if (url.pathname.endsWith("/admin/search")) {
          return json(
            url.searchParams.get("q") === "zzz" ? { clients: [], equipment: [] } : resultados,
          );
        }
        if (url.pathname.endsWith("/admin/clients/c1")) {
          return json(HOTEL);
        }
        return undefined;
      });
    }

    it("busca clientes y equipos y abre la ficha del cliente", async () => {
      const user = userEvent.setup();
      const fetchMock = conBusqueda();
      renderClients();

      await user.type(screen.getByRole("searchbox", { name: "Buscar" }), "hotel");

      const clientes = await screen.findByRole("list", { name: "Clientes encontrados" });
      expect(clientes).toHaveTextContent("Hotel Ficticio");
      expect(clientes).toHaveTextContent("N° 10642 · Calle 1");
      const equipos = screen.getByRole("list", { name: "Equipos encontrados" });
      expect(equipos).toHaveTextContent("EA1064201 · Habitación 12");
      expect(equipos).toHaveTextContent("Aire acondicionado Marca Ficticia");
      expect(equipos).toHaveTextContent("Hotel Ficticio, Sede central · Dado de baja");
      const [busqueda] = calls(fetchMock, "GET", "/admin/search").slice(-1);
      expect(new URL(busqueda.url).searchParams.get("q")).toBe("hotel");

      await user.click(within(equipos).getByRole("button"));
      expect(await screen.findByRole("heading", { name: "Hotel Ficticio" })).toBeInTheDocument();
      expect(screen.queryByRole("list", { name: "Clientes encontrados" })).not.toBeInTheDocument();
    });

    it("avisa si no encuentra nada", async () => {
      const user = userEvent.setup();
      conBusqueda();
      renderClients();

      await user.type(screen.getByRole("searchbox", { name: "Buscar" }), "zzz");

      expect(await screen.findByText("No se encontró nada con «zzz».")).toBeInTheDocument();
    });

    // Criterio 3: las bajas solo si se piden.
    it("pide las bajas con la casilla", async () => {
      const user = userEvent.setup();
      const fetchMock = conBusqueda();
      renderClients();

      await user.click(screen.getByRole("checkbox", { name: "Incluir bajas" }));
      await user.type(screen.getByRole("searchbox", { name: "Buscar" }), "hotel");

      await screen.findByRole("list", { name: "Clientes encontrados" });
      const [busqueda] = calls(fetchMock, "GET", "/admin/search").slice(-1);
      expect(new URL(busqueda.url).searchParams.get("include_deleted")).toBe("true");
    });

    it("con una sola letra no busca", async () => {
      const user = userEvent.setup();
      const fetchMock = conBusqueda();
      renderClients();

      await user.type(screen.getByRole("searchbox", { name: "Buscar" }), "h");
      await new Promise((resolve) => setTimeout(resolve, 400));

      expect(calls(fetchMock, "GET", "/admin/search")).toHaveLength(0);
    });
  });

  describe("baja, unificación y traslados (E03-07, E03-08, E03-09)", () => {
    function conCliente(extra: Handler = () => undefined) {
      return mockApi(async (request, url) => {
        const propio = await extra(request, url);
        if (propio) {
          return propio;
        }
        if (url.pathname.endsWith("/admin/clients") && request.method === "GET") {
          const q = url.searchParams.get("q");
          if (q) {
            return json(page([PANADERIA]));
          }
          return json(page(url.searchParams.get("deleted") === "true" ? [] : [HOTEL]));
        }
        if (url.pathname.endsWith("/admin/clients/c1") && request.method === "GET") {
          return json(HOTEL);
        }
        if (url.pathname.endsWith("/c1/audit")) {
          return json([]);
        }
        if (url.pathname.endsWith("/c1/sites") && request.method === "GET") {
          return json([SEDE]);
        }
        if (url.pathname.endsWith("/c2/sites") && request.method === "GET") {
          return json([{ ...OTRA_SEDE, id: "s9", client_id: "c2" }]);
        }
        if (url.pathname.endsWith("/admin/equipment-types")) {
          return json(TIPOS);
        }
        if (url.pathname.endsWith("/c1/equipment") && request.method === "GET") {
          return json(url.searchParams.get("deleted") === "true" ? [] : [SPLIT]);
        }
        return undefined;
      });
    }

    async function abrirCliente() {
      renderClients();
      await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
      return await seccion("Baja y unificación");
    }

    it("da de baja al cliente y muestra el error si tiene órdenes abiertas", async () => {
      const fetchMock = conCliente((request, url) =>
        request.method === "POST" && url.pathname.endsWith("/c1/deactivation")
          ? json(
              {
                detail: {
                  code: "client_has_open_orders",
                  message: "El cliente tiene órdenes abiertas: N° 7. Cerralas o cancelalas antes.",
                },
              },
              409,
            )
          : undefined,
      );
      const baja = await abrirCliente();

      await userEvent.click(baja.getByRole("button", { name: "Dar de baja" }));

      expect(await baja.findByRole("alert")).toHaveTextContent("órdenes abiertas: N° 7");
      expect(calls(fetchMock, "POST", "/c1/deactivation")).toHaveLength(1);
    });

    it("unifica en otro cliente después de ver qué se mueve", async () => {
      const fetchMock = conCliente((request, url) => {
        if (url.pathname.endsWith("/c1/merge-preview")) {
          return json({
            source_id: "c1",
            source_name: "Hotel Ficticio",
            source_number: "10642",
            target_id: "c2",
            target_name: "Panadería El Trigal",
            target_number: "10643",
            sites: 1,
            contacts: 2,
            equipment: 3,
            orders: 4,
          });
        }
        if (request.method === "POST" && url.pathname.endsWith("/c1/merge")) {
          return json({});
        }
        return undefined;
      });
      const baja = await abrirCliente();

      await userEvent.click(baja.getByRole("button", { name: "Unificar en otro cliente" }));
      await userEvent.type(baja.getByRole("combobox"), "Panad");
      await userEvent.click(
        await screen.findByRole("button", { name: /Elegir Panadería El Trigal/ }),
      );

      expect(
        await baja.findByText(/1 domicilios, 3 equipos, 2 contactos y 4 órdenes/),
      ).toBeInTheDocument();
      await userEvent.click(baja.getByRole("button", { name: "Confirmar unificación" }));
      await waitFor(() => expect(calls(fetchMock, "POST", "/c1/merge")).toHaveLength(1));
      const [post] = calls(fetchMock, "POST", "/c1/merge");
      expect(await post.json()).toEqual({ into_client_id: "c2" });
    });

    it("pasa un equipo a un domicilio de otro cliente", async () => {
      const fetchMock = conCliente((request, url) =>
        request.method === "POST" && url.pathname.endsWith("/e1/transfer")
          ? json({ ...SPLIT, internal_code: "EA1064301", client_site_id: "s9" })
          : undefined,
      );
      renderClients();
      await userEvent.click(await screen.findByRole("button", { name: "Ver Hotel Ficticio" }));
      const equipos = await seccion("Equipos");

      await userEvent.click(
        await equipos.findByRole("button", { name: "Pasar EA1064201 a otro cliente" }),
      );
      await userEvent.type(
        equipos.getByPlaceholderText("Elegí de la lista o escribí el nombre o número"),
        "Panad",
      );
      await userEvent.click(
        await screen.findByRole("button", { name: /Elegir Panadería El Trigal/ }),
      );
      await userEvent.click(await equipos.findByRole("button", { name: "Pasar el equipo" }));

      await waitFor(() => expect(calls(fetchMock, "POST", "/e1/transfer")).toHaveLength(1));
      const [post] = calls(fetchMock, "POST", "/e1/transfer");
      expect(await post.json()).toEqual({ client_site_id: "s9" });
    });
  });
});
