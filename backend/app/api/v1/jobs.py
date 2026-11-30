from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from typing import List

from app.core.security import get_current_user
from app.db.database import get_db
from app.models.job import Job
from app.models.user import User
from app.schemas.job import JobCreate, JobUpdate, JobResponse

router = APIRouter(prefix="/jobs", tags=["JD管理"])


@router.get("", response_model=List[JobResponse])
async def list_jobs(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    jobs = db.query(Job).filter(
        Job.user_id == current_user.id,
        Job.is_deleted == 0,
    ).order_by(Job.created_at.desc()).all()
    return jobs


@router.post("", response_model=JobResponse)
async def create_job(
    job: JobCreate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    db_job = Job(
        user_id=current_user.id,
        company_name=job.company_name,
        job_name=job.job_name,
        content=job.content,
        remark=job.remark,
    )
    db.add(db_job)
    db.commit()
    db.refresh(db_job)
    return db_job


@router.get("/{job_id}", response_model=JobResponse)
async def get_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    job = db.query(Job).filter(
        Job.id == job_id,
        Job.user_id == current_user.id,
        Job.is_deleted == 0,
    ).first()
    if not job:
        raise HTTPException(status_code=404, detail="JD不存在")
    return job


@router.put("/{job_id}", response_model=JobResponse)
async def update_job(
    job_id: int,
    job_update: JobUpdate,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    job = db.query(Job).filter(
        Job.id == job_id,
        Job.user_id == current_user.id,
        Job.is_deleted == 0,
    ).first()
    if not job:
        raise HTTPException(status_code=404, detail="JD不存在")

    for key, value in job_update.model_dump(exclude_unset=True).items():
        setattr(job, key, value)

    db.commit()
    db.refresh(job)
    return job


@router.delete("/{job_id}")
async def delete_job(
    job_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    job = db.query(Job).filter(
        Job.id == job_id,
        Job.user_id == current_user.id,
        Job.is_deleted == 0,
    ).first()
    if not job:
        raise HTTPException(status_code=404, detail="JD不存在")

    job.is_deleted = 1
    db.commit()
    return {"message": "删除成功"}
