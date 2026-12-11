# LVGL 解耦架构 & AI 页面工具 调研报告

- 范围：本仓库（AIDOGUI MVP Workbench）现状 + LVGL 官方能力 + 工业界/开源参考 + AI 页面生成工具
- 方法：读仓库代码与产物 → 抓官方文档/源码/仓库原文 → 交叉验证后给结论
- 结论有效期：LVGL 9.3 ~ 9.6 / LVGL Pro 1.2.x（2026 初）

---

## 0. 一页结论（TL;DR）

1. **你的方向是对的，但"独立"这个词混了三件事**：编译独立、进程独立、权责独立。
   你现在做的是第 3 件（M/P 不 include LVGL），却用第 1 件的语言在描述它。
   三件事的验收标准完全不同，混在一起就会"迷茫"。

2. **你真正缺的不是框架，是"接缝上没有流量"**。
   `TymphanyPA` 有 76 屏 / 1164 个控件，但 IR 里 `bindings = 0`、`displayBinds = 0`
   （只有菜单滚动是生成器硬编码的）。也就是说：V 侧是一张**静态图**，M 侧是一套**空转的菜单引擎**。
   没有真实的 M↔V 流量，就没有可观察的契约，"独立 LVGL 代码怎么写"自然没有答案。

3. **契约的粒度选错了**。`demo/middleware/src/ui_port.h` 是 widget 级命令式 API
   （`widget_set_text(screen, widget, text)` …）。它把**页面内部结构**写进了契约：
   页面一改（换控件、合并 label、改 id），契约和 M 侧就得跟着改。
   这正是"AI 不能完全负责 LVGL"的根因——AI 的自由区和你的契约区重叠了。

4. **官方答案已经有了：把契约降到"状态 + 事实"，而不是"控件操作"**。
   LVGL 9.x 原生提供 Subject/Observer 数据绑定（`lv_subject_*`、`lv_label_bind_text`、
   `lv_slider_bind_value`、`lv_obj_bind_checked` 双向）。M 侧只写“状态值”，
   V 侧自己决定“哪个控件读哪个状态”。**契约里不再出现 widget id。**

5. **"LVGL 完全独立、靠消息交互"在工业界是成熟做法**：TouchGFX 的 MVP 文档明确写
   “backend 可以在同一 MCU 的另一个 task、另一颗处理器、甚至云端；框架只提供一个每 tick
   调用一次的通信泵，协议自理”。这跟你要的一模一样，可以直接抄它的分层与 tick 模型。

6. **AI 写 LVGL 页面失败的根因不是模型不够强，是闭环缺失**：
   LLM 直接写 LVGL C = 在 1000+ API、枚举、样式、单位、父子关系里闭眼搜索，还没有编译器/渲染器在环。
   有效配方是 **受约束的声明式格式（XML/DSL）+ schema 即真理 + validate/generate/build/screenshot/diff/repair 闭环 + 组件库 + 客观评分**。
   LVGL 官方 Pro 工具链就是照这个思路做的（XML → C、CLI `validate/generate/screenshot/compare/run-all-tests`、
   130+ XML/C 对照样例、`image-to-xml` / `idea-to-xml` 技能、只读文档 MCP）。

7. **选型建议：双轨，不换掉现有资产**。
   - 短期（1–2 周）：把 V 侧契约从 widget 级改成 **subject 级**，加消息总线 + 录制回放 + 页面基准。用现有 `demo/middleware` 扩展，不动 `core/`。
   - 中期：页面源从 EEZ 设计文件迁到 **LVGL-Pro 兼容 XML 子集**（自研编译器，或买 Pro CLI）。EEZ 降级为“设计导入器”。
   - 不要做的事：继续扩建 per-widget 的 `ui_port_t`；不要让 AI 直接产出 LVGL C 作为主路径。

---

## 1. 现状诊断（用仓库证据说话）

### 1.1 三条链的成熟度不一样

| 链 | 代表产物 | 成熟度 | 证据 |
|---|---|---|---|
| 设计 → IR → C（静态页面） | `core/generator.py` + `core/ui_tree_generator.py` | **高**（能跑、能逐像素对齐） | `TymphanyPA` 104 页复刻、`core/vision` 像素 diff、`sim_sdl /SNAP` |
| M/P 逻辑骨架 | `mvp/{domain,model,presenter}` + `user/` 钩子 | **中**（结构对，但业务是空的） | `TymphanyPA` 仅 73 条菜单命令、272 个字段，全靠菜单引擎驱动 |
| V↔M 契约 + 独立测试 | `demo/middleware`（manifest → M/P/V + 场景） | **低—中**（思路对，粒度错、无回放） | `ui_port.h` 是 widget 级命令式；`ui_fake.c` 不是 LVGL |

### 1.2 五个具体问题

**问题 1：页面是死的。**
`projects/TymphanyPA/project.json`：`bindings = 0`、`displayBinds = 0`。
`mvp/view/view_display.c` 里唯一的动态逻辑是生成器写死的菜单滚动/高亮。
=> 除了 `GOTO` 和 `SET`（仿真管道），没有任何东西能让页面上的数字/文本变。
这也解释了为什么"解耦"没有手感：**没有流量，就没有接口**。

**问题 2：契约粒度 = widget。**
`ui_port_t` 有 12 个函数 × 40 个 widget id。每加一页、每换一个控件类型，
M 侧都要动。AI 想“把这行文字换成两个 label 拼”时，契约就破了。
`BOUNDARY.md` 把"canonical widget id 与属性名"列进冻结区，这是**过度冻结**。

**问题 3：只有单向验证。**
现在有 M→V 的断言（`assert_state`）和像素基线，但没有
**V→M 的事实流**的录制/回放；也没有"只跑 LVGL、喂一段录制流"的能力。
所以 V 侧不能独立回归。

**问题 4：AI 的输入格式太重。**
EEZ `.eez-project` 是编辑器私有结构（虽然能跑），IR 是单向派生物，
AI 既不能安全地直接改 C，也不能无损地改设计文件；于是只能走 MCP 逐控件调用，
一轮改一页 → 104 页的成本和不确定性都不可接受。

**问题 5：没有可量化的“页面质量”定义。**
"效果不太行"是结论，不是指标。缺的是：编译通过率、schema 错误数、控件树匹配率、
像素差异率、文本溢出数、修复轮数、token/耗时。没有这些，换工具只是换运气。

---

## 2. 先把"独立"拆成三件事

| 维度 | 含义 | 验收标准 | 你现在的位置 |
|---|---|---|---|
| **A. 编译独立** | V 侧代码不 include 业务头文件；M/P 不 include `lvgl.h` | 两边能各自编译成 .o/.a | ✅ 已有（`core.arch_check`） |
| **B. 运行独立** | V 侧能脱离真实业务单独跑（喂录制流）；M 侧能脱离 LVGL 单独跑（喂假 UI） | 两套 harness 都能出报告 | ⚠️ 一半（`ui_fake` 有，V 侧没有） |
| **C. 权责独立** | 谁拥有页面布局/样式/动画，谁拥有状态/规则/导航，边界可机械检查 | 契约文件 + 静态检查 + 覆盖率 | ⚠️ 概念有（`BOUNDARY.md`），实现粒度错 |

**判断**：你真正想要的是 **B + C**，而 A 只是它们的前提。
所以下一步的重点不是"再分一层目录"，而是**定义可回放的消息流**。

---

## 3. 网络调研

### 3.1 LVGL 官方：Subject/Observer 就是原生解耦层

LVGL 9.x 有一个独立模块 `lv_observer`（Subject-Observer 模式），官方定位就是"把数据和消费者分开"：

- Subject：一个可被观察的值（int / float / string / color / pointer / group）。
- Observer：订阅者，值变化时被回调；订阅时**立即回调一次**取当前值。
- 控件级绑定 API（9.3 就有）：
  - `lv_label_bind_text(label, subject, "%d °C")`
  - `lv_slider_bind_value(slider, subject)` / `lv_arc_bind_value` / `lv_bar_bind_value` / `lv_dropdown_bind_value` / `lv_roller_bind_value`
  - `lv_obj_bind_checked(obj, subject)`（**双向**：点控件会写回 subject）
  - `lv_obj_bind_flag_if_gt/lt/eq...`、`lv_obj_bind_state_if_*`
  - `lv_subject_add_observer_obj(subject, cb, obj, user_data)`（自定义逻辑，随 obj 销毁自动解绑）

官方原话（overview）："This pattern separates the data from the places that consume it…
the sensor sets the value and doesn't need to know who uses it."

**对你的意义**：
- V 侧的"独立"不需要你自己发明 `widget_set_text`，LVGL 已经给了声明式绑定。
- M 侧只负责 `lv_subject_set_int(...)`（或跨进程发一条 `set` 消息），
  **不需要知道页面长什么样**。
- 绑定是 Observer，控件删除时自动解绑 → 页面销毁/重建不会泄漏，这对 AI 频繁重写页面很关键。

来源：
- <https://github.com/lvgl/lvgl/tree/master/docs/src/main-modules/data_binding>（overview / subjects / observers / examples）
- <https://github.com/lvgl/lvgl/blob/master/include/lvgl/core/lv_observer.h>

> 工程事实：仓库里的 `engine/vendor/lvgl` 是 **9.3.0**，已经包含 `src/others/observer` 和上面这些 bind API；
> `LV_USE_OBSERVER = 1` 已开，`LV_USE_FLOAT = 0`（要 float subject 得改）。

### 3.2 LVGL Pro：官方版的"AI 写页面"闭环

LVGL Pro（`lvgl/lvgl_pro`，686★）现在把整套工作流产品化了，而且**公开了最关键的元数据**：

| 能力 | 内容 | 对 AI 的价值 |
|---|---|---|
| XML 作为 UI 源 | 每屏/每组件一个 XML 文件，纯文本、可 diff、可 review | AI 可写、Git 可管 |
| Widget schema | `lvgl_widgets_xml/v<ver>/lv_*.xml`，每个控件的**全部属性/枚举/元素 + help 文本** | "不要发明属性"的真理来源 |
| 130+ 样例 | `examples/lvgl_open/`、`examples/lvgl_pro/`，**XML 与导出的 C 成对提交** | 少样本学习的最佳语料 |
| CLI | `validate / generate / compile / screenshot / compare / run-test(s)` | 让 AI 有"编译器 + 眼睛" |
| XML 测试 | `<test>` + `<click_on>` + `<subject_compare>` + `<screenshot_compare>` | 页面级回归 |
| Subjects/表达式 | `<subjects><int name=.../></subjects>`，属性里写 `{value > 80}`，读 subject 自动重算 | 与 3.1 同构的绑定层 |
| `AGENTS.md` | 每个项目自带"怎么写 XML"的 agent 指南 + skills（`image-to-xml`、`idea-to-xml`、`open-to-xml`…） | 直接把 AI 工作流标准化 |
| MCP | `https://lvgl.mcp.kapa.ai/`（kapa.ai，**只读文档问答**） | 减少 API 幻觉 |
| Figma 插件 | 把 Figma 组件变成 LVGL-aware，导出布局/样式/绑定/导航 | 设计侧输入 |
| Online viewer | `viewer.lvgl.io` 直接打开 GitHub 上的工程 | 评审不需要装环境 |

官方对 AI 的定位原话（`docs/ai.mdx`）："The MCP server gives the AI *knowledge*;
the CLI closes the loop with *validation* and *eyes*."

**成本/限制（重要）**：
- Community/Evaluation 免费，但 **CLI 是 Professional 档功能，Community/Evaluation 不可用**。
- README 标价：Product 授权 **$20,000 / 单产品 / ≤5 seats / 至少 5 年**；Growth 为定制价。
- 生成物是 **plain LVGL C**，无运行时依赖、无版税；XML 方言与 schema 是公开的。

来源：
- <https://lvgl.io/pro>、<https://lvgl.io/docs/pro>
- <https://github.com/lvgl/lvgl_pro>
- <https://github.com/lvgl/lvgl_pro/blob/master/docs/cli.mdx>
- <https://github.com/lvgl/lvgl_pro/blob/master/docs/ai.mdx>
- <https://github.com/lvgl/lvgl_pro/blob/master/templates/common/AGENTS.md>

### 3.3 LVGL 9.3 自带的运行时 XML（可以白嫖，但还早）

LVGL 核心库自带 `LV_USE_XML`（`src/others/xml/`），API 包括
`lv_xml_component_register_from_data/file`、`lv_xml_create`、`lv_xml_register_subject/font/image/const/event_cb`。

但 9.3 官方文档明确写着（原文要点）：
- "The UI Editor and the XML loader are still under development and **not production ready**… open beta / experimental"
- 限制：**Screens 不支持、Events 不支持、Animations 不支持、外部 Subject 绑定不支持**

**结论**：9.3 的运行时 XML 不能当主路径；它是"热预览/热更新"的潜力点，
要等 9.6+（Pro 2.1 才支持表达式里读 subject）。**生成 C** 仍是当前最稳的路。

来源：<https://github.com/lvgl/lvgl/tree/release/v9.3/docs/src/details/auxiliary-modules/xml>

### 3.4 TouchGFX MVP：工业界的标准答案（直接抄）

TouchGFX 官方文档把 UI 架构定义成 MVP，并且把"UI 之外的系统"称为 backend：

> "The backend system can run as a separate task on the same MCU, on a separate processor,
> a cloud module or something else. From the perspective of TouchGFX, this does not really matter,
> as long as it is a component that it is able to communicate with.
> The specific communication protocol used is not managed by TouchGFX.
> It simply supplies a function that is called once each tick of TouchGFX,
> in which the needed communication can be handled."

拆出来就是四条，跟你要的一模一样：
1. **View 是被动的**：只显示、只把用户操作转成事件；不做业务决定。
2. **Presenter 只依赖 View 的抽象接口**（不是具体控件）。
3. **Backend 与 UI 的边界是"每 tick 泵一次消息"**，传输/协议自由。
4. **backend 的物理位置无关**：同核、异核、异机都行。

配套的 `Backend Communication` 文档把执行模型写得更死：

> "All TouchGFX applications have a Model class, which apart from storing UI state
> information is also intended to function as the interface to your surrounding system…
> It is normally not a good design to access other software modules or hardware in the
> individual View classes."

> "The Model class has a `tick()` function which is automatically called every frame and
> can be implemented to look for and react to events from other sub-modules."

> "…set up a mailbox or message queue for the UI task, and send the data to the GUI task
> using this messaging system. You can then `Model::tick` poll the mailbox of the GUI task
> to check if any new data has arrived."

也就是：**GUI task 只做三件事——渲染、把输入变成事件、在每帧的固定位置把邮箱抽干**。
采样频率高于帧率就合并；耗时超过 1ms 就挪到第二个 task，用 RTOS 队列把数据丢给 UI task。
`View` 里出现硬件访问/业务判断，就是架构坏了。

来源：
- MVP：<https://support.touchgfx.com/docs/development/ui-development/software-architecture/model-view-presenter-design-pattern>
- Backend Communication：<https://support.touchgfx.com/docs/development/ui-development/touchgfx-engine-features/backend-communication>

### 3.5 其它参照

| 参考 | 可抄的点 | 备注 |
|---|---|---|
| EEZ Studio（你已在用） | 开源、LVGL 设计器 + Flow 编排、可改造成 MCP | 设计文件是私有 JSON，AI 直改风险高；适合当"设计输入" |
| SquareLine Studio | 拖拽出 C，LVGL 官方合作过；CLI/CI 能力弱 | 我没能在这个网络环境抓到官网，仅按公开资料评估 |
| NXP GUI Guider | 免费、生成 LVGL C、带模拟器 | 绑定 NXP 生态，跨平台一般 |
| Figma → LVGL（Pro 插件） | 设计稿 → LVGL-aware 组件 → XML | 适合"人设计 + AI 补细节" |
| LVGL 自身测试 | `tests/ref_imgs/` 逐像素基线；`lv_snapshot` 软渲染 | 证明"截图比对"是官方认可的回归手段 |

### 3.6 调研小结（7 条可复用结论）

1. **数据绑定要用 Subject/Observer，不要用 per-widget setter 当契约。**
2. **契约 = 状态 + 命令/事件；页面结构属于实现细节。**
3. **UI 框架只提供一个 tick 泵**；传输、序列化、重连都是应用自己的事。
4. **AI 的产出格式必须是"可校验的声明式文本"**（XML/DSL），不是 C。
5. **闭环 = schema 校验 + 编译 + 渲染 + 像素/结构 diff + 自动修复**，缺一不可。
6. **样例对（输入 XML ↔ 输出 C）是最好的 few-shot 语料**；官方已公开 130+ 对。
7. **成本要提前算**：Pro CLI 属付费档；自研 compiler 是可行替代，但要把 schema 当唯一真理。

---

## 4. 推荐架构：UI Contract v2

### 4.1 总体图

```
            ┌──────────────── app / M+P （纯 C，无 LVGL） ───────────────┐
            │  model（权威状态）   rules（命令→状态/导航）  user hooks     │
            └───────▲───────────────────────────────────┬────────────────┘
                    │  facts: cmd / event               │  state: subject 更新
                    │  (V→M)                            │  (M→V, latest-wins)
            ┌───────┴──────────── ui_bus（同进程队列 / 跨进程帧）─────────┐
            │  codec(同一份 IDL 生成)  ringbuffer  seq/crc  record/replay │
            └───────▲───────────────────────────────────┬────────────────┘
                    │                                   │
            ┌───────┴──────────────── V / LVGL（可独立跑）───────────────┐
            │  screens/ 页面树（AI 拥有）                                │
            │  bind/    绑定表：widget 属性 ⇄ subject；widget 事件 → cmd │
            │  瞬时状态：hover/pressed/scroll/anim（V 自己用，不上报）    │
            └───────────────────────────────────────────────────────────┘
```

### 4.2 契约三要素

| 要素 | 方向 | 语义 | 传输保证 | 例子 |
|---|---|---|---|---|
| **Subject（状态）** | M → V | 权威状态的当前值 | **latest-wins 可合并**（丢中间值无害） | `volume=32`、`status="PLAYING"`、`track="A.mp3"` |
| **Command（命令）** | V → M | 用户意图/事实 | **不可丢、有序**（可带 seq/ack） | `PUSH`、`BACK`、`GO_INPUT`、`SET_VOLUME(30)` |
| **Event（事件）** | V → M | 需要业务判断的输入事实 | 不可丢、有序 | `value_changed(30)`、`screen_ready`、`long_press` |

规则：
- **V 可以本地反应（高亮/动画），但不能本地做业务决定。**
- **M 只在状态真的变化时广播**；广播的是"值"，不是"控件操作"。
- 瞬时 UI 状态（hover/pressed/scroll/caret/动画进度）**不进契约**。
- 契约里**不出现 widget id、不出现像素、不出现样式**。

### 4.3 为什么不要 widget 级 port

| | widget 级 port（现状） | subject 级契约（建议） |
|---|---|---|
| 契约项数 | O(页面数 × 控件数) ≈ 1000+ | O(状态字段数) ≈ 10~50 |
| 页面改版 | 改 id/控件 → 改契约 → 改 M | 只改 V |
| AI 自由度 | 低（一改就破契约） | 高（只要绑定对） |
| 可测试性 | 断言"某控件文本" | 断言"某状态值" + 像素 |
| 跨进程 | 需要传输控件语义 | 只传 `id/value` |
| 双向绑定 | 手写回写逻辑 | `lv_*_bind_*` 原生支持 |

### 4.4 线程与执行模型（最容易踩坑的地方）

LVGL **不是线程安全的**：所有 `lv_*` 调用必须发生在同一个上下文。
官方只保证 `lv_timer_handler()` 周期性被调用。

推荐模型（单 UI 线程 + 消息泵）：

```
UI task:                          App task:
  for(;;) {                         for(;;) {
    bus_drain_in();   // 取 M→V       app_step();      // 规则/状态机
    lv_timer_handler();               bus_flush_out(); // 发 V→M
    sleep_ms(2~5);                   sleep_ms(5);
  }                                }
```

- **入站**：`bus_drain_in()` 在 UI 线程里把 subject 更新写成 `lv_subject_set_*`
  （不要在其他线程直接 set）。
- **出站**：控件回调只做 `bus_post_cmd(...)`（入队，O(1)，无锁或短临界区）。
- 跨线程唤醒 UI：`lv_async_call()` 只保证"下次 `lv_timer_handler` 执行"，
  **不是**线程安全的万能钥匙；别在别的线程里 `lv_obj_*`。
- 高频状态（如音量旋钮）：**合并**，每帧最多应用一次；不要每个事件都刷。

官方参考：<https://github.com/lvgl/lvgl/blob/master/docs/src/integration/overview.mdx>

### 4.5 跨进程部署（同一份 codec）

同一套 IDL 生成两端代码，传输层可替换：

| 部署 | 传输 | 用途 |
|---|---|---|
| 同进程 | 直接函数调用 / ringbuffer | 固件内默认 |
| 同机双进程 | 命名管道 / Unix socket / TCP | **PC 上 LVGL 独立跑，固件逻辑独立跑** |
| 跨 MCU | UART + 分帧（len + COBS + CRC16） | HMI 板 + 主控板 |
| 记录 | 文件（JSONL/二进制） | 回归、复现 bug、给 AI 当输入 |

分帧建议：`[magic][ver][seq][type][len][payload][crc16]`；
状态帧可丢（latest-wins），命令帧需 ack/重传；启动时 `hello/caps` 握手，版本不匹配直接拒绝。

### 4.6 目录与生成物边界

```
contract/                 # 唯一真源（IDL，YAML/JSON）
  subjects.yaml           # 状态字段：名/类型/范围/单位/默认值
  commands.yaml           # 命令：id/参数/来源
  events.yaml             # 事件：id/载荷
  gen/                    # 生成物（可覆盖）
    ui_contract.h         # 枚举 + 结构 + 表（C）
    ui_contract.py/.ts    # 测试/工具用镜像
ui/                       # V：AI 拥有
  screens/*.xml
  bind/bind_table.c       # 生成或声明：widget 属性 ⇄ subject
  theme/ assets/
app/                      # M+P：纯 C，无 LVGL
transport/                # codec + ring + pipe/uart/tcp
tests/
  transcripts/*.jsonl     # 录制流
  golden/<page>.png       # 像素基线
  smoke/                  # 每屏 create/show/destroy
```

生成边界（和现在一致，只是更严格）：
`contract/gen/` 与 `ui/screens/**` 可再生成；`app/` 与 `ui/bind/` 是手写/用户区。

### 4.7 代码骨架

**IDL（节选）**

```yaml
# contract/subjects.yaml
- { name: volume,   type: int,   min: 0, max: 32, init: 32 }
- { name: track,    type: string, init: "" }
- { name: playing,  type: bool,  init: false }
# contract/commands.yaml
- { name: PUSH,  args: [] }
- { name: BACK,  args: [] }
- { name: SET_VOLUME, args: [int] }
```

**生成的契约头**

```c
/* contract/gen/ui_contract.h — GENERATED, do not edit */
typedef enum { SUBJ_VOLUME, SUBJ_TRACK, SUBJ_PLAYING, SUBJ__COUNT } subject_id_t;
typedef enum { CMD_PUSH, CMD_BACK, CMD_SET_VOLUME, CMD__COUNT } cmd_id_t;

typedef struct {
    subject_id_t id;
    union { int32_t i; bool b; const char *s; } v;
} ui_state_msg_t;

typedef struct { cmd_id_t id; int32_t arg; } ui_cmd_msg_t;

/* 由 V 侧实现，由 M 侧调用（都在各自线程） */
void ui_set_state(const ui_state_msg_t * msg);   /* M → V（入队） */
bool ui_poll_cmd(ui_cmd_msg_t * out);            /* V → M（出队） */
```

**V 侧绑定表（AI 可改的部分）**

```c
static const ui_bind_t BINDS[] = {
    { .screen = "main", .widget = "arc_vol",  .prop = UI_PROP_VALUE,
      .subject = SUBJ_VOLUME },
    { .screen = "main", .widget = "lbl_track", .prop = UI_PROP_TEXT,
      .subject = SUBJ_TRACK, .fmt = "%s" },
    { .screen = "main", .widget = "btn_ok",   .event = UI_EV_CLICK,
      .cmd = CMD_PUSH },
    { .screen = "main", .widget = "arc_vol",  .event = UI_EV_VALUE_CHANGED,
      .cmd = CMD_SET_VOLUME, .arg_from = UI_ARG_VALUE },
};
```

**UI 线程主循环**

```c
static void ui_task(void)
{
    while (1) {
        ui_state_msg_t s;
        while (ui_bus_try_pop_state(&s)) {          /* 合并后的状态 */
            switch (s.id) {
            case SUBJ_VOLUME:  lv_subject_set_int(&g_subj_volume, s.v.i); break;
            case SUBJ_TRACK:   lv_subject_copy_string(&g_subj_track, s.v.s); break;
            case SUBJ_PLAYING: lv_subject_set_int(&g_subj_playing, s.v.b); break;
            default: break;
            }
        }
        lv_timer_handler();
        lv_sleep_ms(3);
    }
}
```

> 注意：9.3 与 9.6 的 subject API 形状不同。9.3 是**值类型**
> （`lv_subject_t s; lv_subject_init_int(&s, 32);`），9.6 是**指针类型**
> （`lv_subject_t * s = lv_subject_create(LV_SUBJECT_TYPE_INT);`）。
> 上面的 `lv_subject_set_int(&g_subj_volume, …)` 按 9.3 写；升级时统一改声明即可。
> 用 `lv_subject_add_observer_obj()` 绑控件时，控件删除会自动解绑。

### 4.8 与现有 `mvp/` 的映射（迁移表）

| 现状 | 目标 | 动作 |
|---|---|---|
| `mvp/view/view_display.c`（生成，逐控件 set） | 由绑定表 + subject 驱动 | 生成器改为产出 `bind_table.c` |
| `mvp/view/view_bind.c`（widget 事件 → 命令） | 不变，但触发改为 `bus_post_cmd` | 小改 |
| `mvp/model/app_model.c` | 保持，改为"状态变化时 publish subject" | 中改 |
| `mvp/presenter/app_edges.c` | 不变（导航仍由命令驱动） | 不动 |
| `demo/middleware/src/ui_port.h` | 换成 `ui_contract.h`（subject + cmd） | 重写（小） |
| `demo/middleware/src/ui_fake.c` | 保留，作为 M 侧 harness | 顺手升级 |
| 新增 | `ui_lvgl.c`（真 LVGL backend）+ 录制回放 | 新增 |

### 4.9 反模式清单（踩过就别再踩）

1. ❌ 把 `lv_obj_t*` 或 widget id 传进 M 层（现在的 `ui_port` 就是变体）。
2. ❌ 在非 UI 线程里调 `lv_*`。
3. ❌ 用"每秒轮询全量状态 + 逐控件 set"代替绑定（CPU/闪烁/丢帧）。
4. ❌ 状态里塞 UI 概念（`focus_index` 可以，`highlight_color` 不行）。
5. ❌ 双向绑定不设范围/不校验。9.6+ 的 subject 可以直接设 min/max
   （`lv_subject_set_min_value_int` / `..._max_value_int`），**9.3 没有**，必须自己 clamp。
6. ❌ 契约没有版本号（`hello/caps` 握手）。
7. ❌ 让 AI 直接输出 C 作为主路径（见 §6）。

---

## 5. 双向独立测试怎么做

### 5.1 2×2 矩阵（这是"独立双向"的落地定义）

|  | **假 V**（`ui_fake`） | **真 V**（LVGL + SDL） |
|---|---|---|
| **真 M** | ① 逻辑单测（现有 `demo/middleware`） | ④ 端到端 + 像素基线 |
| **录制流** | ② M 输出序列 == golden（golden transcript） | ③ **V 独立回归**：喂录制状态流，逐帧截图比对 |

- ① 快（毫秒级）、② 可定位规则回归、③ 让页面开发完全不等固件、④ 发布前验收。
- 关键：②③ 用**同一个 transcript 格式**，这样一端出问题能立刻二分定位。

### 5.2 Transcript 格式（建议 JSONL，一行一条）

```jsonl
{"t":0,"dir":"m2v","subj":"volume","v":32}
{"t":0,"dir":"v2m","cmd":"PUSH","arg":0}
{"t":120,"dir":"m2v","subj":"track","v":"a.mp3"}
{"t":120,"dir":"v2m","ev":"screen_ready","screen":"main"}
```

工具：
- `record`：仿真里跑一遍，把 `SET/CMD/TAP` 与状态变化都写下来。
- `replay --side=v`：只启动 LVGL，按 `m2v` 注入，按帧 `SNAP`，与 `golden/` 比对。
- `replay --side=m`：只启动 M，按 `v2m` 注入，断言输出序列。

### 5.3 V 侧冒烟矩阵（每次改页面必跑）

1. 每屏 `create → show → hide → destroy` 各一次（查泄漏/野指针）。
2. 每个绑定至少触发一次（覆盖率）。
3. 每个 subject 至少写一次、读一次。
4. 每个命令至少有一个来源（按钮/键/值变化）。
5. 文本溢出检查（用 `lv_text_get_width` 或渲染后 diff）。
6. 资源预算（flash/RAM/栈/堆）不超阈值。

### 5.4 双指标：结构 + 像素

- **结构**：控件树（type/name/父子/几何）与参考的 F1；样式属性逐项比对。
- **像素**：复用你已有的 `core/vision/diff.py`：changed ratio、差异区域、最佳位移、按控件框归因。
- 经验阈值（建议先测基线再定）：像素 changed < 1%、无位移、文本区域 0 溢出。

### 5.5 CI 门禁

```
P0: contract lint + 架构检查 + 编译(-Werror) + ①②
P1: + ③（关键页 10~20 张 golden）+ 冒烟矩阵
P2: + ④ 全量像素 + 资源预算
```

---

## 6. 让 AI 真正负责 LVGL 页面

### 6.1 为什么你试过的工具都不行（7 个根因）

| # | 根因 | 表现 | 对策 |
|---|---|---|---|
| 1 | **输出空间太大** | 直接写 C：1000+ API、枚举名、单位、父子关系 | 换成受约束 DSL/XML |
| 2 | **没有闭环** | 写完不能自己验证，只能等人反馈 | validate + build + screenshot + diff + repair |
| 3 | **没有真理源** | 模型凭记忆编属性（`text_color` vs `text_color_rec`…） | schema 文件注入上下文（`lvgl_widgets_xml`） |
| 4 | **任务粒度太大** | 一次 104 页 → 必然崩 | 一页/一组件，明确验收 |
| 5 | **缺少设计系统** | 每页从零发明间距/颜色/字体 | 常量表 + 组件库 + 禁止魔法数字 |
| 6 | **不可度量** | "效果不行"无法定位 | 页面 bench + 6 个指标 |
| 7 | **契约泄漏** | 改页面就要改 C/契约 | subject 级契约（§4） |

补充一条工程判断：**视觉反馈对布局类任务的收益最大，对逻辑类任务收益小**。
所以"AI 负责页面"应限定在 V 侧（布局/样式/组件），业务逻辑仍走 M/P + 场景测试。

### 6.2 有效配方（可直接写成 agent 工作流）

```
1. 读 schema（只读需要的控件）+ 读项目 globals/components（复用优先）
2. 写/改 一个 screen XML（一次一页，≤ N 个控件）
3. validate → 修到 0 error（机器可读错误）
4. generate + compile（-Werror）
5. screenshot（固定分辨率、固定主题、固定字体）
6. diff vs 参考图 → 得到 changed ratio / 位移 / 归因
7. 若超阈值：只改差异区域，最多 3 轮；3 轮不过就上报
8. 跑页面测试（click/subject_compare/screenshot_compare）
9. 输出变更清单 + 未验证项
```

配套要求：
- **项目内 `AGENTS.md`**：把上面 9 步、命名规范、禁止事项写死（照抄 LVGL Pro 的做法）。
- **skill 化**：`image-to-xml`（截图→页面）、`idea-to-xml`（描述→页面）、`improve-xml`（重构）。
- **组件库先行**：先把按钮/列表行/数值卡/弹窗做成组件，再让 AI 拼页面。
- **上下文预算**：schema 按需取（grep/单文件），不要全量塞。

### 6.3 页面 Bench（把"效果不行"变成数字）

用你现成的 `TymphanyPA` 104 页（或抽 20 页）当基准，每页给：参考图 + 目标描述 + 可用组件。

| 指标 | 定义 | 目标（建议） |
|---|---|---|
| V1 校验通过率 | `validate` 0 error 的首轮比例 | > 80% |
| V2 编译通过率 | 生成 C 编译通过 | 100% |
| V3 控件树 F1 | type/几何/层级 与参考匹配 | > 0.9 |
| V4 像素差异 | changed ratio（阈值内） | < 1% |
| V5 修复轮数 | 到阈值所需轮数 | ≤ 2 |
| V6 成本 | token / 墙钟时间 | 记录并优化 |

> 只有同一套 bench、同一批页面、同一分辨率，工具之间的比较才有意义。

### 6.4 工具对比与选型建议

| 工具 | 输入 | 输出 | AI 闭环 | 成本 | 适配度 |
|---|---|---|---|---|---|
| **LVGL Pro**（Editor+CLI+viewer+Figma） | XML | plain LVGL C / 运行时 XML | ✅ validate+generate+compile+screenshot+compare+tests+MCP | Community 免费但无 CLI；Product $20k/5y | ★★★★☆（闭环最完整，成本/锁定要评估） |
| **EEZ Studio + 你的 MCP**（现状） | `.eez-project` | IR → C | ⚠️ 有 MCP+像素，但 AI 只能逐控件、格式重 | 开源 | ★★★☆☆（保留为设计输入/导入） |
| **SquareLine Studio** | 拖拽工程 | LVGL C | ❌ 弱（无官方 AI 闭环） | 订阅制 | ★★☆☆☆ |
| **NXP GUI Guider** | 拖拽工程 | LVGL C | ❌ | 免费 | ★★☆☆☆（绑定 NXP） |
| **通用 Agent + 自建 MCP + 公开 schema** | 文本/截图 | C 或 XML | ✅ 取决于你搭的校验/截图工具 | 模型 API 成本 | ★★★★☆（可控，但要把 §6.2 全部自建） |
| **Figma 插件路线** | Figma | XML | ⚠️ 设计侧强、逻辑弱 | 随 Pro | ★★★☆☆（人机协作） |

**建议的组合（性价比最高）**：
1. **V 侧格式选 XML**（与 LVGL Pro 方言兼容的子集）——AI 友好、可 diff、有公开 schema 与 130+ 样例。
2. **编译器先用自研**（你已有 `layout-xml.ts` + `core/ui_tree_generator.py` 的底子），
   把 vocabulary 对齐 `lvgl_widgets_xml`；**不要**自己发明属性名。
3. **闭环工具自建**（validate / build / screenshot / diff / repair），这块你其实已经领先——
   `sim_sdl /SNAP` + `core/vision` 就是"眼睛"，缺的是把它接成 agent 的固定流程。
4. **Pro 作为备选**：如果团队要 Figma 协作、在线评审、CI 测试、不想维护编译器，再评估 $20k 是否值得。

---

## 7. 落地路线

> **已落地**：`middleware/`（可复制安装的 SDK）+ `examples/KnobDash/`（示例）。
> 中间件零 LVGL 依赖，示例在 `build/sdk/` 里单独编译中间件、只链接安装产物。
> `./run.sh` 全绿：M 侧 8 项断言、V 侧 10 项断言（真 LVGL），并输出 6 帧 PNG。
> 契约粒度、线程模型、跨进程扩展点都写在 `middleware/README.md`。

### P0（1 周）：让接缝上有流量
- [ ] 写 `contract/{subjects,commands,events}.yaml` + 生成 `ui_contract.h`
- [ ] 把 `demo/middleware` 的 `ui_port_t` 换成 subject + cmd 契约（保留 `ui_fake`）
- [ ] 新增 `ui_lvgl.c`（真 backend，最小 3 屏）
- [ ] 加 `record/replay` 脚本 + JSONL 格式
- **验收**：KnobDash 的 3 页在 `ui_fake` 与 `ui_lvgl` 下跑同一份场景，断言一致；V 侧能离线回放出一帧基线。

### P1（2–3 周）：让 AI 能改页面
- [ ] XML 子集（screen/widget/style/const/subject/bind/event）
- [ ] `validate` + `generate` + `screenshot` + `diff` 四件套封装成 MCP 工具
- [ ] 组件库（≥10 个）+ 设计 token
- [ ] 页面 bench：抽 20 页，跑 6 个指标基线
- **验收**：20 页 bench 上 V1>80%、V2=100%、V5≤2；人工只做验收不做改码。

### P2（4–6 周）：双端独立 CI + 全量回归
- [ ] 跨进程传输（pipe/TCP）+ 版本握手 + 重连
- [ ] TymphanyPA 全量迁移（或双跑对比）
- [ ] CI：①②③ 必跑，④ 按 release profile
- **验收**：改一页只动 `ui/`；M 侧零改动；CI 出报告可定位到 screen/widget/field/cmd。

---

## 8. 风险与待决问题

| 风险 | 说明 | 缓解 |
|---|---|---|
| **Pro 许可成本** | CLI 属付费档；Product $20k/5y | 自研 compiler + 公开 schema；Pro 只做可选增强 |
| **XML 方言漂移** | Pro 版本升级可能改语法（如 v2.1 表达式） | 锁定 `lvgl_version`/`project.xml`；vendor schema |
| **9.3 XML 不成熟** | 无 screen/event/animation/subject 绑定 | 短期仍生成 C；升级 9.6 再评估运行时 XML |
| **Subject 被滥用** | UI 双向绑定直接写业务状态 | 只有"输入类"字段允许双向；其余单向 + 校验 |
| **float 未开** | `LV_USE_FLOAT=0` | 定点/整数化，或开启并评估 flash |
| **线程违规** | 其他 task 直接调 LVGL | 代码审查 + 只在 UI task 调 `lv_*`；用 ring 投递 |
| **消息洪水** | 高频 value_changed | latest-wins 合并 + 每帧上限 |
| **内存** | 1164 控件 + observer/绑定表 | 懒加载屏幕（已有）；测绑定表 RAM/ROM |
| **生成器复杂度** | 自研 XML→C 又是一套 EEZ | 只做 V 侧子集；契约/M/P 不碰 |

**待你拍板的三件事**：
1. V 侧格式：继续 EEZ 设计文件，还是迁到 XML（自研/Pro）？
2. 部署形态：单进程（固件内）优先，还是先做 PC 双进程（更快验证解耦）？
3. 预算：是否接受 Pro 的许可成本，换"少维护一套编译器 + Figma/CI/评审"？

---

## 9. 参考资料

**LVGL 官方**
- 数据绑定（Subject/Observer）：<https://github.com/lvgl/lvgl/tree/master/docs/src/main-modules/data_binding>
- `lv_observer.h` API：<https://github.com/lvgl/lvgl/blob/master/include/lvgl/core/lv_observer.h>
- 集成/线程模型：<https://github.com/lvgl/lvgl/blob/master/docs/src/integration/overview.mdx>
- 9.3 运行时 XML（实验性）：<https://github.com/lvgl/lvgl/tree/release/v9.3/docs/src/details/auxiliary-modules/xml>
- LVGL 自身像素基线：<https://github.com/lvgl/lvgl/tree/master/tests/ref_imgs>

**LVGL Pro**
- 产品页：<https://lvgl.io/pro>
- 文档：<https://lvgl.io/docs/pro>
- 仓库（schema/样例/模板/AGENTS.md）：<https://github.com/lvgl/lvgl_pro>
- CLI：<https://github.com/lvgl/lvgl_pro/blob/master/docs/cli.mdx>
- AI 集成：<https://github.com/lvgl/lvgl_pro/blob/master/docs/ai.mdx>
- Agent 指南：<https://github.com/lvgl/lvgl_pro/blob/master/templates/common/AGENTS.md>
- 控件 schema：<https://github.com/lvgl/lvgl_pro/tree/master/lvgl_widgets_xml>
- 在线查看：<https://viewer.lvgl.io>
- 文档 MCP：<https://lvgl.mcp.kapa.ai/>

**工业界参考**
- TouchGFX MVP（backend 可跨 task/处理器/云端）：<https://support.touchgfx.com/docs/development/ui-development/software-architecture/model-view-presenter-design-pattern>

**本仓库**
- 架构规范：`ARCHITECTURE.md`
- 中间件 demo：`demo/middleware/{README.md,BOUNDARY.md,src/ui_port.h}`
- 视觉验证：`core/vision/`、`engine/host/main_sdl.c`（`/SNAP`）
