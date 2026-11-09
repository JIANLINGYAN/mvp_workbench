# projects/SnakeHandheld

旧式工程槽位（仅用于回归对比）。新工程用
`python -m core.cli import <export-dir> --name <Project>` 创建到 `projects/<Project>/`：
`ui/` 是真实导入树，`project.json` 是唯一真源。

- Linux / 开发机：`ui` → 符号链接到引擎 `ui_import/SnakeHandheld`
- Windows：直接由 `core.cli import` 导入，不再需要手动拷贝脚本

迁移表：`../../engine/tests/transitions_snake.csv`
