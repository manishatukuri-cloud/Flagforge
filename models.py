from typing import Optional
from pydantic import BaseModel


class CreateFlagRequest(BaseModel):
    key: str
    description: str = ""


class UpdateFlagRequest(BaseModel):
    rev: int
    enabled: Optional[bool] = None
    rollout_pct: Optional[int] = None
    note: str = ""


class ArchiveFlagRequest(BaseModel):
    note: str = ""


class OverrideRequest(BaseModel):
    value: bool
