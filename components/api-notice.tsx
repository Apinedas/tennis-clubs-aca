import { Alert } from "@/components/ui/alert";
import { API_DOWN_MESSAGE, isUnavailable } from "@/lib/api/messages";
import type { ApiFailure } from "@/lib/api/client";

// Aviso cuando una pantalla no pudo cargar sus datos de la API. Si la API no
// responde, lo dice; si falló otra cosa, usa el texto propio de la pantalla.
export function ApiNotice({ failure, fallback }: { failure: ApiFailure; fallback: string }) {
  return <Alert tone="error">{isUnavailable(failure) ? API_DOWN_MESSAGE : fallback}</Alert>;
}
