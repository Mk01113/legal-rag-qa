#!/usr/bin/env python3
"""单问题问答：改写过 → 检索 → 调 DeepSeek 生成带引用的答案。

用法:
    python scripts/ask.py "试用期辞职要提前多久"
    python scripts/ask.py "公司不交社保我能怎么办" --k 8
    python scripts/ask.py "周末加班不给钱违法吗" --no-rewrite

参数:
    --k          检索多少条条文喂给模型，默认 5
    --no-rewrite 不做口语改写，直接用原问题检索（对比用）
"""

import argparse
import json
import os
import sys
from pathlib import Path

import numpy as np

BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEFAULT_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

# Windows 下默认模型缓存目录可能无权限，落到项目内；国内下载走镜像
os.environ.setdefault("HF_HOME", str(Path(".hf-cache").resolve()))
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

SYSTEM_PROMPT = """你是严谨的法律问答助手。规则：
1. 只能依据给定的 <条文> 作答，不得使用条文之外的知识臆造。
2. 每个结论都要能对应到具体条文。
3. 如果条文不足以回答，必须明确说明「依据现有条文无法确定」，不要猜。
4. 只输出 JSON，格式：
{"answer": "答案正文，含关键条件", "citations": ["《法律名》第N条", ...]}"""

REWRITE_PROMPT = """你是中文法律检索助手。把用户的口语化问题改写成适合检索法条的中文查询。
规则：
1. 保留核心诉求，不改变本意。
2. 把口语换成法律术语（如「拖着工资不发」→「未及时足额支付劳动报酬」）。
3. 不要输出条文号，不要编造。
只输出 JSON：{"query": "改写后的检索式"}"""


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

    parser = argparse.ArgumentParser(description="单问题法律问答")
    parser.add_argument("question", help="你要问的问题")
    parser.add_argument("--k", type=int, default=5)
    parser.add_argument("--no-rewrite", action="store_true")
    parser.add_argument("--corpus", default="data/corpus/laws_corpus.jsonl")
    parser.add_argument("--index", default="data/index")
    parser.add_argument("--embed-model", default="BAAI/bge-small-zh-v1.5")
    parser.add_argument("--llm-model", default=DEFAULT_MODEL)
    args = parser.parse_args()

    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise SystemExit("[错误] 没有 DEEPSEEK_API_KEY，先配置 .env")

    from openai import OpenAI
    from sentence_transformers import SentenceTransformer

    embeddings = np.load(Path(args.index) / "embeddings.npy")
    doc_ids = json.loads((Path(args.index) / "doc_ids.json").read_text(encoding="utf-8"))
    corpus = {r["doc_id"]: r for r in load_jsonl(Path(args.corpus))}

    client = OpenAI(api_key=api_key, base_url=BASE_URL)
    embedder = SentenceTransformer(args.embed_model)

    # 1) 改写（可选）
    query = args.question
    if not args.no_rewrite:
        try:
            resp = client.chat.completions.create(
                model=args.llm_model,
                messages=[
                    {"role": "system", "content": REWRITE_PROMPT},
                    {"role": "user", "content": args.question},
                ],
                temperature=0,
                response_format={"type": "json_object"},
            )
            query = parse_json(resp.choices[0].message.content).get("query", args.question)
        except Exception as e:
            print(f"[警告] 改写失败，用原问题检索: {e}")
        print(f"【改写检索式】{query}\n")

    # 2) 检索
    q_emb = embedder.encode([query], normalize_embeddings=True, convert_to_numpy=True)
    scores = (q_emb @ embeddings.T)[0]
    top_idx = np.argsort(-scores)[: args.k]
    docs = [corpus[doc_ids[i]] for i in top_idx if doc_ids[i] in corpus]

    print(f"【检索到 {len(docs)} 条】")
    for i, d in enumerate(docs, 1):
        print(f"  {i}. {d['citation']}  (相似度 {scores[top_idx[i-1]]:.3f})")
    print()

    # 3) 生成
    ctx = "\n".join(f"[{d['citation']}] {d['text']}" for d in docs)
    user_msg = f"<问题>{args.question}</问题>\n<条文>\n{ctx}\n</条文>"
    resp = client.chat.completions.create(
        model=args.llm_model,
        messages=[
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": user_msg},
        ],
        temperature=0,
        response_format={"type": "json_object"},
    )
    obj = parse_json(resp.choices[0].message.content)

    print("【答案】")
    print(obj.get("answer", ""))
    print()
    print("【引用】")
    for c in obj.get("citations", []):
        print(f"  - {c}")


if __name__ == "__main__":
    main()
