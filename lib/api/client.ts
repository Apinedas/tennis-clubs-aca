// Cliente HTTP puro de la API REST (api-service). No importa nada de Next ni de
// Supabase: recibe la URL, el token y el fetch por parámetro, así se prueba
// con `node --test`. Los adaptadores de servidor y navegador viven en
// server.ts y browser.ts.

export type ApiFailure = {
  ok: false;
  status: number;
  // Código de la API (validation_error, conflict, ...) o uno local:
  // api_not_configured | api_unreachable | bad_response.
  code: string;
};
export type ApiSuccess<T> = { ok: true; status: number; data: T };
export type ApiResult<T> = ApiSuccess<T> | ApiFailure;

export type CallApiOptions = {
  baseUrl: string | undefined;
  token: string | undefined;
  path: string;
  method?: "GET" | "POST" | "PATCH" | "DELETE";
  body?: unknown;
  fetchImpl?: typeof fetch;
  // Extra para fetch (p. ej. { cache: "no-store" } en el servidor).
  init?: RequestInit;
  timeoutMs?: number;
};

// Con min-instances 0, la primera petición tras un rato inactivo paga el
// arranque en frío de Cloud Run (contenedor + Python + llamadas a Supabase).
// 15 s deja un margen amplio sobre los pocos segundos esperados; no bajarlo sin
// leer docs/despliegue-cloud-run.md ("Arranque en frío y timeout").
export const API_TIMEOUT_MS = 15_000;

function failure(status: number, code: string): ApiFailure {
  return { ok: false, status, code };
}

export async function callApi<T>(opts: CallApiOptions): Promise<ApiResult<T>> {
  const { baseUrl, token, path, method = "GET", body, init } = opts;
  const fetchImpl = opts.fetchImpl ?? fetch;

  if (!baseUrl) return failure(503, "api_not_configured");
  if (!token) return failure(401, "unauthorized");

  let response: Response;
  try {
    response = await fetchImpl(`${baseUrl.replace(/\/+$/, "")}${path}`, {
      ...init,
      method,
      headers: {
        ...(init?.headers as Record<string, string> | undefined),
        Authorization: `Bearer ${token}`,
        ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      },
      body: body !== undefined ? JSON.stringify(body) : undefined,
      signal: AbortSignal.timeout(opts.timeoutMs ?? API_TIMEOUT_MS),
    });
  } catch {
    // API caída, DNS, timeout, o bloqueo de CORS en el navegador.
    return failure(503, "api_unreachable");
  }

  if (response.ok) {
    if (response.status === 204) return { ok: true, status: 204, data: undefined as T };
    try {
      return { ok: true, status: response.status, data: (await response.json()) as T };
    } catch {
      return failure(502, "bad_response");
    }
  }

  // Formato único de errores: { error: { code, message, details } }. Solo se
  // conserva el code: el texto que ve la persona lo decide messages.ts, nunca
  // el mensaje de la API (puede traer detalles de validación en inglés).
  let code = "";
  try {
    const parsed = (await response.json()) as { error?: { code?: unknown } };
    if (typeof parsed?.error?.code === "string") code = parsed.error.code;
  } catch {
    // Cuerpo no JSON: típico de un 502/503 del proxy mientras Cloud Run arranca.
  }
  if (!code) code = response.status >= 500 ? "bad_response" : "unknown_error";
  return failure(response.status, code);
}
