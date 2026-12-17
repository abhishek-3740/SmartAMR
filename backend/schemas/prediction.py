from datetime import datetime
from typing import Annotated, Dict, List, Optional

from pydantic import BaseModel, Field, StrictInt, field_validator

from core.species import normalize_species, normalize_species_list

BinaryFlag = Annotated[StrictInt, Field(ge=0, le=1)]


class PredictionRequest(BaseModel):
    diabetes: BinaryFlag
    hypertension: BinaryFlag
    hospital_before: BinaryFlag
    age: StrictInt = Field(..., ge=0, le=120)
    gender: BinaryFlag
    month: StrictInt = Field(..., ge=1, le=12)
    infection_freq: StrictInt = Field(..., ge=0, le=50)
    souches: str

    @field_validator("souches")
    @classmethod
    def validate_souches(cls, value: str) -> str:
        return normalize_species(value)


class BatchPredictionRequest(BaseModel):
    """
    Request for batch predictions. All patient data is shared,
    but predictions are run for a list of bacteria.
    """
    diabetes: BinaryFlag
    hypertension: BinaryFlag
    hospital_before: BinaryFlag
    infection_freq: StrictInt = Field(..., ge=0, le=50)
    age: StrictInt = Field(..., ge=0, le=120)
    gender: BinaryFlag
    month: StrictInt = Field(..., ge=1, le=12)
    souches_list: List[str] = Field(..., min_length=1, max_length=20)

    @field_validator("souches_list")
    @classmethod
    def validate_souches_list(cls, values: List[str]) -> List[str]:
        return normalize_species_list(values)


class PredictionResponse(BaseModel):
    prediction: str
    confidence: float
    explanation: str
    top_features: Dict[str, float]
    suggestions: List[str]
    antibiotic_predictions: Dict[str, str] = Field(default_factory=dict)
    antibiotic_confidences: Dict[str, float] = Field(default_factory=dict)
    sources: List[str] = Field(default_factory=list)


class BatchPredictionResponse(BaseModel):
    """
    Returns a dictionary mapping each bacterium to its full prediction result.
    """
    results: dict[str, PredictionResponse]
    batch_id: Optional[str] = None


class SavedPredictionItem(BaseModel):
    id: int
    batch_id: Optional[str] = None
    created_at: datetime
    input_data: dict
    prediction: str
    confidence: float
    explanation: str
    top_features: Dict[str, float] = Field(default_factory=dict)
    suggestions: List[str] = Field(default_factory=list)
    antibiotic_predictions: Dict[str, str] = Field(default_factory=dict)
    antibiotic_confidences: Dict[str, float] = Field(default_factory=dict)
    sources: List[str] = Field(default_factory=list)


class LatestPredictionResponse(BaseModel):
    batch_id: Optional[str] = None
    profile: Optional[dict] = None
    created_at: datetime
    results: Dict[str, PredictionResponse]
