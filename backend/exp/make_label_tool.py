"""生成标注工具（单文件 HTML）✓ ✓ —— 主理人 U1 用它标 50 组档位 ✓ ✓

## 为什么是单文件 HTML ✓ ✓

- **不用装任何东西** ✓ ✓ ⇒ 双击就能开 ✓ ✓
- **不用起服务** ✓ ✓ ⇒ 不用连数据库、不用占端口 ✓ ✓
- **标注数据留在本机** ✓ ✓ ⇒ 简历/岗位文本不外发 ✓ ✓

## 两个模式 ✓ ✓

| 模式 | 看到什么 | 用途 |
|---|---|---|
| **盲标**（默认） | 只有 JD 全文 + 简历全文 + 一个档位下拉 | **U1**：主理人独立标档位 ✓ ✓ |
| **走查** | 额外展开产品自己的逐条判定（状态/分数/证据/理由）| **U2**：看产品判得对不对 ✓ ✓ |

⚠️ **盲标模式下不许露出产品的任何数字** ✓ ✓ ——
连分数都不给 ⇒ 标注不被产品带跑 ✓ ✓。
⇒ 走查模式是**另一个开关**，随时可以切，但**导出时分开存** ✓ ✓
⇒ 导出文件里有 `走查备注` 字段，但**档位永远来自标注人自己** ✓ ✓。

## 多批次复用（2026-12-15 夜加）✓✓

同一份模板现在能生成**任意批次**的标注工具（50 组锚定集 / 81 组留出集）✓✓：

```bash
# 留出集 81 组 ⇒ **盲标到骨头里**（--no-review ⇒ 连走查开关都没有）
.venv/Scripts/python.exe exp/make_label_tool.py \\
    --manifest exp/samples/manifest_holdout81.json \\
    --out exp/label_tool/holdout81.html \\
    --title "留出集标注工具 · 81 组" \\
    --storage-key aijm_holdout81_labels_v1 \\
    --export-name holdout81_human_side.json \\
    --annotator "标注员" --no-review
```

⚠️ **`--no-review` ⇒ 连判定包都不载入** ✓✓ ——
**产品侧的分数/档位绝不能进标注员手上的文件** ✓✓（盲标红线）⇒
`--no-review` 时**直接不读 `--pack`** ⇒ 文件里只有 JD 与简历原文 ✓✓。

⚠️ **storage key 必须按批次分开** ✓✓ ——
`file://` 的 localStorage 在同一浏览器里是**共享的** ⇒ 共用 key 会让两个工具互相看到对方的进度 ⇒
进度条与「已标 N 组」会算错 ⇒ 所以默认 key 带批次名，生成时务必显式传 ✓✓。

## 导出 ✓ ✓

导出的 JSON 与 `exp/labels/anchor50_model_side.json` **同格式** ✓ ✓
⇒ 拿来当 `--labels-b` 就能算**双人一致率** ✓ ✓。

## 用法 ✓ ✓

```bash
.venv/Scripts/python.exe exp/make_label_tool.py \\
    --manifest exp/samples/manifest_anchor50.json \\
    --out exp/label_tool/anchor50.html
```

⚠️ **不带 `--pack` 时走查模式是空的** ✓ ✓ ——
没有判定包就只看得到 JD 与简历 ✓ ✓（盲标够用了 ✓ ✓）。
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

HERE = Path(__file__).parent

HTML_TEMPLATE = r"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>__TITLE__</title>
<style>
  :root {
    --bg: #0f1115; --panel: #161a22; --line: #262c38; --fg: #e6e9ef;
    --dim: #9aa4b8; --accent: #6ea8fe; --warn: #ffb86b; --ok: #7ee787;
  }
  * { box-sizing: border-box; }
  body { margin: 0; background: var(--bg); color: var(--fg);
         font: 14px/1.6 -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif; }
  header { position: sticky; top: 0; z-index: 5; background: rgba(15,17,21,.96);
           border-bottom: 1px solid var(--line); padding: 10px 18px;
           display: flex; gap: 18px; align-items: center; flex-wrap: wrap; }
  header h1 { font-size: 15px; margin: 0; font-weight: 600; }
  .grow { flex: 1; }
  button { background: var(--panel); color: var(--fg); border: 1px solid var(--line);
           border-radius: 6px; padding: 6px 12px; cursor: pointer; font-size: 13px; }
  button:hover { border-color: var(--accent); }
  button.primary { background: #1c4ed8; border-color: #1c4ed8; }
  select, textarea, input { background: #0c0e13; color: var(--fg);
           border: 1px solid var(--line); border-radius: 6px; padding: 6px 8px;
           font: inherit; }
  .layout { display: grid; grid-template-columns: 1fr 1fr 380px; gap: 14px;
            padding: 14px 18px 60px; align-items: start; }
  .col { min-width: 0; }
  .card { background: var(--panel); border: 1px solid var(--line);
          border-radius: 10px; padding: 12px 14px; margin-bottom: 12px; }
  .card h2 { font-size: 13px; margin: 0 0 8px; color: var(--dim);
             text-transform: uppercase; letter-spacing: .06em; }
  pre { white-space: pre-wrap; word-break: break-word; margin: 0;
        font: 13px/1.65 "Cascadia Mono", Consolas, "Microsoft YaHei", monospace; }
  .req { border-top: 1px solid var(--line); padding: 8px 0; }
  .req:first-child { border-top: 0; }
  .req .t { font-size: 13px; }
  .req .m { color: var(--dim); font-size: 12px; margin-top: 4px; }
  .tag { display: inline-block; padding: 1px 7px; border-radius: 999px;
         font-size: 11px; border: 1px solid var(--line); margin-right: 6px; }
  .s3 { color: var(--ok); border-color: #2c5c39; }
  .s2 { color: var(--warn); border-color: #6b4a1c; }
  .s1 { color: var(--dim); }
  .band { font-weight: 600; }
  .b3 { color: #7ee787; } .b2 { color: #ffd479; } .b1 { color: #9aa4b8; }
  .b0 { color: #ff7b72; }
  .hint { color: var(--dim); font-size: 12px; }
  .saved { color: var(--ok); font-size: 12px; }
  .idx { font-variant-numeric: tabular-nums; color: var(--dim); }
  .bar { height: 8px; border-radius: 4px; background: #22272e; margin-top:10px; overflow:hidden; }
  .bar > div { height: 100%; width: 0; background: var(--ok); transition: width .15s; }
  kbd { background: #22272e; border: 1px solid #30363d; border-radius: 3px;
        padding: 0 4px; font-family: ui-monospace, monospace; font-size: 11px; }
</style>
</head>
<body>
<header>
  <h1>__TITLE__ · <span id="cnt"></span></h1>
  <label class="hint">当前组
    <select id="picker" onchange="go(Number(this.value))"></select>
  </label>
  __REVIEW_TOGGLE__
  <div class="grow"></div>
  <span id="saved" class="saved"></span>
  <button onclick="prev()">← 上一组</button>
  <button onclick="next()">下一组 →</button>
  <button onclick="nextUnlabelled()" title="跳到下一组还没标的">下一个未标 ⏭</button>
  <button class="primary" onclick="exportJson()">导出 JSON</button>
</header>

<div class="layout">
  <div class="col"><div class="card"><h2>岗位描述 JD</h2><pre id="jd"></pre></div></div>
  <div class="col"><div class="card"><h2>简历</h2><pre id="cv"></pre></div></div>
  <div class="col">
    <div class="card">
      <h2>你的标注</h2>
      <div class="hint" style="margin-bottom:8px">
        优秀＝核心要求几乎逐条被证明且有量化成果；<br>
        良好＝大部分被证明，缺口是深度或加分项；<br>
        一般＝核心栈有重叠但关键项缺失；<br>
        不匹配＝核心栈基本不重叠。
      </div>
      <select id="band" onchange="mark()" style="width:100%;margin-bottom:8px">
        <option value="">— 选一个 —</option>
        <option value="优秀">优秀</option>
        <option value="良好">良好</option>
        <option value="一般">一般</option>
        <option value="不匹配">不匹配</option>
      </select>
      <select id="conf" onchange="mark()" style="width:100%;margin-bottom:8px">
        <option value="high">把握：高</option>
        <option value="medium">把握：中</option>
        <option value="low">把握：低</option>
      </select>
      <textarea id="why" rows="4" style="width:100%"
        placeholder="一句话理由（给这组档位找个理由）" oninput="mark()"></textarea>
      <label class="hint" style="display:block;margin-top:8px">
        <input type="checkbox" id="seen" onchange="mark()">
        <b>这组我见过产品分数/档位/逐条判定</b>（如实勾 ⇒ 勾了的组退出「纯盲子集」）✓ ✓
      </label>
      <div class="hint" style="margin-top:8px">
        标注<b>自动存本地</b>（localStorage）⇒ 关掉页面也不会丢 ✓
      </div>
      <div class="bar"><div id="barfill"></div></div>
      <div class="hint" style="margin-top:8px">
        <b>键盘</b>：<kbd>1</kbd>优秀 <kbd>2</kbd>良好 <kbd>3</kbd>一般 <kbd>4</kbd>不匹配
        · <kbd>←</kbd><kbd>→</kbd>切组 · <kbd>N</kbd>下一个未标 ✓ ✓<br>
        ⚠️ 光标在输入框里时快捷键不生效（免得打字打错档位）✓ ✓
      </div>
    </div>
    <div class="card" id="reviewBox" style="display:none">
      <h2>走查 · 产品的逐条判定</h2>
      <div id="rows"></div>
    </div>
  </div>
</div>

<script>
const DATA = __DATA__;
const KEY = "__STORAGE_KEY__";
let store = {};
try { store = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { store = {}; }
let cur = 0;

const $ = (id) => document.getElementById(id);
const picker = $("picker");
DATA.groups.forEach((g, i) => {
  const o = document.createElement("option");
  o.value = i; o.textContent = `${i + 1}. ${g.name}`;
  picker.appendChild(o);
});

function mark() {
  const g = DATA.groups[cur];
  store[g.name] = {
    band: $("band").value,
    level: { "优秀": 3, "良好": 2, "一般": 1, "不匹配": 0 }[$("band").value] ?? null,
    confidence: $("conf").value,
    why: $("why").value,
    seen_score: !!($("seen") && $("seen").checked),
  };
  localStorage.setItem(KEY, JSON.stringify(store));
  updateCount();
  $("saved").textContent = "已存 ✓";
  setTimeout(() => { $("saved").textContent = ""; }, 1200);
}

function go(i) {
  cur = Math.max(0, Math.min(DATA.groups.length - 1, i));
  picker.value = cur;
  const g = DATA.groups[cur];
  $("jd").textContent = g.jd;
  $("cv").textContent = g.resume;
  const s = store[g.name] || {};
  $("band").value = s.band || "";
  $("conf").value = s.confidence || "high";
  $("why").value = s.why || "";
  if ($("seen")) $("seen").checked = !!s.seen_score;
  updateCount();
  render();
}

function doneCount() {
  return Object.values(store).filter((v) => v.band).length;
}

function updateCount() {
  const n = DATA.groups.length;
  const done = doneCount();
  $("cnt").textContent = `${n} 组 · 已标 ${done}`;
  $("barfill").style.width = (done / n * 100).toFixed(1) + "%";
}

function prev() { go(cur - 1); }
function next() { go(cur + 1); }

/** 跳到**下一组还没标的** ✓ ✓ —— 标完就往前挪 ⇒ 最省时间 ✓ ✓ */
function nextUnlabelled() {
  for (let k = 1; k <= DATA.groups.length; k++) {
    const i = (cur + k) % DATA.groups.length;
    if (!((store[DATA.groups[i].name] || {}).band)) { go(i); return; }
  }
  alert("50 组全标完了 ✓ ⇒ 点右上角「导出 JSON」交回即可 ✓ ✓");
}

document.addEventListener("keydown", (e) => {
  const tag = (e.target.tagName || "").toLowerCase();
  if (tag === "input" || tag === "textarea" || tag === "select") return;
  const map = { "1": "优秀", "2": "良好", "3": "一般", "4": "不匹配" };
  if (map[e.key]) {
    $("band").value = map[e.key];
    mark();
    e.preventDefault();
    return;
  }
  if (e.key === "ArrowRight") { next(); e.preventDefault(); return; }
  if (e.key === "ArrowLeft") { prev(); e.preventDefault(); return; }
  if (e.key === "n" || e.key === "N") { nextUnlabelled(); e.preventDefault(); }
});

function render() {
  const box0 = $("reviewBox");
  const on = !!($("review") && $("review").checked);
  if (box0) box0.style.display = on ? "" : "none";
  if (on) {
    // 走查模式把产品判定摆在眼前 ⇒ 这组天然「见过产品侧」⇒ 如实记上 ✓ ✓
    // （否则导出的 seen_score 全是 false ⇒ 「纯盲子集占比」被灌水 ⇒ 判据失真 ✓ ✗）
    const g0 = DATA.groups[cur];
    const s0 = store[g0.name] || {};
    if (!s0.seen_score) {
      s0.seen_score = true;
      store[g0.name] = s0;
      localStorage.setItem(KEY, JSON.stringify(store));
      if ($("seen")) $("seen").checked = true;
    }
  }
  if (!on) return;
  const g = DATA.groups[cur];
  const rows = (g.judgements || []);
  const box = $("rows");
  if (!rows.length) {
    box.innerHTML = '<div class="hint">这组没有判定包（未出分或没跑）⇒ 没东西可走查。</div>';
    return;
  }
  box.innerHTML = rows.map((r) => {
    const cls = r.state === "满足" ? "s3" : (r.state === "部分满足" ? "s2" : "s1");
    const cites = (r.cited || []).map((c) =>
      `<div class="m">· ${c.quote || ""}</div>`).join("");
    const flags = [];
    if (r.conflict) flags.push("冲突");
    if (r.gate_state && r.gate_state !== "通过") flags.push(r.gate_state);
    return `<div class="req">
      <div class="t"><span class="tag ${cls}">${r.state}</span>
        <span class="tag">${r.score ?? "—"} 分</span>
        ${flags.map((f) => `<span class="tag s2">${f}</span>`).join("")}
        ${r.text || ""}</div>
      ${r.reason ? `<div class="m">理由：${r.reason}</div>` : ""}
      ${r.missing ? `<div class="m">缺：${r.missing}</div>` : ""}
      ${cites}
    </div>`;
  }).join("");
}

function exportJson() {
  const labels = DATA.groups.map((g) => {
    const s = store[g.name] || {};
    return {
      name: g.name,
      band: s.band || "",
      level: s.level ?? null,
      confidence: s.confidence || "high",
      seen_score: !!(s.seen_score || s.seen),
      why: s.why || "",
    };
  });
  const missing = labels.filter((l) => !l.band).length;
  const out = {
    说明: "__EXPORT_DESC__",
    标注者: "__ANNOTATOR__",
    标注口径: {
      优秀: "核心要求几乎逐条被证明，且有可量化成果",
      良好: "核心要求大部分被证明，缺口是深度、加分项或边缘项",
      一般: "只有部分要求被证明，核心栈有重叠但关键项缺失",
      不匹配: "核心栈基本不重叠",
    },
    盲法说明: "「见过产品侧」按每组如实勾选；勾 true 的组不计入「纯盲子集」。",
    未标注组数: missing,
    labels: labels,
  };
  const blob = new Blob([JSON.stringify(out, null, 2)], { type: "application/json" });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = "__EXPORT_NAME__";
  a.click();
  if (missing) alert(`还有 ${missing} 组没标档位 ⇒ 导出的文件里它们是空的。`);
}

go(0);
</script>
</body>
</html>
"""


def _safe(name: str) -> str:
    return "".join(("-" if ch in '/\\:*?"<>|' else ch) for ch in name).strip(". ")


def main() -> None:
    ap = argparse.ArgumentParser(description="生成锚定集标注工具")
    ap.add_argument("--manifest",
                    default=str(HERE / "samples" / "manifest_anchor50.json"))
    ap.add_argument("--pack", default="",
                    help="判定包 JSON（走查模式用）⇒ **不给就自动找 exp/packs/ 下最新的那个** ✓ ✓")
    ap.add_argument("--out", default=str(HERE / "label_tool" / "anchor50.html"))
    ap.add_argument("--title", default="锚定集标注工具 · 50 组",
                    help="页面标题（按批次改）✓ ✓")
    ap.add_argument("--storage-key", default="aijm_anchor50_labels_v1",
                    help="localStorage 的键 ⇒ **批次之间必须不同**（否则进度互相污染）✓ ✓")
    ap.add_argument("--export-name", default="anchor50_human_side.json",
                    help="导出文件名 ✓ ✓")
    ap.add_argument("--annotator", default="主理人",
                    help="导出文件里的「标注者」字段 ✓ ✓")
    ap.add_argument("--export-desc", default="主理人侧的独立标注（U1）⇒ 与模型侧那份算双人一致率。",
                    help="导出文件里的「说明」字段 ✓ ✓")
    ap.add_argument("--no-review", action="store_true",
                    help="**盲标到骨头里**：去掉走查开关，且**不载入任何判定包** ⇒ "
                         "产品侧数据绝不进这个文件 ✓ ✓（留出集必须用这个）✓ ✓")
    args = ap.parse_args()

    manifest_path = Path(args.manifest)
    manifest = json.load(open(manifest_path, encoding="utf-8"))
    manifest_dir = manifest_path.parent

    # ⚠️ **默认自动带上判定包** ✓ ✓ ——
    # 漏了 ⇒ 走查模式就空了 ⇒ 主理人 U2 打开一看没东西 ✓ ✗
    pack_path = args.pack
    if args.no_review:
        pack_path = ""          # ⚠️ **盲标批次 ⇒ 连判定包都不读** ✓✓
        print("⇒ --no-review ⇒ **判定包不载入** ⇒ 文件里只有 JD 与简历原文 ✓✓")
    elif not pack_path:
        # ⚠️ **只认「判定包_*.json」** ✓ ✓ ——
        # 以前是 `glob("*.json")` 取最后一个 ⇒ ⇒ 目录里**放任何一个别的 json**
        # （例如走查体检结果）⇒ ⇒ 就会被当成判定包 ⇒ ⇒ 工具直接崩 ✗✗
        # ⇒ ⇒ **按名字前缀认**，别按扩展名认** ✓ ✓
        packs = sorted((HERE / "packs").glob("判定包_*.json"))
        if packs:
            pack_path = str(packs[-1])
            print(f"⚠️ 没给 --pack ⇒ 自动用最新的判定包：{Path(pack_path).name} ✓ ✓")
        else:
            print("⚠️ **exp/packs/ 下没有判定包** ⇒ 走查模式会是空的 ✓ ✗")
    args.pack = pack_path

    pack_map: Dict[str, Dict[str, Any]] = {}
    if args.pack and os.path.exists(args.pack):
        for g in json.load(open(args.pack, encoding="utf-8")):
            pack_map[g["name"]] = g
        print(f"判定包已载入：{len(pack_map)} 组")

    groups: List[Dict[str, Any]] = []
    for it in manifest["inputs"]:
        name = it["name"]
        jd = (manifest_dir / it["jd"]).resolve().read_text(encoding="utf-8")
        cv = (manifest_dir / it["resume"]).resolve().read_text(encoding="utf-8")
        g: Dict[str, Any] = {"name": name, "jd": jd, "resume": cv,
                             "judgements": []}
        pk = pack_map.get(name)
        if pk:
            g["judgements"] = [
                {
                    "req_code": r["req_code"],
                    "text": r["text"],
                    "state": r["state"],
                    "score": r["score"],
                    "reason": r["reason"],
                    "missing": r.get("missing", ""),
                    "conflict": r.get("conflict", False),
                    "gate_state": r.get("gate_state"),
                    "cited": [{"quote": c["quote"]} for c in r.get("cited", [])],
                }
                for r in pk.get("rows", [])
            ]
        groups.append(g)

    html = HTML_TEMPLATE.replace("__DATA__", json.dumps(
        {"groups": groups}, ensure_ascii=False))
    html = html.replace("__TITLE__", args.title)
    html = html.replace("__STORAGE_KEY__", args.storage_key)
    html = html.replace("__EXPORT_NAME__", args.export_name)
    html = html.replace("__EXPORT_DESC__", args.export_desc)
    html = html.replace("__ANNOTATOR__", args.annotator)
    html = html.replace("__REVIEW_TOGGLE__", "" if args.no_review else
                         '<label class="hint"><input type="checkbox" id="review" '
                         'onchange="render()">走查模式（展开产品判定）</label>')
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    print(f"已写出: {out}（{len(groups)} 组，"
          f"{sum(1 for g in groups if g['judgements'])} 组带走查数据）")


if __name__ == "__main__":
    main()
