---
name: my-knowledge-wiki
description: 只读查询个人 Knowledge 服务的文章、章节和知识结构，生成带原文引用的说明。适用于查找个人知识库已有的课程或博客、根据库内资料解释概念与追溯先修知识。
metadata: {"openclaw":{"skillKey":"my-knowledge-wiki","emoji":"🧭","homepage":"https://github.com/luohao-brian/my-skills/tree/main/openclaw-skills/my-knowledge-wiki","requires":{"anyBins":["python3","python"]}}}
---

# My Knowledge Wiki

优先调用已连接的 My Knowledge Wiki MCP 工具。没有原生工具时，用下方脚本向同一 MCP 服务发起查询。

## Required Reads

- MCP 工具、命令、连接方式、响应字段、快照语义和知识组织模型见 [references/query-contract.md](references/query-contract.md)。

## Commands

用 `wiki_search` 和 `wiki_retrieve` 找到文章和原文，再用 `wiki_article` 核对标题和链接。带引用的回答用 `wiki_query`。概念、知识结构、文章绑定和证据图分别用 `wiki_learning`、`wiki_ontology`、`wiki_binding`、`wiki_graph`。同一次查询只选一个入口。

```bash
python3 {baseDir}/scripts/knowledge_query.py query "DDPM 依赖哪些数学知识？"
python3 {baseDir}/scripts/knowledge_query.py learning "DDPM"
python3 {baseDir}/scripts/knowledge_query.py retrieve "DDPM"
python3 {baseDir}/scripts/knowledge_query.py ontology --domain-id mathematics
python3 {baseDir}/scripts/knowledge_query.py binding <article-id>
python3 {baseDir}/scripts/knowledge_query.py graph <article-id>
```

## Interface Contract

- `query` 返回带 citation 的回答；`search` 返回候选 Section；`retrieve` 返回 Section 原文与相邻上下文；`article` 返回文章摘要和公开链接；`binding` 返回文章的 primary/related Ontology 绑定及 Leaf 证据；`graph` 返回文章的证据实体、关系和来源 Leaf；`learning` 返回焦点概念、局部关系和材料；`ontology` 返回全局导航骨架或指定领域的审校概念图，`--full` 请求完整领域视图。
- 服务是只读、同步请求接口，不提供异步 task、job 状态或任务管理。`request_id` 是请求 trace 标识，不是任务 ID。
- `content_revision`、`knowledge_revision` 和 `ontology_revision` 标识响应所属的内容、知识投影和 Ontology 快照；`truncated`、`degraded` 和 `warnings` 描述响应完整性或降级状态。字段定义见查询契约。
- Ontology 以 domain、meta-node、concept 和 reviewed edge 组织知识。课程、Blog、论文和技术分析是挂在概念上的 resource，不是 Ontology 节点；文章中的实体和描述关系属于 Evidence Graph，不会自动变成 Ontology 节点或正式关系。
- 查询凭证由 MCP 服务管理。阅读原文链接需要单独的 Web Key，回复中只提供链接。
- 脚本成功时输出完整的结构化结果。请求失败时报告 MCP 错误，保留空结果与调用失败的区别。
