# 保姆级操作手册 · LegalRAG

> 假设你：没申请过 API key、没开过终端、不知道 venv 是啥。
> 照着从上往下做，每步都写了「你会看到什么」和「出错了怎么办」。
> 全部操作在 `D:\deepseekharness\legal-rag-qa` 这个文件夹里。

---

## 0. 先花 2 分钟搞清楚 3 个词

不看也行，但看了后面不懵。

| 词 | 大白话 | 你会碰到它在哪 |
|---|---|---|
| **venv（虚拟环境）** | 给这个项目单独准备的一个 Python，装的库不影响你电脑其他地方 | 项目里的 `.venv` 文件夹 |
| **API key** | 你跟 DeepSeek 服务器之间的“门禁卡”。有了它，程序才能调用收费的 AI | 一串 `sk-` 开头的字符 |
| **环境变量 / .env** | 把 key 存在一个文件里，程序启动时自己读，不用每次手输 | 项目根目录的 `.env` 文件 |

> 为什么要这么麻烦？因为 key 等于钱。直接写死在代码里，哪天代码传到 GitHub 上，别人就能拿你的 key 花你的钱。所以放进 `.env`，并且 `.gitignore` 已经把它排除了。

---

## 1. 申请 DeepSeek API Key（约 10 分钟）

> ⚠️ 网站界面可能和我写的不完全一样（会改版）。**找不到就按文字找相似的按钮**，别死抠位置。

### 1.1 打开网站

浏览器输入：**https://platform.deepseek.com**

你会看到一个登录/注册页。

### 1.2 注册并登录

- 用手机号或邮箱注册
- 登录后进入控制台（能看到「API Keys」「充值」之类的菜单）

### 1.3 看看要不要实名认证

左侧或顶部找「实名认证 / 账号设置」。

- **要求实名就做**：一般上传身份证 + 人脸，几分钟
- 没要求就跳过

> 不实名可能导致额度受限或无法调用，遇到问题先回来看这步。

### 1.4 充值（几块钱就够）

找「充值 / 余额」入口，充 **10 元**。

> 跑完你这 10 条评估大约花 **2 毛钱**。充 10 块能用很久，别充多。

### 1.5 创建 API Key

1. 左侧菜单点 **API Keys**（或「密钥管理」）
2. 点 **创建新密钥 / 创建 API Key**
3. 名字随便填，比如 `legal-rag`
4. 点确定

### 1.6 复制保存（重要！）

创建成功后会弹出一串 `sk-` 开头的字符。

- **只显示这一次**，关了窗口就再也看不到
- 立刻复制，先粘到记事本里存着
- 如果丢了：删掉旧的，重新建一个就行

---

## 2. 把 key 填进项目（约 5 分钟）

### 2.1 打开项目

按 `Win + R`，输入下面这行，回车：

```
code D:\deepseekharness\legal-rag-qa
```

（如果没反应，就直接打开 VS Code，菜单 `文件 → 打开文件夹`，选 `D:\deepseekharness\legal-rag-qa`）

如果弹「是否信任此工作区作者」→ **点信任**。

### 2.2 复制模板文件

1. 在 VS Code 左侧文件列表里，找到 **`.env.example`**
2. 右键 → **复制**（Copy）
3. 右键 → **粘贴**（Paste）
4. 把新文件重命名为 **`.env`**

> 注意是 `.env`，前面有个点，没有后缀名。
> 如果 Windows 不让你改后缀：它是“只改名”，不是改扩展名，直接改就行。

### 2.3 填入你的 key

双击打开 `.env`，把第一行改成你的 key，保存（`Ctrl + S`）：

```
DEEPSEEK_API_KEY=sk-你刚才复制的那一串
DEEPSEEK_BASE_URL=https://api.deepseek.com
DEEPSEEK_MODEL=deepseek-chat
```

**关于第三行模型名**：
- 如果控制台里写的是 `deepseek-flash`，就改成 `deepseek-flash`
- 拿不准就先留 `deepseek-chat`，跑的时候报错再改（报错怎么处理见第 5 节）

### 2.4 确认文件确实存在

在 VS Code 左侧能看到 `.env` 这个文件，且打开后 key 是对的，这一步就算完。

> 文件名前面那个点是正常的，`.env` 就是这种写法。有些系统默认隐藏以点开头的文件，VS Code 一般会显示。

---

## 3. 跑第一条（约 1 分钟）

### 3.1 打开终端

VS Code 里按 **`Ctrl + 反引号`**（反引号是 `Esc` 下面那个键，和 `~` 同一个键）。

底部会弹出一个终端面板。

### 3.2 确认你在项目目录

终端提示符里应该能看到 `legal-rag-qa`。如果看不到，输入：

```powershell
cd D:\deepseekharness\legal-rag-qa
```

### 3.3 执行（完整复制这一行，回车）

```powershell
.\.venv\Scripts\python.exe scripts\generate.py --limit 1
```

### 3.4 你会看到什么

**成功**：大概几秒到十几秒后，打印一行类似：

```
[1/1] law-0001 引用 2 条

[完成] 1 条 -> data\eval\pred_generated.jsonl
下一步: answer_correct 需要人工或 judge 脚本标注，再跑 eval.py
```

**失败**：看第 5 节的报错对照表。

> 为什么先跑一条？因为一条只花几分钱，能立刻验证 key、模型名、网络三件事都对。全量跑完再发现 key 错就白折腾了。

---

## 4. 跑全量、标答案、出指标

### 4.1 全量生成

```powershell
.\.venv\Scripts\python.exe scripts\generate.py
```

预期约 1 分钟，10 条全部出答案。

### 4.2 人工标答案

1. 在 VS Code 打开 `data\eval\pred_generated.jsonl`
2. **另存为** `data\eval\pred_evaluated.jsonl`（菜单 文件 → 另存为）
3. 每一行末尾，在最后的 `}` 前面加一个字段。

改之前长这样（每行是一整条 JSON）：

```json
{"id": "law-0001", "retrieved_doc_ids": [...], "answer": "...", "citations": [...]}
```

改之后：

```json
{"id": "law-0001", "retrieved_doc_ids": [...], "answer": "...", "citations": [...], "answer_correct": 1}
```

**打几分**：拿 `data\eval\sample.jsonl` 里同一条的 `answer` 去对照：

| 分数 | 什么情况 |
|---|---|
| `1` | 结论对，引用的条文也能支撑结论 |
| `0.5` | 结论对但漏了关键条件，或引用不全 |
| `0` | 结论错，或者引用和结论对不上 |

> 每行都要加，10 行加 10 次。这是体力活，但 10 条几分钟就完了。

### 4.3 出完整指标

```powershell
.\.venv\Scripts\python.exe scripts\eval.py --gold data\eval\sample.jsonl --pred data\eval\pred_evaluated.jsonl --k 10
```

**预期输出**（数字会不一样）：

```
样本数: 10   Top-K: 10

Recall@10        0.5333
MRR@10           0.2694
Answer Accuracy 0.7000
Citation P      0.8500
Citation R      0.8000
```

把这段复制发我，我帮你填进 README。

---

## 5. 报错对照表（收藏这段）

| 你看到的报错 | 原因 | 怎么修 |
|---|---|---|
| `[错误] 没有 DEEPSEEK_API_KEY` | `.env` 没建 / 没保存 / 文件名不对（比如叫 `.env.txt`） | 检查文件名是不是正好 `.env`，打开确认 key 在里面，`Ctrl+S` 保存 |
| `AuthenticationError` / `401` / `Invalid API key` | key 复制错了，或者多了空格/引号 | 重新复制一次 key，注意别带前后空格 |
| `Model Not Exist` / `404` / `model not found` | 模型名不对 | 把 `.env` 里 `DEEPSEEK_MODEL` 换成控制台显示的名字 |
| `Insufficient Balance` / `402` | 余额不够 | 去平台充值 |
| `Connection error` / `timed out` | 网络问题 | 重跑一次；还不行检查代理/VPN |
| `ModuleNotFoundError: No module named 'openai'` | 没装 openai | 跑 `.\venv\Scripts\python.exe -m pip install openai` |
| `python : 无法将「python」项识别为...` | 用了裸 `python`，系统里没有 | **一律用 `.\.venv\Scripts\python.exe`**，别用裸 `python` |
| `无法加载文件 ...Activate.ps1，因为在此系统上禁止运行脚本` | PowerShell 执行策略 | `Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass` 后重试 |
| `ReplaceFileW EIO` | VS Code 正开着那个文件，脚本改不了 | 关掉该文件，或重启 VS Code，再跑 |
| 终端里中文是乱码 | 编码问题 | 不影响结果，忽略即可；实在难受就 `chcp 65001` |

---

## 6. 几条不能忘的注意事项

1. **`.env` 永远不要发到网上**，包括 GitHub、截图、微信。
2. `git add .` 之前一定 `git status` 看一眼，确认没把 `.env` 带上去。
3. 跑生成前**先 `--limit 1`**，别一上来全量。
4. 别把 `.env` 里的 key 贴给任何人——包括我。我这边用不到你的 key。
5. 法条引用务必自己核对原文，这是项目诚信底线。

---

## 7. 我还是卡住了怎么办

按顺序做：

1. 把**终端里完整的报错**（从第一行到最后一行）复制下来
2. 回来告诉我「卡在第几步 + 报错原文」
3. 我按报错帮你定位，不用你自己猜

---

## 附：文件速查

```
legal-rag-qa/
├── GETTING_STARTED.md        # 本文件
├── README.md                 # 项目说明 + 指标表
├── .env.example              # 复制成 .env 再填 key
├── .vscode/                  # VS Code 配置
├── docs/schema.md            # 评估集字段说明
├── data/
│   ├── corpus/laws_corpus.jsonl   # 1563 条法条
│   ├── index/                     # 向量索引
│   └── eval/sample.jsonl          # 评估集 10 条
└── scripts/
    ├── fetch_laws.py         # 抓法条
    ├── build_index.py        # 建索引
    ├── retrieve.py           # 检索
    ├── generate.py           # 调 DeepSeek 生成
    ├── eval.py               # 算指标
    └── check_dataset.py      # 校验评估集
```
