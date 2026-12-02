"""V3.1 后端入口

启动时校验必需的环境变量 —— 缺失即报错，不用占位符上生产
（V2.0 偏差 #17：OPENAI_API_KEY 硬编码在代码里）。
"""

import logging
import sys

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings, validate_runtime_settings
from app.api.v1 import analysis, auth, jobs, resumes, vocabulary
from app.db.database import engine
from app.db.database import Base
from app.models import analysis as _analysis_models  # noqa: F401  触发模型注册
from app.models import cache as _cache_models       # noqa: F401
from app.models import job as _job_models           # noqa: F401
from app.models import resume as _resume_models     # noqa: F401
from app.models import snapshot as _snapshot_models  # noqa: F401
from app.models import tag as _tag_models           # noqa: F401
from app.models import user as _user_models         # noqa: F401

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
    stream=sys.stdout,
)
logger = logging.getLogger("aijm_v31")

app = FastAPI(
    title="AIJobMate V3.1 —— JD 与简历匹配度评分",
    version="3.1.0",
    description=(
        "输入 JD 与简历，输出匹配度评分与四块报告。\n\n"
        "判定单位是**要求项**而非能力标签：逐项独立判定三态，"
        "按权重聚合成覆盖度与加权分，覆盖度不足时只出矩阵不出分。"
    ),
)

# CORS：按配置放行，不写死
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router, prefix="/api/v1")
app.include_router(jobs.router, prefix="/api/v1")
app.include_router(resumes.router, prefix="/api/v1")
app.include_router(analysis.router, prefix="/api/v1")
app.include_router(vocabulary.router, prefix="/api/v1")


@app.on_event("startup")
def on_startup() -> None:
    validate_runtime_settings()
    # 建表。V2.0 没有 Alembic，靠 create_all —— V3.1 沿用同样的做法，
    # 但 schema 变更是显式的（init_db.sql 与模型保持一致）。
    Base.metadata.create_all(bind=engine)
    # ⚠️ **create_all 只建缺失的表，不会给已存在的表加列** ✓ ✗
    # → 加列走**显式补丁表**（`app/data/schema_patch.py`）✓ ✓ → 幂等 ✓ ✓。
    from app.data.schema_patch import apply_patches
    applied = apply_patches(engine)
    if applied:
        logger.info("已补列：%s", ", ".join(applied))
    logger.info("V3.1 后端已启动，数据库就绪")


@app.get("/health")
def health() -> dict:
    """健康检查。不校验密钥 —— 供负载均衡探活用。"""
    return {"status": "ok", "version": "3.1.0"}
