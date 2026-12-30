import { createClient } from "@/lib/supabase/client";
import { callApi, type ApiResult } from "./client.ts";

type Init = { method?: "GET" | "POST" | "PATCH" | "DELETE"; body?: unknown };

// Llamada a la API directo desde el navegador (cross-origin, por eso la API
// necesita CORS). La usa solo "Cancelar reserva".
export async function apiBrowser<T>(path: string, init: Init = {}): Promise<ApiResult<T>> {
  const { data } = await createClient().auth.getSession();
  return callApi<T>({
    baseUrl: process.env.NEXT_PUBLIC_API_URL,
    token: data.session?.access_token,
    path,
    method: init.method,
    body: init.body,
  });
}
