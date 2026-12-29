# Query Contract

## MCP connection

原生客户端调用已连接的 My Knowledge Wiki MCP。脚本发送一次 JSON-RPC `tools/call`，读取 `result.structuredContent`。两种方式都由适配器持有 Knowledge API 凭证。

同机运行时，脚本访问 `http://127.0.0.1:8080/mcp`。远程使用时，将 `$HOME/.config/my-knowledge-wiki/server.env` 链接到获授权的 SSH 连接配置，例如已有的 codex-claw-admin 服务器配置。脚本只读取 `SERVER_HOST` 和可选的 `SERVER_SSH_KEY`，不执行配置文件。主机指纹必须已信任。每次调用通过 SSH 标准输入输出转发到远端回环端口，结束后关闭连接。配置损坏或连接失败时直接报错。

## Commands and tools

| Command | MCP tool | Arguments | Use |
| --- | --- | --- | --- |
| `query` | `wiki_query` | `question, retrieval_mode, max_citations` | 带原文引用的回答 |
| `learning` | `wiki_learning` | `concept, node_limit` | 按名称或别名解析概念并读取局部结构 |
| `retrieve` | `wiki_retrieve` | `query, mode, limit, sections_per_article` | 命中 Section 和相邻 Leaf |
| `search` | `wiki_search` | `query, mode, limit` | 候选文章与命中摘要 |
| `ontology` | `wiki_ontology` | `domain_id, node_limit, full` | 跨领域导航或指定领域的审校图 |
| `article` | `wiki_article` | `article_id` | 摘要、更新时间、Leaf 数量和原文链接 |
| `binding` | `wiki_binding` | `article_id` | 文章的 Ontology 绑定及 Leaf 证据 |
| `graph` | `wiki_graph` | `article_id, include_sources` | 实体、描述关系和来源 Leaf |

问答只支持 `hybrid` 和 `graph_hybrid`，最多 12 条引用。关键词或向量检索使用 `search`（最多 50 条）或 `retrieve`（最多 20 篇，每篇最多 8 节）。问题和检索词为 1 到 512 个字符。后端向量检索和回答生成可能依次等待 30 秒和 60 秒，MCP 默认等待后端 100 秒，脚本默认等待 MCP 110 秒。

常用参数通过 `python3 {baseDir}/scripts/knowledge_query.py <command> --help` 查看。

## Execution model

所有命令都是同步、只读请求，没有异步 task 或 job 生命周期。`request_id` 用于请求关联和服务端 trace，不表示可轮询、取消或恢复的任务。

- 成功：退出码 `0`，stdout 为未经裁剪的服务 JSON。
- 配置、SSH、网络、MCP 或响应格式错误：非零退出码，stderr 为脱敏错误，stdout 为空。
- HTTP `429` 表示配额耗尽，`502` 表示后端调用失败，`503` 表示服务繁忙。

## Shared response envelope

| Field | Meaning |
| --- | --- |
| `request_id` | 单次 HTTP 请求的关联标识。 |
| `content_revision` | publication 内容快照标识。 |
| `knowledge_revision` | chunk、检索索引、embedding、Ontology binding、Graph 和引用阅读投影组成的知识快照标识。相同值表示响应来自同一知识事实集合。 |
| `ontology_revision` | Ontology 定义、节点和审校关系的结构版本；只出现在 Ontology 相关响应。 |
| `truncated` | 节点或关系是否因 limit 被截断；只出现在图结构响应。 |
| `degraded` | 检索是否从请求模式降级执行；只出现在检索和回答响应。 |
| `warnings` | 服务返回的降级或质量提示列表。 |
| `mode_requested` | 客户端请求的检索模式。 |
| `mode_executed` | 服务实际执行的检索模式。 |
| `took_ms` | 服务端请求耗时，单位毫秒。 |

这些字段描述响应来源、执行状态和完整性，不修改服务状态，也不承担 task management。

## Command response fields

### `query`

- `answer`：服务生成或抽取的回答。
- `citations[]`：回答引用。字段包括 `id`、`article_id`、`chunk_id`、`title`、`public_url`、`section_title` 和 `excerpt`。
- `retrieval`：检索执行摘要。字段包括 `mode_requested`、`mode_executed`、`candidate_chunks`、`context_chunks`、`graph_entities` 和 `graph_relationships`。
- 共享字段：`request_id`、`content_revision`、`knowledge_revision`、`degraded`、`warnings`。

### `search`

- `results[]`：候选 Section。字段包括 `article_id`、`chunk_id`、`section_id`、`title`、`public_url`、`section_title`、`heading_path`、`snippet`、`matched_by` 和 `scores`。
- `scores`：包含 `keyword_bm25`、`keyword_rank`、`semantic_distance`、`semantic_rank` 和 `fusion`。
- 共享字段：`request_id`、`content_revision`、`knowledge_revision`、`mode_requested`、`mode_executed`、`degraded`、`warnings`、`took_ms`。

### `retrieve`

- `query`：规范化后的查询文本。
- `articles[]`：文章级结果，字段包括 `article_id`、`title`、`public_url` 和 `sections`。
- `articles[].sections[]`：Section 原文与扩展上下文，字段包括 `section_id`、`section_title`、`chunk_id`、`content`、`start_line`、`end_line`、`matched_by`、`matched_chunk_ids`、`expanded_chunk_ids` 和 `scores`。
- 共享字段与 `search` 相同。

### `learning`

- `focus`：命中的焦点概念。
- `nodes[]`：焦点和直接邻域。字段包括 `id`、`domain_id`、`domain_label`、`kind`、`label`、`description`、`route`、`focus`、`explanation` 和 `articles`。
- `nodes[].articles[]`：挂载资源。字段包括 `article_id`、`title`、`public_url`、`brief`、`type` 和 publication 可用的 `binding_role`。
- `edges[]`：局部审校关系，字段包括 `source`、`target`、`relation` 和 `label`。
- 共享字段：`request_id`、`content_revision`、`knowledge_revision`、`ontology_revision`、`truncated`。

### `ontology`

- `nodes[]`：图节点。字段包括 `id`、`domain_id`、`domain_label`、`parent_id`、`kind`、`label`、`description`、`route`、`article_count` 和 `course_count`。
- `edges[]`：图关系，字段包括 `source`、`target` 和 `type`。
- 不带 `domain_id` 时返回稳定的跨领域导航骨架；带 `domain_id` 时返回该领域全部受审阅节点和域内关系。
- `--full` 映射为 `full=true`，用于请求所选领域的完整概念视图；不带 `--full` 时服务可返回有界导航骨架。
- 共享字段：`request_id`、`content_revision`、`knowledge_revision`、`ontology_revision`、`truncated`。

### `article`

- 返回 `article`，包括 `article_id`、`source_path`、`title`、`sha256`、`updated_at`、`chunk_count` 和 `public_url`。
- 文章正文不由该命令返回；使用 `retrieve` 查询 Section/Leaf，使用 `public_url` 跳转原文。
- 共享字段：`request_id`、`content_revision`。

### `binding`

- 返回 `primary_binding`、`related_bindings` 和 `concept_evidence`。
- 每条 `concept_evidence` 都应包含 `chunk_id`、`heading_path`、`source_quote`、`excerpt`、`start_line`、`end_line` 和 `public_url`。
- 没有可靠主概念时服务可以返回空主绑定或 `unbound` 结果；不能把文章标题当作正文证据。

### `graph`

- 返回 `nodes`、`edges` 和 `truncated`；关系在默认 `include_sources=true` 时附带来源 Leaf。
- 图谱事实来自文章 Leaf 的 Evidence Graph。它用于解释和检索，不会写回正式 Ontology。
- `--no-sources` 只在不需要来源展开时使用；回答或审阅事实时保留来源。

## Knowledge organization

```text
Knowledge snapshot
├── domain
│   ├── meta-node                结构分组或导航层级
│   │   └── concept              具体知识概念
│   └── reviewed edge
│       ├── contains/member_of   层级归属
│       ├── prerequisite         有方向的前置关系
│       └── related              无前置含义的相关关系
└── resource
    ├── course
    └── publication
        └── section/chunk        citation 和原文定位
```

- domain 是顶层知识领域。
- meta-node 和 concept 都是 Ontology 节点；meta-node 提供稳定的组织尺度，concept 表示具体概念。
- course、Blog、论文和技术分析属于 resource，通过 binding 挂到概念，不作为 Ontology 节点。
- 全局 `ontology` 是跨领域 meta 导航骨架，不等于所有细粒度 concept 的并集。
- 指定 `domain_id` 的 `ontology` 是该领域的完整审校视图，可能包含尚无 resource 的节点。
- `learning` 是一个概念的局部投影：焦点、直接关系、解释和挂载资源。
- `search` 和 `retrieve` 是 publication/section 读取面；`query` 在该读取面上返回 answer 和 citation。
- `binding` 是文章到 Ontology 的关联读取面；`graph` 是文章到 Evidence Graph 的事实读取面。二者不是同一套关系，也不互相改写。
