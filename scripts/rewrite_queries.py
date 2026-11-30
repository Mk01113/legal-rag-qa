#!/usr/bin/env python3
"""用 LLM 把口语化问题改写成法律术语检索式。

只影响检索，不影响最终答案：生成阶段仍然喂原始问题。

用法:
    python scripts/rewrite_queries.py --eval data/eval/sample.jsonl \
                                      --out data/eval/queries_rewritten.jsonl

输出每行在原字段基础上增加 rewritten_query。
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEFAULT_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

SYSTEM_PROMPT = """你是中文法律检索助手。任务：把用户的口语化问题改写成适合检索法条的中文查询。

规则：
1. 保留用户的核心诉求，不要改变问题本意。
2. 把口语表达替换为法律术语。例：
   - "拖着工资不发" -> "未及时足额支付劳动报酬"
   - "辞职" -> "解除劳动合同"
   - "被开除" -> "用人单位解除劳动合同"
   - "不交社保" -> "未依法缴纳社会保险费"
   - "欠钱超过几年" -> "诉讼时效期间"
3. 补全隐含的检索关键词，用空格分隔若干法律关键词。
4. 不要输出条文号（如"第三十八条"），不要编造事实或结论。
5. 只输出 JSON，格式：
{"query": "改写后的检索式"}"""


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
        for lineno, line in enumerate(f, 1):
            line = line.strip()
            if not line:
                continue
            try:
                rows.append(json.loads(line))
            except json.JSONDecodeError as e:
                raise SystemExit(f"[错误] {path} 第 {lineno} 行不是合法 JSON: {e}")
    return rows


def parse_query(text: str, fallback: str):
    raw = (text or "").strip()
    if raw.startswith("```"):
        raw = raw.strip("`")
        if raw.startswith("json"):
            raw = raw[4:]
        raw = raw.strip()
    try:
        obj = json.loads(raw)
        q = str(obj.get("query", "")).strip()
        return q or fallback
    except json.JSONDecodeError:
        return fallback


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(description="口语问题 -> 法律术语检索式")
    parser.add_argument("--eval", default="data/eval/sample.jsonl")
    parser.add_argument("--out", default="data/eval/queries_rewritten.jsonl")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise SystemExit("[错误] 没有 DEEPSEEK_API_KEY，先配置 .env")

    try:
        from openai import OpenAI
    except ImportError:
        raise SystemExit("[错误] 未安装 openai：pip install openai")

    client = OpenAI(api_key=api_key, base_url=BASE_URL)
    rows = load_jsonl(Path(args.eval))
    if args.limit:
        rows = rows[: args.limit]

    out_rows = []
    for i, row in enumerate(rows, 1):
        question = row["question"]
        rewritten = question
        for attempt in range(3):
            try:
                resp = client.chat.completions.create(
                    model=args.model,
                    messages=[
                        {"role": "system", "content": SYSTEM_PROMPT},
                        {"role": "user", "content": question},
                    ],
                    temperature=0,
                    response_format={"type": "json_object"},
                )
                rewritten = parse_query(resp.choices[0].message.content, question)
                break
            except Exception as e:
                print(f"[重试 {attempt + 1}/3] {row['id']}: {type(e).__name__}: {e}")
                if attempt == 2:
                    rewritten = question
                else:
                    time.sleep(2 * (attempt + 1))

        new_row = dict(row)
        new_row["rewritten_query"] = rewritten
        out_rows.append(new_row)
        print(f"[{i}/{len(rows)}] {row['id']}")
        print(f"    原: {question}")
        print(f"    改: {rewritten}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for row in out_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print(f"\n[完成] {len(out_rows)} 条 -> {out}")


if __name__ == "__main__":
    main()
