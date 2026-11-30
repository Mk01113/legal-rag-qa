#!/usr/bin/env python3
"""从法条批量生成评估集草稿（LLM 生成 + 自动校验，需人工复核）。

用法:
    python scripts/gen_eval_candidates.py --n-per-law 10

输出:
    data/eval/candidates_draft.jsonl

注意:
    这是「草稿」。生成的问题和答案必须人工复核后才能并入正式评估集，
    否则评估集本身就是脏的，指标没有意义。
"""

import argparse
import json
import os
import random
import sys
import time
from pathlib import Path

BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEFAULT_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

SYSTEM_PROMPT = """你是法律问答数据标注员。根据给定的一条法条，生成一条真实用户可能提问的问答对。

要求：
1. 问题必须像普通人在网上求助的口吻，口语化，**不要直接抄条文原话**。
2. 答案必须完全由这条法条支撑，不得使用条文以外的知识，不得编造。
3. difficulty 取 easy / medium / hard 之一，依据普通人理解该问题的难度。
4. question_type 取 single_hop / comparison / numeric 之一（只有单条法条，一般用 single_hop）。
5. requires_decomposition：该问题是否必须先拆成多个子问题才能回答，true/false。

只输出 JSON：
{"question": "...", "answer": "...", "difficulty": "easy", "question_type": "single_hop", "requires_decomposition": false}"""


def load_dotenv(path=".env"):
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def load_jsonl(path: Path):
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for line in f:
            line = line.strip()
            if line:
                rows.append(json.loads(line))
    return rows


def parse_json(text):
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    return json.loads(raw)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(description="批量生成评估集草稿")
    parser.add_argument("--corpus", default="data/corpus/laws_corpus.jsonl")
    parser.add_argument("--n-per-law", type=int, default=10, help="每部法律生成几条")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default="data/eval/candidates_draft.jsonl")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise SystemExit("[错误] 没有 DEEPSEEK_API_KEY")
    try:
        from openai import OpenAI
    except ImportError:
        raise SystemExit("[错误] 未安装 openai")

    random.seed(args.seed)
    corpus = load_jsonl(Path(args.corpus))
    by_law = {}
    for row in corpus:
        by_law.setdefault(row["abbr"], []).append(row)

    # 已存在的评估集 gold，避免重复
    existing_golds = set()
    eval_path = Path("data/eval/sample.jsonl")
    if eval_path.exists():
        for row in load_jsonl(eval_path):
            existing_golds.update(row.get("gold_doc_ids", []))

    client = OpenAI(api_key=api_key, base_url=BASE_URL)
    drafts = []
    counter = 0

    for abbr, pool in by_law.items():
        pool = [r for r in pool if r["doc_id"] not in existing_golds and len(r["text"]) >= 30]
        sample = random.sample(pool, min(args.n_per_law, len(pool)))
        print(f"== {abbr}: 采样 {len(sample)} 条")
        for row in sample:
            counter += 1
            prompt = f"[{row['citation']}]\n{row['text']}"
            obj = None
            for attempt in range(3):
                try:
                    resp = client.chat.completions.create(
                        model=args.model,
                        messages=[
                            {"role": "system", "content": SYSTEM_PROMPT},
                            {"role": "user", "content": prompt},
                        ],
                        temperature=0.7,
                        response_format={"type": "json_object"},
                    )
                    obj = parse_json(resp.choices[0].message.content)
                    break
                except Exception as e:
                    print(f"   [重试 {attempt + 1}/3] {row['doc_id']}: {type(e).__name__}")
                    if attempt == 2:
                        obj = None
                    else:
                        time.sleep(2)

            if not obj or not obj.get("question") or not obj.get("answer"):
                print(f"   [跳过] {row['doc_id']} 生成失败")
                continue

            # 强制 gold 与引用对齐到给定条文，防止模型编造
            drafts.append({
                "id": f"draft-{len(drafts) + 1:04d}",
                "question": obj["question"].strip(),
                "answer": obj["answer"].strip(),
                "citations": [row["citation"]],
                "gold_doc_ids": [row["doc_id"]],
                "difficulty": obj.get("difficulty", "medium"),
                "question_type": obj.get("question_type", "single_hop"),
                "requires_decomposition": bool(obj.get("requires_decomposition", False)),
                "notes": f"LLM 草稿，基于 {row['doc_id']}，需人工复核",
                "source_doc_id": row["doc_id"],
            })
            print(f"   [{counter}] {row['doc_id']} -> {obj['question'][:40]}...")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for row in drafts:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"\n[完成] 草稿 {len(drafts)} 条 -> {out}")
    print("下一步：人工复核，删掉不合格的，改掉答案不准确的，再并入正式评估集")


if __name__ == "__main__":
    main()
