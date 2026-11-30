#!/usr/bin/env bash
# ⚠️ **照着 `.github/workflows/ci.yml` 在干净库上跑一遍** ✓ ✓
# → 目的：**CI 配置本身也要有人验** ✓ ✓（仓库没远端 ✓ ✗ → CI 现在不会跑 ✓ ✗）
#
# ⚠️ **用 `python -m app.data.init_db`** ✓ ✓ —— 不是直接灌 `init_db.sql` ✓ ✗
# → `init_db.sql` 是**导出件**（给人看的 diff）✓ ✓ → **它没有分号** ✓ ✗
# → mysql 客户端灌不进去 ✓ ✗ → 真正的入口是那个模块 ✓ ✓
set -e
cd "$(dirname "$0")/.."

DB=${CI_DB_NAME:-AIJM_V31_CI}
ROOT_PW=${CI_DB_PASSWORD:-}
export DATABASE_URL="mysql+pymysql://root:${ROOT_PW}@127.0.0.1:3306/${DB}"
export JWT_SECRET_KEY="ci_only_secret_key_not_used_in_prod"
export OPENAI_API_KEY="stub-key"

echo "== 1. 建库 + 建表 + 灌词表 =="
(cd backend && ./.venv/Scripts/python.exe -m app.data.init_db --skip-admin)

echo "== 2. 灌进去了吗（灌词表会静默跳过失败的语句 ⚠️）=="
(cd backend && ./.venv/Scripts/python.exe - <<'PY'
import os
from sqlalchemy import create_engine, text
eng = create_engine(os.environ['DATABASE_URL'])
with eng.connect() as c:
    tags = c.execute(text('SELECT COUNT(*) FROM standard_ability_tags')).scalar()
    syn  = c.execute(text('SELECT COUNT(*) FROM tag_synonyms')).scalar()
    tabs = c.execute(text("SELECT COUNT(*) FROM information_schema.tables WHERE table_schema=DATABASE()")).scalar()
print(f'   表 {tabs} / 标签 {tags} / 同义词 {syn}')
assert tags >= 1000, f'词表没灌进去（只有 {tags} 条）'
assert syn  >= 1000, f'同义词没灌进去（只有 {syn} 条）'
assert tabs >= 18, f'表没建全（只有 {tabs} 张）'
print('   OK')
PY
)

echo "== 3. 跑 e2e 快档（后端 / 前端 / 桩模型都由 playwright 自起）=="
cd frontend
npx playwright test
