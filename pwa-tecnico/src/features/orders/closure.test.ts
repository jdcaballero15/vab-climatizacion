import { describe, expect, it } from "vitest";

import {
  EMPTY_DRAFT,
  OTHER,
  missingFields,
  repairsFor,
  restoreDraft,
  toClosurePayload,
  type ClosureDraft,
  type ClosureOptions,
} from "./closure";

const OPTIONS: ClosureOptions = {
  technicians: [{ id: "t1", name: "Ana Ficticia" }],
  tasks: [{ id: "k1", name: "Limpiar filtros" }],
  requires_failure_repair: true,
  failures: [
    {
      id: "f1",
      name: "No enfría",
      repairs: [
        { id: "r1", name: "Carga de gas" },
        { id: "r2", name: "Cambio de capacitor" },
      ],
    },
    { id: "f2", name: "Pierde agua", repairs: [] },
  ],
  parts: [
    { id: "p1", name: "Gas R410A", unit: "kg" },
    { id: "p2", name: "Caño de cobre 1/4", unit: "metro" },
  ],
  workshop_stage: null,
  checklist: [],
};

function draft(overrides: Partial<ClosureDraft> = {}): ClosureDraft {
  return {
    ...EMPTY_DRAFT,
    technicianIds: ["t1"],
    outcome: "done",
    failure: "f1",
    repairs: ["r1"],
    equipmentCondition: "working",
    noSignatureReason: "refused",
    ...overrides,
  };
}

describe("missingFields", () => {
  it("un cierre completo no tiene faltantes", () => {
    expect(missingFields(draft(), OPTIONS)).toEqual({});
  });

  // E05-04, criterios 2 y 8; E05-08, criterio 1.
  it("pide quiénes fueron y el resultado", () => {
    expect(missingFields(EMPTY_DRAFT, OPTIONS)).toEqual({
      technician_ids: "Tildá quiénes fueron.",
      outcome: "Elegí el resultado.",
      signature: "Pedile la firma al cliente o elegí por qué no firma.",
    });
  });

  // E05-07, criterio 2: la firma o el motivo, con cualquier resultado.
  it("pide la firma o el motivo por el que no hay", () => {
    expect(missingFields(draft({ noSignatureReason: null }), OPTIONS)).toEqual({
      signature: "Pedile la firma al cliente o elegí por qué no firma.",
    });
    expect(missingFields(draft({ noSignatureReason: "client_absent" }), OPTIONS)).toEqual({});
    expect(
      missingFields(draft({ noSignatureReason: "other", noSignatureText: " " }), OPTIONS),
    ).toEqual({ no_signature_text: "Escribí por qué no firma." });
  });

  // E05-07, criterio 3.
  it("con la firma trazada pide el nombre de quien firma", () => {
    const signed = draft({ noSignatureReason: null, signerName: " " });
    expect(missingFields(signed, OPTIONS, true)).toEqual({
      signer_name: "Escribí el nombre de quien firma.",
    });
    expect(missingFields({ ...signed, signerName: "Rosa Ficticia" }, OPTIONS, true)).toEqual({});
  });

  // E05-04, criterio 4.
  it("con Resuelta y un tipo que la pide, exige falla y reparación", () => {
    expect(missingFields(draft({ failure: "", repairs: [] }), OPTIONS)).toEqual({
      failure_id: "Elegí la falla.",
      repair_ids: "Elegí al menos una reparación.",
    });
  });

  it("no exige falla ni reparación si el tipo no las pide o no está resuelta", () => {
    const sinFalla = { failure: "", repairs: [] };
    expect(missingFields(draft(sinFalla), { ...OPTIONS, requires_failure_repair: false })).toEqual(
      {},
    );
    expect(
      missingFields(draft({ ...sinFalla, outcome: "needs_revisit", observation: "x" }), OPTIONS),
    ).toEqual({});
  });

  // E05-04, criterio 6.
  it('con "Otro" pide cuál y la observación', () => {
    expect(missingFields(draft({ failure: OTHER, repairs: [OTHER] }), OPTIONS)).toEqual({
      failure_other_text: "Escribí cuál es la falla.",
      repair_other_text: "Escribí cuál es la reparación.",
      observation: "Escribí una observación.",
    });
  });

  // E05-04, criterio 7.
  it("pide cómo quedó el equipo y, con observaciones, la observación", () => {
    expect(missingFields(draft({ equipmentCondition: null }), OPTIONS)).toEqual({
      equipment_condition: "Elegí cómo quedó el equipo.",
    });
    expect(missingFields(draft({ equipmentCondition: "working_with_notes" }), OPTIONS)).toEqual({
      observation: "Escribí una observación.",
    });
  });

  // E05-08, criterios 3 y 4.
  it("otra visita pide qué falta; no se pudo hacer no pide el equipo", () => {
    expect(missingFields(draft({ outcome: "needs_revisit", observation: " " }), OPTIONS)).toEqual({
      observation: "Escribí qué falta.",
    });
    expect(
      missingFields(
        draft({
          outcome: "not_done",
          notDoneReason: "client_absent",
          failure: "",
          repairs: [],
          equipmentCondition: null,
        }),
        OPTIONS,
      ),
    ).toEqual({});
  });
});

// E06: taller. Retiro y devolución se firman sí o sí; el galpón no se firma.
describe("missingFields en taller", () => {
  const RETIRO: ClosureOptions = { ...OPTIONS, workshop_stage: "pickup" };
  const GALPON: ClosureOptions = { ...OPTIONS, workshop_stage: "workshop" };

  it("el retiro hecho pide la firma, sin falla, reparación ni estado del equipo", () => {
    const retiro = draft({ failure: "", repairs: [], equipmentCondition: null });
    expect(missingFields(retiro, RETIRO)).toEqual({
      signature: "Pedile la firma al cliente: entrega o recibe el equipo.",
    });
    expect(missingFields({ ...retiro, signerName: "Rosa Ficticia" }, RETIRO, true)).toEqual({});
  });

  it("un retiro que no se pudo hacer acepta el motivo sin firma", () => {
    const fallido = draft({
      outcome: "not_done",
      notDoneReason: "client_absent",
      noSignatureReason: "client_absent",
      equipmentCondition: null,
    });
    expect(missingFields(fallido, RETIRO)).toEqual({});
  });

  it("el galpón no pide firma ni motivo", () => {
    expect(missingFields(draft({ noSignatureReason: null }), GALPON)).toEqual({});
  });
});

describe("repairsFor", () => {
  it("solo las reparaciones de la falla elegida", () => {
    expect(repairsFor(draft(), OPTIONS)).toEqual([
      { id: "r1", name: "Carga de gas" },
      { id: "r2", name: "Cambio de capacitor" },
    ]);
    expect(repairsFor(draft({ failure: "f2" }), OPTIONS)).toEqual([]);
    expect(repairsFor(draft({ failure: OTHER }), OPTIONS)).toEqual([]);
  });
});

describe("toClosurePayload", () => {
  it("arma el cierre resuelto con ids de las listas", () => {
    expect(toClosurePayload(draft({ taskIds: ["k1"], observation: "  " }), "key")).toEqual({
      idempotency_key: "key",
      outcome: "done",
      technician_ids: ["t1"],
      task_ids: ["k1"],
      failure_id: "f1",
      failure_other_text: null,
      repair_ids: ["r1"],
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

  // E05-07, criterio 1.
  it("manda la firma subida con el nombre de quien firma", () => {
    const signed = draft({ noSignatureReason: null, signerName: " Rosa Ficticia " });
    expect(toClosurePayload(signed, "key", [], "s1")).toMatchObject({
      signature: { file_id: "s1", signer_name: "Rosa Ficticia" },
      no_signature_reason: null,
      no_signature_text: null,
    });
  });

  it("con un motivo elegido manda el motivo aunque haya firma, y el texto solo con Otro", () => {
    expect(
      toClosurePayload(
        draft({ noSignatureReason: "other", noSignatureText: " Lluvia " }),
        "key",
        [],
        "s1",
      ),
    ).toMatchObject({ signature: null, no_signature_reason: "other", no_signature_text: "Lluvia" });
    expect(
      toClosurePayload(draft({ noSignatureReason: "client_absent", noSignatureText: "x" }), "key"),
    ).toMatchObject({ no_signature_reason: "client_absent", no_signature_text: null });
  });

  // E05-06, criterio 3: las fotos van como ids, en el orden del formulario.
  it("suma los ids de las fotos subidas", () => {
    expect(toClosurePayload(draft(), "key", ["p2", "p1"]).photo_ids).toEqual(["p2", "p1"]);
  });

  it('manda el texto de "Otro" en lugar del id', () => {
    const payload = toClosurePayload(
      draft({ failure: OTHER, failureOther: " Ruido ", repairs: [OTHER], repairOther: "Ajuste" }),
      "key",
    );
    expect(payload).toMatchObject({
      failure_id: null,
      failure_other_text: "Ruido",
      repair_ids: [],
      repair_other_text: "Ajuste",
    });
  });

  // E05-16: varias reparaciones de la falla, en el orden marcado, y "Otro" además.
  it("manda varias reparaciones y el Otro juntos", () => {
    const payload = toClosurePayload(
      draft({ repairs: ["r2", OTHER, "r1"], repairOther: " Ajuste " }),
      "key",
    );
    expect(payload).toMatchObject({ repair_ids: ["r2", "r1"], repair_other_text: "Ajuste" });
    expect(payload).not.toHaveProperty("repair_id");
  });

  it("con No se pudo hacer manda el motivo y no el estado del equipo", () => {
    const payload = toClosurePayload(
      draft({ outcome: "not_done", notDoneReason: "missing_part" }),
      "key",
    );
    expect(payload).toMatchObject({
      outcome: "not_done",
      not_done_reason: "missing_part",
      equipment_condition: null,
    });
  });
});

// E05-13: un borrador guardado puede tener opciones que la oficina sacó después.
describe("restoreDraft", () => {
  it("deja igual un borrador con opciones vigentes", () => {
    const saved = draft({ taskIds: ["k1"], observation: "Filtro sucio" });
    expect(restoreDraft(saved, OPTIONS)).toEqual(saved);
  });

  it("saca técnicos y tareas que ya no están en las listas", () => {
    const saved = draft({ technicianIds: ["t1", "t9"], taskIds: ["k1", "k9"] });
    expect(restoreDraft(saved, OPTIONS)).toMatchObject({ technicianIds: ["t1"], taskIds: ["k1"] });
  });

  it("una falla que ya no está vuelve a sin elegir, con su reparación", () => {
    const saved = draft({ failure: "f9", repairs: ["r1"] });
    expect(restoreDraft(saved, OPTIONS)).toMatchObject({ failure: "", repairs: [] });
  });

  it("una reparación que ya no es de la falla se desmarca y quedan las demás", () => {
    expect(restoreDraft(draft({ repairs: ["r9", "r2"] }), OPTIONS)).toMatchObject({
      failure: "f1",
      repairs: ["r2"],
    });
  });

  // E05-16: un borrador guardado con la versión anterior tenía una sola reparación.
  it("un borrador de antes de E05-16 vuelve con su reparación marcada", () => {
    const viejo = { ...draft(), repair: "r1" } as Partial<ClosureDraft> & { repair: string };
    delete viejo.repairs;
    expect(restoreDraft(viejo as ClosureDraft, OPTIONS).repairs).toEqual(["r1"]);
    const conOtro = { ...draft(), repair: OTHER, repairOther: "Ajuste" } as Partial<ClosureDraft>;
    delete conOtro.repairs;
    expect(restoreDraft(conOtro as ClosureDraft, OPTIONS)).toMatchObject({
      repairs: [OTHER],
      repairOther: "Ajuste",
    });
  });

  it('mantiene "Otro" con su texto', () => {
    const saved = draft({
      failure: OTHER,
      failureOther: "Ruido",
      repairs: [OTHER],
      repairOther: "Ajuste",
    });
    expect(restoreDraft(saved, OPTIONS)).toEqual(saved);
  });
});

// E05-05: materiales usados.
describe("materiales", () => {
  const gas = { key: "m1", part: "p1", otherText: "", quantity: "1,5" };
  const otro = { key: "m2", part: OTHER, otherText: "Cinta aisladora", quantity: "2" };

  it("un borrador guardado antes de los materiales vuelve con la lista vacía", () => {
    const viejo = { ...draft() } as Partial<ClosureDraft>;
    delete viejo.materials;

    expect(restoreDraft(viejo as ClosureDraft, OPTIONS).materials).toEqual([]);
  });

  it("al restaurar saca los materiales que ya no están en la lista y conserva Otro", () => {
    const sacado = { key: "m3", part: "p9", otherText: "", quantity: "1" };

    expect(restoreDraft(draft({ materials: [gas, sacado, otro] }), OPTIONS).materials).toEqual([
      gas,
      otro,
    ]);
  });

  it("marca la cantidad inválida y el Otro sin texto", () => {
    expect(missingFields(draft({ materials: [{ ...gas, quantity: "0" }] }), OPTIONS)).toEqual({
      parts: "Revisá la cantidad de Gas R410A.",
    });
    expect(missingFields(draft({ materials: [{ ...otro, otherText: " " }] }), OPTIONS)).toEqual({
      parts: "Escribí qué material es.",
    });
    expect(missingFields(draft({ materials: [gas, otro] }), OPTIONS)).toEqual({});
  });

  it("los manda con punto decimal y el Otro con su texto", () => {
    expect(toClosurePayload(draft({ materials: [gas, otro] }), "key").parts).toEqual([
      { part_id: "p1", other_text: null, quantity: "1.5" },
      { part_id: null, other_text: "Cinta aisladora", quantity: "2" },
    ]);
    expect(toClosurePayload(draft(), "key").parts).toEqual([]);
  });
});

// E07-06 y E07-08: checklist de mantenimiento.
describe("checklist", () => {
  const MANT: ClosureOptions = {
    ...OPTIONS,
    requires_failure_repair: false,
    checklist: [
      { id: "s1", name: "Limpieza de filtros" },
      { id: "s2", name: "Revisión del drenaje" },
    ],
  };
  const ok = { result: "ok" as const, observation: "", requiresRepair: false };

  it("otra visita puede ir sin checklist, pero si se empieza va completo", () => {
    const revisit = draft({ outcome: "needs_revisit", observation: "Falta repuesto" });
    expect(missingFields(revisit, MANT).checklist).toBeUndefined();
    expect(missingFields({ ...revisit, checklist: { s1: ok } }, MANT).checklist).toBe(
      "Marcá OK, Con falla o No aplica en todos los ítems.",
    );
  });

  it("con requiere reparación la falla pasa a ser obligatoria", () => {
    const sinFalla = draft({
      failure: "",
      repairs: [],
      checklist: {
        s1: ok,
        s2: { result: "not_ok", observation: "Bandeja tapada", requiresRepair: true },
      },
    });
    expect(missingFields(sinFalla, MANT)).toEqual({
      failure_id: "Elegí la falla.",
      repair_ids: "Elegí al menos una reparación.",
    });
    const sinReparar = { ...sinFalla, checklist: { s1: ok, s2: ok } };
    expect(missingFields(sinReparar, MANT)).toEqual({});
  });

  it("un borrador viejo o con pasos que ya no están se limpia", () => {
    const viejo = { ...draft(), checklist: undefined } as unknown as ClosureDraft;
    expect(restoreDraft(viejo, MANT).checklist).toEqual({});
    const otro = draft({ checklist: { s1: ok, quitado: ok } });
    expect(restoreDraft(otro, MANT).checklist).toEqual({ s1: ok });
  });

  it("No se pudo hacer no manda el checklist", () => {
    const noHecha = draft({ outcome: "not_done", checklist: { s1: ok } });
    expect(toClosurePayload(noHecha, "k").checklist).toEqual([]);
  });
});
