#!/usr/bin/env python3
"""校验评估集 JSONL 的格式与字段完整性。

用法:
    python scripts/check_dataset.py data/eval/sample.jsonl

退出码: 0 = 全部通过, 1 = 存在错误。
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

# 必填字段及其期望类型
REQUIRED = {
    "id": str,
    "question": str,
    "answer": str,
    "citations": list,
    "gold_doc_ids": list,
    "difficulty": str,
    "question_type": str,
    "requires_decomposition": bool,
}

DIFFICULTIES = {"easy", "medium", "hard"}
QUESTION_TYPES = {"single_hop", "multi_hop", "comparison", "numeric"}


def load_jsonl(path: Path):
    rows = []
    # utf-8-sig: 兼容带 BOM 的文件（Windows 下某些编辑器/命令会写 BOM）
    with open(path, encoding="utf-8-sig") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append((lineno, json.loads(line)))
            except json.JSONDecodeError as e:
                raise SystemExit(f"[错误] 第 {lineno} 行不是合法 JSON: {e}")
    return rows


def check(rows):
    errors = []
    ids = Counter()
    difficulties = Counter()
    types = Counter()
    needs_decomp = 0

    for lineno, obj in rows:
        if not isinstance(obj, dict):
            errors.append(f"第 {lineno} 行: 顶层必须是 JSON 对象")
            continue

        for field, expected in REQUIRED.items():
            if field not in obj:
                errors.append(f"第 {lineno} 行: 缺少字段 `{field}`")
                continue
            value = obj[field]
            # bool 是 int 的子类，单独处理，避免 True 被当成合法 id
            if expected is bool:
                if not isinstance(value, bool):
                    errors.append(f"第 {lineno} 行: `{field}` 应为 bool，实际是 {type(value).__name__}")
            elif not isinstance(value, expected):
                errors.append(
                    f"第 {lineno} 行: `{field}` 应为 {expected.__name__}，实际是 {type(value).__name__}"
                )

        # 字符串字段不能是空白
        for field in ("id", "question", "answer"):
            v = obj.get(field)
            if isinstance(v, str) and not v.strip():
                errors.append(f"第 {lineno} 行: `{field}` 不能为空")

        # 列表字段不能是空列表
        for field in ("citations", "gold_doc_ids"):
            v = obj.get(field)
            if isinstance(v, list) and len(v) == 0:
                errors.append(f"第 {lineno} 行: `{field}` 不能是空列表")

        if isinstance(obj.get("difficulty"), str):
            if obj["difficulty"] not in DIFFICULTIES:
                errors.append(
                    f"第 {lineno} 行: `difficulty` 非法值 {obj['difficulty']!r}，应为 {sorted(DIFFICULTIES)}"
                )
            else:
                difficulties[obj["difficulty"]] += 1

        if isinstance(obj.get("question_type"), str):
            if obj["question_type"] not in QUESTION_TYPES:
                errors.append(
                    f"第 {lineno} 行: `question_type` 非法值 {obj['question_type']!r}，应为 {sorted(QUESTION_TYPES)}"
                )
            else:
                types[obj["question_type"]] += 1

        if isinstance(obj.get("requires_decomposition"), bool) and obj["requires_decomposition"]:
            needs_decomp += 1

        if isinstance(obj.get("id"), str):
            ids[obj["id"]] += 1

    for id_, count in ids.items():
        if count > 1:
            errors.append(f"`id` 重复 {count} 次: {id_}")

    return errors, difficulties, types, needs_decomp


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(description="校验评估集 JSONL")
    parser.add_argument("path", help="评估集文件路径")
    args = parser.parse_args()

    path = Path(args.path)
    if not path.exists():
        raise SystemExit(f"[错误] 文件不存在: {path}")

    rows = load_jsonl(path)
    if not rows:
        raise SystemExit("[错误] 文件里没有任何数据行")

    errors, difficulties, types, needs_decomp = check(rows)
    total = len(rows)

    print(f"文件: {path}")
    print(f"总行数: {total}")
    print()

    def dist(counter, title):
        print(title)
        for key, count in counter.most_common():
            print(f"  {key:<12} {count:>4}  ({count / total:.0%})")
        print()

    dist(difficulties, "难度分布:")
    dist(types, "题型分布:")
    print(f"需要拆解: {needs_decomp} 条 ({needs_decomp / total:.0%})")
    print()

    if errors:
        print(f"[失败] 发现 {len(errors)} 处问题:")
        for e in errors:
            print(f"  - {e}")
        sys.exit(1)

    print("[通过] 所有字段校验通过")


if __name__ == "__main__":
    main()
