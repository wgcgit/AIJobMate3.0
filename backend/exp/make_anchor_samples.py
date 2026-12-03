"""造 **50 组跨族锚点样本** —— 门槛 4（判定质量）的输入清单 ✓ ✓

## 为什么要有这 50 组 ✓ ✓

门槛 4 问的是「**判得准不准**」✓ ✓ ⇒ 要有一个**人工/模型标注过**的集合 ✓ ✓
⇒ 集合里必须同时有**该出分的**与**不该出分的** ✓ ✓
⇒ **全是同族强匹配**的集合**测不出分档对不对** ✓ ✗
⇒ 必须掺进**跨族错配** —— 那些组的正确答案是「低档」✓ ✓。

## 这 50 组是怎么排的 ✓ ✓

**10 个 JD**（每个岗位族一个）× **5 份简历** = 50 组 ✓ ✓
每组固定搭配：

| 位置 | 简历来源 | 期望的正确答案 |
|---|---|---|
| ① ② | **同一个岗位族**（一强一弱） | 高档 / 中档 |
| ③④ | **近邻岗位族**（前端↔UI、数据↔产品…） | 中档或低档 |
| ⑤ | **远族**（后端 vs 人力…） | 低档 |

⇒ 每份简历在 50 组里出现 1–5 次 ⇒ **同一份简历对不同 JD 的判定是否一致**也能看出来 ✓ ✓。

## 纯机械，不带主观 ✓ ✓

⚠️ **这个脚本只排组合，不排答案** ✓ ✓ ——
「哪组该是高档」由**标注**决定（`backend/exp/labels/` 下的标注文件 ✓ ✓），
**不许**在这里写死期望档位 ✓ ✗ ⇒ 那样就成了「拿答案对答案」✓ ✗。

## 用法 ✓ ✓

```bash
.venv/Scripts/python.exe exp/make_anchor_samples.py                 # 写出清单
.venv/Scripts/python.exe exp/make_anchor_samples.py --check         # 只校验，不写
```
"""

import argparse
import json
import os
import sys
from typing import Dict, List, Tuple

HERE = os.path.dirname(os.path.abspath(__file__))
SAMPLES = os.path.join(HERE, "samples")

# ---- 岗位族 → (JD 文件, 同族简历×2, 跨族简历×3) ✓ ✓
#
# ⚠️ **五个位置是这么排的** ✓ ✓：
#   ① ② **同族**（一强一弱/另一份）⇒ 测「同一族里分数能不能拉开档次」✓ ✓
#   ③④⑤ **跨族**（近邻族 / 近邻族 / 远族）⇒ 测「不相干的人会不会被判成高档」✓ ✓
#
# ⚠️ **跨族那三个的挑选原则** ✓ ✓：
#   —— **近邻族**：技能栈有交集的（前端↔UI、数据↔产品/运营）✓ ✓
#     ⇒ 正确答案应当是**中低档**（不是零分，也不是高档）✓ ✓
#   —— **远族**：技能栈基本不重叠的（后端↔人力/市场）✓ ✓
#     ⇒ 正确答案应当是**低档** ✓ ✓
#
# ⚠️ **排布要平衡** ✓ ✓ —— 每份简历在 50 组里出现 2–5 次 ✓ ✓
# ⇒ 出现多次的才能看出「同一份简历对不同 JD 的判定稳不稳」✓ ✓。
FAMILIES: Dict[str, Dict] = {
    "后端开发": {
        "jd": "jd_01_trade.txt",
        "same": ["resume_02_java_strong.txt", "resume_10_java_backend2.txt"],
        "cross": ["resume_19_test_in_dev.txt", "resume_05_frontend.txt",
                  "resume_16_hr.txt"],
    },
    "电商后端": {
        "jd": "jd_02_ecom.txt",
        "same": ["resume_06_java_ecom.txt", "resume_01_java_basic.txt"],
        "cross": ["resume_11_java_infra.txt", "resume_13_product.txt",
                  "resume_09_qa.txt"],
    },
    "数据分析": {
        "jd": "jd_03_data.txt",
        "same": ["resume_04_data.txt", "resume_07_data2.txt"],
        "cross": ["resume_18_java_to_data.txt", "resume_14_operation.txt",
                  "resume_19_test_in_dev.txt"],
    },
    "前端开发": {
        "jd": "jd_04_frontend.txt",
        "same": ["resume_08_frontend2.txt", "resume_05_frontend.txt"],
        "cross": ["resume_20_frontend_junior.txt", "resume_12_uiux.txt",
                  "resume_09_qa.txt"],
    },
    "软件测试": {
        "jd": "jd_05_qa.txt",
        "same": ["resume_09_qa.txt", "resume_19_test_in_dev.txt"],
        "cross": ["resume_18_java_to_data.txt", "resume_03_java_brief.txt",
                  "resume_12_uiux.txt"],
    },
    "UI/UX设计": {
        "jd": "jd_08_uiux.txt",
        "same": ["resume_12_uiux.txt", "resume_17_uiux_junior.txt"],
        "cross": ["resume_05_frontend.txt", "resume_08_frontend2.txt",
                  "resume_13_product.txt"],
    },
    "产品经理": {
        "jd": "jd_09_product.txt",
        "same": ["resume_13_product.txt", "resume_04_data.txt"],
        "cross": ["resume_14_operation.txt", "resume_18_java_to_data.txt",
                  "resume_09_qa.txt"],
    },
    "用户运营": {
        "jd": "jd_10_operation.txt",
        "same": ["resume_14_operation.txt", "resume_07_data2.txt"],
        "cross": ["resume_13_product.txt", "resume_15_marketing.txt",
                  "resume_09_qa.txt"],
    },
    "市场营销": {
        "jd": "jd_11_marketing.txt",
        "same": ["resume_15_marketing.txt", "resume_14_operation.txt"],
        "cross": ["resume_12_uiux.txt", "resume_13_product.txt",
                  "resume_04_data.txt"],
    },
    "人力资源": {
        "jd": "jd_12_hr.txt",
        "same": ["resume_16_hr.txt", "resume_13_product.txt"],
        "cross": ["resume_14_operation.txt", "resume_15_marketing.txt",
                  "resume_05_frontend.txt"],
    },
}


def _safe_name(name: str) -> str:
    """**文件名安全的组名** ✓ ✓ —— `UI/UX设计` 里的斜杠会让 Windows 写文件直接炸 ✓ ✗"""
    for ch in ("/", "\\", ":", "*", "?", '"', "<", ">", "|"):
        name = name.replace(ch, "-")
    return name


def build_inputs() -> List[Dict]:
    """排 50 组 ✓ ✓ —— 每组 5 个位置：同族×2 + 跨族×3 ✓ ✓"""
    inputs: List[Dict] = []
    for family, spec in FAMILIES.items():
        picks = (
            [("same", r) for r in spec["same"]]
            + [("cross", r) for r in spec["cross"]]
        )
        for slot, (kind, resume) in enumerate(picks, start=1):
            inputs.append({
                "name": _safe_name(
                    f"{family}_{slot:02d}_{kind}"
                    f"_{resume.split('_', 1)[1].rsplit('.', 1)[0]}"
                ),
                "jd": spec["jd"],
                "resume": resume,
                "family": family,
                "slot": kind,
            })
    return inputs


def main() -> None:
    ap = argparse.ArgumentParser(description="造 50 组跨族锚点样本清单")
    ap.add_argument("--out", default=os.path.join(SAMPLES, "manifest_anchor50.json"))
    ap.add_argument("--check", action="store_true", help="只校验，不写文件")
    args = ap.parse_args()

    inputs = build_inputs()
    assert len(inputs) == 50, f"组数不对：{len(inputs)}"

    # ---- 校验：文件都在、组合不重复 ✓ ✓
    names = [i["name"] for i in inputs]
    assert len(set(names)) == 50, "有重名的组"
    pairs = {(i["jd"], i["resume"]) for i in inputs}
    assert len(pairs) == 50, "有重复的 JD×简历组合"
    for i in inputs:
        for f in (i["jd"], i["resume"]):
            assert os.path.exists(os.path.join(SAMPLES, f)), f"缺文件：{f}"

    # ---- 覆盖度自查：每份简历出现几次、每个族几组 ✓ ✓
    from collections import Counter
    per_resume = Counter(i["resume"] for i in inputs)
    per_family = Counter(i["family"] for i in inputs)
    print(f"组数        : {len(inputs)}")
    print(f"JD 数       : {len({i['jd'] for i in inputs})}")
    print(f"简历数      : {len(per_resume)}")
    print(f"每份简历出现: min={min(per_resume.values())} max={max(per_resume.values())}")
    print(f"每族组数    : {set(per_family.values())}")

    if args.check:
        print("\n--check：只校验，未写文件 ✓")
        return

    manifest = {
        "说明": (
            "**50 组跨族锚点样本** —— 门槛 4（判定质量）的输入 ✓ ✓。"
            "10 个岗位族 × 每族 5 组（同族强匹配 + 近邻×2 + 远族×2）= 50 组 ✓ ✓。"
            "⚠️ **这个清单不带答案** ✓ ✓ —— 期望档位由 `backend/exp/labels/` 下的标注文件给 ✓ ✓。"
            "路径相对本文件所在目录 ✓ ✓。"
        ),
        "inputs": [
            {
                "name": i["name"],
                "jd": i["jd"],
                "resume": i["resume"],
                "family": i["family"],
                "slot": i["slot"],
            }
            for i in inputs
        ],
    }
    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(manifest, f, ensure_ascii=False, indent=2)
    print(f"\n已写出: {args.out}")


if __name__ == "__main__":
    sys.path.insert(0, HERE)
    main()
