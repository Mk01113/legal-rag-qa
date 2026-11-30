#!/usr/bin/env python3
"""接入 DeepSeek 生成答案与引用（OpenAI 兼容接口）。

前置:
    1. 在 https://platform.deepseek.com 申请 API Key
    2. 复制 .env.example 为 .env，填入 key
    3. pip install openai

用法:
    python scripts/generate.py --pred data/eval/pred_retrieval.jsonl

输出:
    data/eval/pred_generated.jsonl
    字段: id / retrieved_doc_ids / answer / citations
    answer_correct 不在这一步产生，由人工或 judge 脚本补。
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
# 旧名 deepseek-chat 正在弃用，新名为 deepseek-flash；以你控制台实际为准
DEFAULT_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

SYSTEM_PROMPT = """你是严谨的法律问答助手。规则：
1. 只能依据给定的 <条文> 作答，不得使用条文之外的知识臆造。
2. 每个结论都要能对应到具体条文。
3. 如果条文不足以回答，必须明确说明「依据现有条文无法确定」，不要猜。
4. 只输出 JSON，格式：
{"answer": "答案正文，含关键条件", "citations": ["《法律名》第N条", ...]}
citations 里只放你实际引用到的条文，没有就输出空数组。"""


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


def load_dotenv(path=".env"):
    """最小实现：读取 .env 填充 os.environ，不引入额外依赖。"""
    p = Path(path)
    if not p.exists():
        return
    for line in p.read_text(encoding="utf-8-sig").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def build_messages(question: str, articles):
    ctx = "\n".join(f"[{a['citation']}] {a['text']}" for a in articles)
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": f"<问题>{question}</问题>\n<条文>\n{ctx}\n</条文>",
        },
    ]


def parse_output(text: str):
    """容错解析模型输出。要求 JSON，但模型偶尔会包 markdown 代码块。"""
    raw = text.strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    try:
        obj = json.loads(raw)
    except json.JSONDecodeError:
        return {"answer": text.strip(), "citations": []}
    answer = str(obj.get("answer", "")).strip()
    cites = obj.get("citations") or []
    if not isinstance(cites, list):
        cites = []
    return {"answer": answer, "citations": [str(c) for c in cites]}


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(description="DeepSeek 生成答案与引用")
    parser.add_argument("--pred", default="data/eval/pred_retrieval.jsonl", help="检索结果")
    parser.add_argument("--eval", default="data/eval/sample.jsonl", help="评估集（补 question）")
    parser.add_argument("--corpus", default="data/corpus/laws_corpus.jsonl", help="语料")
    parser.add_argument("--out", default="data/eval/pred_generated.jsonl")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--top-k", type=int, default=5, help="喂给模型的条文数")
    parser.add_argument("--limit", type=int, default=None, help="只跑前 N 条，调试用")
    args = parser.parse_args()

    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise SystemExit(
            "[错误] 没有 DEEPSEEK_API_KEY。\n"
            "  1) 复制 .env.example 为 .env 并填入 key\n"
            "  2) PowerShell: $env:DEEPSEEK_API_KEY='sk-...'"
        )

    try:
        from openai import OpenAI
    except ImportError:
        raise SystemExit("[错误] 未安装 openai：pip install openai")

    corpus = {row["doc_id"]: row for row in load_jsonl(Path(args.corpus))}
    questions = {row["id"]: row["question"] for row in load_jsonl(Path(args.eval))}
    preds = load_jsonl(Path(args.pred))
    if args.limit:
        preds = preds[: args.limit]

    client = OpenAI(api_key=api_key, base_url=BASE_URL)

    out_rows = []
    for i, pred in enumerate(preds, 1):
        question = pred.get("question") or questions.get(pred["id"])
        if not question:
            raise SystemExit(f"[错误] 找不到 {pred['id']} 对应的问题，检查 --eval 是否传对")

        all_doc_ids = pred.get("retrieved_doc_ids", [])
        doc_ids = all_doc_ids[: args.top_k]
        articles = [corpus[d] for d in doc_ids if d in corpus]
        if not articles:
            print(f"[警告] {pred['id']} 没有可用条文，跳过生成")
            out_rows.append({
                "id": pred["id"],
                "retrieved_doc_ids": all_doc_ids,
                "answer": "",
                "citations": [],
            })
            continue

        for attempt in range(3):
            try:
                resp = client.chat.completions.create(
                    model=args.model,
                    messages=build_messages(question, articles),
                    temperature=0,
                    response_format={"type": "json_object"},
                )
                parsed = parse_output(resp.choices[0].message.content or "")
                break
            except Exception as e:
                print(f"[重试 {attempt + 1}/3] {pred['id']}: {type(e).__name__}: {e}")
                if attempt == 2:
                    parsed = {"answer": "", "citations": [], "error": str(e)}
                else:
                    time.sleep(2 * (attempt + 1))

        out_rows.append({
            "id": pred["id"],
            # 保留完整检索列表，保证评估时 Recall@K 用的是真实 Top-K，而不是喂给模型的截断值
            "retrieved_doc_ids": all_doc_ids,
            "answer": parsed.get("answer", ""),
            "citations": parsed.get("citations", []),
        })
        print(f"[{i}/{len(preds)}] {pred['id']} 引用 {len(parsed.get('citations', []))} 条")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for row in out_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"\n[完成] {len(out_rows)} 条 -> {out}")
    print("下一步: answer_correct 需要人工或 judge 脚本标注，再跑 eval.py")


if __name__ == "__main__":
    main()
