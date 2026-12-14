from __future__ import annotations
from pydantic import BaseModel, Field



class MarketClaim(BaseModel):
    config_revision: int = Field(ge=1)
