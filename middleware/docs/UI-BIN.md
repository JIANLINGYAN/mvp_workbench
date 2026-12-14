# AIUI-UI-BIN v1 — 运行时 UI 二进制格式

> 状态：P0 契约（LVGL **9.5.0**）；A 前端 + B 序列化 + C loader + D live 沙盒已实现。
> 生产者：`middleware/generator/aiui/ui_bin.py`（Python，标准库）。
> 消费者：`middleware/src/ui_data.c`（C runtime loader；沙盒与生成 C 共用）。
> 目标：同一份 `ui.bin` 在桌面 sim 与固件上构建**同一棵 LVGL 控件树**；改 UI
> 只需替换 bin，不需要重编译。所有整数小端（little-endian）。

## 1. 范围

`ui.bin` **只包含 V（界面）**：

- 主题 token、素材引用、屏幕、节点树、布局、样式、绑定、事件、导航；
- subject / command / event 只存**名字**，由运行时 `aiui_schema` 解析成 `aiui_id`；
- 不包含业务规则、scenario、审批信息（这些在 IR / 生成 C / 回执里）。

## 2. 文件头（48 字节）

| offset | size | field | 说明 |
|---|---|---|---|
| 0 | 8 | `magic` | `"AIUIBIN\0"` |
| 8 | 2 | `version` | 格式版本，当前 `1` |
| 10 | 2 | `header_size` | `48` |
| 12 | 1 | `lvgl_major` | `9` |
| 13 | 1 | `lvgl_minor` | `5` |
| 14 | 1 | `lvgl_patch` | `0` |
| 15 | 1 | `flags` | 保留，`0` |
| 16 | 4 | `file_size` | 总字节数 |
| 20 | 4 | `section_count` | 段表条目数 |
| 24 | 4 | `section_table_offset` | `48` |
| 28 | 4 | `string_table_offset` | 字符串段偏移 |
| 32 | 4 | `string_table_size` | 字符串段长度 |
| 36 | 4 | `node_count` | 节点总数 |
| 40 | 4 | `screen_count` | 屏幕总数 |
| 44 | 4 | `checksum` | CRC32(IEEE)，计算时本字段置 0 |

加载器必须校验：magic、header_size、version、LVGL 版本、file_size、checksum；
任一失败返回 `AIUI_UI_ERR_*`，不构建任何控件。

## 3. 段表

紧接文件头，`section_count` 个 16 字节条目：

| offset | size | field |
|---|---|---|
| 0 | 2 | `id` |
| 2 | 2 | `flags`（保留 0） |
| 4 | 4 | `offset` |
| 8 | 4 | `size` |
| 12 | 4 | `reserved`（0） |

段按 `id` 升序排列，互不重叠，落在文件内。加载器拒绝未知 `id`（向前兼容时忽略
`flags & 1` 的可选段）。

| id | 名称 | 必需 | 内容 |
|---|---|---|---|
| `0x0001` | STRINGS | 是 | 去重、字典序排序的 UTF-8 字符串表 |
| `0x0002` | THEME | 是 | 颜色/字体/圆角/间距 token |
| `0x0003` | ASSETS | 否 | 图片/图标引用 |
| `0x0004` | CONTRACT | 是 | subject/command/event 名字表 |
| `0x0005` | SCREENS | 是 | 屏幕表 |
| `0x0006` | NODES | 是 | 节点表（扁平、定长记录） |
| `0x0007` | PROPS | 否 | 控件专有属性 |
| `0x0008` | STYLES | 否 | 样式属性 |
| `0x0009` | BINDS | 否 | subject/组件绑定 |
| `0x000A` | EVENTS | 否 | cmd/event 事件 |
| `0x000B` | NAV | 否 | 命令 → 屏幕 |
| `0x000C` | POINTS | 否 | line 的点坐标 |
| `0x000D` | VALUES | 否 | 枚举映射表（TEXT_MAP） |

## 4. 字符串表

```
u32 count;
u32 offsets[count];   // 相对 data 起始的字节偏移
u8  data[];           // 每个字符串以 \0 结尾；offsets[i] 指向第 i 个
```

- 去重后按字节序排序；同一 IR 必须得到相同索引。
- 空字符串固定为索引 `0`（`offsets[0]=0, data[0]=0`）。
- 最大 65535 个字符串；单个 ≤ 512 字节。

## 5. 主题 THEME

```
u32 color_count;   color  records[color_count];
u32 font_count;    font   records[font_count];
u32 radius_count;  scalar records[radius_count];
u32 space_count;   scalar records[space_count];

color  record: u32 name_str; u32 rgba;        // 0xRRGGBBAA
font   record: u32 name_str; u32 file_str;    // file_str=0 表示内置
               u16 size; u16 weight; u32 builtin_str;
scalar record: u32 name_str; i32 value;
```

## 6. 素材 ASSETS

```
u32 count;
record: u32 id_str; u8 kind; u8 reserved[3]; u32 path_str; u32 origin_str; u32 license_str;
```

`kind`: `0=image`、`1=icon`、`2=font`。图片/字体实际数据由生成的
`ui_assets_gen.c`/`ui_fonts_gen.c` 提供；loader 通过 resolver 按 `id` 取指针。

## 7. 契约 CONTRACT

```
u32 subject_count; u32 subject_str[subject_count];
u32 cmd_count;     u32 cmd_str[cmd_count];
u32 event_count;   u32 event_str[event_count];
```

名字必须存在于运行时 `aiui_schema()`；缺失返回 `AIUI_UI_ERR_SCHEMA`。
loader 用 `aiui_subject_by_name / aiui_cmd_by_name / aiui_event_by_name` 解析。

## 8. 屏幕 SCREENS

```
u32 count;
record: u32 id_str; u32 root_node; u16 flags; u16 reserved;
```

`root_node` 是 NODES 索引；root 必须是 `obj`，绝对布局覆盖整个 display。

## 9. 节点 NODES（定长 72 字节）

| offset | size | field |
|---|---|---|
| 0 | 1 | `type`（见 §10） |
| 1 | 1 | `layout`（0 abs / 1 flex-row / 2 flex-column） |
| 2 | 2 | `flags`（bit0 hidden，bit1 disabled） |
| 4 | 4 | `id_str` |
| 8 | 4 | `parent`（NONE=0xFFFFFFFF） |
| 12 | 4 | `first_child`（NONE） |
| 16 | 4 | `next_sibling`（NONE） |
| 20 | 2 | `x` |
| 22 | 2 | `y` |
| 24 | 2 | `w` |
| 26 | 2 | `h` |
| 28 | 2 | `gap` |
| 30 | 2 | `pad_row` |
| 32 | 2 | `pad_column` |
| 34 | 1 | `align_main`（0 start/1 center/2 end/3 space-between/4 space-around/5 space-evenly） |
| 35 | 1 | `align_cross`（0 start/1 center/2 end/3 stretch） |
| 36 | 2 | `pad_top` |
| 38 | 2 | `pad_bottom` |
| 40 | 2 | `pad_left` |
| 42 | 2 | `pad_right` |
| 44 | 4 | `style_off` |
| 48 | 2 | `style_count` |
| 50 | 2 | `prop_count` |
| 52 | 4 | `prop_off` |
| 56 | 4 | `bind_off` |
| 60 | 2 | `bind_count` |
| 62 | 2 | `event_count` |
| 64 | 4 | `event_off` |
| 68 | 4 | `reserved`（0） |

> 记录大小固定为 **72 字节**（v1）；以文件头 `version` 为准，解析器不得按 C
> 结构体大小推断。`x/y/w/h` 用 `-1` 表示未设置；非 abs 节点忽略坐标。
> 树关系必须无环、parent/child 自洽；加载时校验。

### 节点记录对应的 C 结构（参考，非 ABI）

```c
typedef struct {
    uint8_t  type, layout;
    uint16_t flags;
    uint32_t id_str;
    uint32_t parent, first_child, next_sibling;
    int16_t  x, y, w, h;
    uint16_t gap, pad_row, pad_column;
    uint8_t  align_main, align_cross;
    uint16_t pad_top, pad_bottom, pad_left, pad_right;
    uint32_t style_off;
    uint16_t style_count, prop_count;
    uint32_t prop_off, bind_off;
    uint16_t bind_count, event_count;
    uint32_t event_off, reserved;
} aiui_ui_node_rec;  /* 72 bytes, packed little-endian */
```

## 10. 节点类型

| value | type | 说明 |
|---|---|---|
| 0 | obj | 容器 |
| 1 | label | 文本 |
| 2 | button | 按钮 |
| 3 | image | 图片 |
| 4 | slider | 滑杆 |
| 5 | arc | 圆弧 |
| 6 | bar | 进度条 |
| 7 | switch | 开关 |
| 8 | checkbox | 复选 |
| 9 | dropdown | 下拉 |
| 10 | roller | 滚轮 |
| 11 | led | LED |
| 12 | line | 折线 |

与 `ui_vocab.NODE_CREATE` 一一对应；未知值拒绝。

## 11. 属性 PROPS（定长 16 字节）

```
u16 key; u8 type; u8 reserved; u32 value; u32 aux; u32 trailer;  /* 16 B */
```

| key | 名称 | type | value/aux |
|---|---|---|---|
| 1 | text | 2 (string) | value = str idx |
| 2 | src | 2 (string) | value = asset id str idx |
| 3 | checked | 1 (bool) | value = 0/1 |
| 4 | value | 0 (int) | value = int32 |
| 5 | min | 0 | value = int32 |
| 6 | max | 0 | value = int32 |
| 7 | options | 2 | value = str idx（逗号分隔） |
| 8 | selected | 0 | value = int32 |
| 9 | visible_rows | 0 | value = int32 |
| 10 | color | 1 | value = RGBA |
| 11 | points | 3 (points) | value = POINTS 起始，aux = 点数 |

## 12. 样式 STYLES（定长 16 字节）

```
u16 prop; u16 part; u16 state; u8 type; u8 reserved; u32 value; u32 aux;
```

- `prop`: `LV_STYLE_*` 的数值（由编译器按 9.5.0 manifest 写入；loader 用同一头文件）。
- `type`: `0=int32`、`1=color(RGBA)`、`2=string idx`、`3=opacity(0..255)`。
- `part`/`state`: 9.5.0 的 `lv_part_t`/`lv_state_t` 数值；MVP 只允许 `part=MAIN`、`state=DEFAULT`。

## 13. 绑定 BINDS（定长 20 字节）

```
u32 node; u16 kind; u8 prop; u8 reserved; u32 target_str; u32 fmt_str; u32 values_off;
```

- `kind` 与 `aiui_bind_kind` 数值一致（`aiui/lvgl_view.h`），`target_str` 按 kind 解析为
  subject/cmd/event 名。
- `prop`：bit0 text / bit1 value / bit2 checked / bit3 selected / bit4 hidden / bit5 disabled
  （`aiui_bind_kind` 已隐含，保留给后续更细的控制）。
- `fmt_str` 可为 0；`values_off` 指向 VALUES 记录（TEXT_MAP），否则 0。

## 14. 事件 EVENTS（定长 12 字节）

```
u32 node; u8 on; u8 kind; u16 reserved; u32 target_str;
```

- `on`：0 click / 1 long_press / 2 value_changed / 3 checked。
- `kind`：0 cmd / 1 event。
- `target_str` 解析为 cmd/event。

## 15. 导航 NAV

```
u32 count;
record: u32 cmd_str; u32 screen_str;
```

## 16. 点集 POINTS

```
u32 count;
i16 coords[count * 2];   // x0,y0,x1,y1,...
```

## 17. 枚举表 VALUES

```
u32 count;
u32 str_idx[count];
```

## 18. 加载与重建

```c
aiui_ui_db *db = aiui_ui_load(blob, size, &diag);
aiui_view *view = aiui_ui_view_create(db, display, viewport, &diag);
/* ... 运行 ... */
aiui_ui_db *next = aiui_ui_load(new_blob, new_size, &diag);
aiui_ui_reload(&db, new_blob, new_size, &diag);   // 保留 subject，重建当前屏
```

- 重建顺序：解析新 db → 校验 → 销毁旧屏幕控件 → 用新 db 建当前屏 → 重挂绑定。
- subject 值、当前屏索引、`aiui_schema` 不变；UI 局部的瞬时状态丢失（可接受）。
- 加载失败必须保留旧 db/旧屏，不能进入半初始化状态。
- 所有分配走 `aiui_port_alloc/free`；固件可用静态池。

## 19. 确定性

同一 IR 必须产生逐字节相同的 `ui.bin`：

- 字符串去重 + 字节序排序；
- 节点按屏幕、深度优先、兄弟顺序编号；
- 段按 id 升序；
- 保留字段写 0；
- 不含时间戳/绝对路径/主机信息；
- `sha256(ui.bin)` 进入回执与 `manifest.json`。

## 20. 版本与兼容

- `version` 不匹配：拒绝（不做隐式迁移）。
- `lvgl_*` 与构建时的 LVGL 不一致：拒绝（`AIUI_UI_ERR_LVGL_VERSION`）。
- 新增段/新增节点类型必须升 `version`；旧 loader 至少能明确报错。
- 未来固件可选"生成 C"后端；两种后端必须共享同一份 IR，并用像素/结构 parity 测试。

## 21. 实现状态与 live 边界（当前里程碑）

- **已实现**：A 前端 → 规范 IR；B 确定性序列化（同 IR 两次编译逐字节相同，测试
  `test_ui_bin.py` / `test_ui_markup_fixture.py` 锁 A→B 接缝）；C loader
  （`ui_data.c`：校验头/段/树，建 LVGL 控件树，`aiui_ui_reload` 原地换 db）；D live
  沙盒真实 sim（`aiui live --sim real`）。
- **live 沙盒路径**：`.aiui/live/ui.bin` 是本次会话正在运行的 bin；
  `.aiui/live/build/aiui_live_sim` 是真实 sim 二进制。`aiui extract`/`gen` 把已批准
  标记的确定性 `ui.bin` 写到正式投影 `ui/ui.bin`，其 sha256 = `receipt.ui_bin_sha256`。
  回执还绑定 `build_sha256`（沙盒 sim 二进制）。
- **字体**：沙盒的字体 resolver 只映射到内置 Montserrat（14/28 最近档）；`ui.bin`
  THEME 的 `font` 记录已支持 `file`/`builtin`，外部字体加载由生成 C/固件路径后续接入。
- **素材**：沙盒为 asset-free（不加载 `assets/` 图片/图标）；ASSETS 段与 loader 的
  resolver 契约保留，图片渲染由生成 C 工程/后续 live 素材加载实现。不要用 live 真实帧
  判断图片/外部字体像素。
- **固件 C codegen from markup 未实现**：`aiui gen` 在 live 模式只打包 contract/IR/
  `ui.bin`（`next = firmware codegen pending`）；当前 `build/test/verify/acceptance
  package` 仍走 legacy HTML 生成 C 路径。
- **确定性**：`ui.bin` 不含时间戳/路径/主机信息；A/B 哈希进入 `status`/回执/审计。
