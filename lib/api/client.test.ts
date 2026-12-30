import assert from "node:assert/strict";
import { describe, it } from "node:test";
import { API_TIMEOUT_MS, callApi } from "./client.ts";

const BASE = "https://api.example.run.app";

function respond(status: number, body?: unknown, raw?: string) {
  return (async () =>
    new Response(raw ?? (body === undefined ? null : JSON.stringify(body)), {
      status,
      headers: raw === undefined ? { "content-type": "application/json" } : {},
    })) as unknown as typeof fetch;
}

describe("callApi", () => {
  it("el timeout por defecto tolera un arranque en frío de Cloud Run (>= 15 s)", () => {
    assert.ok(API_TIMEOUT_MS >= 15_000);
  });

  it("una respuesta lenta (arranque en frío) dentro del timeout sí se acepta", async () => {
    const slow = (async () => {
      await new Promise((r) => setTimeout(r, 150));
      return new Response(JSON.stringify({ status: "ok" }), { status: 200 });
    }) as unknown as typeof fetch;
    const r = await callApi({ baseUrl: BASE, token: "t", path: "/health", fetchImpl: slow });
    assert.equal(r.ok, true);
  });

  it("envía el token Bearer, el método y el cuerpo JSON", async () => {
    let seen: { url: string; init: RequestInit } | undefined;
    const fetchImpl = (async (url: string, init: RequestInit) => {
      seen = { url, init };
      return new Response(JSON.stringify([{ id: "1" }]), { status: 200 });
    }) as unknown as typeof fetch;

    const r = await callApi<{ id: string }[]>({
      baseUrl: `${BASE}/`,
      token: "tok",
      path: "/api/v1/clubs/c/courts",
      method: "POST",
      body: { name: "A" },
      fetchImpl,
      init: { cache: "no-store" },
    });

    assert.deepEqual(r, { ok: true, status: 200, data: [{ id: "1" }] });
    assert.equal(seen?.url, `${BASE}/api/v1/clubs/c/courts`); // sin doble barra
    assert.equal(seen?.init.method, "POST");
    assert.equal(seen?.init.cache, "no-store");
    const headers = seen?.init.headers as Record<string, string>;
    assert.equal(headers.Authorization, "Bearer tok");
    assert.equal(headers["Content-Type"], "application/json");
    assert.equal(seen?.init.body, '{"name":"A"}');
  });

  it("204 devuelve ok sin cuerpo", async () => {
    const r = await callApi<void>({ baseUrl: BASE, token: "t", path: "/x", method: "DELETE", fetchImpl: respond(204) });
    assert.deepEqual(r, { ok: true, status: 204, data: undefined });
  });

  it("conserva solo el código del error de la API, nunca su mensaje", async () => {
    const body = { error: { code: "validation_error", message: "Value error, name too short", details: [{ field: "name" }] } };
    const r = await callApi({ baseUrl: BASE, token: "t", path: "/x", fetchImpl: respond(400, body) });
    assert.deepEqual(r, { ok: false, status: 400, code: "validation_error" });
    assert.ok(!JSON.stringify(r).includes("Value error"));
  });

  it("sin token no llama a la API: 401", async () => {
    let called = false;
    const fetchImpl = (async () => {
      called = true;
      return new Response("{}");
    }) as unknown as typeof fetch;
    const r = await callApi({ baseUrl: BASE, token: undefined, path: "/x", fetchImpl });
    assert.deepEqual(r, { ok: false, status: 401, code: "unauthorized" });
    assert.equal(called, false);
  });

  it("sin URL configurada: api_not_configured (503)", async () => {
    const r = await callApi({ baseUrl: undefined, token: "t", path: "/x" });
    assert.deepEqual(r, { ok: false, status: 503, code: "api_not_configured" });
  });

  it("API caída o CORS bloqueado (fetch lanza): api_unreachable (503)", async () => {
    const fetchImpl = (async () => {
      throw new TypeError("fetch failed");
    }) as unknown as typeof fetch;
    const r = await callApi({ baseUrl: BASE, token: "t", path: "/x", fetchImpl });
    assert.deepEqual(r, { ok: false, status: 503, code: "api_unreachable" });
  });

  it("timeout: api_unreachable", async () => {
    const fetchImpl = ((_: string, init: RequestInit) =>
      new Promise((_resolve, reject) => {
        init.signal?.addEventListener("abort", () => reject(new DOMException("timeout", "TimeoutError")));
      })) as unknown as typeof fetch;
    const r = await callApi({ baseUrl: BASE, token: "t", path: "/x", fetchImpl, timeoutMs: 20 });
    assert.deepEqual(r, { ok: false, status: 503, code: "api_unreachable" });
  });

  it("502 con cuerpo HTML del proxy (Cloud Run arrancando): bad_response", async () => {
    const r = await callApi({ baseUrl: BASE, token: "t", path: "/x", fetchImpl: respond(502, undefined, "<html>Bad Gateway</html>") });
    assert.deepEqual(r, { ok: false, status: 502, code: "bad_response" });
  });

  it("200 con cuerpo que no es JSON: bad_response", async () => {
    const r = await callApi({ baseUrl: BASE, token: "t", path: "/x", fetchImpl: respond(200, undefined, "no json") });
    assert.deepEqual(r, { ok: false, status: 502, code: "bad_response" });
  });
});
