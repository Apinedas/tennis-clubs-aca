"use server";

import { revalidatePath } from "next/cache";
import { errorMessage } from "@/lib/api/messages";
import { apiServer } from "@/lib/api/server";
import type { Rate } from "@/lib/api/types";
import { requireArea } from "@/lib/auth/dal";
import type { FormState } from "./auth";

// Los datos van por la API REST (api-service), no directo a Supabase.
const ratesPath = (clubId: string) => `/api/v1/clubs/${clubId}/rates`;
const ratePath = (clubId: string, rateId: string) =>
  `${ratesPath(clubId)}/${encodeURIComponent(rateId)}`;

const CATEGORIES = new Set(["", "member", "non_member"]);
// Los mismos valores que ofrece el selector de la pantalla (SERVICE_OPTIONS):
// una tarifa con service 'course' o 'tournament' debe poder editarse sin perderlo.
const SERVICES = new Set(["", "singles", "doubles", "lesson", "course", "tournament"]);
const SURFACES = new Set(["clay", "hard", "grass", "carpet", "other"]);
const TIME_RE = /^([01]\d|2[0-3]):([0-5]\d)$/;

function text(formData: FormData, key: string) {
  const value = formData.get(key);
  return typeof value === "string" ? value.trim() : "";
}

function parseRateFields(formData: FormData) {
  const assignment = text(formData, "assignment") || "all"; // all | court | surface
  const weekdays = formData
    .getAll("weekdays")
    .map((d) => Number(d))
    .filter((d) => Number.isInteger(d) && d >= 1 && d <= 7);

  return {
    fields: {
      name: text(formData, "name"),
      assignment,
      court_id: text(formData, "court_id"),
      surface: text(formData, "surface"),
      category: text(formData, "category"),
      service: text(formData, "service"),
      start_time: text(formData, "start_time"),
      end_time: text(formData, "end_time"),
      price_amount: text(formData, "price_amount"),
      weekdays: weekdays.join(","),
    },
    weekdays,
  };
}

function validateAndBuildRow(
  fields: ReturnType<typeof parseRateFields>["fields"],
  weekdays: number[],
) {
  if (fields.name.length < 2) return { error: "Ingresa un nombre para la tarifa." };
  if (fields.name.length > 120) return { error: "El nombre no puede pasar de 120 caracteres." };
  if (fields.assignment === "court" && !fields.court_id) {
    return { error: "Elige una cancha." };
  }
  if (fields.assignment === "surface" && !SURFACES.has(fields.surface)) {
    return { error: "Elige un tipo de superficie." };
  }
  if (!CATEGORIES.has(fields.category)) return { error: "Categoría inválida." };
  if (!SERVICES.has(fields.service)) return { error: "Servicio inválido." };
  if (!TIME_RE.test(fields.start_time) || !TIME_RE.test(fields.end_time)) {
    return { error: "Ingresa horas válidas (HH:MM)." };
  }
  if (fields.start_time >= fields.end_time) {
    return { error: "La hora de fin debe ser posterior a la de inicio." };
  }
  if (weekdays.length < 1) {
    return { error: "Elige al menos un día de la semana." };
  }
  const price = Number(fields.price_amount);
  if (!Number.isInteger(price) || price < 0) {
    return { error: "El precio debe ser un número entero mayor o igual a cero." };
  }

  return {
    // El club va en la URL, no en el cuerpo. Se envía siempre el registro
    // completo (con court_id/surface en null cuando no aplican) para que
    // cambiar el tipo de asignación limpie el campo anterior.
    row: {
      name: fields.name,
      court_id: fields.assignment === "court" ? fields.court_id : null,
      surface: fields.assignment === "surface" ? fields.surface : null,
      category: fields.category || null,
      service: fields.service || null,
      start_time: fields.start_time,
      end_time: fields.end_time,
      weekdays,
      price_amount: price,
    },
  };
}

export async function createRate(
  _: FormState,
  formData: FormData,
): Promise<FormState> {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;
  const { fields, weekdays } = parseRateFields(formData);

  const result = validateAndBuildRow(fields, weekdays);
  if ("error" in result) return { error: result.error, fields };

  const created = await apiServer<Rate>(ratesPath(clubId), { method: "POST", body: result.row });
  if (!created.ok) {
    return { error: errorMessage(created, { fallback: "No pudimos crear la tarifa." }), fields };
  }

  revalidatePath("/admin/settings/rates");
  return { message: "Tarifa creada." };
}

export async function updateRate(
  _: FormState,
  formData: FormData,
): Promise<FormState> {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;
  const rateId = text(formData, "rate_id");
  const { fields, weekdays } = parseRateFields(formData);

  if (!rateId) return { error: "Tarifa inválida." };

  const result = validateAndBuildRow(fields, weekdays);
  if ("error" in result) return { error: result.error, fields };

  const updated = await apiServer<Rate>(ratePath(clubId, rateId), {
    method: "PATCH",
    body: result.row,
  });
  if (!updated.ok) {
    return {
      error: errorMessage(updated, { fallback: "No pudimos guardar los cambios." }),
      fields,
    };
  }

  revalidatePath("/admin/settings/rates");
  return { message: "Cambios guardados." };
}

export async function toggleRateActive(
  _: FormState,
  formData: FormData,
): Promise<FormState> {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;
  const rateId = text(formData, "rate_id");
  const active = text(formData, "active") === "true";

  if (!rateId) return { error: "Tarifa inválida." };

  // PATCH parcial: solo `active`, así el resto (incluido service) no se toca.
  const result = await apiServer<Rate>(ratePath(clubId, rateId), {
    method: "PATCH",
    body: { active },
  });
  if (!result.ok) {
    return {
      error: errorMessage(result, { fallback: "No pudimos cambiar el estado de la tarifa." }),
    };
  }

  revalidatePath("/admin/settings/rates");
  return undefined;
}

export async function deleteRate(
  _: FormState,
  formData: FormData,
): Promise<FormState> {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;
  const rateId = text(formData, "rate_id");

  if (!rateId) return { error: "Tarifa inválida." };

  const result = await apiServer<void>(ratePath(clubId, rateId), { method: "DELETE" });
  if (!result.ok) {
    return { error: errorMessage(result, { fallback: "No pudimos eliminar la tarifa." }) };
  }

  revalidatePath("/admin/settings/rates");
  return undefined;
}
