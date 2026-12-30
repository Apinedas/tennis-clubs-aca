from uuid import UUID

from fastapi import APIRouter, Depends, Response

from ..auth import current_user
from ..errors import NotFound
from ..schemas import CourtCreate, CourtOut, CourtUpdate, ErrorResponse
from ..supabase import AuthUser, Supabase, get_supabase

ERRORS = {code: {"model": ErrorResponse} for code in (400, 401, 403, 404, 409, 503)}

router = APIRouter(
    prefix="/api/v1/clubs/{club_id}/courts",
    tags=["courts"],
    responses=ERRORS,
)


@router.get("", response_model=list[CourtOut])
async def list_courts(club_id: UUID, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)):
    return await sb.rest(
        "GET", "court", user.token, params={"select": "*", "club_id": f"eq.{club_id}", "order": "name"}
    )


@router.get("/{court_id}", response_model=CourtOut)
async def get_court(
    club_id: UUID, court_id: UUID, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)
):
    rows = await sb.rest(
        "GET",
        "court",
        user.token,
        params={"select": "*", "id": f"eq.{court_id}", "club_id": f"eq.{club_id}"},
    )
    if not rows:
        raise NotFound("La cancha no existe.")
    return rows[0]


@router.post("", response_model=CourtOut, status_code=201)
async def create_court(
    club_id: UUID, body: CourtCreate, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)
):
    rows = await sb.rest(
        "POST", "court", user.token, json={**body.model_dump(), "club_id": str(club_id)}, returning=True
    )
    return rows[0]


@router.patch("/{court_id}", response_model=CourtOut)
async def update_court(
    club_id: UUID,
    court_id: UUID,
    body: CourtUpdate,
    user: AuthUser = Depends(current_user),
    sb: Supabase = Depends(get_supabase),
):
    rows = await sb.rest(
        "PATCH",
        "court",
        user.token,
        params={"id": f"eq.{court_id}", "club_id": f"eq.{club_id}"},
        json=body.model_dump(exclude_unset=True),
        returning=True,
    )
    if not rows:
        await sb.explain_empty_write("court", str(court_id), str(club_id), user.token)
    return rows[0]


@router.delete("/{court_id}", status_code=204)
async def delete_court(
    club_id: UUID, court_id: UUID, user: AuthUser = Depends(current_user), sb: Supabase = Depends(get_supabase)
):
    rows = await sb.rest(
        "DELETE",
        "court",
        user.token,
        params={"id": f"eq.{court_id}", "club_id": f"eq.{club_id}"},
        returning=True,
    )
    if not rows:
        await sb.explain_empty_write("court", str(court_id), str(club_id), user.token)
    return Response(status_code=204)
