# LegalRAG · 项目总览

> 中文法律法规 RAG 问答系统：检索真实法条 → 生成带引用的答案 → 量化评估。
> 这份文档回答四个问题：**能做什么、怎么用、怎么搭的、结果怎么样**。

---

## 1. 这是什么，能做什么

### 能做什么

给一个普通人用大白话问出的法律问题，系统会：

1. 从 **1563 条真实法条**（劳动合同法 / 民法典 / 劳动法 / 社会保险法）里检索相关条款
2. 用 DeepSeek 生成一段答案，**并标注引用的是第几条**
3. 在 **60 条自建评估集**上给出检索召回、引用准确、答案正确率等指标

### 典型示例

| 你问 | 系统答（节选） |
|---|---|
| 试用期辞职要提前多久说？ | 提前三日通知即可（《劳动合同法》第37条） |
| 周末加班不给调休也不给钱，违法吗？ | 违法。不能补休应支付 200% 工资（《劳动法》第44条） |
| 公司没交社保但正常发工资，我能主张什么？ | 可解除劳动合同并主张经济补偿（第38/46条），并要求补缴 |

### 不能做什么

- **不提供法律意见**，只做条文检索与归纳，正式用途请咨询执业律师
- 语料只覆盖 4 部法律，不是全库
- 不支持多轮对话、不做案件分析

---

## 2. 快速开始（约 5 分钟）

### 环境

- Windows + Python 3.12（项目自带 `.venv`，若重建见第 3 节）
- 需要 DeepSeek API Key（[platform.deepseek.com](https://platform.deepseek.com) 申请，跑完全套几毛钱）

### 第一次用

```powershell
cd D:\deepseekharness\legal-rag-qa

# 1. 配置 key：复制 .env.example 为 .env，填入 DEEPSEEK_API_KEY
# 2. 跑一条试试
.\.venv\Scripts\python.exe scripts\generate.py --limit 1
```

看到 `[1/1] law-0001 引用 N 条` 就成功了。

### 三个最常用的命令

```powershell
# 检索 + 评估（不需要 key）
.\.venv\Scripts\python.exe scripts\retrieve.py --eval data\eval\law_eval_60.jsonl --k 10
.\.venv\Scripts\python.exe scripts\eval.py --gold data\eval\law_eval_60.jsonl `
    --pred data\eval\pred_retrieval.jsonl --k 10 --retrieval-only

# 完整问答（需要 key）
.\.venv\Scripts\python.exe scripts\generate.py --limit 1
```

> 不用 `python`，一律用 `.\.venv\Scripts\python.exe`，避免系统里没有 Python 的问题。

---

## 3. 完整流程

```
[1] fetch_laws.py      抓法条       → data/corpus/laws_corpus.jsonl（1563 条）
[2] build_index.py     建向量索引   → data/index/embeddings.npy（1563×512）
[3] rewrite_queries.py 口语→术语改写 → data/eval/queries_rewritten*.jsonl
[4] retrieve.py        向量检索     → data/eval/pred_retrieval*.jsonl
[5] generate.py        调 DeepSeek  → data/eval/pred_generated*.jsonl
[6] judge.py / 人工     标答案      → data/eval/pred_evaluated*.jsonl
[7] eval.py            算指标       → 终端输出
```

每一步都可单独重跑，产物在 `data/` 下，互不覆盖。

### 换台电脑重建

```powershell
python -m venv .venv
.\.venv\Scripts\activate.ps1
pip install sentence-transformers openai -i https://pypi.tuna.tsinghua.edu.cn/simple

$env:HF_ENDPOINT = "https://hf-mirror.com"
$env:HF_HOME = "$PWD\.hf-cache"
python scripts\fetch_laws.py
python scripts\build_index.py --corpus data\corpus\laws_corpus.jsonl
```

> `laws_corpus.jsonl` 和向量索引未入库，换机器要重新抓。

---

## 4. 架构与文件职责

```
legal-rag-qa/
├── README.md                  # 项目说明 + 指标 + 消融
├── PROJECT_GUIDE.md           # 本文件
├── GETTING_STARTED.md         # 保姆级上手清单
├── requirements.txt
├── .env.example               # API key 模板
├── .vscode/                   # 调试 / 任务 / 扩展推荐
├── docs/schema.md             # 评估集字段与评分标准
├── data/
│   ├── corpus/laws_corpus.jsonl   # 1563 条真实法条
│   ├── index/                     # 向量索引
│   ├── raw/                       # 原始 docx
│   └── eval/                      # 评估集与各阶段产物
└── scripts/
    ├── fetch_laws.py        # 抓法规（国家法律法规数据库）
    ├── build_index.py       # 语料 → 向量索引
    ├── rewrite_queries.py   # 口语问题 → 法律术语检索式
    ├── retrieve.py          # 向量检索 Top-K
    ├── retrieve_hybrid.py   # 向量 + BM25 混合检索（实验）
    ├── rerank.py            # cross-encoder 精排（实验，负结果）
    ├── generate.py          # 调 DeepSeek 生成答案+引用
    ├── judge.py             # LLM-as-judge 打分
    ├── eval.py              # Recall / MRR / Citation P·R / Accuracy
    ├── check_dataset.py     # 评估集格式校验
    ├── gen_eval_candidates.py   # 批量生成单跳题草稿
    └── gen_multihop_candidates.py # 生成多跳题草稿
```

### 核心数据流

```
问题 ──[rewrite]──> 术语检索式 ──[embed]──> 向量
                                            │
法条语料 ──[embed]──> 向量库 ──[余弦相似]──> Top-K 条文
                                            │
                         问题 + Top-K 条文 ──[DeepSeek]──> 答案 + 引用
                                            │
                                      [eval] 对照标准答案打分
```

---

## 5. 开发过程（怎么一步步做出来的）

### 阶段 1：搭骨架

先定评估体系，再写检索。产出 `docs/schema.md`（评估集字段设计）、`check_dataset.py`、`eval.py`。
**决策：先有可量化的评估，再谈优化**——这是整个项目的地基。

### 阶段 2：真实语料

分析国家法律法规数据库（flk.npc.gov.cn）的接口：列表 POST → 详情拿章节树 → 下载接口拿签名 URL → 下载 docx → 解析按「第X条」切分。
抓到 4 部法律 **1563 条**，全部现行有效。

### 阶段 3：baseline

`bge-small-zh-v1.5` 编码，numpy 暴力余弦检索（不去装 FAISS，1563 条够用）。
**初版指标很惨**：Recall@10 0.53、答案正确率 0.5，10 条里 4 条检索不到标准条文。

### 阶段 4：Query 改写（本项目最大的有效改进）

发现问题根源：**口语 vs 法律术语的语义鸿沟**。
「公司拖着工资不发」和法条「未及时足额支付劳动报酬」向量距离很远。
方案：检索前用 LLM 把问题改写成法律术语检索式，**只影响检索，生成仍用原问题**。
**收益：Recall@5 +18pp、MRR +16pp、答案正确率 +18pp。**

### 阶段 5：混合检索与 Reranker（诚实的负结果）

- 混合检索（向量 + 自实现 BM25）：Recall@10 冲到 0.9，但 top-5 和 MRR 下降 → 召回全但排序乱
- Reranker（bge-reranker-base）：两种查询写法都试了，**反而打乱排序** → 暂不采用

这两个实验写进了 README 的消融表。**“试过但失败”的记录在面试里是加分项。**

### 阶段 6：评估集扩充与校准

从 10 条扩到 60 条：40 条单跳草稿 + 10 条多跳草稿（LLM 生成），
然后发现**新题太贴近条文原文导致指标虚高**（60 条 baseline 一度 0.86）。
处理：算问题与条文的字面重合度，手工改写 19 条术语太明显的题，指标回落到可信区间。

---

## 6. 评估结果（60 条评估集）

| 指标 | baseline | + Query 改写 | 变化 |
|---|---|---|---|
| Recall@5 | 0.6639 | **0.8472** | +18.3pp |
| Recall@10 | 0.7889 | **0.8722** | +8.3pp |
| MRR@10 | 0.5668 | **0.7228** | +15.6pp |
| Citation P | 0.4833 | 0.4886 | +0.5pp |
| Citation R | 0.6639 | **0.8472** | +18.3pp |
| Answer Accuracy | 0.6500 | **0.8333** | +18.3pp |

**怎么读这组数**：
- 检索召回是生成质量的上限——改写让 6 成多的召回提到 8 成多，答案正确率跟着涨
- Citation P 没涨，因为模型改后引用了更多条文（广撒网），精确率被稀释
- 剩下约 17% 的错误答案，主要是检索仍没召回标准条文 + 模型保守回答「无法确定」

---

## 7. 关键设计取舍（面试可讲）

1. **为什么改写只作用于检索，不作用于生成？**
   改写可能引入术语偏差或语义漂移；生成时用用户原话，答案更贴近真实意图。

2. **为什么保留完整 Top-10 而不是只存喂给模型的 Top-5？**
   评估的 Recall@K 必须用真实检索结果。曾经截断过一次，指标显示成假值，发现后修复。

3. **为什么不用 FAISS？**
   1563 条语料，numpy 矩阵乘法毫秒级，引入 FAISS 是过度工程。

4. **为什么 BM25 自己实现、用字符 bigram？**
   避免 jieba 在 Python 3.12 上的编译依赖问题；中文法律文本 bigram 足够。

5. **为什么 Reranker 失败还保留代码？**
   可复现的负结果。换更大模型或更大样本时可以直接复用。

---

## 8. 局限与下一步

### 局限（诚实说）

- 评估集 60 条，50 条由 LLM 生成后校准，**不是全人工**，指标有 ±5% 波动
- 答案正确率由 LLM-as-judge 打，人工只抽查了 12 条
- 语料只覆盖 4 部法律；Citation P 偏低（0.49）
- 速度未压测，只跑过 10/60 条的小规模

### 下一步（按优先级）

1. 评估集扩到 100+，全部人工复核
2. 优化 Citation P：生成时限制引用数量 / 加引用校验
3. 60 条上复验混合检索 + 换更强的 reranker
4. 做最小 Web demo（HuggingFace Spaces）
5. 发 GitHub + 写简历条目

---

## 9. 常见问题

| 问题 | 解决 |
|---|---|
| `没有 DEEPSEEK_API_KEY` | 检查 `.env` 是否建好、key 是否填对、文件名是否正好 `.env` |
| `python 不是内部或外部命令` | 用 `.\.venv\Scripts\python.exe` |
| 下载模型失败/很慢 | 设 `$env:HF_ENDPOINT="https://hf-mirror.com"` |
| 模型缓存写到 `C:\Users\...\.cache` 被拒 | 设 `$env:HF_HOME="<项目>\.hf-cache"` |
| VS Code 开着文件时脚本改不了（`ReplaceFileW EIO`） | 关掉该文件或重启 VS Code |
| 中文输出乱码 | 不影响结果，可 `chcp 65001` |

---

## 10. 引用与合规

- 法条数据来自 [国家法律法规数据库](https://flk.npc.gov.cn)（全国人大官方公开数据），本项目仅作研究用途
- 引用条文时请以官方原文为准
- 不要把 `.env`、API Key 提交到任何公开仓库
- 本项目输出不构成法律意见
