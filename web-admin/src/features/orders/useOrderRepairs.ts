import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "../../api/client";
import type { OrderRepairs, RepairLineCreate } from "./types";
import { ORDERS_KEY, saveError } from "./useOrders";

// Bajo el prefijo de órdenes: un cambio refresca también el total del cobro y la aprobación.
const repairsKey = (orderId: string) => [...ORDERS_KEY, orderId, "repairs"] as const;

/** Reparaciones de la orden con precio y total (E04-16). Solo administración. */
export function useOrderRepairs(orderId: string) {
  return useQuery<OrderRepairs>({
    queryKey: repairsKey(orderId),
    queryFn: async () => {
      const { data, error } = await api.GET("/admin/orders/{order_id}/repairs", {
        params: { path: { order_id: orderId } },
      });
      if (error || !data) {
        throw new Error("No se pudieron cargar las reparaciones.");
      }
      return data;
    },
  });
}

function useRepairsMutation<T>(
  orderId: string,
  call: (variables: T) => Promise<{ data?: OrderRepairs; error?: unknown }>,
  fallback: string,
) {
  const queryClient = useQueryClient();
  return useMutation<OrderRepairs, Error, T>({
    mutationFn: async (variables) => {
      const { data, error } = await call(variables);
      if (error || !data) {
        throw saveError(error, fallback);
      }
      return data;
    },
    onSuccess: (data) => {
      queryClient.setQueryData(repairsKey(orderId), data);
      return queryClient.invalidateQueries({ queryKey: ORDERS_KEY });
    },
  });
}

export function useAddRepairLine(orderId: string) {
  return useRepairsMutation<RepairLineCreate>(
    orderId,
    (body) =>
      api.POST("/admin/orders/{order_id}/repairs", {
        params: { path: { order_id: orderId } },
        body,
      }),
    "No se pudo agregar la reparación.",
  );
}

export function useRemoveRepairLine(orderId: string, lineId: string) {
  return useRepairsMutation<void>(
    orderId,
    () =>
      api.POST("/admin/orders/{order_id}/repairs/{line_id}/removal", {
        params: { path: { order_id: orderId, line_id: lineId } },
      }),
    "No se pudo sacar la reparación.",
  );
}
