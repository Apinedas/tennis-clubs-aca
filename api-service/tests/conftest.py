import os

# Antes de importar la app: la configuración se lee al crearla.
os.environ["SUPABASE_URL"] = "https://fake-ref.supabase.co"
os.environ["SUPABASE_PUBLISHABLE_KEY"] = "sb_publishable_test"
os.environ["CORS_ORIGINS"] = "http://localhost:3000,https://tennis-clubs-aca.vercel.app"

import httpx
import pytest
from fastapi.testclient import TestClient

from app.main import app
from app.supabase import Supabase, get_supabase

from .fake_supabase import ADMIN_TOKEN, STUDENT_TOKEN, FakeSupabase


@pytest.fixture
def fake():
    return FakeSupabase()


@pytest.fixture
def client(fake):
    http = httpx.AsyncClient(transport=fake.transport())
    app.dependency_overrides[get_supabase] = lambda: Supabase(
        http, "https://fake-ref.supabase.co", "sb_publishable_test"
    )
    # raise_server_exceptions=False: el 500 debe salir por nuestro handler.
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
def admin():
    return {"Authorization": f"Bearer {ADMIN_TOKEN}"}


@pytest.fixture
def student():
    return {"Authorization": f"Bearer {STUDENT_TOKEN}"}
