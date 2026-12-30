import type { Database } from "@/lib/database.types";

// La API devuelve las mismas columnas que la tabla, así que los componentes
// existentes siguen tipados con la fila de la base de datos.
export type Court = Database["public"]["Tables"]["court"]["Row"];
export type Rate = Database["public"]["Tables"]["rate"]["Row"];

export type MyBooking = {
  id: string;
  kind: "court" | "lesson";
  type: Database["public"]["Enums"]["booking_type"];
  status: Database["public"]["Enums"]["booking_status"];
  starts_at: string;
  ends_at: string;
  court_name: string | null;
  counterpart_name: string | null;
  payment_status: Database["public"]["Enums"]["payment_status"];
  payment_rejection_note: string | null;
};

export type MyBookings = {
  items: MyBooking[];
  policy: { cancellation_hours: number; self_cancel_allowed: boolean } | null;
  timezone: string;
};
