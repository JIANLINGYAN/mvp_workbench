# MVP 代码架构改造 · 实施规格（已获批准，待执行）

> 依据 `MVP-ARCHITECTURE-REVIEW.md` 的 Q1–Q5 决议。
> **本规格先于代码落地**，目的是让实现一次到位、每步可独立验证。

---

## 0. 约束（不变）

- **单向依赖方向不变**：`port → view → nav → presenter → model → domain`。
  `core.cli check` 仍必须全绿；Presenter 的无头单测仍必须通过。
- **IR 仍是唯一真源**；生成物仍全部由 IR 生成。
- **USER 块语义不变**：用户代码永不被覆盖。

---

## 1. 目标目录布局（Q1 + Q2 + Q3）

### 1.1 工程目录

```
projects/<工程名>/
  project.json                 IR 唯一真源
  io.json                      IR 的兼容投影
  mvp/                         ← 生成物，按层分子目录
    domain/                    L1 纯类型
      app_types.h
      app_cmd.h  app_cmd.c
    model/                     L2 状态
      app_model.h  app_model.c
      app_model_fields.h       ← 原 app_model_user.h（改名，F7）
      app_io_table.h  app_io_table.c
      io_store.h  io_store.c
    presenter/                 L3 纯逻辑
      app_edges.h  app_edges.c        ← 补上缺失的 .h（原文件没有头）
      app_presenter.h  app_presenter.c ← 首次出现：把 presenter 从 runtime 拆出（见 §4）
    view/                      L4 唯一允许碰 LVGL
      app_nav_table.h  app_nav_table.c
      view_bind.h  view_bind.c
      view_display.h  view_display.c
      view_overrides.h  view_overrides.c   ← 原 ui_overrides.*
      io_view.h  io_view.c
      assets.h                 ← 原 images.h + fonts.h 合并
    ui/                        L5 页面树（生成或导入）
      ui.c ui.h aidogui_objects.h
      screens/ui_*.c
      custom/custom.c
      images/*.c               ← 导入的图片资源
      fonts/*.c                ← 导入的字体资源
    ARCHITECTURE.txt
  user/                        ← Q2：用户代码唯一落点
    app_model_hooks.h/.c       ← model_on_cmd
    app_view_hooks.h/.c        ← view_apply
```

### 1.2 运行时（工程无关）

```
engine/app/runtime/
  app_types.h          ← 原 mvp_domain.h（改名，与生成物同前缀）
  app_presenter.c/.h   ← 原 mvp_presenter.c（改名）
  app_nav.c/.h         ← 原 mvp_nav.c + app_nav.h
  app_view.c/.h        ← 原 mvp_view.c/.h
  app_bridge.c/.h      ← 原 mvp_bridge.c
  app_nav_api.h  app_view_api.h  app_types_internal.h
```

> 运行时与生成物**统一用 `app_` 前缀**（Q3）。
> `mvp_` 前缀退役——它同时被用来指「框架层」和「MVP 概念」，是歧义来源。

---

## 2. 命名映射表（Q3）

| 现状 | 新名 | 类型 |
|---|---|---|
| `mvp_domain.h/.c` | `app_types.h/.c` | 运行时 |
| `mvp_types.h` | `app_types_internal.h` | 运行时 |
| `mvp_presenter.c` | `app_presenter.c` | 运行时 → **生成物**（§4） |
| `mvp_nav.c` | `app_nav.c` | 运行时 |
| `app_nav.h` | `app_nav.h` | 运行时 |
| `mvp_view.c/.h` | `app_view.c/.h` | 运行时 |
| `mvp_bridge.c` | `app_bridge.c` | 运行时 |
| `mvp_view_api.h` | `app_view_api.h` | 运行时 |
| `app_nav_api.h` | `app_nav_api.h` | 运行时 |
| `mvp_edges[]` | `app_edges[]` | 符号 |
| `mvp_screens[]` | `app_screens[]` | 符号 |
| `mvp_edge_t` | `app_edge_t` | 符号 |
| `mvp_screen_desc_t` | `app_screen_desc_t` | 符号 |
| `app_model_user.h` | `app_model_fields.h` | 生成物（F7 命名误导） |
| `ui_overrides.h/.c` | `view_overrides.h/.c` | 生成物（与其它 view_* 对齐） |
| `images.h` + `fonts.h` | `assets.h` | 生成物（合并） |
| `mvp_meta.json` | — | **删除**（Q5） |
| `transitions.csv` | — | **删除**（Q5） |

---

## 3. 用户代码搬迁（Q2）

### 3.1 目标

`projects/<工程名>/user/` 成为**用户代码唯一落点**；
`mvp/` 下只保留生成的骨架 + 一个空的钩子实现。

### 3.2 机制

生成物里保留薄壳，用户实现放 `user/`：

```c
/* mvp/model/app_model.c （生成） */
#include "app_model.h"
#include "app_model_hooks.h"     /* ← user/ 里的声明 */
...
void model_on_cmd(app_model_t * m, app_cmd_t cmd,
                  app_screen_id_t from, app_screen_id_t to)
{
    model_on_cmd_user(m, cmd, from, to);   /* 转发到用户实现 */
}
```

```c
/* projects/<名>/user/app_model_hooks.c （用户） */
#include "app_model_hooks.h"
void model_on_cmd_user(app_model_t * m, app_cmd_t cmd,
                       app_screen_id_t from, app_screen_id_t to)
{
    switch (cmd) { /* 用户的业务逻辑 */ }
}
```

- 生成器检测 `user/app_model_hooks.c` 是否存在 → 存在则**不**生成薄壳里的默认实现；
  不存在则生成一个空实现，保证工程一定能编译。
- **迁移兼容**：现有工程的 `MVP_USER_BEGIN/END` 块在首次生成时被**抽取**到 `user/`，
  之后原文件里的块被清空（保留标记以便识别已迁移）。

### 3.3 实际落地（S1 已完成）

- `user/app_model_hooks.c` / `user/app_view_hooks.c` 由生成器创建一次，此后永不触碰。
- 生成物里 `app_model.c` / `view_apply.c` 只剩转发用的薄壳。
- 旧 `MVP_USER_BEGIN/END` 块首次生成时自动迁移（连同原 `#include`，保证仍能编译）。
- `core.cli check` 现在也扫描 `user/app_model_hooks.c`：模型层不许碰 LVGL；
  视图钩子（`app_view_hooks.c`）属于视图层，可以用 LVGL。

### 3.4 好处

- 「我要写业务代码 → 去 `user/`」唯一答案（F9）。
- 用户文件不再被生成器触碰，不再需要 USER 块机制来防覆盖。
- USER 块机制可以**保留但标记为 legacy**，给外部工程一个迁移期。

---

## 4. Presenter 的位置（需要决策，我给倾向）

**现状**：`mvp_presenter.c` 在**运行时**（全局共享），但它依赖 `mvp_edges[]`（**工程级生成物**）。
→ 这意味着运行时无法独立编译，必须链接工程的生成物。

**两种选择**：

| | A. 留在运行时 | B. 移入生成物 |
|---|---|---|
| 运行时可独立编译 | ❌ | ✅（但 presenter 是"框架逻辑"，每工程一份略浪费） |
| 依赖方向 | 生成物 → 运行时 | 生成物 → 运行时（types） |
| 工程级定制 | 不可能 | 可以 |

**倾向：保持 A（留在运行时），但把 `app_edges[]` 的声明补上 `app_edges.h`**，
让运行时通过一个显式的头依赖工程生成物，依赖关系可见（缓解 F4）。

> 若后续要做「每工程的 presenter 变体」，再迁到 B。

---

## 5. IO 表搬迁（Q4）

把 `scripts/gen_mvp.py` 的 6 个文件产出搬进 `core/templates/`：

| 现状 | 新 |
|---|---|
| `scripts/gen_mvp.py`（动态 import，~1600 行） | 拆成 `core/templates/io_table.c.tpl` / `io_store.c.tpl` / `io_view.c.tpl` + `core/io_generator.py` 内的渲染逻辑 |
| `core/io_generator.py`（动态 import 它） | 改为纯模板渲染，**不再依赖 legacy 脚本** |

**迁移前置**：先做一次「行为快照」测试——对同一份 IR，
legacy 生成物与新模板生成物**逐字节一致**（或至少 API 完全一致 + 行为一致）。
不一致的地方列出来逐条判定。

> 这是四步里风险最高的一步，所以放最后。

---

## 6. CMake 变更（Q1）

```cmake
# 现状：把所有生成物拍平
file(GLOB _MVP_PROJ_SOURCES CONFIGURE_DEPENDS "${MVP_DIR}/*.c")

# 改为：按层收集
file(GLOB _MVP_DOMAIN_SOURCES   CONFIGURE_DEPENDS "${MVP_DIR}/domain/*.c")
file(GLOB _MVP_MODEL_SOURCES    CONFIGURE_DEPENDS "${MVP_DIR}/model/*.c")
file(GLOB _MVP_PRESENTER_SOURCES CONFIGURE_DEPENDS "${MVP_DIR}/presenter/*.c")
file(GLOB _MVP_VIEW_SOURCES     CONFIGURE_DEPENDS "${MVP_DIR}/view/*.c")
```

- `ui/CMakeLists.txt` 保持自己的 `UI_TREE_SOURCES`，但图片/字体资源目录改为 `ui/images/`、`ui/fonts/`（已在做）。
- include 路径需要加 `${MVP_DIR}/domain` 等，使 `#include "app_types.h"` 等能解析。

---

## 7. arch_check 变更

`core/arch_check.py` 现在按文件名/内容判定层次。改造后需按**新目录**判定：

| 规则 | 新判定依据 |
|---|---|
| domain/model/presenter 零 LVGL | `mvp/domain/` `mvp/model/` `mvp/presenter/` 下的文件不得出现 `lvgl.h` / `ui.h` / `aidogui_objects.h` / `lv_obj_t` |
| 运行时零 LVGL（除 view/port） | `engine/app/runtime/app_bridge.c`、`app_view.c` 允许 LVGL；`app_presenter.c`、`app_nav.c` **不允许** |

> `app_nav.c` 现在允许 LVGL（它创建/加载屏幕）。**要么把 LVGL 部分挪进 `app_bridge.c`，
> 要么把 nav 划为 view 层**。倾向后者：`app_nav.c` 只算「导航决策」，LVGL 调用交给 bridge。

---

## 8. 陈旧文件清理（关键风险点）

**改变输出布局会让旧文件残留在 `projects/<名>/mvp/`**（例如 `app_cmd.c` 还在，新的在 `domain/app_cmd.c`）。
必须处理，否则会出现**两份 `app_cmd.c` 同时参与编译 → 重复符号**。

方案：生成器维护一份 **输出清单**（`mvp/.manifest.json`），每次生成：
1. 计算本轮应产出的文件集合；
2. 扫描 `mvp/` 下已存在的 `.c/.h`；
3. **不在清单里的旧文件 → 删除**（并在结果里报告 `removed`）。

> 现有 `GenerateResult` 已经有 `removed` 字段（IO 表在用），正好复用。
> 同时 `core.cli check` 应能检出「同一工程里存在重复 basename 的 .c」。

---

## 9. 执行顺序（每步独立可提交、可验证）

| 步 | 内容 | 验证 | 风险 | 状态 |
|---|---|---|---|---|
| **S1** | 用户代码目录 `user/`（Q2）+ 钩子薄壳 + 现有 USER 块迁移 | 18 项测试；`arch_baseline.mjs` 比对仿真日志行为不变 | 低 | ✅ **已完成** |
| **S2** | 物理分层目录 + CMake 按层收集（Q1） | `core.cli build` 通过；`core.cli check` 全绿 | 中 |
| **S3** | 命名统一 `app_`（Q3）+ 符号重命名 + 陈旧文件清理（§8） | `core.cli check`；两个示例工程重新生成后行为一致 | 中 |
| **S4** | IO 表搬迁进 `core/`（Q4） | 行为快照测试；`core/io_generator.py` 不再 import legacy | 高 |

每步完成后：重新生成所有示例工程 → 构建 → 跑 5 个冒烟 → 截图比对。

---

## 10. 不在本轮范围内

- EEZ 运行时主题（画面一致性）。
- 自定义 TTF 字体转换器。
- `userWidgets`（自定义组件）支持。

---

## 11. 开工前检查清单

- [ ] 子 agent（nadir9 菜单实现）已结束并提交，避免同时改 `core/generator.py` / `core/templates/*` / `core/ir/*`。
- [ ] 基线可复现：`python -X utf8 -m unittest discover -s core/tests`（17 项）+ 5 个冒烟全绿。
- [ ] 两个示例工程的 IR 已入库（`projects/native_interface_lvgl_with_flow/`、`projects/nadir9_mini/`），便于回归比对。
