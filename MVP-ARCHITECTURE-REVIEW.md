# 导出 MVP 代码架构 · 现状与易用性评审（待把关）

> 这是**任务 2**（优化导出的 MVP 代码架构）的输入材料，供你审阅、定调。
> 结论都基于当前代码，文件路径可点开核对。**本文档只描述现状与问题，不擅自定方案。**

---

## 1. 当前生成物的物理形态

```
projects/<工程名>/
  project.json          IR 唯一真源
  io.json               IR 的兼容投影
  mvp/                  ← 生成物，全平铺，无子目录
    app_cmd.h/.c              命令枚举
    app_model.h/.c            模型（USER 块：model_on_cmd）
    app_model_user.h          模型字段声明（实际由 IO 表生成器产出）
    app_edges.c               导航边表          ← 定义 mvp_edges[]
    app_nav_table.c           屏幕描述表        ← 定义 mvp_screens[]
    view_bind.c/.h            控件 → 命令
    view_display.c/.h         模型字段 → 控件   （生成）
    view_apply.c/.h           用户钩子          （USER 块）
    ui_overrides.h/.c         UI 微调覆盖
    app_io_table.h/.c         IO 表             ← legacy：scripts/gen_mvp.py 生成
    io_store.h/.c             IO 键值存储      ← legacy
    io_view.h/.c              IO → 控件        ← legacy
    images.h                  图片符号声明
    fonts.h                   字体符号声明
    mvp_meta.json             旧 GUI 兼容视图  ← 无消费者
    transitions.csv           脚本测试用        ← 无消费者
    ARCHITECTURE.txt          分层说明（纯文字）

engine/app/runtime/     ← 运行时，工程无关，全局共享
  mvp_domain.h/.c           纯 C 类型（app_screen_id_t / app_cmd_t / mvp_edge_t）
  mvp_presenter.c/.h        命令 → 模型钩子 → 导航 → 刷新
  mvp_nav.c + app_nav.h     导航实现
  mvp_view.c/.h             控件绑定与事件
  mvp_bridge.c              模型刷新 → LVGL 刷新（唯一允许碰 LVGL 的桥）
  app_nav_api.h mvp_view_api.h mvp_types.h view_bind.h view_apply.h
```

---

## 2. 易用性摩擦点（按影响排序）

### F1 · 分层只存在于文字里，文件全平铺

`ARCHITECTURE.txt` 写了 L1..L6，但 `mvp/` 里 24 个文件平铺在一层。
想改「模型层」得先猜 `app_model.c` 是模型、`app_io_table.c` 也是模型、`app_edges.c` 却是导航边。

> **候选**：物理分层 `mvp/domain/ mvp/model/ mvp/presenter/ mvp/view/ mvp/contract/`，
> CMake 的 `file(GLOB)` 需改成按目录收集（或保持 glob 但只匹配 `mvp/*/*.c`）。

### F2 · 用户真正要写的代码，混在生成文件里

业务逻辑只有两个入口，都塞在**生成文件**的 USER 块中：
- `model_on_cmd` → `mvp/app_model.c` 的 USER 块
- `view_apply` → `mvp/view_apply.c` 的 USER 块

打开 `app_model.c` 看到的是：生成的枚举、生成的函数体、然后才是用户的钩子。
`ARCHITECTURE.md §3` 早就写了 `projects/<名>/user/`，但**从未实现**
（`projects/SnakeV2/user/` 存在但是空的）。

> **候选**：把用户代码物理搬到 `projects/<名>/user/`，生成物里只留 `#include "user/xxx.h"` 与空实现。
> 这样「我该改哪个文件」变成一个目录级的问题，答案是唯一的。

### F3 · 三套命名前缀并存

| 前缀 | 用在哪 | 例 |
|---|---|---|
| `app_*` | 生成物 | `app_cmd` `app_model` `app_edges` `app_nav_table` |
| `mvp_*` | 运行时 | `mvp_domain` `mvp_presenter` `mvp_nav` `mvp_view` `mvp_bridge` `mvp_edges[]` `mvp_screens[]` |
| `view_*` / `io_*` | 生成物 | `view_bind` `view_apply` `view_display` `io_store` `io_view` `app_io_table` |

同一个概念跨层用不同前缀：`app_edges.c`（工程级生成物）定义的是 `mvp_edges[]`（运行时符号），
`app_nav_table.c` 定义 `mvp_screens[]`。**「数据在工程里、行为在运行时」这个分离是对的**，
但符号前缀让人以为是同一层的东西。

### F4 · 生成物与运行时的依赖方向不体现在目录上

`app_edges.c`（生成物，L3 数据）依赖 `mvp_domain.h`（运行时，L1 类型）；
`app_nav_table.c` 同理。用户看到 `mvp/` 里 include 了 `engine/app/runtime/` 的头，
会误以为生成物依赖运行时是"反过来"。

> **候选**：`mvp/domain/` 放**类型**（由工程生成或从 runtime 拷贝），让生成物只依赖同目录的类型头。

### F5 · `view_apply` 与 `view_display` 名字太近、职责不对称

- `view_display.c` — **生成**，模型字段 → 控件
- `view_apply.c` — **手写**，用户钩子

只差一个词，一个是自动的一个是手写的。用户在 IDE 里改错文件会毫无提示。

> **候选**：`view_apply.c` 改名 `user_view.c`（或直接搬进 `user/`），生成的那个叫 `view_display.c` 保持。

### F6 · legacy IO 表自成一套

`app_io_table.*` / `io_store.*` / `io_view.*` 共 6 个文件由 `scripts/gen_mvp.py` 生成
（`core/io_generator.py` 动态 import 它），带 `/* IO_GEN_BEGIN */` 标记、
注释写着 `io: decl`。命名与其它生成物不一致，且是内核对 legacy 脚本的**唯一反向依赖**。

> **候选**：把 IO 表搬进 `core/` 模板化（ARCHITECTURE 已列为待办），与其它生成物同风格。

### F7 · `app_model_user.h` 名不副实

它由 IO 表生成器产出（`/* IO_GEN_BEGIN ... generated from project.json */`），
装的是**模型字段声明**，名字却叫 "model_user"（暗示是用户写的）。

> **候选**：改名 `app_model_fields.h`，并与 `app_model.h` 放在一起。

### F8 · 两个无消费者的遗留产物

`mvp_meta.json`（旧 GUI 兼容视图）与 `transitions.csv`（旧脚本测试用）——
`core/generator.py` 还在生成，但**当前没有任何消费者**（旧 Tauri 工作台已弃用）。

> **候选**：删除，或明确标注 deprecated。

### F9 · 新人入口不明确

拿到一个工程，`ARCHITECTURE.txt` 说明了分层，但没说「**你要写业务代码就改哪个文件**」。
F2/F5 之所以是问题，就是因为这个答案不唯一。

---

## 3. 与已定架构原则的关系

`ARCHITECTURE.md §2` 的单向依赖规则**已经在代码里成立并被 `core.cli check` 静态强制**：
`domain / model / presenter` 零 LVGL，Presenter 可脱离 LVGL 单测（17 项测试里有一项就是这个）。

因此本次优化**只动"物理组织与命名"，不动依赖方向**——
这让改造的风险可控：改完 `core.cli check` 仍应全绿，Presenter 的无头单测仍应通过。

---

## 4. 需要你拍板的几个问题

| # | 问题 | 我的倾向 |
|---|---|---|
| Q1 | 生成物要不要**物理分层**（子目录）？ | 要。代价是 CMake 收集方式要改，但换来 F1/F4 一起解决 |
| Q2 | 用户代码要不要搬出 `mvp/`，进 `projects/<名>/user/`？ | 要。ARCHITECTURE.md §3 已经这么写了，只是没实现 |
| Q3 | 命名前缀统一成一套？倾向 `mvp_`（与运行时一致）或 `app_`（与领域词汇一致） | 倾向 **`app_`**：`app` = 应用层，工程可见；`mvp` = 框架层，运行时共享。边界更清楚 |
| Q4 | legacy IO 表这轮搬不搬进 `core/`？ | 建议搬。它是内核→legacy 脚本的最后一根反向依赖，也是 F6 的根因 |
| Q5 | `mvp_meta.json` / `transitions.csv` 删还是留？ | 删（无消费者） |

---

## 5. 如果要做，建议的推进顺序

1. **Q2 用户代码目录**（`user/`）——收益最大、风险最低，且能让 F2/F5/F9 一起缓解。
2. **Q1 物理分层 + Q3 命名统一**——一次改完生成器与 CMake；`core.cli check` 兜底。
3. **Q4 IO 表搬迁**——拆掉最后反向依赖。
4. **Q5 删遗留产物**——顺手。

每一步都能单独提交、单独验证。
