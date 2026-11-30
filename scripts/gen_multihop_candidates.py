#!/usr/bin/env python3
"""基于「相关条文对」生成多跳 / 对比题草稿。

单条文生成出来的几乎全是 single_hop，评估会虚高。这里用我预先选定的
相关条文对，让 LLM 生成需要综合两条才能回答的问题。

用法:
    python scripts/gen_multihop_candidates.py

输出:
    data/eval/candidates_multihop.jsonl
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEFAULT_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

# 预先选定的相关条文对（同一主题，适合做对比/复合题）
PAIRS = [
    (("ldht", 37), ("ldht", 38), "comparison"),
    (("ldht", 39), ("ldht", 40), "comparison"),
    (("ldht", 46), ("ldht", 47), "multi_hop"),
    (("ldht", 44), ("ldht", 46), "multi_hop"),
    (("ldht", 19), ("ldht", 20), "comparison"),
    (("ldht", 23), ("ldht", 24), "multi_hop"),
    (("ldf", 41), ("ldf", 44), "multi_hop"),
    (("shbz", 58), ("shbz", 60), "multi_hop"),
    (("mfd", 188), ("mfd", 192), "multi_hop"),
    (("ldht", 10), ("ldht", 82), "multi_hop"),
]

SYSTEM_PROMPT = """你是法律问答数据标注员。根据给定的两条法条，生成一条真实用户可能问的问题，问题的回答需要综合这两条法条。

要求：
1. 问题必须口语化，像普通人在网上求助，不要抄条文原话。
2. 答案必须完全由这两条法条支撑，不得使用条文以外的知识。
3. 如果是 comparison 类型，问题要体现「两者有什么区别」；如果是 multi_hop，问题要体现「先问 A 再问 B」。
4. 只输出 JSON：
{"question": "...", "answer": "...", "difficulty": "medium", "requires_decomposition": true}"""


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

    parser = argparse.ArgumentParser(description="生成多跳/对比题草稿")
    parser.add_argument("--corpus", default="data/corpus/laws_corpus.jsonl")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--out", default="data/eval/candidates_multihop.jsonl")
    args = parser.parse_args()

    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise SystemExit("[错误] 没有 DEEPSEEK_API_KEY")
    try:
        from openai import OpenAI
    except ImportError:
        raise SystemExit("[错误] 未安装 openai")

    corpus = {row["doc_id"]: row for row in load_jsonl(Path(args.corpus))}
    client = OpenAI(api_key=api_key, base_url=BASE_URL)
    drafts = []

    for (law_a, no_a), (law_b, no_b), qtype in PAIRS:
        id_a, id_b = f"doc_{law_a}_{no_a}", f"doc_{law_b}_{no_b}"
        doc_a, doc_b = corpus.get(id_a), corpus.get(id_b)
        if not doc_a or not doc_b:
            print(f"[跳过] 找不到条文 {id_a} / {id_b}")
            continue

        prompt = (
            f"【条文一】[{doc_a['citation']}]\n{doc_a['text']}\n\n"
            f"【条文二】[{doc_b['citation']}]\n{doc_b['text']}"
        )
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
                print(f"[重试 {attempt + 1}/3] {id_a}+{id_b}: {type(e).__name__}")
                if attempt == 2:
                    obj = None
                else:
                    time.sleep(2)

        if not obj or not obj.get("question") or not obj.get("answer"):
            print(f"[跳过] {id_a}+{id_b} 生成失败")
            continue

        drafts.append({
            "id": f"multihop-{len(drafts) + 1:04d}",
            "question": obj["question"].strip(),
            "answer": obj["answer"].strip(),
            "citations": [doc_a["citation"], doc_b["citation"]],
            "gold_doc_ids": [id_a, id_b],
            "difficulty": obj.get("difficulty", "hard"),
            "question_type": qtype,
            "requires_decomposition": bool(obj.get("requires_decomposition", True)),
            "notes": f"LLM 草稿，基于 {id_a} + {id_b}，需人工复核",
            "source_doc_ids": [id_a, id_b],
        })
        print(f"[{len(drafts)}] {qtype} {id_a}+{id_b} -> {obj['question'][:40]}...")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for row in drafts:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"\n[完成] 多跳草稿 {len(drafts)} 条 -> {out}")


if __name__ == "__main__":
    main()
