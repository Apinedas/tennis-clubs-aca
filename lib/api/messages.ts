// Traduce fallos de la API a los textos en español de la interfaz. La API
// solo aporta el código/estado; nunca se muestra su mensaje.

import type { ApiFailure } from "./client.ts";

export const API_DOWN_MESSAGE =
  "No pudimos conectar con el servicio. Intenta de nuevo en unos minutos.";

export const FORBIDDEN_MESSAGE = "No tienes permiso para hacer esto.";

// 503 de la API (Supabase caído), 502/504 del proxy, o la API no responde.
export function isUnavailable(failure: ApiFailure): boolean {
  return (
    failure.status === 503 ||
    failure.status === 502 ||
    failure.status === 504 ||
    failure.code === "api_unreachable" ||
    failure.code === "api_not_configured"
  );
}

export type MessageMap = {
  // Texto por defecto de la operación ("No pudimos crear la cancha.").
  fallback: string;
  // 409: duplicado o con dependencias.
  conflict?: string;
  forbidden?: string;
  notFound?: string;
  // 400: dato inválido que el formulario no atrapó antes.
  badRequest?: string;
};

export function errorMessage(failure: ApiFailure, map: MessageMap): string {
  if (isUnavailable(failure)) return API_DOWN_MESSAGE;
  switch (failure.status) {
    case 400:
      return map.badRequest ?? map.fallback;
    case 403:
      return map.forbidden ?? FORBIDDEN_MESSAGE;
    case 404:
      return map.notFound ?? map.fallback;
    case 409:
      return map.conflict ?? map.fallback;
    default:
      return map.fallback;
  }
}
