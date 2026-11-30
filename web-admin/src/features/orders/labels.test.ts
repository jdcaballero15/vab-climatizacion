import { describe, expect, it } from "vitest";

import { timelineLabel } from "./labels";
import type { TimelineEntry } from "./types";

function evento(eventType: string): TimelineEntry {
  return {
    event_type: eventType,
    from_status: null,
    to_status: null,
    occurred_at: "2026-11-30T12:00:00Z",
    actor_name: "Admin Ficticia",
    note: null,
  } as TimelineEntry;
}

describe("timelineLabel", () => {
  // E04-16, criterio 8: sacar o agregar reparaciones queda en la línea de tiempo, en español.
  it("nombra el cambio de reparaciones", () => {
    expect(timelineLabel(evento("repairs_changed"))).toBe("Cambio de reparaciones");
  });
});
