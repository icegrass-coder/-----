# RAG 学习笔记 —— 从零手搓一个完整 RAG 系统

> 本文记录一次完整的 RAG（Retrieval-Augmented Generation，检索增强生成）学习与实践过程。
> 从空目录开始，到「本地文档 → 向量库 → 本地小模型自动作答」全链路跑通。
> 文档示例使用 `test20261211/data/峨眉山讲解词.docx`。

---

## 目录

1. [环境与依赖清单](#一环境与依赖清单)
2. [RAG 是什么：完整链路](#二rag-是什么完整链路)
3. [环节一：文档加载器](#三环节一文档加载器)
4. [环节二：数据清洗](#四环节二数据清洗)
5. [环节三：文本分割器](#五环节三文本分割器)
6. [环节四：Text Embedding](#六环节四text-embedding)
7. [环节五：向量数据库 Milvus](#七环节五向量数据库-milvus)
8. [环节六：检索 + 生成](#八环节六检索--生成)
9. [峨眉山项目创建全过程](#九峨眉山项目创建全过程)
10. [文件清单](#十文件清单)
11. [运行步骤](#十一运行步骤)
12. [实测数据记录](#十二实测数据记录)
13. [踩坑清单](#十三踩坑清单)
14. [后续优化方向](#十四后续优化方向)
15. [术语速查](#十五术语速查)

---

## 一、环境与依赖清单

### 1.1 基础环境

| 组件 | 版本 | 说明 |
|---|---|---|
| Python | 3.12.16（`.venv`） | 虚拟环境在 `c:\Users\33633\Desktop\model\.venv` |
| Docker | 29.9.3（Docker Desktop） | 跑 Milvus 三件套 |
| Ollama | 0.40.22 | 本地跑 LLM 和 embedding |
| Milvus | 2.6.4（standalone） | 向量数据库 |

### 1.2 Python 依赖

```bash
pip install langchain langchain-core langchain-community langchain-text-splitters
pip install langchain-ollama langchain-milvus pymilvus
pip install unstructured python-docx pymupdf
pip install jieba jionlp rank-bm25
pip install spacy
```

装到的关键版本：

| 包 | 版本 | 用途 |
|---|---|---|
| `langchain-milvus` | 0.4.0 | LangChain 的 Milvus 集成 |
| `pymilvus` | 3.0.4 | Milvus 官方 SDK |
| `unstructured` | 0.27.39 | docx/pdf 结构化解析 |
| `python-docx` | 1.2.0 | docx 底层读写 |
| `pymupdf` | 2.2 | PDF 解析（含 pymupdf4llm） |
| `rank-bm25` | 0.2.2 | 关键词检索 |
| `jieba` | 0.42.1 | 中文分词 |
| `jionlp` | 1.5.33 | 中文文本清洗 |
| `spacy` | 3.8.21 + `en_core_web_sm` 3.8.0 | unstructured 依赖 |

> 注意：`unstructured` 首次 partition 会尝试联网下载 spaCy 英文模型，
> 离线或证书异常时会报 `CERTIFICATE_VERIFY_FAILED`。提前用 pip 装 wheel 即可：
> ```bash
> pip install https://github.com/explosion/spacy-models/releases/download/en_core_web_sm-3.8.0/en_core_web_sm-3.8.0-py3-none-any.whl
> ```

### 1.3 本地模型（Ollama）

| 模型 | 体积 | 用途 |
|---|---|---|
| `qwen3-embedding:0.6b` | 639 MB | 文本 → 1024 维向量 |
| `qwen3.5:4b` | 3.3 GB | 根据检索结果生成答案 |

```bash
ollama pull qwen3-embedding:0.6b
ollama pull qwen3.5:4b
ollama list
```

---

## 二、RAG 是什么：完整链路

RAG = **检索（Retrieval）+ 生成（Generation）**。核心思想：模型不用记住你的资料，
提问时先去你的资料库里"翻书"，把相关段落塞进 prompt，再让模型基于这些段落回答。

```
【建库阶段：一次性】
  原始文档 (docx/pdf/html/...)
        ↓ ① 文档加载器 loader
  List[Document]
        ↓ ② 数据清洗 clean
  List[Document]（干净文本）
        ↓ ③ 文本分割器 splitter
  List[chunk]
        ↓ ④ Embedding 模型
  List[vector]（如 1024 维）
        ↓ ⑤ 向量数据库（存 + 建索引）
  Milvus Collection

【问答阶段：每次提问】
  用户问题
        ↓ ④ 同一个 Embedding 模型
  查询向量
        ↓ ⑤ 相似度检索 top-k
  k 个最相关的 chunk
        ↓ ⑥ 拼进 prompt
  答案（可标注出处）
```

**两个阶段必须使用同一个 embedding 模型**，否则向量空间不对齐，检索结果等于随机。

### 本项目用到的具体组件

| 环节 | 本项目选型 | 对应脚本 |
|---|---|---|
| ① 加载 | `UnstructuredWordDocumentLoader` | 全部 |
| ② 清洗 | `jionlp.clean_text`（docx 结构完好，无需修折行） | — |
| ③ 切分 | `RecursiveCharacterTextSplitter` 500/75 + 按 `Heading 1` 分组 | `rag_milvus_demo.py` |
| ④ Embedding | `qwen3-embedding:0.6b`（1024 维） | 全部 |
| ⑤ 向量库 | Milvus 2.6.4（COSINE + AUTOINDEX） | `rag_milvus_demo.py` |
| ⑥ 生成 | `qwen3.5:4b`（temperature=0） | `rag_answer_demo.py` |

---

## 三、环节一：文档加载器

### 3.1 唯一职责

> **把任意来源的东西，统一变成 `List[Document]`。**

`Document` 只有两个字段：

```python
Document(
    page_content="峨眉山位于四川省乐山市境内……",   # 参与切分/向量化的文本
    metadata={                                    # 附加信息，不参与语义计算
        "source": "...\\峨眉山讲解词.docx",
        "category": "Title",
        "style_name": "Heading 1",
    },
)
```

`metadata` 有三大用途：**答案标注引用来源**、**按条件过滤检索**、**调试定位问题块**。

### 3.2 统一接口

| 方法 | 说明 |
|---|---|
| `load()` | 一次性返回 `List[Document]` |
| `lazy_load()` | 生成器，大文件不爆内存 |
| `aload()` / `alazy_load()` | 异步版本 |

**这才是 LangChain 在这一步的价值**：换数据源只改构造 loader 的那一行，
后面切分、向量化、入库全部不用动。

```python
docs = PyPDFLoader("a.pdf").load()                          # PDF
docs = TextLoader("a.txt", encoding="utf-8").load()          # 纯文本
docs = CSVLoader("a.csv").load()                             # CSV，一行一个 Document
docs = WebBaseLoader("https://example.com").load()           # 网页
docs = DirectoryLoader("./data", glob="**/*.pdf",
                       loader_cls=PyPDFLoader).load()        # 整个目录
```

### 3.3 `len(docs)` 到底等于什么

**= loader 切出了多少个 Document**，不是"页数"。

| Loader | `len()` 的含义 | 峨眉山讲解词实测 |
|---|---|---|
| `PyMuPDFLoader` | 页数（1 页 = 1 个 Document） | — |
| `UnstructuredWordDocumentLoader(mode="paged")` | 页数（docx 无真实分页） | **1** |
| `UnstructuredWordDocumentLoader(mode="elements")` | 段落/元素数 | **53** |
| `TextLoader` | 永远 1 | — |
| `CSVLoader` | 行数 | — |
| `DirectoryLoader` | 文件数 | — |

### 3.4 三种 mode 的差异

| mode | 结果 | 适用场景 |
|---|---|---|
| `single` | 整篇压成 1 个 Document，段落用 `\n\n` 拼接 | 只要纯文本 |
| `paged` | 按页合并 | 文档天然分页 |
| `elements` | 1 个段落 = 1 个 Document，保留 category | **要按标题切分、要过滤页眉页脚** |

> 峨眉山讲解词：`paged` → 1 个，`elements` → 53 个。
> 用的是同一份文件，只是粒度参数不同。

### 3.5 元素边界 = 非空段落（不是"有换行"）

Word 里三种"换行"，命运完全不同：

| 操作 | XML | 结果 |
|---|---|---|
| 按 Enter | 新的 `<w:p>` | ✅ 产生新元素 |
| 按 Shift+Enter | 段落内 `<w:br/>` | ❌ 不产生新元素，只在文本里留 `\n` |
| 连按两次 Enter（空行） | 空 `<w:p>` | ❌ 被丢弃 |

实测：4 个段落（含 1 个空段落）→ 3 个元素，其中一段内部有 `\n` 仍属同一元素。

**结论**：`elements` 模式下「一个非空段落 = 一个元素」。
"有换行就是一个元素"只在 CSV 这种"一行一条记录"的格式里成立。

### 3.6 元素分类规则（源码逻辑）

位置：`.venv/Lib/site-packages/unstructured/partition/docx.py`，按顺序命中即返回：

```
① 文本为空？          → 丢弃，不产生元素
② 是列表项？          → ListItem
③ 样式名查映射表？     → Heading 1~9 / Title / Subtitle → Title
                       → List / List Bullet / List Number → ListItem
                       → Normal 不在表里 → 继续
④ 文本特征猜测？       → Address / EmailAddress / NarrativeText
⑤ 全不中？            → 兜底 Text（LangChain 显示为 UncategorizedText）
```

峨眉山讲解词的 53 条分布：

| category | 数量 | 来源 |
|---|---|---|
| `Title` | 10 | 10 个 `Heading 1` 章节标题 |
| `ListItem` | 5 | 5 条 `List Bullet` 安全提示 |
| `NarrativeText` | 1 | 大字号标题 |
| `UncategorizedText` | 37 | 副标题 + 36 个正文段落（`Normal` 兜底） |

> **重要结论**：第 ④ 步的文本启发式是为英文设计的（全大写比例、英文句子数、POS 动词），
> 中文正文基本全部落空 → 37 条都挤进兜底类。
> **所以中文文档里 `category` 几乎没有区分力，要用 `style_name` 或自己写正则。**

### 3.7 四个常见坑

1. **`load()` 成功 ≠ 内容可用**：扫描版 PDF 全是图片，抽出空字符串，必须上 OCR。
2. **表格会丢结构**：`paged` 下表格被拼成一串无分隔文字；需要 `elements` + 单独处理 `Table`。
3. **图片永远不会变成文字**；页眉页脚会混进正文。
4. **大文件别用 `load()`**：用 `lazy_load()` + 切分逐条处理。

---

## 四、环节二：数据清洗

### 4.1 清洗发生在两个层面

```
加载 → 【层1：结构过滤】→ 【层2：文本清洗】→ 切分
        整块丢弃           块内字符改写
```

**两层不是"粗筛→细筛"，而是两个正交的维度：**

| | 结构过滤 | 文本清洗 |
|---|---|---|
| 作用单位 | 整个 Document | Document 内部的字符 |
| 动作 | 保留 or 丢弃 | 改写内容，元素数量不变 |
| 类比 | 挑菜（烂叶整片扔） | 洗菜（冲掉泥沙） |

### 4.2 层 1：结构过滤

```python
SKIP_CATEGORIES = {"Header", "Footer", "PageNumber"}
filtered = [d for d in docs if d.metadata.get("category") not in SKIP_CATEGORIES]
```

页眉页脚页码会**每页重复一遍**，在向量库里形成"高分垃圾"（同一页脚被反复命中）。

> 注意：**不能过滤 `UncategorizedText`**——中文正文全在这个兜底类里，一过滤就全没了。
> 判断该不该过滤，先看占比：
> ```python
> import collections
> print(collections.Counter(d.metadata.get("category") for d in docs))
> ```

### 4.3 层 2 方案 A：正则修 PDF 折行（关键）

PDF 里没有"段落"概念，只有一行行按坐标摆放的文字块。
**视觉上每一行都会变成一个 `\n`**，所以一句"这会造成版本不兼容"可能抽成 `这\n会造\n成版本\n不兼容`。

```python
text = text.replace("\r\n", "\n").replace("\r", "\n")                    # 换行符归一

text = re.sub(r"(?<=[\u4e00-\u9fff])\n(?=[\u4e00-\u9fff])", "", text)    # 汉字+换行+汉字 → 删换行
text = re.sub(r"(?<=[，。；：！？、）」』])\n(?=[\u4e00-\u9fff])", "", text)  # 标点后折断 → 删换行
text = re.sub(rf"({_SECTION_HEADERS})(?=[\u4e00-\u9fff])", r"\1\n", text) # 标题词后补回换行
text = re.sub(r"\n{3,}", "\n\n", text)                                   # 多个空行压成一个段落分隔
```

`(?<=...)` / `(?=...)` 是零宽断言：只"看"不"吃"，所以 `造\n成` → `造成` 不会丢字。

**取舍**：折行合并干净了，但整页会变成一两个超长段落，`\n\n` 边界消失，
后面切分器只能按 500 字硬切。**清洗越"平"，切分越依赖标题恢复规则是否准确。**

### 4.4 层 2 方案 B：jionlp（中文一键式）

```python
jio.clean_text(text)           # 综合清洗
jio.remove_phone_number(text)  # 只删电话
jio.remove_email(text)         # 只删邮箱
jio.remove_url(text)           # 只删 URL
jio.split_sentence(text)       # 中文真分句（做 chunk 很有用）
```

`clean_text` 实际做了四件事：

1. 全角转半角（`３０７９` → `3079`）——否则分词和 IDF 全被污染
2. 空白归一（`\u3000` → 空格，`\n\n\n\n` → `\n`）
3. 不可见字符清除（零宽空格 `\u200b` 会切断分词）
4. 异常符号归一（破折号、引号等）

**它不做的**：不解码 `&nbsp;` 这类 HTML 实体、不合并重复标点、不纠错、不删页眉页脚。

**风险**：会删电话/邮箱。如果文档是客服手册，400 电话正是关键信息，清洗等于自毁数据。
生产环境通常只挑 `remove_url` 这类确定性规则。

### 4.5 层 2 方案 C：clean-text（参数最细）

```python
from clean_text import clean
cleaned = clean(text, fix_unicode=True, to_ascii=False, lower=False,
                no_line_breaks=False, no_urls=True, no_emails=True,
                no_phone_numbers=True, no_numbers=False, no_digits=False, no_punct=False)
```

**必须 `to_ascii=False`**：该库默认 `to_ascii=True` 会把中文 unidecode 处理，中文基本全毁。

### 4.6 三套方案怎么选

| 方案 | 强项 | 适用 | 弱项 |
|---|---|---|---|
| 正则 | 精准修折行、结构性补丁 | **PDF 提取文本** | 规则会互相干扰 |
| jionlp | 中文友好、一键、能分句 | 中文通用去噪 | 自作主张删电话/邮箱 |
| clean-text | 参数化彻底 | 多语言、精细开关 | 默认毁中文 |

**实战组合**：正则治折行 → clean-text/`remove_url` 治噪声。
`clean_text` 只在确认无关键联系方式时用。

> **本项目情况**：docx 的 `<w:p>` 段落边界本来就正确，
> **不能套用 PDF 的折行修复**，否则会把正确的段落换行删掉。
> 只需做空白/异常字符归一。

---

## 五、环节三：文本分割器

### 5.1 为什么必须切分

- embedding 模型有输入长度上限
- chunk 太大 → 语义被稀释，检索不准
- chunk 太小 → 信息不完整，模型看不懂

### 5.2 基础用法

```python
from langchain_text_splitters import RecursiveCharacterTextSplitter

splitter = RecursiveCharacterTextSplitter(
    separators=["\n\n", "\n", "。", "！", "？", " "],   # 断点优先级，从粗到细
    chunk_size=500,
    chunk_overlap=75,
    length_function=len,
)
chunks = splitter.split_documents(docs)
```

**递归切分**：从最粗的分隔符开始试，切出来仍超长就换下一级更细的分隔符继续切。
这就是 `RecursiveCharacterTextSplitter` 名字的来历。

### 5.3 两个必须理解的真相

**真相 1：`chunk_size` 是上限，不是目标**

峨眉山讲解词实测（盲切）：2842 字 → 7 块，长度 `[462, 464, 483, 483, 485, 471, 236]`。
都不是 500，因为是在 `。` 处停下——**宁可短 20 字，也不劈开一句话**。

**真相 2：`chunk_overlap` 是"最多"，不是"保证"**

实测相邻块的真实重叠：`块0→1: 0，块1→2: 0，块2→3: 72，块3→4: 41，块4→5: 68，块5→6: 67`。

机制：切完一块后从尾部倒着把句子搬进下一块，总字数不超过 75。
**尾部那句话本身超过 75 字就搬不动，重叠归零。**

> 结论：overlap 只在分隔单位是"句子"时有效；分隔单位是整段时直接失效。

### 5.4 `separators` 的坑

```python
# ✗ 错误：写成正则但没开参数，会被当字面字符串，中文实际是硬切
separators=["\n\n", "\n", "(?<=\。！？ )", " ", ""]

# ✓ 方案一：用字面标点（推荐，简单可靠）
separators=["\n\n", "\n", "。", "！", "？", " "]

# ✓ 方案二：真的用正则
RecursiveCharacterTextSplitter(..., is_separator_regex=True)
```

### 5.5 盲切的致命问题：标题被切到上一块末尾

盲切实测块尾：

```
[2] … 气象条件有关。  五、门票与主要消费      ← 标题粘在块 2 尾部
[4] … 非常方便。  八、气候特点与最佳游览季节   ← 同样
[5] … 对着佛像拍摄。  十、结束语              ← 同样
```

后果：问"旺季门票多少钱"时，**标题词在块 2，票价正文在块 3**，
BM25/向量都会优先命中块 2（标题里就有"门票"），可块 2 里根本没有价格。

### 5.6 解法：按标题分组切分（本项目采用）

思路：**先用 `style_name == "Heading 1"` 分组，再在组内递归切，章节名写进 metadata。**

```python
els = UnstructuredWordDocumentLoader(DOC, mode="elements").load()

splitter = RecursiveCharacterTextSplitter(
    separators=["\n\n", "\n", "。", "！", "？", " "],
    chunk_size=500, chunk_overlap=75,
)

chunks, buf, chapter = [], [], "前言"

def flush():                       # 结算上一章
    if not buf:
        return
    for piece in splitter.split_text("\n\n".join(buf)):
        if len(piece) >= 50:       # 过滤过短块
            chunks.append(Document(page_content=piece, metadata={"chapter": chapter}))
    buf.clear()

for el in els:
    if el.metadata.get("style_name") == "Heading 1":
        flush()
        chapter = el.page_content   # 记住新章节名
    else:
        buf.append(el.page_content)
flush()                            # 收尾，别漏最后一章
```

三个设计点：

1. **用 `style_name` 不用 `category`**：37/53 条都是兜底类，`category` 不可信。
2. **`flush()` 在"遇到新标题时"调用**，章节内容不会跨章合并。
3. **`chapter` 写进 metadata**，让每块"自包含"，还能标注出处。

本项目实测：10 块（前言 29 字被过滤），一枚一块，长度 `[219, 311, 469, 327, 284, 269, 257, 191, 188, 167]`。

### 5.7 专用分割器

| 分割器 | 补什么维度 | 说明 |
|---|---|---|
| `MarkdownHeaderTextSplitter` | **结构** | 按 `#` 层级切，标题层级自动进 metadata；缺点：只认 Markdown 标记 |
| `SemanticChunker` | **语义** | 逐句算 embedding，在相似度骤降处断开；缺点：慢、贵、阈值敏感、不可复现 |
| `ChineseRecursiveTextSplitter` | 中文适配 | 修了中文"按字数算长度 + 标点正则"的坑 |
| `LanguageParser` | 代码 | 按函数/类边界切 |
| `TokenTextSplitter` | token 预算 | 严格按 token 数切 |

**SemanticChunker 的工作原理**（本项目未使用，仅为理解）：

```
句1 句2 句3 ──相似度 0.91── 句4 句5 ──0.42── 句6 句7
                          ↑ 断崖，在这里切
              chunk A                        chunk B
```

> **切分和检索用的是同一个"向量相似度"，但方向相反：**
> - 切分（SemanticChunker）= **求异**，找不一样的地方断开
> - 检索 = **求同**，找相似的地方命中
>
> 注意：本项目教材里的切分**没有用到向量**（RecursiveCharacter 只看字符和标点）。

**选型优先级**：

```
有结构（md / Heading / HTML）→ 结构分割器
       ↓ 没有
句子级递归切分（中文标点 + 500/75）  ← 90% 场景止步于此
       ↓ 仍不满意
SemanticChunker（少量高价值文档才值得）
```

### 5.8 参数怎么调

**核心原则**：不是"每块只含单一信息"，而是**每块"自包含（self-contained）"**——
单独拿出来，不看别处也能读懂。标题就是让正文自包含的锚点。

调参顺序不要乱：

```
第 1 步 separators    ← 决定断点质量，最重要
第 2 步 chunk_size    ← 按内容类型定
第 3 步 chunk_overlap ← 最后定，10%~15%
```

`chunk_size` 经验值（中文，单位是字不是 token）：

| 内容类型 | 建议 |
|---|---|
| FAQ、条款、参数表 | 200~300 |
| 讲解词、教程、叙述文 | 400~600 |
| 法律、规范、论文 | 800~1200 |

**不要凭感觉调参，要建评测集**：准备 10~20 个真实问题，测 top-3 里有没有答案块（recall@3）。

---

## 六、环节四：Text Embedding

### 6.1 它做什么

把一段文本映射成一个固定长度的浮点数数组，**语义相近 → 向量距离近**。

```python
from langchain_ollama import OllamaEmbeddings

emb = OllamaEmbeddings(model="qwen3-embedding:0.6b", base_url="http://127.0.0.1:11434")

v = emb.embed_query("峨眉山门票多少钱")        # 单个，用于查询
vs = emb.embed_documents(["句子1", "句子2"])   # 批量，用于入库
```

| 方法 | 用途 | 是否加特殊前缀 |
|---|---|---|
| `embed_query` | 查询侧 | 部分模型会加 `query: ` |
| `embed_documents` | 文档侧 | 部分模型会加 `passage: ` |

### 6.2 qwen3-embedding:0.6b 的实测特征

```
dim = 1024
norm = 1.0000          ← 输出已 L2 归一化
```

语义相似度实测：

```
0.5275   峨眉山门票多少钱  <->  旺季票价一百六十元
0.4556   峨眉山门票多少钱  <->  金顶索道往返一百二十元
0.2321   峨眉山门票多少钱  <->  小明喜欢吃苹果
```

三句话**没有任何字面重叠**，但排序完全符合语义——这就是向量检索区别于 BM25 的本质。

### 6.3 换模型必须遵守的四条

1. **维度变了必须重建集合**（Milvus 的 `FloatVector` 建表时就固定 `dim`）
2. **入库和查询必须同一个模型**（两个空间不对齐 → 结果近乎随机）
3. **度量方式要对齐**（归一化模型用 COSINE/IP；未归一化的要看清文档）
4. **指令前缀**（`bge`、`e5` 需要 `query: ` / `passage: ` 前缀，不加会掉点）

> 实证：把同一份 GGUF 手工注册成 `qwen3-embedding:0.6b` 后，再 `ollama pull` 官方版覆盖，
> 同一句"旺季门票多少钱"对门票章的相似度从 **0.6571 → 0.6131**。
> 权重文件 sha256 完全相同，但打包的模板/pooling 配置有差异。
> **结论：哪怕"同一个模型的不同打包"，也必须重建库。**

### 6.4 可选替代模型

| 模型 | 体积 | 维度 | 适合 |
|---|---|---|---|
| `qwen3-embedding:0.6b`（当前） | 639 MB | 1024 | 中文+多语言，速度快 |
| `bge-m3` | 1.2 GB | 1024 | 中文强、多语言强、长文本 |
| `bge-large-zh-v1.5` | ~1.3 GB | 1024 | 纯中文，成熟稳定 |
| `nomic-embed-text` | 274 MB | 768 | 英文为主，轻量 |
| `mxbai-embed-large` | 670 MB | 1024 | 英文，MTEB 分数高 |
| `qwen3-embedding:4b/8b` | 2.5/4.7 GB | 2560/4096 | 效果更好，但慢很多 |

---

## 七、环节五：向量数据库 Milvus

### 7.1 它解决什么问题

BM25 只能匹配**字面**：「谁是老师」能命中「王老师是一个好老师」，
但「谁是教书的」「谁是搞教育的」就抓瞎。

向量检索把"找相关文档"变成"找空间里最近的向量"——**一个纯数学问题**。

### 7.2 四个能力

| 能力 | 说明 |
|---|---|
| 存 | 一条记录 = `id` + `vector` + `metadata` + `text` |
| 索引 | 建 ANN 索引，这是"快"的唯一来源 |
| 查 | 给查询向量，返回 top-k 最近邻及分数 |
| 过滤 | 查询前按 metadata 过滤，如 `chapter == "五、门票与主要消费"` |

### 7.3 "快"的秘密：HNSW

```
暴力比对：100 万条 × 1024 维 = 每次 10 亿次乘加  ← 不可行

HNSW（分层可导航小世界图）：
        第 2 层（稀疏，跳得远）
    A ──────────────► F ──────────► Z
        第 1 层（中等密度）
    A ──► C ──► F ──► K ──► Z
        第 0 层（全量邻接图）
    A─B─C─D─E─F─G─H─…─Z

查询：上层粗跳到目标附近 → 逐层下降 → 底层局部精找
复杂度：O(log N) 而不是 O(N)
```

代价：用 1%~5% 的精度损失换百倍速度。所以检索结果只能当"候选材料"，不能当"精确答案"。

### 7.4 距离度量

| 度量 | 方向 | 备注 |
|---|---|---|
| **COSINE** | **越大越相似** | qwen3-embedding 用这个 |
| L2（欧氏） | **越小越相似** | 图像常用；Chroma 默认 |
| IP（内积） | 越大越相似 | 归一化后等价于 COSINE |

**数学关系（本项目实测验证）**：

```
向量归一化后：L2² = 2 - 2·cos
验证：0.6942 ≈ 2 - 2×0.6529 = 0.6942  ✅
```

也就是说 L2 和 COSINE 是**同一个东西的两种表达，只是分数方向相反**。

> **踩坑**：`langchain_milvus` 默认是 `AUTOINDEX + L2`（越小越近），
> 而 `Chroma` 的 `similarity_search_with_score` 返回的是 distance（越小越近）。
> 如果按"越大越好"去读，最不相关的会被当成最优。**必须显式指定**：
> ```python
> index_params={"index_type": "AUTOINDEX", "metric_type": "COSINE"}
> ```

### 7.5 Milvus standalone 的三个容器

| 容器 | 作用 | 端口 |
|---|---|---|
| `milvus-etcd` | 元数据（collection、schema、索引参数） | — |
| `milvus-minio` | 对象存储（实际的 segment 数据文件） | 9000 / 9001 |
| `milvus-standalone` | 计算层（接查询、跑索引/检索） | **19530** / 9091 |

启动：`docker compose up -d`（compose 文件在 `test20261211/milvus-standalone/`）
数据落在 `milvus-standalone/volumes/`，**删掉等于清库**。

> 注意：`minio/minio` 官方镜像现在 Docker Hub 返回 `denied`，
> 本项目改用 `bitnamilegacy/minio:latest`。

### 7.6 库里的数据长什么样

以 `travel_knowledge_base_chapter` 为例：

| 字段 | 类型 | 说明 |
|---|---|---|
| `pk` | Int64 | 主键，自动生成（如 `471119235538223352`） |
| `vector` | FloatVector, `dim=1024` | 稠密向量 |
| `text` | VarChar, `max_length=65535` | chunk 原文 |
| `chapter` | VarChar | 来自 metadata |

一条真实记录：

```
pk       471119235538223352
chapter  一、开场白
text     各位朋友，大家好！欢迎大家来到峨眉山。我是本次行程的讲解员……
vector   长度=1024  前5维=[-0.0455, 0.0385, -0.0075, -0.072, 0.0131]  L2范数=1.0000
```

**两个要点**：

1. **向量本身人眼完全读不出语义**，语义只存在于"相对位置"里。
2. **`chapter` 字段是根据 metadata 自动"长"出来的**——metadata 的 key 决定表结构。
   盲切版没有 `chapter`，只有 `source`。

### 7.7 两个容易误解的现象

**现象 1：`row_count` 是 0，但 query 能查出行**

```
flush 前: {'demo_text': 0, 'travel_knowledge_base': 0, 'travel_knowledge_base_chapter': 0}
flush 后: {'demo_text': 6, 'travel_knowledge_base': 7, 'travel_knowledge_base_chapter': 10}
```

原因：数据先写进内存的 **growing segment**，可查但统计信息滞后。
准确计数用 `query(name, output_fields=["count(*)"])` 或先 `flush()`。

**现象 2：写入后立刻查，查不到**

默认一致性级别是 `Bounded`（有界延迟）。入库后立刻查要：
`consistency_level="Strong"`，否则数据还没对查询端可见。

> 这两条本质是同一件事：**Milvus 的"写入"与"可见/可统计"之间有时间差。**

### 7.8 图形化查看：Attu

```bash
docker run -d --name attu -p 8000:3000 \
  -e MILVUS_URL=host.docker.internal:19530 zilliz/attu:v2.4
```

浏览器打开 http://localhost:8000，连接地址填 `host.docker.internal:19530`
（Attu 跑在容器里，`127.0.0.1` 指的是容器自身）。

能看：Collections 列表、Schema、Data Preview（表格翻数据）、Vector Search。
Attu v2.4 配 Milvus 2.6.4 可能有兼容性提示，但基本功能正常。

### 7.9 为什么不能直接用 numpy

`cos_sim` 用 numpy 手算余弦相似度是**原理，不是产品**。生产缺的是：
持久化、增量写入、并发与事务、metadata 过滤、亿级内存管理、副本与扩容。

---

## 八、环节六：检索 + 生成

### 8.1 检索

```python
hits = db.similarity_search_with_score(
    question, k=3, param={"metric_type": "COSINE"}
)
# hits: [(Document, score), ...]   score 越大越相似
```

### 8.2 拼 prompt 的三条铁律

```python
PROMPT = """你是峨眉山景区的讲解助手。请严格依据下面提供的资料回答问题。

【资料】
{context}

【问题】
{question}

要求：
1. 只使用资料里的信息，不要补充资料以外的内容；
2. 如果资料里没有答案，直接回答"资料中没有相关内容"；
3. 回答控制在 120 字以内，并在末尾用（依据：章节名）注明出处。"""
```

三条约约束对应三个目的：**防幻觉 / 允许拒答 / 可溯源**。

### 8.3 生成

```python
from langchain_ollama import ChatOllama

llm = ChatOllama(model="qwen3.5:4b", base_url="http://127.0.0.1:11434", temperature=0)
reply = llm.invoke(prompt).content.strip()
if not reply:   # 本地 4b 小模型偶尔回空，重试一次
    reply = llm.invoke(prompt + "\n\n请直接给出答案。").content.strip()
```

### 8.4 三个真实观察

**观察 1：top-1 不等于答案**

问"金顶海拔是多少米"，top-1 是「九、安全提示：金顶海拔三千米以上」（模糊表述），
真正的数字 **3079** 在 top-3 的「十、结束语」里。模型做跨块汇总才答对。

→ **`k` 不能设成 1**，检索只负责把候选捞上来，判断交给模型。

**观察 2：k 太大反而有风险**

问"猴子能投喂吗"，模型把 k 个块都"用上"，答案里出现了"开场白中也提醒……"。
这次原文确实有该内容（没编造），但这就是幻觉的入口——
**一旦某个弱相关块里有相似句子，很容易被缝进答案**。

**观察 3：4b 小模型的格式稳定性不足**

- 出现过 `（依据：（五、门票与主要消费））` 双层括号
- 拒答题输出被截断成「资料中没有相关内容。现有资料」

→ 生产里要加 stop 词、限制 max tokens、输出后处理，或换更大模型。

### 8.5 改进优先级

1. **引用编号**：要求模型输出「答案[1]」，界面上可点开原文（改动最小、效果最直观）
2. **分数阈值**：检索分数 < 0.35 直接判"不知道"，比让模型自己判断可靠
3. **rerank**：向量先捞 10 条，再用 cross-encoder 精排取 3 条（提升最大）
4. **换更大模型**：4b → 7b/14b，格式稳定性明显改善

---

## 九、峨眉山项目创建全过程

### 9.1 第 1 步：造一份测试文档

生成 `test20261211/data/峨眉山讲解词.docx`，结构刻意做成：

- 1 个大标题 + 1 个副标题
- **10 个 `Heading 1` 章节**（一、开场白 … 十、结束语）
- 36 个正文段落（`Normal` 样式）
- 5 条 `List Bullet` 安全提示
- 合计 **53 个段落，2842 字**

章节列表：

```
一、开场白            六、交通方式与经典游览线路
二、峨眉山概况        七、生态与猴群
三、佛教文化与主要寺庙  八、气候特点与最佳游览季节
四、金顶四大奇观       九、安全与文明游览提示
五、门票与主要消费     十、结束语
```

> 刻意包含大量**具体数字**（票价 160/110、海拔 3079、索道 120），
> 便于验证"检索是否命中正确块、模型是否答对数字"。

### 9.2 第 2 步：BM25 版本（熟悉链路，不依赖向量）

**`rag_bm25_demo.py`**（原版，盲切）

```
docx → UnstructuredWordDocumentLoader(mode="paged") → 1 个 Document
     → jionlp 清洗（2842 → 2784 字）
     → RecursiveCharacterTextSplitter(500/75) → 7 块
     → jieba 分词 + BM25Retriever
     → 4 个问题检索，打印命中词与分数
```

实测：4 问中 3 问命中，第 4 问（猴子投喂）答案块只排到 #3。

**`rag_bm25_demo_chapter.py`**（改进版，按章节切）

```
docx → mode="elements"（53 个元素）
     → 按 style_name == "Heading 1" 分组 → 10 章
     → 章内 RecursiveCharacterTextSplitter(500/75)
     → 10 块，每块 metadata 带 chapter
     → BM25 索引
```

实测对照（BM25 分数）：

| 问题 | 盲切 top1 | 章节版 top1 |
|---|---|---|
| 旺季门票多少钱 | 块 3（跨两章），5.834 | 五、门票，**7.004** |
| 猴子能投喂吗 | 交通线路块（错），2.257 | 七、生态与猴群，**5.587** |

支持 `--compare` 参数并排对比。

### 9.3 第 3 步：起 Milvus

```bash
cd c:\Users\33633\Desktop\model\test20261211\milvus-standalone
docker compose up -d
docker ps          # 等 milvus-standalone 显示 (healthy)
```

遇到并解决的两个问题：

1. `minio/minio` 镜像 `denied` → 换 `bitnamilegacy/minio:latest`
2. 写入后立刻查不到 → `consistency_level="Strong"`

首次验证用 4 维随机向量（不需要 embedding 模型）：

```
插入：[1,0,0,0] / [0,1,0,0] / [0.9,0.1,0,0]
查询：[1, 0.05, 0, 0]
→ score=0.9988 A方向 / 0.9982 接近A / 0.0499 B方向   ✅
```

### 9.4 第 4 步：准备 embedding 模型

`ollama pull qwen3-embedding:0.6b` 速度只有 30~40 KB/s（约 1 小时）。
备选方案：另一台机器下载 GGUF，再用 Modelfile 注册：

```
# models/Modelfile
FROM ./Qwen3-Embedding-0.6B-Q8_0.gguf
```

```bash
ollama create qwen3-embedding:0.6b -f models/Modelfile
```

用 sha256 校验文件与官方 blob 一致（`06507c7b42...`），确认是原版权重。

验证：`dim=1024, norm=1.0`，语义相似度三档排序正确
（票价 0.5275 > 索道 0.4556 > 苹果 0.2321）。

### 9.5 第 5 步：6 句小语料验证 Milvus 语义检索

`demo_text` 集合，6 句中文 → 1024 维 → COSINE top-3：

```
问题：谁是老师
  0.6529  王老师是一个好老师
  0.4828  小李喜欢吃香蕉
  0.4628  小明的女朋友是小丽

问题：谁爱吃水果
  0.6485  小红喜欢吃榴莲
  0.6480  小明喜欢吃苹果
  0.6148  小李喜欢吃香蕉
```

第二问三个答案全部命中——模型知道"水果"与榴莲/苹果/香蕉同类。

### 9.6 第 6 步：docx 全量入库 + 两版对照

**`rag_milvus_demo.py`**，建两个集合：

| 集合名 | 切分方式 | 条数 |
|---|---|---|
| `travel_knowledge_base` | 盲切（paged + 500/75） | 7 |
| `travel_knowledge_base_chapter` | 按 `Heading 1` 分章 + 章内 500/75 | 10 |

关键代码：

```python
Milvus.from_documents(
    documents=chunks,
    embedding=embeddings,
    connection_args={"uri": "http://127.0.0.1:19530"},
    collection_name=collection,
    drop_old=True,
    index_params={"index_type": "AUTOINDEX", "metric_type": "COSINE"},
)
```

> 必须先清洗 metadata：`unstructured` 的 `languages` 是 list，
> `langchain_milvus` 推断 schema 时会报 `TypeError: 'NoneType' object is not subscriptable`。
> **入库前只保留 str/int/float/bool 字段。**

### 9.7 第 7 步：接上生成（完整 RAG）

**`rag_answer_demo.py`**：

```
问题 → embed_query → Milvus COSINE top-3
     → 拼 prompt（资料 + 问题 + 三条约束）
     → qwen3.5:4b（temperature=0）
     → 答案 + 依据章节
```

四题实测：

| 问题 | 检索 top1 | 答案 |
|---|---|---|
| 旺季门票多少钱？ | 0.6571 门票章 | ✅ 160/110 元 + 时间段 |
| 猴子能投喂吗？ | 0.5605 生态猴群 | ✅ 明令禁止投喂 + 原因 |
| 金顶海拔多少米？ | 0.6005 安全提示 | ✅ 3079 米（实际取自 top-3 结束语） |
| 停车场怎么收费？ | 0.4449（无关块） | ✅ 资料中没有相关内容 |

**至此完整 RAG 闭环。**

---

## 十、文件清单

```
c:\Users\33633\Desktop\model\
├── .venv\                                  Python 虚拟环境
├── test20261211\
│   ├── data\
│   │   └── 峨眉山讲解词.docx                测试文档（53 段 / 2842 字 / 10 章）
│   ├── rag_bm25_demo.py                    BM25 版（盲切，含清洗过程打印）
│   ├── rag_bm25_demo_chapter.py            BM25 版（按章节切，支持 --compare）
│   ├── rag_milvus_demo.py                  Milvus 入库 + 两版检索对照 【建库用】
│   ├── rag_answer_demo.py                  完整 RAG：检索 + 生成 【问答用】
│   └── milvus-standalone\
│       ├── docker-compose.yml              Milvus 2.6.4 + etcd + minio
│       └── volumes\                        数据目录（删掉 = 清库）
└── models\
    ├── Qwen3-Embedding-0.6B-Q8_0.gguf      备用权重（官方版已就位，可删）
    └── Modelfile                            手工注册模型用
```

---

## 十一、运行步骤

### 11.1 首次建库（只跑一次）

```bash
# 1. 起 Milvus
cd c:\Users\33633\Desktop\model\test20261211\milvus-standalone
docker compose up -d
docker ps            # 等 milvus-standalone 变 (healthy)

# 2. 确认模型
ollama list          # 需要 qwen3-embedding:0.6b 和 qwen3.5:4b

# 3. 入库（会重建两个集合）
cd c:\Users\33633\Desktop\model
.\.venv\Scripts\python.exe test20261211\rag_milvus_demo.py
```

### 11.2 日常问答（每次都用）

```bash
.\.venv\Scripts\python.exe test20261211\rag_answer_demo.py

# 问自己的问题
.\.venv\Scripts\python.exe test20261211\rag_answer_demo.py "从成都怎么过去"
```

### 11.3 重启电脑后的启动顺序

```
1. Docker Desktop 启动（托盘变绿）
   → docker ps 看 milvus 三件套是否自动起来
   → 没起来就 cd milvus-standalone && docker compose up -d

2. Ollama 启动（托盘小羊驼）
   → curl.exe -s http://127.0.0.1:11434/api/tags 看两个模型在不在

3. 直接跑 rag_answer_demo.py（不需要重新入库）

4. 想看图：docker start attu → http://localhost:8000
```

**一条命令自检**：

```bash
docker ps --format "{{.Names}} {{.Status}}"; curl.exe -s -o NUL -w "ollama:%{http_code}`n" http://127.0.0.1:11434/api/tags
```

### 11.4 什么时候需要重新建库

| 场景 | 要做什么 |
|---|---|
| 只是重启电脑 | 什么都不用重跑 |
| 改了 docx 内容 | 重跑 `rag_milvus_demo.py` |
| 换了 embedding 模型 | 重跑 `rag_milvus_demo.py`（维度可能变） |
| 删了 `volumes` 目录 | 重跑 `rag_milvus_demo.py` |

> 记住：`rag_milvus_demo.py` = **建库**（数据变了才跑），
> `rag_answer_demo.py` = **问答**（每次都用）。

---

## 十二、实测数据记录

### 12.1 文档解析

| 指标 | 数值 |
|---|---|
| 字符数（清洗前 / 后） | 2842 / 2784 |
| python-docx 段落数 | 53 |
| `mode="elements"` 元素数 | 53 |
| `mode="paged"` Document 数 | 1 |
| `Title` / `ListItem` / `NarrativeText` / `UncategorizedText` | 10 / 5 / 1 / 37 |

### 12.2 切分对照

| | 盲切 | 章节切分 |
|---|---|---|
| 块数 | 7 | 10 |
| 块长 | 462~485（含末块 236） | 167~469 |
| metadata | `source` | `chapter` |
| 是否跨章 | 是 | 否 |

### 12.3 BM25 检索（越大越好）

| 问题 | 盲切 | 章节版 |
|---|---|---|
| 旺季门票多少钱 | 5.834（跨章块） | **7.004** ✅ |
| 猴子能投喂吗 | 2.257（错块） | **5.587** ✅ |
| 金顶海拔多少米 | — | 1.541 |
| 索道往返票价 | — | 7.787 |

### 12.4 向量检索（COSINE，越大越好）

| 问题 | 盲切 | 章节版 | 命中章节 |
|---|---|---|---|
| 旺季门票多少钱 | 0.5686 | **0.6571**（重建后 0.6131） | 五、门票与主要消费 ✅ |
| 猴子能投喂吗 | 0.5161 | **0.5605** | 七、生态与猴群 ✅ |
| 金顶海拔多少米 | 0.5626（万年寺 1020 米，错） | **0.6005** | 九、安全提示 ⚠️ |
| 进门要花多少钱才能进去（同义改写） | 0.3617（完全跑偏） | **0.4007** | 五、门票与主要消费 ✅ |

> 最后一题最有价值：问题里**没有"门票"两个字**，盲切 top1 完全跑偏，
> 章节版精准命中——向量检索碾压 BM25 的地方，也证明"切分必须配对"。

### 12.5 生成质量

| 问题 | 结果 |
|---|---|
| 旺季门票多少钱 | 精准命中 160/110 元 |
| 猴子能投喂吗 | 正确 + 原因 |
| 金顶海拔多少米 | 3079 米（来自 top-3，非 top-1） |
| 停车场怎么收费 | 正确拒答「资料中没有相关内容」（尾部有截断瑕疵） |

---

## 十三、踩坑清单

### 环境类

1. **`unstructured` 首次运行要下 spaCy 模型**，`urlopen` 报 `CERTIFICATE_VERIFY_FAILED`
   → 用 pip 预装 `en_core_web_sm` wheel。
2. **`minio/minio` 镜像 Docker Hub 返回 `denied`** → 换 `bitnamilegacy/minio:latest`。
3. **Milvus 不是 pip 包**，Windows 不支持 milvus-lite，必须 Docker 或远端服务。

### 代码类

4. **`from langchain_core.embeddings import OllamaEmbeddings`** 必然 ImportError
   → 正确位置是 `langchain_ollama`。
5. **`separators=["(?<=\。！？ )"]` 没开 `is_separator_regex=True`** → 被当字面量，中文等于硬切。
6. **`langchain_milvus` 默认 `L2`**，而 COSINE 是"越大越近" → 分数方向看反，判断全错。
7. **metadata 里有 list 字段（`languages`）** → `TypeError: 'NoneType' object is not subscriptable`
   → 入库前只保留标量字段。
8. **Chroma 返回 distance（越小越近），Milvus COSINE 返回 similarity（越大越近）** → 两者相反。

### 使用类

9. **`chunk_overlap` 可能是 0**：尾部句子超过 overlap 上限就搬不动 → 重叠失效。
10. **`row_count` 显示 0 但有数据**：growing segment 未 flush。
11. **写入后立刻查为空**：默认一致性 `Bounded`，需要 `Strong`。
12. **换了 embedding（哪怕同模型不同打包）分数会漂移** → 必须重建集合。

### 安全类

13. **notebook 里注释掉的 API key 依然是泄露** → 直接删掉，不要留在文件里。

---

## 十四、后续优化方向

按投入产出比排序：

| 优先级 | 优化项 | 说明 |
|---|---|---|
| 1 | **引用编号** | prompt 里已有 `[1][2][3]`，要求模型输出「答案[1]」，界面可点开原文 |
| 2 | **分数阈值** | 检索分 < 0.35 直接判"不知道"，比模型自判可靠 |
| 3 | **rerank** | 向量捞 10 条 → cross-encoder 精排取 3 条，提升最大 |
| 4 | **换大模型** | 4b → 7b/14b，格式稳定性改善 |
| 5 | **混合检索** | 稠密（向量）+ 稀疏（BM25）双路召回后融合，兼顾语义与关键词 |
| 6 | **评测集** | 20 个问题 + 人工标注答案块，每次改动测 recall@3 |
| 7 | **换 embedding 对照** | 用 `bge-m3` 建平行集合，同题对比命中率 |

---

## 十五、术语速查

| 术语 | 含义 |
|---|---|
| **Document** | LangChain 的统一数据单元：`page_content` + `metadata` |
| **chunk** | 切分后的文本块，是向量化和检索的基本单位 |
| **embedding** | 文本 → 定长浮点数组，语义相近则距离近 |
| **维度（dim）** | 向量长度，如 qwen3-embedding 是 1024 |
| **归一化** | 向量长度缩放到 1，此时 COSINE 与 L2 排序等价 |
| **ANN** | 近似最近邻，用少量精度换百倍速度 |
| **HNSW** | 最常用的 ANN 图索引，分层跳表 + 近邻图 |
| **COSINE** | 余弦相似度，**越大越相似** |
| **L2** | 欧氏距离，**越小越相似** |
| **top-k** | 检索返回最相似的 k 条 |
| **growing segment** | Milvus 内存中的增量数据段，flush 前统计不准 |
| **RAG** | 检索增强生成：先翻资料，再让模型基于资料回答 |
| **幻觉（hallucination）** | 模型编造资料里没有的内容 |
| **grounding** | 让回答有据可依（就是 RAG 的核心目的） |
| **rerank** | 对初筛结果做精排，通常用 cross-encoder |

---

> **一句话总结整个项目**：
> 一份 53 段的中文 docx，经过**加载 → 清洗 → 按章切分 → 1024 维向量 → Milvus 存储 →
> COSINE 检索 → prompt 拼装 → 本地 4b 模型生成**，
> 最终变成一个能准确回答"门票多少钱""猴子能不能喂"，并且**答不上来时老实说不知道**的小助手。
