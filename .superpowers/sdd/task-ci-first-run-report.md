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

### 坑三（自己加的）：给这类坑立一条**仓库里的规矩** ✓ ✓

⚠️ 光修掉那两个坑**不够** ✓ ✗ → 下次谁再写一个绝对路径 ✓ ✗ → **同样的红再来一遍** ✓ ✗
→ 所以在仓库里立一条规矩 ✓ ✓ → **谁写进去，测试当场红** ✓ ✓ → **不用等 CI** ✓ ✓

**新文件** ✓ —— `backend/tests/test_repo_hygiene.py` ✓ ✓（4 条 ✓ ✓）
- 扫 `backend/app`、`backend/tests`、`backend/exp`、`frontend/src`、`frontend/e2e` ✓ ✓
  + 几个散装配置文件 ✓ ✓ → 找**盘符路径** ✓ ✓
- ⚠️ **扫 `*.md` 排除在外** ✓ ✓ —— 文档里提路径是**正常的** ✓ ✓
- ⚠️ **特征串特意调过** ✓ ✓ —— 要求「盘符后必须是斜杠、前不能是字母数字」 ✓ ✓
  → 否则 **URL 里到处是「字母:斜杠」** ✓ ✗ → `http://` ✓ `mysql+pymysql://` ✓ 全误报 ✓ ✗
- ⚠️ **扫描器自己也测了一遍** ✓ ✓ —— 扫描器瞎了的话这条守卫就是**假绿** ✓ ✗
- 另两条：词表种子**必须在仓库里** ✓ ✓；`AIJM_V20_SEED` 口子**还在** ✓ ✓

### 坑二之二：**同一个东西写了两遍** ✓ ✗ → 修的时候只改了一处 ✓ ✗

⚠️ **第二轮 CI 又红了** ✓ ✗ —— 但**后端已经绿了** ✓ ✓（坑一修好了 ✓ ✓）
→ 只剩 e2e ✗ → 日志：`spawnSync .../backend/.venv/Scripts/python.exe ENOENT` ✗

→ 根因 ✓ —— **webServer 的 Python 路径** ✓ ✓ 和 **globalSetup 的 Python 路径** ✓ ✓
→ **是两份** ✓ ✗ → 第一轮我**只改了 webServer 那份** ✓ ✗
→ 而 globalSetup 那份**还是 Windows 专用** ✗（`.venv/Scripts/python.exe` ✗）
→ Linux 上 **ENOENT** ✗ → `e2e 数据准备失败` ✗

⚠️ **教训比 bug 本身值钱** ✓ ✓ ——
**同一个东西写两遍** ✓ ✗ → **修的时候必然只改一处** ✓ ✗ → **漏一处就照样红** ✓ ✗

**修** ✓ —— 抽成 `frontend/e2e/runtime.ts` ✓ ✓ → **三处共用一份** ✓ ✓
（快档配置 ✓ / @live 配置 ✓ / globalSetup ✓）✓ → 以后只有**一个地方**要改 ✓ ✓

⚠️ **而且本地测不到那条分支** ✓ ✗ —— 本机**有 venv** ✓ ✓ → 永远走「有 venv」那条 ✓ ✗
→ 所以给 `resolvePython()` **留了个参数口子** ✓ ✓ → 单测里**造个临时目录** ✓ ✓
→ **两条分支都测得到** ✓ ✓ → 新增 `frontend/tests/e2e-runtime.spec.ts`（3 条 ✓ ✓）
→ 这条测试**在 CI 上正好测的就是 CI 自己** ✓ ✓

## 顺手

- `ci.yml` 头部那句「仓库目前没有远端」已经**过期** ✓ ✗ → 改成事实 ✓ ✓
  并把这次抓到的两个坑**写在注释里** ✓ ✓ → 下次有人改 workflow 知道要小心什么 ✓ ✓

## ✅ **第三轮：全绿** ✓ ✓

| job | 结果 | 耗时 |
|---|---|---|
| 后端单元测试（pytest） | ✅ success | 46 秒 ✓ |
| 前端单元测试（vitest）+ 类型检查 | ✅ success | 27 秒 ✓ |
| e2e 快档（Playwright + 桩模型） | ✅ success | 2 分 10 秒 ✓ |

→ **整轮 2 分 10 秒** ✓ ✓ → 以后**每次推送都能立刻知道有没有坏** ✓ ✓

⚠️ **三轮的教训** ✓ ✓ ——
第一轮红在**本机绝对路径** ✓ ✗ → 第二轮红在**同一份逻辑写了两遍** ✓ ✗
→ 两轮**各暴露一类** ✓ ✓ → **本地一次都抓不到** ✓ ✗
→ **CI 不是「锦上添花」** ✓ ✓ → 是**唯一能抓到这类问题的手段** ✓ ✓

## 验收 ✓ ✓

| 项 | 结果 |
|---|---|
| 后端 pytest | ✅ **418 过** ✓ |
| 前端 vitest | ✅ **32 过** ✓ |
| vue-tsc | ✅ **0 错** ✓ |
| e2e 快档 | ✅ **12 过**（1.3 分钟 ✓）✓ |
| 仓库卫生守卫 | ✅ **4 过** ✓ |
| Python 路径解析（**含 CI 那条分支** ✓）✓ | ✅ **3 过** ✓ |
| 前端 vitest | ✅ **35 过**（原 32 ✓ + 新 3 ✓）✓ |
| 推远端 | ✅ 26 个提交 ✓ ✓ |
| `backend/.env` 泄没泄 | ✅ **没泄** ✓ ✓（不在版本控制里 ✓ ✓）✓ |

## 还没做的 ⚠️

- **另一个对话还在提交** ✓ ✗ → 远端已经**落后**了 ✓ ✗ → **它做完要再推一次** ✓ ✓
- CI 的 **@live 档不进 CI** ✓ ✓（要真 key ✓ ✗）✓ —— 这是**有意的** ✓ ✓
