from pydantic_settings import BaseSettings
from functools import lru_cache
import os
from typing import Dict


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

    # ⚠️ **embedding 模型名与方言** ✓ ✓
    #
    # ⚠️ **默认端点（MiniMax）的 embedding 模型叫 `embo-01`** ✓ ✓
    # —— 不是 OpenAI 的 `text-embedding-3-small` ✓ ✗
    # ⇒ 填错 ⇒ 调用必失败 ⇒ 向量表永远是空的 ⇒ **检索一直只有词面那一路** ✓ ✗
    # （2026-12-03 实测：`text-embedding-3-small` 在 MiniMax 端点上必然报错 ✓ ✓）
    EMBEDDING_MODEL: str = "embo-01"
    #
    # ⚠️ **嵌入侧端点/密钥覆盖**（2026-12-14 主理人拍板：向量检索改用智谱 GLM
    # embedding-3，chat 仍走 MiniMax ⇒ 嵌入必须能指向与 chat 不同的端点）。
    # **空 = 回落 chat 的 OPENAI_BASE_URL / OPENAI_API_KEY**（现行为逐位不变——
    # 老部署这两个键不填，行为与此前完全一致）。
    EMBEDDING_BASE_URL: str = ""
    EMBEDDING_API_KEY: str = ""
    #
    # ⚠️ **两边的 embeddings 方言不一样** ✓ ✓（**四处**）：
    # | | OpenAI | MiniMax |
    # |---|---|---|
    # | 入参 | `input` | `texts`（**数组**）+ `type` |
    # | 响应 | `data[0].embedding` | `vectors[0]` |
    # | 错误 | HTTP 4xx/5xx | **HTTP 200 + body 里 `base_resp.status_code != 0`** |
    # | 模型 | text-embedding-3-small | embo-01 |
    #
    # ⇒ `auto` = 先按 OpenAI 形状发，失败再按 MiniMax 形状发；**探明后全进程复用** ✓ ✓
    # ⇒ 显式写 `openai` / `minimax` 可以省掉那次探测 ✓ ✓
    EMBEDDING_DIALECT: str = "auto"   # auto | openai | minimax
    # ⚠️ **MiniMax 的 `type` 参数** ✓ ✓ —— 缺了它会报「missing required parameter: type」✓ ✗
    # `db` = 建库侧的文本（标签描述用这个）✓ ✓；查询侧用 `query` ✓ ✓。
    EMBEDDING_TYPE: str = "db"

    # 检索
    SIMILARITY_THRESHOLD: float = 0.85
    RETRIEVAL_TOP_K: int = 8
    RETRIEVAL_FAMILY_LIMIT: int = 3

    # 成本与延迟（PRD §性能与成本）
    LLM_CALL_BUDGET: int = 60
    LLM_CALL_WARN: int = 45
    LLM_CALL_NO_CACHE: int = 40
    ANALYSIS_TIMEOUT: int = 90

    # 端到端超时（PRD §性能与成本：「端到端 95 分位不超过 90 秒，
    # **超时按失败处理并允许重试**」；PRD §错误码 `E_TIMEOUT`）
    #
    # ⚠️ **这个数不是 90** ✓ ✓ ——
    # 90 秒是**性能指标**（p95），**不是杀线** ✓ ✓。
    # 拿指标当杀线 ⇒ 把尾部那一小撮「正常但偏慢」的跑批变成失败 ✓ ✗
    # （用户白等一次，还多花一次模型调用 ✓ ✗）。
    #
    # ⇒ 两个数分开 ✓ ✓：
    #   - 90 秒 = p95 指标（性能台子量，见 docs/V3.1-稳定性实测报告.md §7）
    #   - 本项 = **杀线**：真正跑飞了才砍 ✓ ✓
    #
    # 超时之后：**不落库、不写缓存、错误码 E_TIMEOUT、允许重试** ✓ ✓
    # （PRD §失败处理：「解析失败或关键节点超时 | 允许重试，**不写缓存**」✓ ✓）。
    # 详见 `app/services/deadline.py` ✓ ✓。
    ANALYSIS_END_TO_END_TIMEOUT: int = 180

    # 同一个任务最多重试几次（PRD §性能：超时按失败处理并**允许重试**）
    # 重试是**用户点的**（前端「重试」按钮），不是系统偷偷重试 ——
    # 系统偷偷重试 = 悄悄多花一次模型调用，用户不知道 ✓ ✗。
    ANALYSIS_RETRY_MAX: int = 3

    # 降级阶梯总开关（PRD §性能与成本：超预算时 ① 关闭边界加采、
    # ② 采样缩到 must 项、③ 仍超限则标降级）
    #
    # ⚠️ **默认开着** ✓ ✓ —— 阶梯是**保护预算的**机制 ✓ ✓，
    # 关掉它 = 允许调用数冲破预算 ✓ ✗。
    # 关它的正当理由只有一个：**对照实验**
    # （「不降级会怎样」——量一次，做对照）✓ ✓。
    #
    # 阶梯本身在 `app/services/degradation.py` ✓ ✓ —— **只有一份实现** ✓ ✓。
    DEGRADATION_LADDER_ENABLED: bool = True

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
    #
    # ⚠️ **覆盖度护栏的唯一真源** ✓✓ —— 全仓只此一处写阈值，
    #    `app/services/scoring.py` 不再另立一份常量（立项卡 E，2026-12-14）。
    # ✅ **可配置**：`.env` / 环境变量里 `COVERAGE_FLOOR=0.40` 即切档；
    #    **回滚 = 改回一个数**（0.60）。
    # ✅ **默认值 0.40 = PRD §聚合与护栏第 2 条（2026-12-15 签字）** ——
    #    立项卡 E §3.1 甲/乙两版取**乙**：0.40 落地 + 低覆盖（0.40–0.60）仍出分数并标注
    #    「证据覆盖不足，评分仅供参考」。
    # ⚠️ **必须与 γ=0、判定层六件同窗**（F 卡 60 格矩阵：护栏 0.60 时判定层开
    #    对外四档 = 0/1/2/14 ⇒ 连「不匹配」档都发不出）⇒ **单开护栏 = 把误杀一起放出来**。
    # ✅ **回滚 = 改回一个数**（0.60）。
    COVERAGE_FLOOR: float = 0.40
    MUST_WEIGHT_FLOOR: float = 0.40

    # ---- 低覆盖**提示**上限（PRD §聚合与护栏第 2 条乙版，2026-12-15 签字）——
    #
    # 护栏（0.40）以下 ⇒ **不出分**（只给矩阵）；
    # 护栏（0.40）以上、但低于**本上限（0.60）** ⇒ **仍出分**，
    #   但结论处必须标注「证据覆盖不足，评分仅供参考」✓ ✓。
    # ⚠️ **与 `COVERAGE_FLOOR` 是两个数、两件事** ✓ ✓：一个是「出不出的门槛」，
    #    一个是「出了要不要打折扣提示」的界线 ⇒ 改护栏不必改它 ✓ ✓。
    # ✅ **回滚 = 改回一个数**（把提示关掉：设成 0.40 ⇒ 区间为空 ⇒ 无提示）。
    COVERAGE_ADVISORY_CEILING: float = 0.60

    # ---- 分数刻度重校变体旗（V3.2 离线穷举的采纳候选）⚠️ **默认 None = 现制逐位不变** ——
    #
    # 出处：`exp/scale_recal_experiment.py`（2026-12-14，50 组锚定集 / 1215 条要求全穷举，
    #   判定层 state/s_i 一字不动，只动聚合的乘子/曲线/覆盖合成层）。
    # 背景：门槛 1 人工判决「ρ 0.741 达标、档位一致率可达上限 0.720 < 0.75 不达标」
    #   ⇒ 刻度缺口钉死；本旗是穷举出来的达标路径（可达上限 ≥0.75 的聚合口径变体）。
    # ⚠️ **采纳裁决留控制器/主理人**——旗开着会改所有分数 ⇒ 基线重认。
    # 合法取值见 `scoring.SCALE_RECAL_PRESETS`；None/未知外的名字会直接抛错（不静默）。
    # ---- 立项卡 D：判定层语义绑定（治 γ=0.1 的 4 条残余假升）⚠️ **默认 None = 现制逐位不变** ——
    #
    # 出处：`backend/exp/packs/立项卡D_判定层语义绑定_20261214.md`（§1/§2）。
    # 根因：治理后 γ=0.1 重扫还剩 4 条假升，逐条核简历原文后**全部可归因到判定层蹭证**
    #   （A1『接口』喂饱「熟悉接口测试」/ T『可用性测试』喂饱 3 条 must /
    #    Q『需求评审』喂饱「需求分析」/ A2r『使用规范』喂饱「规范设计栅格」）。
    # 治法 = **判定层抽证**：要求要的语义不在证据里 ⇒ 那条证据不算数 ⇒ 抽掉。
    #   两种口径（由 `app/data/tag_signal_overrides.json` 的保留段 `@requirement_signals`
    #   的「口径」字段声明）：**行级**（A1：一条命中证据都不带该语义 ⇒ 整行抽掉 ⇒ 未证明）/
    #   **证据级**（T / Q / A2r：逐条抽掉）。
    #
    # ⚠️ **旗名语法**：`a1` / `a2r` / `t` / `q`，可用 `+` 组合（如 `a1+a2r`）
    #   —— 四个子项**独立可开关**，便于「每步有可单独验收的增量」（卡 §2.4）。
    # ⚠️ **未知子项直接抛错**（不静默忽略）—— 与 `SCALE_RECAL_VARIANT` / `ALIGN_SCORE_VARIANT`
    #   同款纪律（静默的后果是「以为治了、其实没治」）。
    # ✅ **默认值 "a1+a2r+t+q+a5+a6"（2026-12-15 签字）** ——
    #    F 卡 60 格矩阵 + G 卡 A5/A6 臂（同一把尺子 `exp/fcard_combo_matrix.py`）实测：
    #    六件全开 ⇒ 矩阵 0.920 / 对外 0.875 / ρ 0.895 / 折外 0.854（对外 0.779）/
    #    对外假杀 0 / 真伤 0 / 对外四档 1/7/2/14 全可达 / **假升 3（规则 5 达标）**。
    #    治的是判定层蹭证（D 卡 §6.7）：a5 治「Spring Boot 蹭云原生」、a6 治「后端蹭订单域」。
    # ✅ **回滚 = 改回 None**（现制逐位不变）。
    JUDGE_SEMANTIC_BINDING: str | None = "a1+a2r+t+q+a5+a6"

    # ✅ **默认值 "coverage_product"（γ=0，2026-12-15 签字）** ——
    #    F 卡矩阵：γ=0 × 护栏 0.40 × 六件 ⇒ 矩阵 0.920 / 对外 0.875 / ρ 0.895 /
    #    折外 0.854（对外 0.779）/ 真伤 0 / 对外假杀 0 / 假升 3 ⇒ **全 36 格里唯一
    #    满足规则 5（假升 ≤3）的格** ✓ ✓（γ=0.1 同臂只有 0.900/0.833、假升 4）。
    # ⚠️ **γ 与档位线成对切换**：γ=0 的线已实测登记在 `app/core/band_lines.py`
    #    （35.8182 / 26.5206 / 9.0297）⇒ **开关打开前**还要过留出复核与分布复核。
    # ✅ **回滚 = 改回 None**（现制逐位不变）。
    SCALE_RECAL_VARIANT: str | None = "coverage_product"

    # ---- 立项卡 α：名称侧检索打分口径变体旗（R05 covered_ratio 整段包含怪癖）
    # ⚠️ **默认 None = 现制逐位不变** ——
    #
    # 出处：立项卡 α（`docs/V3.2-拍板执行-20261213.md` §二；2026-12-14 离线穷举 +
    #   探针对照，`exp/align_alpha_experiment.py`）。根因：名称侧检索路径的
    #   `covered_ratio` 在「查询整段包含核心词/同义词（词项 ⊇ 证据）」时给
    #   1.000 同分 ⇒ 对齐并列（上次统计 595 条精确并列 / 290 条并列在 1.000）⇒
    #   tie-break 实证救不动（波 2.5 Task 6a：15 条假证明）。
    # 本旗只改**名称侧两条路径**（name 0.55+0.45×ratio / synonym 0.50+0.45×ratio）
    # 的覆盖率口径；**signal / exact / vector 路径与判定层一字不动**；
    # `covered_ratio` 函数本体不动（判定层 `judging.build_candidates` 的
    # similar 召回还在用它）。synonym 一起盖的原因见
    # `vocabulary.ALIGN_SCORE_PRESETS` 注（只治 name ⇒ 怪癖迁移到 synonym）。
    # ⚠️ **采纳裁决留控制器/主理人**——旗开着会改对齐锚 ⇒ 全量对齐重算 ⇒
    #   基线重认，必须与刻度重校同窗做（立项卡 α 影响面条款）。
    # 合法取值见 `vocabulary.ALIGN_SCORE_PRESETS`；未知旗名直接抛错（不静默）。
    ALIGN_SCORE_VARIANT: str | None = None

    # ---- 立项卡 β：族先验 / 族内优先检索变体旗（family_id 族粗筛）
    # ⚠️ **默认 None = 现制逐位不变** ——
    #
    # 出处：立项卡 β（`docs/V3.2-拍板执行-20261213.md` §二；2026-12-14 离线穷举，
    #   `exp/align_beta_experiment.py`）。假设：要求的「族」先验（族内候选优先 /
    #   异族降权）能不能消掉跨族毒标签、并让 R20「跨端开发」回满。
    # ⚠️ **结构就位、语义待补** —— 现制下 `StructuredRequirement.family_id`
    #   **恒为 None**（结构化层从不填它；`align_requirements` 挂靠后才把它
    #   覆写成 best.family_id ⇒ 族是**产物**不是**输入**）⇒ ⇒ **本旗开着
    #   也逐位空转**（无族可先验）⇒ 真正落地前必须先补需求侧族信息
    #   （见 `exp/packs/β族先验_变体穷举_20261214.md` §3 最小补法）。
    # 合法取值见 `vocabulary.ALIGN_FAMILY_PRESETS`；未知旗名直接抛错（不静默）。
    ALIGN_FAMILY_VARIANT: str | None = None

    # 词表检索：岗位族优先信号数
    REQUIRED_SIGNALS_HIT: int = 2

    # ---- 学历/学位/专业类要求**不适用时效锚点** ✓ ✓ ——
    #
    # ✅ **默认开着** ✓ ✓ —— **2026-12-12 主理人拍板 B1 =「开（认修）」** ✓ ✓
    # （2026-12-04 起先以默认关落地，基线一位不动；拍板后翻默认 ⇒ 修复生效）✓ ✓
    #
    # ⚠️ **为什么要有这条** ✓ ✓ ——
    # 「本科及以上学历」的证据是「2014.09–2018.06 XX 大学 软件工程 本科」
    # ⇒ ⇒ 毕业 8 年 ⇒ `all_before_5y` ⇒ `is_stale` ⇒ **s=1** ⚠️⚠️
    # ⇒ ⇒ **学历永不过期，却按时效扣了分** ⇒ ⇒ 「门槛判通过、矩阵判部分满足」两处打架 ✓ ✓
    #
    # ⇒ 实测（`exp/caliber_probe.py` 变体 h，50 组锚定集 / 1215 条要求）：
    #   改 46 条（3.8%）⇒ **出分组 19/50 不变** ⇒ **19 个出分组全部抬高，平均 +3.48**
    # ⇒ ⇒ ⚠️ **它不改善档位一致率**（50 组矩阵分口径下 0.600 → 0.520）⇒ ⇒
    #      **它是「修真缺陷」（消 A 类 37 条 + E 类 29 条打架），不是「修门槛 1」** ✓ ✓
    # ⇒ ⇒ 最终一致率以 U1 人工标注为准 ✓ ✓
    # ⇒ 详见 `docs/V3.1-判定层缺陷清单.md` §3.3 / §3.4 / §3.9 ✓ ✓
    EDU_NO_TIME_ANCHOR: bool = True

    # ---- signal 路径挂靠门槛 ✓ ✓ ——
    # ⚠️ **默认 1 = 与现状逐位一致**（基线不变）✓ ✓
    # ⇒ 波 1 规则侧：泛用词 1 条命中就挂上标签是「挂错标签」的机制
    #   （「对产品版本结果负责」靠「结果」挂上「绩效管理」，`exp/vocab_signal_audit.py` 毒标签榜）
    # ⇒ 翻 2 之前必须先实测（exp/measure_alignment_threshold.py，波 1 Task 7）✓ ✓
    # ⇒ 2026-12-13 实测完成：三判据全败（未证明 +39 / 挂不上 215>160 / 出分组 18<19）
    #   ⇒ **规则侧保持 1**（阈值 2 的一致率上涨是幸存者偏差，见交付状态 §7 波 1 小节）✓ ✓
    SIGNAL_ALIGNMENT_MIN_HITS: int = 1

    # ---- 年限验真通道（波 2）----
    #
    # ✅ **默认开（2026-12-13 波 2.5 T4.7 采纳）** —— 主理人拍板「毒分退场」判性 +
    #   判据条款修订（出分组下降须逐组归因毒分退场方可放行，见波 2.5 计划 Task 2 修订注）。
    #   T4.5 的 11 条假案例（6 假升级 + 5 假杀）经波 2.5 内容批（535b043 + e242dac）治理后
    #   全部消失或转真；通道开矩阵一致率 0.580→0.620（锚定集实测新高），B 类 4/8 零影响，
    #   9 条通道翻转逐条核简历无一假证明（`.superpowers/sdd/wave25-task-2-report.md`）。
    # 演进史：波 2 Task 3 接线默认关（T4 实测 FAIL：跨域年限蹭 + 候选集漏块假杀）→
    #   T4.5 保守版分支表 + 简历级聚合（仍 FAIL：毒源在对齐层信号）→
    #   波 2.5 内容批拆掉毒源 ⇒ T4.6 复测未动 ⇒ 扩批后 T4.7 复测清零 ⇒ 采纳。
    # ⇒ 回滚 = 关本开关即可（代码留档，不回滚提交）。
    YEAR_VERIFY_ENABLED: bool = True

    # ---- 软素质类「近期」窗口（波 3 口径 B）✓ ✓ ----
    #
    # ✅ **默认 5（2026-12-13 主理人拍板，波 3 口径 B）** ✓ ✓
    #
    # **为什么当年要有这条** ✓ ✓ ——
    # `all_before_5y` 旗**当时**的实际边界是 **3 年**不是 5 年
    # （`evidence._enrich_time_range` 旧实现：`all_before_5y = end < now - 3`）⇒ ⇒
    # 整池证据都在 3–5 年带的**软素质类**要求会被锚定表 `is_stale` 分支
    # **抢进 s=1**（PRD 表「3–5 年前 → s=2」那格对这种池子是死的）⇒ ⇒
    # 走查（U2）点名「软素质/协作类判得过严」的根因之一 ✓ ✓
    # ⇒ ✅ **2026-12-13 Task A 已把旗改成真 5 年边界**（`end < now-5`）⇒
    #   一般路径与软素质类同窗，波 3 的软素质重算分支与一般路径
    #   **算术等价**（留痕见 `anchors.compute_anchors` 注释；
    #   旗值语义见 `tests/test_time_band_alignment.py`）✓ ✓
    # ⇒ 「软素质类」识别 = **标签侧规则**：对齐标签标准名 ∈
    #   `app/data/soft_skill_tags.json`（62 条 / 37 唯一名，词表 DB 派生，
    #   再生成 = `exp/generate_soft_skill_tags.py`），并用
    #   `is_edu_like_requirement` 防误伤（学历类错挂软标签仍归 B1 管）✓ ✓
    # ⇒ 波 3 实测（50 组锚定集，决策包 §6/§7）：翻 2 条（1 真 / 1 弱，全升 1→2），
    #   未证明 / 出分组 / 双 PRD 四数零变化 ✓ ✓
    # ⇒ ⚠️ **回滚（Task A 起）= 整提交 revert** ——
    #   把本值调回 3 只是让分支守卫短路 ⇒ 所有类走一般路径（真 5 年窗）
    #   ＝「关掉口径 B」，**不等于**波 3 之前的旧行为（当时所有类按
    #   3 年边界 stale）✗✗
    SOFT_SKILL_STALE_WINDOW_YEARS: int = 5

    # ---- 分档（PRD §上线门槛第 1 条 + §参数表的档位分位）✓ ✓
    #
    # ⚠️ **开关默认关着** ✓ ✓ ——
    # PRD 明写：「未达标时档位开关保持关闭，只上线分数与矩阵」✓ ✓。
    # ⇒ 锚定集（50 组）**当前不达标** ⇒ 保持 `False` ✓ ✓
    # （实测：档位一致率 0.22–0.39 ≪ 0.75，排序相关系数 0.47 ≪ 0.70 ⇒ 见
    #   `backend/exp/labels/band_thresholds.json` 与
    #   `docs/V3.1-上线门槛推进方案.md`）✓ ✓。
    BAND_ENABLED: bool = False

    # 档位线（分数 ⇒ 档位）
    #
    # ⚠️ **这三条线是「按分数分布切」的，不是「按人工标注切」的** ✓ ✓
    # ⇒ 与 `backend/exp/labels/band_thresholds.json` 里的**回校线**不是一回事 ✓ ✓
    # ⇒ 两者都留着：开关关着时哪条都不生效 ✓ ✓；
    #    开关打开时用哪条，**等主理人拍** ✓ ✓（那是待决口径之一）✓ ✓。
    #
    # ⚠️ **「不匹配」是兜底档** ✓ ✓ ——
    # 低于「一般」线的分数落这里 ✓ ✓ ⇒ **不许**说成「一般」✓ ✗
    # （那是把不相干的人说成还行 ✓ ✗）。
    BAND_THRESHOLDS: Dict[str, float] = {
        "优秀": 80.0, "良好": 60.0, "一般": 40.0, "不匹配": 0.0,
    }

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
    # ⚠️ **档位线与 γ 的配对校验** ✓ ✓ ——
    # γ 改分数分母 ⇒ 档位线必须与 γ **成对切换** ⇒ 「半开」会**静默把用户分错档**
    # ⇒ 开关打开但线不配 ⇒ **启动即报错**（不静默降级）。
    # 出处与线的数据：`app/core/band_lines.py`。
    from app.core.band_lines import check_band_coherence

    check_band_coherence(
        band_enabled=settings.BAND_ENABLED,
        scale_recal_variant=settings.SCALE_RECAL_VARIANT,
        thresholds=settings.BAND_THRESHOLDS,
    )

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
