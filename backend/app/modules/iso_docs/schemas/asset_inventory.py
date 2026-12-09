"""Asset inventory widget schemas."""

from __future__ import annotations

import datetime as dt
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DeviceStatus = Literal["Active", "Stored", "Retired", "Sold", "Returned"]
Destination = Literal["person", "storage", "retired", "sold", "returned"]
MovementStatus = Literal["Assigned", "Transferred", "Stored", "Retired", "Sold", "Returned"]


_SAFE_DOCUMENT_SCHEMES = frozenset({"http", "https"})


def _check_document(value: str | None) -> str | None:
    """Allow empty, plain references (no scheme) and http(s) links; reject other schemes.

    The document is rendered as a link, so ``javascript:``/``data:`` values must never be stored.
    """
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    scheme = urlsplit(value).scheme.lower()
    if scheme and scheme not in _SAFE_DOCUMENT_SCHEMES:
        raise ValueError("document must be an http(s) link or a plain reference")
    return value


class DeviceResponse(BaseModel):
    row_id: UUID
    equipment_name: str
    description: str | None = None
    model: str | None = None
    serial_number: str
    holder: str | None = None
    status: DeviceStatus
    entry_date: dt.date | None = None
    return_date: dt.date | None = None
    delivery_doc: str | None = None
    return_doc: str | None = None
    asset_owner: str | None = None


class MovementResponse(BaseModel):
    row_id: UUID
    date: dt.date
    from_user: str | None = None
    to_user: str | None = None
    status: MovementStatus
    document: str | None = None


class DeviceCreate(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True)

    equipment_name: str = Field(min_length=1)
    description: str | None = None
    model: str | None = None
    serial_number: str = Field(min_length=1)
    asset_owner: str = Field(min_length=1)
    holder: str | None = None
    date: dt.date
    document: str | None = None

    _document_safe = field_validator("document")(_check_document)


class TransferRequest(BaseModel):
    destination: Destination
    to_user: str | None = None
    date: dt.date
    document: str | None = None

    _document_safe = field_validator("document")(_check_document)

    @model_validator(mode="after")
    def _check_to_user(self) -> TransferRequest:
        if self.destination == "person" and not self.to_user:
            raise ValueError("to_user is required when destination is person")
        if self.destination != "person" and self.to_user is not None:
            raise ValueError("to_user is only allowed when destination is person")
        return self


class DeviceUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    equipment_name: str | None = Field(default=None, min_length=1)
    description: str | None = None
    model: str | None = None
    asset_owner: str | None = Field(default=None, min_length=1)
    serial_number: str | None = Field(default=None, min_length=1)

    @model_validator(mode="after")
    def _check_required_not_null(self) -> DeviceUpdate:
        for key in ("equipment_name", "asset_owner", "serial_number"):
            if key in self.model_fields_set and getattr(self, key) is None:
                raise ValueError(f"{key} cannot be null")
        return self
