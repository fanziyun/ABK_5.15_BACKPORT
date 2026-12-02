# HyperOS XR 分组回写（实验）

`SAIL_515_XR_ZRAM` 默认 `1`，为 ARM64 4 KiB 构建内建 XR 分组功能、SmartCache ABI 及 XR 所需的标准 zram 回写。设为 `0` 退出 XR 档；此时可用 `SAIL_515_DEFCONFIG_ROM=1` 单独编入普通 `backing_dev` 回写。两档都不需要 `xr_compress.ko`；原来的 LZ4KD / Zstd 压缩和重压缩算法不变。UMMS 决定何时操作哪一组，压缩算法决定一页如何编码。这不是整个原厂 XR 套件：不包含 NodeCache 和 XRing 硬件；`xswapd` 只有下述保守后台档，不声称复刻原厂全部水位与筛选策略。

## ROM 接入

保留 `perfinit.conf`、HyperOS 属性和 Java 层 UMMS 调用。需在 ROM 的首次 zram 初始化中替换 `system_perf_init` 的 backing provisioning 分支。原厂 `0x40a05c01` / `0xc0a05c02` 不注册：原实现传裸 `userdata` 路径及 FIEMAP 区间，未持有 inode，不能保证后续写入仍归原文件所有。**只换内核不能使未经适配的 `system_perf_init` 启用 XR。** 不用 KernelSU 在 swap 启用后抢占或重配原厂 zram。

ROM 集成入口为 [tools/xr_zram_provision.sh](../tools/xr_zram_provision.sh)。在已有 ExtM 开关、backing 路径和容量参数下，从 provisioning 域同步执行，传 `zram0`、配置文件路径和 backing 大小（MiB）。原厂 `/data/extm` 实机为 root:system 2770，**不能 chmod，也不作为新文件工作目录**。脚本只把配置路径当策略输入，要求 ROM 预先创建 `/data/vendor/sailboat_xr_extm`，所有者和权限为 root:root 0700，且 `/data/vendor` 本身可信；它不会自行创建或修复该目录。SELinux 策略须把该目录及其子文件标为既有 `extm_data_file`，脚本拒绝没有此标签的新文件。脚本预分配新的 0600 文件，绑定专用 loop，取消文件路径后才把 loop 交给 zram。内核只承认这类受控文件：拒绝裸块、loop 分区、临时内存文件系统、只读 loop、有 offset/sizelimit 的 loop 和不一致的容量。开启期间 pin 住 loop 映射；detach 只能标记 autoclear，不能立即重新绑定。读写经文件系统及其设备层，不按用户态提供的物理区间写盘。

系统包盘点确认 `system_perf_init` 已识别 `zgroup_enable` 并写 `xswapd.umrenable`，但 backing 仍走裸块 + FIEMAP。ROM 源码应使用 [XR controller](../tools/xr_zram_controller.sh) 替换该分支；controller 复用 provisioning helper，并在失败时按 reset 结果发布 `fallback` 或返回状态 2。精确系统 ABI 和补丁位置见 [系统 ABI 提取记录](xr_system_abi.md) 与 [`system_perf_init` 补丁说明](xr_system_perf_init_patch.md)。

伴侣同时持久化 `persist.sys.umms=true`，因为 `system_perf_init` 实际读取该总开关；仅有 `persist.sys.umms.v2=true` 不足以进入原厂路径。节点存在时再设置 `persist.sys.stability.MultiCacheEnable=true` 和 `persist.sys.stability.SmartCacheEnable=true`，让现有 `SmartCacheService` 使用内核 ABI，不新增用户态服务。

适配后的控制器应在 `disksize` 之前完成 `backing_dev` → `zgroup_enable=1`；附着后失败会先 reset，仅在确认 `backing_dev=none`、`zgroup_enable=0` 后 detach 并删除工作文件，再允许同一所有者走 RAM-only 分支。reset 未完成时返回状态 2 并保留 loop 绑定，明确禁止回退。helper 在同一私有目录写 `owner`，内容为当前 `boot_id` 加 `xr` 或 `fallback`；只有未附着或 reset 已确认排空才发布 `fallback`，伴侣据此决定继续让行还是接管。成功后原厂仍负责设定 `disksize`、`mkswap`、`swapon`，然后写 `memory.xswapd.umrenable=1`。必须确保第一次框架探测发生在 backing 就绪之后；框架可能缓存 `0`，不能靠重写属性纠正。ROM 必须给实际调用域授权这几个 sysfs/cgroup 文件及专用 loop 操作；本仓库未修改设备的 init 脚本、`system_perf_init` 或 SELinux。XR 编译档把 zram 交给 ROM，伴侣只识别节点并让行。

`UnifiedMemoryUtils.getCurrentMemcgStat()` 读取根组或 UID 组的 `memory.mctrl.stat`。新接口输出原厂实际消费的六个 `key: decimal` 字段：`nr_anon`、`nr_file`、`comp_pages`、`wb_pages` 为 4 KiB 页数，`comp_fault`、`file_refault` 为累计次数。前两项取 active/inactive LRU；zram 侧统计包含同值页，只有成功提交回写/读回才增减 RAM 与 backing 页数，重压缩不改变总数；按需读增加 `comp_fault`，后台预读不增加。统计按 CSS 序列存于 RCU 旁表，读取不等待 zram I/O 锁，也不把旧 CSS 的数据分给复用 id。

根节点的 `memory.xswapd.stop_swap` 接受 `0`–`3`：`1` 取消匿名/文件回收，`2` 取消回写，`3` 同时取消，`0` 清除。写入替换整个位图，对应工作循环原子消费 one-shot 位，不等待 I/O mutex；不匹配的位保留。取消只阻止新增工作并贯穿外层组/设备循环，已提交 BIO 仍沿完成路径排空，下一次显式请求可继续。

这两项 UMMS 接口已通过主机夹具、锚点/回滚审计和三档 ARM64 编译，并已在 XR85 独立 zram1 上验证六字段格式、停止位 1/2、后台独立写回、预读/按需 fault 分离及二次压缩拒绝。

### 可选 xswapd 后台档

根节点新增 `memory.xswapd.enable`、`memory.xswapd.interval` 和 `memory.xswapd.budget`，默认 `0 / 5000 ms / 128 页`。`enable=1` 需要已初始化的 XR 设备，但**不要求 `umrenable=1`**；`interval` 接受 100–60000 ms，`budget` 接受 1–512 个 4 KiB 页。后台使用延迟工作，不创建额外 kthread；写入 `enable=0` 会等待当前轮结束。

每轮先消费取消位；任一分区空闲页低于 low watermark 时整轮跳过，把压力留给原生 kswapd。随后遍历 memcg 树，跳过根组和正在销毁的组：某组可回收匿名页（zram 逻辑页减去同值页）达到预算、且自上次检查没有新增 demand fault 时，先对该组做不超过预算的定向回收，再同步回写该组最多预算 个压缩页。出现新 fault 的那一轮只更新基线并跳过，下一轮无新 fault 才恢复。写入仍受全局 `xswapd.quota` 和 `stop_swap` 约束；`budget` 是页数上限，不代表原厂后台日配额或压缩字节预算。

这是独立、默认关闭的保守策略，不是原厂 `xswapd` 的完整复刻：没有原厂 score、动态水位、分级扫描和后台 swapin 策略，也没有与原厂 daemon 同时运行的仲裁；接入 ROM 时只能选一个后台所有者。XR85 真机已确认 `umrenable=0` 时后台仍能按组写回，并在停止后恢复控制值；低 watermark 避让、长时间 CPU/PSI/UFS 曲线及与原厂 daemon 的互斥尚未验证。

SmartCache 处理文件页缓存，NodeCache 处理 F2FS 节点缓存，两者都不参与这条 zram I/O 路径。SmartCache 已按系统 ABI 实现并默认关闭；NodeCache 仍无当前 ROM 调用证据，保留为研究候选。样本函数、5.15 钩子差异和验收门槛见 [XR 内存套件剩余组件核查](survey_xr_memory_suite.md)。

### SmartCache 兼容层

`SAIL_515_XR_ZRAM=1` 安装 `/sys/kernel/smart_cache/{enable,file,ratio,refault_distance,debug_log_enable}`。`enable` 默认 `0`；`file` 接受 `<fd>-<level>`，level 为 1–3，支持逗号、空白和混合分隔。策略表持有文件引用，保证 inode 和挂载在条目存续期间有效；卸载受保护文件所在卷前应先禁用 SmartCache。回收只读 RCU/xarray 策略表并检查当前 mapping 的 inode，不维护页级旁表，也不扩展公共 KMI。

回收钩子在 `trylock_page()` 和 lock-owner 标记之后、references/unmap/pageout 之前执行，命中保护页时走 `keep_locked`，确保页面锁和 lock-owner 状态被正确清理。启用 XR 时，`memory.mctrl.level=3` 的组始终避让；level 2 仅在空闲页低于 high watermark 合计时避让；level 1 不跳过整个组。MGLRU 仍由 ROM 掌控，本实现不修改 `lru_gen/enabled`。

`ratio` 和 `refault_distance` 当前只提供系统服务需要的兼容读写，不参与回收计算；这不是原厂比例或 refault 距离策略的完整复刻。SmartCache 尚未真机验证，必须单独证明文件缓存保护、truncate、memcg offline、并发回收和 MGLRU 共存，不能仅凭节点存在判定功能完成。

## 当前 ABI 和实现边界

- `zgroup_enable` 在 `disksize` 之前接受十进制 `0` 或非零；没有通过校验的后备存储时不会报 `1`，已初始化时拒绝变更。允许普通 zram 同时存在，但同一设备进入 XR 模式后拒绝本地全局 `writeback`，用原厂分组接口发请求。XR 只支持整页 I/O。
- XR 设备优先：同步 `recompress`、异步 `recompress_async` 和底层 `zram_recompress()` 三处在 `sailboat_xr_enabled` 为真时返回 `-EOPNOTSUPP`，避免 ABK 二次压缩改变 UMMS 管理的压缩优先级、对象大小和缺页行为。普通设备保留原重压缩路径；已经排队的异步任务也受底层保护。伴侣检测到 XR 所有权后应停止发起重压缩和写回，不能只依赖节点存在。
- `memory.xswapd.reclaim` 收三项 `mode MiB batchMiB`；复用 5.15 回收函数，模式 0/1 允许用 swap，2/3 不用 swap。单次目标上限 1024 MiB；0 批量用 4 MiB。这里移植了定向回收与 swap 选择，不等同原厂所有水位与匿名页筛选策略。
- `memory.xswapd.swapout` 收 `百分比 同步标志`；标志 `0` 复用现有批量写盘池，`1` 只留一个 BIO 在途。`memory.xswapd.swapin` 收百分比，把目标组盘上压缩对象搬回 zsmalloc。百分比针对当前槽列表，覆盖指定组和直接子组；两种 I/O 均最多取 512 个候选/次。`quota` 按字节限制单次写出请求，按实际提交的 4 KiB 计；不是原厂后台日配额重置逻辑。`umrenable` 控制整条分组通路，起始关闭。
- 系统 `MiuiMemcgSwapService` 已调用 `memory.mctrl.level/max/score/comp_ratio/wb_ratio/name`；这些字段按 CSS 序列存入 RCU 旁表，`name` 为包名字符串，其余为十进制 `u64`，不扩展公共 KMI。level 同时供 SmartCache 的组级回收避让使用。
- 归属采自实际 swap 写页的 memcg，不取提交线程的组。按写入时的 CSS 序列维护组索引；`move_charge_at_immigrate` 持有 PTE 锁时，以活跃 swap 引用定位并固定对应的 zram，在提交 swap charge 之前准备目标组；准备失败则该页保留原 charge 和 XR 归属，不建立半迁移状态。离线组的普通 fault 仍可读回，槽释放后清除记录。重压缩保持已有记录。XR 有额外的槽元数据和 backing 引用计数，普通设备不为其分配内存。
- 锁顺序：XR 策略 mutex → zram IDR mutex → init_lock → slot lock → 分组 index spinlock。快照不持有 index 锁再取槽锁；更新时复核归属和槽代际。写完成才释放内存对象；预读失败保留 backing，和 demand read 共用 backing 块引用，最后一个读取结束前不复用块。reset 排空 I/O 后释放映射。

## 上机验收

vermeer 已从 `boot_a` 启动 XR85（`5.15.226-Sailboat-202611302142-xr85`，CNB `cnb-54e-1k8n6v9c0`）。[双组验收脚本](../tests/xr_zram_device_test.sh)用 [ARM64 测试进程](../tests/xr_zram_device_worker.c)在独立 `zram1` 上测试，两组各分配并逐字节核对 4 MiB 数据。4 KiB 配额只写出一页；组 A 批量回写累计 513 页，组 B 请求预读未改变计数，随后 A 预读读回全部 513 页并释放其 backing 占用。组 B 同步回写 512 页，按需缺页读回 512 页；两组数据均通过校验。测试退出后恢复全局 XR 控制值，移除测试 swap、loop 和 cgroup，原有 `zram0` 保持活动。

`--umms` 模式在同一 XR85 上通过：六字段格式正确；停止位 1/2/3 独立消费；`umrenable=0` 时后台写回 256 页；预读不增加 `comp_fault`，按需验证两轮分别增加 1025 / 1011 次；同步/异步重压缩写入均被拒绝。SELinux 全程 Enforcing，测试后 `daemon=0`、`stop_swap=0`、`umrenable=0`，全局 quota 恢复为 7516192768，内核日志未出现 BUG/WARNING/panic。

首次试跑用默认 `vendor_data_file` 标签，loop worker 被 SELinux 拒绝写入并返回 `EIO`。仅对临时测试文件使用现有 `extm_data_file` 标签后通过，SELinux 全程为 Enforcing；没有修改原厂目录权限或放宽策略。这验证的是手动配置的测试路径，不是 `system_perf_init` 自动接入。

### 预读与按需换入对照

同一 XR85 内核、LZ4KD/Zstd 与 loop 配置。脚本的 `--bench` 模式在 12 个配对中交替让 A、B 预读，每组各回写 512 页；每个配对重置测试 zram 和 backing，使用 `CLOCK_MONOTONIC_RAW` 计时。每次前台访问扫描并校验相同大小的 4 MiB 匿名区。预读组在访问阶段没有后备读请求；按需组至少读回 500 页，阈值允许少量测试进程控制页不属于该匿名区。

| XR85 测量项 | 中位数 | 范围 |
|---|---:|---:|
| 已预读后的访问 | 10.61 ms | 8.81–16.91 ms |
| 按需换入并访问 | 128.36 ms | 90.08–228.51 ms |
| 预读操作本身（含计时辅助进程开销） | 82.56 ms | 53.74–113.82 ms |
| 配对内预读和访问相加 | 95.76 ms | 63.62–127.69 ms |

前台访问 12/12 个配对缩短；计入预读的耗时后 11/12 个配对缩短。此前 XR83 同负载的中位数分别为 13.77 / 193.55 / 78.23 / 90.68 ms；两轮都支持该匿名负载下预读缩短前台缺页等待，但跨轮差异不能直接归因于某一个改动。这组结果不是普通回写内核对照，也不是应用冷启动或整机收益。未清空系统页缓存，未度量物理 UFS I/O、CPU 或前台竞争。

### 普通回写与 XR 分组回写 A/B

新增 [A/B trial](../tests/xr_zram_ab_trial.sh)、[2 MiB worker](../tests/xr_zram_ab_worker.c)、[主机 runner](../tests/xr_zram_ab_bench.sh) 和 [报告脚本](../tests/xr_zram_ab_report.py)。对照使用同一 XR85 内核、相同 15934226432 字节 `disksize`、16 MiB loop backing 和 `lz4kd`；两组各映射 2 MiB 匿名区，测量前清页缓存，回写后再清一次。普通模式执行 `idle=all` + `writeback=idle`，XR 模式执行分组同步 `swapout=100 1`。每轮检查 zram0 使用量变化、zram1 `mem_limit` 和残留页；`swapoff` 或设备移除失败时保留 backing，不强行 detach。

| XR85 A/B 测量项 | 普通回写 | XR 分组回写 |
|---|---:|---:|
| 回写中位数 | 360.584 ms | **244.251 ms** |
| 按需访问中位数 | **80.832 ms** | 88.128 ms |
| 总耗时中位数 | 437.645 ms | **340.902 ms** |

12/12 对页数匹配（普通 1025 页，XR 1024 页，差 1 个控制页）。XR 回写和总耗时均 12/12 配对更快；按需访问普通模式 7/12 更快、XR 5/12 更快。中位数配对差为回写 -127.653 ms、总耗时 -118.302 ms、按需访问 +4.872 ms。该结果只覆盖隔离 zram1 的冷缓存同步回写负载，不代表应用冷启动或整机收益。

### 尚待覆盖

XR85 已覆盖双组 reclaim、同步/批量 swapout、swapin、quota、内容校验、六字段格式、停止位 1/2/3、后台独立写回、预读/按需 fault 分离及二次压缩拒绝。尚需覆盖父/子/孙和 A/B 统计范围、同值页、分组页数随回写/读回变动、reset 与 offline、在途 I/O 安全完成且下一请求可用、低 watermark 跳过、fault 后跳过一轮、停止后不重排队，以及同一组不会连续超预算写入。provisioning 主机测试已覆盖私有目录缺失/权限错误、SELinux 标签错误、附着后拒绝、owner 状态和 reset 未完成；真机仍需验证 init 的目录/标签及实际 ROM 调用域。ROM 冷启动应验证首次探测和 SELinux，不能只看节点存在。隔离普通/XR A/B 已覆盖冷缓存同步回写；整机性能对照仍需固定 ROM、LZ4KD/Zstd、zram 大小、后备设备和写入预算，记录应用恢复 p50/p95、CPU、PSI 和 UFS 写入量。SmartCache、扩展 mctrl 字段和 move_charge 重归属尚未真机验证。
