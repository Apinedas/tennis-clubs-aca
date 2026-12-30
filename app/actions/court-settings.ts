"use server";

import { revalidatePath } from "next/cache";
import { errorMessage } from "@/lib/api/messages";
import { apiServer } from "@/lib/api/server";
import type { Court } from "@/lib/api/types";
import { requireArea } from "@/lib/auth/dal";
import type { FormState } from "./auth";

// Los datos van por la API REST (api-service), no directo a Supabase.
const courtsPath = (clubId: string) => `/api/v1/clubs/${clubId}/courts`;
const courtPath = (clubId: string, courtId: string) =>
  `${courtsPath(clubId)}/${encodeURIComponent(courtId)}`;

const DUPLICATE_COURT = "Ya existe una cancha con ese nombre en este club.";

// Topes de la API (nombre 120, notas 1000), avisados antes de enviar.
function lengthError(fields: { name: string; notes: string }) {
  if (fields.name.length > 120) return "El nombre no puede pasar de 120 caracteres.";
  if (fields.notes.length > 1000) return "Las notas no pueden pasar de 1000 caracteres.";
  return null;
}

const SURFACES = new Set(["clay", "hard", "grass", "carpet", "other"]);

function text(formData: FormData, key: string) {
  const value = formData.get(key);
  return typeof value === "string" ? value.trim() : "";
}

function parseCourtFields(formData: FormData) {
  return {
    // Only the string inputs go back into FormState.fields (typed as
    // Record<string, string>, for repopulating text fields after an error);
    // the checkboxes keep their own defaultChecked from the court prop.
    fields: {
      name: text(formData, "name"),
      surface: text(formData, "surface"),
      notes: text(formData, "notes"),
    },
    covered: formData.get("covered") === "on",
    has_lighting: formData.get("has_lighting") === "on",
  };
}

export async function createCourt(
  _: FormState,
  formData: FormData,
): Promise<FormState> {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;
  const { fields, covered, has_lighting } = parseCourtFields(formData);

  if (fields.name.length < 1) {
    return { error: "Ingresa el nombre de la cancha.", fields };
  }
  if (!SURFACES.has(fields.surface)) {
    return { error: "Elige un tipo de superficie válido.", fields };
  }

  const tooLong = lengthError(fields);
  if (tooLong) return { error: tooLong, fields };

  const result = await apiServer<Court>(courtsPath(clubId), {
    method: "POST",
    body: {
      name: fields.name,
      surface: fields.surface,
      covered,
      has_lighting,
      notes: fields.notes || null,
    },
  });

  if (!result.ok) {
    return {
      error: errorMessage(result, {
        fallback: "No pudimos crear la cancha.",
        conflict: DUPLICATE_COURT,
      }),
      fields,
    };
  }

  revalidatePath("/admin/settings/courts");
  return { message: "Cancha creada." };
}

export async function updateCourt(
  _: FormState,
  formData: FormData,
): Promise<FormState> {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;
  const courtId = text(formData, "court_id");
  const { fields, covered, has_lighting } = parseCourtFields(formData);

  if (!courtId) return { error: "Cancha inválida." };
  if (fields.name.length < 1) {
    return { error: "Ingresa el nombre de la cancha.", fields };
  }
  if (!SURFACES.has(fields.surface)) {
    return { error: "Elige un tipo de superficie válido.", fields };
  }

  const tooLong = lengthError(fields);
  if (tooLong) return { error: tooLong, fields };

  const result = await apiServer<Court>(courtPath(clubId, courtId), {
    method: "PATCH",
    body: {
      name: fields.name,
      surface: fields.surface,
      covered,
      has_lighting,
      notes: fields.notes || null,
    },
  });

  if (!result.ok) {
    return {
      error: errorMessage(result, {
        fallback: "No pudimos guardar los cambios.",
        conflict: DUPLICATE_COURT,
      }),
      fields,
    };
  }

  revalidatePath("/admin/settings/courts");
  return { message: "Cambios guardados." };
}

export async function toggleCourtActive(
  _: FormState,
  formData: FormData,
): Promise<FormState> {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;
  const courtId = text(formData, "court_id");
  const active = text(formData, "active") === "true";

  if (!courtId) return { error: "Cancha inválida." };

  const result = await apiServer<Court>(courtPath(clubId, courtId), {
    method: "PATCH",
    body: { active },
  });

  if (!result.ok) {
    return {
      error: errorMessage(result, { fallback: "No pudimos cambiar el estado de la cancha." }),
    };
  }

  revalidatePath("/admin/settings/courts");
  return undefined;
}

export async function deleteCourt(
  _: FormState,
  formData: FormData,
): Promise<FormState> {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;
  const courtId = text(formData, "court_id");

  if (!courtId) return { error: "Cancha inválida." };

  const result = await apiServer<void>(courtPath(clubId, courtId), { method: "DELETE" });

  if (!result.ok) {
    return {
      error: errorMessage(result, {
        fallback: "No pudimos eliminar la cancha.",
        conflict:
          "No puedes eliminar esta cancha porque tiene reservas o tarifas asociadas. Desactívala en su lugar.",
      }),
    };
  }

  revalidatePath("/admin/settings/courts");
  return undefined;
}
