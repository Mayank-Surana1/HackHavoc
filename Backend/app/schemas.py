import uuid
from datetime import datetime
from pydantic import BaseModel, EmailStr, Field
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


class PaperGenerate(BaseModel):
    release_at: datetime
    

class PaperDistribute(BaseModel):
    centre_ids: list[uuid.UUID] = Field(min_length=1)


class PaperDistributionOut(BaseModel):
    id: uuid.UUID
    paper_id: uuid.UUID
    centre_id: uuid.UUID
    tracking_code: str
    pdf_sha256: str | None = None
    created_at: datetime


class PaperAccessIn(BaseModel):
    lock_key: str = Field(min_length=16, max_length=128)


class VoteIn(BaseModel):
    vote: Vote
    note: str | None = Field(default=None, max_length=1000)


class PaperOut(BaseModel):
    id: uuid.UUID
    version: int
    status: PaperStatus
    release_at: datetime
    approvals: int
    rejections: int