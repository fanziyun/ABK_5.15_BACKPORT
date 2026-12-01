# XR 内存套件剩余组件核查

本文记录 `xr_zram` 样本中分组换页之外的功能、已确认的二进制证据，以及 5.15 回移的验收门槛。样本来自 Android 17 / 6.18 的 AArch64 模块反编译；函数地址仅用于定位样本，不是 5.15 的实现依据。功能存在不等于固件默认开启，也不等于在 vermeer 上有收益。

## 组件边界

| 组件 | 样本证据 | 当前状态 |
|---|---|---|
| zram 分组归属、回写、读回 | `zgroup_obj_get_node`、`zgroup_ext_get_node`、分组写/读工作队列 | 已回移，隔离 zram1 真机验证 |
| UMMS v2 统计与显式控制 | `zgroup_get_memcg_stat`、`mctrl`/`xswapd` 文件 | 已回移；XR85 隔离真机验证六字段、停止位和 fault 分离 |
| `xswapd` 后台策略 | `run_xswapd`、`xswapd`、`wakeup_xswapds`、水位/间隔/score 接口 | 默认关闭的保守后台档；XR85 验证独立写回，不是原厂完整策略 |
| SmartCache | `smart_cache_init`、`vh_filemap_add_folio`、`vh_mem_cgroup_charge`、`vh_shrink_node_memcgs`、`vh_should_memcg_bypass` | 未回移 |
| NodeCache | `node_cache_init`、`node_cache_lookup`、`node_cache_shrink`、5 个生命周期 tracepoint | 未回移 |
| XRing 硬件压缩 | `xr_compress.ko` 与 `xr_zram.ko` 的依赖、vermagi/CRC | 不适用于当前 Qualcomm 软件后端，明确排除 |
| 原厂自动初始化 | ROM `system_perf_init`、init 配置、FIEMAP ioctl | 未接通；缺少可审阅的控制器源码或唯一所有者集成入口 |

## xswapd：样本与保守档的差异

样本 `xswapd_init()` 设置以下初始值：`mem_press_watermark=3000`、`mem_high_watermark=3000`、`mem_low_watermark=2500`、`zram_press_watermark=75`、`wake_interval=1000 ms`、`dry_run_wake_interval=20 ms`、`dry_run_reclaim_nr=10`、`memcg_shrink_interval=10`、`shrink_interval=10000`、`shrink_nr=1024`、`fault_interval=200`、`refault_ratio=22000`。`xswapd_watermark_write()` 要求 `high >= press >= low`，并调用 `wakeup_xswapds()`；单位与水位的完整语义不能仅凭反编译推定。

样本还包含独立 kthread、CPU online/memory notifier、`android_vh_tune_scan_type`、`android_vh_get_page_wmark`、按组 score、动态扫描间隔、dry-run、后台 refault 统计和 swapin 调度。当前回移只实现延迟工作、low-watermark 避让、按组预算、一次 demand-fault 抑制及同步分组回写，不提供 score、dry-run 或原厂动态水位。因此不能把 `memory.xswapd.enable=1` 描述为“原厂 xswapd 已完整复刻”，也不能与原厂 daemon 同时运行。

完整回移前必须确认：

- 各水位单位、百分比/绝对值语义，以及总内存和 zram 容量的换算；
- score 的输入、衰减、组选择顺序和 reclaim/swapout 预算；
- 与原生 kswapd、MGLRU 和 ROM lmkd 的唯一所有者关系；
- 长时间运行的内存、CPU、PSI、UFS 写入和 refault 曲线。

## SmartCache：需要先证明的四条钩子

`smart_cache_init()` 依次注册：

- `android_vh_filemap_add_folio`；
- `android_vh_mem_cgroup_charge`；
- `android_vh_shrink_node_memcgs`；
- `android_vh_should_memcg_bypass`。

`file_store()` 接收文件描述符和策略参数，校验文件系统及 cache memcg；`vh_mem_cgroup_charge()` 建立页与组的保护关系，`vh_shrink_node_memcgs()`/`vh_should_memcg_bypass()` 在回收路径改变选择。它不是 zram 压缩参数，也不能通过提高 swappiness 代替。

5.15 回移的前置条件：

1. 四个 tracepoint 在 pinned 树中的参数签名、调用位置和锁状态全部核实；
2. 文件 inode、memcg 和 page 的生命周期与 RCU/引用计数方案；
3. 保护页面的回收、迁出、truncate、memcg offline 路径；
4. 与 MGLRU 的互斥或仲裁。现有 ROM 会重写 `lru_gen/enabled`，不能假定两套保护策略天然叠加；
5. 默认关闭，独立 A/B 证明应用恢复和 refault 改善，而非仅统计命中数。

未满足前不创建 `/sys/kernel/smart_cache` 空节点，也不把“节点存在”计作功能完成。重新核查 `xr_zram.pdg.c` 后确认：`vh_filemap_add_folio()` 直接改写页标志位 `0x20000000` 并保存 mapping 指针，`vh_mem_cgroup_charge()` 直接依赖 6.18 memcg/page 布局与引用计数。这些不是 5.15 可原样复用的 ABI；公开检索也未找到 `smart_cache_init` / `vh_filemap_add_folio` 的可核验源码实现。

## NodeCache：对象生命周期比缓存策略更关键

`node_cache_init()` 创建 `node_cache_entry` kmemcache、独立 zsmalloc pool、per-CPU 缓冲和 `node-cache-shrinker`，并注册：

- `android_vh_remove_mapping`；
- `android_vh_remove_mapping_failed`；
- `android_vh_filemap_get_folio_end`；
- `android_vh_do_new_mount_fc`；
- `android_vh_put_super`。

`vh_remove_mapping()` 等路径保存/恢复 F2FS 节点内容；`node_cache_lookup()` 从 radix tree 取出并删除对象；`node_cache_shrink()` 在锁内摘链、更新计数，锁外释放 zsmalloc 对象和 entry；`vh_put_super()` 处理文件系统卸载。样本还包含 inode 匹配与 `igrab()`，说明不能只缓存原始字节而丢失对象归属。

5.15 回移的前置条件：

1. 当前 F2FS 节点结构、压缩存储格式和 inode 版本逐字段对照，不能混用 6.18 布局；
2. 五个 tracepoint 的签名、mount/superblock 生命周期和错误回滚；
3. 与 F2FS 原生 node inode 缓存、zsmalloc 和 direct reclaim 的锁顺序；
4. shrinker 的计数/扫描语义、per-CPU 缓冲和卸载时排空；
5. 文件系统镜像一致性、掉电恢复、mount/umount 压力测试和独立性能 A/B。

该组件应作为独立批次实现，不能塞进 zram 分组写读批次。重新核查样本后确认：实现依赖 F2FS node inode 1、独立 zsmalloc pool、radix tree、LZ4 解压和五个 6.18 tracepoint；反编译输出还把多个全局变量折叠到同一占位地址，无法据此恢复可靠的所有权与锁顺序。公开检索未找到 `node_cache_lookup` 的 Xiaomi/F2FS 源码实现。没有原厂源码或可审阅的参考实现时，回移会产生文件系统一致性风险，不能仅凭样本提交。

## 原厂启动与性能验收

原厂 `system_perf_init` 的裸块 + FIEMAP 接口不保留文件 inode，不能直接作为安全写映射。自动启动需要 ROM 测试包提供可审阅的唯一初始化入口：先完成可信文件 backing 和 `zgroup_enable=1`，再由同一所有者设置 disksize/mkswap/swapon；失败时按 provisioning 约定回退。不能用第二个 daemon 抢占正在运行的 zram0。

性能验收固定 ROM、LZ4KD/Zstd、zram 容量、backing 设备和写入预算，分别记录：

- 应用冷启动与恢复 p50/p95；
- 前台缺页等待、后台 refault；
- CPU、PSI、zram 物理占用；
- UFS 写入量与写放大；
- 长时间内存压力下的稳定性。

现有 12 轮 4 MiB 隔离预读测试只能证明该负载下预读缩短访问等待，不能替代上述整机验收。
