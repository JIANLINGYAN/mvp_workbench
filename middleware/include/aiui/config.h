#ifndef AIUI_CONFIG_H
#define AIUI_CONFIG_H

/*
 * 编译期配置。
 *
 * v2 原则：RAM 只和"当前屏幕实际用到的绑定"成正比，不和模型字段数、
 * 屏幕数量成正比。所以这里不再有 MAX_SCREENS / MAX_WIDGETS 这类
 * "按最大项目预留"的数组。
 *
 * 覆盖方式（任选其一）：
 *   构建系统：-DAIUI_PENDING_DEPTH=8
 *   项目头文件：-DAIUI_CONFIG_FILE='"my_aiui_config.h"'
 */

#ifdef AIUI_CONFIG_FILE
#include AIUI_CONFIG_FILE
#endif

/* --- 硬上限（只用于校验，不直接开数组） ------------------------------- */

/* 生成器会拒绝超过这个数量的 subject。
 * 注意：它不再决定 RAM——状态不再按 subject 数开数组。 */
#ifndef AIUI_MAX_SUBJECTS
#define AIUI_MAX_SUBJECTS 256
#endif

/* --- 运行期实际占用（每一项都很小） ----------------------------------- */

/* 待消费状态环：保存"V 还没取走"的变更。
 * 每个 subject 在环里最多占一条（同 id 原地更新），所以这个深度只需
 * >= 单帧最大变化字段数。满了丢最旧的（状态是 latest-wins，安全）。
 * 每条 = sizeof(aiui_state) = 12 B。 */
#ifndef AIUI_PENDING_DEPTH
#define AIUI_PENDING_DEPTH 16
#endif

/* 同一时刻被控件绑定的 subject 上限（不是字段总数）。
 * 每个实际用到的 subject 才分配一个 lv_subject_t（约 56 B）。 */
#ifndef AIUI_MAX_BOUND_SUBJECTS
#define AIUI_MAX_BOUND_SUBJECTS 24
#endif

/* 当前屏幕最多注册多少个具名控件。
 * 切屏时清空，所以只和"一屏的控件数"有关。 */
#ifndef AIUI_MAX_WIDGETS_PER_SCREEN
#define AIUI_MAX_WIDGETS_PER_SCREEN 48
#endif

/* 页面自定义格式化绑定的数量上限（每个约 20 B）。
 * 这类绑定和控件一样是"当前屏"的，给 8 个足够。 */
#ifndef AIUI_MAX_FMT_BINDINGS
#define AIUI_MAX_FMT_BINDINGS 8
#endif

/* 需要"V 侧拥有可写缓冲"的字符串 subject 数量上限。
 * 其余字符串走 flash/静态指针（零拷贝、零 RAM）。
 * 每个占 2 * AIUI_STR_LEN = 48 B。 */
#ifndef AIUI_MAX_RAM_STRINGS
#define AIUI_MAX_RAM_STRINGS 6
#endif

/* 跨进程传输时，字符串字段的最大长度（协议固定长度）。 */
#ifndef AIUI_STR_LEN
#define AIUI_STR_LEN 24
#endif

/* 命令 / 事件环形队列深度。满了 post 返回 false 并计数。 */
#ifndef AIUI_CMD_RING
#define AIUI_CMD_RING 32
#endif

#ifndef AIUI_EV_RING
#define AIUI_EV_RING 32
#endif

/* --- 特性开关 --------------------------------------------------------- */

/* 1 = keep the latest value of every subject in the bus (host/PC only).
 * On a device this is usually redundant: the model or the LVGL subjects own
 * the current value, and the cache costs AIUI_MAX_SUBJECTS * sizeof(aiui_state).
 * The simulator enables it so STATE? / the PC panel can read anything. */
#ifndef AIUI_STATE_CACHE
#define AIUI_STATE_CACHE 0
#endif

/* 1 = 编译 stdio 辅助（读剧本文件、往 stdout 打报告）。 */
#ifndef AIUI_WITH_STDIO
#define AIUI_WITH_STDIO 1
#endif

/* 1 = 调用方会链接一个端口实现。 */
#ifndef AIUI_WITH_PORT
#define AIUI_WITH_PORT 1
#endif

/* --- 编译器适配 ------------------------------------------------------- */

#if defined(__GNUC__) || defined(__clang__)
#define AIUI_INLINE static inline __attribute__((always_inline))
#define AIUI_PACKED __attribute__((packed))
#ifndef AIUI_WEAK
#define AIUI_WEAK   __attribute__((weak))
#endif
#elif defined(_MSC_VER)
#define AIUI_INLINE static __inline
#define AIUI_PACKED
#ifndef AIUI_WEAK
#define AIUI_WEAK
#endif
#else
#define AIUI_INLINE static inline
#define AIUI_PACKED
#ifndef AIUI_WEAK
#define AIUI_WEAK
#endif
#endif

#ifdef __cplusplus
#define AIUI_EXTERN_C_BEGIN extern "C" {
#define AIUI_EXTERN_C_END   }
#else
#define AIUI_EXTERN_C_BEGIN
#define AIUI_EXTERN_C_END
#endif

#endif /* AIUI_CONFIG_H */
