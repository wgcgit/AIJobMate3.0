from pydantic import BaseModel
from typing import Optional
from datetime import datetime


class JobBase(BaseModel):
    company_name: Optional[str] = None
    job_name: Optional[str] = None
    content: Optional[str] = None
    remark: Optional[str] = None


class JobCreate(JobBase):
    pass


class JobUpdate(JobBase):
    pass


class JobResponse(JobBase):
    id: int
    user_id: int
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True
