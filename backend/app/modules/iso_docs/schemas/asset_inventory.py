"""Asset inventory widget schemas."""

from __future__ import annotations

import datetime as dt
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

DeviceStatus = Literal["Active", "Stored", "Retired", "Sold", "Returned"]
MovementStatus = Literal["Assigned", "Transferred", "Stored", "Retired", "Sold", "Returned"]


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
    equipment_name: str = Field(min_length=1)
    description: str | None = None
    model: str | None = None
    serial_number: str = Field(min_length=1)
    asset_owner: str = Field(min_length=1)
    holder: str | None = None
    date: dt.date
    document: str | None = None
