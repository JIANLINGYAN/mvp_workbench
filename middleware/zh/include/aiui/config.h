#ifndef AIUI_CONFIG_H
#define AIUI_CONFIG_H

/*
 * 编译期配置。
 *
 * 这里决定了整个中间件的"形状"：最多多少状态字段、字符串多长、
 * 命令队列多深。因为全部是静态数组，所以 RAM 占用在编译期就是确定的，
 * 总线里一次 malloc 都没有。
 *
 * 两种覆盖方式：
 *   1) 构建系统直接定义，例如 -DAIUI_MAX_SUBJECTS=32
 *   2) 指向项目自己的配置头：-DAIUI_CONFIG_FILE='"my_aiui_config.h"'
 *
 * 为什么用 #ifndef 包起来：允许项目先定义再包含，避免宏重定义。
 */

#ifdef AIUI_CONFIG_FILE
#include AIUI_CONFIG_FILE
#endif

/* --- 尺寸 ------------------------------------------------------------- */

/* 最多支持多少个 subject（状态字段）。每个约占 32 字节静态 RAM。 */
#ifndef AIUI_MAX_SUBJECTS
#define AIUI_MAX_SUBJECTS 64
#endif

/* 最多多少个屏幕。LVGL 适配层用它开数组。 */
#ifndef AIUI_MAX_SCREENS
#define AIUI_MAX_SCREENS 8
#endif

/* 最多注册多少个具名控件（跨所有屏幕合计）。 */
#ifndef AIUI_MAX_WIDGETS
#define AIUI_MAX_WIDGETS 96
#endif

/* 每个字符串 subject 保留多少字节，含结尾的 '\0'。
 * 超长会被截断（aiui_str_copy 保证一定以 NUL 结尾）。 */
#ifndef AIUI_STR_LEN
#define AIUI_STR_LEN 24
#endif

/* 命令 / 事件环形队列的深度。
 * 队列满时 post 返回 false 并计数（aiui_stat_cmd_overflow），
 * 不会覆盖旧数据——命令丢了就是丢了一次用户操作，必须能观测到。 */
#ifndef AIUI_CMD_RING
#define AIUI_CMD_RING 32
#endif

#ifndef AIUI_EV_RING
#define AIUI_EV_RING 32
#endif

/* --- 特性开关 --------------------------------------------------------- */

/* 1 = 编译 stdio 辅助（从文件读剧本、往 stdout 打报告）。
 * 裸机/无文件系统目标设为 0，核心本身不依赖它。 */
#ifndef AIUI_WITH_STDIO
#define AIUI_WITH_STDIO 1
#endif

/* 1 = 调用方会链接一个端口实现（src/port_host.c 或自己的）。
 * 设为 0 时通常配合 AIUI_PORT_INLINE 使用宏替换。 */
#ifndef AIUI_WITH_PORT
#define AIUI_WITH_PORT 1
#endif

/* --- 编译器适配 ------------------------------------------------------- */

/* 三个宏分别解决：
 *   AIUI_INLINE  头文件里的内联小函数（强制内联，避免调用开销）
 *   AIUI_PACKED  需要紧凑布局时用（当前协议实现没有依赖它）
 *   AIUI_WEAK    端口实现用弱符号，项目可以定义同名强符号覆盖，不改 SDK
 *
 * MSVC 不支持 __attribute__，退化成普通写法；功能不受影响，只是失去
 * "强制内联"和"弱符号覆盖"两个便利。 */
#if defined(__GNUC__) || defined(__clang__)
#define AIUI_INLINE static inline __attribute__((always_inline))
#define AIUI_PACKED __attribute__((packed))
#define AIUI_WEAK   __attribute__((weak))
#elif defined(_MSC_VER)
#define AIUI_INLINE static __inline
#define AIUI_PACKED
#define AIUI_WEAK
#else
#define AIUI_INLINE static inline
#define AIUI_PACKED
#define AIUI_WEAK
#endif

/* 头文件里的声明默认按 C 编译；C++ 工程包含时自动加 extern "C"，
 * 避免名字改编（name mangling）导致链接失败。 */
#ifdef __cplusplus
#define AIUI_EXTERN_C_BEGIN extern "C" {
#define AIUI_EXTERN_C_END   }
#else
#define AIUI_EXTERN_C_BEGIN
#define AIUI_EXTERN_C_END
#endif

#endif /* AIUI_CONFIG_H */
