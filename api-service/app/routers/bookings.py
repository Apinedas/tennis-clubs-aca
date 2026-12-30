import asyncio
from uuid import UUID

from fastapi import APIRouter, Depends

from ..auth import current_user
from ..errors import Forbidden, NotFound
from ..schemas import CancelResult, ErrorResponse, MyBookings
from ..supabase import AuthUser, Supabase, get_supabase

ERRORS = {code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 503)}

router = APIRouter(
    prefix="/api/v1/clubs/{club_id}/bookings",
    tags=["bookings"],
    responses=ERRORS,
)

DEFAULT_TIMEZONE = "America/Bogota"  # mismo respaldo que /student/reservations


@router.get("/me", response_model=MyBookings)
async def my_bookings(club_id: UUID, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)):
    """Reservas de cancha y clases del usuario, igual que /student/reservations."""
    cid = str(club_id)
    lessons, courts, policy, club = await asyncio.gather(
        sb.rpc("list_my_lessons", user.token, {"p_club": cid}),
        sb.rest(
            "GET",
            "booking",
            user.token,
            params={
                "select": "id,status,starts_at,ends_at,type,payment_status,payment_rejection_note,court:court(name)",
                "club_id": f"eq.{cid}",
                "person_id": f"eq.{user.id}",
                "type": "in.(singles,doubles)",
            },
        ),
        sb.rest(
            "GET",
            "booking_policy",
            user.token,
            params={"select": "cancellation_hours,self_cancel_allowed", "club_id": f"eq.{cid}"},
        ),
        sb.rest("GET", "club", user.token, params={"select": "timezone", "id": f"eq.{cid}"}),
    )
    if not club:
        raise NotFound("El club no existe.")

    items = [
        {
            "id": b["id"],
            "kind": "lesson",
            "type": "lesson",
            "status": b["status"],
            "starts_at": b["starts_at"],
            "ends_at": b["ends_at"],
            "court_name": b.get("court_name"),
            "counterpart_name": b.get("counterpart_name"),
            "payment_status": b["payment_status"],
            "payment_rejection_note": b.get("payment_rejection_note"),
        }
        for b in (lessons or [])
        if b.get("viewer_role") == "student"
    ] + [
        {
            "id": b["id"],
            "kind": "court",
            "type": b["type"],
            "status": b["status"],
            "starts_at": b["starts_at"],
            "ends_at": b["ends_at"],
            "court_name": (b.get("court") or {}).get("name"),
            "counterpart_name": None,
            "payment_status": b["payment_status"],
            "payment_rejection_note": b.get("payment_rejection_note"),
        }
        for b in (courts or [])
    ]
    items.sort(key=lambda i: i["starts_at"])

    return {
        "items": items,
        "policy": policy[0] if policy else None,
        "timezone": club[0].get("timezone") or DEFAULT_TIMEZONE,
    }


@router.post("/{booking_id}/cancel", response_model=CancelResult)
async def cancel_booking(
    club_id: UUID, booking_id: UUID, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)
):
    cid = str(club_id)

    # 1) La reserva debe ser visible para el usuario Y pertenecer al club de la
    #    URL. La RPC `cancel_booking` no mira el club, así que sin esto se
    #    podría cancelar una reserva de otro club usando esta ruta.
    found = await sb.rest(
        "GET",
        "booking",
        user.token,
        params={"select": "id", "id": f"eq.{booking_id}", "club_id": f"eq.{cid}", "limit": "1"},
    )
    if not found:
        raise NotFound("La reserva no existe.")

    # 2) Política del club, igual que cancelMyReservation.
    policy = await sb.rest(
        "GET", "booking_policy", user.token, params={"select": "self_cancel_allowed", "club_id": f"eq.{cid}"}
    )
    if policy and not policy[0]["self_cancel_allowed"]:
        raise Forbidden("Este club no permite cancelar por tu cuenta. Contáctalo directamente.")

    await sb.rpc("cancel_booking", user.token, {"p_id": str(booking_id)})
    return {"id": booking_id, "status": "cancelled"}
