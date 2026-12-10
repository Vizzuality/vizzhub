"""Asset inventory movement document upload API."""

from uuid import uuid4

import pytest
import pytest_asyncio
from httpx import AsyncClient
from httpx._transports.asgi import ASGITransport
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.auth import get_current_user
from app.main import app
from app.modules.iso_docs.models.registry_attachment import RegistryAttachmentDB
from app.modules.iso_docs.models.registry_row import RegistryRowDB
from app.modules.iso_docs.services import asset_inventory_service
from tests.iso_docs.asset_inventory_fixtures import seed_asset_inventory
from tests.iso_docs.test_classification_access import REGULAR_TOKEN, _override_user

BASE = "/api/iso-docs/asset-inventory"
PDF = "application/pdf"


class FakeStorage:
    def __init__(self) -> None:
        self.uploaded: list[str] = []
        self.deleted: list[str] = []

    def upload(self, file_bytes: bytes, filename: str, content_type: str) -> str:
        key = f"iso-registries/{len(self.uploaded)}-{filename}"
        self.uploaded.append(key)
        return key

    def delete(self, s3_key: str) -> None:
        self.deleted.append(s3_key)


@pytest.fixture
def storage(monkeypatch: pytest.MonkeyPatch) -> FakeStorage:
    fake = FakeStorage()
    monkeypatch.setattr(asset_inventory_service, "upload_attachment", fake.upload)
    monkeypatch.setattr(asset_inventory_service, "delete_attachment", fake.delete)
    monkeypatch.setattr(
        asset_inventory_service, "get_attachment_url", lambda key: f"https://files.test/{key}"
    )
    return fake


@pytest_asyncio.fixture
async def seeded(db_session: AsyncSession) -> dict:
    return await seed_asset_inventory(db_session)


async def _upload(
    client: AsyncClient, movement_id: str, name: str = "receipt.pdf", content_type: str = PDF
):
    return await client.post(
        f"{BASE}/movements/{movement_id}/document",
        files={"file": (name, b"%PDF-1.4 test", content_type)},
    )


async def _history(client: AsyncClient, row_id) -> list[dict]:
    return (await client.get(f"{BASE}/devices/{row_id}/history")).json()


async def _device(client: AsyncClient, serial: str) -> dict:
    devices = (await client.get(f"{BASE}/devices")).json()
    return next(d for d in devices if d["serial_number"] == serial)


async def _transfer(client: AsyncClient, row_id, **body) -> dict:
    payload = {"destination": "person", "to_user": "Bea Test", "date": "2026-02-01", **body}
    resp = await client.post(f"{BASE}/devices/{row_id}/transfer", json=payload)
    assert resp.status_code == 200, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_upload_to_new_transfer_sets_movement_and_delivery_file(
    client: AsyncClient, seeded: dict, storage: FakeStorage
):
    row_id = seeded["rows"]["AAA111"].id
    device = await _transfer(client, row_id)

    resp = await _upload(client, device["movement_id"])

    assert resp.status_code == 200, resp.text
    movement = resp.json()
    assert movement["file"]["filename"] == "receipt.pdf"
    assert movement["file"]["url"] == f"https://files.test/{storage.uploaded[0]}"
    assert (await _history(client, row_id))[-1]["file"]["filename"] == "receipt.pdf"
    refreshed = await _device(client, "AAA111")
    assert refreshed["delivery_file"]["filename"] == "receipt.pdf"
    assert refreshed["return_file"] is None
    assert len(storage.uploaded) == 1


@pytest.mark.asyncio
async def test_upload_to_older_movement_leaves_device_untouched(
    client: AsyncClient, seeded: dict, storage: FakeStorage
):
    row_id = seeded["rows"]["AAA111"].id
    first = (await _history(client, row_id))[0]
    assert first["status"] == "Assigned"

    resp = await _upload(client, first["row_id"])

    assert resp.status_code == 200, resp.text
    assert (await _history(client, row_id))[0]["file"]["filename"] == "receipt.pdf"
    assert (await _device(client, "AAA111"))["delivery_file"] is None


@pytest.mark.asyncio
async def test_upload_to_retirement_sets_return_file(
    client: AsyncClient, seeded: dict, storage: FakeStorage
):
    row_id = seeded["rows"]["AAA111"].id
    device = await _transfer(client, row_id, destination="retired", to_user=None)

    await _upload(client, device["movement_id"], name="retired.pdf")

    refreshed = await _device(client, "AAA111")
    assert refreshed["return_file"]["filename"] == "retired.pdf"
    assert refreshed["delivery_file"] is None


@pytest.mark.asyncio
async def test_upload_to_storage_movement_is_not_mirrored(
    client: AsyncClient, seeded: dict, storage: FakeStorage
):
    row_id = seeded["rows"]["AAA111"].id
    device = await _transfer(client, row_id, destination="storage", to_user=None)

    resp = await _upload(client, device["movement_id"])

    assert resp.status_code == 200, resp.text
    refreshed = await _device(client, "AAA111")
    assert refreshed["delivery_file"] is None
    assert refreshed["return_file"] is None


@pytest.mark.asyncio
async def test_replacing_a_document_deletes_the_old_file(
    client: AsyncClient, db_session: AsyncSession, seeded: dict, storage: FakeStorage
):
    row_id = seeded["rows"]["AAA111"].id
    device = await _transfer(client, row_id)
    await _upload(client, device["movement_id"], name="wrong.pdf")

    resp = await _upload(client, device["movement_id"], name="right.pdf")

    assert resp.json()["file"]["filename"] == "right.pdf"
    assert (await _device(client, "AAA111"))["delivery_file"]["filename"] == "right.pdf"
    assert storage.deleted == [storage.uploaded[0]]
    count = await db_session.scalar(select(func.count()).select_from(RegistryAttachmentDB))
    assert count == 2  # the movement and the device share the one remaining file


@pytest.mark.asyncio
async def test_next_transfer_clears_device_file_but_keeps_movement_file(
    client: AsyncClient, seeded: dict, storage: FakeStorage
):
    row_id = seeded["rows"]["AAA111"].id
    device = await _transfer(client, row_id)
    await _upload(client, device["movement_id"])

    await _transfer(client, row_id, to_user="Ana Test", date="2026-03-01")

    assert (await _device(client, "AAA111"))["delivery_file"] is None
    history = await _history(client, row_id)
    assert history[-2]["file"]["filename"] == "receipt.pdf"
    assert storage.deleted == []


@pytest.mark.asyncio
async def test_upload_replaces_legacy_document_link(
    client: AsyncClient, db_session: AsyncSession, seeded: dict, storage: FakeStorage
):
    row_id = seeded["rows"]["AAA111"].id
    latest = (await _history(client, row_id))[-1]
    movement_row = await db_session.get(RegistryRowDB, latest["row_id"])
    movement_row.data = {**movement_row.data, "document": "https://drive.example.com/x"}
    device_row = await db_session.get(RegistryRowDB, row_id)
    device_row.data = {**device_row.data, "delivery_doc": "https://drive.example.com/x"}
    await db_session.commit()

    await _upload(client, latest["row_id"])

    movement = (await _history(client, row_id))[-1]
    assert movement["document"] is None
    assert movement["file"]["filename"] == "receipt.pdf"
    refreshed = await _device(client, "AAA111")
    assert refreshed["delivery_doc"] is None
    assert refreshed["delivery_file"]["filename"] == "receipt.pdf"


@pytest.mark.asyncio
async def test_upload_rejects_disallowed_type(
    client: AsyncClient, seeded: dict, storage: FakeStorage
):
    device = await _transfer(client, seeded["rows"]["AAA111"].id)
    resp = await _upload(client, device["movement_id"], name="x.html", content_type="text/html")
    assert resp.status_code == 400, resp.text
    assert storage.uploaded == []


@pytest.mark.asyncio
async def test_upload_unknown_movement_404(client: AsyncClient, seeded: dict, storage: FakeStorage):
    resp = await _upload(client, str(uuid4()))
    assert resp.status_code == 404, resp.text
    resp = await _upload(client, str(seeded["rows"]["AAA111"].id))
    assert resp.status_code == 404, resp.text
    assert storage.uploaded == []


@pytest.mark.asyncio
async def test_upload_forbidden_for_non_editor(seeded: dict, storage: FakeStorage):
    previous = app.dependency_overrides.get(get_current_user)
    app.dependency_overrides[get_current_user] = _override_user(REGULAR_TOKEN)
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            resp = await _upload(c, str(uuid4()))
    finally:
        if previous is None:
            app.dependency_overrides.pop(get_current_user, None)
        else:
            app.dependency_overrides[get_current_user] = previous
    assert resp.status_code == 403
    assert storage.uploaded == []
