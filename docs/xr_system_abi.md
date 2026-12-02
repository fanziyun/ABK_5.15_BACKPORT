# XR 系统 ABI 提取记录

本文记录当前 vermeer HyperOS 系统包中已经存在的 XR/UMMS/SmartCache 调用契约。样本来自本机 `system_perf_init`、`miui-services.jar`、init 配置和运行日志；反编译只用于确认调用格式，不替代 5.15 实现语义。

## `system_perf_init`

- 二进制：`/system_ext/xbin/system_perf_init`
- init：`/system_ext/etc/init/init.miui.ext.rc`，`on load-bpf-programs` 启动，oneshot、root。
- 已引用节点：
  - `/sys/block/zram0/backing_dev`
  - `/sys/block/zram0/zgroup_enable`
  - `/sys/block/zram0/disksize`
  - `/dev/memcg/memory.xswapd.enable`
  - `/dev/memcg/memory.xswapd.umrenable`
- 已引用属性：
  - `persist.sys.xring_extm.enable`
  - `persist.sys.umms`
  - `persist.sys.umms.v2`
  - `persist.miui.extm.enable`
  - `persist.miui.extm.bdsize`
- 已确认 XR ioctl：
  - `0x40a05c01`
  - `0xc0a05c02`
- 仍使用 `FS_IOC_FIEMAP` 和裸块路径；该路径不保留文件 inode，不能直接作为安全 backing 协议。

## `MiuiMemcgSwapService`

位于 `miui-services.jar`，使用 `/dev/memcg/mimd/uid_<uid>/` 下的节点：

| 节点 | 写入格式 | 用途 |
|---|---|---|
| `memory.mctrl.score` | 十进制整数 | memcg 回收评分 |
| `memory.mctrl.comp_ratio` | 十进制整数 | 压缩比策略 |
| `memory.mctrl.wb_ratio` | 十进制整数 | 回写比策略 |
| `memory.mctrl.name` | 包名字符串 | memcg 对应应用名 |
| `memory.xswapd.reclaim` | `mode MiB batchMiB` | 定向回收 |
| `memory.xswapd.swapin` | 百分比 | 预读/换入 |
| `memory.xswapd.swapout` | 百分比 | 回写 |

`MiuiMemcgSwapService` 通过 `memory.mctrl.score` 的存在判断 memcg 是否可用于 UMMS 路径。

## `SmartCacheService`

位于 `miui-services.jar`，复用系统服务，不新增用户态 daemon。

| 节点 | 写入格式 | 说明 |
|---|---|---|
| `/sys/kernel/smart_cache/enable` | `0` / `1` | 总开关 |
| `/sys/kernel/smart_cache/file` | `<fd>-<level>` | 文件 fd 与保护级别，级别 1–3 |
| `/sys/kernel/smart_cache/ratio` | 十进制整数 | 回收比例 |
| `/sys/kernel/smart_cache/refault_distance` | 十进制整数 | refault 距离 |
| `/sys/kernel/smart_cache/debug_log_enable` | `0` / `1` | 调试日志 |
| `/dev/memcg/protect_memcg_<level>/memory.mctrl.level` | 十进制级别 | 组保护级别 |
| `/dev/memcg/protect_memcg_<level>/memory.mctrl.max` | 十进制内存大小 | 组保护上限 |

`SmartCacheService` 启动条件读取 `persist.sys.stability.MultiCacheEnable`；配置文件优先 `/data/miui/cloud/smart_cache.xml`，其次 `/product/etc/smart_cache.xml`。

## init 预置权限

`/system/etc/init/hw/init.rc` 已为以下节点设置属主和权限：

- `zgroup_enable`
- `xswapd.enable/quota/stop_swap`
- `smart_cache/file/ratio/enable/refault_distance/debug_log_enable`
- `memory.mctrl.level/max`

因此内核只需提供语义正确的节点，不需要另建 init 规则。

## NodeCache 与 XRing

- 当前 ROM 未发现 NodeCache 调用；`node_cache` 命中来自 ext4 `user.inode_cache` 等无关实现。
- XRing 硬件后端不适用于当前 Qualcomm 软件压缩路径，继续排除。
