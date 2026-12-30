import assert from "node:assert/strict";
import { describe, it } from "node:test";
import type { ApiFailure } from "./client.ts";
import { API_DOWN_MESSAGE, FORBIDDEN_MESSAGE, errorMessage, isUnavailable } from "./messages.ts";

const f = (status: number, code = "x"): ApiFailure => ({ ok: false, status, code });
const map = {
  fallback: "No pudimos crear la cancha.",
  conflict: "Ya existe una cancha con ese nombre en este club.",
};

describe("errorMessage", () => {
  it("409 usa el texto de conflicto de la operación", () => {
    assert.equal(errorMessage(f(409, "conflict"), map), map.conflict);
  });
  it("409 sin texto propio cae al fallback", () => {
    assert.equal(errorMessage(f(409), { fallback: "F" }), "F");
  });
  it("API caída (503, 502, 504 o inalcanzable) da el aviso claro", () => {
    for (const failure of [f(503, "service_unavailable"), f(502, "bad_response"), f(504), f(503, "api_unreachable"), f(503, "api_not_configured")]) {
      assert.equal(errorMessage(failure, map), API_DOWN_MESSAGE);
      assert.ok(isUnavailable(failure));
    }
  });
  it("403 usa el texto propio o el genérico", () => {
    assert.equal(errorMessage(f(403), { fallback: "F", forbidden: "No." }), "No.");
    assert.equal(errorMessage(f(403), { fallback: "F" }), FORBIDDEN_MESSAGE);
  });
  it("400, 404 y 500 usan su texto o el fallback", () => {
    assert.equal(errorMessage(f(400), { fallback: "F", badRequest: "B" }), "B");
    assert.equal(errorMessage(f(404), { fallback: "F", notFound: "N" }), "N");
    assert.equal(errorMessage(f(404), { fallback: "F" }), "F");
    assert.equal(errorMessage(f(500, "internal_error"), map), map.fallback);
  });
  it("un 500 genuino no se confunde con API caída", () => {
    assert.equal(isUnavailable(f(500, "internal_error")), false);
  });
});
