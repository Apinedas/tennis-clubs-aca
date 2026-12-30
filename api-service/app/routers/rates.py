from uuid import UUID

from fastapi import APIRouter, Depends, Response

from ..auth import current_user
from ..errors import BadRequest, NotFound
from ..schemas import ErrorResponse, RateCreate, RateOut, RateUpdate, check_rate_rules
from ..supabase import AuthUser, Supabase, get_supabase

ERRORS = {code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 503)}

router = APIRouter(
    prefix="/api/v1/clubs/{club_id}/rates",
    tags=["rates"],
    responses=ERRORS,
)


async def _fetch_rate(sb: Supabase, token: str, club_id: UUID, rate_id: UUID) -> dict:
    rows = await sb.rest(
        "GET",
        "rate",
        token,
        params={"select": "*", "id": f"eq.{rate_id}", "club_id": f"eq.{club_id}"},
    )
    if not rows:
        raise NotFound("La tarifa no existe.")
    return rows[0]


@router.get("", response_model=list[RateOut])
async def list_rates(club_id: UUID, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)):
    return await sb.rest(
        "GET",
        "rate",
        user.token,
        params={"select": "*", "club_id": f"eq.{club_id}", "order": "name"},
    )


@router.get("/{rate_id}", response_model=RateOut)
async def get_rate(
    club_id: UUID, rate_id: UUID, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)
):
    return await _fetch_rate(sb, user.token, club_id, rate_id)


@router.post("", response_model=RateOut, status_code=201)
async def create_rate(
    club_id: UUID, body: RateCreate, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)
):
    payload = {**body.model_dump(mode="json"), "club_id": str(club_id)}
    rows = await sb.rest("POST", "rate", user.token, json=payload, returning=True)
    return rows[0]


@router.patch("/{rate_id}", response_model=RateOut)
async def update_rate(
    club_id: UUID,
    rate_id: UUID,
    body: RateUpdate,
    user: AuthUser = Depends(current_user),
    sb: Supabase = Depends(get_supabase),
):
    changes = body.model_dump(mode="json", exclude_unset=True)

    # Las reglas entre campos se validan sobre el resultado final, no solo
    # sobre lo enviado: p. ej. enviar `surface` a una tarifa que ya tiene
    # `court_id` debe fallar aunque el cuerpo, solo, parezca válido.
    current = await _fetch_rate(sb, user.token, club_id, rate_id)
    final = {**current, **changes}
    try:
        check_rate_rules(
            court_id=final.get("court_id"),
            surface=final.get("surface"),
            start_time=str(final["start_time"])[:5],
            end_time=str(final["end_time"])[:5],
        )
    except ValueError as exc:
        raise BadRequest(str(exc)) from exc

    rows = await sb.rest(
        "PATCH",
        "rate",
        user.token,
        params={"id": f"eq.{rate_id}", "club_id": f"eq.{club_id}"},
        json=changes,
        returning=True,
    )
    if not rows:
        await sb.explain_empty_write("rate", str(rate_id), str(club_id), user.token)
    return rows[0]


@router.delete("/{rate_id}", status_code=204)
async def delete_rate(
    club_id: UUID, rate_id: UUID, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)
):
    rows = await sb.rest(
        "DELETE",
        "rate",
        user.token,
        params={"id": f"eq.{rate_id}", "club_id": f"eq.{club_id}"},
        returning=True,
    )
    if not rows:
        await sb.explain_empty_write("rate", str(rate_id), str(club_id), user.token)
    return Response(status_code=204)
