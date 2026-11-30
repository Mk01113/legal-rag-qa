#!/usr/bin/env python3
"""LLM-as-judge：对照标准答案给生成答案打分（0 / 0.5 / 1）。

用法:
    python scripts/judge.py --gold data/eval/law_eval_60.jsonl \
                            --pred data/eval/pred_generated_60.jsonl \
                            --out data/eval/pred_evaluated_60.jsonl

注意:
    judge 有偏差（尤其容易给「措辞不同但结论对」的答案低分）。
    正式报数前必须人工抽查一部分并纠偏。
"""

import argparse
import json
import os
import sys
import time
from pathlib import Path

BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com")
DEFAULT_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")

JUDGE_PROMPT = """你是法律问答的评估员。请对比【标准答案】和【模型答案】，判断模型答案的正确程度。

评分标准：
- 1：结论正确，且覆盖了标准答案的关键条件/情形。
- 0.5：结论方向对，但漏掉了关键条件、关键情形，或引用不完整。
- 0：结论错误，或没有回答问题（例如只说「依据现有条文无法确定」，而标准答案有明确结论）。

注意：
1. 只比较结论和关键条件，不要因为措辞不同、表达详略而扣分。
2. 如果模型答案给出了标准答案没有的正确补充，不扣分。
3. 如果模型答案错误地加上了标准答案没有的限定条件导致结论被削弱，扣分。

只输出 JSON：
{"score": 0, "reason": "一句话说明理由"}"""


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

    parser = argparse.ArgumentParser(description="LLM-as-judge 评分")
    parser.add_argument("--gold", default="data/eval/law_eval_60.jsonl")
    parser.add_argument("--pred", default="data/eval/pred_generated_60.jsonl")
    parser.add_argument("--out", default="data/eval/pred_evaluated_60.jsonl")
    parser.add_argument("--model", default=DEFAULT_MODEL)
    parser.add_argument("--limit", type=int, default=None)
    args = parser.parse_args()

    load_dotenv()
    api_key = os.environ.get("DEEPSEEK_API_KEY")
    if not api_key:
        raise SystemExit("[错误] 没有 DEEPSEEK_API_KEY")
    try:
        from openai import OpenAI
    except ImportError:
        raise SystemExit("[错误] 未安装 openai")

    gold = {r["id"]: r for r in load_jsonl(Path(args.gold))}
    preds = load_jsonl(Path(args.pred))
    if args.limit:
        preds = preds[: args.limit]

    client = OpenAI(api_key=api_key, base_url=BASE_URL)
    out_rows = []

    for i, pred in enumerate(preds, 1):
        g = gold.get(pred["id"])
        if not g:
            print(f"[警告] {pred['id']} 在标准集里找不到，跳过")
            continue

        user_msg = (
            f"【问题】{g['question']}\n\n"
            f"【标准答案】{g['answer']}\n\n"
            f"【标准引用】{', '.join(g.get('citations', []))}\n\n"
            f"【模型答案】{pred.get('answer', '')}\n\n"
            f"【模型引用】{', '.join(pred.get('citations', []))}"
        )

        score = 0
        reason = ""
        for attempt in range(3):
            try:
                resp = client.chat.completions.create(
                    model=args.model,
                    messages=[
                        {"role": "system", "content": JUDGE_PROMPT},
                        {"role": "user", "content": user_msg},
                    ],
                    temperature=0,
                    response_format={"type": "json_object"},
                )
                obj = parse_json(resp.choices[0].message.content)
                score = float(obj.get("score", 0))
                if score not in (0, 0.5, 1):
                    score = 1 if score >= 0.75 else (0.5 if score >= 0.25 else 0)
                reason = obj.get("reason", "")
                break
            except Exception as e:
                print(f"[重试 {attempt + 1}/3] {pred['id']}: {type(e).__name__}")
                if attempt == 2:
                    score, reason = 0.0, "judge 失败"
                else:
                    time.sleep(2)

        row = dict(pred)
        row["answer_correct"] = score
        row["judge_reason"] = reason
        out_rows.append(row)
        print(f"[{i}/{len(preds)}] {pred['id']} 分数={score}  {reason[:50]}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", encoding="utf-8") as f:
        for row in out_rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    avg = sum(r["answer_correct"] for r in out_rows) / max(1, len(out_rows))
    print(f"\n[完成] {len(out_rows)} 条 -> {out}")
    print(f"Judge 平均分: {avg:.4f}（注意：需人工抽查纠偏后再报数）")


if __name__ == "__main__":
    main()
