"""
Validation helper conventions.
Provides a base model for all structured output and API schemas.
"""
from pydantic import BaseModel, ConfigDict, ValidationError

class ContractBaseModel(BaseModel):
    """
    Base class for all versioned contracts in cortex_research.
    Forbids extra fields and enforces strict validation by default.
    """
    model_config = ConfigDict(
        extra="forbid",
        strict=True,
        populate_by_name=True,
    )
