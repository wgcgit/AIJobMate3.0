"""逐项判定阶段的「表现良好」模型桩

**为什么要写这个桩**

真实模型会看候选证据再决定命中哪些信号。桩如果只会返回一段固定内容，
逐项判定这一段就测不出「信号映射」「引用校验」「锚定表说了算」这些逻辑 ——
测试会变成「桩返回什么，系统就说什么」。

所以这个桩按提示词内容构造回复：

1. 从提示词里读出这条要求的**信号清单**
2. 从提示词里读出**候选证据**，挑角色最好的那条（主导 > 参与 > 旁观）
3. 把信号清单原样报回去 —— 校验层会剔掉原文里没出现的那些

第 3 条是有意的「过度报告」：它让校验层成为真正起作用的那一环。

**一份，两处用** —— 单元测试的假 LLM 与 e2e 的 HTTP 桩模型共用它，
否则两边各写一份的话迟早对不上。
"""

import re

#: 角色优先级 —— 桩挑「最好的那条」用
_ROLE_RANK = {"主导": 3, "参与": 2, "旁观": 1}

#: 提示词里「需要被证明的信号」那一段
_SIGNAL_SECTION = re.compile(r"【需要被证明的信号】\s*\n(.+)")

#: 候选证据行：`- E01｜角色 主导｜2024–至今｜有量化成果`
#:
#: **必须带 `re.MULTILINE`** —— 提示词不是从候选行开始的
#: （前面还有「【要判定的要求】」「【需要被证明的信号】」两段），
#: 不带这个标志的话 `^` 只匹配整段的开头，一条候选都读不出来。
_CANDIDATE_LINE = re.compile(r"^- (E\d+)｜角色\s*([^｜\n]+)", re.MULTILINE)


def parse_signals(user: str) -> list:
    """从提示词里读出这条要求的信号清单。"""
    m = _SIGNAL_SECTION.search(user)
    if not m:
        return []
    raw = m.group(1).strip()
    if raw.startswith("（"):
        return []
    return [s.strip() for s in raw.split("、") if s.strip()]


def parse_candidates(user: str) -> list:
    """从提示词里读出候选证据：[(ev_code, role), ...]"""
    out = []
    for m in _CANDIDATE_LINE.finditer(user):
        out.append((m.group(1), m.group(2).strip()))
    return out


def smart_judging_response(user: str) -> dict:
    """按提示词内容造一个「表现良好」的模型回复。

    `user` 可以是原始 user prompt，也可以是后端拼好的整条 message
    （system + schema + prompt）—— 桩模型 HTTP 服务拿到的是后者。
    """
    signals = parse_signals(user)
    candidates = parse_candidates(user)

    if not candidates:
        return {
            "evidence": [],
            "reasoning": "等价检索没有找到候选证据，这条要求无法被证明",
            "verdict": "简历未证明",
            "score": None,
        }

    best = max(candidates, key=lambda pair: _ROLE_RANK.get(pair[1], 2))
    return {
        "evidence": [
            {
                "ev_code": best[0],
                "counts": True,
                "hit_signals": signals,
                "why": f"桩模型：{best[0]} 的角色是{best[1]}，与本条要求直接相关",
            }
        ],
        "reasoning": f"桩模型：采纳 {best[0]}，逐条核对了候选证据",
        "verdict": "满足",
        "score": 5,
    }
