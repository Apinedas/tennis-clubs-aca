import "server-only";
import { redirect } from "next/navigation";
import { createClient } from "@/lib/supabase/server";
import { callApi, type ApiResult } from "./client.ts";

type Init = { method?: "GET" | "POST" | "PATCH" | "DELETE"; body?: unknown };

// Llamada a la API desde Server Components y Server Actions, con el token de
// la sesión. Sin caché (`no-store`): tras crear, editar o borrar, el cambio
// se ve de inmediato. Un 401 manda al login; el resto lo resuelve quien llama.
//
// `redirect` lanza una excepción especial: no envolver esta función en try/catch.
export async function apiServer<T>(path: string, init: Init = {}): Promise<ApiResult<T>> {
  const supabase = await createClient();
  // El token solo se reenvía: quien lo valida es la API contra Supabase Auth.
  const { data } = await supabase.auth.getSession();

  const result = await callApi<T>({
    baseUrl: process.env.NEXT_PUBLIC_API_URL,
    token: data.session?.access_token,
    path,
    method: init.method,
    body: init.body,
    init: { cache: "no-store" },
  });

  if (!result.ok && result.status === 401) redirect("/login");
  if (!result.ok && result.code === "api_not_configured") {
    console.error("Falta NEXT_PUBLIC_API_URL: copia .env.local.example a .env.local.");
  }
  return result;
}
