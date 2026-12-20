# 知识模块说明

本目录保存可跨任务复用的项目知识。创建或更新前先读取 `docs/INDEX.md`，优先更新职责相同的现有模块。

每个正文文件使用以下 frontmatter：

```yaml
---
id: domain.example
kind: domain
description: 一句话说明该模块能回答什么
read_when:
  - 遇到某类具体问题时
status: active
---
```

- `kind`：`architecture`、`decision`、`domain`、`reference`、`learning`、`evidence`。
- `status`：`draft`、`active`、`superseded`、`archived`。
- 可选字段：`sources`、`last_verified`、`write_policy`、`superseded_by`；不要填写空值。
- `sources` 只能使用存在的项目相对路径，或 `http(s)`、`doi:`、`urn:` URI。
