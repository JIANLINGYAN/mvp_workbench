---
name: aiui-perf
description: Measure and tune aiui-generated LVGL RAM, heap, flash proxy and frame time against budget.json. Use when aiui perf/size reports exceed budget or before porting to a target MCU.
---

# aiui perf：先测量，再优化

> 范围：`perf`/`size` 针对 **legacy HTML → 生成 C** 工程。live 路径的热重载/编译性能
> 用 `middleware/tooling/scripts/bench_live.py`（冷启动、属性重载中位/最大、schema
> 重建；见 `LIVE-API.md` §8.2）；live 沙盒当前不提供正式 `perf`/`size` 门禁。

```bash
aiui perf --project <dir> --json
aiui size --project <dir> --json
python3 middleware/tooling/scripts/bench_live.py    # live 热重载基准
```

- `perf`: `heap_used/heap_max/heap_frag`、帧耗时 p50/p95/max、命令/事件溢出。
- `size`: host ELF section 体积（`.text/.rodata/.data/.bss`）；不是目标板绝对值。
- 预算在 `budget.json`：`perf.heap_used_max`、`pixel/structure` 阈值。

## 常见超预算原因

1. 一个屏幕控件太多/图片太大 → 减控件、缩图、用 RGB565。
2. `AIUI_MAX_*` 过大 → 只改生成工程 config，不要改 SDK 默认。
3. 字体 bpp/字号过大 → 只保留实际字形子集，降 bpp。
4. 屏幕切换未销毁 → 看 leak delta；修 view 生命周期，不要加缓存掩盖。
5. 每帧全量刷新 → 用 bind/observer，不要手写逐控件 set。

## 报告

给出 before/after 数字（heap、p95、text/bss）、改动点、是否达标。
不要用「感觉快了」代替数字。
