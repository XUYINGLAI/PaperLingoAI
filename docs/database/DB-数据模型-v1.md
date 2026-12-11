# PaperLingo AI 数据模型设计 v1（PostgreSQL）

| 项目 | 内容 |
| --- | --- |
| 文档编号 | DB-PaperLingo-001 |
| 版本 | v1.2 |
| 日期 | 2026-12-08 |
| 作者 | 项目架构设计师（Bot 02） |
| 状态 | 已批准（2026-12-08；负责人批准按默认假设推进）；v1.1 增补 CR-001 `papers.display_title`；v1.2 记录 CR-006 自动词汇提取停用 |
| 需求基线 | PRD 1.0（第 6、7、8、9、11、12、13、14、17 章）；需求基线与追踪矩阵 v1.6；CR-001/CR-004/CR-006 需求交接（2026-12-08） |
| 关联文档 | `ARCH-PaperLingo-总体架构-v1.md`、`API-接口规范-v1.md`、`ADR-001-文档解析器选型-v1.md` |
| 数据库基线 | PostgreSQL 16+，UTF-8 |

> 本文件是数据库设计，不包含可执行迁移代码。所有字段、约束、索引以本文件为准，由开发阶段通过 Alembic 落地。
> **核心红线：图片、PDF、DOCX 等文件二进制一律不进入数据库；数据库只保存对象存储键与元数据。**

---

## 1. 设计原则

1. **聚合而非宽表**：PRD 的 `PaperDocument` 是领域聚合根，物理上拆为 `papers`（文档头）+ `paper_sections`（章节）+ `document_blocks`（内容块）+ `figure_assets`（图片）+ `translation_segments`（译文）；不建一张包含全部 JSON 的超宽表。
2. **无二进制**：禁止 `BYTEA`、`OID`、大对象字段存储用户内容。原始文件、图片、解析中间产物写入 `StorageBackend`，数据库只存 `storage_key`、哈希、尺寸、MIME。
3. **阅读顺序唯一**：`document_blocks.order_index` 在一篇论文内全局唯一且连续，是所有阅读流、翻译对应、图片定位的唯一排序依据。
4. **状态显式化**：任务、阶段、块、图片都有独立状态字段；不使用含义模糊的布尔值组合。
5. **可演进枚举**：所有枚举使用 `TEXT + CHECK`，而不是 PostgreSQL 原生 `ENUM`，便于后续通过迁移扩展取值；应用层状态机是最终权威。
6. **幂等可约束**：能用数据库唯一约束表达的幂等（文件哈希、活跃任务、当前译文、收藏关系）一律落到数据库，而不是只靠应用判断。
7. **软删除仅用于论文**：`papers.deleted_at` 支持删除后异步清理；其余子表随论文级联硬删。
8. **审计字段**：所有业务表包含 `created_at`；可变更表包含 `updated_at`（默认值 `now()`，应用层更新，避免隐式触发器带来的迁移复杂度）。

---

## 2. ER 图

```mermaid
erDiagram
    users ||--o{ papers : "拥有"
    users ||--o{ glossary_terms : "自定义术语"
    users ||--o{ user_vocabulary : "收藏词汇"
    users ||--o{ vocabulary_reviews : "复习记录"
    users ||--o{ reading_progress : "阅读进度"
    users ||--o{ jobs : "发起任务"

    papers ||--o{ paper_sections : "章节"
    papers ||--o{ document_blocks : "内容块"
    papers ||--o{ figure_assets : "图片资源"
    papers ||--o{ translation_segments : "翻译片段"
    papers ||--o{ vocabulary_items : "词汇条目"
    papers ||--o{ jobs : "任务"
    papers ||--o{ reading_progress : "进度"

    paper_sections ||--o{ document_blocks : "分组"
    document_blocks ||--o{ translation_segments : "原文锚点"
    document_blocks ||--o{ figure_assets : "图片锚点"
    document_blocks ||--o{ figure_assets : "图注锚点"
    document_blocks ||--o{ reading_progress : "当前阅读块"

    vocabulary_items ||--o{ user_vocabulary : "被收藏"
    vocabulary_items ||--o{ vocabulary_reviews : "被复习"

    jobs ||--o| jobs : "retry_of"
```

关系说明：

- `figure_assets` 与 `document_blocks` 有两条边：`block_id`（图片锚点块）与 `caption_block_id`（图注块）。
- 为避免循环外键，`document_blocks` **不**反向引用 `figure_assets`；图片通过 `figure_assets.block_id` 关联（对应 ARCH AD-06）。
- `paper_sections` 不关联“标题块”，章节翻译标题由该章节下的 `block_type='heading'` 块提供。

---

## 3. 实体映射（PRD 14 章 → 物理表）

| PRD 实体 | 物理表 | 说明 |
| --- | --- | --- |
| User 用户 | `users` | 支撑表；单用户模式也保留 |
| Paper 论文 / 核心模型 PaperDocument | `papers`（聚合根表） | 文档头；结构化内容在章节/块/图片表 |
| DocumentBlock 文档内容块 | `document_blocks` | 原文、译文状态、bbox、表格结构 |
| FigureAsset 图片资源 | `figure_assets` | 文件键、哈希、尺寸、页码、图号、图注关联 |
| TranslationSegment 翻译片段 | `translation_segments` | 每次翻译尝试一行；`is_current` 标记当前有效译文 |
| GlossaryTerm 专业术语 | `glossary_terms` | 全局术语 `owner_user_id IS NULL`，用户术语非空 |
| VocabularyItem 词汇 | `vocabulary_items` | 按论文提取的词汇条目（非用户收藏状态） |
| VocabularyReview 词汇复习 | `vocabulary_reviews` | 复习事件日志 |
| Bookmark / Note / Highlight | 暂不建表 | V1 功能，MVP 不实现；后续新增不影响现有表 |
| ParseJob / TranslationJob | `jobs`（统一） | `job_type` 区分 parse / translate / vocabulary 等；生命周期共用 |

补充支撑表：

| 表 | 用途 | 必要性 |
| --- | --- | --- |
| `paper_sections` | 章节树与目录 | `document_blocks.section_id` 的外键目标 |
| `user_vocabulary` | 用户收藏与学习状态 | PRD 9.6 个人词库 |
| `reading_progress` | 阅读进度 | PRD 11.3 |
| `users` | 用户归属、认证 | 多用户/单用户都需要的归属锚点 |

---

## 4. 枚举字典

> 所有枚举列均为 `TEXT` + `CHECK`。应用层状态机必须与此表一致；新增值需要迁移。

### 4.1 任务与状态

| 枚举域 | 允许值 | 使用字段 | 说明 |
| --- | --- | --- | --- |
| 任务类型 | `url_import` `parse` `translate` `translate_block` `vocabulary` `cleanup` | `jobs.job_type` | `url_import` 负责下载并落盘；`parse` 只做解析 |
| 任务状态 | `queued` `running` `succeeded` `failed` `canceled` | `jobs.status` | 取消先进入 `cancel_requested_at`，状态仍为 `running`，Worker 退出后置 `canceled` |
| 任务阶段 | 见下方分类型清单 | `jobs.stage` | 文本字段，应用层校验；便于后续扩展 |
| 论文阶段状态 | `not_started` `queued` `running` `succeeded` `partial` `failed` | `papers.parse_status`、`translation_status`、`vocabulary_status` | 三阶段同构 |
| 块翻译状态 | `pending` `translating` `succeeded` `failed` `skipped` `stale` | `document_blocks.translation_status` | 公式/代码/参考文献/图片为 `skipped` |
| 翻译片段状态 | `succeeded` `failed` `invalid` | `translation_segments.status` | `invalid`＝结构或占位符校验失败 |
| 图片提取来源 | `embedded_image` `vector_region` `page_screenshot` | `figure_assets.extraction_source` | 嵌入图 / 矢量区域裁剪 / 页面截图 |
| 图片提取状态 | `extracted` `fallback_page_crop` `unavailable` | `figure_assets.extraction_status` | 失败不得静默删除 |
| 论文来源 | `pdf` `docx` `url` | `papers.source_type` | URL 来源的实际格式由 `file_mime` 表示 |

任务阶段建议值（`jobs.stage`）：

| `job_type` | 阶段序列 |
| --- | --- |
| `url_import` | `validate` → `fetch` → `store` |
| `parse` | `layout` → `ocr`（如启用） → `normalize` → `persist` |
| `translate` | `prepare`（术语/占位符） → `translate` → `validate` → `persist` |
| `translate_block` | `prepare` → `translate` → `validate` → `persist` |
| `vocabulary` | `extract` → `score` → `persist` |
| `cleanup` | `enumerate` → `delete` |

### 4.2 术语、词汇、学习

| 枚举域 | 允许值 | 使用字段 | 说明 |
| --- | --- | --- | --- |
| 术语类别 | `model` `algorithm` `dataset` `framework` `person` `organization` `abbreviation` `custom` `other` | `glossary_terms.category` | 对应 PRD 7.2 六类 + 自定义 |
| 术语来源 | `system` `user` `import` | `glossary_terms.source` | `import` 预留 CSV 导入 |
| 术语保护模式 | `protect` `translate` | `glossary_terms.protection_mode` | 对应 PRD “强制保护 / 允许翻译” |
| 词汇类别 | `academic` `technical` `phrase` `user_focus` `other` | `vocabulary_items.category` | PRD 9.2 四类 + 其他 |
| 词汇来源 | `extracted` `manual` | `vocabulary_items.source` | MVP 仅 `extracted` |
| 难度等级 | `A1` `A2` `B1` `B2` `C1` `C2` | `vocabulary_items.difficulty` | CEFR；由模型估计时必须标记来源 |
| 难度来源 | `model_estimate` `dictionary` | `vocabulary_items.difficulty_source` | 满足 PRD 9.4“不得伪装权威词典” |
| 学习状态 | `new` `learning` `reviewing` `mastered` | `user_vocabulary.learning_status` | MVP 使用简单间隔复习 |
| 复习结果 | `unknown` `fuzzy` `known` | `vocabulary_reviews.result` | PRD 9.7 三档 |

### 4.3 结构

| 枚举域 | 允许值 | 使用字段 |
| --- | --- | --- |
| 块类型 | `heading` `paragraph` `figure` `caption` `table` `formula` `code` `citation` `reference` `list` `footnote` | `document_blocks.block_type` |
| 坐标单位 | `pt` | `document_blocks.bbox_unit`、`figure_assets` 使用 pt |
| 坐标原点 | `bottom-left` | `document_blocks.bbox_origin`（PDF 原生坐标系） |

---

## 5. 表结构

> 约定：所有 `id` 为 `UUID PRIMARY KEY DEFAULT gen_random_uuid()`；所有时间列为 `TIMESTAMPTZ`；哈希为 SHA-256 十六进制（64 字符）。
> 主键与唯一约束会自动建索引，下文“索引”只列额外索引。

### 5.1 `users` 用户

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 用户主键 |
| `email` | TEXT | NOT NULL | 登录邮箱；唯一性见索引（大小写不敏感） |
| `display_name` | TEXT | NULL | 显示名 |
| `password_hash` | TEXT | NULL | Argon2id 哈希；单用户/外部认证可为空 |
| `token_version` | INTEGER | NOT NULL DEFAULT 0 | 登出时 +1，使旧 JWT 失效 |
| `settings` | JSONB | NOT NULL DEFAULT `'{}'` | 用户偏好（阅读模式、字体大小等）；**不得存密钥** |
| `is_active` | BOOLEAN | NOT NULL DEFAULT true | 禁用账号 |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | 应用层更新 |

索引 / 约束：

```sql
CREATE UNIQUE INDEX uq_users_email_lower ON users (lower(email));
```

> 单用户模式由部署脚本创建固定的 owner 用户；注册接口在 `AUTH_MODE=single_user` 下关闭（见 API 文档）。

### 5.2 `papers` 论文（PaperDocument 聚合根）

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 论文 ID |
| `user_id` | UUID | NOT NULL, FK→`users.id` ON DELETE CASCADE | 所有者 |
| `title` | TEXT | NULL | **解析标题**：解析器自动识别，用于追溯与提示词上下文；不再承接用户标题 |
| `display_title` | TEXT | NULL | **用户显示名（别名）**：NULL＝未改名；列表/详情/搜索优先使用；解析/重试流程永不写入（CR-001） |
| `authors` | JSONB | NOT NULL DEFAULT `'[]'` | 作者数组，元素 `{"name": "...", "affiliation": "..."}` |
| `abstract` | TEXT | NULL | 摘要原文 |
| `keywords` | JSONB | NOT NULL DEFAULT `'[]'` | 关键词数组 |
| `doi` | TEXT | NULL | DOI |
| `arxiv_id` | TEXT | NULL | arXiv ID |
| `source_type` | TEXT | NOT NULL, CHECK (`pdf`/`docx`/`url`) | 导入方式 |
| `source_url` | TEXT | NULL | 原始 URL（URL 导入时） |
| `original_filename` | TEXT | NULL | 用户上传的原始文件名（仅展示，不用于路径） |
| `file_sha256` | CHAR(64) | NULL | 原始文件哈希；URL 导入落盘后写入 |
| `file_size_bytes` | BIGINT | NULL, CHECK ≥0 | 原始文件大小 |
| `file_mime` | TEXT | NULL | `application/pdf`、DOCX MIME、`text/html` 等 |
| `storage_key` | TEXT | NULL | 原始文件对象键；服务端生成，用户不可控 |
| `page_count` | INTEGER | NULL, CHECK >0 | 总页数（HTML/DOCX 可为空） |
| `source_language` | TEXT | NOT NULL DEFAULT `'en'` | 原文语言 |
| `target_language` | TEXT | NOT NULL DEFAULT `'zh-CN'` | 目标语言；D1 决策后收敛 |
| `parser_name` | TEXT | NULL | 例如 `docling` |
| `parser_version` | TEXT | NULL | 解析器版本，缓存与复现依据 |
| `doc_metadata` | JSONB | NOT NULL DEFAULT `'{}'` | 解析器原始元数据（出版社、页码映射等） |
| `document_version` | INTEGER | NOT NULL DEFAULT 1, CHECK ≥1 | 重解析时 +1；旧版本内容整体替换 |
| `parse_status` | TEXT | NOT NULL DEFAULT `'not_started'` | 见 4.1 |
| `translation_status` | TEXT | NOT NULL DEFAULT `'not_started'` | 见 4.1 |
| `vocabulary_status` | TEXT | NOT NULL DEFAULT `'not_started'` | **CR-006 起不再使用**：保留字段兼容旧数据，不参与完成判定与总进度 |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |
| `deleted_at` | TIMESTAMPTZ | NULL | 软删除；非空后对用户不可见 |

约束与索引：

```sql
ALTER TABLE papers
  ADD CONSTRAINT ck_papers_source_type
    CHECK (source_type IN ('pdf','docx','url')),
  ADD CONSTRAINT ck_papers_parse_status
    CHECK (parse_status IN ('not_started','queued','running','succeeded','partial','failed')),
  ADD CONSTRAINT ck_papers_translation_status
    CHECK (translation_status IN ('not_started','queued','running','succeeded','partial','failed')),
  ADD CONSTRAINT ck_papers_vocabulary_status
    CHECK (vocabulary_status IN ('not_started','queued','running','succeeded','partial','failed')),
  ADD CONSTRAINT ck_papers_url_has_source
    CHECK (source_type <> 'url' OR source_url IS NOT NULL);

-- 同一用户、未删除论文中，相同原始文件只允许一条（去重第一层）
CREATE UNIQUE INDEX uq_papers_user_file_hash
  ON papers (user_id, file_sha256)
  WHERE deleted_at IS NULL AND file_sha256 IS NOT NULL;

CREATE INDEX ix_papers_user_created
  ON papers (user_id, created_at DESC)
  WHERE deleted_at IS NULL;

CREATE INDEX ix_papers_user_parse_status
  ON papers (user_id, parse_status)
  WHERE deleted_at IS NULL;
```

> 结构说明：`PaperDocument` 不是一张表，而是 `papers + paper_sections + document_blocks + figure_assets + translation_segments` 的聚合视图；API 详情与内容接口按聚合组装。避免把几千个块塞进单个 JSONB 字段导致索引、分页、单块重试全部失效。

> v1.1 结构增量（CR-001）：`papers.display_title TEXT NULL`。MVP 使用 `create_all` 且无 Alembic，后端启动时在 `create_all()` 之后执行幂等语句 `ALTER TABLE papers ADD COLUMN IF NOT EXISTS display_title TEXT`；已有开发库无需重建。该列不建索引；列表搜索由 `coalesce(display_title, title)` 的 `ILIKE` 完成，MVP 数据量不需要额外索引。CR-002（参考文献段）与 CR-003（图表内部文字）无表结构变更。

> v1.2 口径（CR-006）：自动词汇提取停用；`papers.vocabulary_status` 保留但未使用；`vocabulary_items` 新行只写 `source='manual'`，旧 `extracted` 行保留但不展示、不参与统计；`vocabulary_items`/`user_vocabulary`/`vocabulary_reviews` 继续服务手动加入与复习。无表结构变更。

### 5.3 `paper_sections` 章节

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 章节 ID |
| `paper_id` | UUID | NOT NULL, FK→`papers.id` ON DELETE CASCADE | 所属论文 |
| `parent_id` | UUID | NULL, FK→`paper_sections.id` ON DELETE CASCADE | 父章节（支持嵌套） |
| `section_key` | TEXT | NULL | 解析器给出的编号/键，如 `2.1` |
| `title` | TEXT | NULL | 章节标题（原文） |
| `level` | SMALLINT | NOT NULL DEFAULT 1, CHECK ≥1 | 层级 |
| `order_index` | INTEGER | NOT NULL, CHECK ≥0 | 章节顺序；论文内唯一 |
| `page_start` | INTEGER | NULL, CHECK ≥1 | 起始页 |
| `page_end` | INTEGER | NULL, CHECK ≥1 | 结束页 |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

索引 / 约束：

```sql
UNIQUE (paper_id, order_index);
CREATE INDEX ix_sections_paper_parent ON paper_sections (paper_id, parent_id);
```

> 章节标题的译文不单独存本表，读取目录时由该章节下 `block_type='heading'` 的当前译文提供，避免标题出现两份不一致的译文。

### 5.4 `document_blocks` 内容块（核心表）

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 块 ID；原文/译文对应锚点 |
| `paper_id` | UUID | NOT NULL, FK→`papers.id` ON DELETE CASCADE | 所属论文 |
| `section_id` | UUID | NULL, FK→`paper_sections.id` ON DELETE SET NULL | 所属章节；页眉页脚等可为空 |
| `page_number` | INTEGER | NULL, CHECK ≥1 | 1 起始页码；DOCX/HTML 可为空 |
| `order_index` | INTEGER | NOT NULL, CHECK ≥0 | **论文内唯一阅读序号** |
| `block_type` | TEXT | NOT NULL, CHECK 见 4.3 | 块类型 |
| `raw_text` | TEXT | NULL | 原文；图片块为空；表格块可存提取文本 |
| `normalized_text` | TEXT | NULL | 翻译用规范化文本 |
| `translation_status` | TEXT | NOT NULL DEFAULT `'pending'`, CHECK 见 4.1 | 块翻译状态 |
| `protected_terms` | JSONB | NOT NULL DEFAULT `'[]'` | `[{"original":"BERT","placeholder":"[TERM_0001]","preserved":true,"spans":[{"start":4,"end":8}]}]`；`spans` 可选，为 `original_text` 的字符偏移（左闭右开），供前端精确高亮 |
| `table_data` | JSONB | NULL | 表格结构：`{"rows":[[{"text":"","rowspan":1,"colspan":1}]], "caption":""}`；MVP 不翻译单元格 |
| `bbox_x1` | NUMERIC(9,3) | NULL | 左边界（pt，原点左下） |
| `bbox_y1` | NUMERIC(9,3) | NULL | 下边界 |
| `bbox_x2` | NUMERIC(9,3) | NULL | 右边界 |
| `bbox_y2` | NUMERIC(9,3) | NULL | 上边界 |
| `bbox_unit` | TEXT | NOT NULL DEFAULT `'pt'` | 坐标单位 |
| `bbox_origin` | TEXT | NOT NULL DEFAULT `'bottom-left'` | 坐标原点 |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

约束与索引：

```sql
ALTER TABLE document_blocks
  ADD CONSTRAINT ck_blocks_type
    CHECK (block_type IN ('heading','paragraph','figure','caption','table','formula','code','citation','reference','list','footnote')),
  ADD CONSTRAINT ck_blocks_translation_status
    CHECK (translation_status IN ('pending','translating','succeeded','failed','skipped','stale')),
  ADD CONSTRAINT ck_blocks_bbox_all_or_none
    CHECK (
      (bbox_x1 IS NULL AND bbox_y1 IS NULL AND bbox_x2 IS NULL AND bbox_y2 IS NULL)
      OR
      (bbox_x1 IS NOT NULL AND bbox_y1 IS NOT NULL AND bbox_x2 IS NOT NULL AND bbox_y2 IS NOT NULL)
    ),
  ADD CONSTRAINT ck_blocks_bbox_order
    CHECK (bbox_x2 IS NULL OR (bbox_x2 >= bbox_x1 AND bbox_y2 >= bbox_y1));

CREATE UNIQUE INDEX uq_blocks_paper_order ON document_blocks (paper_id, order_index);
CREATE INDEX ix_blocks_paper_section_order ON document_blocks (paper_id, section_id, order_index);
CREATE INDEX ix_blocks_paper_type ON document_blocks (paper_id, block_type);

-- Worker 待处理块查询
CREATE INDEX ix_blocks_translate_queue
  ON document_blocks (paper_id, order_index)
  WHERE translation_status IN ('pending','failed','stale')
    AND block_type NOT IN ('formula','code','reference','figure');
```

> **阅读流规则**：`order_index` 全局唯一即阅读顺序。图片块与图注块也是普通块，按解析器给出的顺序插入；翻译不修改该字段（ARCH AD-05）。

### 5.5 `figure_assets` 图片资源

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 图片资源 ID |
| `paper_id` | UUID | NOT NULL, FK→`papers.id` ON DELETE CASCADE | 所属论文 |
| `block_id` | UUID | NOT NULL, FK→`document_blocks.id` ON DELETE CASCADE | 图片锚点块（`block_type='figure'`） |
| `caption_block_id` | UUID | NULL, FK→`document_blocks.id` ON DELETE SET NULL | 图注块（`block_type='caption'`） |
| `storage_key` | TEXT | NULL | 对象存储键；服务端生成；`unavailable` 时为空 |
| `mime_type` | TEXT | NULL | 图片 MIME |
| `width_px` | INTEGER | NULL, CHECK >0 | 像素宽 |
| `height_px` | INTEGER | NULL, CHECK >0 | 像素高 |
| `file_size_bytes` | BIGINT | NULL, CHECK ≥0 | 文件大小 |
| `sha256` | CHAR(64) | NOT NULL | 原图 SHA-256；验收比对 |
| `page_number` | INTEGER | NULL, CHECK ≥1 | 原页码 |
| `order_index` | INTEGER | NOT NULL, CHECK ≥0 | 图片在全文中的顺序 |
| `fig_label` | TEXT | NULL | `Figure 1` 等 |
| `extraction_source` | TEXT | NOT NULL, CHECK 见 4.1 | 提取来源 |
| `extraction_status` | TEXT | NOT NULL, CHECK 见 4.1 | 提取状态 |
| `bbox_x1`…`bbox_y2` | NUMERIC(9,3) | NULL | 图片来源区域（pt，原点左下） |
| `page_width_pt` | NUMERIC(9,3) | NULL | 原页宽 |
| `page_height_pt` | NUMERIC(9,3) | NULL | 原页高 |
| `dpi` | INTEGER | NULL, CHECK >0 | 页面截图/裁剪 DPI |
| `alt_text` | TEXT | NULL | 图注纯文本副本 |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

约束与索引：

```sql
ALTER TABLE figure_assets
  ADD CONSTRAINT ck_figures_source
    CHECK (extraction_source IN ('embedded_image','vector_region','page_screenshot')),
  ADD CONSTRAINT ck_figures_status
    CHECK (extraction_status IN ('extracted','fallback_page_crop','unavailable')),
  ADD CONSTRAINT ck_figures_storage_consistency
    CHECK (
      (extraction_status = 'unavailable' AND storage_key IS NULL)
      OR
      (extraction_status <> 'unavailable' AND storage_key IS NOT NULL)
    ),
  ADD CONSTRAINT ck_figures_bbox_all_or_none
    CHECK (
      (bbox_x1 IS NULL AND bbox_y1 IS NULL AND bbox_x2 IS NULL AND bbox_y2 IS NULL)
      OR
      (bbox_x1 IS NOT NULL AND bbox_y1 IS NOT NULL AND bbox_x2 IS NOT NULL AND bbox_y2 IS NOT NULL)
    );

CREATE UNIQUE INDEX uq_figures_block ON figure_assets (block_id);
CREATE UNIQUE INDEX uq_figures_caption_block
  ON figure_assets (caption_block_id)
  WHERE caption_block_id IS NOT NULL;
CREATE INDEX ix_figures_paper_order ON figure_assets (paper_id, order_index);
```

> **无二进制红线**：本表不存在 image data / bytea 字段。实际图片写入对象存储；接口通过 `/figures/{id}/file` 流式返回（见 API 文档）。数据库备份不包含图片内容。

### 5.6 `translation_segments` 翻译片段

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 片段 ID |
| `paper_id` | UUID | NOT NULL, FK→`papers.id` ON DELETE CASCADE | 所属论文（冗余，便于统计） |
| `block_id` | UUID | NOT NULL, FK→`document_blocks.id` ON DELETE CASCADE | 原文块 |
| `original_text` | TEXT | NOT NULL | 翻译时的原文快照 |
| `source_hash` | CHAR(64) | NOT NULL | `sha256(normalized_text)`；缓存判重 |
| `translated_text` | TEXT | NULL | 译文 |
| `provider` | TEXT | NOT NULL | `deepseek` |
| `model` | TEXT | NOT NULL | 实际模型名（如 `deepseek-chat`，以调用时为准） |
| `prompt_version` | TEXT | NOT NULL | 提示词版本，如 `v1` |
| `glossary_version` | TEXT | NOT NULL | 生效术语表指纹（前 16 位十六进制） |
| `target_language` | TEXT | NOT NULL | 如 `zh-CN` |
| `config_fingerprint` | CHAR(64) | NOT NULL | `sha256(provider|model|prompt_version|glossary_version|target_language)` |
| `protected_terms` | JSONB | NOT NULL DEFAULT `'[]'` | 本次实际使用的占位符映射 |
| `status` | TEXT | NOT NULL, CHECK (`succeeded`/`failed`/`invalid`) | 尝试结果 |
| `error_code` | TEXT | NULL | 失败/无效原因码 |
| `error_message` | TEXT | NULL | 供排障的简要信息（不含密钥、全文） |
| `validation_warnings` | JSONB | NOT NULL DEFAULT `'[]'` | 占位符修复、JSON 修复等告警 |
| `input_tokens` | INTEGER | NULL, CHECK ≥0 | 输入 Token |
| `output_tokens` | INTEGER | NULL, CHECK ≥0 | 输出 Token |
| `latency_ms` | INTEGER | NULL, CHECK ≥0 | 调用耗时 |
| `is_current` | BOOLEAN | NOT NULL DEFAULT false | 当前有效译文标记 |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | 尝试时间 |

约束与索引：

```sql
ALTER TABLE translation_segments
  ADD CONSTRAINT ck_segments_status
    CHECK (status IN ('succeeded','failed','invalid'));

-- 每个块最多一个当前有效译文
CREATE UNIQUE INDEX uq_segments_current_success
  ON translation_segments (block_id)
  WHERE is_current = true AND status = 'succeeded';

CREATE INDEX ix_segments_block_created ON translation_segments (block_id, created_at DESC);
CREATE INDEX ix_segments_paper_status ON translation_segments (paper_id, status);
CREATE INDEX ix_segments_cache_lookup
  ON translation_segments (source_hash, config_fingerprint)
  WHERE status = 'succeeded';
```

> 规则：新译文成功时，同一事务内先把该块旧的 `is_current` 置 false，再插入/更新新行；失败与 `invalid` 行保留历史，不设 `is_current`。
> 缓存复用：同一块、`source_hash` 与 `config_fingerprint` 相同且已有 `succeeded` 当前译文时，跳过 DeepSeek 调用（PRD 8.8）。

### 5.7 `glossary_terms` 专业术语

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 术语 ID |
| `owner_user_id` | UUID | NULL, FK→`users.id` ON DELETE CASCADE | `NULL`＝系统全局术语；非空＝用户自定义 |
| `term` | TEXT | NOT NULL, CHECK 长度 1–255 | 原词（保留大小写，如 `Transformer`） |
| `normalized_term` | TEXT | NOT NULL | 小写/去首尾空白，用于匹配与唯一 |
| `explanation` | TEXT | NULL | 中文解释（辅助知识，不替代原词） |
| `category` | TEXT | NOT NULL DEFAULT `'other'`, CHECK 见 4.2 | 类别 |
| `source` | TEXT | NOT NULL DEFAULT `'user'`, CHECK 见 4.2 | 来源 |
| `protection_mode` | TEXT | NOT NULL DEFAULT `'protect'`, CHECK 见 4.2 | 强制保护 / 允许翻译 |
| `case_sensitive` | BOOLEAN | NOT NULL DEFAULT false | 匹配是否区分大小写 |
| `enabled` | BOOLEAN | NOT NULL DEFAULT true | 停用不参与术语表版本 |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

约束与索引：

```sql
-- PG15+：NULL 视为相等，保证“全局术语同名唯一 + 用户术语同名唯一”
ALTER TABLE glossary_terms
  ADD CONSTRAINT uq_glossary_scope_term
  UNIQUE NULLS NOT DISTINCT (owner_user_id, normalized_term);

CREATE INDEX ix_glossary_lookup
  ON glossary_terms (owner_user_id, normalized_term)
  WHERE enabled = true;

CREATE INDEX ix_glossary_global
  ON glossary_terms (normalized_term)
  WHERE owner_user_id IS NULL AND enabled = true;

CREATE INDEX ix_glossary_category ON glossary_terms (category);
```

> 术语表版本：翻译开始时读取“全局启用术语 + 当前用户启用术语”，按 `term|protection_mode|case_sensitive` 排序后哈希，取前 16 位十六进制作为 `glossary_version`。术语变更后，指纹变化，旧译文不会被错误复用（PRD 8.8）。

### 5.8 `vocabulary_items` 词汇条目

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 词汇 ID |
| `paper_id` | UUID | NOT NULL, FK→`papers.id` ON DELETE CASCADE | 所属论文 |
| `source_block_id` | UUID | NULL, FK→`document_blocks.id` ON DELETE SET NULL | 首次出现的上下文块 |
| `word` | TEXT | NOT NULL, CHECK 长度 1–128 | 英文单词/短语（保留原形） |
| `normalized_word` | TEXT | NOT NULL | 小写去空白，去重键 |
| `phonetic` | TEXT | NULL | 音标 |
| `part_of_speech` | TEXT | NULL | 词性（如 `adj.`） |
| `meaning_zh` | TEXT | NULL | 中文释义 |
| `context_meaning` | TEXT | NULL | 本文语境含义 |
| `example_sentence` | TEXT | NULL | 原文例句 |
| `example_translation` | TEXT | NULL | 例句中文解释 |
| `difficulty` | TEXT | NULL, CHECK CEFR | 难度等级 |
| `difficulty_source` | TEXT | NULL, CHECK | 估计/词典 |
| `category` | TEXT | NOT NULL DEFAULT `'other'`, CHECK 见 4.2 | 词汇分类 |
| `is_technical_term` | BOOLEAN | NOT NULL DEFAULT false | 技术词汇卡片 |
| `source` | TEXT | NOT NULL DEFAULT `'extracted'`, CHECK | 提取/手动 |
| `rank` | INTEGER | NULL, CHECK ≥1 | 推荐顺序（1 为最推荐） |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

约束与索引：

```sql
ALTER TABLE vocabulary_items
  ADD CONSTRAINT ck_vocab_difficulty
    CHECK (difficulty IS NULL OR difficulty IN ('A1','A2','B1','B2','C1','C2')),
  ADD CONSTRAINT ck_vocab_difficulty_source
    CHECK (difficulty_source IS NULL OR difficulty_source IN ('model_estimate','dictionary')),
  ADD CONSTRAINT ck_vocab_category
    CHECK (category IN ('academic','technical','phrase','user_focus','other')),
  ADD CONSTRAINT ck_vocab_source
    CHECK (source IN ('extracted','manual'));

CREATE UNIQUE INDEX uq_vocab_paper_word
  ON vocabulary_items (paper_id, normalized_word);

CREATE INDEX ix_vocab_paper_rank ON vocabulary_items (paper_id, rank);
CREATE INDEX ix_vocab_word ON vocabulary_items (normalized_word);
```

> 业务规则（应用层强制）：作者姓名、模型名、机构名不得写入本表；每篇 10–30 条为推荐默认值，不把数量当硬约束（PRD 9.3）。`difficulty_source='model_estimate'` 时前端必须显示“估计”。

### 5.9 `user_vocabulary` 用户收藏与学习状态

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 收藏记录 ID |
| `user_id` | UUID | NOT NULL, FK→`users.id` ON DELETE CASCADE | 用户 |
| `vocabulary_item_id` | UUID | NOT NULL, FK→`vocabulary_items.id` ON DELETE CASCADE | 词汇条目 |
| `learning_status` | TEXT | NOT NULL DEFAULT `'new'`, CHECK | 学习状态 |
| `interval_days` | INTEGER | NOT NULL DEFAULT 0, CHECK ≥0 | 当前复习间隔（天） |
| `review_count` | INTEGER | NOT NULL DEFAULT 0, CHECK ≥0 | 已复习次数 |
| `next_review_at` | TIMESTAMPTZ | NULL | 下次复习时间 |
| `last_reviewed_at` | TIMESTAMPTZ | NULL | 最近复习时间 |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | 收藏时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

约束与索引：

```sql
ALTER TABLE user_vocabulary
  ADD CONSTRAINT ck_user_vocab_learning_status
    CHECK (learning_status IN ('new','learning','reviewing','mastered'));

CREATE UNIQUE INDEX uq_user_vocab ON user_vocabulary (user_id, vocabulary_item_id);
CREATE INDEX ix_user_vocab_due ON user_vocabulary (user_id, next_review_at)
  WHERE next_review_at IS NOT NULL;
CREATE INDEX ix_user_vocab_status ON user_vocabulary (user_id, learning_status);
```

> 归属一致性：`vocabulary_items.paper_id` 必须属于同一用户，由服务层校验；数据库不建跨表复合外键（会引入冗余列）。
> 跨论文共享（D7）：当前按 `vocabulary_items` 保留论文维度，用户词库通过 `user_vocabulary` 聚合；若未来要求“同词跨论文只学一次”，可增加 `user_word_index(user_id, normalized_word)` 映射，不改现有表。

### 5.10 `vocabulary_reviews` 复习记录

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 复习记录 ID |
| `user_id` | UUID | NOT NULL, FK→`users.id` ON DELETE CASCADE | 用户 |
| `vocabulary_item_id` | UUID | NOT NULL, FK→`vocabulary_items.id` ON DELETE CASCADE | 词汇 |
| `result` | TEXT | NOT NULL, CHECK (`unknown`/`fuzzy`/`known`) | 复习结果 |
| `interval_before_days` | INTEGER | NOT NULL DEFAULT 0 | 复习前间隔 |
| `interval_after_days` | INTEGER | NOT NULL DEFAULT 0 | 复习后间隔 |
| `next_review_at` | TIMESTAMPTZ | NULL | 本次算出的下次复习时间 |
| `reviewed_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | 复习时间 |

索引：

```sql
CREATE INDEX ix_reviews_user_time ON vocabulary_reviews (user_id, reviewed_at DESC);
CREATE INDEX ix_reviews_user_item ON vocabulary_reviews (user_id, vocabulary_item_id, reviewed_at DESC);
```

> 简单间隔规则（MVP，应用层实现，后续可替换 FSRS）：
> - `unknown`：间隔重置为 0（当天/次日再复习）；
> - `fuzzy`：间隔保持或取较小增长；
> - `known`：`interval_days = max(1, interval_days * 2)`，设 `next_review_at`。
> 具体算法由后端服务实现，本表只记录结果，保证之后换算法不改历史。

### 5.11 `reading_progress` 阅读进度

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `user_id` | UUID | NOT NULL, FK→`users.id` ON DELETE CASCADE | 用户 |
| `paper_id` | UUID | NOT NULL, FK→`papers.id` ON DELETE CASCADE | 论文 |
| `current_block_id` | UUID | NULL, FK→`document_blocks.id` ON DELETE SET NULL | 当前块锚点 |
| `current_section_id` | UUID | NULL, FK→`paper_sections.id` ON DELETE SET NULL | 当前章节 |
| `percent` | NUMERIC(5,2) | NOT NULL DEFAULT 0, CHECK 0–100 | 阅读百分比 |
| `last_read_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | 最近阅读时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | 应用层更新 |

约束与索引：

```sql
ALTER TABLE reading_progress
  ADD PRIMARY KEY (user_id, paper_id),
  ADD CONSTRAINT ck_progress_percent CHECK (percent >= 0 AND percent <= 100);

CREATE INDEX ix_progress_user_last_read ON reading_progress (user_id, last_read_at DESC);
```

### 5.12 `jobs` 后台任务（ParseJob / TranslationJob 统一表）

| 字段 | 类型 | 约束 | 说明 |
| --- | --- | --- | --- |
| `id` | UUID | PK | 任务 ID |
| `paper_id` | UUID | NOT NULL, FK→`papers.id` ON DELETE CASCADE | 所属论文 |
| `user_id` | UUID | NOT NULL, FK→`users.id` ON DELETE CASCADE | 发起人 |
| `job_type` | TEXT | NOT NULL, CHECK 见 4.1 | 任务类型 |
| `block_id` | UUID | NULL, FK→`document_blocks.id` ON DELETE SET NULL | 仅 `translate_block` 使用 |
| `status` | TEXT | NOT NULL DEFAULT `'queued'`, CHECK 见 4.1 | 任务状态 |
| `stage` | TEXT | NULL | 当前阶段（见 4.1 阶段表） |
| `progress` | SMALLINT | NOT NULL DEFAULT 0, CHECK 0–100 | 0–100 |
| `total_units` | INTEGER | NULL, CHECK ≥0 | 总单元（块/页面/批次数） |
| `completed_units` | INTEGER | NULL, CHECK ≥0 | 已完成 |
| `failed_units` | INTEGER | NOT NULL DEFAULT 0, CHECK ≥0 | 失败数 |
| `cancel_requested_at` | TIMESTAMPTZ | NULL | 取消请求时间 |
| `heartbeat_at` | TIMESTAMPTZ | NULL | Worker 心跳（建议每 30s） |
| `error_code` | TEXT | NULL | 失败错误码 |
| `error_message` | TEXT | NULL | 简要错误信息（不含密钥/全文） |
| `input_fingerprint` | CHAR(64) | NULL | 输入指纹（文档版本/术语版本/模型等） |
| `queue_job_id` | TEXT | NULL | RQ job ID，便于对照 |
| `retry_of_id` | UUID | NULL, FK→`jobs.id` ON DELETE SET NULL | 重试来源任务 |
| `started_at` | TIMESTAMPTZ | NULL | 开始时间 |
| `finished_at` | TIMESTAMPTZ | NULL | 结束时间 |
| `created_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | 入队时间 |
| `updated_at` | TIMESTAMPTZ | NOT NULL DEFAULT now() | |

约束与索引：

```sql
ALTER TABLE jobs
  ADD CONSTRAINT ck_jobs_type
    CHECK (job_type IN ('url_import','parse','translate','translate_block','vocabulary','cleanup')),
  ADD CONSTRAINT ck_jobs_status
    CHECK (status IN ('queued','running','succeeded','failed','canceled')),
  ADD CONSTRAINT ck_jobs_progress CHECK (progress >= 0 AND progress <= 100),
  ADD CONSTRAINT ck_jobs_block_only_for_retranslate
    CHECK ((job_type = 'translate_block') = (block_id IS NOT NULL));

-- 同一论文同一阶段最多一个未结束任务（整篇级任务）
CREATE UNIQUE INDEX uq_jobs_active_paper_stage
  ON jobs (paper_id, job_type)
  WHERE status IN ('queued','running') AND block_id IS NULL;

-- 单块重译：同一论文同一块最多一个未结束任务；不同块可并行
CREATE UNIQUE INDEX uq_jobs_active_block
  ON jobs (paper_id, block_id)
  WHERE status IN ('queued','running') AND block_id IS NOT NULL;

CREATE INDEX ix_jobs_paper_created ON jobs (paper_id, created_at DESC);
CREATE INDEX ix_jobs_user_created ON jobs (user_id, created_at DESC);
CREATE INDEX ix_jobs_running_heartbeat ON jobs (status, heartbeat_at)
  WHERE status = 'running';
```

> **活跃任务唯一约束说明**：服务层先查已有活跃任务并返回（API 文档中的 `deduplicated=true`）；并发竞态由上述部分唯一索引兜底，冲突时捕获唯一约束错误并回读已有任务。
> **统一任务表说明**：PRD 的 ParseJob 与 TranslationJob 字段高度重合（阶段、进度、计数、错误、时间），合并为 `jobs` 后，API 的 `GET /jobs/{id}` 与 `GET /translations/jobs/{id}` 可复用同一实现；`job_type` 保留类型语义。`url_import`、`vocabulary`、`cleanup` 也使用同一生命周期。

---

## 6. 索引与关键约束汇总

| 目标 | 约束/索引 | 作用 |
| --- | --- | --- |
| 文件去重 | `uq_papers_user_file_hash`（部分唯一） | 幂等第一层；重复上传不产生新论文 |
| 活跃任务唯一 | `uq_jobs_active_paper_stage`、`uq_jobs_active_block` | 防重复解析/翻译/重译 |
| 当前译文唯一 | `uq_segments_current_success` | 每块最多一条有效译文 |
| 术语唯一 | `uq_glossary_scope_term`（NULLS NOT DISTINCT） | 全局与用户术语各自同名唯一 |
| 词汇唯一 | `uq_vocab_paper_word` | 同篇同词只出现一次 |
| 收藏唯一 | `uq_user_vocab` | 重复收藏幂等 |
| 阅读顺序 | `uq_blocks_paper_order` | 阅读流唯一、可稳定分页 |
| 图片关联 | `uq_figures_block`、`uq_figures_caption_block` | 一图一块、一图一图注 |
| 邮箱唯一 | `uq_users_email_lower` | 大小写不敏感登录 |

查询路径核对：

| 场景 | 使用索引 |
| --- | --- |
| 论文列表（按用户、时间倒序） | `ix_papers_user_created` |
| 阅读页按章节取块 | `ix_blocks_paper_section_order` |
| 目录树 | `ix_sections_paper_parent` + 章节顺序唯一索引 |
| 图片列表 | `ix_figures_paper_order` |
| 翻译 Worker 取待译块 | `ix_blocks_translate_queue` |
| 当前译文查询 | `uq_segments_current_success` + `ix_segments_block_created` |
| 术语加载 | `ix_glossary_lookup`、`ix_glossary_global` |
| 词汇复习队列 | `ix_user_vocab_due` |
| 任务轮询 | 主键 + `ix_jobs_paper_created` |
| 心跳超时回收 | `ix_jobs_running_heartbeat` |

---

## 7. 状态机与事务边界

### 7.1 任务状态机（`jobs`）

```text
queued ──claim──> running ──成功──> succeeded
  │                  │
  │                  ├──失败/心跳超时──> failed（可重试：新 job，retry_of_id 指向本行）
  │                  └──cancel_requested_at 非空且 Worker 退出──> canceled
  └──排队期取消──> canceled
```

- 同一 `(paper_id, job_type)` 的活跃任务唯一；新任务只能在旧任务 `succeeded/failed/canceled` 后创建。
- `retry_of_id` 只指向失败/取消任务；重试任务重新从阶段起点执行，跳过已成功块。
- 心跳：Worker 每 30 秒更新 `heartbeat_at`；维护任务把 `running` 且心跳超过 10 分钟的任务置 `failed`（`error_code='HEARTBEAT_TIMEOUT'`）。

### 7.2 论文阶段状态

```text
not_started → queued → running → succeeded
                              ├→ partial（有可展示结果但有失败项）
                              └→ failed
取消：无产出 → not_started；有产出 → partial
重试：failed/partial → queued（新 job）
```

`display_status` 由三阶段状态与现有任务推导（规则见 ARCH 5.3），不落库，避免双写不一致。

### 7.3 块翻译状态

```text
pending → translating → succeeded
                      ├→ failed
                      └→ stale（术语表/Prompt 变化后，下一次翻译任务会重译）
不可译块（formula/code/reference/figure）→ skipped
```

### 7.4 事务边界

| 操作 | 事务范围 |
| --- | --- |
| 解析落库 | **一个事务**：校验 `document_version` → 删除旧块/图片/章节（重解析）→ 插入新章节/块/图片 → 更新 `papers` 状态。文件先写对象存储，DB 失败时由清理任务删除孤儿文件 |
| 翻译单批 | DeepSeek 调用在事务外；返回并校验通过后，**一个短事务**：旧当前译文置 false → 插入新片段（is_current=true）→ 更新块状态 → 更新任务计数 |
| 任务领取 | `UPDATE jobs SET status='running', started_at=now(), heartbeat_at=now() WHERE id=:id AND status='queued' RETURNING id`；无返回则说明已被领取 |
| 词汇写入 | 按批事务插入 `vocabulary_items`，同篇同词 `ON CONFLICT (paper_id, normalized_word) DO UPDATE` |
| 阅读进度 | 单条 `INSERT ... ON CONFLICT (user_id, paper_id) DO UPDATE` |
| 删除论文 | 事务内软删（`deleted_at`）；清理任务先枚举对象键，再硬删数据库行并删除文件；文件删除失败则保留墓碑重试 |
| 收藏/复习 | 收藏 `ON CONFLICT (user_id, vocabulary_item_id) DO NOTHING`；复习记录为追加事件 |

---

## 8. 数据生命周期

### 8.1 删除与级联

| 删除对象 | 级联行为 |
| --- | --- |
| `users` | 论文、术语、收藏、复习记录、阅读进度、任务全部级联删除 |
| `papers`（硬删） | 章节、块、图片、译文、词汇、任务、阅读进度级联删除；对象存储文件由 `cleanup` 任务删除 |
| `papers`（软删） | 用户不可见；禁止新任务；后台清理完成后硬删 |
| `paper_sections` | 块 `section_id` 置 NULL（重解析时整树替换，不依赖此路径） |
| `document_blocks` | 译文、图片锚点、收藏上下文、进度锚点级联或置空 |
| `glossary_terms`（用户术语） | 用户删除时级联 |

> 删除顺序：先删对象存储文件，再硬删数据库行？不推荐——文件删除失败会导致数据丢失。采用：软删 → 清理任务枚举所有 `storage_key` → 删除文件（幂等，不存在视为成功）→ 硬删数据库行。若文件删除连续失败，保留墓碑与任务错误，用户侧仍不可见。

### 8.2 保留与清理

| 数据 | 策略 |
| --- | --- |
| 原始 PDF/DOCX | 保留至用户删除论文；不自动过期 |
| 提取图片 | 随论文删除；重解析产生的旧图片由清理任务回收 |
| 翻译历史片段 | 默认保留；维护任务可清理“非当前且超过 30 天”的片段（可配置） |
| 解析中间产物（`parsed/`） | 默认保留最近一个 `document_version`，旧版本清理 |
| 任务记录 | 保留用于审计；随论文删除 |
| 日志 | 不落数据库；不入全文与密钥 |

### 8.3 备份

- PostgreSQL 每日逻辑备份（`pg_dump`）+ 对象存储同步备份。
- 必须保证“数据库备份 + 对象存储备份”成对恢复，否则图片/原文丢失。
- 恢复演练列入第七阶段测试任务。

---

## 9. 迁移与初始化

1. **迁移工具**：Alembic；初始迁移创建全部表、约束、索引。
2. **扩展**：MVP 不依赖额外扩展；`gen_random_uuid()` 为 PostgreSQL 13+ 内置。V1 全文检索再启用 `pg_trgm`。
3. **`NULLS NOT DISTINCT`** 需要 PostgreSQL 15+；基线 16，OK。SQLAlchemy/Alembic 若不直接支持，使用 `op.execute` 原生 SQL 建立该约束。
4. **系统术语种子**：`scripts/seed_glossary.py`（后续实现）以幂等方式写入全局术语（`owner_user_id IS NULL, source='system'`）；不放在数据库迁移中，避免迁移与数据耦合。
5. **单用户初始化**：`scripts/seed_owner.py` 创建固定 owner；`AUTH_MODE=single_user` 时不开放注册。
6. **命名规范**：表名 snake_case 复数；索引 `ix_` / `uq_` / `ck_` 前缀；外键 `fk_`。
7. **禁止**在迁移中写入用户上传内容或图片二进制。

---

## 10. 安全与权限

1. **数据库账号**：应用使用非超级用户，仅拥有业务 schema 的 DML/DDL（迁移账号与运行账号分离，MVP 可同一账号但必须非超级用户）。
2. **归属隔离**：所有子表通过 `paper_id` / `user_id` 回溯归属；应用层每条查询必须带用户条件。未来可启用 PostgreSQL RLS 作为第二道防线（MVP 不启用，避免连接池上下文复杂度）。
3. **密钥**：数据库不存 DeepSeek Key、JWT 签名密钥；`.env` 或密钥管理服务注入。
4. **敏感文本**：论文正文属用户隐私；错误信息、日志、监控不记录全文或译文。
5. **备份加密**：生产备份文件加密存储；访问最小化。
6. **无二进制**：再次强调——禁止新增 `BYTEA`/OID 字段承载用户文件；代码评审与迁移评审必须检查。

---

## 11. 容量与增长预估（假设，待 A2 确认）

| 表 | 单篇规模 | 增长特征 |
| --- | --- | --- |
| `document_blocks` | 500–5,000 行/篇 | 最大业务表；按 `paper_id` 查询，索引已覆盖 |
| `figure_assets` | 0–100 行/篇 | 小 |
| `translation_segments` | 与可译块同量级 × 尝试次数 | 历史尝试会增长；按 8.2 清理 |
| `vocabulary_items` | 10–30 行/篇 | 小 |
| `jobs` | 每阶段每重试 1 行 | 小 |
| `paper_sections` | 10–200 行/篇 | 小 |

MVP 不分区；当 `document_blocks` 达到千万级再评估按 `paper_id` 哈希分区或冷归档。此容量假设不影响当前设计。

---

## 12. 待确认项对数据模型的影响

> 编号继承 ARCH 第 11 章，共 11 项。2026-12-08 负责人已确认按默认假设推进，本表结构按此设计，不因未决项阻塞。

| 编号 | 影响 | 当前设计如何容纳 |
| --- | --- | --- |
| D1 多目标语言 | `papers.target_language`、`translation_segments.target_language` 已预留 | 首版仅允许 `zh-CN`；多语言时为每个目标语言生成独立片段 |
| D2 注册登录 / 单用户 | `users` 表始终存在 | 单用户模式种子 owner；权限逻辑不变 |
| D3 批量上传 | 无表结构变化 | 每文件一条 paper，天然支持 |
| D4 Word 导出 | 未来可新增 `jobs.job_type='export'` | CHECK 需迁移扩展；或独立导出表 |
| D5 双语 PDF | 同上；产物走对象存储 | 无二进制入库 |
| D6 AI 问答进 MVP | 当前无 AI 表 | V1 可新增 `ai_interactions`（问题/回答/引用块），不影响现有表 |
| D7 词库跨论文共享 | 现按论文维度 | 后续加 `user_word_index(user_id, normalized_word)` 映射即可 |
| D8 Zotero | 无表 | 外部集成，不涉及核心模型 |
| A1 GPU/内存 | 无表影响 | 解析器版本与运行规格记录在 `parser_version`/部署配置 |
| A2 容量目标 | 无表影响 | 见第 11 章假设 |
| A3 搜索延后 | 无表影响 | V1 再启用 `pg_trgm`/GIN 索引 |

---

## 13. 变更记录

| 版本 | 日期 | 变更 | 作者 |
| --- | --- | --- | --- |
| v1.0 | 2026-12-08 | 首版：12 张表、枚举、索引、状态机、事务边界、生命周期 | 项目架构设计师 |
| v1.1 | 2026-12-08 | CR-001：`papers` 新增 `display_title`（用户显示名）；`title` 明确为解析标题；启动幂等 ALTER 说明；CR-002/CR-003/CR-004 无结构变更（CR-004 复用 `vocabulary_items.source`） | 项目架构设计师 |
| v1.2 | 2026-12-08 | CR-006：自动词汇提取停用；`papers.vocabulary_status` 标记未使用；`vocabulary_items` 新行只写 `source='manual'`；旧 extracted 行保留不展示；无表结构变更 | 项目架构设计师 |
