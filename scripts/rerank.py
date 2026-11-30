#!/usr/bin/env python3
"""Reranker：对检索候选做 cross-encoder 精排。

用法:
    # 1. 先用混合检索多召回一些候选
    python scripts/retrieve_hybrid.py --k 20 --alpha 0.5 \
        --out data/eval/candidates.jsonl

    # 2. 精排到 top-5
    python scripts/rerank.py --candidates data/eval/candidates.jsonl \
        --eval data/eval/sample.jsonl --corpus data/corpus/laws_corpus.jsonl \
        --top-k 5 --out data/eval/pred_reranked.jsonl

说明:
    cross-encoder 逐对计算 (query, doc) 相关性，比向量点积准，但更慢。
"""

import argparse
import json
from pathlib import Path

import numpy as np


def load_jsonl(path: Path):
    rows = []
    with open(path, encoding="utf-8-sig") as f:
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise SystemExit(f"[错误] {path} 第 {lineno} 行不是合法 JSON: {e}")
    return rows


def main():
    parser = argparse.ArgumentParser(description="Cross-encoder 精排")
    parser.add_argument("--candidates", default="data/eval/candidates.jsonl")
    parser.add_argument("--eval", default="data/eval/sample.jsonl", help="取原问题做 query")
    parser.add_argument("--corpus", default="data/corpus/laws_corpus.jsonl")
    parser.add_argument("--query-field", default="question")
    parser.add_argument("--model", default="BAAI/bge-reranker-base")
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--out", default="data/eval/pred_reranked.jsonl")
    args = parser.parse_args()

    corpus = {row["doc_id"]: row for row in load_jsonl(Path(args.corpus))}
    questions = {row["id"]: row for row in load_jsonl(Path(args.eval))}
    candidates = load_jsonl(Path(args.candidates))

    from sentence_transformers import CrossEncoder

    print(f"加载 reranker: {args.model} ...")
    model = CrossEncoder(args.model, max_length=512)

    out_rows = []
    for i, cand in enumerate(candidates, 1):
        qrow = questions.get(cand["id"], {})
        query = qrow.get(args.query_field) or qrow.get("question") or ""
        doc_ids = cand.get("retrieved_doc_ids", [])[:20]
        docs = [corpus[d] for d in doc_ids if d in corpus]
        ids = [d for d in doc_ids if d in corpus]

        if not docs:
            out_rows.append({"id": cand["id"], "retrieved_doc_ids": []})
            continue

        pairs = [(query, f"{d.get('citation', '')}。{d['text']}") for d in docs]
        scores = model.predict(pairs, show_progress_bar=False)
        order = np.argsort(-scores)[: args.top_k]

        out_rows.append(
            {
                "id": cand["id"],
                "retrieved_doc_ids": [ids[j] for j in order],
                "scores": [round(float(scores[j]), 4) for j in order],
            }
        )
        print(f"[{i}/{len(candidates)}] {cand['id']} 候选 {len(docs)} -> top{len(order)}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for row in out_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"\n[完成] {len(out_rows)} 条 -> {out}")


if __name__ == "__main__":
    main()
