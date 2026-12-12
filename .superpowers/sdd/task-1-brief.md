### Task 1: 信号覆盖层（overrides 机制）

**Files:**
- Create: `backend/app/data/tag_signal_overrides.json`
- Modify: `backend/app/data/build_vocabulary.py`
- Test: `backend/tests/test_vocab_signal_overrides.py`

**Interfaces:**
- Produces: `apply_signal_overrides(signals_by_id: Dict[str, List[str]], rows: List[Dict], overrides: Dict[str, List[str]]) -> Tuple[Dict[str, List[str]], List[str]]`（返回 覆盖后的 signals_by_id、未知标签名列表）；`load_signal_overrides(path: str) -> Dict[str, List[str]]`。后续 Task 的重建流程依赖这两个函数。
- 覆盖文件格式：`{"<标签标准名>": ["原子信号1", "原子信号2", ...]}`，**整体替换**该标签派生出的信号。

- [ ] **Step 1: 写失败测试**

先读 `backend/app/models/tag.py:12-27` 与 `build_vocabulary.py:229-293`（`derive_signals` / `derive_aliases`）确认字段名。测试代码（放 `tests/test_vocab_signal_overrides.py`）：

```python
"""tag_signal_overrides 覆盖层：按标签名整体替换派生信号 ✓"""
import json, os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.data.build_vocabulary import apply_signal_overrides, load_signal_overrides


def _rows():
    return [{"id": "13", "name": "Python后端开发", "desc": "使用 Python 进行后端服务开发"},
            {"id": "20", "name": "绩效管理", "desc": "制定绩效指标并组织考核"}]


def test_override_replaces_derived_signals():
    signals = {"13": ["后端服务", "开发"], "20": ["绩效指标", "考核"]}
    overrides = {"Python后端开发": ["Python", "FastAPI", "Django"]}
    out, unknown = apply_signal_overrides(signals, _rows(), overrides)
    assert out["13"] == ["Python", "FastAPI", "Django"]
    assert out["20"] == ["绩效指标", "考核"]          # 未覆盖的不动
    assert unknown == []


def test_unknown_tag_name_is_reported_not_applied():
    signals = {"13": ["后端服务"]}
    out, unknown = apply_signal_overrides(signals, _rows(), {"不存在的标签": ["x"]})
    assert out["13"] == ["后端服务"]
    assert unknown == ["不存在的标签"]


def test_override_signals_are_cleaned():
    signals = {"13": ["后端服务"]}
    out, _ = apply_signal_overrides(signals, _rows(), {"Python后端开发": ["Python", "", "Python", "  "]})
    assert out["13"] == ["Python"]                    # 去空、去重、strip


def test_load_signal_overrides_roundtrip(tmp_path):
    p = tmp_path / "o.json"
    p.write_text(json.dumps({"A": ["a1"]}, ensure_ascii=False), encoding="utf-8")
    assert load_signal_overrides(str(p)) == {"A": ["a1"]}
```

- [ ] **Step 2: 跑测试确认失败**

Run: `.venv/Scripts/python.exe -m pytest tests/test_vocab_signal_overrides.py -q`
Expected: FAIL（`ImportError: cannot import name 'apply_signal_overrides'`）

- [ ] **Step 3: 最小实现**

在 `build_vocabulary.py` 的 `derive_all_signals` 之后追加（模块级函数，约在 `derive_all_signals` 定义之后）：

```python
DEFAULT_OVERRIDES_PATH = os.path.join(
    os.path.dirname(os.path.abspath(__file__)), "tag_signal_overrides.json")


def load_signal_overrides(path: str) -> Dict[str, List[str]]:
    """读覆盖文件；文件不存在 ⇒ 空覆盖（不报错，方便第一次跑）。"""
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        raw = json.load(f)
    out: Dict[str, List[str]] = {}
    for name, sigs in raw.items():
        cleaned: List[str] = []
        for s in sigs:
            s = (s or "").strip()
            if s and s not in cleaned:
                cleaned.append(s)
        if cleaned:
            out[name] = cleaned
    return out


def apply_signal_overrides(
    signals_by_id: Dict[str, List[str]],
    rows: List[Dict],
    overrides: Dict[str, List[str]],
) -> Tuple[Dict[str, List[str]], List[str]]:
    """按**标签标准名**整体替换派生信号；名字对不上的进 unknown 列表（不崩）。"""
    name_to_id = {r["name"]: r["id"] for r in rows}
    unknown: List[str] = []
    for name, sigs in overrides.items():
        tid = name_to_id.get(name)
        if tid is None:
            unknown.append(name)
            continue
        signals_by_id[tid] = list(sigs)
    return signals_by_id, unknown
```

并在 `main()` 里 `signals_by_id, over_general = derive_all_signals(rows)` 之后、写 SQL 之前接入：

```python
    overrides = load_signal_overrides(DEFAULT_OVERRIDES_PATH)
    signals_by_id, unknown_overrides = apply_signal_overrides(
        signals_by_id, rows, overrides)
    if overrides:
        print(f"\n=== 信号覆盖层 ===")
        print(f"  覆盖标签数: {len(overrides) - len(unknown_overrides)}")
        for name in unknown_overrides:
            print(f"  ⚠️ 覆盖文件里的标签名在词表里找不到（没生效）: {name}")
```

同时创建空覆盖文件 `backend/app/data/tag_signal_overrides.json`：

```json
{}
```

- [ ] **Step 4: 跑测试确认通过 + 全量不红**

Run: `.venv/Scripts/python.exe -m pytest tests/test_vocab_signal_overrides.py -q` ⇒ 4 passed
Run: `.venv/Scripts/python.exe -m pytest -q` ⇒ 与基线持平（无 fail）
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add backend/app/data/build_vocabulary.py backend/app/data/tag_signal_overrides.json backend/tests/test_vocab_signal_overrides.py
git diff --cached --name-only | grep -iE "\.env$|\.key|\.pem|shots/|\.png$"   # 必须无输出
git commit -m "feat(词表): 信号覆盖层——按标签名整体替换派生信号（波1 Task1）"
```

---

