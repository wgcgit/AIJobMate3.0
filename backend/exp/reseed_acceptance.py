"""验收样本重灌 —— **清业务数据 + 并发重灌 3 条 + 验证要求集收敛** ✓✓

## 为什么要有这个脚本 ✓✓

2026-12-16 22:45 那轮清库重灌暴露了**一个根因** ✓✓
（见 `docs/V3.2-判定层改造-抽证绑定实跑报告-v0.md` §12）✓✓：

**并发提交同一份 JD 时，三条分析同时未命中缓存 ⇒ 各跑各的结构化
⇒ 三套不同的要求集（23/22/21 条）⇒ 权重档案永远对不上 ⇒ 三份分数不可比** ✓✗

⇒ 修法是「**正本发布 + 采用正本**」（`app/services/input_cache.py`）✓✓
⇒ ⇒ **这个脚本就是验证那件事的** ✓✓：重灌后三份报告的
`requirement_set_hash` 必须**逐位相同** ✓✓。

## 做什么 ✓✓

1. **清空业务数据**（**保留**词表 / 同义词 / 向量 / 用户 ✓✓）；
2. **并发**提交 3 条分析（**同一份数仓 JD** × 3 份简历 ✓✓）；
3. 打印每条的结果，并**核对三份的要求集哈希是否一致** ✓✓。

## 用法 ✓✓

```bash
# 先起后端（8010）✓✓
AIJM_PASSWORD=... ./.venv/Scripts/python.exe exp/reseed_acceptance.py

# ⚠️ **只换报告、不动上游输入**（缓存保留）✓✓
# —— 用于「尺子基线换了缓存 ⇒ 把验收样本按新基线重跑一遍」✓✓
AIJM_PASSWORD=... ./.venv/Scripts/python.exe exp/reseed_acceptance.py --keep-cache
```

⚠️ **会真调模型** ✓✓（每条 20+ 次调用）⇒ 要花钱、要等几分钟 ✓✓
⚠️ **会清业务数据** ✓✓ ⇒ 本地业务数据全没（词表/用户留着 ✓✓）
"""
from __future__ import annotations

import concurrent.futures
import json
import os
import sys
import time
from pathlib import Path

import httpx

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.db.database import SessionLocal  # noqa: E402

#: 后端地址 ✓✓ —— 环境变量可改（不许写死本机盘符 ✓✓）
BASE = os.environ.get("AIJM_API", "http://127.0.0.1:8010/api/v1")

#: 账号 ✓✓ —— **口令走环境变量** ✓✓（不写死在文件里 ✓✓）
USERNAME = os.environ.get("AIJM_USER", "admin")
PASSWORD = os.environ.get("AIJM_PASSWORD", "")

#: 三条验收样本 —— **同一份 JD** × 3 份简历 ✓✓
SAMPLES = [
    ("验收①·基准（数仓开发6年）", "jd_15_dw.txt", "resume_21_dw_dev.txt"),
    ("验收②·低覆盖（数据治理7年）", "jd_15_dw.txt", "resume_22_dw_gov.txt"),
    ("验收③·年限门槛（初级数仓2年）", "jd_15_dw.txt", "resume_24_dw_jr.txt"),
]

#: **JD 在 `samples/newjd_drafts/`、简历在 `samples/`** ✓✓（两处不一样，别搞混 ✓✗）
SAMPLE_DIR = Path(__file__).resolve().parent / "samples"
JD_DIR = SAMPLE_DIR / "newjd_drafts"

#: **要清的业务表**（外键顺序：先子后父）✓✓
#: ⚠️ **不在这个清单里的表不许清** ✓✓ —— 词表 / 同义词 / 向量 / 用户都要留 ✓✓
BUSINESS_TABLES = [
    "feedbacks",
    "judgements",
    "evidence",
    "requirements",
    "report_snapshots",
    "resume_snapshots",
    "job_snapshots",
    "weight_profiles",
    "user_weight_adjusts",
    "model_input_cache",
    "jobs",
    "resumes",
]


def clear_business_data(keep_cache: bool = False) -> None:
    """清空业务数据 ✓✓ —— **保留词表 / 同义词 / 向量 / 用户** ✓✓

    ⚠️ **`--keep-cache`** ✓✓：**不动 `model_input_cache`** ✓✓
    ⇒ 用于「只换报告、不动上游输入」的重跑 ✓✓
    ⇒ （缓存里那份要求集/证据集是**尺子基线** ⇒ 换掉它 ⇒ 记录在案的读数就不复现了 ✓✗）
    """
    from sqlalchemy import text

    tables = [t for t in BUSINESS_TABLES if not (keep_cache and t == "model_input_cache")]
    s = SessionLocal()
    try:
        for table in tables:
            s.execute(text(f"DELETE FROM {table}"))
        # 自增复位 ⇒ 报告 id / 快照 id 从 1 开始 ✓✓
        for table in tables:
            s.execute(text(f"ALTER TABLE {table} AUTO_INCREMENT = 1"))
        s.commit()
        print(f"[清库] 已清 {len(tables)} 张业务表"
              f"{'（**缓存保留** ✓✓）' if keep_cache else ''} ✓✓")
    finally:
        s.close()


def login() -> str:
    r = httpx.post(f"{BASE}/auth/login/json", json={
        "username": USERNAME, "password": PASSWORD}, timeout=30)
    r.raise_for_status()
    return r.json()["access_token"]


def submit(token: str, job_name: str, jd: str, resume: str) -> dict:
    """提交一条分析 ⇒ 返回 `{job_id, idempotent_key}` ✓✓"""
    headers = {"Authorization": f"Bearer {token}"}
    jd_text = (JD_DIR / jd).read_text(encoding="utf-8")
    resume_text = (SAMPLE_DIR / resume).read_text(encoding="utf-8")
    r = httpx.post(f"{BASE}/analysis", headers=headers, json={
        "job_name": job_name,
        "jd_content": jd_text,
        "resume_content": resume_text,
    }, timeout=60)
    r.raise_for_status()
    return r.json()


def wait_done(token: str, idempotent_key: str, timeout: int = 900) -> dict:
    """等一条分析跑完 ⇒ 返回结果 ✓✓"""
    headers = {"Authorization": f"Bearer {token}"}
    url = f"{BASE}/analysis/progress"
    deadline = time.time() + timeout
    last = ""
    while time.time() < deadline:
        r = httpx.get(url, headers=headers,
                         params={"idempotent_key": idempotent_key}, timeout=30)
        if r.status_code == 200:
            data = r.json()
            status = data.get("status")
            if status != last:
                print(f"      … {status}（{data.get('stage')}）")
                last = status
            if status in ("完成", "降级完成"):
                return data
            if status == "失败":
                return {"status": "失败", "error": data.get("error")}
        time.sleep(3)
    return {"status": "超时"}


def main() -> None:
    # ⚠️ **Windows 控制台默认 GBK** ⇒ 打印「✓」会炸 ✓ ✗
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:  # noqa: BLE001
        pass

    if not JD_DIR.is_dir():
        print(f"[错] 样本目录不在：{JD_DIR}")
        sys.exit(1)
    if not PASSWORD:
        print("[错] 请用环境变量给口令：AIJM_PASSWORD=... ")
        sys.exit(1)

    clear_business_data(keep_cache="--keep-cache" in sys.argv)
    token = login()

    # ⚠️ **并发提交** ✓✓ —— 这正是要验证的场景 ✓✓
    with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
        futures = [pool.submit(submit, token, *s) for s in SAMPLES]
        submitted = []
        for f in futures:
            submitted.append(f.result())
    print(f"[提交] {len(submitted)} 条已并发提交 ✓✓")
    for s, sub in zip(SAMPLES, submitted):
        print(f"    {s[0]}：job_id={sub.get('job_id')} "
              f"key={sub.get('idempotent_key')}")

    results = []
    for s, sub in zip(SAMPLES, submitted):
        data = wait_done(token, sub.get("idempotent_key"))
        results.append((s[0], data))
        print(f"[完成] {s[0]}：{data.get('status')} job_id={sub.get('job_id')}")

    # ---- 核对要求集是否收敛 ✓✓
    from sqlalchemy import text

    s = SessionLocal()
    try:
        rows = s.execute(text(
            "SELECT r.job_snapshot_id, r.requirement_set_hash "
            "FROM report_snapshots r ORDER BY r.job_snapshot_id")).fetchall()
        hashes = {row[1] for row in rows}
        print("\n[核对] 各报告的要求集哈希：")
        for row in rows:
            print(f"    job_snapshot {row[0]}：{row[1]}")
        if len(hashes) <= 1:
            print("[核对] ✅ 三条**收敛到同一套要求集** ✓✓ ⇒ 分数可比 ✓✓")
        else:
            print(f"[核对] ❌ 仍有 {len(hashes)} 套要求集 ⇒ 并发收敛失败 ✗")
        cache = s.execute(text(
            "SELECT kind, COUNT(*) FROM model_input_cache GROUP BY kind")).fetchall()
        print(f"[核对] 缓存行数：{cache}")
    finally:
        s.close()


if __name__ == "__main__":
    main()
