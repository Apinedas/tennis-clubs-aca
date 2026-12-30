import re
from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

Surface = Literal["clay", "hard", "grass", "carpet", "other"]
Category = Literal["member", "non_member"]
# Entrada: lo que hoy ofrece el formulario de tarifas. Salida: todo el enum
# booking_type, porque las migraciones de Cursos y Torneos le agregaron valores
# ('course', 'tournament') y una tarifa existente puede tenerlos.
Service = Literal["singles", "doubles", "lesson"]
BookingType = Literal["singles", "doubles", "lesson", "course", "tournament"]

TIME_RE = re.compile(r"^([01]\d|2[0-3]):([0-5]\d)$")


class ErrorDetail(BaseModel):
    code: str
    message: str
    details: Any = None


class ErrorResponse(BaseModel):
    error: ErrorDetail


class _Input(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    def _reject_nulls(self, nullable: set[str]) -> None:
        for name in self.model_fields_set:
            if name not in nullable and getattr(self, name) is None:
                raise ValueError(f"{name} no puede ser null")

    def _require_some_field(self) -> None:
        if not self.model_fields_set:
            raise ValueError("El cuerpo no puede estar vacío: envía al menos un campo")


# --------------------------------------------------------------------- canchas

CourtName = Annotated[str, StringConstraints(min_length=1, max_length=120)]


def _blank_to_none(v):
    if isinstance(v, str) and not v.strip():
        return None
    return v


class CourtCreate(_Input):
    name: CourtName
    surface: Surface
    covered: bool = False
    has_lighting: bool = False
    notes: Annotated[str, StringConstraints(max_length=1000)] | None = None
    active: bool = True

    _notes = field_validator("notes", mode="before")(_blank_to_none)


class CourtUpdate(_Input):
    name: CourtName | None = None
    surface: Surface | None = None
    covered: bool | None = None
    has_lighting: bool | None = None
    notes: Annotated[str, StringConstraints(max_length=1000)] | None = None
    active: bool | None = None

    _notes = field_validator("notes", mode="before")(_blank_to_none)

    @model_validator(mode="after")
    def _check(self):
        self._require_some_field()
        self._reject_nulls({"notes"})
        return self


class CourtOut(BaseModel):
    id: UUID
    club_id: UUID
    name: str
    surface: Surface
    active: bool
    covered: bool
    has_lighting: bool
    notes: str | None = None


# -------------------------------------------------------------------- tarifas

RateName = Annotated[str, StringConstraints(min_length=2, max_length=120)]
HHMM = Annotated[str, StringConstraints(pattern=TIME_RE.pattern)]
Price = Annotated[int, Field(strict=True, ge=0)]
Weekdays = list[Annotated[int, Field(strict=True, ge=1, le=7)]]


def check_rate_rules(*, court_id, surface, start_time: str, end_time: str) -> None:
    """Reglas que dependen de varios campos. Se aplican al resultado final
    (en PATCH, la fila actual mezclada con lo enviado), no solo a lo enviado."""
    if court_id is not None and surface is not None:
        raise ValueError("Una tarifa aplica a una cancha o a una superficie, no a ambas")
    if start_time >= end_time:
        raise ValueError("La hora de fin debe ser posterior a la de inicio")


def _normalize_weekdays(v):
    if isinstance(v, list) and v and all(isinstance(d, int) and not isinstance(d, bool) for d in v):
        return sorted(set(v))
    return v


class RateCreate(_Input):
    name: RateName
    court_id: UUID | None = None
    surface: Surface | None = None
    category: Category | None = None
    service: Service | None = None
    start_time: HHMM
    end_time: HHMM
    weekdays: Weekdays = Field(min_length=1)
    price_amount: Price
    active: bool = True

    _weekdays = field_validator("weekdays", mode="before")(_normalize_weekdays)

    @model_validator(mode="after")
    def _check(self):
        check_rate_rules(
            court_id=self.court_id,
            surface=self.surface,
            start_time=self.start_time,
            end_time=self.end_time,
        )
        return self


class RateUpdate(_Input):
    name: RateName | None = None
    court_id: UUID | None = None
    surface: Surface | None = None
    category: Category | None = None
    service: Service | None = None
    start_time: HHMM | None = None
    end_time: HHMM | None = None
    weekdays: Weekdays | None = Field(default=None, min_length=1)
    price_amount: Price | None = None
    active: bool | None = None

    _weekdays = field_validator("weekdays", mode="before")(_normalize_weekdays)

    @model_validator(mode="after")
    def _check(self):
        self._require_some_field()
        self._reject_nulls({"court_id", "surface", "category", "service"})
        return self


class RateOut(BaseModel):
    id: UUID
    club_id: UUID
    court_id: UUID | None = None
    name: str
    category: Category | None = None
    service: BookingType | None = None
    surface: Surface | None = None
    start_time: str
    end_time: str
    weekdays: list[int]
    price_amount: int
    active: bool


# ------------------------------------------------------------------- reservas


class Policy(BaseModel):
    cancellation_hours: int
    self_cancel_allowed: bool


class MyBooking(BaseModel):
    id: UUID
    kind: Literal["court", "lesson"]
    type: BookingType
    status: str
    starts_at: datetime
    ends_at: datetime
    court_name: str | None = None
    counterpart_name: str | None = None
    payment_status: str
    payment_rejection_note: str | None = None


class MyBookings(BaseModel):
    items: list[MyBooking]
    policy: Policy | None = None
    timezone: str


class CancelResult(BaseModel):
    id: UUID
    status: Literal["cancelled"]
