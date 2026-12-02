from pydantic_settings import BaseSettings
from functools import lru_cache
import os


class Settings(BaseSettings):
    # Database
    DATABASE_URL: str = "mysql+pymysql://root:@127.0.0.1:3306/AIJM_V31"

    # JWT
    # 无默认值：缺失即启动报错，不允许用占位符上生产
    JWT_SECRET_KEY: str = ""
    JWT_ALGORITHM: str = "HS256"
    ACCESS_TOKEN_EXPIRE_MINUTES: int = 60 * 24  # 24 hours

    # LLM（OpenAI 兼容接口）
    OPENAI_API_KEY: str = ""
    OPENAI_BASE_URL: str = "https://api.minimaxi.com/v1"
    LLM_MODEL: str = "Minimax-M2.7"
    EMBEDDING_MODEL: str = "text-embedding-3-small"

    # 检索
    SIMILARITY_THRESHOLD: float = 0.85
    RETRIEVAL_TOP_K: int = 8
    RETRIEVAL_FAMILY_LIMIT: int = 3

    # 成本与延迟（PRD §性能与成本）
    LLM_CALL_BUDGET: int = 60
    LLM_CALL_WARN: int = 45
    LLM_CALL_NO_CACHE: int = 40
    ANALYSIS_TIMEOUT: int = 90

    # 逐项判定是否走模型（PRD §三态判定：判定按项独立执行，不合并成一次调用）
    #
    # 关掉就退回纯计算 —— 那是降级路径，不是默认路径。
    PER_ITEM_MODEL_JUDGING: bool = True

    # 稳定性采样（PRD §稳定性第 1 条）
    #
    # ⚠️ **2026-12-02 起生产路径默认关掉** ✓ ✓ ——
    # 口径 ③ 之后判定层按**候选集**落档 ⇒ 同一份证据集 ⇒ 状态与分数**逐位可复现** ✓ ✓
    # ⇒ 每次跑都采样必然采到同一个值 ⇒ **那 18 次额外调用买不到任何东西** ✓ ✗
    # （实测：40 → 58 次/次，占 PRD 预算 60 的 97%）✓ ✓
    # ⇒ 主理人拍板：**生产不采样；三次采样挪到回归台子**当**回归哨兵** ✓ ✓
    # （`backend/exp/stability_rig.py --with-stability` /
    #   `backend/exp/gate2_proportion.py --with-stability`）✓ ✓
    # ⇒ ⚠️ **采样能力没删** ✓ ✓ —— 判定层一旦被改回吃模型，哨兵会立刻报出来 ✓ ✓。
    STABILITY_SAMPLING_ENABLED: bool = False

    # 重跑窗口（PRD §稳定性第 4 条）
    RERUN_WINDOW_HOURS: int = 24

    # 聚合护栏（PRD §聚合与护栏）
    COVERAGE_FLOOR: float = 0.60
    MUST_WEIGHT_FLOOR: float = 0.40

    # 词表检索：岗位族优先信号数
    REQUIRED_SIGNALS_HIT: int = 2

    # CORS，逗号分隔；生产按前端域名收紧
    CORS_ORIGINS: str = "http://localhost:3000"

    class Config:
        env_file = ".env"

    @property
    def cors_origin_list(self) -> list:
        return [o.strip() for o in self.CORS_ORIGINS.split(",") if o.strip()]


@lru_cache()
def get_settings():
    return Settings()


settings = get_settings()


def validate_runtime_settings() -> None:
    """启动时校验必需项。缺失即报错，不静默使用占位符。"""
    missing = []
    if not settings.JWT_SECRET_KEY:
        missing.append("JWT_SECRET_KEY")
    if not settings.OPENAI_API_KEY:
        missing.append("OPENAI_API_KEY")
    if missing:
        raise RuntimeError(
            "缺少必需的环境变量：" + ", ".join(missing)
            + "。请在 backend/.env 中配置（不要写进代码，也不要提交到 Git）。"
        )
