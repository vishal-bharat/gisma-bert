from pydantic import BaseModel, EmailStr
from datetime import date, datetime
from typing import Optional


class SignupRequest(BaseModel):
    email: EmailStr
    password: str
    name: str
    university: Optional[str] = None
    course: Optional[str] = None
    year: Optional[int] = None


class LoginRequest(BaseModel):
    email: EmailStr
    password: str


class AuthResponse(BaseModel):
    token: str
    name: str
    email: str


class UpdateProfileRequest(BaseModel):
    name: Optional[str] = None
    university: Optional[str] = None
    course: Optional[str] = None
    year: Optional[int] = None


class ProfileResponse(BaseModel):
    id: int
    email: str
    name: str
    university: Optional[str]
    course: Optional[str]
    year: Optional[int]
    skills: list[str]

    class Config:
        from_attributes = True


class SkillRequest(BaseModel):
    name: str


class SkillGapItem(BaseModel):
    skill: str
    unlocks_jobs: int


class JobResponse(BaseModel):
    id: str
    title: str
    company: str
    location: Optional[str]
    job_type: Optional[str]
    salary: Optional[str]
    posted_date: Optional[date]
    required_skills: list[str]
    match_percent: int
    missing_skills: list[str]
    semantic_boost: bool
    apply_url: Optional[str] = None
    source: Optional[str] = None

    class Config:
        from_attributes = True


class SkillGapResponse(BaseModel):
    top_missing: list[SkillGapItem]
    learning_path: list[str]
    approach: str = "semantic"


class CVExtractResponse(BaseModel):
    all_skills: list[str]
    regex_skills: list[str]
    semantic_skills: list[str]
    total_found: int
    cv_preview: str
    auto_added: list[str]


class TrendsSkillItem(BaseModel):
    name: str
    count: int


class TrendsRoleItem(BaseModel):
    role: str
    count: int


class TrendsResponse(BaseModel):
    total_jobs_fetched: int
    top_skills: list[TrendsSkillItem]
    top_roles: list[TrendsRoleItem]
    last_updated: str


class SaveApplicationRequest(BaseModel):
    external_job_id: str
    title: str
    company: str
    location: Optional[str] = None
    job_type: Optional[str] = None
    salary: Optional[str] = None
    apply_url: Optional[str] = None
    source: Optional[str] = "seed"


class UpdateApplicationStatusRequest(BaseModel):
    status: str
    notes: Optional[str] = None


class SavedApplicationResponse(BaseModel):
    id: int
    external_job_id: str
    title: str
    company: str
    location: Optional[str]
    job_type: Optional[str]
    salary: Optional[str]
    apply_url: Optional[str]
    source: Optional[str]
    status: str
    notes: Optional[str]
    saved_at: Optional[datetime]

    class Config:
        from_attributes = True
