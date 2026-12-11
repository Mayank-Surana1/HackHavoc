import uuid
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field, field_validator
from .models import PaperStatus, Vote


class LoginIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)
    totp_code: str | None = Field(default=None, pattern=r"^\d{6}$")


class CentreRegistration(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=160)
    password: str = Field(min_length=12, max_length=128)
    centre_name: str = Field(min_length=2, max_length=180)
    registration_id: str = Field(min_length=3, max_length=100)


class UserCreate(BaseModel):
    email: EmailStr
    full_name: str
    password: str = Field(min_length=12, max_length=128)
    role: str


class QuestionIn(BaseModel):
    topic: str = Field(min_length=1, max_length=100)
    difficulty: int = Field(ge=1, le=5)
    body: str = Field(min_length=10, max_length=10000)
    options: list[str] = Field(min_length=4, max_length=4)

    @field_validator("options")
    @classmethod
    def validate_options(cls, options: list[str]) -> list[str]:
        cleaned = [option.strip() for option in options]
        if any(not option or len(option) > 500 for option in cleaned):
            raise ValueError("Each of the four answer options must contain 1 to 500 characters")
        if len({option.casefold() for option in cleaned}) != len(cleaned):
            raise ValueError("Answer options must be unique")
        return cleaned


class PaperGenerate(BaseModel):
    # Omit centre_id to distribute this paper to every approved centre.
    centre_id: uuid.UUID | None = None
    release_at: datetime
    exam_start_at: datetime


class VoteIn(BaseModel):
    vote: Vote
    note: str | None = Field(default=None, max_length=1000)


class PaperOut(BaseModel):
    id: uuid.UUID
    batch_id: uuid.UUID | None = None
    candidate_number: int | None = None
    centre_id: uuid.UUID
    version: int
    status: PaperStatus
    release_at: datetime
    exam_start_at: datetime | None
    approvals: int
    rejections: int
    recipient_count: int = 1
