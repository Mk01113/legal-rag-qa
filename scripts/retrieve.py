#!/usr/bin/env python3
"""用向量索引做检索，产出 predictions JSONL（只含检索结果）。

用法:
    python scripts/retrieve.py --eval data/eval/sample.jsonl \
                               --index data/index --k 10 \
                               --out data/eval/pred_retrieval.jsonl

产出的文件可直接喂给 eval.py --retrieval-only 计算 Recall / MRR。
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
    parser = argparse.ArgumentParser(description="向量检索")
    parser.add_argument("--eval", default="data/eval/sample.jsonl", help="查询集")
    parser.add_argument("--index", default="data/index", help="索引目录")
    parser.add_argument("--model", default="BAAI/bge-small-zh-v1.5")
    parser.add_argument(
        "--query-field",
        default="question",
        help="用哪个字段做查询；改写版传 rewritten_query",
    )
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--out", default="data/eval/pred_retrieval.jsonl")
    args = parser.parse_args()

    index_dir = Path(args.index)
    emb_path = index_dir / "embeddings.npy"
    ids_path = index_dir / "doc_ids.json"
    if not emb_path.exists() or not ids_path.exists():
        raise SystemExit(f"[错误] 索引不存在: {index_dir}，先跑 scripts/build_index.py")

    embeddings = np.load(emb_path)
    doc_ids = json.loads(ids_path.read_text(encoding="utf-8"))
    if len(doc_ids) != embeddings.shape[0]:
        raise SystemExit("[错误] doc_ids 数量与向量行数不一致，索引可能损坏")

    queries = load_jsonl(Path(args.eval))

    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(args.model)
    query_texts = [q.get(args.query_field) or q["question"] for q in queries]
    q_emb = model.encode(
        query_texts,
        normalize_embeddings=True,
        convert_to_numpy=True,
    )

    # 向量已归一化，点积即余弦相似度
    scores = q_emb @ embeddings.T

    k = min(args.k, len(doc_ids))
    top_idx = np.argsort(-scores, axis=1)[:, :k]

    out_rows = []
    for qi, (row, idxs) in enumerate(zip(queries, top_idx)):
        out_rows.append(
            {
                "id": row["id"],
                "retrieved_doc_ids": [doc_ids[i] for i in idxs],
                # 分数要取「该 query 所在行」，之前误用了行内序号 vi，导致显示错位
                "scores": [round(float(scores[qi, i]), 4) for i in idxs],
            }
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for row in out_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"已写入 {len(out_rows)} 条检索结果: {out}")


if __name__ == "__main__":
    main()
