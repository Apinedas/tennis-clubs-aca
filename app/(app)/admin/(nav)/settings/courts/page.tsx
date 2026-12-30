import { ApiNotice } from "@/components/api-notice";
import { apiServer } from "@/lib/api/server";
import type { Court } from "@/lib/api/types";
import { requireArea } from "@/lib/auth/dal";
import { CourtsManager } from "./courts-manager";

export const metadata = { title: "Canchas · Academia de Tenis" };

export default async function CourtsPage() {
  const { context } = await requireArea("admin");
  const clubId = context.clubId as string;

  const courts = await apiServer<Court[]>(`/api/v1/clubs/${clubId}/courts`);

  if (!courts.ok) {
    return <ApiNotice failure={courts} fallback="No pudimos cargar las canchas." />;
  }

  return <CourtsManager courts={courts.data} />;
}
