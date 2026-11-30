#!/usr/bin/env python3
"""混合检索：向量相似度 + BM25 关键词，两路归一化后加权融合。

为什么混合：
    纯向量对「口语 vs 法律术语」的语义鸿沟处理不好（如「空白合同」召不回
    「未载明必备条款」）；BM25 对关键词字面匹配更稳。两者互补。

实现说明：
    不依赖 jieba/rank_bm25（在 Python 3.12 上编译失败），改用
    字符 bigram 分词 + 自实现 BM25，零额外依赖。

用法:
    python scripts/retrieve_hybrid.py --eval data/eval/queries_rewritten.jsonl \
        --query-field rewritten_query --k 10 --alpha 0.5 \
        --out data/eval/pred_retrieval_hybrid.jsonl

alpha: 向量分数权重。0 = 纯 BM25，1 = 纯向量，0.5 = 各半。
"""

import argparse
import json
import math
import re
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


def tokenize(text: str):
    """中文按字符 bigram，英文/数字按词。"""
    text = text or ""
    text = re.sub(r"[^\u4e00-\u9fa5A-Za-z0-9]", " ", text)
    tokens = []
    for chunk in text.split():
        if re.fullmatch(r"[A-Za-z0-9]+", chunk):
            tokens.append(chunk.lower())
        elif len(chunk) == 1:
            tokens.append(chunk)
        else:
            tokens.extend(chunk[i : i + 2] for i in range(len(chunk) - 1))
    return tokens


class BM25:
    def __init__(self, corpus_tokens, k1=1.5, b=0.75):
        self.k1 = k1
        self.b = b
        self.N = len(corpus_tokens)
        self.avgdl = sum(len(d) for d in corpus_tokens) / max(1, self.N)
        self.df = {}
        self.tf = []
        for doc in corpus_tokens:
            counts = {}
            for t in doc:
                counts[t] = counts.get(t, 0) + 1
            self.tf.append(counts)
            for t in counts:
                self.df[t] = self.df.get(t, 0) + 1

    def get_scores(self, query_tokens):
        scores = []
        for counts in self.tf:
            dl = sum(counts.values())
            norm = self.k1 * (1 - self.b + self.b * dl / self.avgdl) if self.avgdl else 0
            s = 0.0
            for t in query_tokens:
                n = self.df.get(t)
                if not n:
                    continue
                idf = math.log((self.N - n + 0.5) / (n + 0.5) + 1)
                f = counts.get(t, 0)
                if f:
                    s += idf * (f * (self.k1 + 1)) / (f + norm)
            scores.append(s)
        return np.array(scores, dtype=float)


def normalize(scores: np.ndarray) -> np.ndarray:
    mn, mx = float(scores.min()), float(scores.max())
    if mx - mn < 1e-9:
        return np.zeros_like(scores)
    return (scores - mn) / (mx - mn)


def main():
    parser = argparse.ArgumentParser(description="混合检索（向量 + BM25）")
    parser.add_argument("--eval", default="data/eval/queries_rewritten.jsonl")
    parser.add_argument("--query-field", default="rewritten_query")
    parser.add_argument("--corpus", default="data/corpus/laws_corpus.jsonl")
    parser.add_argument("--index", default="data/index")
    parser.add_argument("--model", default="BAAI/bge-small-zh-v1.5")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--alpha", type=float, default=0.5, help="向量权重，0~1")
    parser.add_argument("--out", default="data/eval/pred_retrieval_hybrid.jsonl")
    args = parser.parse_args()

    index_dir = Path(args.index)
    embeddings = np.load(index_dir / "embeddings.npy")
    doc_ids = json.loads((index_dir / "doc_ids.json").read_text(encoding="utf-8"))
    if len(doc_ids) != embeddings.shape[0]:
        raise SystemExit("[错误] doc_ids 与向量行数不一致")

    corpus = {row["doc_id"]: row for row in load_jsonl(Path(args.corpus))}
    docs = [corpus[d] for d in doc_ids if d in corpus]
    if len(docs) != len(doc_ids):
        raise SystemExit("[错误] 索引里的 doc_id 有部分在语料中找不到，请重建索引")

    print(f"语料 {len(docs)} 条，构建 BM25 ...")
    tokenized_corpus = [
        tokenize(f"{d.get('citation', '')}。{d['text']}") for d in docs
    ]
    bm25 = BM25(tokenized_corpus)

    queries = load_jsonl(Path(args.eval))
    query_texts = [q.get(args.query_field) or q["question"] for q in queries]

    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(args.model)
    q_emb = model.encode(query_texts, normalize_embeddings=True, convert_to_numpy=True)
    vec_scores = q_emb @ embeddings.T  # (nq, nd)

    k = min(args.k, len(doc_ids))
    out_rows = []
    for qi, (row, qtext) in enumerate(zip(queries, query_texts)):
        bm25_scores = bm25.get_scores(tokenize(qtext))
        fused = args.alpha * normalize(vec_scores[qi]) + (1 - args.alpha) * normalize(bm25_scores)
        top_idx = np.argsort(-fused)[:k]
        out_rows.append(
            {
                "id": row["id"],
                "retrieved_doc_ids": [doc_ids[i] for i in top_idx],
                "scores": [round(float(fused[i]), 4) for i in top_idx],
            }
        )

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for row in out_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"已写入 {len(out_rows)} 条 -> {out}  (alpha={args.alpha})")


if __name__ == "__main__":
    main()
