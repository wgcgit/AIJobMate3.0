# Task Report —— 让 CI 第一次真跑起来

日期：2026-11-30（深夜）
Brief：`.superpowers/sdd/task-ci-first-run-brief.md`

## 结果 ✓ ✓

**推上去了** ✓ ✓ —— `https://github.com/wgcgit/AIJobMate3.0.git`（私有 ✓ ✓）✓
→ 26 个提交 ✓ ✓ → **CI 第一次真跑** ✓ ✓（run 46444285604 ✓ ✓）

## ⚠️ **第一次就红了** ✓ ✗ —— 而且红得有道理 ✓ ✓

| job | 结果 |
|---|---|
| 前端 vitest + vue-tsc | ✅ 过 ✓ |
| 后端 pytest | ❌ **红** ✓ ✗ |
| e2e 快档 | ❌ **红** ✓ ✗ |

⚠️ **本机全绿 ✓ ✓，CI 直接红 ✓ ✗** → 这就是**要 CI 的理由** ✓ ✓
→ 自证脚本是 **Windows** ✓ ✗ → **换不了平台** ✓ ✗ → **这类问题只有 CI 能抓** ✓ ✓

### 坑一：测试里写死了**本机的绝对路径** ✓ ✗

`backend/tests/test_vocabulary.py` 与 `backend/tests/test_vocabulary_index.py`
里写着 `D:/Software/ClaudeCodeProject/AIJobMate2.0/backend/seed_standard_tags.sql` ✓ ✗
→ 本机那个目录**就在硬盘上** ✓ ✓ → 本机永远绿 ✓ ✓
→ **CI 上没有那个目录** ✗ → `FileNotFoundError` ✗ → 挂 ✓ ✗

**修** ✓ —— 把那份种子**收进本仓库** `backend/seed/seed_standard_tags.sql` ✓ ✓
→ **谁 clone 下来都能跑** ✓ ✓
→ 而且 V3.1 那份词表**就是从它派生的** ✓ ✓ → **来源留在仓库里** ✓ ✓
  （不然词表的源头是**另一个仓库的某个文件** ✗ → 追溯不了 ✗）
→ 环境变量口子 `AIJM_V20_SEED` **保留** ✓ ✓
→ 两条用例**从「CI 上报错」变成「CI 上真跑」** ✓ ✓（不是 skip ✓ ✗ → 是真的跑了 ✓ ✓）

### 坑二：CI 上**没有 venv** ✓ ✗

`playwright.config.ts` 写死 `backend/.venv/bin/python` ✓ ✗
→ 而 workflow 是 `pip install -r backend/requirements.txt` ✓ ✓ → 装进**系统 Python** ✓ ✓
→ **没建 venv** ✓ ✗ → CI 上 `/home/runner/.../backend/.venv/bin/python: not found` ✗
→ `Exit code: 127` ✗ → **e2e 整个 job 起不来** ✗

**修** ✓ —— **有 venv 用 venv，没 venv 退回系统 python** ✓ ✓
→ 本机（Windows）→ venv ✓ ✓（跟以前一样 ✓ ✓）
→ CI（Linux）→ 系统 python ✓ ✓（依赖**已经装在那儿了** ✓ ✓）
→ 两个配置都改了 ✓ ✓（快档 + @live ✓ ✓）

### 顺手

- `ci.yml` 头部那句「仓库目前没有远端」已经**过期** ✓ ✗ → 改成事实 ✓ ✓
  并把这次抓到的两个坑**写在注释里** ✓ ✓ → 下次有人改 workflow 知道要小心什么 ✓ ✓

## 验收 ✓ ✓

| 项 | 结果 |
|---|---|
| 后端 pytest | ✅ **418 过** ✓ |
| 前端 vitest | ✅ **32 过** ✓ |
| vue-tsc | ✅ **0 错** ✓ |
| e2e 快档 | ✅ **12 过**（1.3 分钟 ✓）✓ |
| 推远端 | ✅ 26 个提交 ✓ ✓ |
| `backend/.env` 泄没泄 | ✅ **没泄** ✓ ✓（不在版本控制里 ✓ ✓）✓ |

## 还没做的 ⚠️

- **另一个对话还在提交** ✓ ✗ → 远端已经**落后**了 ✓ ✗ → **它做完要再推一次** ✓ ✓
- CI 的 **@live 档不进 CI** ✓ ✓（要真 key ✓ ✗）✓ —— 这是**有意的** ✓ ✓
