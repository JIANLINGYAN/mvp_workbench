#ifndef AIUI_BUS_H
#define AIUI_BUS_H

#include "aiui/types.h"

/*
 * 总线：M（纯 C 业务）和 V（LVGL 页面 / 假 UI）之间唯一的接缝。
 *
 * 两个方向，两种保证：
 *
 *   M -> V（subject）
 *      "最新值优先"（latest-wins）。同一个字段连续变化多次，V 只需要最后
 *      那个值，中间的可以丢。好处是高频数据（旋钮、传感器）不会把队列撑爆，
 *      而且天然防止"值回环"。
 *
 *   V -> M（command / event）
 *      "有序、不丢"。命令是用户意图，事件是输入事实，丢一条就是丢一次操作。
 *      队列满时 post 返回 false 并计数，调用方必须能看见（而不是静默覆盖）。
 *
 * 线程模型：
 *   实现里每次操作都包在 aiui_port_lock/unlock 里。单线程时端口层是空函数，
 *   零开销；多 task 时换成互斥锁/关中断即可，API 不变。
 *
 * 存储：
 *   全部静态数组，编译期确定 RAM，运行期不 malloc。
 */

void aiui_bus_init(void);

/* 发布状态。值没变时会被丢弃（统计里记一次 coalesced），
 * 所以"每帧无条件发布"也是安全的——这正是防回环的关键。 */
void aiui_pub_i(aiui_id id, int32_t v);
void aiui_pub_b(aiui_id id, bool v);
void aiui_pub_s(aiui_id id, const char *v);

/* V 侧：取出一个"脏"字段（自上次取出后变化过的），返回的是它最新的值。
 * 一次只取一个，配合 while 循环把这一帧的更新全部消费掉。
 * 返回 false 表示没有更多更新。 */
bool aiui_take_state(aiui_state *out);
/* 任意侧：读取最新值但不消费（测试断言、调试用）。 */
bool aiui_latest(aiui_id id, aiui_state *out);

/* 命令：V 侧 post，M 侧 pop。FIFO，满了返回 false。 */
bool aiui_post_cmd(aiui_id id, int32_t arg);
bool aiui_pop_cmd(aiui_cmd *out);
/* 事件：同上。 */
bool aiui_post_event(aiui_id id, int32_t arg);
bool aiui_pop_event(aiui_event *out);

/* 统计量：
 *   writes     一共调用过多少次发布
 *   coalesced  其中因为"值没变"被丢弃的次数（>0 说明防回环在生效）
 *   overflow   命令队列溢出的次数（应该恒为 0，否则说明 M 侧处理太慢） */
unsigned aiui_stat_writes(void);
unsigned aiui_stat_coalesced(void);
unsigned aiui_stat_cmd_overflow(void);

#endif /* AIUI_BUS_H */
