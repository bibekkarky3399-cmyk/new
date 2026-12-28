from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field

class ProjectCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    description: str = Field(default="", max_length=5000)

class ProjectRead(BaseModel):
    id: int
    title: str
    description: str
    status: str
    created_at: datetime
    model_config = ConfigDict(from_attributes=True)
