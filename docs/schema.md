# 评估集字段设计与评分标准

## 1. 为什么要自己设计 schema

公开的中文法律 QA 数据集，标注粒度、问法、引用规范往往与本任务不匹配。评估集必须**明确定义什么算「对」**，否则指标无法比较，结论也无从复现。

## 2. 一行一条，JSONL 格式

每个文件是 JSONL（每行一个 JSON 对象），不要写成 JSON 数组——大文件逐行读取更稳。

### 2.1 字段表

| 字段 | 类型 | 必填 | 说明 |
|---|---|---|---|
| `id` | string | ✅ | 唯一标识，建议 `law-0001` 形式 |
| `question` | string | ✅ | 用户真实口吻提问，别写成法条标题 |
| `answer` | string | ✅ | 标准答案（人工撰写，可含概括） |
| `citations` | string[] | ✅ | 标准引用，如 `["《劳动合同法》第三十七条"]` |
| `gold_doc_ids` | string[] | ✅ | 检索黄金文档 ID，与法规库中的 doc_id 对应 |
| `difficulty` | enum | ✅ | `easy` / `medium` / `hard` |
| `question_type` | enum | ✅ | `single_hop` / `multi_hop` / `comparison` / `numeric` |
| `requires_decomposition` | bool | ✅ | 是否需要拆子问题，用来验证拆解模块的价值 |
| `notes` | string | ❌ | 为什么这么标、坑在哪 |
| `is_placeholder` | bool | ❌ | 示例数据标记，真实数据请删除 |

### 2.2 `difficulty` 怎么定

| 档位 | 标准 |
|---|---|
| easy | 单条法规直接能找到答案 |
| medium | 需要 2 个以上条款组合，或需要理解口语化表述 |
| hard | 需要跨法/多跳、涉及例外条款、或问题本身有歧义 |

### 2.3 `question_type` 怎么定

- `single_hop`：一个条款能答
- `multi_hop`：要先答 A 再答 B（如「能不能辞职」+「辞职后工资怎么算」）
- `comparison`：比较两种情形（如「试用期 vs 正式期」）
- `numeric`：涉及具体天数、金额、年限

## 3. 评估集构建流程（500 条的活怎么干）

1. **先攒 50 条**：挑你熟悉的领域，人工写，保证质量
2. **再扩到 500**：按 `question_type` 和 `difficulty` 分桶，每桶至少 30 条，避免分布偏斜
3. **反查泄漏**：确认标准答案不是从模型输出里抄的
4. **交叉复核**：隔一天自己再读一遍，标准答案是否真的唯一正确

> 500 条里建议分布：single_hop 40%、multi_hop 30%、comparison 20%、numeric 10%；hard 不少于 20%。

## 4. 评分标准（答案正确率怎么打）

对每条预测的答案给三档：

| 判定 | 标准 |
|---|---|
| ✅ 正确 | 结论正确，且引用的条款能支撑结论 |
| ⚠️ 部分正确 | 结论对但漏了关键条件，或引用不完整 |
| ❌ 错误 | 结论错，或引用与结论不符 |

**答案正确率 = (✅ 数 + 0.5 × ⚠️ 数) / 总数**

引用准确率（Citation Precision）= 预测引用中命中标准引用的比例；
引用召回率（Citation Recall）= 标准引用被预测覆盖的比例。

## 5. 预测结果文件（给 eval.py 用）

`sample_predictions.jsonl` 每行：

| 字段 | 类型 | 说明 |
|---|---|---|
| `id` | string | 对应评估集 |
| `retrieved_doc_ids` | string[] | 系统检索出的文档 ID，**按相关性排序** |
| `citations` | string[] | 系统答案引用的条款 |
| `answer_correct` | number | 0 / 0.5 / 1，对应上面的三档 |

> 真实跑的时候，`answer_correct` 由人工标注或 LLM-as-judge 产出，别让模型自己给自己打分当最终指标。
