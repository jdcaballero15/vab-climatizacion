import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { BillingForm } from "./BillingForm";

const IMPORTES = {
  parts_amount: "0.00",
  repairs_amount: "0.00",
  labor_amount: "0.00",
  charges_amount: "0.00",
  total: "0.00",
  updated_by_name: null,
  updated_at: null,
  invoice: null,
  payment: null,
};

function json(body: unknown) {
  return new Response(JSON.stringify(body), {
    status: 200,
    headers: { "Content-Type": "application/json" },
  });
}

function stubApi() {
  vi.stubGlobal(
    "fetch",
    vi.fn(async (request: Request) => {
      const path = new URL(request.url).pathname;
      if (path.endsWith("/billing")) {
        return json(IMPORTES);
      }
      if (path.endsWith("/materials")) {
        return json({ approved: false, approved_at: null, lines: [], total: "0.00" });
      }
      if (path.endsWith("/repairs")) {
        return json({ approved: false, visits: [], lines: [], others: [], total: "0.00" });
      }
      return json([]);
    }),
  );
}

function renderBilling(status: "done" | "cancelled") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <BillingForm order={{ id: "o3", number: 3, status }} />
    </QueryClientProvider>,
  );
}

afterEach(() => vi.restoreAllMocks());

describe("BillingForm", () => {
  it("terminada sin aprobar ofrece aprobar", async () => {
    stubApi();
    renderBilling("done");

    expect(await screen.findByRole("button", { name: /Aprobar/ })).toBeInTheDocument();
  });

  it("cancelada sin aprobar no ofrece aprobar", async () => {
    stubApi();
    renderBilling("cancelled");

    await screen.findByText("Reparaciones");
    expect(screen.queryByRole("button", { name: /Aprobar/ })).not.toBeInTheDocument();
  });
});
