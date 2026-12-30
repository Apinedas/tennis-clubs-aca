"use client";

import { useRouter } from "next/navigation";
import { useState, useTransition } from "react";
import { apiBrowser } from "@/lib/api/browser";
import { errorMessage } from "@/lib/api/messages";

// Cancelar va con fetch desde el navegador directo a la API (cross-origin,
// con el token de la sesión): es lo que ejercita CORS. Al terminar se
// refresca la lista del servidor.
export function CancelReservationButton({
  bookingId,
  clubId,
}: {
  bookingId: string;
  clubId: string;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [refreshing, startRefresh] = useTransition();
  const [error, setError] = useState<string | null>(null);

  async function cancel() {
    if (!confirm("¿Cancelar esta reserva?")) return;
    setBusy(true);
    setError(null);

    const result = await apiBrowser<{ id: string; status: "cancelled" }>(
      `/api/v1/clubs/${clubId}/bookings/${encodeURIComponent(bookingId)}/cancel`,
      { method: "POST" },
    );
    setBusy(false);

    if (result.ok) {
      startRefresh(() => router.refresh());
      return;
    }
    if (result.status === 401) {
      router.push("/login");
      return;
    }

    setError(
      errorMessage(result, {
        fallback: "No pudimos cancelar la reserva.",
        // 403: la política del club no permite cancelar por cuenta propia.
        forbidden: "Este club no permite cancelar por tu cuenta. Contáctalo directamente.",
        notFound: "La reserva ya no existe.",
      }),
    );
    // Si ya no existe, la lista está desactualizada: se refresca igual.
    if (result.status === 404) startRefresh(() => router.refresh());
  }

  const pending = busy || refreshing;

  return (
    <div>
      <button
        type="button"
        disabled={pending}
        onClick={cancel}
        className="rounded-lg border border-border bg-surface-container-lowest px-3 py-1.5 text-label-sm text-blocked-fg hover:bg-blocked-bg disabled:opacity-60"
      >
        {pending ? "Cancelando…" : "Cancelar reserva"}
      </button>
      {error && <p className="mt-1 max-w-[200px] text-label-xs text-blocked-fg">{error}</p>}
    </div>
  );
}
