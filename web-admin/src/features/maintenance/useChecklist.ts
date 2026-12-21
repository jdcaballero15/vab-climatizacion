import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../../api/client";
import { catalogSaveError } from "../catalogs/errors";
import type { CheckStep, CheckStepUpdate, MaintenanceTemplate } from "./types";

const STEPS_KEY = ["maintenance-check-steps"] as const;

/** Tipos de mantenimiento activos, en su orden (E07-11): salen de la base, no del código. */
export function useMaintenanceTemplates() {
  return useQuery<MaintenanceTemplate[]>({
    queryKey: ["maintenance-templates"],
    queryFn: async () => {
      const { data, error } = await api.GET("/admin/maintenance/templates");
      if (error || !data) {
        throw new Error("no se pudieron cargar los tipos de mantenimiento");
      }
      return data;
    },
    staleTime: Infinity,
  });
}

/** Pasos del checklist de un tipo de mantenimiento, en orden (E07-01, E07-10, E07-11). */
export function useCheckSteps(templateId: string, includeInactive: boolean) {
  return useQuery<CheckStep[]>({
    queryKey: [...STEPS_KEY, { templateId, includeInactive }],
    enabled: templateId !== "",
    queryFn: async () => {
      const { data, error } = await api.GET("/admin/maintenance/check-steps", {
        params: { query: { template_id: templateId, include_inactive: includeInactive } },
      });
      if (error || !data) {
        throw new Error("no se pudo cargar el checklist");
      }
      return data;
    },
  });
}

export function useCreateCheckStep(templateId: string) {
  const queryClient = useQueryClient();
  return useMutation<CheckStep, Error, string>({
    mutationFn: async (name) => {
      const { data, error, response } = await api.POST("/admin/maintenance/check-steps", {
        body: { name, template_id: templateId },
      });
      if (error || !data) {
        throw catalogSaveError(response?.status, "no se pudo agregar el paso");
      }
      return data;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: STEPS_KEY }),
  });
}

export function useUpdateCheckStep(stepId: string) {
  const queryClient = useQueryClient();
  return useMutation<CheckStep, Error, CheckStepUpdate>({
    mutationFn: async (body) => {
      const { data, error, response } = await api.PATCH(
        "/admin/maintenance/check-steps/{step_id}",
        { params: { path: { step_id: stepId } }, body },
      );
      if (error || !data) {
        throw catalogSaveError(response?.status, "no se pudo guardar el paso");
      }
      return data;
    },
    onSuccess: () => queryClient.invalidateQueries({ queryKey: STEPS_KEY }),
  });
}

/** El orden nuevo de los pasos activos de un tipo: todos, como se ven en la lista. */
export function useReorderCheckSteps(templateId: string) {
  const queryClient = useQueryClient();
  return useMutation<CheckStep[], Error, string[]>({
    mutationFn: async (stepIds) => {
      const { data, error } = await api.PUT("/admin/maintenance/check-steps/order", {
        body: { step_ids: stepIds, template_id: templateId },
      });
      if (error || !data) {
        const detail = (error as { detail?: { message?: unknown } } | undefined)?.detail;
        throw new Error(
          typeof detail?.message === "string" ? detail.message : "No se pudo cambiar el orden.",
        );
      }
      return data;
    },
    onSettled: () => queryClient.invalidateQueries({ queryKey: STEPS_KEY }),
  });
}
