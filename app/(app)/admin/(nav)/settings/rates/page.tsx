import { ApiNotice } from "@/components/api-notice";
import { apiServer } from "@/lib/api/server";
import type { Court, Rate } from "@/lib/api/types";
import { requireArea } from "@/lib/auth/dal";
import { createClient } from "@/lib/supabase/server";
import { RatesManager } from "./rates-manager";

export const metadata = { title: "Tarifas · Academia de Tenis" };

export default async function RatesPage() {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;
  const supabase = await createClient();

  // Tarifas y canchas vienen de la API. La moneda del club no la entrega la
  // API (fuera de su alcance), así que sigue leyéndose directo de Supabase.
  const [rates, courts, { data: club }] = await Promise.all([
    apiServer<Rate[]>(`/api/v1/clubs/${clubId}/rates`),
    apiServer<Court[]>(`/api/v1/clubs/${clubId}/courts`),
    supabase.from("club").select("currency").eq("id", clubId).maybeSingle(),
  ]);

  if (!rates.ok) return <ApiNotice failure={rates} fallback="No pudimos cargar las tarifas." />;
  if (!courts.ok) return <ApiNotice failure={courts} fallback="No pudimos cargar las tarifas." />;

  return (
    <RatesManager
      rates={rates.data}
      courts={courts.data}
      currency={club?.currency ?? "COP"}
    />
  );
}
