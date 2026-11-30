#!/usr/bin/env python3
"""计算 RAG 系统的检索与引用指标。

用法:
    python scripts/eval.py --gold data/eval/sample.jsonl \
                           --pred data/eval/sample_predictions.jsonl --k 10

指标:
    Recall@K     标准文档中被检索进 Top-K 的比例（宏平均）
    MRR@K        第一个命中标准文档的排名倒数（宏平均）
    Citation P/R 生成引用与标准引用的精确率 / 召回率
    Answer Acc   答案正确率（0 / 0.5 / 1 均值）

说明:
    citations 中含「占位」或「PLACEHOLDER」的样本会被跳过引用指标计算，
    避免半成品评估集把指标算脏。
"""

import argparse
import json
import sys
from pathlib import Path


def load_jsonl(path: Path):
    rows = []
    # utf-8-sig: 兼容带 BOM 的文件（Windows 下某些编辑器/命令会写 BOM）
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


def normalize(text: str) -> str:
    """归一化引用字符串：去掉空白和全角/半角书名号差异，便于匹配。"""
    return "".join(text.split()).replace("《", "<").replace("》", ">")


def recall_at_k(gold_docs, pred_docs, k):
    if not gold_docs:
        return 0.0
    topk = set(pred_docs[:k])
    hit = sum(1 for d in gold_docs if d in topk)
    return hit / len(gold_docs)


def reciprocal_rank(gold_docs, pred_docs, k):
    topk = pred_docs[:k]
    for rank, doc in enumerate(topk, 1):
        if doc in gold_docs:
            return 1.0 / rank
    return 0.0


def citation_pr(gold_cites, pred_cites):
    gold = {normalize(c) for c in gold_cites}
    pred = {normalize(c) for c in pred_cites}
    if not pred:
        precision = 0.0
    else:
        precision = len(gold & pred) / len(pred)
    if not gold:
        recall = 0.0
    else:
        recall = len(gold & pred) / len(gold)
    return precision, recall


def is_placeholder(cites):
    return any("占位" in c or "PLACEHOLDER" in c.upper() for c in cites)


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(description="RAG 检索/引用指标计算")
    parser.add_argument("--gold", required=True, help="评估集 JSONL")
    parser.add_argument("--pred", required=True, help="预测结果 JSONL")
    parser.add_argument("--k", type=int, default=10, help="Top-K，默认 10")
    parser.add_argument("--json", action="store_true", help="以 JSON 输出结果")
    parser.add_argument(
        "--retrieval-only",
        action="store_true",
        help="只算检索指标（Recall/MRR），跳过答案与引用指标",
    )
    args = parser.parse_args()

    k = args.k
    gold_rows = load_jsonl(Path(args.gold))
    pred_rows = load_jsonl(Path(args.pred))

    if not gold_rows:
        raise SystemExit("[错误] 评估集为空")

    pred_by_id = {}
    for row in pred_rows:
        pid = row.get("id")
        if pid in pred_by_id:
            raise SystemExit(f"[错误] 预测文件 id 重复: {pid}")
        pred_by_id[pid] = row

    missing = [g["id"] for g in gold_rows if g["id"] not in pred_by_id]
    extra = [pid for pid in pred_by_id if pid not in {g["id"] for g in gold_rows}]

    n = len(gold_rows)
    recall_sum = 0.0
    rr_sum = 0.0
    answer_sum = 0.0
    cite_precisions = []
    cite_recalls = []
    skipped_placeholder = 0
    failed_ids = []

    for gold in gold_rows:
        pred = pred_by_id.get(gold["id"], {})
        # 缺失预测按全错处理，避免分母缩水把分数算高
        pred_docs = pred.get("retrieved_doc_ids", [])
        recall_sum += recall_at_k(gold["gold_doc_ids"], pred_docs, k)
        rr = reciprocal_rank(gold["gold_doc_ids"], pred_docs, k)
        rr_sum += rr
        if rr == 0.0:
            failed_ids.append(gold["id"])

        if args.retrieval_only:
            continue

        answer_sum += float(pred.get("answer_correct", 0.0))

        gold_cites = gold.get("citations", [])
        if is_placeholder(gold_cites):
            skipped_placeholder += 1
            continue
        p, r = citation_pr(gold_cites, pred.get("citations", []))
        cite_precisions.append(p)
        cite_recalls.append(r)

    result = {
        "samples": n,
        "k": k,
        "retrieval_only": args.retrieval_only,
        "missing_predictions": len(missing),
        "extra_predictions": len(extra),
        "recall_at_k": round(recall_sum / n, 4),
        "mrr_at_k": round(rr_sum / n, 4),
        "answer_accuracy": None if args.retrieval_only else round(answer_sum / n, 4),
        "citation_precision": round(sum(cite_precisions) / len(cite_precisions), 4) if cite_precisions else None,
        "citation_recall": round(sum(cite_recalls) / len(cite_recalls), 4) if cite_recalls else None,
        "citation_skipped_placeholder": skipped_placeholder,
        "failed_ids": failed_ids,
    }

    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    print(f"样本数: {n}   Top-K: {k}")
    if missing:
        print(f"[警告] 缺少预测的样本 {len(missing)} 条: {', '.join(missing)}")
    if extra:
        print(f"[警告] 预测里多出的样本 {len(extra)} 条: {', '.join(extra)}")
    print()
    print(f"Recall@{k}        {result['recall_at_k']:.4f}")
    print(f"MRR@{k}           {result['mrr_at_k']:.4f}")
    if not args.retrieval_only:
        print(f"Answer Accuracy {result['answer_accuracy']:.4f}")
        if result["citation_precision"] is None:
            print("Citation P/R    无有效样本（全是占位数据）")
        else:
            print(f"Citation P      {result['citation_precision']:.4f}")
            print(f"Citation R      {result['citation_recall']:.4f}")
            if skipped_placeholder:
                print(f"（引用指标跳过占位样本 {skipped_placeholder} 条）")
    print()
    if failed_ids:
        print(f"未命中标准文档的样本 ({len(failed_ids)}): {', '.join(failed_ids)}")


if __name__ == "__main__":
    main()
