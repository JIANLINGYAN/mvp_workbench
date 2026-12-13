---
name: aiui-incremental
description: Regenerate an existing aiui project without replacing whole files. Use when a feature changes after the project is already in git, when reviewing gen --plan, or when a generated file was edited locally.
---

# aiui incremental：只改必要文件

## 先计划

```bash
aiui gen --project <dir> --plan --json
```

看 `added/changed/conflicts/semantic`；不要直接 `--force`。

## 默认安全更新

```bash
aiui gen --project <dir> --json
```

- 未变化文件不写、mtime 不变；
- 稳定 ID 保证已有 enum 不平移；
- 按屏文件 `ui/src/screens/*.c`，加控件只改所属屏；
- 手改生成文件 → `E_GENERATED_MODIFIED`。

## 冲突

- `--adopt <path>`：确认为 user-owned，之后不再生成；
- `--new`：写 `.new` 对照，不动原文件；
- `--force`：明确覆盖。

## 检查

```bash
git diff --stat
aiui build && aiui test && aiui verify
```

首次从旧布局迁移会有一次较大 diff；之后应只涉及预期文件。
