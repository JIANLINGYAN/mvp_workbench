# aidogui_mvp（C 引擎）

工程无关的 C 运行时 + SDL2 宿主 + CMake 构建。由 `scripts/build.ps1|sh` 构建，
工程相关的 C 从 `projects/<名>/{ui,mvp,user}` 挂进来。当前工程由
`ui_import/.active_project` 指定（新仓库为空，生成第一个工程后写入）。

- `sim_sdl.exe`：交互式键鼠 / 管道驱动（`AIDOGUI_SIM_PIPE=1`）
- `sim_script.exe`：CSV 自动遍历切页并断言卸载策略

## 目录

```
engine/
  CMakeLists.txt          # 按层 GLOB projects/<名>/mvp/{domain,model,presenter,view}/*.c
  lv_conf.h               # 色深与内置字号由 scripts/sync_project_conf.py 按 IR 同步
  app/runtime/            # app_types.*, app_presenter.*, app_nav.*, app_view.*,
                          # app_bridge.c, app_view_api.h, view_bind.h, view_apply.h
  host/                   # main_sdl.c（管道协议 + 性能统计）、main_script.c、host_common.h
  port/sdl/port_sdl.c     # SDL2 显示/输入移植层
  tests/transitions.csv   # sim_script 的默认边表兜底
  vendor/lvgl/            # LVGL 9.3.0 源码（随包，含算术补丁）
  ui_import/.active_project
  build/                  # sim_sdl.exe / sim_script.exe / SDL2.dll
```

严格单向依赖：`port → view → nav → presenter → model → domain`。
只有 `view/`、nav 与 port 可 include LVGL；`python -m core.cli check <名>` 静态强制。

## 构建与运行

在包根目录（不是本目录）：

```powershell
python -m core.cli generate <name>
python -m core.cli check    <name>
python -m core.cli build    <name>
```

也可以用 `START-EEZ-MVP.bat` 打开 Studio，在界面里 **Export MVP C**。
构建脚本会自动调用 `detect_env.ps1` 注入随包工具链、`sync_project_conf.py`
同步 `lv_conf.h`、`apply_lvgl_patches.py` 打 LVGL 算术补丁；产物在
`engine/build/`，`SDL2.dll` 与 exe 同目录。

管道协议（`AIDOGUI_SIM_PIPE=1`）：
`CMD <命令名>` / `SET <字段> <值>` / `STATE?` / `TAP` / `QUIT`。

```powershell
cd engine\build
.\sim_script.exe tests\transitions.csv
.\sim_sdl.exe
```

## 生成物与用户代码

`core/generator.py` 从 `projects/<名>/project.json` 渲染 `core/templates/*.tpl`，
布局映射的唯一真源是 `core/layout.py`。业务逻辑只改 `projects/<名>/user/`
下的钩子文件（生成器永不覆盖）。`app/runtime/` 不绑定任何工程，
源文件统一使用 `app_` 前缀。
