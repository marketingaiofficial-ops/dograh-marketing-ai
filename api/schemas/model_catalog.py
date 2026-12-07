from typing import Literal

from pydantic import BaseModel


class ModelInfo(BaseModel):
    model_id: str
    name: str | None = None


class ModelsResponse(BaseModel):
    provider: str
    role: str
    models: list[ModelInfo]
    # "live" when the provider's list-models API answered with the connection's
    # key, "static" when Dograh's built-in list was used instead.
    source: Literal["live", "static"]
