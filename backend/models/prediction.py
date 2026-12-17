# models/prediction.py
from sqlalchemy import Column, Integer, String, Float, DateTime, ForeignKey, JSON, Text
from sqlalchemy.orm import relationship
from datetime import datetime, timezone
from db.database import Base


def _utcnow():
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Prediction(Base):
    __tablename__ = "predictions"

    id         = Column(Integer, primary_key=True, index=True)
    user_id    = Column(Integer, ForeignKey("users.id"))
    batch_id   = Column(String(64), nullable=True, index=True)
    input_data = Column(JSON)
    prediction = Column(String(50))
    confidence = Column(Float)
    created_at = Column(DateTime, default=_utcnow)

    top_features          = Column(JSON)
    llm_explanation       = Column(Text, nullable=True)
    suggested_antibiotics = Column(JSON)
    antibiotic_predictions = Column(JSON, nullable=True)
    antibiotic_confidences = Column(JSON, nullable=True)
    sources                = Column(JSON, nullable=True)

    user = relationship("User")
