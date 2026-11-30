# LegalRAG · 中文法律法规 RAG 问答系统

基于检索增强生成（Retrieval-Augmented Generation）的中文法律问答系统。输入一个口语化的法律问题，系统从真实法条库中检索相关条款，生成带**条文引用**的答案，并配套一套可复现的量化评估。

- 语料：1563 条现行法条（劳动合同法 / 民法典 / 劳动法 / 社会保险法），来自[国家法律法规数据库](https://flk.npc.gov.cn)
- 检索：`bge-small-zh-v1.5` 向量检索 + LLM 查询改写
- 生成：DeepSeek（OpenAI 兼容接口）
- 评估：60 条自建评估集，Recall / MRR / Citation / 答案正确率

> 本项目仅供学习研究，输出不构成法律意见。

---

## 功能特性

- **语义检索**：把口语问题编码为向量，从法条库中召回相关条款
- **查询改写**：检索前用 LLM 将「拖着工资不发」这类口语改写成「未及时足额支付劳动报酬」等法律术语，显著提升召回
- **带引用生成**：答案强制标注条款出处，便于核对
- **可复现评估**：自建评估集 + 完整指标脚本，每个中间产物都落盘
- **命令行 + Web 双入口**：既可以用脚本批量跑，也可以打开网页直接问

## 快速开始

### 环境要求

- Python 3.10+
- Windows / Linux / macOS
- 一个 DeepSeek API Key（[申请地址](https://platform.deepseek.com)，跑完全套评估约几毛钱）

### 安装

```bash
git clone <本仓库地址>
cd legal-rag-qa

python -m venv .venv
# Windows
.venv\Scripts\activate.ps1
# Linux / macOS
source .venv/bin/activate

pip install -r requirements.txt
```

> 国内网络下载模型前建议设置镜像：
> Windows: `$env:HF_ENDPOINT="https://hf-mirror.com"`；
> Linux/macOS: `export HF_ENDPOINT=https://hf-mirror.com`

### 配置

复制 `.env.example` 为 `.env`，填入自己的 Key：

```
DEEPSEEK_API_KEY=sk-your-key
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
```

### 命令行问答

```bash
python scripts/ask.py "公司不交社保，我能主张什么"
```

输出包含：改写后的检索式、检索到的条文（带相似度）、答案、引用。

### Web 界面

```bash
python web/main.py
# 浏览器打开 http://127.0.0.1:8000
```

### 跑评估

```bash
# 检索（无需 API Key）
python scripts/retrieve.py --eval data/eval/law_eval_60.jsonl --k 10
python scripts/eval.py --gold data/eval/law_eval_60.jsonl \
    --pred data/eval/pred_retrieval.jsonl --k 10 --retrieval-only

# 完整问答
python scripts/generate.py --limit 1
```

## 系统架构

```
问题 ──[LLM 改写]──> 法律术语检索式 ──[embedding]──> 查询向量
                                                      │
法条语料 ──[embedding]──> 向量库 ──[余弦相似度]──> Top-K 条文
                                                      │
                              问题 + Top-K 条文 ──[LLM]──> 答案 + 引用
                                                      │
                                                [eval] 指标计算
```

关键设计：**改写只作用于检索，不作用于生成**。生成阶段喂给模型的是用户原问题，避免改写引入的语义偏差污染答案。

## 评估结果

评估集 60 条（10 条人工撰写 + 50 条 LLM 生成后人工校准术语密度），覆盖劳动合同法、劳动法、社会保险法、民法典四部法律。

| 指标 | baseline（单跳向量检索） | + Query 改写 | 变化 |
|---|---|---|---|
| Recall@5 | 0.6639 | **0.8472** | +18.3pp |
| Recall@10 | 0.7889 | **0.8722** | +8.3pp |
| MRR@10 | 0.5668 | **0.7228** | +15.6pp |
| Citation P | 0.4833 | 0.4886 | +0.5pp |
| Citation R | 0.6639 | **0.8472** | +18.3pp |
| Answer Accuracy | 0.6500 | **0.8333** | +18.3pp |

答案正确率由 LLM-as-judge 标注，并人工抽查 12 条核对。样本量偏小，指标存在 ±5% 量级波动。

### 消融实验

| 方案 | Recall@5 | Recall@10 | MRR@10 | 结论 |
|---|---|---|---|---|
| baseline：单跳向量检索 | 0.4333 | 0.5333 | 0.2694 | — |
| + Query 改写 | **0.7500** | 0.7500 | **0.6950** | 显著有效 |
| + 混合检索（BM25） | 0.6417 | **0.9000** | 0.6476 | 召回更全，但 top-5 排序变差 |
| + Reranker（bge-reranker-base） | 0.5667 | 0.7750 | 0.6167 | 负结果：reranker 反而打乱排序 |

> 消融实验基于早期 10 条样本，方向可信，绝对值待更大样本复验。

### 失败案例

| 案例 | 现象 | 原因 |
|---|---|---|
| 「公司让我签空白劳动合同有风险吗」 | 改写后仍召回不到第 10/16/82 条，模型回答「依据现有条文无法确定」 | 法条中无「空白合同」一词，语义与字面都难匹配 |
| 「公司拖着工资不发我能直接辞职吗」 | 第 38 条只进 Top-10、未进 Top-5 | 召回到了但排序不够靠前 |
| 混合检索 | Recall@10 提升到 0.90，但 MRR 和 top-5 下降 | BM25 把正确条文推进了候选池，但打乱了排序 |
| Reranker | 精排后所有指标不升反降 | 小候选池（20 条）上 cross-encoder 判断不稳定 |

## 数据

`data/corpus/laws_corpus.jsonl` 收录四部法律的现行条文，共 1563 条，字段：

```json
{"doc_id": "doc_ldht_37", "law": "中华人民共和国劳动合同法", "article_no": 37,
 "citation": "《中华人民共和国劳动合同法》第37条", "text": "第三十七条　..."}
```

数据可通过 `python scripts/fetch_laws.py` 重新抓取（含对官方接口的完整处理：法律检索、详情、签名下载、docx 解析）。

## 项目结构

```
legal-rag-qa/
├── README.md
├── PROJECT_GUIDE.md           # 完整项目说明（原理、开发过程、取舍）
├── GETTING_STARTED.md         # 详细上手清单
├── requirements.txt
├── .env.example
├── .vscode/                   # 调试 / 任务 / 扩展推荐
├── docs/schema.md             # 评估集字段与评分标准
├── data/
│   ├── corpus/                # 法条语料
│   ├── index/                 # 向量索引（1563×512）
│   └── eval/                  # 评估集与各阶段结果
├── web/
│   ├── main.py                # FastAPI 后端
│   └── static/index.html      # 前端页面
└── scripts/
    ├── fetch_laws.py          # 抓取法规条文
    ├── build_index.py         # 语料 -> 向量索引
    ├── rewrite_queries.py     # 口语问题 -> 法律术语
    ├── retrieve.py            # 向量检索 Top-K
    ├── retrieve_hybrid.py     # 向量 + BM25 混合检索（实验）
    ├── rerank.py              # cross-encoder 精排（实验，负结果）
    ├── generate.py            # LLM 生成答案与引用
    ├── ask.py                 # 单问题问答 CLI
    ├── judge.py               # LLM-as-judge 评分
    ├── eval.py                # 指标计算
    ├── check_dataset.py       # 评估集格式校验
    ├── gen_eval_candidates.py # 生成单跳题草稿
    └── gen_multihop_candidates.py # 生成多跳题草稿
```

## 设计取舍

1. **RAG 而非微调**：法条会更新，RAG 改数据即可，微调需重训。
2. **检索与生成分离**：检索模型便宜、可离线；生成模型贵、需联网。分开后可独立替换。
3. **改写不污染生成**：只在检索阶段使用改写后的查询。
4. **不用 FAISS**：1563 条语料，numpy 全量矩阵乘法已是毫秒级，引入向量数据库属于过度工程。
5. **自实现 BM25**：避免 jieba 在 Python 3.12 下的编译依赖，中文用字符 bigram。
6. **保留负结果**：Reranker 实验失败仍保留代码与数据，便于后续复现与改进。

## 已知限制

- 评估集 60 条，其中 50 条由 LLM 生成后校准，非全人工标注
- 答案正确率依赖 LLM-as-judge，存在系统性偏差
- 语料仅覆盖 4 部法律，非全库
- Citation P 偏低（0.49），模型倾向多引用
- 未做并发压测，仅面向单用户小规模使用

## 合规与免责

- 法条数据来自国家法律法规数据库（官方公开数据），仅用于学习研究
- 引用条文请以官方原文为准
- 本项目输出不构成法律意见，正式用途请咨询执业律师
- 请勿提交 `.env` 或 API Key 到公开仓库
