# LegalRAG · 中文法规领域的 Agentic RAG 问答系统

> 面向中文法律法规的检索增强问答：给出答案，并标注条款出处；配一套可复现的量化评估。

**状态：骨架（Skeleton）** — 本项目是为你按「AI 算法实习」方向定制的脚手架。

> ⚠️ 所有 `<!-- TODO -->` 和 `xx` 都是占位，**必须用你实测的数字替换**。简历和面试里出现没跑过的数字，一问就穿帮。

---

## 0. 一句话介绍

用户提出一个具体的法律问题（如「公司拖欠工资还能不能直接辞职」），系统从法规库检索相关条款，必要时把问题拆成子问题做多跳检索，最后生成**带条款引用**的答案；系统在自建的 500 条评估集上给出检索召回、引用准确、答案正确、延迟等指标。

---

## 1. 为什么做这个（面试必问，写清楚）

- **真实问题**：<!-- TODO 一句话，谁在什么场景下痛。例：劳动者/小微企业咨询法规时，通用模型答案不给出处，且会编造条文 -->
- **现有方案的不足**：
  - 通用大模型：<!-- TODO 易幻觉、无法溯源 -->
  - 朴素 RAG：<!-- TODO 单跳检索，遇到「要不要+怎么办」这类复合问题召回不全 -->
- **我的切入点**：<!-- TODO 例如：问题拆解 + 重排序 + 引用校验 -->

---

## 2. 系统设计

### 2.1 流程

```
用户问题
  └─> [1] 问题改写 / 子问题拆解
        └─> [2] 向量检索 Top-K（法规库）
              └─> [3] Reranker 重排序
                    └─> [4] 生成（带引用）
                          └─> [5] 引用校验（答句中的条款是否真在上下文中）
```

### 2.2 baseline vs 改进版

| 版本 | 检索 | 生成 | 说明 |
|---|---|---|---|
| baseline | 单跳向量检索 Top-5 | prompt 直出 | 最朴素的 RAG |
| 改进版 | 子问题拆解 + 双路检索，合并后重排 | 强制引用格式 | 你的主方案 |

<!-- TODO 把「双路」「合并」这些词替换成你实际做的做法 -->

### 2.3 数据与评估集

- **法规库来源**：<!-- TODO 例：国家法律法规数据库（flk.npc.gov.cn）公开条文，注意仅用于研究，注明来源与采集日期 -->
- **评估集**：`data/eval/sample.jsonl`，共 **xx** 条，字段设计见 [`docs/schema.md`](docs/schema.md)
- **为什么自建评估集**：<!-- TODO 公开的中文法律 QA 数据不适合本任务（如覆盖粒度不同）；自建才能对准「要不要+怎么办」的复合问法 -->

---

## 3. 评估结果

> 当前进度：检索 + 生成全链路已跑通（1563 条真实法条 / bge-small-zh-v1.5 / deepseek-chat）。以下为真实基线。

| 指标 | baseline（单跳向量检索） | 改进版（+Query 改写） | 变化 |
|---|---|---|---|
| Recall@5 | 0.6639 | **0.8472** | +0.1833 |
| Recall@10 | 0.7889 | **0.8722** | +0.0833 |
| MRR@10 | 0.5668 | **0.7228** | +0.1560 |
| 引用准确率（Citation P） | 0.4833 | 0.4886 | +0.0053 |
| 引用召回率（Citation R） | 0.6639 | **0.8472** | +0.1833 |
| 答案正确率 | 0.6500 | **0.8333** | +0.1833 |
| 延迟 P50 / P99 | 未测 | 未测 | — |

> 评估集：**60 条**（10 条人工撰写 + 50 条 LLM 生成后人工校准术语密度）。
> 答案正确率由 LLM-as-judge 标注，并人工抽查 12 条核对。样本量仍偏小，指标有 ±5% 量级波动。

> 改进手段：检索前用 LLM 把口语问题改写为法律术语检索式（如「拖着工资不发」→「未及时足额支付劳动报酬」）。改写只作用于检索，生成阶段仍用原问题。
> 剩余失败点：`law-0009`（空白劳动合同）改写后仍未召回第 10/16/82 条，`law-0001` 的第 38 条只进了 top-10 未进 top-5。

> 注：10 条里 4 条未检索到标准条文，导致模型按规则回答「依据现有条文无法确定」。这是检索的锅，不是生成的锅——也正是后续「Query 改写 + 混合检索 + Reranker」要解决的。

### 3.1 指标定义

- **Recall@K**：标准答案对应条款中，被检索进 Top-K 的比例
- **MRR@K**：第一个命中条款排名倒数的均值
- **Citation P/R**：生成答案引用的条款里，有多少是真·标准引用 / 标准引用被覆盖了多少
- **答案正确率**：人工或 LLM-as-judge 按评分标准判定（标准见 `docs/schema.md`）

---

## 4. 消融实验

| 方案 | Recall@5 | Recall@10 | MRR@10 | 答案正确率 | 结论 |
|---|---|---|---|---|---|
| baseline：单跳向量检索 | 0.4333 | 0.5333 | 0.2694 | 0.5000 | —（10 条小样本） |
| + Query 改写 | **0.7500** | 0.7500 | **0.6950** | **0.7500** | 显著有效，检索与答案双升（10 条） |
| + Query 改写 + 混合检索（BM25） | 0.6417 | **0.9000** | 0.6476 | 未测 | 召回更全，但 top-5 排序变差（10 条） |
| + 改写 + 混合 + Reranker | 0.5667 | 0.7750 | 0.6167 | 未测 | 负结果：reranker 反而打乱排序（10 条） |

> 消融实验是在 10 条早期样本上做的初步结论，方向可信、绝对值待 60 条复验。

> Reranker 试了两种查询写法（原问题 / 改写式），都不如纯改写向量，暂不采用。换更大 reranker 之前，先把评估集扩到 50 条再判断，避免在 10 条样本上过拟合。

---

## 5. 失败案例分析（这一节面试官很爱看）

| 案例 ID | 问的是什么 | 错在哪 | 原因分析 | 我会怎么修 |
|---|---|---|---|---|
| law-xxxx | <!-- TODO --> | <!-- TODO --> | <!-- TODO --> | <!-- TODO --> |

> 有诚实的失败分析，比全是漂亮数字可信得多。

---

## 6. 快速开始

```powershell
# 0. 激活虚拟环境（Windows PowerShell）
.\.venv\Scripts\Activate.ps1

# 1. 校验评估集格式
python scripts/check_dataset.py data/eval/sample.jsonl

# 2. 用示例预测结果跑一遍评估（验证链路通）
python scripts/eval.py --gold data/eval/sample.jsonl `
                       --pred data/eval/sample_predictions.jsonl --k 10

# 3. 构建向量索引（国内网络先设模型镜像）
$env:HF_ENDPOINT = "https://hf-mirror.com"
python scripts/build_index.py --corpus data/corpus/sample_corpus.jsonl

# 4. 真实检索 + 只看检索指标
python scripts/retrieve.py --eval data/eval/sample.jsonl --k 10 `
                           --out data/eval/pred_retrieval.jsonl
python scripts/eval.py --gold data/eval/sample.jsonl `
                       --pred data/eval/pred_retrieval.jsonl `
                       --k 10 --retrieval-only
```

### Web 版（本地）

```powershell
.\.venv\Scripts\python.exe web\main.py
# 浏览器打开 http://127.0.0.1:8000
```

页面包含：输入框、示例问题、改写后的检索式、答案与引用、检索到的 Top-5 条文。

> 上面两步不需要任何依赖，纯标准库就能跑通，先确保评估链路是对的。

<!-- TODO 之后补：真实系统的启动方式、依赖安装、索引构建 -->

---

## 7. 项目结构

```
legal-rag-qa/
├── README.md
├── requirements.txt
├── .vscode/                   # VS Code 工程配置（调试/任务/扩展推荐）
├── .venv/                     # 虚拟环境（不入库）
├── docs/
│   └── schema.md              # 评估集字段与评分标准
├── data/
│   ├── corpus/
│   │   ├── sample_corpus.jsonl     # 20 条小样例（快速验证链路）
│   │   └── laws_corpus.jsonl       # 1563 条真实法条
│   ├── raw/                        # 抓取的原始 docx（不入库）
│   ├── index/                      # 向量索引（1563×512）
│   └── eval/
│       ├── law_eval_60.jsonl       # 主评估集（60 条）
│       ├── sample.jsonl            # 早期 10 条小样本
│       └── pred_*.jsonl            # 各阶段检索/生成/评估结果
├── web/
│   ├── main.py                # FastAPI 后端（/ask 接口）
│   └── static/index.html      # 前端页面
└── scripts/
    ├── fetch_laws.py          # 从 flk.npc.gov.cn 抓取法规条文
    ├── build_index.py         # 语料 -> 向量索引
    ├── rewrite_queries.py     # 口语问题 -> 法律术语检索式
    ├── retrieve.py            # 查询 -> Top-K 检索
    ├── retrieve_hybrid.py     # 向量 + BM25 混合检索（实验）
    ├── rerank.py              # cross-encoder 精排（实验，负结果）
    ├── generate.py            # 调 DeepSeek 生成答案+引用
    ├── ask.py                 # 单问题问答 CLI
    ├── judge.py               # LLM-as-judge 打分
    ├── eval.py                # 指标计算
    ├── check_dataset.py       # 评估集格式校验
    ├── gen_eval_candidates.py     # 批量生成单跳题草稿
    └── gen_multihop_candidates.py # 生成多跳题草稿
```

<!-- TODO 真实系统补：src/、data/corpus/、notebooks/ -->

---

## 8. 已知问题 / 路线图

- [ ] 法规库增量更新
- [ ] 引用校验从「字符串匹配」升级为「语义核对」
- [ ] 把评估集扩到 1000 条
- [ ] 加一个最小可用的 Web 界面

---

## 9. 面试自检（自己问自己）

- [ ] 为什么用 reranker，不用更大的 Top-K？
- [ ] 评估集怎么保证不和训练/提示词泄漏？
- [ ] 子问题拆解失败时，系统行为是什么？
- [ ] 延迟和召回怎么权衡的，数字依据是什么？
- [ ] 如果甲方要求「答案必须 100% 有出处」，你会怎么改？
