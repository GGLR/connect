from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ComplaintCreate(BaseModel):
    category_id: int | None = None
    location: str = Field(min_length=1)
    description: str = Field(min_length=1)
    name: str = Field(min_length=1)
    phone: str = Field(min_length=1)
    consent: bool
    photo_url: str | None = None


class ComplaintRead(BaseModel):
    id: int
    reference_number: str
    category_id: int | None
    location: str
    description: str
    name: str
    phone: str
    consent: bool
    photo_url: str | None
    status: str
    due_date: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class ComplaintStatusCheck(BaseModel):
    reference_number: str
    phone: str


class ComplaintStatusRead(BaseModel):
    reference_number: str
    status: str
    public_updates: list[str]

    model_config = {"from_attributes": True}
