from datetime import datetime

from pydantic import BaseModel, EmailStr, Field


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class ComplaintCreate(BaseModel):
    turnstile_token: str = Field("", max_length=2048)
    category_id: int = Field(gt=0, le=2147483647)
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
    turnstile_token: str = Field("", max_length=2048)
    reference_number: str = Field(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9 -]+$")
    phone: str = Field(min_length=8, max_length=32, pattern=r"^[+0-9 ()-]+$")


class ComplaintStatusRead(BaseModel):
    reference_number: str
    status: str
    public_updates: list[str]

    model_config = {"from_attributes": True}
