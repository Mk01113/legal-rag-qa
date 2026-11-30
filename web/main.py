#!/usr/bin/env python3
"""LegalRAG Web 服务（FastAPI）。

启动:
    .\.venv\Scripts\python.exe web\main.py
然后浏览器打开 http://127.0.0.1:8000

接口:
    GET  /       前端页面
    GET  /health 健康检查
    POST /ask    {"question": "...", "k": 5, "rewrite": true}
"""

import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

import numpy as np
from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
os.environ.setdefault("HF_HOME", str(ROOT / ".hf-cache"))
os.environ.setdefault("HF_ENDPOINT", "https://hf-mirror.com")
os.environ.setdefault("HF_HUB_DISABLE_SYMLINKS_WARNING", "1")

BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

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


def load_dotenv():
    p = ROOT / ".env"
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


STATE = {}


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise RuntimeError("缺少 DEEPSEEK_API_KEY，请在 .env 中配置")

    from openai import OpenAI
    from sentence_transformers import SentenceTransformer

    print("[启动] 加载 embedding 模型 ...")
    embedder = SentenceTransformer("BAAI/bge-small-zh-v1.5")

    index_dir = ROOT / "data" / "index"
    embeddings = np.load(index_dir / "embeddings.npy")
    doc_ids = json.loads((index_dir / "doc_ids.json").read_text(encoding="utf-8"))
    corpus = {r["doc_id"]: r for r in load_jsonl(ROOT / "data" / "corpus" / "laws_corpus.jsonl")}

    STATE.update(
        embedder=embedder,
        embeddings=embeddings,
        doc_ids=doc_ids,
        corpus=corpus,
        client=OpenAI(api_key=api_key, base_url=BASE_URL),
    )
    print(f"[启动] 就绪：{len(doc_ids)} 条法条，服务地址 http://127.0.0.1:8000")
    yield
    STATE.clear()


app = FastAPI(title="LegalRAG", lifespan=lifespan)


class AskRequest(BaseModel):
    question: str
    k: int = 5
    rewrite: bool = True


@app.get("/")
async def index():
    return FileResponse(ROOT / "web" / "static" / "index.html")


@app.get("/health")
async def health():
    return {"ok": True, "docs": len(STATE.get("doc_ids", []))}


@app.post("/ask")
def ask(req: AskRequest):
    if not STATE:
        raise HTTPException(503, "服务尚未就绪，请稍后重试")
    question = req.question.strip()
    if not question:
        raise HTTPException(400, "问题不能为空")
    k = max(1, min(req.k, 10))

    client = STATE["client"]
    embedder = STATE["embedder"]
    corpus = STATE["corpus"]
    doc_ids = STATE["doc_ids"]
    embeddings = STATE["embeddings"]

    # 1) 改写
    query = question
    if req.rewrite:
        try:
            resp = client.chat.completions.create(
                model=MODEL,
                messages=[
                    {"role": "system", "content": REWRITE_PROMPT},
                    {"role": "user", "content": question},
                ],
                temperature=0,
                response_format={"type": "json_object"},
            )
            query = parse_json(resp.choices[0].message.content).get("query", question)
        except Exception:
            query = question

    # 2) 检索
    q_emb = embedder.encode([query], normalize_embeddings=True, convert_to_numpy=True)
    scores = (q_emb @ embeddings.T)[0]
    top_idx = np.argsort(-scores)[:k]
    docs = []
    for i in top_idx:
        did = doc_ids[i]
        if did in corpus:
            docs.append({
                "doc_id": did,
                "citation": corpus[did]["citation"],
                "text": corpus[did]["text"],
                "score": round(float(scores[i]), 4),
            })

    # 3) 生成
    ctx = "\n".join(f"[{d['citation']}] {d['text']}" for d in docs)
    try:
        resp = client.chat.completions.create(
            model=MODEL,
            messages=[
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": f"<问题>{question}</问题>\n<条文>\n{ctx}\n</条文>"},
            ],
            temperature=0,
            response_format={"type": "json_object"},
        )
        obj = parse_json(resp.choices[0].message.content)
    except Exception as e:
        raise HTTPException(502, f"生成失败: {type(e).__name__}: {e}")

    return {
        "question": question,
        "rewritten_query": query,
        "retrieved": docs,
        "answer": obj.get("answer", ""),
        "citations": obj.get("citations", []),
    }


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
