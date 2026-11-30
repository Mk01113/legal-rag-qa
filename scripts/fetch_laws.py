#!/usr/bin/env python3
"""从国家法律法规数据库抓取指定法律的条文，生成 corpus JSONL。

数据源: https://flk.npc.gov.cn （全国人大官方，公开数据）
流程: 精确搜索 -> bbbs -> 下载 docx -> 解析段落 -> 按「第X条」切分

用法:
    python scripts/fetch_laws.py
    python scripts/fetch_laws.py --laws ldht mfd
    python scripts/fetch_laws.py --out data/corpus/laws_corpus.jsonl

注意:
    - 仅抓取公开的现行法条文，请遵守目标站点使用条款并控制请求频率。
    - 生成的 corpus 是项目数据，建议不要直接提交大体积抓取结果。
"""

import argparse
import io
import json
import re
import sys
import time
import urllib.request
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

API_LIST = "https://flk.npc.gov.cn/law-search/search/list"
API_DL = "https://flk.npc.gov.cn/law-search/download/pc"
W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"

# 法律全名 -> doc_id 前缀
LAWS = {
    "ldht": "中华人民共和国劳动合同法",
    "mfd": "中华人民共和国民法典",
    "ldf": "中华人民共和国劳动法",
    "shbz": "中华人民共和国社会保险法",
}

CN_DIGITS = {"零": 0, "一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
             "六": 6, "七": 7, "八": 8, "九": 9}
CN_UNITS = {"十": 10, "百": 100, "千": 1000}

ARTICLE_RE = re.compile(r"^第([零一二三四五六七八九十百千]+)条")


def headers():
    return {
        "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Chrome/131.0 Safari/537.36",
        "Referer": "https://flk.npc.gov.cn/",
    }


def post_json(url, body):
    data = json.dumps(body, ensure_ascii=False).encode("utf-8")
    h = headers()
    h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def get_json(url):
    req = urllib.request.Request(url, headers=headers())
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read().decode("utf-8"))


def clean_title(title):
    # 搜索接口会给命中词加 <em> 高亮，去掉标签
    return re.sub(r"<[^>]+>", "", title or "")


def cn_num_to_int(text):
    """中文数字转整数，支持到千位（足够覆盖法条编号）。"""
    if not text:
        return None
    total = 0
    current = 0
    for ch in text:
        if ch in CN_DIGITS:
            current = CN_DIGITS[ch]
        elif ch in CN_UNITS:
            unit = CN_UNITS[ch]
            if current == 0:
                current = 1
            total += current * unit
            current = 0
        else:
            return None
    return total + current


def search_law(name):
    """精确搜索，返回标题完全匹配的 bbbs。"""
    body = {
        "searchContent": name,
        "searchType": 1,
        "searchRange": 1,
        "flfgCodeId": [],
        "zdjgCodeId": [],
        "gbrqYear": [],
        "orderByParam": {"order": "-1", "sort": ""},
        "pageNum": 1,
        "pageSize": 20,
    }
    obj = post_json(API_LIST, body)
    for row in obj.get("rows") or []:
        if clean_title(row.get("title")) == name:
            return row["bbbs"], row.get("gbrq"), row.get("sxx")
    return None, None, None


def download_docx(bbbs):
    obj = get_json(f"{API_DL}?bbbs={bbbs}&format=docx")
    if obj.get("code") != 200:
        raise RuntimeError(f"下载接口失败: {obj.get('msg')}")
    url = obj["data"]["url"]  # 带签名的公网 OSS 地址
    req = urllib.request.Request(url, headers=headers())
    with urllib.request.urlopen(req, timeout=90) as r:
        return r.read()


def docx_paragraphs(blob):
    with zipfile.ZipFile(io.BytesIO(blob)) as z:
        xml = z.read("word/document.xml")
    root = ET.fromstring(xml)
    paras = []
    for p in root.iter(f"{{{W_NS}}}p"):
        text = "".join(t.text or "" for t in p.iter(f"{{{W_NS}}}t"))
        if text.strip():
            paras.append(text.strip())
    return paras


def split_articles(paras):
    """把段落流按「第X条」切成条文列表。"""
    articles = []
    current_no = None
    current_parts = []

    def flush():
        if current_no is not None and current_parts:
            articles.append((current_no, "".join(current_parts).strip()))

    for para in paras:
        m = ARTICLE_RE.match(para)
        if m:
            flush()
            no = cn_num_to_int(m.group(1))
            current_no = no
            current_parts = [para]
        elif current_no is not None:
            # 章标题等不含条号的句子，若明显是章节标题则跳过
            if re.match(r"^第[一二三四五六七八九十百千]+[章节]", para):
                continue
            current_parts.append(para)
    flush()
    return articles


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass

    parser = argparse.ArgumentParser(description="抓取法律法规条文")
    parser.add_argument("--laws", nargs="+", default=list(LAWS), help="法名缩写: " + ", ".join(LAWS))
    parser.add_argument("--out", default="data/corpus/laws_corpus.jsonl")
    parser.add_argument("--raw-dir", default="data/raw")
    parser.add_argument("--sleep", type=float, default=1.5, help="请求间隔秒数")
    args = parser.parse_args()

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    raw_dir = Path(args.raw_dir)
    raw_dir.mkdir(parents=True, exist_ok=True)

    all_rows = []
    for abbr in args.laws:
        if abbr not in LAWS:
            print(f"[跳过] 未知缩写: {abbr}")
            continue
        name = LAWS[abbr]
        print(f"== 抓取 {name} ({abbr})")
        try:
            bbbs, gbrq, sxx = search_law(name)
            if not bbbs:
                print(f"   [失败] 未找到标题完全匹配的法律")
                continue
            print(f"   bbbs={bbbs} 公布={gbrq} 时效状态={sxx}")
            time.sleep(args.sleep)

            blob = download_docx(bbbs)
            (raw_dir / f"{abbr}.docx").write_bytes(blob)
            print(f"   docx {len(blob)} 字节")

            paras = docx_paragraphs(blob)
            articles = split_articles(paras)
            print(f"   解析出 {len(articles)} 条")

            for no, text in articles:
                if no is None:
                    continue
                all_rows.append({
                    "doc_id": f"doc_{abbr}_{no}",
                    "law": name,
                    "abbr": abbr,
                    "article_no": no,
                    "citation": f"《{name}》第{no}条",
                    "text": text,
                })
            time.sleep(args.sleep)
        except Exception as e:
            print(f"   [错误] {type(e).__name__}: {e}")

    if not all_rows:
        raise SystemExit("[失败] 没有抓到任何条文")

    # 去重（同一 doc_id 只保留最后一条）
    dedup = {}
    for row in all_rows:
        dedup[row["doc_id"]] = row
    rows = list(dedup.values())

    with open(out_path, "w", encoding="utf-8") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    print()
    print(f"[完成] 共 {len(rows)} 条 -> {out_path}")
    by_law = {}
    for row in rows:
        by_law[row["abbr"]] = by_law.get(row["abbr"], 0) + 1
    for abbr, count in by_law.items():
        print(f"   {abbr}: {count} 条")


if __name__ == "__main__":
    main()
