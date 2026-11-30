#!/usr/bin/env python3
"""把法规语料编码成向量索引（numpy 版，无需 FAISS）。

用法:
    python scripts/build_index.py --corpus data/corpus/sample_corpus.jsonl

国内网络提示:
    $env:HF_ENDPOINT="https://hf-mirror.com"   # 下载模型前设置
    $env:HF_HOME="<项目>/.hf-cache"            # 避免写到 C:/Users/<你>/.cache（可能无权限）

输出:
    data/index/embeddings.npy   归一化后的向量矩阵 (N, D)
    data/index/doc_ids.json     与行序一一对应的 doc_id 列表
"""

import argparse
import json
from pathlib import Path

import numpy as np


def load_corpus(path: Path):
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

    seen = set()
    for i, row in enumerate(rows, 1):
        for field in ("doc_id", "text"):
            if not row.get(field):
                raise SystemExit(f"[错误] 第 {i} 条缺少字段 {field}")
        if row["doc_id"] in seen:
            raise SystemExit(f"[错误] doc_id 重复: {row['doc_id']}")
        seen.add(row["doc_id"])
    return rows


def main():
    parser = argparse.ArgumentParser(description="构建法规向量索引")
    parser.add_argument("--corpus", default="data/corpus/sample_corpus.jsonl")
    parser.add_argument("--model", default="BAAI/bge-small-zh-v1.5")
    parser.add_argument("--out", default="data/index")
    parser.add_argument("--batch-size", type=int, default=32)
    args = parser.parse_args()

    corpus = load_corpus(Path(args.corpus))
    doc_ids = [r["doc_id"] for r in corpus]
    # 拼接条文名 + 正文，检索时既能匹配法名也能匹配内容
    texts = [f"{r.get('citation', '')}。{r['text']}" for r in corpus]

    print(f"语料 {len(texts)} 条，模型 {args.model}")

    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(args.model)
    emb = model.encode(
        texts,
        batch_size=args.batch_size,
        normalize_embeddings=True,
        show_progress_bar=True,
        convert_to_numpy=True,
    )

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    np.save(out / "embeddings.npy", emb)
    (out / "doc_ids.json").write_text(
        json.dumps(doc_ids, ensure_ascii=False, indent=2), encoding="utf-8"
    )

    print(f"已保存: {out / 'embeddings.npy'}  shape={emb.shape}")
    print(f"已保存: {out / 'doc_ids.json'}")


if __name__ == "__main__":
    main()
