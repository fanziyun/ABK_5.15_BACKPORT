# CHANGELOG.md — 批次档案：已落地原文与索引/待办

本文件是唯一的批次档案：每个已落地 Batch 的完整原文（政策变更说明、落地明细表、调试/试错记录、验证结果、审计基线）按 Batch 倒序排列；原 `plan.md` 的批次索引行、候选、延后项、排除记录与禁区清单已于 2026-10-22 逐字并入文末的 [附录](#appendix-plan)，`plan.md` 已清空停用。最前面另有一节 [交付日志总览：九项优化](#overview-nine)：把清单式的九项功能（内存分配 hook、线程调度 hook、空实现修复、低内存立刻碎片回收、EEVDF、async_depth、zram writeback、bio batching、重压缩）按顺序重排，逐项给出批次/组/证据并与下面的 Batch 小节互链；第 10 项往下续写：记本轮 `8a73e95` → HEAD 的四个提交（Batch 25 companion v0.9.0 → Batch 26 core v0.30.0 → companion v0.9.2 → v0.9.3），也就是「前九项在这台设备上能不能用、数据可不可信」。

**分工**：`README.md`（中文）/ `README_en.md`（英文）是面向用户的总览——做什么、怎么注入、刷入后有什么；**本文件是技术细节的权威出处**：某个移植组为什么这么落、锚点形态怎么选、KMI 槽位怎么处理、真机实测数据是多少、当时排除了什么及其证据。想知道「细节」就先查本文件顶部的总览表，再进对应 Batch 小节；移植政策与红线在 `docs/porting_policy.md`，锚点机制与验证顺序在 `AGENTS.md`。105 个移植组（core 80 / perf 24 / display 1）的逐批清单分布在各小节里，运行时权威计数以 `tests/sublevel_matrix.py` 的 `GROUP_COUNTS` 为准（单测断言它与注册表一致）。

<a id="overview-nine"></a>

## 交付日志总览：九项优化（按清单顺序）

本节按功能清单的 1→9 顺序把这些批次重排成一份可读的交付日志：每一项只回答三件事——**做什么**、
**落在哪个批次/组**、**手上有什么证据**（真机 adb / CI 构建 / 四道审计 / 单测）。逐批次的完整原文
（政策变更说明、落地明细表、调试/试错记录、审计基线）仍是下面各 Batch 小节，本节只做顺序重排与交叉索引。

| # | 项 | 批次 | 版本 | 一句话 |
|---|---|---|---|---|
| 1 | 优化内存分配 | Batch 13 | v0.18.0 | `android_vh_customize_alloc_gfp` 逐字移植 + ABK 消费者（第 4 条） |
| 2 | 优化线程调度 | Batch 13（调研） | — | 四条基线逐字自带 → **不建组**；调度面见第 5 条 |
| 3 | 空实现修复 | Batch 16 | v0.21.0 | `offload_all` **接上**，`se->slice` / nohz 死面**删掉**（其中 `se->slice` 槽 4 在 **Batch 28** 因重建后的 EEVDF 有了真实读取点而**重新认领**，见第 5 项） |
| 4 | 低内存立刻触发碎片回收 | Batch 13 | v0.18.0 | `abk_gfp_fastfail`：order ≥ 9 的尝试加 `NORETRY\|NOWARN` |
| 5 | 添加 EEVDF | Batch 15 → **Batch 28** | v0.20.0 → **v0.31.1** | Batch 15 选择器 14 步 + `sched_entity` 槽 1–4 认领；**Batch 28 按 `docs/survey_eevdf_gap.md` 的差异审计重建**：O(1) 累加器 + `RUN_TO_PARITY` + EEVDF 唤醒抢占 + `PREEMPT_SHORT` + EEVDF yield |
| 6 | 添加 async_depth | Batch 15 | v0.20.0 | 真正的 `q->async_depth` 策略（9 文件）+ `request_queue` 槽 1 |
| 7 | back port zram writeback | Batch 14/17/18/23/**32** | v0.19.0 → **v0.34.0** | 正确性 → compressed writeback → sepolicy → 编译门 → **写回槽释放的账目与元数据** |
| 8 | 优化 I/O 瓶颈（bio batching） | Batch 17 | v0.22.0 | 上游 v6.19 系列，用 5.15 自己的 `UNDER_WB`/`IDLE` 改写 |
| 9 | 添加重压缩 | Batch 4/6/10-1/12/24 | v0.5.0 → v0.29.0 | 落地 → 补 config → 修空转 → 锁算法 → 每趟上限 |

### 1. 优化内存分配（`android_vh_customize_alloc_gfp`）

Batch 13（v0.18.0）落地两组，都在 core：

| 组 | 内容 |
|---|---|
| `customize_alloc_gfp_vh` | android15-6.6 的 `4466afd69452`（Bug 337192903，OPPO）**3-hunk upstream-shape 逐字移植**：`include/trace/hooks/mm.h` 声明 + `mm/page_alloc.c` 在慢路径入口把即将交给 `__alloc_pages_slowpath()` 的 gfp 按**指针**交给回调改写 + `drivers/android/vendor_hooks.c` 导出。**不加 ABK 标记**，因此未来基线自带该 commit 时自动 `already_present` 且逐字节不动 |
| `gfp_pressure_fastfail` | 本模块的策略载荷，见第 4 条 |

可行性前提是**实测**出来的，不是推理：ACK 早已把 6.1 的 cpuset 快路径系列收进 android13-5.15，
所以慢路径入口块与 6.6 逐字相同（变量名就是 `alloc_gfp`），三处锚点在 .167/.178/.194/lts 上各**唯一**。
KMI 侧只**新增**一个 tracepoint 与一个 vendor hook 声明，不动任何导出结构的布局。
详见 [Batch 13](#batch-13)。

### 2. 优化线程调度（`android_rvh_wake_up_new_task`）

**这一项的结论是「基线自带，不重复移植」**。`android_rvh_wake_up_new_task`（受限钩子，
`wake_up_new_task()` 首条语句；`include/trace/hooks/sched.h` 声明 + `kernel/sched/core.c` 调用）
在四条基线（.167/.178/.194/lts）上**逐字自带**，形状与 6.x 相同 —— 调研全文
`research/hooks_gfp_vs_wake_up_new_task.md`（Batch 13 的起因之一）。所以：

- 重写它只会与基线自带文本冲突，收益为零 → 记为排除项，不再重议；
- 本模块**不**在该钩子上挂 payload（FAS `fast_start` / 初始放置属他方领地）。将来若要做，
  直接 `register_trace_android_rvh_wake_up_new_task`，与 Batch 10-5/10-6 挂
  `android_vh_scheduler_tick`（**只读**报告 DVFS 归属，不写频率）同族；
- 本模块真正交付的「线程调度」面是**第 5 条**（EEVDF 选择器族）与同批的
  `avg_idle_preemption_mode`（退役 `wake_avg_idle` 唤醒侧预测，SIS_PROP 预算改由 `avg_idle` 直接给）、
  `nohz_field_refinement`（`tick_sched` 状态字段命名化 + 访问器）。

### 3. 修复 `offload_all`、`se->slice` 等地方的空实现

Batch 16（v0.21.0）。方法不是读代码，而是拿**完整 GKI 树**（30,481 个 `.c`）当消费者语料做静态反查，
再把可达性对齐到 **CI 复刻构建真实产出的 `.config`**。查出四处真空实现，分成「删掉」与「接上」两类：

| 空实现 | 事实 | 处置 |
|---|---|---|
| `se->slice`（KMI 级） | `include/linux/sched.h:582` 的槽 4 在全树只出现两次：声明，以及 `kernel/sched/fair.c:746` 的 `se->slice = slice;`；`abk_eevdf_slice()` 写它之后返回的是**局部变量**，0 个读取点 | 槽 4 退回 `ANDROID_KABI_RESERVE(4)`，删掉那次写入，并修正 fair.c 里「四个字段它都读」的错误注释（另三个 `deadline`/`vlag`/`min_vruntime` 逐个查过，都有真实读点，保留）。**后续（Batch 28）**：重建后的 EEVDF 让 `se->slice` 有了真实读取点，槽 4 **重新认领**为 `ANDROID_KABI_USE(4, u64 slice)` |
| `offload_all` 恒为 false | `kernel/rcu/tree_nocb.h` 的两处赋值分别落在 `CONFIG_RCU_NOCB_CPU_DEFAULT_ALL` 与 `CONFIG_NO_HZ_FULL` 门内，而**两个宏都没开** → Batch 8 的 rcu_nocb 嫁接编译得进去、永远不执行。根因很具体：该组往 `kernel/rcu/Kconfig` 加了 `config RCU_NOCB_CPU_DEFAULT_ALL`（`default n`），**没有任何 tier 启用它** | **接上**：加进 `_MODULE_CONFIGS`，让嫁接真正生效 |
| nohz 四个谓词 + 两个 `EXPORT_SYMBOL_GPL` | `nohz_cpu_state_test()`/`nohz_cpu_inidle()`/`nohz_cpu_idle_active()`/`nohz_cpu_tick_stopped()` 在完整树里**文件外调用者为 0**，而 `nohz_cpu_state_test()` 的唯一调用者就是另外三个 | 判为**死 KMI 面**：删四个谓词与两个导出；`nohz_cpu_idle_calls()` 降为 file-local `static`（它确实还被两个 debugfs reader 用）。真正在干活的部分保留：`enum nohz_cpu_state` + `abk_tick_nohz_state_flags()` + tick-sched.c 的五个读取点 |
| Batch 14 在出厂配置下等于调用一个空函数 | Batch 14 的 34 行新增代码全落在 `#ifdef CONFIG_ZRAM_WRITEBACK` 内，而实测 `.config` 是 `# CONFIG_ZRAM_WRITEBACK is not set`（原始 gki_defconfig 只有 `CONFIG_ZRAM=m`） | **保持 ROM tier opt-in，不改默认行为**：设备实测该 ROM 不启用 writeback（`vendor.zram.disable=1`、mmd 从不完成），默认打开只会在别的 ROM 上白送一个吃闪存寿命的能力 |

顺带删掉三处死代码：`scripts/abk_common.py` 的 `replace_once_any()`、companion 的 `abk_checkpoint()`
与 `abk_zram_dir()`。详见 [Batch 16](#batch-16)。

### 4. 内存耗尽时立刻触发碎片回收（`abk_gfp_fastfail`）

Batch 13（v0.18.0）的第二组，是 ABK 自己的策略载荷（`mm/page_alloc.c` 文件尾，
`#ifdef CONFIG_ANDROID_VENDOR_HOOKS` 内）：

- **触发**：`__alloc_pages()` 快路径失败、进入慢路径**之前**，`si_mem_available()` < high 水位和的
  `abk_gfp_fastfail_pct`%（默认 **50**；水位和每秒采样一次，沿用 Batch 9-1 的门形状），
  且 order ≥ `abk_gfp_fastfail_order`（默认 **9** = 4K-page arm64 的 THP 级）；
- **动作**：给这次尝试加 `__GFP_NORETRY|__GFP_NOWARN`。5.15 的 NORETRY 语义（实测 `.167` 的
  `__alloc_pages_slowpath` @5408）= 各允许**一轮**直接回收 + 压缩、**不进** compact/reclaim 重试循环
  → 请求快速失败，回落到调用方既有 fallback（THP→4K 页、宽容调用方拿 `-ENOMEM`），
  消除碎片化近满内存下的**毫秒级分配停顿**；
- **默认档不是 no-op**（评审质疑已实测排除）：`.167` 的 `GFP_TRANSHUGE_LIGHT` 只带 `__GFP_NOWARN`、
  不带 `__GFP_NORETRY`（`include/linux/gfp.h` @365），默认 defrag=madvise 下 madvised fault 走
  `LIGHT|__GFP_DIRECT_RECLAIM`、khugepaged defrag 走 `GFP_TRANSHUGE`（`vma_thp_gfp_mask` @688、
  `khugepaged.c` @837）—— 全是可重试类，正被本门捕获；外加 hugetlb 运行期扩池与驱动 order-9；
- **旋钮**（全 0644，落在 `/sys/module/page_alloc/parameters/`）：`page_alloc.abk_gfp_fastfail`
  （总开关，`=0` 关闭）、`abk_gfp_fastfail_pct`（`0` = 移除压力门，恒快速失败）、
  `abk_gfp_fastfail_order`；
- **故意不在覆盖范围**：启动期 CMA/hugetlb 池建立（发生在 `late_initcall` 之前，那类分配该重试）。

### 5. 添加 EEVDF 调度器

Batch 15（v0.20.0），perf 两个组，注册顺序**是载荷相关的**：

| 组 | 内容 |
|---|---|
| `sched_eevdf_pick_logic` | 扫描式 EEVDF 选择器，14 步落在 `kernel/sched/fair.c` |
| `sched_eevdf_core_fields` | **KABI 槽认领**：`ANDROID_KABI_USE(1..4)` → `deadline` / `min_vruntime` / `vlag` / `slice` |

`sched_eevdf_pick_logic` 必须排在 `sched_eevdf_core_fields` **之前** —— 后者是**反漂移闸门**：
只有 fair.c 真的落地（探本模块 marker + 三个调用点）才认领槽位，否则槽位保持 `RESERVE`。
`sizeof(struct sched_entity)` 在 `CONFIG_WERROR=y` 下**实测未变（512 B）**。

Batch 15 同时收编了 ABK_ABI_PATCH_SUITE 的 EEVDF 面（从此两个模块**互斥**：双占同一 KMI 槽是硬冲突），
并在收编过程中修掉套件自身四个「编译通过但行为错」的缺陷。
**与第 3 条呼应**：Batch 16 复查后发现 `slice`（槽 4）只写不读，于是把槽 4 退回 `RESERVE` ——
KMI 面不为「看起来完整」付费。详见 [Batch 15](#batch-15)。

### 6. 添加 async_depth

Batch 15（v0.20.0）perf 组 `blk_mq_async_depth`：真正的 `q->async_depth` 队列深度策略，**9 个文件**，
KMI 侧认领 `request_queue` 槽 1（这与第 5 条的 `sched_entity` 槽一起，正是「本模块必须代替
ABK_ABI_PATCH_SUITE 注入」的原因）。

收编时修掉的两个套件缺陷都落在 I/O 路径上：

- **bfq/kyber 的 `async_depth` 量纲错**：`q->async_depth` 是**请求数**，而套件把它写进
  `kqd->async_depth` / `bfqd->word_depths[][]` —— 那是**每 word 的 bit 上限**，
  两处限流实际上是**死代码**；
- 一处**无条件采样** `rq->idle_stamp`：在从未跑过 `newidle_balance()` 的 CPU 上读到的是
  「开机以来的纳秒」。

### 7. back port zram writeback

四个批次叠出来的，每一层都有证据：

| 批次 | 落地 |
|---|---|
| Batch 14（v0.19.0） | **正确性**（该分支 2022 年冻结了这块代码，`linux-5.15.y` 到 SUBLEVEL 220 也没有这些修复）：`zram_wb_teardown`（上游 `74363ec674cb`，让「在 `disksize` 之前就挂过 backing device」的设备也能正常拆除，带 `zram_meta_free()` 的空表护栏）+ `zram_writeback_bounds`（`894913e2d35c`：`writeback_store()` 的扫描上界与 `page_index=` 范围检查改在 `init_lock` **内**取，racing reset 换小 `disksize` 后不能走过新表；并带 `cond_resched()` `424d0e5828ad`）+ `zram_wb_limit_align`（`rounddown(val, PAGE_SIZE / 4096)`，16 KiB 页构建不会 underflow 把闪存磨损上限悄悄关掉） |
| Batch 17（v0.22.0） | **compressed writeback**：写侧进组、读侧 dispatcher、`compressed_writeback` 属性（采用改名后的**最终 ABI 名**），`v7.0` 的尾字节清零修复**内建**；两条 `Cc: stable`（`bf62f69574b1` 的 `wb_ctl` UAF、`3e8d8eb8d7f5` 的「已保留未提交」blk_idx 泄漏）从第一行新代码起就不存在 |
| Batch 18（v0.23.0） | companion 的 `sepolicy.rule`：Enforcing 下 loop worker 读写后备文件需要策略 |
| Batch 23（v0.28.0） | **编译门**：新增块整体包进 `#ifdef CONFIG_ZRAM_WRITEBACK`，两处调用点用 `#ifdef/#else/#endif` 回落到 pristine 原句（配置关掉时该区域回到 pristine 形态）；并新增「配置门内符号引用」审计（`tests/implementation_audit.py` 的 `CONFIG_GATED_REFERENCES`），把 CI 那次 `no member named 'bdev' in 'struct zram'` 变成可机械复现的检查（双向验过：修复后 0 条，故意铲掉门立刻报 24 条） |

**真机取舍**（Batch 17，vermeer 的 zram1，不碰在用的 zram0）：compressed writeback 写侧省、读侧花，
读回时**系统级** CPU 高约 48%，按量级**盈亏平衡点约在读回率 25–30%** ⇒ 模块**默认 0** 是正确取舍，
不强行打开；`writeback_limit=100` 块在 batch 1/32/256 下都**恰好写 100 页**（提交前扣费不超发）；
同时**证伪**了「后备设备少写 4K 页」（bio 恒为 `PAGE_SIZE`）。详见 [Batch 14](#batch-14) /
[Batch 17](#batch-17) / [Batch 23](#batch-23)。

### 8. 优化 I/O 瓶颈（zram bio batching）

Batch 17（v0.22.0）core 组，上游系列一 v6「zram: introduce writeback bio batching」
（2025-11-22，6 patch，v6.19）：`f405066a1f0d` 机制 + `e828cccb72ed` `writeback_batch_size`（默认 32）。

**5.15 等价改写，不是 cherry-pick**：上游靠 pp-slot 机制（`zram_pp_ctl`/`zram_pp_slot`，
v6.13）驱动分批，而 5.15 **0 命中** → in-flight 窗口用 5.15 自己的 `ZRAM_UNDER_WB` + `ZRAM_IDLE`
表达：前者让 `recompress_store()` / `abk_zram_recomp_work()` 在 slot lock 下跳过飞行中的槽，
后者（`zram_free_page()` 入口清 IDLE、`idle_store()` 拒绝给 UNDER_WB 标 IDLE）就是
「这个槽还是此前那一个」的可靠判据。上游的独立 `zram_writeback_slots()` 在 5.15 是
**内联在** `writeback_store()` 里，保留内联（函数切分是 pp-slot 两阶段选择才需要的）。

**真机数据**（同一次 vermeer 实测，每例校验写回前后读回 md5）：

| batch | 结果 |
|---|---|
| 1 → 32 | **墙钟 17×、上下文切换 12×、写回任务 CPU 6.5×**（90.7→14.0 jiffy = 363→56 ms） |
| 32 → 256 | 再压上下文切换，但**不压墙钟** —— 瓶颈已转到 loop/闪存，所以默认值是 32 而不是越大越好 |

### 9. 添加重压缩

| 批次 | 落地 |
|---|---|
| Batch 4（v0.5.0） | core 组 `zram_recompression`（android15-6.6 / 6.2 系列）：`ZRAM_MULTI_COMP` + `ZRAM_TRACK_ENTRY_ACTIME`、`comps[]`/`comp_algs[]`/`num_active_comps`（保留 `ZRAM_FLAG_SHIFT=24`）、`zram_read_from_zspool` / `zram_recompress` / `recompress_store` + sysfs、`mark_idle` 龄期标记、多 comp 初始化，zsmalloc 新增 `zs_lookup_class_index()` |
| Batch 6（v0.7.0） | `config_enablement` 默认打开 `ZRAM_TRACK_ENTRY_ACTIME` / `ZRAM_MULTI_COMP` —— 让 Batch 4 **不再是「代码在、开关没有」** |
| Batch 10-1（v0.12.0） | 真机复勘发现**重压缩空转**（`[zram_recompd]` 线程确实被创建、没有一页被重压缩）→ core 组 `zram_async_recompress`：`recompress_store()` 只按现参排程，专用 kthread 逐项执行，`reset` 前 flush（排程/执行的互斥按 `init_lock` 锁死），作业持自身 scratch page |
| Batch 12（v0.15.0） | `zram_algo_lock`：`recomp_algorithm` 与 `comp_algorithm` 一起进锁 —— **接受写入但保留锁定值**，故意**不返回 `-EPERM`**（Android 16 的 `mmd_setup` 在算法写失败时会放弃整条 zram bring-up，含 writeback） |
| Batch 24（v0.29.0） | 重压缩扫描的**每趟上限** `max_pages`（`34efe1c3b688`，v6.10）+ 拒绝无法识别的 `type=`（`2f529e73d720`，v7.1：`mode` 初值 0 的含义是「不做过滤」，打错一个字母今天会把**整盘重压一遍**），同步与异步两个节点一起 |

运行时由 companion 驱动：`zram.recomp.enable=1`、每 `zram.recomp.interval_sec=1800` 跑一趟
（`idle_age_sec=3600` 标冷、`mode=async`、`max_pages=16384`），并且**每趟之后**跑一次受门控的
zsmalloc `compact`（两个开销门都判定设备已碎片化才写节点）。详见 [Batch 4](#batch-4) /
[Batch 10-1](#batch-10-1) / [Batch 12](#batch-12) / [Batch 24](#batch-24)。

### 10. 本轮新增的四个提交（`8a73e95` → HEAD，v0.30.0 / companion v0.9.3）

前九项是**既有批次**的清单式重排（来源：上游 5.15.y LTS 与 android14-6.1 / android15-6.6 ACK 的
结构性移植）。这一节记的是**本轮真正往下写的那四个提交** —— 它们一个内核特性都没加，加的是
「前九项在这台设备上能不能用」和「前九项的数据可不可信」。

起点 `8a73e95`（Batch 19/20：`blk_mq_quiesced_elevator_switch` `9646443f28f3`、
`sched_steal_time_excess_drop` `56135262c1f9`、`64d9b734b6fe` 按 arm64 no-op 排除，
`KNOWN_DEBT` 清零）—— 之后按顺序：

| # | 提交 | 版本 | 一句话 |
|---|---|---|---|
| 1 | `ec96603` feat(companion): Batch 25 | companion v0.9.0 | per-cgroup PSI 的**设备侧策略**（此前 graft 落地后从没被按过一次） |
| 2 | `94166af` feat(core): Batch 26 | 模块 v0.30.0 | 第 4 档 `ABK_515_DEFCONFIG_PSI=1`：去掉基线 cmdline 的 `cgroup_disable=pressure`，让开关**可达** |
| 3 | `d395844` fix(companion) | companion v0.9.2 | 真机首跑暴露的两处：supervisor 的 pid 文件、bench 的 32 位溢出 |
| 4 | `5246867` fix(companion) | companion v0.9.3 | 同一批工具再暴露的两处：唤醒风暴的 `printf`、策略 walk 的 `refused` 误判 |

#### 10.1 `ec96603` — 调度器/内存面之外的这一条：per-cgroup PSI 策略（companion v0.9.0）

**不是 graft，是 companion**：节点已经在树里（Batch 21 嫁接的 `cgroup.pressure`），缺的是**谁去按它**。

**先点名，再改任何东西**（vermeer / 5.15.216 / v0.29.0，记录在 `docs/psi_field_protocol.md`）：

- 452 个组带该节点，其中 **314 个有任务**；
- 设备上唯一读压力的三个进程 —— `lmkd`、`system_server`、`mimd` —— 打开的都是**全局**
  `/proc/pressure/memory`（根组提供），per-cgroup 记账**不服务**它们；没有任何进程持有 per-cgroup PSI 文件；
- 这次点名**当场否掉了第一版方案**：`auto`（只关空组）是**零收益 no-op** —— 空组里根本不会跑到被省掉的那段代码。
  唯一能碰到真实工作的模式是 `aggressive`，而它也是唯一可能拒绝 vendor daemon 明天要 arm 的 poll trigger 的模式。

落地：

- `tools/abk_psi_policy.sh`（新，随 companion 进 `bin/`）：**一趟 walk**。根组**无条件先跳**（写它等于动
  `psi_system`，也就是低内存杀进程的信号），且排在 protect 名单**之前**；已经关掉的组跳过 ——
  这正是周期巡视不必为内核侧同步付几百次代价的原因。**只写 0**：Batch 21 里状态是一位 flag、记账能重启，
  但上游会释放 per-cpu window 并明说「重开不等于安全恢复」，而这个 companion 跑在**它自己没编译过的内核**上；
- `--selftest`：假树断言整张判定表（根组 / 受保护子树 / 前缀兄弟 / 有任务 / 空 / 已关 / 不可写）
  以及「第二遍不写任何东西」。这是**这道策略与真机之间唯一的挡板**；
- 配置：`psi.cgroup`（`keep`|`auto`|`aggressive`）、`.protect`（字面前缀；内置 `system`，
  本 ROM 另发 `system,protect_memcg`）、`.interval_sec`。`keep` **什么都不 spawn**；walk 带阻塞写，
  所以永不放在 `post-fs-data`；稳态巡视不进 logcat；**首趟若每一笔写都被拒**，supervisor 直接退出，
  而不是每 300 s 再走 452 个节点去重复吃 EACCES。

写这一批时抓到的四处（每处都补了门禁）：默认 protect 名单里含 app 组（Android 上 per-app 组才是大头，
那会吃掉大部分收益，被 selftest 抓到）；`echo 0 > node 2>/dev/null` 会把 `Permission denied` **泄漏到
logcat**（失败的是重定向、不是 echo —— 活树上漏了 28 行，改成子 shell 里写）；bench 用
`awk '^cpu  {'`（少了正则斜杠）读 `/proc/stat`，gawk 语法错被 `2>/dev/null` 吞掉，**失败与读到 0 长得一模一样**；
打包门禁抓到 shipped 代码里的 `/system/bin/true` 与夹具路径。

验证：`py_compile`、`bash -n` + `sh -n`（含 dash）、策略 selftest PASS（7 条断言）、
`stable_5_15_test.py` all checks passed（**+22 条断言**，含一条钉住初版写错的来源判断：
这个节点是本模块 Batch 21 的 graft，**不是**上游自带）、167/178/194/216 四档
`step_audit`/`implementation_audit`/`smoke` 全绿。**registry / sublevel_matrix / module.conf 一行未动**
（companion 批次只 bump `module.prop`，先例 `a50df6e`）。

#### 10.2 `94166af` — 内核侧：让 Batch 21/25 在真机上可达（v0.30.0）

Batch 21 的 `cgroup.pressure`、Batch 25 的策略，**在任何 android13-5.15-lts 树上都不可达**。
真机实测（vermeer / 5.15.216 / root）：`find /sys/fs/cgroup -name cgroup.pressure` → **0**，
`cpu.pressure` / `memory.pressure` / `io.pressure` 也一个没有，而 `/proc/pressure/*` 完好。

**根因不在 graft，在基线的启动参数**：模板 `gki_defconfig` 自带

    CONFIG_CMDLINE="... kvm-arm.mode=protected cgroup_disable=pressure"
    CONFIG_CMDLINE_EXTEND=y

于是整趟 boot 里 `cgroup_psi_enabled()` 都是 false。后果两条，都在内核里：`psi_init()` 关掉
`psi_cgroups_enabled` 静态分支（**per-cgroup 记账本身**），`cgroup_addrm_files()` 在创建阶段跳过
**每一个** `CFTYPE_PRESSURE` 文件（`cgroup.pressure` 在内）。`docs/psi_field_protocol.md` 里那份点名
因此描述的是一个**没有这个 token 的内核**。

修法：引擎侧新增 `GraftContext.defconfig_drop_cmdline_token(token)` + 显式档
`ABK_515_DEFCONFIG_PSI=1`（默认关），只去掉这一个 token。**被否决的便宜修法**：把
`cgroup.pressure` 条目的 `CFTYPE_PRESSURE` 标志去掉让节点「可见」—— 那是装饰性的，
静态分支仍关着，开关没东西可关。默认关的理由也写在档里：token 一走，那 ~450 个组会各自付账，
直到 companion 的策略趟把它们逐个关掉 —— 而那正是 token 免费做到的事。

同批带上 companion 的 **bench 重写（v0.9.1）**：不再读机器级忙 jiffies（那上面 45% 是别人的负载），
改读**自己叶组的 `cpu.stat`**；A/B 改成**一次引导内的两个兄弟组**；没有开关、或该组没被记账时
**拒绝出数**而不是印两个 0。

验证：`py_compile`；`stable_5_15_test.py` all checks passed（**+16 条断言**）；
`.216` 上 step/implementation/smoke 全绿（registry 未动）；档位在**真构建树**上生效，
模块 stage 重跑日志：`config_enablement: "5 symbol(s) already set …; dropped cgroup_disable=pressure from CONFIG_CMDLINE"`。

#### 10.3 `d395844` — 真机首跑暴露的两处（companion v0.9.2）

都在 Batch 25 的工具**第一次上真机**时现形（Batch 26 内核，`cgroup.pressure` 355~369 个节点）：

1. **supervisor 的 pid 文件**：`common.sh` 写的是 `abk_pid_write psi "\$"` —— 一个**字面的美元符**，
   不是 pid。于是 `abk_spawn` 轮询十秒后记下 `psi supervisor did not start`，而 supervisor
   **其实正在跑**；任何按 pid 文件做的状态检查全是瞎的。zram 与 cfr 本来就写的 `"\$\$"`，
   单测现在钉的是**整个类**而不是那一行；
2. **bench 的 32 位溢出**：`_diff * 10000 / _on_tot` 在手机上（mksh，32 位）溢出 —— 第一次真机跑把
   **负**收益（−330,741 usec）印成 `saving_permille=49`。改成先除后乘。

两处都修完后的实测：模块 root **能写**该节点（0/1 → rc 0，2 → `EINVAL`）且**不需要额外 sepolicy**；
开机 supervisor 自己把策略跑完（`nodes=355 disabled=106 refused=0`）；同一引导内的 A/B
**不可复现**（三趟 −1.7% / +6.0% / +1.9%）⇒ **出厂默认仍 `keep`**。

#### 10.4 `5246867` — 同一批工具再暴露的两处（companion v0.9.3）

3. **唤醒风暴的 `printf` 在目标 ROM 上不是 shell 内建**。`/system/bin/sh` 是 Android mksh，
   `type printf` 回答 `printf is a tracked alias for /system/bin/printf` —— 每次调用一次 `fork+exec`。
   设备实测 500 次调用 **6.3 s 墙钟**（12.6 ms/次，与 `fork+exec /system/bin/true` 同价），
   也就是每次名义「唤醒」创建两个进程、约记 30 ms CPU：默认一趟
   （`--storm both --forks 20000 --wakes 50000 --rounds 3`）要按小时计，而它量的是**进程创建**，
   不是这个开关真正跳过的那个事件。改用 `echo`（同一 ROM 500 次 0.01 s）。单测原来只钉 `sleep 0`
   （第一版是 `sleep 0` 在循环里，toybox sleep 会 fork），现在钉「wake 风暴代码里不得出现 `printf`」
   + `echo x >&3` + `echo y; done <`；`--help` 也从固定行范围改成「第一个非注释行之前」（头部一长就会被截断）；
4. **策略 walk 把「走到一半消失的组」记成 `refused`**。真机上任何一个正在退出的 app 都会制造一次，
   而首趟规则是「没有一个 off、没有一个 disabled、**却有 refused** ⇒ 这个内核不允许写入」——
   于是一条退出记录就能在开机第一趟把策略**停掉整个 boot**。改为独立计数器 `vanished`
   （`gone/cgroup.pressure` 单独归类），`--selftest` 断言 `vanished=1`。

另加一道**臂完整性门**：`aggressive` 下 supervisor 每 `psi.cgroup.interval_sec`（默认 300 s）
关掉所有未保护组 —— **包括 bench 的两个臂**，跨 tick 的一轮会把两个已经关掉的臂拿来比、
并把差当成收益。现在每轮开跑前重读两臂 `cgroup.pressure`，与期望值不符即**中止**并打印原因
（要么停 supervisor，要么改在 `keep` boot 上测）。修正后的 **9 轮 fork 风暴**复测：
`on=233,200,435` / `off=231,614,753` ⇒ **+1,585,682（+0.68% = 6 permille）**，
乘设备上 root 组之外的状态变化占比 34.7% ≈ **0.24%** ⇒ 判定不变。

---

本节十项都是上面已归档内容的**顺序重排与续写**：1–9 按功能清单重排，第 10 项记本轮
`8a73e95` → HEAD 的四个提交（Batch 25 companion / Batch 26 core / companion v0.9.2 / v0.9.3）。
证据全部取自本仓库既有的实测记录（真机 adb 输出、CI 构建号、审计门禁名），四个提交都**没有**新增
PatchGroup、没有新增内核特性，也没有改写任何历史结论。

这一项是清单之外、但**前九项在真机上能不能用**取决于它的一条：第 5 条描述的 per-cgroup PSI
记账（Batch 21 的 `cgroup.pressure` 开关）在这台设备上**从落地那天起就不可达** —— 节点数 0。

| 批次 | 落地 |
|---|---|
| Batch 21（v0.26.0） | android14-6.1 的 `cgroup.pressure` **KMI 中性**实现：状态塞进 cgroup **自己的 `flags` 位**，`struct psi_group` / `struct cgroup` **一字节不动**（6.1 的 `psi_group::enabled` 成员会移动它之后的所有成员）；语义与上游逐条对齐 |
| Batch 25（companion v0.9.0） | 设备侧策略 `tools/abk_psi_policy.sh`（`keep`/`auto`/`aggressive`，**只写 0 不写 1**，根组无条件先跳，带前缀保护名单）+ `--selftest` 假树 |
| Batch 26（v0.30.0） | **可用性开关**：AOSP lts 的 `gki_defconfig` 自带 `CONFIG_CMDLINE="… cgroup_disable=pressure"`，它同时关掉 per-cgroup 记账（`psi_cgroups_enabled` 静态分支）与**全部** `CFTYPE_PRESSURE` 文件。新增第 4 档 `ABK_515_DEFCONFIG_PSI=1`（默认关）在 config lane 里去掉该 token |

**第一条结论是负面的，也要写下来**：`auto`（只关「没有任务的组」）经点名验证是**零收益 no-op**
—— 452 个组里 314 个有任务、读者只有全局 PSI 的 `lmkd`/`system_server`/`mimd`，
所以真正的对照只有 `keep` vs `aggressive`。**被证伪的便宜修法**：把 `cgroup.pressure` 条目的
`CFTYPE_PRESSURE` 标志去掉，token 在时节点也会出现，但那是**装饰性**的 ——
`psi_cgroups_enabled` 静态分支仍关着，写 0 与不写没有任何区别。

**真机结果**（vermeer / 5.15.216，带 `ABK_515_DEFCONFIG_ROM=1 ABK_515_DEFCONFIG_PSI=1` 重编刷入）：

| 检查 | 结果 |
|---|---|
| `/proc/cmdline` 里的 `cgroup_disable` | **0** 处（token 真的没了） |
| `find /sys/fs/cgroup -name cgroup.pressure` | **355~369**（随 app 组创建/销毁浮动） |
| 根组 `cgroup.pressure` | 1（`psi_system` 未被碰）；全局 `/proc/pressure/*` 照常 |
| 临时组写 0 / 1 / 2 | rc = 0 / 0 / **1**(EINVAL)，值 0/1 正确；**无需额外 sepolicy**（`refused=0`，dmesg 无 pressure 相关 avc） |
| 开机自动策略 | `per-cgroup PSI supervisor up: mode=aggressive … nodes=355 disabled=106 refused=0` |

**A/B 的结论是「不可复现」**，两次都没能把它做成一个可测收益：

| 工装 | 规模 | 差（off 省） | 判定 |
|---|---|---|---|
| 旧（`printf` 循环） | 6000 fork × 3 轮 | **−330,741**（负） | 符号不定 |
| 旧 | 15000 fork × 3 轮 | +2,987,831 | 同上 |
| 旧 | 15000 fork × 5 轮 | +1,625,494（1.9%） | 同上 |
| 修正后（`echo` 内建） | 20000 fork × 9 轮 | **+1,585,682**（+0.68% = 6 permille） | ×34.7% ≈ **0.24%** |

按 `docs/psi_field_protocol.md` §5 的判定规则 ⇒ **出厂默认仍 `keep`**（设备侧只在展示那一趟手工用过
`aggressive`，关掉是单向的）。三次设备实测连带修掉**四个只在这台机器上才现形的 companion 缺陷**：
bench 的 32 位溢出把负收益印成 `49 permille`；psi supervisor 的 pid 文件写的是字面 `$`（于是
`abk_spawn` 误报「没起来」，而它其实在跑）；**唤醒风暴的 `printf` 不是 mksh 内建**（`type printf` →
alias 到 `/system/bin/printf`，500 次 6.3 s，每次名义唤醒 `fork+exec` 两次，量的是进程创建而不是
这个开关跳过的那个事件）；策略 walk 把「走到一半消失的组」记成 `refused`（一条退出记录就能让
首趟规则停掉整个 boot 的策略）。另加一道**臂完整性门**：`aggressive` 下 supervisor 每
`psi.cgroup.interval_sec` 会连 bench 的两个臂一起关掉，跨 tick 的一轮会把两个已关的臂拿来比
→ 现在每轮开跑前重读两臂节点，不符即**中止**。详见 [Batch 21](#batch-21) / [Batch 25](#batch-25) /
[Batch 26](#batch-26)。

---

本节十项都是上面已归档内容的**顺序重排与续写**：1–9 按功能清单重排，第 10 项把「前九项在真机上
能不能用」所依赖的那条可用性链路（Batch 21 → 25 → 26）一并收进来，证据全部取自本仓库既有的
实测记录（真机 adb 输出、CI 构建号、审计门禁名），没有新增批次，也没有改写任何历史结论。

<a id="sailboat-process-naming"></a>

## Sailboat 进程命名（v0.76.0 / companion v0.24.0，无新增组）

主题：**本模块自带的常驻进程与内核线程带上可读名字**。此前用户态五个 supervisor 在 `ps` 里一律
显示为 `sh`（只有 `--supervise-*` 参数不同），内核线程显示为 `kcompressd0` / `zram_recompd`，
与基线可能自带的同名族分不开。

**用户态**：`ps` 的 NAME 列取 `argv[0]` 的 basename，所以 `abk_spawn` 在 `run/` 里幂等建
`<长名> -> /system/bin/sh` 软链（`readlink` 已经是目标就不重建），再用它 exec
`service.sh <arg>`：`ps -o NAME` 读到 `Sailboat_zram_supervisor`、`Sailboat_cfr_supervisor`、
`Sailboat_psi_supervisor`、`Sailboat_lrugen_supervisor`、`Sailboat_iorap_supervisor`。
同一进程在 `--supervise-*` 分发处先写 `/proc/$$/comm`；`TASK_COMM_LEN` 是 16 字节、可用
15 字节，所以那里只能是短名 `Sail_zram` / `Sail_cfr` / `Sail_psi` /
`Sail_lrugen` / `Sail_iorap`（长名与短名在同一张表 `abk_supervisor_name` 里，一个 supervisor
一条 case 臂）。三条不变式是实测钉住的：长名只改 `argv[0]`（`$0` 仍是
`service.sh`、`$@` 仍是 `<arg>`）、cmdline 仍含 `service.sh <arg>`（`pkill -9 -f` 的
清理模式照旧命中）、comm 必须用 `echo -n` 写入（普通 echo 把换行写进 comm，而 comm 取首字节）。
软链建不出来时回退原来的 `setsid sh service.sh <arg>` 并记一条 WARN（只有「查到了长名但建链
失败」才记；未知名字静默回退）。`/system/bin/sh` 在只读挂载上只是**读**引用（exec 目标），不是
写入目标，单测先剔除唯一合法的 `ABK_SHELL` 默认值行再扫全文，并把该行精确钉成唯一例外。

**内核线程**：comm 的 15 字节上限是内核硬限制（`TASK_COMM_LEN` = 16），长名放不进去，所以只换短名：
Batch 41 的 `kthread_create_on_node(..., "kcompressd%d", nid)` → `"Sail_kcompd%d"`
（渲染后最长 `Sail_kcompd15` = 13 字节，nid 受 arm64 `NODES_SHIFT` 4 限制）、Batch 10-1 的
`kthread_create_worker(0, ...)` → `"Sail_recompd"`（12 字节）。**只改线程名**：
`/proc/sys/vm/kcompressd`、`/proc/sys/vm/kcompressd_{enqueued,swapped,sync}`、dmesg 的
`kcompressd:` 前缀、组名与 vendor hook 名一律不动；没有新 `PatchGroup`，
`GROUP_COUNTS` 仍 78/24/1。本文件 Batch 41 与 Batch 10-1 小节里出现的 `kcompressd%d`、
`zram_recompd` 是**改名前的名字**，按历史记录保留原样。

**伴生模块**：`module.prop` v0.23.0 → **v0.24.0**（versionCode 28 → 29）；README 新增
"Process names" 段，记录 ps 长名 / comm 短名 / 内核线程名三条规则与回退路径。附加模块（二）同批
处理它的 governor supervisor：`Sailboat_gov_supervisor` / `Sail_gov`，`module.prop` v0.1.0 →
**v0.2.0**（versionCode 2），README 的 governor 一节补同样一段。内核 graft 的 C 文本变了，
`module.conf` 按批次惯例 0.75.0 → **0.76.0**；`tests/sublevel_matrix.py` 的
`GROUP_COUNTS` / `PRE_APPLIED` 不变（无新组，也没有组被基线吸收）。

**升级路径**：组级 `already_present` 探针是引擎形状、不含线程名——`zram_async_recompress` 看
`RECOMPRESS_ASYNC_STORE`，`vm_kcompressd_swapout` 看 `swap_writepage()` 里的
`frontswap_store()` 形状（Batch 71 另有 `sailboat_kcompressd_wb_pin` 后继探针）。所以
v0.76.0 之前已经 graft 过的树原地再跑会报 `already_present` 并**保留旧线程名**；ABK CI 每次
从 pristine 树构建，不受影响。

**验证**：`py_compile`；`bash -n` 全过，另有设备侧 mksh `sh -n` 对两个模块的 `service.sh` /
`common.sh` 全部改动文件通过；`stable_5_15_test.py` 全套 **1742 项**全绿（main 基线 1694，新增
48 项：一张映射表的逐条 case 臂且两个名字全局只写一次、comm ≤ 15 字节且长名必须超过 15 字节、
每个 `--supervise-*` 分支先设 comm 再进函数体、软链幂等复用、"查到长名才记 WARN"与"未知名字静默"
两条、README 与两个内核线程名、软链目标只读不写（先剔除合法行再扫）、以及附加模块（二）的
governor 长名/短名/回退/只读守卫；两个内核线程名的长度断言改为从被测文本里取名字再量）；
参考树 `build/abk-trees/220` 上 `step_audit`（core 393 步 / perf 169 步 / display 2 步）、
`implementation_audit`、`smoke`（两遍 78/24/1 组全 `already_present`，`mm/page_io.c` 等
回滚逐字节一致）全绿。**真机实测**（SM8550 / 5.15.220；`/data/local/tmp` 临时脚本 + 软链，
不启动模块 supervisor、不写 `/data/adb`）：`ps -A -o PID,NAME,ARGS` 给出
`15152 Sailboat_zram_supervisor  Sailboat_zram_supervisor .../probe.sh --supervise-zram-probe`、
`/proc/15152/comm` = `Sail_zram`、`$0` 仍是 probe.sh、`$1` 仍是 `--supervise-zram-probe`、
`pkill -9 -f "<脚本> <arg>"` 命中该 pid 并清掉。**未验证**：刷入后真机重启的完整 supervisor 链路
（软链由 `service.sh` 在 `/data/adb/modules/abk_runtime_tunables/run/` 下自建，本次只在
`/data/local/tmp` 复现了机制本身）。

---

<a id="companion-v0-22-1"></a>

## companion v0.22.1（开机接管与 ROM 自己的 zram bring-up 撞车：交换区缺失改为原地修复，不再 reset）

真机日志（12 GB vermeer，`5.15.220-202609202-FanZiyun-pr41`，companion v0.21.0）里，每次开机的
service 阶段都出现同一条失败链：

    zram initialised after 0s
    zram policy not in force (... initstate=1) swap=off
    rewrite: size=12884901888 prio=0 ...
    WARN swapon failed on /dev/block/zram0
    WARN swap remount failed; retrying once
    WARN write failed: /sys/block/zram0/disksize <- 12884901888
    WARN RECOVERY FAILED: no swap area is mounted

2~3 秒后 supervisor 第一次 tick 的完整 takeover 才把交换区挂上（`zram ready`）。同一份日志里
**2/2 次开机都撞**；而另一台 16 GB vermeer（同内核串、companion v0.22.0）**2/2 次开机**都是
`zram policy in force`，没有任何接管 —— 这是竞态，不是确定性缺陷。

**根因**是模块把 ROM bring-up 的**中间态**当成了完成态，然后做了一次破坏性改写：

1. `abk_zram_wait_ready()` 以 `initstate=1` 为「ROM bring-up 完成」。但这只是 ROM 序列的第一步：
   这套 ROM 上 `mmd.enabled_aconfig=false`，AOSP fs_mgr 在这种配置下明确由 init 的 `swapon_all`
   建 zram（`fs_mgr_swapon_all()`：写 `/sys/block/zram0/disksize` → `fork/exec mkswap` → `swapon`；
   ROM 的触发点在 `/system_ext/etc/init/perfservice.rc` 的 `on property:ro.vendor.qti.per_boot_created=1`）。
   `disksize` 写完、`mkswap`/`swapon` 还没跑的那一瞬，模块看到的就是 `initstate=1 + swap=off`。
2. `abk_zram_need_rewrite()` 把 `swap=off` 判成「策略不成立、要重写设备」→ `abk_zram_takeover()`
   先写 `reset`，把 ROM 刚写的 disksize / swap 签名抹掉。
3. 首次 `swapon` 失败后，retry 又调 `abk_zram_mount_swap()`，第一步重新写 `disksize`；内核
   `disksize_store()` 在 `init_done` 时返回 `-EBUSY`（`drivers/block/zram/zram_drv.c`），所以这条
   retry **必然失败**，`RECOVERY FAILED` 是假「恢复失败」；而且旧代码即使 retry 成功也仍 `return 1`。
4. 内核的三个契约解释了失败链的每一行：`reset_store()` 在 `bdev->bd_openers || zram->claim` 时返回
   `-EBUSY`（所以日志里没有 `write failed: reset`，说明 reset 那一刻 ROM 没有持有设备）；`swapon`
   的 `claim_swapfile()` 以 `FMODE_EXCL` 打开 bdev，另一个并发 `swapon`（holder）会让模块的 `swapon`
   拿到 `-EBUSY`（普通 opener 如 `mkswap` 不阻止独占 claim）；反过来模块的 `reset` 清掉 ROM 的签名
   时 ROM 的 `swapon` 会拿到 `EINVAL` —— 两个写者可以**双双失败**，交换区保持 off，这正是 supervisor
   2 秒后看到的 `swap=off`。

**修复**（只动 companion，内核 graft 一行未动）：

- `abk_zram_need_rewrite()` 不再把「缺交换区」当重写理由；新增 `abk_zram_need_swap_area()`
  （`initstate=1` + 算法符合策略 + 不需要 writeback 变更 + `swap=off`）。
- 新增 `abk_zram_mount_swap_area()`：只做 `mkswap`+`swapon`，**不 reset、不写 disksize**；
  最多 `ABK_ZRAM_SWAP_RETRIES=3` 次、每次间隔 1 s；循环开头先看交换区是否已经出现（ROM 抢先挂上
  也算成功），最后一次尝试后再确认一次。
- `abk_zram_ensure()` 在「不需要重写但缺交换区」时走原地修复，日志
  `swap area missing on an initialised device; repairing without a reset` →
  `swap area repaired`；修复失败只 WARN 并交给 supervisor 下一 tick，不升级为 reset。
- takeover 的 retry 改为按状态分支：`initstate=1` 时只重试交换区（避免第二次 `disksize` 的
  `-EBUSY`），否则才重跑 `mount_swap`；重试成功则继续，不再无条件 `return 1`。
- 原地修复在重试循环**之前**补写 `mem_limit`：`mount_swap()` 不在该路径上，旧实现里 retry 若只走
  交换区分支，cap 会漏写（`zram.recomp.enable=0` 时连 supervisor 的下一 tick 也没有）；放在循环前
  也保证交换区最终没挂上时 cap 仍然落地，设备不会带着 `mem_limit=0` 跑。
- 算法失败恢复也按 `initstate` 分支：`reset` 被 ROM 的 opener 拒掉时设备仍是初始化态，重写
  `disksize` 同样 `-EBUSY`，所以只恢复交换区；原地修复里的 `mkswap` 只跑一次，ROM 抢先 `swapon`
  后不再重写活动交换区的 header page。

**测试**：单测 **1541 → 1555 项全绿**。新增两组 fixture：6c（`initstate=1`、锁定内核、swap off →
`ensure` 不写 reset（fixture 提供 reset 节点，写入即可观测）、`disksize` 不变、只调
`mkswap`/`swapon`、cap 补写为 3983605760、日志不出现 `rewrite:`/`zram ready`）；6d（takeover 首次
`swapon` 失败、第二次成功 → `swap area recovered on the retry` + `zram ready`，`swapon` 恰好调用
两次、`disksize` 只写一次、`RECOVERY FAILED` 不出现）。静态断言钉住：`need_rewrite` 不再含
`abk_zram_swap_on`、交换区检测与修复是独立函数、修复路径不含 `reset`/disksize 写且补写 cap、
takeover 的 mount retry（切片到函数内，避免旧断言匹配到 `need_rewrite()` 的文本）在 `init_done`
后走交换区分支、算法失败恢复同样按 `initstate` 分支、`action.sh` 的缺失交换区分支排在
`in force` 之前。`py_compile` / `bash -n` / `dash -n` 全绿。

**未验证 / 范围外**：真机未刷入验证（需要一次重启后的模块日志）；设备侧 mksh 的
`su -c 'sh -n <path>'` 未跑（设备不在线，本机 `dash -n` 通过）；diag/日志持久化未做。ROM 侧
bring-up owner 的最终身份（init `swapon_all` 还是 mcd）仍待那台 12 GB 机的
`/vendor/etc/fstab.default` / `/system_ext/etc/mcd_default.conf` 确认 —— 但不影响本修复：原地修复
对两种写者都是竞态容忍的。

`module.conf` 保持不动（companion-only 惯例），companion v0.22.0 → **v0.22.1**。

---

<a id="companion-v0-22-0"></a>

## companion v0.22.0（mem_limit 的假 WARN 与每 tick 一条的常驻 INFO）

真机日志（vermeer，`5.15.220-202609202-FanZiyun-pr41`）暴露两条噪声，都是同一个 `mem_limit`
写回路的两个面。同一份日志里它们**按 25% 目标是否恰好页对齐分成两段**，这本身就是诊断：

1. `09:01–15:41`（目标 `2933764096`，`% 4096 == 0`，恰好对齐）：读回与写入相等，于是每个
   `zram.reassert_interval_sec`（60 s）的 reassert tick 记一条
   `INFO zram mem_limit=2933764096 bytes (25% of RAM)`——**367 条**，值从头到尾一字未变。
2. `15:42` 重启后 `MemTotal` 微变（`11460016` → `11460012 KiB`），目标 `2933763072` 不再对齐：
   `WARN mem_limit readback is '2933764096', wanted 2933763072`——约 20 分钟内 **21 条**。

**根因**：`mem_limit` 在内核里是 `DEVICE_ATTR_WO`，没有读节点——`mem_limit_store()` 存的是
`zram->limit_pages = PAGE_ALIGN(limit) >> PAGE_SHIFT`，`mm_stat` 第 4 个字段把它 `<< PAGE_SHIFT`
打回来，这是唯一的回读途径。于是目标只要不是页大小的整数倍，读回就必然比写入值高一个页：
`2933763072 % 4096 = 3072`，内核取整到 `2933764096`，差值恒为补到下一页的字节数（1024）。模块
却拿未对齐的原值与读回做字符串比较，把内核**正常的**取整判成失配，再叠加"reassert 每 tick
无条件重设 mem_limit、重设就记一行"，就有了上面那两段噪声——对齐时是假 INFO，未对齐时是假
WARN。功能无影响（上限至多比目标大一个页，约 0.00003%），但这个模块的 WARN 是"读回是唯一能
判断是否武装成功的手段"（v0.6.2 那条 32 位 awk 陷阱即由此被发现），假 WARN 会稀释它。

**修复**（`abk_zram_set_mem_limit()`，v0.22.0）：

- 写入前把目标向下取整到 `ABK_ZRAM_MEM_LIMIT_ALIGN=65536`。选 64 KiB 而不是 4096，是因为这棵
  树可以按 4K/16K/64K 三种页大小构建，64 KiB 是三者共同的整数倍，内核自己的 `PAGE_ALIGN()`
  因此在三种构建上都是恒等。代价是上限比目标低不到 64 KiB，对一个以 GB 计的上限可忽略。
- 取整结果为 0 时直接返回，不写：内核里 `0` 是"无上限"，取整绝不能把"设上限"翻转成"取消上限"。
- 写前先比对：节点已经等于目标就不写、不记。稳态 tick 因此完全静默，INFO 只在（重新）武装与
  值真的变化时出现；读回失配仍然 WARN——那一行现在只对应真实故障。

**验证**：单测夹具按内核语义建模 `mem_limit` 写入（存 `PAGE_ALIGN(limit)`、只回写 `mm_stat`
第 4 字段，不动压缩/占用计数），并改用真机的 `MemTotal`（`11460012 kB`）作输入——通用夹具的
25% 恰好页对齐，用它这段回归会空过。断言：原始目标确实未对齐、对齐后读回精确、连续两次
reassert 零输出、上限被外部清零后重新武装并记一行、以及"内核吞掉写入"时 WARN 仍然出现。
本机以 dash（POSIX，最接近设备 mksh）过 `sh -n` 并实调 `abk_align_down`；`bash -n` /
`py_compile` 全绿；单测新增 3 条静态断言并做反向验证（去掉取整/零守卫/稳态跳过三者之一，
对应断言即失败），全套 **1541 项全绿**。

**真机验证**（vermeer，`5.15.220-pr41-56396cf`，无线 adb + `ksud module install` + 重启）：

| | v0.21.0（重启前基线） | v0.22.0（重启后） |
|---|---|---|
| `WARN mem_limit readback` | 574 条（每 60 s 一条） | **0** |
| `INFO zram mem_limit=` | 0 条 | **1**（仅开机首写） |
| 日志总行数 | 785 | 38（开机 10 分钟、跨约 10 个 reassert tick 不再增长） |

修复判据逐条成立：模块写 `3982819328`、`mm_stat` f4 读回同一个数、`action.sh status` 显示同一个
数——写回读逐字节相等；该值 `% 65536 = 0`，内核自己的 `PAGE_ALIGN()` 成为恒等，失配不再可能发生。
重启前现场证据比原始日志更极端：`wanted 3982869504` 的 `% 4096 = 3072`，内核取整到
`3982872576`，正是诊断的形状。其余功能未受影响：算法 `lz4kd/zstd` 在 force、swap 已挂、
writeback 有 backing device、SELinux Enforcing、recompression supervisor 存活、iorap-watch 照常
`record+kick`。注意 ksud 是暂存式安装（新版落 `modules_update/`，live 目录只改 `module.prop`
并置 `update` 标记），脚本要重启才生效；本次只动用户态伴生模块，内核无需重刷。

### 同批：`iorap-watch supervisor did not start` 是"整段 pid 写入缺失"，以及它暴露的测试漏洞

同一份设备日志里还有 `WARN iorap-watch supervisor did not start`（2026-10-14 12:54:46），
而**同一份日志的后续几十行里 `iorap-watch: uid N record+kick` 一直在打**——watcher 明明在跑。
设备上的 `iorap-watch.sh`（81 行）与仓库版本（86 行）逐字节比对，差异只有一处关键缺失：

```diff
 abk_iorap_main() {
+  abk_pid_write iorap-watch "$$"
```

`abk_spawn` 的启动确认是**轮询 pid 文件**（`abk_pid_live "$_sp_name"` 读
`state/<name>.pid` 再查 `/proc/<pid>`），旧版从不写这个文件 ⇒ 10 秒轮询全落空 ⇒ 报
`did not start`。设备现场印证了这个矛盾：`--supervise-iorap` 进程活着（pid 32240），但
`state/` 里只有 `zram.pid` 和 `lru_gen.pid`，**没有 `iorap-watch.pid`**。

**这是真缺陷、修复也是真的**：那份 pid 文件被三处消费——`action.sh` 的
`abk_supervisor_state`（报 running / dead-stale / not running）、`service.sh` 的
"already running" 判定、以及 spawn 的启动确认。`zram`/`cfr`/`psi`/`lru_gen` 四个
supervisor 都写它，`iorap-watch` 是唯一的例外。假 WARN 只是这份状态缺失被暴露出来的
**症状**，不是把告警删掉——`e0fe026f`（PR #41）已经带上那行，设备之所以还在报，是因为
它的 `iorap-watch.sh` 是更早的快照（同目录 8 个文件里 6 个与仓库不同）。

**但这条缺陷暴露出测试的一个漏洞，且它是被真机咬出来的**：原有断言只扫**已存在的**
`abk_pid_write` 调用，检查参数是否为 `"$$"`：

```python
_pid_writes = [...所有 abk_pid_write 的 (name, arg)...]
check(..., bool(_pid_writes) and all(arg == "$$" for _n, arg in _pid_writes))
```

它抓的是 psi 那种**写错**的笔误（`abk_pid_write psi "$"`），**抓不住"整段调用缺失"**——
实测删掉 `iorap-watch` 那行，两条断言**依旧全绿**。所以新增按集合配对的断言：每个
`abk_spawn --supervise-X <name>` 必须有对应的 `abk_pid_write <name>`；并新增一条把
`action.sh` 的 `-- supervisors --` 段与 spawn 集合配对（`iorap-watch` 与 `lru_gen`
此前都**没有**出现在状态报告里，这是同一次排查顺带发现的第二个缺口）。两条都做了反向
验证（删掉对应行即失败，并精确点名 `iorap-watch`）。README 的 "three supervisors" 同步
改为 "five supervisors" 并列出后三个的 opt-in 条件。单测 **1539 → 1541 项全绿**。

---

<a id="companion-v0-21-0"></a>

## companion v0.21.0（zram writeback 后备文件不再默认落在 /data/per_boot：默认关 + boot_completed 闸门 + 释放路径）

现象与根因分开确认。现象：设备在 /data/per_boot 下出现 1 GiB 的 zram_swap 文件，而该目录正是开机清理/解密时序上的敏感点。根因在 AOSP 侧即可定位：system/core/rootdir/init.rc 每次开机执行

    on property:sys.boot_completed=1
        exec - system system -- /bin/rm -rf /data/per_boot
        mkdir /data/per_boot 0700 system system encryption=Require key=per_boot_ref

即 /data/per_boot 是 per-boot 目录：密钥引用由 vold 写在 /data/.fscrypt_key_per_boot_ref（system/vold/FsCrypt.cpp:561-569），每次开机重新生成，目录在每次 sys.boot_completed 被清空并用新 per-boot key 重建。AOSP 自己的 mmd 用的常量是 /data/per_boot/zram_swap（system/memory/mmd/src/main.rs:89-90；默认 1 GiB，losetup 稀疏文件），并由 mmd.rc 在 sys.boot_completed 之后才启动——刻意排在 init 那次 wipe 之后。本模块用的是 /data/per_boot/zram/zram_swap（多一层 /data/per_boot/zram，那是 vendor 打的 zram_data_file 标签路径），且在 service.sh 里创建，可能早于 sys.boot_completed：抢在 wipe 之前建的文件会被 unlink，而 loop 设备仍持有孤立 inode。仓库真机记录里已有这个形状——Batch 18 §10 记 loop49 的 losetup -a 输出为 [64819]:313194 ()（**后备文件名是空的**）、且 /data/per_boot/zram/ 里 ROM 的后备文件不在；当时记成「mmd 从未完成」，本批次更正为「init 在 boot_completed 清空了该目录」。

利用率是这条记录的另一半，且是「不可达」而不是「收益小」：bd_stat 开机 615 s 后仍是 [1 0 1]（那 1 块来自模块自己的实验），ROM 的 extm/mmd 都不启动（vendor.zram.disable=1、init.svc.mmd_setup=stopped），模块自身从不写 writeback 节点（zram.writeback.trigger=off 出厂默认），因此 auto 后备设备一页都移动不了；而每次开机为它付的代价是一次完整 zram 重写（swapoff -> reset -> 挂后备设备 -> mkswap -> swapon）。默认因此改为 off，auto 变成 opt-in。

「搬到别的目录」同样不行，而且不是配置问题：内核域写回页的 SELinux 规则按**文件类型**匹配（`allow kernel zram_data_file file { read write }`），而 `zram_data_file` 这个类型只由 vendor 的 file_contexts 打在 `/data/per_boot/zram`（真机实测 `u:object_r:zram_data_file:s0`，见 `sepolicy.rule` 的注释）；换路径后没有规则可依，Enforcing 下每页退化成 `-EIO`、写回**报成功却一页都不搬**（Batch 18 记录的形状）。复用 ROM 自己的后备文件等于拿走 ROM 的设备，而模块的既有约束是永不动它。所以处置只能是「默认不建」。

落地（全部在 companion，内核 graft 与 CONFIG_ZRAM_WRITEBACK 的 ROM 档一行未动）：

- tunables.conf：zram.writeback=off 为新默认，注释块写明 per-boot 语义、AOSP 的真实路径、以及「只开 auto 不开 trigger 不会有任何效果」；abk_zram_writeback_mode() 的缺键回退同步改为 off（默认值只有一处权威）。
- zram-policy.sh：新增 abk_boot_completed()（sys.boot_completed=1），闸门加在 abk_zram_writeback_wanted() 里且**排在 abk_zram_writeback_owned() 之后**——ROM 自己的设备在 boot 前后都照旧保留、永不让位；boot_completed 之前不因 writeback 触发重写（算法/init/swap 三个理由各自独立，不受影响），之后由 supervisor 的下一个 tick 完成 attach，与 AOSP mmd 的时序一致。
- zram-policy.sh：新增 abk_zram_backing_dev_ours()（读 /sys/block/<loop>/loop/backing_file，比较 <path> 与 <path> (deleted) 两种形态，于是「文件已被 wipe 掉、loop 还挂着」也认得出是自己的）与 abk_zram_release_backing_dev()（losetup -d + rm -f，只在 reset 之后调用，因为那是 backing_dev 唯一能被关闭的窗口）；abk_zram_writeback_unwanted() 在策略为 off（或内核根本没有 writeback 能力）时成立，auto 下 owned 是正常重挂而不是该释放。
- zram-policy.sh：新增 abk_zram_drop_stale_backing_file()，由 abk_zram_ensure() 在**每次 pass、重写判定之前**执行：策略为 off 且 zram 当前没有任何后备设备时，删掉遗留的 `$ABK_ZRAM_WB_FILE`。这补的是 abk_zram_release_backing_dev() 盖不到的一格——释放只在重写里发生，而重写只在设备需要重建时才发生，于是上一个版本建的文件、或「attach 之后、reset 之前」结束的那次开机留下的文件，会一直躺在 /data/per_boot 里等 init 在 boot_completed 清空它，正是本批次要退出的那个窗口。有设备 attach 时不动：那时文件属于该 attach，走重写的释放路径。
- action.sh：status 增加 boot_completed、backing_dev 的 owner（module / ROM-foreign）以及本模块文件是否还在磁盘上——「已 attach 但文件不见了」这条只有这里能看出来。
- 测试缝：common.sh 新增 ABK_GETPROP（默认 getprop），与既有 ABK_LOSETUP/ABK_DD 同一风格，fixture 用它注入 sys.boot_completed。fixture 新增场景 12-16：boot 未完成时不 attach 且不产生 dd/losetup；boot 完成后同一策略 attach；off 下释放自己的文件（含已 unlink 的 " (deleted)" 形态）；off 下外来设备永不被 losetup -d；off 下没有设备 attach 的遗留后备文件在第一次 pass 被删掉、有设备 attach 时不动。zram.writeback 的默认断言从「默认 auto」改为「默认 off，且出厂 tunables.conf 就是 off」。单测 **1521 项全绿**（py_compile、bash -n 同时过）。
- 文档更正：common.sh 与 companion README 里「/data/per_boot/zram/zram_swap 是 Android mmd_setup 用的同一个地方」不成立——AOSP 用的是目录根下的 /data/per_boot/zram_swap；README 的默认值表、写入范围与 seam 清单同步更新。

边界：sys.boot_completed 永不置 1 的 ROM 下 auto 永不 attach（**故意 fail-closed**，fail-open 就是当前的撞 wipe 行为），只记 INFO；内核无 CONFIG_ZRAM_WRITEBACK 时整条路径照旧 no-op；模块更新整体替换模块目录（本模块没有 customize.sh 保留本地 tunables.conf），所以新默认对已装设备直接生效，设备上遗留的孤儿 loop 由下一次重写或人工 losetup -d 清掉，遗留的后备文件则在第一次 pass 就删掉。

未在设备上确证的环节：「1 GiB 文件 <-> 卡在 /data/per_boot 解密」的精确内核态交互有两个候选机制，且两条都被本批次消除：(a) 抢在 boot_completed 之前建文件被 wipe 掉、loop 留在孤立 inode（真机已见该形状）；(b) /data/per_boot/zram 带 vendor 的 zram_data_file 标签，而 AOSP 只给了 toolbox 对 system_data_file/system_data_root_file 的 unlink/rmdir 权限（system/sepolicy/private/toolbox.te 的 "# rm -rf /data/per_boot" 三条 allow），wipe 可能因此失败并留下与 per_boot_ref 不匹配的旧策略。判定命令写在候选计划里（ls -la /data/per_boot*、cat /sys/block/loop*/loop/backing_file、dmesg 里的 avc per_boot/zram/toolbox）。

版本：companion v0.20.0 -> v0.21.0（versionCode 24 -> 25，common.sh 与 module.prop 成对）；module.conf 不动，按 companion 批次的既有惯例。

未做：删掉 zram.writeback* 五个键、abk_zram_create_backing_dev() 与 sepolicy.rule 里的 zram_data_file 规则——默认关已经解决本问题，删代码不会多拿到任何东西，且会失去 opt-in 的恢复路径；彻底删除属于产品取舍，另行决定。

---

<a id="companion-v0-18-0"></a>

## companion v0.18.0（MGLRU 每次开机都被 ROM 关回去：单次写入输掉写序）

真机（vermeer，5.15.217-Sailboat-20260927）复勘：`CONFIG_LRU_GEN_ENABLED=y` 且 companion 在
post-fs-data 写过 `0x0003`，运行时却恒为 `0x0000`——`/product/etc/build.prop` 持久设置
`persist.sys.stability.SmartCacheEnable=true`，init.rc 触发器据此在 post-fs-data 之后把
`lru_gen/enabled` 写回 0（其保护的 `/sys/kernel/smart_cache/` 在本内核根本不存在），单次写入
每开机必输，Batch 37 的六个 MGLRU 组因此仍然空转。修复：新增 `abk_reassert_lru_gen()`（仅 bit 0
被清时才写 `y` 并记 WARN，安静 tick 不写不记）与独立 supervisor（`vm.reassert_interval_sec`，
默认 60 s，独立于 zram supervisor 以免被 `zram.recomp.enable=0` 连停），`service.sh` 在
`lru_gen.enable=1` 且节点存在时拉起；`0` 仍是 no-op，不是 override。验证：单测新增 8 条断言；
真机模拟 ROM 写 0 后 65 秒内修复；**完整重启实测**：日志拍下「ROM 触发器开火 → supervisor 首
tick 修复」全序列，此后 MGLRU 稳定 `0x0003`。

---

<a id="companion-v0-13-0"></a>

## companion v0.13.0（重压缩扫描的饥饿：被清掉的前缀每趟又被标回去）

### 1. 起因：`max_pages` 之后，扫描只覆盖设备最前面的一小段

`zram.recomp.max_pages`（Batch 24，默认 16384 = 64 MiB）本意是给每趟重压缩扫描封顶。但
kernel 的扫描（`recompress_store()`）**每趟都从 index 0 起重走**，而 `max_pages` 的递减落在
调用点、**对每一次 attempt 都扣**（上游 `34efe1c3b688` 的理由是「attempt 失败也花了资源」）。
「一趟排掉一个前缀、后趟继续」这个说法因此只在**不再重新 mark** 时成立。

### 2. 根因：`mark_idle()` 会把刚重压缩过的页重新标成 IDLE

- `mark_idle(zram, cutoff)`（随 Batch 4 落地）不是「跳过」，而是对每个已分配、非 `ZRAM_WB`、
  非 `ZRAM_SAME` 的槽**显式 set/clear**：`is_idle = ktime_after(cutoff, ac_time)`，旧 → set
  `ZRAM_IDLE`，否则 → clear。
- `zram_recompress()` 只做 `zram_clear_flag(zram, index, ZRAM_IDLE)`（上游
  `recompress_slot()` 同，逐字核对 `research/upstream-zram/zram_drv_master.c`），它走的是
  `zram_read_from_zspool()`，**不是** `zram_accessed()` —— `ac_time` 保持旧值。
- `zram_accessed()` 是唯一写 `ac_time` 的地方，挂在**读**路径上。被重压缩的冷页通常不会
  被读回去，所以它的 `ac_time` 始终「很旧」。
- `CONFIG_ZRAM_TRACK_ENTRY_ACTIME=y`（Batch 6 的 `config_enablement` 默认打开）⇒ 这条 cutoff
  路径是活的，不是死代码。

绕开设计的地方在 supervisor：它每趟 sweep **都全新调用一次工具**，而工具的非 `--daemon` 路径
**先 mark 再 pass**。工具自己的文档写的是「mark 是一次性动作，daemon 循环不会重复 mark」，但
supervisor 用不了 `--daemon`（它要在自己的 tick 里做 reassert / writeback / compaction），那条
「只 mark 一次」的设计就被绕过了。

合起来：每 30 min 一趟，每趟先 mark → 上一趟刚排掉的前 16384 个 IDLE 槽被重新标回 IDLE →
扫描从 0 重走 → 整个 budget 又被同一批槽吃掉。**index 超出这个前缀的槽永远不被重压缩**，
`zstd` 二级算法实际只作用于设备最前面约 64 MiB 的冷页。

### 3. 修复：mark 与 pass 拆到两个时钟

- `tools/zram_recompress_trigger.sh` 新增 `--no-mark`（只 pass 不 mark），与 `--mark-idle`、
  `--mark-each-pass` 互斥（usage error 2）。顺带把 `usage()` 的硬编码行范围
  `sed -n '2,51p'` 换成 `sed -n '2,/^[^#]/p' | sed '$d'`（`cached_freeze_reclaim.sh` 早已如此）
  —— 正是这次加行把首行代码推过了 51 行。
- `zram-policy.sh` 的 supervisor 新增 `zram.recomp.mark_interval_sec`（默认 86400）：mark 走自己
  的 tick 计数（首 tick 触发，让开机那次 mark 找到初始冷集），其余每趟带 `--no-mark`；up 行记
  `mark=…s`，sweep 行记 `mark=skipped`。
- 于是「一趟排一个前缀」恢复成立：pass 清 IDLE、没有东西把它写回去，扫描单调推进。

**残留（如实说明）**：一个 mark 周期能排的量是 `mark_interval_sec / interval_sec × max_pages`，
默认 48 × 16384 = 3 GiB 冷页；冷集大于此数时尾巴仍到不了，且下一次 mark 会把已排过的前缀重新
标脏。`tunables.conf` 与 companion README 都写明了这一点及「加大 `mark_interval_sec`/`max_pages`」
的取舍。**未做真机验证**：本轮只动 userspace（kernel 一个字节未改），冷集 >3 GiB 的推进形态需要
按 `mm_stat` 的 `compr_data_size` 长窗口观察才能确认。

### 4. 顺带修掉的两处

- `abk_zram_mount_swap()` 的 dry-run 分支里 `$_ABK_MKSWAP`/`$_ABK_ZRAM_NODE`/`$_ABK_SWAPON`
  多了一个前导下划线。两个 entry point（`service.sh`/`action.sh`）都带 `set -u`，所以它**不是**
  打印空串，而是直接把这次运行 abort 掉（实测 `unbound variable`、exit 127）。改成真变量名。
- `common.sh` 的 `ABK_VERSION` 漂移：`module.prop` 在 Batch 29 已到 v0.12.0，`common.sh` 仍写
  v0.11.0，于是 `action.sh status` 的 banner 报的是 module manager 根本不显示的版本。注释里那句
  「Has to track module.prop」此前没有任何东西在保证 —— 本次补上单测把两边互钉。

### 5. 验证

`python tests/stable_5_15_test.py` 全绿（**0 FAIL**）。新增/更新的断言：`--no-mark` 跳过 mark 且
仍驱动 async 节点；`--no-mark` 与两个 mark 选项互斥均为 usage error；supervisor 首个 sweep 不带
`--no-mark` 而后续带；up 行携带 `mark=86400s`；`common.sh ABK_VERSION` 与 `module.prop` 一致；
dry-run 分支不得出现 `$_ABK_` 形状的笔误。

<a id="batch-37-mglru"></a>

## Batch 37(v0.39.0)

主题「MGLRU v6.14 性能优化系列」。来源 torvalds/linux v6.14 的
"mm/mglru: performance optimizations, v4"（Yu Zhao，2024-12-31，lore
20241231043538.4075764-1-yuzhao@google.com；封面 0/7 + 7 个补丁——任务书里
「8 个」是把封面计入）。本批把 plan.md 延后项 `mglru_612_refresh` **重新定性**：
对象不是 6.12，正是这 7 个补丁；按既定范围落地 6 组、放弃 2 条。

### 0. 审计先行：基线形态判定（决定锚点怎么挂）

- 四档基线（.167/.178/.194/.216）的 MGLRU **逐文件同形**（swap.c/vmscan.c/
  workingset.c/mm_inline.h/mmzone.h diff 全空或仅 vendor hook），都是 6.1
  「最小实现」回移的 page 形态：`struct lru_gen_struct` + `lrugen->lists[][][]`、
  `page_lru_gen`/`page_lru_refs`/`page_inc_refs`、`sort_page`/`scan_pages`/
  `evict_pages`、`void lru_gen_look_around`、`inc_max_seq(lruvec, can_swap,
  full_scan)`。
- 系列的 diff 上下文是 6.13/6.14 folio 形态，且假设 6.2–6.13 的中间演化
  （`inc_max_seq` 的 seq 参数、`should_run_aging` 重构、`lru_gen_test_recent`
  拆分、`ptep/pmdp_clear_young_notify`、`pte_offset_map_rw_nolock`、
  `folio_update_gen`/`lru_gen_set_refs`——基线 grep 全 0）。⇒ **7 个补丁零上下文
  直贴全部被拒，且没有一个是基线已带**；每个组都按基线自己的文本重写锚点，
  语义对齐「补丁 5 之后、补丁 6 之前」的中间形态（补丁 6 已放弃）。
- 结构体层锚点反而与 6.14 的 old 形态一致：`mmzone.h` 的
  `protected[...][MAX_NR_TIERS - 1]` 与 `bool can_swap`。
- `get_swappiness()` 基线已返回 int（ACK 带了 `mem_cgroup_swappiness()`），
  比纯 6.1 新；per-memcg swappiness 读侧保留基线实现。

### 1. 落地明细（6 组，全 core）

| 组 | 上游 | 内容 | 5.15 形状改写 |
|---|---|---|---|
| `mglru_clean_workingset` | `9cbfd1c3c83b` (1/7) | `workingset_refault()` 锁断言上移到入口，MGLRU 路径也被覆盖 | 基线单入口已同时覆盖两路径 ⇒ 断言落 decl 块后（`bool workingset; int memcgid;` 锚，.194+ 的 `android_vh_count_workingset_refault` hook 在钩前不受影响）；`workingset_test_recent()`/`lru_gen_test_recent()` 的 RCU 重构与 tryget 半 **无载体不搬**（基线整段在一个 rcu_read_lock 里，无 tryget/put 对可镜像） |
| `mglru_optimize_deactivation` | `cc8ec7be78ff` (2/7) | deactivate 在 MGLRU 下原地清 `LRU_REFS`、最老代免 LRU 搬移；`lru_lazyfree`/`lru_deactivate_file_fn` 跟进 | pagevec 形状重写：`lru_gen_clear_refs(struct page *)`（`page_lruvec` 基线没有 ⇒ `mem_cgroup_page_lruvec(page_memcg(page), page_pgdat(page))`；`!CONFIG_LRU_GEN` 带 `return false` 桩，编译门安全）；`deactivate_page()` 条件重排 |
| `mglru_rework_aging_feedback` | `798c0330c2ca` (3/7) | `protected[]` 补齐 tier 0（tier-1→tier 重索引）；`can_swap:bool`→`swappiness:int`（`>MAX_SWAPPINESS` = anon-only 哨兵）；`min_seq[]` 允许漂移 `MAX_NR_GENS-MIN_NR_GENS-1`；aging feedback 简化为「最老可回收代恰好 MIN_NR_GENS 落后」；`MIN_SWAPPINESS`/`MAX_SWAPPINESS` 进 swap.h（6.14 同位置）；`get_swappiness()` 加 `!may_swap` 早退、swap-size 守卫对齐 `< MIN_LRU_BATCH` | 31 步全 required；`for_each_evictable_type` 落到 `iterate_mm_list`/`should_skip_vma`/`try_to_inc_min_seq`/`should_run_aging`/`isolate_pages`；基线自有管线（`age_lruvec`/`get_nr_to_scan` 带 `need_aging`、`try_to_inc_max_seq` 的 `sc` 参数、`inc_max_seq` 的 `android_vh_mglru_new_gen`）**全部保留**；`run_aging`/`run_cmd`（debugfs）同规则 |
| `mglru_rework_type_selection` | `37a260870f2c` (4/7) | `read_ctrl_pos()` 逐 tier 求和（tier 0 有了保护史）；`get_tier_idx()` margin 1:2→2:3；`get_type_to_scan()` 比较 anon/file 总 tier、自带哨兵分支；`isolate_pages()` 去掉 min_seq 预选与共享 tier | 依赖前组的宏与重索引；按 trap 5，前组不触碰本组改写的四个函数、本组不改写前组的输出 ⇒ 两次幂等靠 `replace_once` 的 new 优先即可 |
| `mglru_rework_refault_detection` | `b1a71694fb00` (5/7) | recency 判定从「token 与 min_seq[type] 精确相等」放宽为「距 `max_seq` 不超过 `MAX_NR_GENS` 代」——系列 TPC-C −57% workingset_refault_file 的主角 | 基线的 recency 内联在 `lru_gen_refault()`（无 `lru_gen_test_recent()`），锚 `memcg_id`（下划线）消歧 **`lru_gen_eviction()` 的同款 decl 三连**；`abs_diff()` 是 6.9+ ⇒ 就地内联大小比较；`hist` 仍取 `min_seq[type]` 桶（=已带的 `3af0191a594d` 记账） |
| `mglru_wake_flushers` | `1bc542c6a0d1` (v6.13) | MGLRU 回收路径全程无 flusher 唤醒 ⇒ cgroup 被 dirty file 页塞满时直奔 memcg OOM：`sort_page()` 记 dirty/unqueued_dirty、`scan_pages()` 记 file_taken、`evict_pages()` 把 stat 带出 `shrink_page_list()`、shrink 循环尾 `unqueued_dirty == file_taken` 即 `wakeup_flusher_threads()` | 基线 `scan_pages` 无 trace 调用 ⇒ 锚 PGSCAN 计数块；上游的 `shrink_node` memset 半 **不需要**：基线 `shrink_node()` 本来就每轮 `memset(&sc->nr, 0, ...)` |

### 2. 排除记录（2 条放弃 + 2 条核销）

- **`4d5d14a01e2c`（6/7，rework workingset protection）——放弃**：判定依据是
  「6、7 收益不高难度大」。`LRU_REFS_FLAGS` 语义重定义（`PG_referenced|PG_workingset`
  → `LRU_REFS_MASK|PG_referenced`）+ `lru_gen_folio_seq()` 重写落代 + 四处文件
  联动，且 `mm_inline.h` 的 MGLRU 段是 page 形态（`lru_gen_add_page`），
  翻译量与风险都不成比例。
- **`a52dcec56c5b`（7/7，fix PTE-mapped large folios）及其依赖
  `1d4832becdc2`（v6.13，`{ptep,pmdp}_clear_young_notify`）——放弃**。收益依赖
  大 folio（上游数字基于 16KB THP），本机 4KB 页 + madvise-only THP 实际拿到的
  ≈ 0；落地要先补 6.12/6.13 的整套基础设施（notify 助手 + mmu_notifier 接线 +
  `pte_offset_map_rw_nolock`/`pmdp_get_lockless` + rmap 重构）。挂回
  `large_folio_mthp_substrate` 之后再议。
- **`3af0191a594d`（v6.5，Multi-gen LRU: fix workingset accounting）——基线已带，
  不注册**。逐行核对基线 `lru_gen_refault()`：`WORKINGSET_REFAULT` 已无条件记账、
  recent 才记 `WORKINGSET_ACTIVATE`、`sort_page()` 保护路径无重复 ACTIVATE——
  三个部分全是修复后形态。LMKD 依赖的 refault 统计没有缺口。
- **`1bc542c6a0d1` 的 Fixes 目标 `14aa8b2d5c2e`（v6.2）基线本来就没有** ⇒ 基线
  MGLRU 从回移起就带着这个 OOM 暴露，防护是净新增而非对齐。

### 3. KMI

- 唯一布局位移：`lru_gen_struct.protected[]` `MAX_NR_TIERS-1` → `MAX_NR_TIERS`
  （4×2×3 → 4×2×4 个 `unsigned long`，+64B），`struct lruvec` 内其后的
  `mm_state`/`pgdat`/`ANDROID_VENDOR_DATA(1)` 后移，`lruvec` 及嵌入者
  （`mem_cgroup_per_node`/`pgdat`）变大。该数组扩容不是加字段、无
  `ANDROID_KABI_RESERVE` 槽可借，**已接受**（3/4/6 打包的先决条件；
  6 虽随后放弃，3 照做）。
- 页标志布局零变化：`LRU_REFS_WIDTH` 不动，`PG_workingset`/`PG_referenced`
  只改语义不改位。`lru_gen_mm_walk` 是 kmalloc 私有结构，`can_swap`→`swappiness`
  不进 KMI。

### 4. 已知口径限制

- 只宣传 refault 直降与 OOM 防护：patch 5 的 TPC-C −57% 是整个系列的数字
  （主要来自 5+6 组合），本批只落 5 ⇒ 报告口径为「recency 判据修复后的
  workingset 归因准确性」，不主张单机吞吐百分比。
- a52dcec56c5b 的「kernel build sys time −2–5%（16KB THP 机器）」**不引用**：
  本机 4KB。
- 未做真机 A/B，不主张设备侧提速（Batch 28/30/34 先例）。

### 5. 调试/试错记录

- 首轮 dry-run：`get_pfn_page` 续行是 4 tab+空格而非 5 tab；
  `walk_pte_range`/`walk_pmd_range_locked` 的 `get_pfn_page(...)` 两处同文，
  靠后随行（`ptep_` vs `pmdp_`）消歧；`try_to_inc_max_seq` 续行 3 tab+7 空格。
- `.194` 漂移两处：`workingset_refault()` decl 块后多了 vendor hook ⇒ 断言锚
  收窄到 decl 对；`get_swappiness()` 头部多了 `int swappiness;`、尾部 return
  被 `android_vh_tune_swappiness` 包住 ⇒ 只锚中段 guard 块（四档唯一），
  头尾一概不碰。
- `implementation_audit` 逮住一处**真错**：refault 组的 decl 步最初锚
  `token/min_seq/lruvec` 三连，`replace_once` 命中了 `lru_gen_eviction()` 的同款
  （该函数合法保留自己的 `min_seq`）——改用 `memcg_id` 下划线消歧后修正，
  并在 REQUIRED_IN_FUNCTION 里函数级钉死（`lru_gen_refault` 体内不得再有
  `unsigned long min_seq;`）。
- `mm/workingset.c`/`mm/swap.c` 原不在 `FETCH_FILES`/`AUDIT_FILES`/`SMOKE_FILES`
  ⇒ 按 AGENTS.md「扩清单重抓，不绕过」处理，四棵树已增量补齐（smoke 首轮
  blocked_by_shape×3 就是 SMOKE_FILES 缺文件暴露的，补齐后全绿）。

### 6. 验证结果

- `python3 -m py_compile scripts/*.py tests/*.py`：过。
- `bash -n setup.sh scripts/*.sh tests/*.sh tools/*.sh ksu/*/*.sh`：过。
- `python3 tests/stable_5_15_test.py`：全绿（含 matrix↔registry 计数断言）。
- `tests/step_audit.py` ×四档（.167/.178/.194/.216）：全绿，两遍幂等。
- `tests/implementation_audit.py` ×四档：全绿（新增 6 组内容锚 +
  `REQUIRED_IN_FUNCTION` 函数级钉 + REQUIRED_ABSENT 旧形态清场）。
- `tests/smoke.sh` ×四档（两遍幂等 + 回滚）：全绿。
- `tests/config_gate_audit.py`：本批未加任何 CONFIG 门（`LRU_GEN` 原为 y，
  swap.h 两个宏是常量非符号）⇒ 无新 DARK_GATES；沿用上批构建工件不重跑。
- **ABK CI 真编译：首轮失败，根因即 trap 6，已修待复跑**。run 35148785651
  （ABK-CI pr17-2cc696e，job 5.15.X-android13-lts）编译 `mm/swap.c` 报两个错，
  都是文本审计看不见的那一类：
  `mm/swap.c:439:46: error: use of undeclared identifier 'LRU_REFS_FLAGS'`
  （该宏在本树是 `mm/vmscan.c` 的文件内定义，`mm/swap.c` 看不到）与
  `mm/swap.c:441:52: error: too many arguments to function call, expected single
  argument 'page', have 2 arguments`（5.15 的 `mem_cgroup_page_lruvec()` 只收 page，
  二参形态是 5.16+）。修复落 commit `9739f34`：掩码就地展开为
  `BIT(PG_referenced) | BIT(PG_workingset)`、改单参调用。该轮其余五组无编译错误。
  四档 CI 全绿仍是本批唯一未闭合的门。

### 7. 审计基线与并行批次

- 基线：167 = deprecated/android13-5.15-2024-11，178 = deprecated/
  android13-5.15-2025-03，194 = android13-5.15-2025-12，216 = android13-5.15-lts
  （抓取时 Makefile SUBLEVEL 实测）。
- **与 Batch 36 并行开发**：两个会话同时改动共享文件（abk_stable_core.py、
  sublevel_matrix 计数、implementation_audit 条目、CHANGELOG/plan.md、
  module.conf 版本位）与实现审计器，期间发生过相互覆盖与一次中途语法损坏；
  Batch 36 最终先行提交（2fa80e1），本批在其上重放剩余改动并全量重跑门禁。
  implementation_audit 的 REQUIRED_CONTENT 检查器随之扩展出 (rel, needle)
  逐文件形式（向后兼容，两批共用）。
- core 46 → 53（45 + 并行两批 Batch 36 各 1 组 + 本批的 6）。
---


## companion v0.17.0（mark 时钟的单位错 30 倍：二压其实一次都没跑过）

真机复勘发现二压从未运行：`_zs_mark_tick` 按 sweep 计数，`_zs_per_mark` 却错按 reassert tick 除，
默认值下 86400/60=1440 落在 sweep 计数器上 = **30 天**而非声明的 24 h；且 `idle_age_sec=3600` 使
开机首次 mark 永远为空，此后每趟 `--no-mark` 扫空却仍报 `sweep done`（失败与成功日志同形，故一直
没被发现）。compressor 本身经 hot_add 对照实验排除（2.16x/2.77x 与 Batch 10-4/11 逐字节吻合）；
手动补标记跑满几轮后真机比值 2.72x → 3.36x（约 210 MB），即这笔 savings 从未被自动机制拿到。

修复：除数改按 sweep 间隔；`idle_age_sec` 3600→900、`mark_interval_sec` 86400→10800、
`max_pages` 16384→131072（补偿旋钮：重标会重新交回页龄未刷新的页；真机实测 131072 次 attempt =
入队 0.58 s + worker 4.2 s，占空比 0.27%）；容量口径不变（6 × 131072 = 3 GiB/周期）。

验证：新增 fixture 7b（interval 与 reassert 取不同值才能让该单位错误可见）后全套单测 1323 项
全绿，真机 mksh `sh -n` 过。未做：新档位下二压推进形态的长窗口验证。

---

## companion v0.16.0 + sailboat 附加模块（二）:调度侧拆成独立模块

把调度相关的(`abk_sc_*` / `abk_sf_*`)从主模块完全分离,独立成另一个
模块,命名「sailboat 附加模块（二）」;原 `ABK 5.15 Runtime Tunables` 改名
「sailboat 附加模块（一）」」。

**拆的是什么**——companion(用户态)这一侧整体搬迁,内核 graft 一行未动:

| 内容 | 从 | 到 |
|---|---|---|
| `sched.abk_gov*`(governor 强制) | addon 1 | addon 2 |
| `sched.abk_sf_*`(floor 五键) | addon 1 | addon 2 |
| `sched.abk_sc_*`(cap 五键) | addon 1 | addon 2 |
| `abk_apply_sched_knobs()` / `abk_report_dvfs_state()` / 七个 `abk_gov_*` | addon 1 | addon 2 |
| `ABK_FAS_NODE`、`/proc/fas` 报告行 | addon 1 | addon 2 |
| `tools/abk_fas_check.sh` → `bin/` | addon 1 | addon 2 |
| Batch 10-5 / Batch 42 两组内核 graft | **留在 ABK 内核模块** | —— |

**为什么内核侧不动**:KernelSU 模块是用户态,无法携带编译后的内核代码。范围是用户态这一侧的整体搬迁，即模块 1 的 Companion 内容并入模块 2。

**搬迁是字节级 move,不是重写**:`ksu/abk_sched_tunables/common.sh` 里 449 行(10 个
函数:`abk_apply_sched_knobs`、七个 `abk_gov_*`、`abk_read_flat`、
`abk_report_dvfs_state`)用 `sed -n '482,930p'` 从 addon 1 逐字节切出;
`tunables.conf` 的 sched 块 94 行同样整段搬走。手写的只有文件头、精简后的
`abk_known_keys`(11 个键 + `report.logcat`),以及 addon 2 自己的
`module.prop`/`service.sh`/`post-fs-data.sh`/`action.sh`/`embed.conf`/`README.md`。
shared helper(`abk_cfg`/`abk_clamp_uint`/`abk_log`/`abk_mul_div`/`abk_pid_*`
等)是**有意复制**的:KernelSU 模块单独刷入,不能去读另一个模块的文件,重复正是
独立的代价。

**id 与显示名分开**:addon 1 的 `id` 保持 `abk_runtime_tunables`(只改 `name=`),
否则设备上已安装的那份会被当成另一个模块残留下来;addon 2 的 `id` 是
`abk_sched_tunables`,显示名「sailboat 附加模块（二）」——AK3 安装块用
`basename "$ABK_TU_ZIP" .zip` 当模块 id,所以 zip 名必须等于 id。

**打包链路不用改**:`ak3_bundle_ksu_module.py` 的安装循环是
`for ABK_TU_ZIP in "$ABK_TU_SRC"/*.zip`,本来就按 glob 装**每一个** zip;两个模块
一起进同一个 AnyKernel3 zip,刷内核时装上两个。这条被单测钉住了——哪天循环收窄成
单个 id,addon 2 会静默不再随包下发。

**addon 1 侧删除干净并逐项验证**:`common.sh` 1142 → 667 行,`abk_gov_*` /
`abk_apply_sched_knobs` / `abk_report_dvfs_state` / `ABK_FAS_NODE` / 十个
`sched.abk_*` 键全部不在;`tunables.conf` 删掉 sched 块(保留 readahead);`service.sh`
去掉 `--supervise-gov` 与 spawn;`action.sh` 去掉 `governor` 子命令与全部
`abk_sf_/abk_sc_/dvfs/fas` 行,改为一行指向 addon 2;`embed.conf` 摘掉 fas 工具;
README 删掉 governor 段与 band 讨论,换成指针。addon 1 版本 v0.15.0 → **v0.16.0**
(versionCode 20)。

**期间自己制造并修掉的两个缺陷**:

1. 在 `module.conf` 的 `ABK_MODULE_SET_ITEMS` 里写了 `Batch 10-2's` / `Batch 42's`
   —— **撇号会提前终止单引号 shell 串**。仓库此前特意把这些撇号全去掉了,本轮
   又带回来两个。表现为「every child row keeps the 12-field module-set shape」
   失败。已去掉,并 `source module.conf` 实测 + 逐行数 pipes(11)。
2. Python heredoc 里把 `"
"` 过度转义,在测试文件里留下一个字面换行断开字符串。
   `py_compile` 抓住的。

**测试**:`stable_5_15_test.py` 新增 `test_sched_tunables_module()`,从
`test_runtime_tunables_module()` 接管 34 条随搬迁移动的断言,并新增「拆分本身」的
断言:addon 1 七个符号必须不在、11 个键两边必须不相交、addon 1 的 `action.sh` 必须
指向这里、AK3 安装循环必须仍是 glob、显示名与 id 必须分开、以及 cap_pct=90 的实测
理由必须同时写在 README 和 tunables 里。另把 CRLF 断言从硬编码清单升级为扫整个目录
(两个模块都受益:清单外的新文件不在原覆盖范围内)。全套 **1329 项全绿**。

**设备侧**:两个 zip 均已构建(确定性构建,SHA256 见交付记录),addon 2 共 9 个条目。
**尚未刷入设备验证** —— 刷入后 addon 2 会与仍在校内的 addon 1 v0.15.0 并存,需要
一次重启才能让 addon 1 的新版本(v0.16.0,不再写这些节点)与 addon 2 交接;这一步
待确认后做。

<a id="companion-v0-15-0"></a>

## companion v0.15.0(把 cpufreq governor 全局钉在 schedutil)

**为什么不是内核侧。** 设备内核导出的 cpufreq 符号(从 `/proc/kallsyms` 的
`__ksymtab_cpufreq_*` 实取)覆盖 `cpufreq_register_governor`、
`cpufreq_unregister_governor`、`cpufreq_get_policy`、`cpufreq_cpu_get_raw`、
`cpufreq_update_policy`、`cpufreq_registry_notifier` 等,但**没有任何一个切换
governor 的入口**(`cpufreq_set_policy` 不在导出表里);而 `drivers/cpufreq/cpufreq.c`
是内建 vmlinux,本模块的 `files/` 只能覆盖已嫁接的那一棵树里的文件,外部模块没法
往里塞代码。所以唯一通道就是 `scaling_governor` 这个 sysfs 节点 —— 这与
Batch 10-5「ABK 绝不参与抢调频」不矛盾:那一批的结论是**本模块的 payload 不该跟
vendor FAS 抢**,而这里改的是 governor 本身,是明确要求的行为。

**机制(全部真机实测,vermeer / android13-5.15 / 5.15.216 / SELinux Enforcing)。**

1. policy 开机默认 `walt`,`scaling_governor` 是 **0444 root:root**,root shell
   直接写 `echo schedutil > ...` 返回 **EACCES**(复现三次全一致)。
2. 同一个 root 对同一节点 **`chmod 0644` 成功**,随后写成功,读回即 `schedutil`。
   属主不变,所以 0644 没有给任何非 root 调用方放权 —— 这正是 ROM 自己在游戏里
   把 governor 切到 schedutil 时用的同一权限(它的用户态也得能写)。
3. **`chmod` 买到的是写权,不是持久性**:vendor 之后会把 `walt` 写回来。一次观测
   是设好后约 15 分钟内被写回,而权限位仍停在本模块留下的 0644(即只重写值、
   不重新锁权限);同一状态下 60 秒监听内没有回退。所以回退是**事件驱动**而非持续
   对抗,写入者未确认(最大嫌疑 `scene-daemon`,它对每个 policy 的
   `scaling_max_freq` 持 fd,即 CHANGELOG 里 Batch 10-6 认定的那个 FAS 写入者,
   且它会自行重启),`sched.abk_governor_interval_sec=30` 因此按「一分钟内追上一次
   变化」而不是「跟写入者赛跑」来定。游戏是 vendor **也**会切成 schedutil 的状态,
   所以游戏期间变成三次读、零次写。

**实现**(companion v0.14.0 → v0.15.0,`module.conf` 保持 0.47.0 不动,按本仓库
「只有 companion 的批次只 bump `ksu/*/module.prop`」先例):

- `common.sh`:`abk_gov_wanted`(读 tunables,顺手 `tr -d '\r'`,见下)/
  `abk_gov_interval`(`abk_clamp_uint` 夹在 5..3600)/
  `abk_gov_policies`(glob,post-fs-data 阶段找不到东西时安全返回)/
  `abk_gov_set_one`(先查 `scaling_available_governors` 防拼错旋钮后每轮空写,
  写失败才 `chmod` 再写,**写完回读**)/
  `abk_gov_enforce`(打一行 `ok=N tot=N set=N bad=N [why:policyX=<原因>]`)/
  `abk_gov_state_line`(只读,给报告与 status 用)/
  `abk_gov_supervisor_main`(只在行变化时打日志;连续三轮**每个** policy 都被拒就
  停,而不是对着一个锁死的节点空转 —— 与 `abk_psi_supervisor_main` 同一条规则)。
- `tunables.conf`:`sched.abk_governor=schedutil` + `sched.abk_governor_interval_sec=30`;
  置空 = 完全不碰,ROM 自己的选择继续生效。
- `service.sh`:`--supervise-gov` 分支 + 只在配置了 governor 时才 `abk_spawn`
  (空键时连进程都不起)。`abk_apply_early_knobs()` 里 governor 先于 band 生效 ——
  band 以及 Batch 10-5/42 的 `abk_sf_owns()`/`abk_sc_owns()` 都只在 governor 是
  schedutil 时才动作,顺序反了就有一段「band 已武装但 governor 不理它」的窗口。
- `action.sh`:新命令 `action.sh governor`(立刻执行一次并打同一行结论),status 加
  「governor wanted / governor in force / governor supervisor」三行 —— 前者是意图、
  后两者是设备实况,两者的差就是要盯的东西。

**为什么不放松 SELinux。** 全程没有一条 `allow`,没有 `setenforce`,没有
`permissive`;`sepolicy.rule` 未动。chmod 的对象是 root 自己的节点属主位,
SELinux 的 label 一个没改。

**验证。**

- `tests/stable_5_15_test.py`:companion 段新增 22 条断言(机制必要性、chmod 只在
  写失败后到达、回读校验、setter 不写日志(它的 stdout 被 `$( )` 捕获,而 action.sh
  里 `ABK_STDOUT=1`)、enforcer 用退出状态报失败、supervisor 自停与"只在变化时
  打日志"、DVFS 报告只读不写、boot 阶段顺序、action.sh 三行、README 三要素)。
  顺带把 CRLF 断言从「硬编码的 `required` 清单」升级为**扫整个目录**:清单外的
  新文件原先不在那条断言覆盖范围内,等于可以带着 CRLF 静默上线;现在多一个文件就会
  同时被 CRLF、只读分区、SELinux 三道扫到。全套 **1292 项全绿**。
- `bash -n` 四个 shell 文件全过;CRLF 实测 0。
- **真机功能验证(在设备上直接跑改后的 `common.sh`/`action.sh`/`service.sh`,
  mksh)**:`abk_gov_set_one` 打过 `set`/`same`/`not offered by policy7`/`no node`
  四个分支;节点锁死时打 `unlocked+set`(chmod 分支);`abk_gov_enforce` 从全 walt
  打成 `ok=3 tot=3 set=3 bad=0`,再来一次 `ok=3 tot=3 set=0 bad=0`(幂等);
  `action.sh governor` 同一行;supervisor 实跑 5 轮(interval=5)只留 3 行日志
  (启动 + `set=3` + 变成 `set=0` 那次),pid 文件写的是 `$$`。结束时三个 policy
  均为 `schedutil`。

**测试期间自己制造的两次教训**(已修,均不影响交付物):① 一次 `sed in tunables.conf >
tunables.conf` 把配置文件清空,于是那轮看到 `want=none` —— 顺带证明空键分支正常;
② 两轮测试各泄漏一个 supervisor 进程,额外日志行来自它们(这正是 `service.sh` 的
`abk_spawn` 为什么要先 `pkill` 同名 supervisor),已按 pid 清干净。

**未验证。** ① **重启后是否仍然成立未测**:supervisor 会在每次开机重新 chmod +
写入,但真机重启未验证,本次未做;② 写入 walt 回退的那一方**未确认**,30 秒
间隔是推理值而非按实测节奏调的;③ **没有做性能 A/B**,不主张任何吞吐/功耗/温度数字 ——
 vendor 默认选 walt 自有其理由,本次只交付目标行为,不附带"这样更好"的结论;
④ 全局 schedutil 会让 Batch 10-5/42 的 payload 从"退让"变为"可能接管"
(`abk_report_dvfs_state()` 的 `_rs_foreign` 不再置位),这是预期的耦合,但这条链
本身没有单独测过。


### 重启后复测:governor 侧闭环,band 侧发现 95% 从未生效

重启后实测(vermeer / 5.15.216,uptime 3672s):暂存的 v0.15.0 已生效(live
`service.sh` 3695 字节、`update` 目录消失),开机日志
`gov: want=schedutil policy0=schedutil ...` 三个 policy 全在 schedutil;
`--supervise-gov` supervisor 存活(pid 文件写的是 `$$`),且**抓到了回退事件本尊**
—— 开机第 34 秒 `gov: ok=3 tot=3 set=3 bad=0`,即 vendor 把 walt 写回来、下一轮
30 秒内被改回去;此后一小时零回退、日志不再增长(这就是"只在变化时打日志"的设计)。

**但 band 没有像预期那样开始工作**:换到 schedutil 之后三个 policy 的窗口确实是开的
(policy3 是 614400..2592000),`abk_sc_capped` 却仍是 `0x89`。逐簇按 gate 重算发现
真因不在 governor,而在 vendor 的钉子 —— 它把 `scaling_max_freq` 压在
**cpuinfo.max_freq 的 92-94%**(1900800/2016000、2592000/2803200、2956800/3187200),
而 `cap_pct=95` 换算出的 cap 高于这三个钉子,`abk_sc_owns()` 的
`cap >= policy->max` 每次都拒绝:**95% 这个值从落地起一次都没有钳过**,`0x89` 是
残留(与 Batch 42 交付时记录的残留缺陷同一回事,只是当时归因于游戏时的 min==max,
现在看到稳态下是同一条路径)。

**据此把 cap_pct 95 → 90**(floor 仍 85,band 收窄到 5 个点,即仓库单测允许的最小
间隔):90% 换算为 1814400 / 2522880 / 2868480,三个都低于 vendor 的钉子,gate 得以
通过。`tunables.conf` 注释、README 行、以及"band 不等式"那款断言同步改为 90,并在
注释里写清"cap_pct 若高于 vendor 钉子就是 armed 但从不执行",供下次排查直接用。
**这一改的生效性尚未复测** —— 打包刷入重启后的验证见下次记录。

<a id="batch-51b"></a>

## Stage 2b(伴生模块接管启动触发,v0.55.0,组数不变)

主题:**把"谁在启动瞬间写 UID"接到伴生模块,iorapd 的控制面职责就此全部
有着落**。设计分两层,沿本仓库"内核管机制、伴生管策略"的分工:

**内核侧(v0.55.0,`bg_launch_prefetch` 组内小改)**:记录表 96 → 512 槽
(~370 KB bss,零页惰性分配),逐出策略环形 → **LRU**(记录加 `touch` 戳,
逐出扫最旧)。动因是真机测量:环形逐出下,任何应用的记录都会被后续应用的
采集冲掉,批量测试里 kicks=0 的全部是"非最近采集"的应用;LRU + 下述
"一代一记"策略让热应用的记录跨应用存活。

**伴生侧(companion v0.20.0,`ksu/abk_runtime_tunables/iorap-watch.sh`,新 supervisor;伴生走自己的版本线,v0.20.0 在 Batch 48 回滚后重新落地)**:
触发源是 **/proc 轮询**——这台 ROM 没有 per-launch 的 logcat 信号(主缓冲
无 `START u0`、events 缓冲无 `am_start`,MIUI 关掉了,均实测),而内核记录
表按 UID 键控,连包名都不用解析。每 ~300 ms 用 `comm` 做 pid 差集(C 工具,
O(n log n)),新 pid 的 UID ≥ `iorap.min_uid` 时触发:**先 kick**(把该 UID
上一代的记录页在本次启动还在孵化时拉回页缓存)——**仅当该 UID 超过
`iorap.record_cool_min`(默认 360 分钟)才重开采集窗**。冷却由 state 目录的
`kick.<uid>`/`rec.<uid>` 戳文件承载,另有 per-uid kick 冷却(60 s,同应用
孵化爆发计一次)与全局间隔(2 s,桌面点一堆应用时逐个排队)。

**经济学是整个设计的要点**:一次冷启动触碰 ~600 个文件而表只有 512 槽,
"每次启动都重新采集"必然自我冲刷(实测 kicks=0);原设计里内核只当活动
会话记录器、记录存储在 daemon 磁盘上——本地重构等价物就是"一代一记、
平时只 kick",kick-only 的启动完全不碰表,热应用的记录因此能活到下次启动。
配置键 `iorap.watch/min_uid/record_cool_min/kick_cool_sec/global_gap_sec`
进 `abk_known_keys` 与模块 README;`service.sh` 的 spawn 以
`abk_lp_enable` 是否存在为门(旧内核上 watcher 记日志后自然退出),不与
`ABK_515_KSU_MODULE=0` 冲突。

**共享文件去重(r4 真机复验的补充修正)**:LRU + 512 槽刷入后跨应用
保留仍不成立——一次冷启动 ~600 条记录 > 512 槽,任何后启动应用的采集都会
把先启动应用的记录冲出表(计算器二次启动 kicks=0 实证)。补跨 UID 共享
文件去重:framework jar/lib/apex 被每个应用触碰,只由第一个采集到它们的
应用记录一次,其他 UID 命中同 `(dev, ino, mtime)` 即跳过;文件真更新时
mtime 变化自然失效、由下一个启动的应用重新记录。单次启动的采集量从
~600 掉到应用自有文件的量级,512 槽即可容纳多个应用的一代记录。

**map_pages 路径修复与重应用 A/B(r7)**:重应用(QQ/微信/网易云)代码主要
经 mmap 缺页(map_pages 钩子)载入,而 r6 的 map_pages 采集未记路径,
pre-launch kick 的 `filp_open()` 因此无目标——QQ 实测 `prefetched=0`。修复:
map_pages 钩子也记录路径(调用点在 `pte_unmap_unlock()` 后、进程上下文、
`d_path` 不睡眠)。r7 复验:QQ `prefetched=4246` 页(~17 MB)、微信 2713、
网易云 705——机制完全打通。但端到端冷启动耗时差值全部落在噪声内
(-5~-54 ms,±1-2%):本机存储是 UFS(`rotational=0`),把启动期零散缺页
折叠成批量预读省下的 IO 等待,在重应用冷启动的大头(zygote fork/ART
类加载/应用自身初始化)面前可忽略。机制正确性已验;单论页缓存预取、单论
本机 UFS,不主张冷启动提速,收益需更慢存储或 IO-bound 场景才显现。

**跨应用保留的最终收口(r4→r5→r6 真机迭代)**:LRU + 512 槽 + 共享文件
去重三者齐备后,跨应用保留**仍然失败**(A 采集→启动 B/C/D→A 二次 kick
`prefetched=0`)。隔离测试(kick 紧跟 A 采集、中间不启动别的 app)命中
`prefetched=213`,证明 kick/去重/LRU 机制全对——纯粹是容量:一次冷启动
采 ~478-609 条,去重已把 B/C/D 各自从 ~600 压到 ~140(去重确在生效),但
三个加起来仍 ~900 > 512 槽,A 的记录被 LRU 挤出。槽数 512 → **4096**
(~2.9 MB bss,16G 机型可接受)后 r6 复验**通过**:A 采集 478 条、启动
B/C/D 到 901 条、A 的 kick 命中 `prefetched_delta=980`。这坐实了"内核管
容量、伴生管触发"的分工——watcher 的一代一记策略把采集频率压到最低,
但表容量才是跨应用存活的硬门槛。

**真机验证**:r3c 上以独立目录先行跑通全链**真机验证**:r3c 上以独立目录先行跑通全链——手动点开备忘录,watcher
300 ms 内自动 `record+kick`(records +90);65 s 后二次启动走 kick-only
路径(kicks +3、records 纹丝不动、无 record 日志);期间一个后台自发进程
(uid 10182)也被自动捕获。LRU 的跨应用保留待 r4(512 槽)刷入后复验。

<a id="batch-51"></a>

## Batch 51(iorap2 采集/预取内核侧重建 Stage 2,v0.54.0,core 72 → 73 组)

主题:**把 `iorap2.ko` 的 collect/compile/preread 半边在内核态重建为
`bg_launch_prefetch`,不移植 iorapd 握手协议本身**。上游的原型是
`mi_lb_pagecache_collect`(经 `/dev/iorap` ioctl 由 iorapd 指挥:按 UID 开
record session、喂 UID 表、读回记录)与 `mi_lb_ioctl`;本组把"指挥"换成
module_param 写入口,把"读回记录"换成内核自己回放,采集与预读原语照搬:

- **采集**:写 UID 到 `/sys/module/filemap/parameters/abk_lp_record_uid` 打开
  一个 `abk_lp_record_ms`(默认 4000)的窗口;窗口内
  `android_vh_filemap_read`(进程上下文,经 `d_path()` 记录路径)与
  `android_vh_filemap_map_pages`(调用点在 `pte_unmap_unlock()` 之后,仅置位)
  把该 UID 进程触碰的页记进按 `(dev, ino, mtime_sec, uid)` 键控的内联
  4096 页位图。32 个静态槽(~23 KB bss,逐出 = 环形覆盖),**任何缺页路径上
  零分配、记录里零内核指针——不可能 UAF**;mtime 变化即自然失效。
- **回放(at-fault)**:应用下次启动时(年轻任务,`nvcsw < abk_lp_young_max`,
  默认 99)触到已记录 inode,经 `android_vh_should_fault_around` 的第二
  handler(以及 `filemap_read` handler)把位图区间用
  `page_cache_sync_readahead()` 打回页缓存,每记录一个冷却期(2×record_ms)
  限频,单轮预算 `abk_lp_replay_kb`(默认 2 MB)。此路径运行在应用自己的
  fault 上下文,不需要任何应用本来就没有的权限。
- **预取(pre-launch)**:写 UID 到 `abk_lp_prefetch_uid` 触发 workqueue,对
  该 UID 每条含路径记录 `filp_open()` 后核验 inode 键一致再按
  `abk_lp_kick_kb`(默认 16 MB)预读。**best-effort**:内核域(`u:r:kernel:s0`)
  对 `/data` 路径可能被 SELinux 拒绝——被拒时静默跳过,不影响 at-fault 回放。

**纪律与形态**:纯追加于 Stage 1 载荷尾部(`fs_initcall(abk_bg_ra_tune_init);`
+ `#endif` 作锚),不改 Stage 1 任何文本(trap 5);对
`android_vh_should_fault_around` 注册的是**第二个** handler(tracepoint 多
探针语义),同一个文件里两组互不编辑。`abk_lp_young_max` 是独立旋钮而非
引用 Stage 1 的 `abk_bg_ra_nvcsw_min`——后者声明在 `#ifdef CONFIG_CPUSETS`
内,跨门引用会踩 trap 7。调用点上下文逐一核验:`filemap_read` 的 hook 在
`cond_resched()` 之前的进程上下文;`filemap_map_pages` 的 hook 在
`pte_unmap_unlock()` 之后;`should_fault_around` 的 hook 在
`mm/memory.c:do_read_fault()` 开头、无自旋锁。`implementation_audit.py` 新增
`core:bg_launch_prefetch` 表项 15 条针脚(三次 register_trace_、mtime 键核验
两处、回放门、`page_cache_sync_readahead`、`filp_open`/`schedule_work`/
`d_path`、两处 module_param 同名行、两处 module_param_call)。

**r3 真机硬复位与回放上下文重构**(关键事故记录):r3b 上"开记录窗口 +
启动应用"在两次复现中**硬复位整机**——无 panic 文本、无 pstore、无 mtdoops,
trace_pipe 流显示 8 个 CPU 全部停在普通 syscall 中途同时消失(SoC 级硬复位,
非内核可打印故障)。活体二分定位:回放禁用(`abk_lp_young_max=0` 让年轻判定
恒假)时**采集路径完全稳定**(一次启动记录 597 个文件、2473 页,系统无恙);
崩溃只出现在"记录存在 + 回放开启"的启动序列,且死亡发生在 zygote fork 之前
的 MIUI pre-spawn 阶段(`mcd`/`mkdir`/`sed`/`pre_starting` 等以应用 uid 运行的
年轻 helper 读应用文件,恰好满足回放的全部触发条件)。根因未定位(硬复位无
现场可查),**处置是上下文重构而非带病运行**:`page_cache_sync_readahead()`
从 fault/read 钩子上下文发出的路径整体退到 `abk_lp_fault_replay` 旋钮之后
(默认 0,代码与计数保留供后续取证),受支持的回放路径改为 pre-launch
workqueue kick——`filp_open()` + 按位图区间预读在 kthreadd 上下文做,原语
相同、无缺页路径约束。另将表容量 32 → 96 槽(一次真实启动触碰 597 个
文件,32 槽在回放发生前就被环形逐出)。

**r3c 真机验证结果**(r3c 已永久刷入 boot_a):采集阶段单次冷启动记录
553-706 个文件、2526-3639 页;pre-launch kick 两次跨 app 验证
(kicks=5→7,`filp_open` 成功并按位图预取 74→79 页),`abk_lp_fault_replay`
默认 0 下三轮易失启动 + 5 轮 suspend/resume + 永久刷入后复验全部稳定。
kick 命中率受三重限制:96 槽环形表(一次启动触碰 ~600 文件,先触的
dex/apk 被逐出)、仅 read 路径采集的记录携带路径、内核域 SELinux 对
`/data` 的 `filp_open` 授权。机制链(采集→键核验→预取→统计)全通,
预取体量与端到端启动提速留待伴生模块接入后再测。

**已知边界**(不隐瞒):① 位图只覆盖每文件前 16 MB(4096 页),大 APK 的更
深偏移不进记录;② 路径截断到 160 B,超长路径的 pre-launch kick 会打开截断
后的路径——`filp_open` 可能失败(跳过)或命中别的文件(多做无害预读);
③ pre-launch kick 受 SELinux 支配,可能全程无效果(stats_kicks 只计
`filp_open` 成功数);④ at-fault 回放发生在应用首触之后,前置程度不如
iorapd 的"启动前 fadvise",收益口径是"把启动期串行缺页折叠成批量预读"。
真机验证数字见下。

**r3 构建抓到的编译错误**(值得留档):`abk_lp_prefetch_work()` 在
`static int abk_lp_prefetch_uid = -1;` 声明之前就读了它——因为两个 set 回调
与 `module_param_call` 行刻意排在文件尾,而 backing int 的声明原本跟在它们
旁边。clang 对"先使用后声明"的恢复没有报 undeclared identifier,而是把该
标识符对齐到同作用域里类型最接近的实体(`abk_lp_prefetch_work` 自身的
函数类型),产出三条指向 `READ_ONCE` 宏内部的误导性错误
(`invalid lvalue in asm input for constraint 'Q'` / `'volatile' qualifier
on function type` / `incompatible pointer to integer`),grep 诊断一度被引向
宏展开。修法是把两个 backing int 的声明上移到表定义旁、`module_param_call`
留在原地(宏只需要变量在展开点之前可见)。与 AGENTS.md trap 6 同类:凡是新
引入 C 的组,本地文本门禁证明不了符号时序,只有编译能。

<a id="batch-50"></a>

## Batch 50(iorap2 后台预读抑制 Stage 1,v0.53.0,core 71 → 72 组)

主题:**把小米 launch-boost 模块 `iorap2.ko`("mi_lb_*" 家族,driver v3.0.0,modko
反编译件)六条 vendor hook 里不依赖用户态契约的常驻半边,转写成新 C 落地为
`bg_readahead_tune`**。这是 iorap2 移植评估(见本轮排查记录)分出的 Stage 1:
策略的另一半——collect/compile/preread——依赖 `/dev/iorap` ioctl 与 iorapd
守护进程的 V2/V3 握手协议,属 Stage 2 候选;Stage 1 的四条 hook 纯内核态、
无用户态契约,单独成立。

**取证链**(全部实证,非推断):
- 设备(vermeer,`5.15.220-20261009-Batch51`)上无 iorap2.ko:`/dev/iorap`
  不存在、`/proc/modules` 无 iorap、`/proc/kallsyms` 无 `mi_lb` 符号、五个模块
  目录无 `*iorap*.ko`。原厂 ko 是 android14-5.15 KMI 编的,二进制直载不可行。
- ROM 里的用户态链条活着但被门控关闭:`/system_ext/bin/iorapd`(69 KB,无
  perfetto 字符串,引 `/dev/iorap_dev` 与 `/proc/iorap_node/collect`,AIDL
  `aidl.xiaomi.launch_boost.readahead`)手动拉起后立即 `exit(1)`、init 循环重试,
  全程零内核报错——静默打开失败;开机启动由 `persist.sys.stability.PrereadEnable`
  门控(该设备为 `false`)。框架侧 `IorapForwardingService` 在 miui-services.jar。
- 本树上 4 个抑制 hook 全部在位:调用点 `mm/filemap.c:3023`(tune_mmap_readaround)、
  `mm/filemap.c:3047`(do_async_mmap_readahead)、`mm/readahead.c:466`
  (ra_tuning_max_page)、`mm/memory.c:4558`(should_fault_around);设备 kallsyms
  同时确认 4 个 `__tracepoint_android_vh_*` 符号。
- cgroup 判定 substrate:真机 cpuset 挂 **v1** `/dev/cpuset`(mountinfo
  `cpuset_v2_mode`),含字面 `background` 目录;cgroup v2 `/sys/fs/cgroup/apps/
  uid_X/pid_Y` 层级无命名子组——所以上游比对的对象就是 v1 cpuset 组名,
  `task_css(current, cpuset_cgrp_id)->cgroup->kn->name` 的比对本设备必然生效。

**四个 handler 的语义**(自反编译寄存器映射逐一还原,与树内调用点默认值对照):
| hook | 上游函数 | 行为 |
|---|---|---|
| `android_vh_should_fault_around` | `should_skip_fault_around` | `*should_around = false`,整段跳过 fault-around |
| `android_vh_do_async_mmap_readahead` | `mi_lb_skip_async_mmap_readahead` | `*skip = true`,跳过 async mmap readahead |
| `android_vh_ra_tuning_max_page` | `adjust_readahead` | `*max_page = min(*max_page, ra_pages>>1)`,ondemand 窗口上限减半 |
| `android_vh_tune_mmap_readaround` | `adjust_readaround` | start `pgoff-ra/4`、size `ra/2`、async `ra/8`(默认是 `-ra/2`/`ra`/`ra/4`) |

共享判定条件与上游逐条对应:全局开关(上游 `g_skip_background_readahead_enable`,
本移植为 `abk_bg_ra_suppress`,默认 1)、cpuset 组名 `"background"`
(`strncmp`,长度 11)、年龄阈值 `nvcsw > 99`(`current->nvcsw`,年轻任务豁免——
启动突发正是预读机制该前置加载的 IO,不能掐)。上游 per-UID 豁免表(≤128 项,
由 iorapd 经 ioctl 喂入)**有意不移植**,理由如上。

**KMI/形态**:纯追加——static 函数 + 一个 `fs_initcall` 注册四个 handler +
两个 `module_param()` 同名形式(`/sys/module/filemap/parameters/abk_bg_ra_{
suppress,nvcsw_min}`,0644,运行时可翻转供真机 A/B),无 struct 变更、无导出、
无 KABI 槽位。`#ifdef CONFIG_CPUSETS` 包住整个载荷(`cpuset_cgrp_id` 是被该
门控的枚举值,AGENTS.md trap 7),`implementation_audit.py` 的
`CONFIG_GATED_REFERENCES` 新增 `mm/filemap.c` 表项机械强制这条纪律。
`module_param(NAME, ...)` 两处同名形式进 `REQUIRED_CONTENT`(trap 6 的
Batch-12 教训)。**r1 易失启动的真机修正**:`core_param()` 会剥掉模块前缀,
两个旋钮被埋进 `/sys/module/kernel/parameters/`(kallsyms 22 个 `abk_bg_ra_*`
符号证明载荷本身编进并运行,param 目录缺失暴露了这一点);改回
`module_param` 同名形式后参数才落在 README 承诺的 `filemap` 目录下。
`REQUIRED_CONTENT` 共 15 条针脚:
4 个 register_trace_ 调用、cgroup/年龄判定原文、两个 module_param 行、
4 个 handler 行为行(`*should_around = false` / `*skip = true` /
`ractl->ra->ra_pages >> 1` / `start = max_t(long, 0, pgoff - ra_pages/4)`)。

**r2 真机 A/B 结果**(vermeer,易失引导,`abk_bg_ra_suppress` 旋钮翻转,交替
顺序 0/1/0/1 消除顺序效应,`drop_caches` 起测):后台 IO 体量(60 s 窗口,dd
顺序读 + 无 libc 静态 arm64 稀疏 mmap 探针混合负载,`nvcsw_min=0` 使探针
不豁免)——suppress=0 两轮 5.9/6.6 GB,suppress=1 两轮 4.2/4.0 GB,**后台
IO 体量稳定下降 ~35%**;`nvcsw_min=99`(默认)时读数回到未抑制水平,年轻
豁免门行为级确认。默认配置下 4 app × 5 轮冷启动中位数两侧相等(微信
2957→2864 ms 等),启动不受抑制影响。8 轮 suspend/resume + 600 s 后台 IO
soak 窗口内 dmesg 零告警(开机 ≤3.3 s 的 6 条 spmi/page_alloc WARNING 为
vendor 探测期非确定噪声:仅差 param 注册方式的两个内核开机分别 0/6 条)。
dd 顺序读路径单测(-4%/噪声级)符合机制预期:顺序读者的数据本身必然读,
抑制只省读窗口过冲——只有稀疏 mmap 读才显著受益,这正是后台应用访问
dex/so 的模式。完整记录见 `research/b50_b51_device_20261011/REPORT.md`。

**已知差异与边界**(不隐瞒):① 无 UID 豁免意味着被采集优化的应用(Stage 2
若落地)在后台也会被抑制——上游靠豁免表避免这一点,Stage 2 落地时需把豁免
语义补回;② 收益只在页缓存真冷时兑现(重启后、久未打开的大应用),16 GB +
MGLRU 压缩触发频率;后台抑制的收益(前台页缓存/IO 带宽保护)是常驻的;③
未做设备 A/B,不主张任何提速数字——真机窗口待新内核刷入后跑。

**验证**:`py_compile`/`bash -n`/`stable_5_15_test.py`(发布版本触点同步
0.53.0)/`step_audit.py`(97 组、core 371 步、两遍幂等——数字与 Batch 49
记录的 371 相同不是巧合:那 371 是 re-key 前口径,含当时仍在审计集里的
`vmscan_tasks_rcu_qs` 单步;re-key 后 62 活跃组 370 步,加本组 1 步恰为 371,
本组的单步确在审计集内)/
`implementation_audit.py`(`bg_readahead_tune applied`,15 针脚全过)/
`smoke.sh`(两遍 + 回滚字节一致,含 `mm/filemap.c`)全绿;
`abk_stable_core.py --dry-run` 单组 `bg_readahead_tune: applied`。
本地构建:`/root/kci515` 模式 A(`--reseed --allow-dirty-template`,模块以路径
注入),**REBUILD_EXIT=0**,构建日志自证 97 组全落地(core 9 already_present +
63 applied 含本组,perf 8+16,display 1)且模块版本 0.53.0;编译即 trap-6 的
真门禁,四个 handler 的 hook 签名经编译器 + ThinLTO 验证。产物级核验:
`System.map` 含 22 个 `abk_bg_ra` 条目(四个 handler 及其 LTO 克隆名),
`Image` 内含 `abk_bg_ra_suppress`/`abk_bg_ra_nvcsw_min` 两个参数名字符串与
`__initstub__kmod_filemap__..._abk_bg_ra_tune_init` initcall 桩(参数与注册
都真实编入,不是死代码),构建 `.config` 给出 `CONFIG_CPUSETS=y`(门控开,
载荷为活代码),`config_gate_audit.py` 对该 `.config` 通过(仅已记录的
DARK_GATES,无本组新增)。

<a id="batch-85"></a>

## Batch 85（XR 构建档默认启用，v0.87.0，无新增组）

- 未设置 `SAIL_515_XR_ZRAM` 时，按原有 `=1` 档构建：编入 XR 分组回写、UMMS/mctrl 接口和 SmartCache，以及 XR 所需的内建 zram 和标准回写。`=0` 保留非 XR 构建。其他档位和伴生策略不变；主 swap 的 XR 仍需要 [ROM backing 初始化适配](docs/xr_system_perf_init_patch.md)。

<a id="batch-84"></a>

## Batch 84（HyperOS 系统 ABI 补齐与 SmartCache，v0.86.0，core 78 → 80 组）

- 从当前 ROM 的 `system_perf_init`、`miui-services.jar` 和 init 配置提取实际调用契约，确认应复用现有 `SmartCacheService`、`MiuiMemcgSwapService` 与 ExtM 初始化入口，不新增用户态 daemon。`system_perf_init` 实际读取 `persist.sys.umms=true`；伴侣 v0.28.0 同时持久化该开关、`persist.sys.umms.v2=true`、`persist.sys.xring_extm.enable=true` 和 `persist.miui.extm.enable=1`，仅在 SmartCache 节点存在时打开系统 MultiCache/SmartCache 属性。精确节点、格式和调用点见 [XR 系统 ABI](docs/xr_system_abi.md)。
- 补齐 `MiuiMemcgSwapService` 已读取的 `memory.mctrl.level/max/score/comp_ratio/wb_ratio/name`。字段按 CSS 序列存入 zram 侧 RCU 旁表，由 `sailboat_xr_policy_get/set` 与 `sailboat_xr_name_get/set` 访问，memcontrol 只保留 cftype 包装，不把私有 stats 结构暴露给回收核心，也不扩展公共 KMI。新增独立硬组 `xr_mctrl_policy` 与 `xr_memcg_move_charge`：前者只在 XR Batch 83 输出上追加字段、访问器和 cftype，旧 XR83 树不会被组级 `already_present` 探针跳过；后者在持有 PTE 锁时通过活跃 swap 引用定位 zram，无需 zram IDR mutex 或 init_lock；先准备目标 XR 组，再提交 swap charge 和归属变更。目标分配失败时，原 charge 与 XR 归属均不变。
- 新增 `files/mm/smart_cache.c` 整体文件载荷和事务式 overlay，提供 `/sys/kernel/smart_cache/{enable,file,ratio,refault_distance,debug_log_enable}`。`file` 接受 `<fd>-<level>`，校验 fd、普通文件和级别 1–3，并用 RCU/xarray 旁表按 inode 索引策略。条目持有文件引用，固定 inode 和所在挂载；回收只读策略表，不注册页释放或 filemap 钩子；回收钩子位于 `trylock_page()` 和 lock-owner 标记之后、references/unmap/pageout 之前，保护页走 `keep_locked`，确保页面锁和 lock-owner 状态被正确清理。XR 档读取 `memory.mctrl.level`：level 3 始终避让，level 2 仅在空闲页低于 high watermark 合计时避让。`enable` 默认关闭；`ratio` 和 `refault_distance` 当前只是系统兼容读写，不宣称复刻原厂比例或 refault 距离策略。overlay 同时检查 `include/trace/hooks/vmscan.h`，仅在基线缺少声明时才向 `mm.h` 补声明，避免重复 tracepoint。
- SmartCache overlay 在 core preflight 验证全部锚点，应用时写入 Kconfig、Kbuild、vendor hook 声明/导出和 vmscan 调用点；新文件的 `.abk-orig` 使用 `sailboat_smart_cache` sentinel，rollback 删除载荷并恢复所有被改文件。扩展 mctrl、move_charge 和 SmartCache 的主机夹具、内容审计、step/smoke/rollback 覆盖。WSL/Clang 单元套件通过 1747 项检查；参考树 step audit、implementation audit、默认/XR smoke 均通过；本地 5.15 受影响对象编译和 config gate audit 通过。CNB 完整 ARM64 CFI/LTO（ThinLTO）构建通过：`cnb-tt4-1k8ptu39e`，release `local-48730a587d08`，构建提交 `8ac4339e`；产物 SHA-256 已核对，AnyKernel3 内伴侣为 v0.28.0。
- 交付 [XR controller](tools/xr_zram_controller.sh) 与 [`system_perf_init` 补丁说明](docs/xr_system_perf_init_patch.md)：复用安全 provisioning helper，保持 attach → `zgroup_enable=1` → disksize → mkswap → swapon → `umrenable=1` 顺序，失败时只在 reset 确认排空后发布 `fallback`，loop 已由 helper 设置 autoclear，无需再次 detach；helper 成功后的 `zgroup_enable`/backing 校验失败也进入同一 cleanup。ROM 源码未提供，原厂自动初始化仍未接通。NodeCache 无当前调用证据，继续延期；XRing 硬件后端明确排除。功能边界与待验收项见 [XR 分组回写](docs/xr_zram.md) 和 [套件核查](docs/survey_xr_memory_suite.md)。

<a id="batch-83"></a>

## Batch 83（原厂 HyperOS 三项移植的默认配置，v0.85.0，无新增组）

IORAP2 在支持的 `android13-5.15` core 注入中默认内建；`ABK_515_IORAP2=n` 关闭，`m` 保留为匹配内核的测试档。伴生模块 v0.27.0 默认开启 `iorap.native.enable`，在核对 vermeer、版本、设备节点和 ROM 标签后于 `post-fs-data` 尝试开启原厂 `PrereadEnable`；节点尚未就绪时不在早期回写开关，后续由 `service.sh` 复核。显式 `0` 与已有原厂开关回滚规则保留。旧式与 V3 预读协议不变。

UnfairMemory 原本就随 core 移植，场景仍由 ROM 下发；动态预读原本就默认内建，伴生 `enable` 和 `fault_around` 节点权限修复也已默认开启，不替 ROM 写入 UID 列表。

<a id="batch-83-xr"></a>

## XR Batch 83（HyperOS XR 分组回写实验档，v0.85.0，core 77 → 78 组）

- `SAIL_515_XR_ZRAM=1` 启用可选的 `zgroup_enable` 与 memcg v1 `xswapd` 控制。按实际 swap 页的 memcg 跟踪槽位；按组复用批量写回，并用带引用的读盘快照把压缩对象搬回 zsmalloc。普通版本保留原有换页与压缩策略。
- 原厂裸块/FIEMAP ioctl 不接入；ROM provisioning 适配改用 FS 管理的专用文件及受限 loop，旧 `perfinit.conf` 与 UMMS 接口保留。启用与回滚顺序、ABI 实现范围和设备验收见 [XR 分组回写](docs/xr_zram.md)。vermeer XR83 在独立 zram1 上通过双 memcg 实际回写、预读、按需换入、4 KiB 配额和 8 MiB 内容校验；XR85 复测同样通过，并新增 UMMS 统计、停止位、后台独立写回、fault 分离和二次压缩拒绝验收。测试 backing 使用现有 `extm_data_file` 标签，SELinux 保持 Enforcing。原厂自动初始化尚未接通。XR85 独立负载 12 轮 A/B 中，提前按组预读将 4 MiB 匿名区前台访问中位数从 128.36 ms 降至 10.61 ms；含预读中位数为 95.76 ms。未测应用冷启动或整机收益。
- 后续补齐真实 `memory.mctrl.stat` 六字段与 `memory.xswapd.stop_swap` one-shot 取消位图；按 CSS 序列维护 RCU 统计旁表，同值页计入 zram 逻辑页，提交回写/恢复才转移页数，按需读与预读分开计 fault。provisioning 改用预先创建、root:root 0700 的 `/data/vendor/sailboat_xr_extm`，保留原 `/data/extm` 权限，并要求新文件已有 `extm_data_file` 标签；reset 未确认完成时返回 2，禁止隐式 RAM-only 回退。XR85 真机验证六字段格式、停止位 1/2/3、预读不计 fault、按需读增加 1011–1025 次 fault，以及同步/异步二次压缩拒绝。
- 增加默认关闭的 `xswapd.enable` / `interval` / `budget` 延迟工作后台档，独立于 `umrenable`。低 watermark 时整轮跳过；按组可回收匿名页达到预算且没有新增 demand fault 时，执行有页数上限的定向回收和同步分组回写。它不是原厂 score、动态水位或后台 swapin 策略的复刻，也不能与原厂 daemon 并存；SmartCache、NodeCache 和 XRing 硬件仍未实现。XR85 真机确认 `umrenable=0` 时后台独立写回 256 页；低 watermark 避让和长时间资源曲线尚未验证。
- XR 所有权优先于 ABK 二次压缩：同步/异步重压缩入口及底层 `zram_recompress()` 在 XR 设备上返回 `-EOPNOTSUPP`，普通设备不受影响；异步已排队任务同样被底层拒绝。三处保护通过锚点、内容、回滚和三档 ARM64 编译。修正单元测试的只读分区正则，避免把 `/data/vendor` 误判为只读 `/vendor`。provisioning 同时发布带 `boot_id` 的 `owner` 状态：成功为 `xr`，只有未附着或 reset 确认排空才写 `fallback`，供伴侣执行同启动周期的显式回退接管。剩余组件的样本函数、5.15 生命周期差异和独立验收门槛见 [XR 内存套件核查](docs/survey_xr_memory_suite.md)。

- 新增普通回写与 XR 分组回写的隔离 A/B 基准：[trial](../tests/xr_zram_ab_trial.sh)、[worker](../tests/xr_zram_ab_worker.c)、[runner](../tests/xr_zram_ab_bench.sh) 和 [report](../tests/xr_zram_ab_report.py)。同一 XR85 内核、相同 disksize/backing/lz4kd，两组各 2 MiB，测量前后清页缓存；普通模式使用 `idle=all` + `writeback=idle`，XR 使用分组同步 `swapout=100 1`。12/12 对页数匹配，XR 回写中位数 244.251 ms 对普通 360.584 ms，总耗时 340.902 ms 对 437.645 ms，回写与总耗时均 12/12 配对更快；按需访问普通模式 7/12 更快。测试检查 zram0 使用量变化、zram1 `mem_limit` 和残留页，失败时不强拆 backing。该结果只覆盖隔离冷缓存负载，不代表应用或整机收益。

<a id="batch-82"></a>

## Batch 82（HyperOS iorap2 双预读 ABI，v0.84.0，无新增组）

vermeer `OS3.0.307.0.WNKCNXM` 冷启动哔哩哔哩时，原厂 `iorapd` 的 `GET_SIZE` 返回成功，但 daemon 从 `0x108` 读到 0；只读探针确认测试内核将 48,568 字节写到 `0x110`。这版 daemon 因此不发 `GET_RECORD`。旧式记录的文件数 / 首条目在 `0x108` / `0x118`，文件 mtime 按 64 位秒比较；仅补写长度不足以恢复预读。

同一个设备节点按 `GET_SIZE` 的请求布局识别格式，并把格式和 generation 绑定到当前文件描述符。旧式查询返回顺序位图；V3 查询继续使用原有顺序位图或 real-timing 记录，V3 版本号、权限与采集命令不变。V3 顺序记录复用同一份页位图；V3 real-timing 记录为旧客户端另存有界的顺序位图，旧格式分配失败不丢弃 V3。Dex/Render 的 TID 采集报错与预读查询是独立问题，本批不改采集规则。

`.226` 的 1,730 项单测、锚点、内容、回滚和配置审计通过；ARM64 `iorap2.o` 编译通过。主机模拟覆盖两种 V3 输出、旧式两文件位图与 64 位 mtime、精确长度和代际拒绝。`5.15.226-Sailboat-20261201-iorapdual` 已在 vermeer OS3.0.307 启动：桌面首次冷启动哔哩哔哩生成记录；第二次冷启动原厂 `iorapd` 的 `GET_SIZE` 与 `GET_RECORD` 均成功，跟踪到 414 次返回成功的 `fadvise64`，`served` 从 0 增至 1。该调用数不代表物理读盘量或启动提速；OS4 真机回归待验。

<a id="batch-82-xr"></a>

## XR Batch 82（HyperOS zram 统计与原厂所有权，v0.84.0，core 76 → 77 组）

- 4 KiB zram 添加只读 `comp_size_stats`。按 6.18 `xr_zram` 的四个长度分桶在软件压缩成功后、整页存放判定之前累计，`total` 为四档之和，随 reset 清零；不改变算法或 I/O。伴侣检测到原厂 `zgroup_enable` 节点即让行，不等待其变为 `1`，避免与原厂配置竞争。
- 伴侣 v0.27.0 在 HyperOS 安装及早期启动核对并持久启用 `persist.sys.xring_extm.enable=true`、`persist.sys.umms.v2=true`、`persist.miui.extm.enable=1`。回写配置档改用 `SAIL_515_DEFCONFIG_ROM`；仅新变量不存在时回读旧变量。
- 此批不提供 XR 回写 ioctl 或 `memory.xswapd.*`。此 ROM 的 `system_perf_init` 向 XR ioctl 传递 `/data` 底层块设备和 FIEMAP 区间，但 ioctl 未传入文件引用；原厂失败分支还可删除文件而不撤销已安装的区间。在没有可验证的独占后备存储或文件生命周期协议前，不接受此映射，不宣告 XR 回写就绪。
- 固定 `.226` 基线通过单测、锚点、内容、回滚及配置审计。Clang 17 编译内建 `zram_drv.o`，回写开关 `n/y` 均通过（未开启 LTO/CFI）；未刷机，也未验证伴侣的真机冷启动持久化。

<a id="batch-81"></a>

## Batch 81（HyperOS 原厂 dynamic_readahead，v0.83.0，core 78 → 76 组）

- 证据：[MiCode dijun-v-oss](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/blob/dijun-v-oss/xiaomi-modules/mi_dynamic_readahead/dynamic_readahead.c) 的 OPLUS/Xiaomi 实现只有两个低内存预读回调和 `enable`；6.18/Android 17 模块另有按 UID 的 `fault_around` 及 large-folio 绕过逻辑。HyperOS `miui-services.jar` 的 `DisableFaultAroundPolicy` 确实写旧路径，目标 `.226` 的原实现未提供它。
- 同一 Kbuild 名 `dynamic_readahead` 对应 `SAIL_515_DYNAMIC_READAHEAD=n|m|y`，发布默认设为 `y`，`n` 只作诊断关闭。复用 `.226` 的三个现成 hook，不增加缺少底层行为的 large-folio 接口。水位遍历放在内核侧，`m` 只导出一个窄查询；注册失败或卸载会注销并同步。后台精确匹配，保留 5.15 适配的实时任务排除和水位刷新。
- 删除 Batch 9-1、Batch 74 与旧 companion 写端；Batch 73 的后台前缀判定保持独立。原厂 `0660` 名单按 `uid % 10000` 的 512 位协议处理，保留其它 probe 的否决。伴生 v0.26.0 只重断言原厂 `enable`，不伪造 Android 属性、不触碰 ROM 的 UID 名单。[接口、编译和真机门槛](docs/dynamic_readahead.md)。

- 真机：内置 `y` 档已启动，`enable` 和原厂 UID ABI 可用，旧节点消失。本机原厂云控库无 `DisableScenarioCode`。重启读取一次合规的本地包名后，`system_server` 记录 `updateParam type: 1817`，但节点 `open` 返回 `EACCES`；原厂 init 的 `chown` 被 SELinux 拒绝，属主保持 `root:root 0660`。针对该节点的 [ROM 策略片段](docs/dynamic_readahead_fault_around.cil) 尚未部署。

<a id="batch-80"></a>

## Batch 80（HyperOS 原厂 UnfairMemory 场景，v0.82.0，core 77 → 78 组）

`mi_unfairmem` 补齐 `/proc/mi_mem_engine/{scene_tid,sf_pid}`。vermeer `OS4.0.3.0.XNKCNXM` 的 `system_server` 在 `persist.sys.miui.unfairMemory.enable=true` 时确实写入场景 1/2 和退出指令 `0 0 0`；移植前在 5.15.226 上观测到 27 次 `-ENOENT`。原厂 init 已配置 SurfaceFlinger 启动时的 `writepid`、节点权限及 `proc_mi_mem` 标签。保留原厂写端和唯一开关，不新增守护进程、Kconfig 或运行时开关。不接管同一框架经 `vendor.watermark_scale_factor` 控制的全局水位。

lhasa `OS4.0.21.0.XPNCNXM` 的 6.18.21 `unfairmem.ko` 的 ELF 重定位显示场景号、五槽 TID 名单和 `sf_pid` 相互独立。场景 1/2 命中当前线程才将本次分配水位降至原值的 `3/4`、跳过当前 slab shrink 调用；遇首个零停止，SurfaceFlinger 仅在场景写入时进入第五槽，不填补前四槽中的空位。5.15 复用 `android_vh_get_page_wmark` 和 `android_vh_shrink_slab_bypass`，用持引用的 PID 和 RCU 快照防止线程 ID 复用与部分更新。输入验证在发布之前完成，拒绝越界或畸形输入而不修改旧状态；非活动场景不分配快照，内存压力下也能关闭。`scene_tid` 读回可保留上一活动场景的数字名单，但关闭后不再持有名单引用、不产生效果。真机是否命中两个回调需要启动验证内核；此前真机日志仅证明原厂写端。

本地验证覆盖 Python / shell 语法、1761 项单测、`.226` 的 `step_audit`、`implementation_audit` 与 `smoke` 字节级回滚。`tests/unfairmem_policy_test.py` 从 registry 提取实际策略 C 代码，在宿主机带 ASan/UBSan 检查输入、并发场景/SF 更新、PID 复用、回调输出和内存不足时的退出指令。固定 `.226` 基线应用完整 core 后，ARM64 GKI `mm/vmscan.o` 编译通过（Full LTO / CFI、vendor hooks 和 procfs 均开启），对象中确认两个回调、两个写端及 initcall 实现；生成 `.config` 的 `config_gate_audit` 通过。此处未链接或打包整内核，也未启动 K70 验证镜像。

<a id="batch-79"></a>

## Batch 79（HyperOS 原厂 iorap2 V3，v0.81.0，core 79 → 77 组）

驱动从 `/dev/iorap_dev` 接收框架的采集、结束和失效命令；`/proc/iorap_node/collect` 提供 V3 版本。驱动产出顺序位图或按时间排列的页范围，原装 `iorapd` 取回记录并自行发起预读。内核不打开请求用户给出的路径，不接管预读。`ABK_515_IORAP2=m` 用于匹配内核的独立模块验证；`=y` 以内建形式交付，默认不启用。两者复用 `.226` 已导出的 filemap vendor hooks，不改内核结构布局。

移除独立 `bg_launch_prefetch`、不参与原厂 V3 事务的独立 `bg_readahead_tune` 以及 companion 的 `/proc` watcher。`iorap.native.enable=1` 在匹配设备上按原厂 SELinux 标签和 V3 节点确认就绪后设置 `persist.sys.stability.PrereadEnable`；不改 ROM 文件，也不改无证据表明被此版 daemon 读取的 AOSP `device_config` 键。切回旧内核需先恢复该属性，再更换内核。

V3 字段偏移、`m` / `y` 源码注入幂等及 `.226` 配置审计通过。`5.15.226-Sailboat-2026112901` 的签名模块在 Enforcing 下正常加载。真机用合成文件分别验证顺序位图与 real-timing 区间，并确认 `CLEAR` 后查询不到旧记录。原装 daemon 的 UID 为 1000、GID 为 0，节点须由 UID 1000 所有；仅将节点分给 GID 1000 会报 `EACCES`。节点 `system:root 0600` 后原装 daemon 选择 `LbReadaheadV3` 并注册 Binder，未改 SELinux 策略。一次性开机模块使驱动约在开机第 5 秒就绪。原装框架处理桌面启动时，daemon 在多例中以 V3 执行顺序预读；定向采集累计 17 条成功日志，驱动计数 `starts/records/served` 从 `25/15/2` 到 `56/25/20`。计数与 `fadvise` 日志不等于物理读盘量或端到端提速。原厂在无活跃采集会话时接受 STOP 为成功空操作；内建版遵循同一返回语义。内建产物 `5.15.226-Sailboat-2026112902` 已完成 CNB 构建：最终配置 `CONFIG_SAILBOAT_IORAP2=y`，ARM64 `Image` 含驱动实现，包内无独立 `iorap2.ko`，配置门禁通过。该内建版已在 Enforcing 的 vermeer 真机启动：最终内核配置为 `=y`、`/proc/modules` 无 `iorap2`，V3 两种合成记录与失效测试通过。伴生模块从 v0.24 升到 v0.25 后保留其余配置，启用 `iorap.native.enable=1` 并再次重启；节点自动以 `system:root 0600` 就绪，原装 `iorapd` 运行并注册 Binder，无需手动 `insmod` 或修权限。未改 ROM 文件或 KernelSU LKM。

内建版真机闭环：重启后原装 `iorapd` 自动就绪。桌面冷启动实际应用时，`IorapForwardingService` 发起预读，daemon 以 V3 顺序模式报告成功（128 个文件、28 MB、26 ms），随后 ActivityManager 创建应用进程。驱动 `served` 从 2 增至 3；同一应用仅回到前台时未触发预读。28 MB 是预读请求范围，26 ms 是预读阶段耗时，不是物理读盘量或应用启动提速。

<a id="batch-78"></a>

## Batch 78（5.15.226 参考树重证，v0.80.0，无新增组）

参考树固定到 `android13-5.15-lts` 的 `52f96c99c39e88251405a7b996c5a3a91c9b30a9`，Makefile `SUBLEVEL = 226`。矩阵仍只有一行；参考树脚本可按完整提交哈希取树，避免滚动分支在取文件期间换头。

- `pagealloc_cpuset_bailout`：上游把检查移入 `update_nodemasks_hier()`，在发布实际生效的 nodemask 前检查。识别新位置，保留其余锚点校验，不再对原始请求掩码重复检查。
- `release_sock_cond_resched`：上游仍按每 16 个 skb 调用 `cond_resched()`，但采用 `do … while (skb)`；识别该函数内的原生形状，保留原文。

实测首遍 core 70 applied / 9 already_present，perf 16 / 8，display 1 / 0；第二遍 104 组均为 `already_present`。Python / shell 语法、1748 项单测、`step_audit`、`implementation_audit`、`smoke`（含字节级回滚）通过。本批只更新审计基线与形状识别，不新增内核载荷；未做内核编译、配置产物审计或真机验证。

<a id="batch-77"></a>

## Batch 77(EEVDF 选择结果非空兜底,v0.79.0,无新增组)

目标:消除 5.15 `pick_next_task_fair()` 快路径把 `pick_next_entity()` 的返回值
直接交给 `group_cfs_rq()` 时的空指针风险。既往前述日志已把故障签名定位到该
快路径,但未证明选择器为何会返回 NULL。

形态:`pick_next_entity()` 的 `sched_feat(EEVDF)` 分支不再直接
`return abk_pick_eevdf(...)`,而是先取结果,为空时回落到仍在 rq 的 `curr`,
再退回 `__pick_first_entity()`。这是恢复 5.15 调用点的非空契约,不是对选择器
正确性的证明:累加器与 rbtree 失配仍是待查缺陷,只是此后表现为继续服务陈旧
`curr`,而不是把 NULL 传进 `group_cfs_rq()`。`check_preempt_tick()` 的调用点
原本就在调用后检查 `se`,`check_preempt_wakeup()` 只比较指针,都不需要改。

升级路径:本批把分支抽成 `_FAIR_PICK_EEVDF_OLD` / `_FAIR_PICK_EEVDF_NEW` 两个
常量。已应用旧版 Batch 28 的树命中前者,只重写分支;干净树仍整块替换
`pick_next_entity()`;已应用新版的树第二遍幂等。

审计:`implementation_audit.py` 的 `perf:sched_eevdf_pick_logic` 把原来的
“调用存在”针脚换成兜底的 `if (!se)` 三行存在性检查;`_FAIR_LANDED_PROBES`
同步改用 `se = abk_pick_eevdf(...)`,避免第二遍幂等把已应用组装误判为未应用。
`smoke.sh` 里两处仍钉 `return abk_pick_eevdf(...)` 的断言改为钉新调用与兜底
行,否则止血后的树会在 smoke 的标记检查上误报未接线。
`docs/survey_eevdf_gap.md` §7.1 的残差段同步改写。

验证:`py_compile`、shell 语法门、`stable_5_15_test.py`(1748 项)全绿,其中
新增的选择步骤形态检查给出三种输入各自的预期步骤:干净树整块重写、v0.78 树
只重写分支、v0.79 树是空操作。用 `tests/fetch_sublevel_tree.sh
android13-5.15-lts` 取回 5.15.225 参考树后,`step_audit.py`(104 组、两遍
幂等)、`implementation_audit.py`(三个 EEVDF 组 `applied`)与 `smoke.sh`
(两遍 + 回滚字节一致)全绿。旧版到新版的过渡路径不在任何树级审计的覆盖内
(参考树是干净上游),另行验证:先用 v0.78 模块对同一棵树打补丁,再换本版本
重跑,第一遍 `sched_eevdf_pick_logic: applied`、core/modern 两组
`already_present`,第二遍全 `already_present` 且 `fair.c` 字节一致。
未做真机验证:此前短时调度压力未触发原 panic,不能据此声称修复已复现验证。

<a id="batch-76"></a>

## Batch 76(物理内存 1:1 的 zram disksize 由内核固定,v0.78.0,core 78 → 79 组)

目标:zram 交换区容量恒等于可用物理内存(1:1),不随 ROM init / `fs_mgr` / 伴生模块
写入的值变化。

形态:在 `drivers/block/zram/zram_drv.c` 的 `disksize_store()` 解析请求值之后、
`init_lock` 之前,用 `totalram_pages() << PAGE_SHIFT` 覆盖请求值,再交给原有的
`PAGE_ALIGN()` 与 `zram_meta_alloc()`。页面大小无关:该表达式在任何页大小下都是
字节数。新增只读参数 `zram.abk_disksize_1to1`(bool,默认 `true`,权限 `0444`),
仅开机 cmdline 可关闭;变量名 `abk_zram_disksize_1to1` 与参数名 `abk_disksize_1to1`
不同,故必须用 `module_param_named()`(trap 6)。请求值被覆盖时打印一行 `pr_info`,
同时给出请求值与实际值。

覆盖范围:ROM 自己的 bring-up(AOSP `fs_mgr_swapon_all()` 写 `disksize`)、伴生模块
的 takeover 重写、root 手动写入,全部经过同一个 `disksize_store()`。代价是
`zram->table` 按覆盖后的页数分配:12 GiB / 4K 页约 25 MiB,在写入 `disksize` 时一次性
`vzalloc()`,此后不再增长。本组只改 `disksize`(交换区容量),不动伴生模块的
`mem_limit`(实际压缩内存占用上限,仍为 25% RAM)。

顺带把 `tests/sublevel_matrix.py` 的滚动行从 220 重键到 225:本次取树
`android13-5.15-lts` 的 `SUBLEVEL=225`,原 9 个 core + 8 个 perf `PRE_APPLIED`
在 225 树上逐组复核仍成立(无新增吸收),四道树级门禁按 225 行全部通过。

验证:`py_compile` / `bash -n` / `stable_5_15_test`(全套 **1742 项**)/
`step_audit`(5.15.225,core 395 步,9 组 already_present,两遍幂等)/
`implementation_audit`(本组 5 个针脚全过)/ `smoke`(两遍 79 组全
`already_present`,回滚字节一致)全绿。未跑 `config_gate_audit`:本组不新增 CONFIG
门,且本机没有当前档位的构建 `.config`。**未验证**:真机与全量编译,以 ABK CI 为准。

<a id="batch-75"></a>

## Batch 75(moon_kmsg 长按电源键内核日志落盘,v0.77.0,文件载荷 +1)

目标:长按电源键 3 秒，把当前内核日志写入
`/metadata/moom_kernel_kmsg.txt`，重启前无需 adb。

形态:新增文件 `files/drivers/input/moon_kmsg.c`，由
`abk_stable_backport_overlay_moon_kmsg()` 复制进树并追加
`obj-y += moon_kmsg.o` 到 `drivers/input/Makefile`。驱动注册一个匹配
`KEY_POWER` 的 `input_handler`：按下置位 `moon_key_down` 并入队 3 秒延迟工作，
松开清位，worker 仅在仍按下时落盘。不在 `event` 回调里
`cancel_delayed_work()`——该回调持 `dev->event_lock` 自旋锁，
`__cancel_work_timer()` 的 `might_sleep()` 会报 sleeping-in-atomic。落盘前用
`prepare_kernel_cred(NULL)`/`override_creds()` 取得 root 凭据，`filp_open()`
失败时直接返回。

回退:新文件无法快照，其 `.abk-orig` 侧车写入哨兵
`sailboat_moon_kmsg: new file created by the module; delete on rollback`，
`abk_rollback.sh` 据此删除；`drivers/input/Makefile` 走正常快照、逐字节恢复。
该载荷随 `stable_perf_backport` 子模块注入，单子模块调用也只安装一次。

落盘用该树的 `kmsg_dump_iter` 迭代 API：android13-5.15-lts 已带入 printk
重构，`struct kmsg_dumper` 没有 `active` 字段，`kmsg_dump_get_line()` 的第一个
参数是 `struct kmsg_dump_iter *`。`moon_kmsg_init()` 返回
`input_register_handler()` 的结果（该函数标了 `warn_unused_result`）。

验证:`py_compile`、`bash -n`、`stable_5_15_test`、参考树 `smoke`
(moon_kmsg 断言 + Makefile 回退)全绿；C 侧以 ABK CI 编译为准。

<a id="batch-72-74"></a>

## Batch 72-74(swap 缓存积压收敛 + 换入预读窗口 + fault-around uid 策略,v0.75.0,core 75 → 78 组)

主题:**把延迟换出造成的 swap cache 积压收敛到 MB 级,并把换入预读与 fault-around 的策略面补成可调**。
三组各自独立注册、独立回退,共用一条真机验证链;设计、参数表与复现口径详见
[docs/swap_cache_backlog.md](docs/swap_cache_backlog.md)。

### 1. 现象与归因

日常使用后 `SwapCached` 稳态停在 0.6-1.1 GB,`SwapFree` 充足且 `pswpout` 不再增长;
`kcompressd` 的 `enqueued - swapped` 长期为 0(offload 线程跟得上,积压不在队列里)。
关掉 offload 后同样负载下 `SwapCached` 峰值≈起始值、结束回到几十 MB,唯一变量是 offload。

归因:`shrink_page_list()` 的 `case PAGE_SUCCESS:` 在 `pageout()` 后检查
`PageWriteback(page)`;Batch 41 把首次换出压缩搬进 per-node 线程,入队即返回、页仍带
`PG_writeback`,于是走 pristine 的 `goto keep`——页放回 LRU、swap 缓存项保持分配。
写回完成后只有下一次回收扫描才会 `__remove_mapping()`,而 kswapd 满足水位即停止扫描,
积压留在原地。现场细分(`/proc/kpageflags`)显示平台期 97% 的 swapcache 页是
`writeback=0` + `unmapped` + `inactive`:写完、干净、可回收,只是没人再扫。

### 2. Batch 72:`kcompressd_swapcache_drop`(core,脚本 `scripts/batch72_core_kcompressd_swapcache_drop.py`)

三处 `mm/vmscan.c` 编辑,标记 `sailboat_kcompressd_swapcache_drop`:声明
`LIST_HEAD(wb_retry_pages)` + 一次性闩 `wb_retry_done`;`PAGE_SUCCESS` 分支里在
`#ifdef CONFIG_SWAP` 内匹配 `!wb_retry_done && PageSwapCache(page) && (page_swap_info(page)->flags & SWP_SYNCHRONOUS_IO)`
时把页挂起并 `continue`(其余保持 pristine);`/* 'page_list' is always empty here */`
之后、demote 之前做一次重扫——仍 `PageWriteback` 的页 `wait_on_page_writeback()`,
**在 drain 自身上下文(`PF_KSWAPD` 且无 `PF_SWAPWRITE`)跳过等待并退回旧 prefilter**,
wait 后重读 writeback 仍置位也回退,其余 `list_splice_tail()` 回 `page_list` 并
`goto retry`。移除仍走内核 `__remove_mapping()`,本组只改变"何时重扫";无新锁、无分配;
等待只作用于本模块入队的页,上界是该 FIFO(≤256 页)的排空时间。异步 swap 设备保持
pristine 的"稍后再看";`page_swap_info()` 的引用带 `CONFIG_SWAP` 门。

### 3. Batch 73:`swapin_readahead_window`(core,脚本 `scripts/batch73_core_swapin_window.py`)

六步,标记 `sailboat_swapin_readahead_window`:`mm/readahead.c` 加
`#include <linux/moduleparam.h>` 与文件末尾策略块;`mm/swap_state.c` 去
`static enable_vma_readahead`、在 `__swapin_nr_pages()` 与 `swapin_nr_pages()` 的终值处
各插一次 clamp;`mm/internal.h` 两条 extern。整块在 `#ifdef CONFIG_SWAP` 内。参数
(`/sys/module/readahead/parameters/`,`0644`):`swapin_window_enable=1`、
`swapin_boost_enable=1`、`swapin_boost_pages=8`、`swapin_shrink_enable=1`、
`swapin_shrink_pages=1`、`swapin_window_background_only=1`、`swapin_vma_ra=1`
(内核 `enable_vma_readahead` 的第二句柄,与 `/sys/kernel/mm/swap/vma_ra_enabled` 同变量)。
boost 是**地板不是上限**:默认 8 在 `page_cluster=3` 下把共享页换入窗口从自适应的
1-4 页抬到 8 页;shrinking 默认 1 页且只作用于 Batch 9-1 判定为后台的任务,分类器未编入时
门保持关闭。窗口强制 2 的幂(boost 取幂前夹到 `1 << SWAP_RA_ORDER_CEILING`(32),shrink 0
视作 1),否则 cluster 路径的对齐掩码(`pages-1`)会在越界输入下退化成全 1。

### 4. Batch 74:`fault_around_app_policy`(core,脚本 `scripts/batch74_core_fault_around_app_policy.py`)

两步,标记 `sailboat_fault_around_app_policy`,只改 `mm/memory.c`:`do_read_fault()` 上方
插策略块(90,000 位位图 `DIV_ROUND_UP(90000, BITS_PER_LONG)` ≈ 11.25 KiB `.bss`、写侧
mutex、读侧 lockless `test_bit`、四个参数 `fault_around_enable=1`/`fault_around_sys_uid=1`/
`fault_around_app_only=0`/`fault_around_app` 自定义 set-get:写 0 清空、uid∈[10000,99999]
置位、读回前 64 个逗号分隔);在 vendor hook `trace_android_vh_should_fault_around(vmf,
&should_around)` 与它喂的 `if` 之间插 `abk_fa_adjust(&should_around);`,**hook 行字节不动**,
同点位其它 handler 的 probe 仍命中、注册顺序无约束。判定在 hook 答案之后只收紧:
`enable` 关→不动;`uid<10000` 且 `sys_uid`→抑制;`uid>99999`→不动;否则 `app_only=0` 且
位图置位→抑制。`from_kuid(&init_user_ns, current_uid())` 的 `(uid_t)-1` 由 `uid>99999`
早退封住。默认只让系统 uid 失去 fault-around,app 行为不变。

### 5. 伴生模块(v0.23.0)

`ksu/abk_runtime_tunables`:`abk_kcompressd_state_line()` 读阈值与三计数并给出
`depth = enqueued - swapped`(`sync` 是未入队量,不参与),supervisor 每个
`kcompressd.monitor_interval_sec`(默认 600 s)打一行;两条不变量告警(连续两次
`depth <= threshold && SwapCached >= swapcached_warn_mb` 为"写完未摘"形状,
`depth >= threshold` 为队列饱和)。策略接管:`fault_around.{enable,sys_uid,app_only,app_uids}`
与 `swapin.{window_enable,boost_enable,boost_pages,shrink_enable,shrink_pages,background_only,vma_ra}`
及 `policy.reassert_interval_sec`(默认 300 s)在开机 apply、supervisor 周期重断言,
**只在读回值与期望不一致时写并记一行**;bool 归一为内核读回的 `Y/N`;`app_uids` 去重、
限 64、0 只用于清空、空串表示清空列表。12 个键成为单一事实来源,改内核默认必须同步
`tunables.conf`。`ksu/abk_runtime_tunables/module.prop` v0.22.0 → **v0.23.0**
(versionCode 26 → 27)。

### 6. 验证

- 门禁:`py_compile`、`bash -n`(`scripts/`/`tests/`/`tools/`/`ksu/`),
  `stable_5_15_test` **1680 项**全绿;`step_audit`、`implementation_audit`
  (三组均 `applied`)、`smoke`、`config_gate_audit` 在 5.15.220 参考树/构建 `.config`
  上全绿;`scripts/sublevel_matrix` 的 core 计数 75 → **78**。
- 本地内核构建(WSL,clang-r450784e,GKI):两轮 `REBUILD_EXIT=0`;产物
  `android13-5.15.220-lts-AnyKernel3.zip`;`vmlinux` 含 11 个
  `__param_swapin_*`/`__param_fault_around_*`、`abk_swapin_window_clamp`/
  `abk_swapin_shrink_gate`、`abk_fa_app_bitmap` 与 `enable_vma_readahead`。
- 产物级功能核验:按同 clang、同 `.config` 做 with/without 差分编译,
  `mm/vmscan.c`/`readahead.c`/`swap_state.c`/`memory.c` 的 `.text` 分别 +344/+1248/+20/+1514 B,
  `page_swap_info` 重定位 0→1、clamp 0→3、`from_kuid` 0→1;DWARF 行映射把新增源码行
  钉到具体指令;`.data` 直接读出默认值。
- 真机(SM8550 / 5.15.220,offload=24):8 GB fill 峰值 3.0-3.3 GB → **7 MB**、结束
  0.28-0.40 GB → 7 MB;连续 fill 后稳定 7.6 MB;1 小时 soak(无线 adb,换出 10.1 GB)
  峰值 **60 MB**、60/60 采样 <100 MB、`depth` 全程 0;16 GB 并发压力存活(峰值 70 MB);
  24 GB 并发压力存活(峰值 8-82 MB,`depth` 瞬时 2.9k-7.2k 页后回 0);32 GB 超
  RAM+swap 容量时设备重启,但 offload 开/关均复现、无 kernel panic(`init` SIGABRT、
  `crash_dump` 无法 exec、温度 92-96 °C),属设备容量/热极限而非本组缺陷;
  `verify_swap` 累计 655,360 页 0 corrupt(含 12 GB 持压下 131,072 页 0 corrupt);
  fill 墙钟与关闭 offload 相同(8 GB 22.1 s / 12 GB 25.4-26.0 s),无变慢。

### 7. 风险与开关

等待依赖 drain 线程存活(已用上下文判别避免自等待,32 GB 过载下无 hung task);
仅同步 IO swap 设备受益;`fault_around_sys_uid=1` 与 `swapin_boost_pages=8` 都是相对
基线的真实行为变化,默认值按设备 A/B 定稿;若 drain 被长期饿死,`/proc/sys/vm/kcompressd=0`
即回到同步换出,零重编。

<a id="batch-71"></a>

## Batch 71(kcompressd 延迟换出用 PG_writeback 钉住 swap 槽,v0.73.0,core 72 → 73 组)

> **版本说明**:Batch 70 与 Batch 71 一起落在 `v0.73.0`,`module.conf` 只 bump 一次。这是本仓库的既有惯例而非破例——Batch 10-1 / 10-2 同为 `v0.12.0`([Batch 10-2](#batch-10-2) / [Batch 10-1](#batch-10-1)),Batch 10-3 / 10-4 亦然。AGENTS.md 那句「每个落地 batch bump 一次版本」在「同一轮工作切成多个 batch」时按轮计,不为每个子批次单开一版。

主题:**让 Batch 41 的延迟换出在整条 FIFO 排队期间把页保持在 `PG_writeback`,堵住换出 swap 页的数据损坏**。证据是真机 A/B(SM8550 vermeer / 5.15.220,自写 `verify_swap` 逐页指纹校验):kcompressd offload 开(`/proc/sys/vm/kcompressd=64`)损坏 10/614400 页、损坏成对出现(一页页体错、相邻页全 0),关(`=0`)则 0/614400,唯一变量是 offload 开关。向上表现为随机应用(bilibili / system_server / 相机)读到坏对象指针 ART SIGSEGV,以及复用的槽/页帧轮到文件回写时落到 f2fs 即炸 data。

归因(对照设备内核 `mm/swapfile.c` + `mm/page_io.c` 确认):Batch 41 的 offload 分支在 `swap_writepage()` 里 `unlock_page(page)` + `return 0`,页在整条 per-node FIFO 排队期间**既解锁又不带 `PG_writeback`**,仅靠入队的一次 `get_page()` 钉住。`try_to_free_swap()` 只在页**不处于 writeback** 时才放槽(`if (PageWriteback(page)) return 0;` 是其第二道判断),所以排队期间一次换入缺页就能释放该 swap 槽,槽被复用给别的页,kcompressd 的延迟写随后落进已易主的槽——静默跨页/跨文件数据损坏。Batch 41 仅有的 `PageSwapCache` 守卫被作者记为「自认不可达」的风险,thrash 下即可达。

处置:恢复被延迟破坏的异步回写契约,三处改写同一标记 `sailboat_kcompressd_wb_pin`:

- **入队(持锁时)`set_page_writeback(page)` 再 `unlock_page()`**:`PG_writeback` 钉住槽跨越整个排队期——`try_to_free_swap()` bail,`shrink_page_list()` 的 `PAGE_SUCCESS` 走 `if (PageWriteback) goto keep` 保留页直到 drain 完成,与正常在途 swap bio 行为一致。
- **drain(`abk_kcompressd_do_swapout()` 持锁后)`end_page_writeback(page)`**:把页还原成写入体期望的「持锁 / 非 writeback」态;写入体(frontswap_store 或 `__swap_writepage`→`bdev_write_page`)自管内部 set/end,自洽。end 到写入体之间的空隙由页锁覆盖(`try_to_free_swap()` 需持锁)。保留 `lock_page()` 而非改 trylock:writeback 中的页**必须**被 drain(`end_page_writeback()` 必须跑,否则页永卡 writeback 再不可回收);页在排队期全程解锁,故这把锁很短(只等一个把最新页映射回来的瞬时缺页)。
- **drop 路径(`!PageSwapCache` 提前返回)也 `end_page_writeback(page)` 再 `put_page()`**:该守卫在 drain 自己的 end **之前**返回,不 end 就把入队时 set 过的页永久留在 writeback(不可回收;带 writeback 位释放触发 `bad_page()`)。钉槽本身关掉了排队期清 `PageSwapCache` 的那些路径(`try_to_free_swap()` 见 writeback 即 bail、入队 `get_page()` 挡住 `__remove_mapping()` 的 ref-freeze),故此出口自认不可达——但 Batch 41 那条「自认不可达」的 `PageSwapCache` 守卫正是被 thrash 击穿才有本批,所以「writeback 中的页必须被 drain」这条不变量在每条出口都兑现,不只常路。只用 `pr_warn_once` 不用 WARN 族(WARN 是 oops,`panic_on_oops` 把它变成 panic)。

形态:第二遍改写组(trap 5),注册在 `vm_kcompressd_swapout` 之后,并在该引擎缺席时以 `blocked_by_shape` 拒写(未知树不做半改);`kcompressd_writeback_pin` 的幂等探针直接认 `sailboat_kcompressd_wb_pin` 标记(AGENTS.md 的锚点政策:标记必须参与「跳过」的判定);标记落在三处新注释里(入队 set、drain end、drop-path end),代价照旧写明:将来某基线自带等价上游守卫时,第二遍报 `applied` 而不是 `already_present`。`vm_kcompressd_swapout` 同时补了**后继探针**(见到 `sailboat_kcompressd_wb_pin` 即返回 `already_present`),否则它的第二遍会因为锁行与 offload 分支已被改写而报 `partial`。两个新组的 group-local 探针与这条依赖已登记进 `docs/porting_policy.md` 的 Shape registry。

编译门禁:本批的早期形态(当时的 lock/trylock 草案)曾本地全量编译通过——`android13-5.15-lts`(SUBLEVEL 220,`e7d9dafb0dd9`),`rebuild.sh --reseed`,`REBUILD_EXIT=0`,572 s(其中 ccache 命中 86.03%),`error:` 0、patch reject 0、`fs/proc/task_mmu.o` 与 `mm/page_io.o` 都重新编译,内核 banner `5.15.220-20261009-Batch51`。改写为 `PG_writeback` 钉槽后,改动只是把 `set_page_writeback`/`end_page_writeback`(本就在 `mm/page_io.c` 的 `__swap_writepage`/`end_swap_bio_write` 多处使用,无新符号或可见性风险)按异步回写契约移到入队 / drain / drop 三处;Batch 70 的 `PageLocked`/`pfn_to_page` 经已有 include 可见。钉槽形态由真机 `verify_swap` A/B 定量背书(见下「真机验证」)。**未验证**:钉槽确切字节的本地/ABK CI 全量编译门禁(另一条 TU 切分与 KMI 检查线)。

验证:`py_compile` / `bash -n` / `stable_5_15_test`(全套 **1512 项**全绿,计数由 runner 自己打印;Batch 71 的新用例:真实跑 Batch 41 → Batch 71 的两段链、两种引擎形态,断言入队在 `unlock_page` + `return 0` 前 `set_page_writeback`、drain 持锁后 `end_page_writeback` 且序在写入体之前、drop 路径在 `put_page` 前 `end_page_writeback` 且序在 drain 的锁之前、无 trylock 残留、三处标记齐全、两组各自第二遍 `already_present` 且逐字节一致)/ `step_audit`(core 组每步锚点落地、结构平衡、二遍幂等)/ `implementation_audit`(组内函数级针脚双向,drop-path end 按「紧接 `put_page` 的 end」这一唯一上下文钉,防被 drain 的 end 顶账)/ `smoke`(两遍 73 组全 `already_present`,含 `mm/page_io.c` 回滚逐字节一致;Batch 71 查标记计数 3、入队与 drop 两条序列各自成立)/ `config_gate_audit`(无新增 CONFIG 门,Batch 70 的 hugetlb 项已入 `DARK_GATES`)全绿。


真机验证(SM8550 vermeer / 5.15.220,`verify_swap` 逐页指纹校验):常规压力 ×3(kcompressd 开)184 万页 **0 损坏**;容量内极限(threshold 128、108 万页过压缩)61 万页 **0 损坏**;修复前同压力 61 万页 **10 损坏**。累计约 245 万页、kcompressd 全程活跃、**0 损坏**、0 tombstone;bilibili / 相机正常启动,设备连续运行无因本修复而崩。即使 zram 短暂写失败(swap 吃紧)verify 仍 0 损坏(写失败页保持 dirty 待重试,不丢不错)。超 zram 物理容量(`mem_limit` 3.71 GB 压缩上限)的 wedge 是容量墙,任何内核皆然,与本修复无关。

<a id="batch-70"></a>

## Batch 70(smaps/pagemap 迁移项不再撞 swapops.h:267,v0.73.0,core 71 → 72 组)

主题:**`fs/proc/task_mmu.c` 的 smaps/pagemap 遍历器改用一个不带 `BUG_ON` 契约的 helper 解析迁移项**。证据是崩溃片段一 `MD_RST_STAT.BIN.txt:777`:`kernel BUG at include/linux/swapops.h:267`,调用链 `smaps_rollup -> smaps_pte_range -> smaps_pte_entry -> pfn_swap_entry_to_page`,当时 `AnrConsumer` 正在读 `/proc/pid/smaps_rollup`。

归因:`pfn_swap_entry_to_page()` 对迁移项带 `BUG_ON(!PageLocked(p))`(持锁才能安全解引用,因为迁移会把它从旧页挪走),而 smaps/pagemap 这条路只拿页表锁(`ptl`),从不持目标页的 PG_locked。PTE 快照与 `PageLocked()` 检查之间只要迁移完成一次(解锁 + `remove_migration_ptes`)或 pfn 被复用,就是一次无条件 BUG_ON。smaps 是受害者,不是成因。

处置:`smaps_pte_entry` 之上加一个文件内 static helper `abk_smaps_migration_page()`——`is_migration_entry()` → `pfn_to_page(swp_offset(entry))` → `smp_rmb()`(顺序化 pfn 读先于 `PageLocked()` flags 读)→ `PageLocked()`,任一步不成立就返回 NULL(`PageLocked(p)` 就是 `pfn_swap_entry_to_page()` 自己 `BUG_ON` 的谓词:过它的页逐字一致地按 pfn 解析,不过的页返回 NULL 而非 panic——本组只消除 panic,不声称遍历器的页表锁未给的那种页身份再验证);然后把该文件**全部五处** `pfn_swap_entry_to_page()` 迁移项调用改走它:`smaps_pte_entry`(崩溃点,`task_mmu.c:551`)、`smaps_pmd_entry`(THP 迁移,`:586`)、`smaps_hugetlb_range`(`:734`)、`pte_to_pagemap_entry`(`:1442`)、`pagemap_pmd_range`(`:1505`,在树自己的 `VM_BUG_ON` 之下)。设备私有 / 设备独占项保留直连调用——它们的契约本来就不是 PageLocked。

竞态发生时的语义:该条目这一轮不参与计数。smaps 三个调用点本来就在 `!page`/`IS_ERR_OR_NULL(page)` 上返回,pagemap 两处本来就把 `page` 当可空用,所以「跳过」不需要任何新的空指针处理;稳态下结果与改前逐字一致——锁着的迁移页照常解析,以前会 panic 的那个窗口现在贡献 0。

为什么是 helper 而不是五份内联守卫:一份 NULL/锁语义只需审一处,而不是五份拷贝。`fs/proc/task_mmu.c` 是单写者文件(这也正是 trap 5 的对侧条件),helper 兼作本组的幂等探针,**但探针认的是 `sailboat_smaps_migration_guard` 标记而不是 helper 定义**——按 AGENTS.md 的锚点政策,标记必须参与「跳过」的判定,否则注释一旦被重排(回流、缩进、licence 头搬迁),graft 就变成 grep 不到的黑块而报告仍是 `already_present`。这里的关键细节是**缺标记时必须拒写而不是继续走 `apply_steps`**:helper 那一步的 `new` 块因为标记没了而不再匹配,可它的 `old` 块仍然匹配——原先的锚点行就紧挨着 graft 进来的 helper 下方——于是 `apply_steps` 会插入**第二份** `static` 函数,那是一次重定义,即一棵本来能编的树变成编译失败。实测(先 graft、再抹掉标记、再跑一遍):helper 定义数 1 → 2。所以形态是:helper 在 → 标记也在 → `already_present`;helper 在、标记没了 → `blocked_by_shape` 并在 detail 里点名缺的标记。`fs/proc/task_mmu.c` 随本批进入 `FETCH_FILES` / `AUDIT_FILES` / `SMOKE_FILES`——在此之前没有组碰过它,这也是本模块第一个 `fs/proc` 目标。

范围说明:安全类修复通常随子版本滚动到达,但这一条是支持树上实测到的稳定性修复,且与 Batch 35 记下的同一族 smaps 遍历器同处(Batch 35 当时撤回了自己的 smaps 崩溃器而不是加固遍历器)。标记按锚点政策落在 helper 注释里,代价照旧:将来某基线自带等价上游守卫时,第二遍报 `applied` 而不是 `already_present`。

顺带修掉一处取树工具的假阴性:`tests/fetch_sublevel_tree.sh` 的 `decode()` 把 gitiles 的 base64 正文解出来就写盘,而正文里只要带上一个字母表外的字节,解出来就可能是整体错位一两个字节的源码——而错位的文本**看起来仍然像源码**,尺寸、NUL、HTML 三项体检全都过得去。实测命中过一次:`fs/erofs/compress.h` 落地成 `DD..X-License-Identifier`,`step_audit` 随即报 `erofs_readahead_relaxed_gfp` 在纯净树上 `blocked_by_shape`(看起来像锚点漂移,其实是树坏了)。**真正的漏洞在 python3 那条分支,不在换行**:`base64.b64decode()` 默认 `validate=False`,它会**静默丢弃**字母表外的字节并返回成功(实测:带一个杂字节的正文解出正确的 40 字节、rc=0),而 `base64 -d` 这边本来就是严格的(rc=1)。两条路径校验方式不同、行为也就不同,这才是分歧所在。现在 python3 分支改用 `validate=True`,字母表外有字节就抛错,由调用方的 `pipefail` 变成 `FAILED <path>` 与一次重跑;`ABK_FETCH_DECODER=base64|python3` 让两条分支都能被单独驱动,`--self-test-decode` 对**两条分支各跑一遍**干净正文与插了杂字节的正文。这两个模式都不是摆设:反向验证过——去掉 `validate=True`,自测与全套单测立刻转红(`python3 ACCEPTED a corrupted body`,4 项挂——这一项与 coreutils 版本无关,两条分支各自的正例/反例直接决定);去掉 `tr -d '\r\n'`,同样转红,但**挂的条数随门禁宿主的 coreutils 版本而变**:Git Bash 8.32 的 `base64 -d` 连换行也不容忍,base64 分支的干净正文与 76 列折行两条一并转红,连同 python3 分支那两条与自测共 5 项;WSL 的 9.11 会跳过换行,只剩 python3 两条加自测共 3 项。两个数字都成立,记在这里是为了免得把宿主差异误判成回归,因为 `validate=True` 把换行也算作「不是 base64 数据」,所以**这个 strip 是承重的**,不是保险性动作。未加「首字节必须是注释或 `#include`」这类启发式,因为 `.rst` / `.config` 的合法开头并不统一(实测把三个正常文件判成 SUSPECT)。**仍未解释**:在当前这台机器上两条分支都无法复现出那次错位(杂字节要么被 `base64 -d` 拒绝、要么被 python3 正确丢弃),原始那次损坏的具体成因没有复现,所以这里只修掉了「会静默通过」这一条通路,不声称根因已定位。

验证:`py_compile` / `bash -n` / `stable_5_15_test`(全套 **1507 项**全绿,含 Batch 70 的新用例:6 个锚点在 5.15.220 树的原文 fixture 上各命中一次、helper 自身不含 `pfn_swap_entry_to_page`、五处调用点按 2+3 计数、必须直连的三处仍直连、helper 定义先于首个调用点、迁移标志仍照常置位、调用点自带空指针容忍、不新增 `#include`/`#if`、无 WARN 族、第二遍 `already_present` 且逐字节一致、**缺标记的树被拒写且不产生第二份 helper**、未知形态与缺文件两条路径都不写盘)/ `step_audit`(core 377 步)/ `implementation_audit`(五个调用点按**函数**级钉住,hunk 落到邻居函数不能顶账)/ `smoke`(两遍 73 组全 `already_present`,含 `fs/proc/task_mmu.c` 回滚逐字节一致)/ `config_gate_audit` 全绿(**对着 v0.73.0 这次本地构建产出的 `.config` 跑的**:81 个 `.abk-orig` 快照、class A 47 条新增门行、class B 41 条上游门、3 个默认开的 sched_feat 开关);hugetlb 那一处按 class B 记入 `DARK_GATES`(符号关掉时整函数随之消失,不留死代码;helper 另有三个不受该门控制的调用点,第四个 `pagemap_pmd_range` 受 `CONFIG_ARCH_ENABLE_THP_MIGRATION` 控制,而 GKI 配置把它开着——这一点由构建产物的 `.config` 核实,不是推断)。


<a id="batch-49"></a>

## Batch 49(MGLRU v7.2 回收循环重写,v0.52.0,core 68 → 71 组)

主题:**把 v7.2 的 12 条 MGLRU 回收循环重写系列按 survey §1 自己给出的
"honest route" 落地**。来源是 Kairui Song(Tencent)的 "mm/mglru: improve
reclaim loop and dirty folio" v7(cover `0491e9f75c15`,12 条,全部只触
`mm/vmscan.c`——唯一例外 `6cbdd9726fb5` 还触 `mm/swap.c`/`mm/workingset.c`/
`include/linux/mm_inline.h`)。`docs/survey_7_2_mm_reclaim.md` §1 初判
"not portable as a graft":7.x 的分解(`scan_folios`/`isolate_folios`/
`try_to_shrink_lruvec`、4 参 `should_run_aging`、3 参 `get_nr_to_scan`、
`for_each_evictable_type`/`root_reclaim`)与本机 6.1-shape(基于 page 的
`lru_gen_struct/lists`、`sort_page`/`scan_pages`/`isolate_pages`/`evict_pages`)
五处结构性不同,直接嫁接不可行;该节同时给出的路线是「先按依赖序移植中间重构,
再落回收循环」。本批采用该路线的收敛形态:不做 6.x folio 期的逐条中间态移植
(那些中间态本身在 page 形态上无行为内容),而是把 12 条的**终态语义**重写到
本机形态上,按 diff 链的自然段拆成三个原子组,每组独立审计、独立回退。

12 条是一条线性 diff 链(index 衔接逐条核对,共 23 个 hunk,逐 hunk 记账在
`research/upstream-5.15.y/hunks.txt`,`.patch` 原文归档在同目录 `patches/`;
另取链末端 `32d87083ee97` 的 `mm/vmscan.c` 全文与 v7.2 终态作对照存档)。
链内后条改写前条的 new 文本,因此拆分点选在链的自然段上:

| 组 | 条目 | 终态语义 |
|---|---|---|
| `mglru_reclaim_loop_rework` | `790d3abeca09` `aa6ef5b159dc` `163bc3d68c9f` `6e9be217a3ce` `3a72e078b4a3` `16b475d2ac3c` `12316f7902f8` | `should_run_aging()` 成为 4 参纯谓词(evictable size 巡走抽成上游同名 `lruvec_evictable_size()`)、`get_nr_to_scan()` 只算预算(below-min/low 门 + 离线 memcg 整锅端 + `>> sc->priority`)、主循环预算入环一次算好、aging 显式化、批次钳 `MIN_LRU_BATCH`、`nr_to_scan -= delta` 递减;隔离侧 `scan_pages()` 出 `*isolatedp` 且删防活锁 hack、`isolate_pages()` 跨 type 累计 `total_scanned` 且回退只在 `!scanned` 时发生、`try_to_inc_min_seq()` 改 void 并隔离前后各 flush 一次、删 min-GENS `scanned = 0` hack |
| `mglru_dirty_reclaim_rework` | `75d4c3f5fb98` `acd22fbb9f47` `f37d3708b676` `32d87083ee97` | `sort_page()` 不再 divert dirty/writeback/locked 页到下一带(改由公共 `shrink_page_list()` 像经典 LRU 一样重新激活)、`isolate_page()` 删 `ClearPageReclaim`、`page_inc_gen()` 删 `reclaiming` 参数与 PG_reclaim 置位、flusher 唤醒从「整轮一次」提前为**逐批**(`stat.nr_unqueued_dirty == isolated`,即本树经典路径 `shrink_inactive_list()` 自己的惯例) |
| `mglru_prefault_accessed_placement` | `6cbdd9726fb5` | refault 工作集页仍 `SetPageActive`(进活跃带),prefault 文件页改 `mark_page_accessed()`(设 PG_referenced,落位公式将其放入第二老一带),`WORKINGSET_ACTIVATE` 记账只统计真正 activate 的工作集 refault(修指标虚高) |

每条的逐条处置(携带/rename 折入/no-op/裁剪)在
`scripts/batch49_core_mglru_reclaim_loop.py` 的模块 docstring 与
`tests/implementation_audit.py` 的针脚注释里成表。其中三条要单独说明:

- `acd22fbb9f47`(删冗余 swap 约束)在本机是 **no-op**:5.15 的
  `isolate_page()` 携带 `sc->may_writepage && __GFP_IO` 合并守卫,是该检查的
  更晚精化形态;删除它会把不可写的脏页放进 `shrink_page_list()` 空转。守卫保留。
- `f37d3708b676` 的 `reclaim_throttle(VMSCAN_THROTTLE_WRITEBACK)` 尾段**裁剪**:
  5.15 既无该函数也无 `VMSCAN_THROTTLE_*`(grep=0),与 `mglru_wake_flushers`
  当年的裁法一致;逐批块本体即本树经典路径 2367 行的写法。
- `16b475d2ac3c`/`12316f7902f8` 的 survey 判定("already present"/"largely
  already present")**只对旧循环成立**:前者的效果原本由 `scan_pages()` 的
  break-on-scanned 实现,后者由 `get_nr_to_scan()` 的内嵌 abort 实现;循环重构
  把这两个机制都换掉了,两条在新形态上是真增量,必须落地。survey §1 已同步更正。

5.15 形态偏差(全部有意,`implementation_audit` 双向钉住):

- **kswapd aging 延后保留**:旧 `get_nr_to_scan()` 把 kswapd 的 aging 留给
  `lru_gen_age_node()`(该函数在 5.15 拥有全 node 遍历与 min_ttl/OOM 政策),
  7.x 是环内直接 `try_to_inc_max_seq()`。照搬会改变 kswapd 的 aging 面,
  稳定性优先:新循环内 kswapd 命中 aging 调件即 break(保持旧行为),测量阶段
  可凭数据翻案。
- `need_rotate`/`MEMCG_LRU_YOUNG` 轮转丢弃:6.x 的 memcg-LRU 轮转在 5.15 无
  载体,`lru_gen_shrink_lruvec()` 对调用方保持 void;`root_reclaim()` 谓词按
  上游语义原样携带(含根 cgroup 回收),其 `should_age` break 只结束本轮。
- `isolate_scanned`/`type_scanned` 不搬:上游把它们送进
  `trace_mm_vmscan_lru_shrink_inactive()`,本树 `evict_pages()` 从未调用该
  trace;`isolate_type` 携带(PGSTEAL 与 `need_swapping` 需要)。
- `6cbdd9726fb5` 的 `lru_gen_set_refs()` hunk 无载体不搬:本树 aging 走
  `page_update_gen()` 晋升,不存在 walk 侧 refs 设置点;唯一的 refs 阶梯是
  `mark_page_accessed()` → `page_inc_refs()`(referenced→workingset→计数器),
  其本身就是「第二次访问晋升」语义,swap.c 步骤已把调用导向正确分支。
- `lru_cache_add()` 的 `trace_android_vh_lru_cache_add_page_activate()` 供应商
  hook 保留在 activate 分支内:prefault 非工作集页不再 activate,故 hook 只在
  它命名的动作被考虑时触发(hook 合同注记入档)。
- 导出符号 `isolate_page()` 的名字与 `(lruvec, page, sc)` 签名冻结;全套函数
  不采用上游 folio 期更名。

trap-5 处置(本批最重的锚点工程):三组的新文本整链改写 `mglru_wake_flushers`
生成的**全部五处**文本,并改写 `mglru_rework_aging_feedback`/
`mglru_rework_type_selection` 的 `try_to_inc_min_seq()`/`evict_pages()`/
`get_nr_to_scan()`/`should_run_aging()`/`isolate_pages()` 生成文本。按 Batch
21/24/37 的既定疗法:被改写方各补**组级 shape probe**(探自身新增且被后继保留
的符号——`evictable_min_seq` 宏、`get_type_to_scan()` 2 参签名、以及被
`f37d3708b676` **搬移而非删除**的那句 flusher 注释),依赖序注册,第二遍一律
短路 `already_present`。两遍实测(pass1 `62 applied + 9 already_present`,
pass2 `71 already_present`)证明无二次追加。另有一处 trap-1 教训入档:纯删行
步骤的 `new` 是纯净树的子串(`sort_page` 头部删除 `bool dirty, writeback;`),
`step_audit` 的 trap-1 检查会判「replacement 已存在」——处置是把删行与改写
合并为整函数单步(自带 marker),以及给循环尾删块的锚点带上 G1 生成的前缀行。

### 顺带的滚动分支维护(lts-only maintenance)

引擎在 5.15.220 参考树上复跑发现 `vmscan_tasks_rcu_qs` 翻为
`already_present`——滚动分支吸收了 `4cdc1bdf4094`(linux-5.15.y,2026-09-14)。
按 AGENTS 的 roll 规则:`tests/sublevel_matrix.py` 行键 `217` → **`220`**
(`DEFAULT_SUB_LEVEL` 同步),该组从「预期 applied」迁入 `PRE_APPLIED` 并记录
吸收事实;`fetch_sublevel_tree.sh`/`step_audit.py`/`smoke.sh` 三处文件清单补
`include/linux/mm_inline.h`(Batch 49 的 `FETCH_FILES` 变更,旧树 gap-fill 重取;
取树后做过同源核对——`Makefile` 仍 220、`mm/vmscan.c`/`mm_inline.h` 逐哈希一致)。

### 验证与未验证

本地门禁(AGENTS 精确顺序,参考树 `build/abk-trees/220-*`):`py_compile` 44 文件
全过;`bash -n` 全过;`tests/stable_5_15_test.py` all checks passed;
`tests/step_audit.py` **STEP AUDIT OK**(core 371 步逐条 applied、结构配平、
二遍字节一致);`tests/implementation_audit.py` **IMPLEMENTATION AUDIT OK**
(新增三组的 REQUIRED_CONTENT/REQUIRED_ABSENT/REQUIRED_IN_FUNCTION 全部针脚
就位,含旧形态 forbidden needle);`tests/smoke.sh` **SMOKE OK**(两遍幂等 +
rollback 字节还原,新增 Batch 49 断言块与 `mm_inline.h`/`mm/vmscan.c` 回滚核查)。
`config_gate_audit.py` 待构建产物后跑(本批无新 CONFIG 门,预期零新增暗门)。

**构建与真机进度**:`config_gate_audit` 已对该构建的 `.config` 通过(七门收口;
顺带为 Batch 39 `pagealloc_batch_clear` 的 `!IS_ENABLED(CONFIG_HIGHMEM)` 取反
守卫补 DARK_GATES 记录——审计的 IS_ENABLED 扫描不识别 `!` 极性,该守卫两个
分支都真实编译,arm64 恒走新增的 memset 路径)。构建阶梯 R0–R3 全部完成:
R1/R2/R3 各自 `REBUILD_EXIT=0`(ThinLTO 全链接),R3 构建日志见三组 `applied`,
产物归档 `/mnt/d/Kernel/b49-r{1,2,3}/`。真机窗口完成 **R0 对照轮**(内核
`5.15.220-20261002-Batch48`):探针套件四个判别签名全部在案(get_nr_to_scan/
evict_pages/should_run_aging retprobe/wakeup_flusher_threads 计数与旧签名
`nr=` 指针值,后者即新旧签名判别本身),匿名负载三轮校验和全对、swap 往返
完整;refault/workingset_activate 指标管线的计量缺口已定位——`lru_gen_refault()`
的 `memcg_id` 匹配门对**跨 memcg 重读静默丢计**(shadow 记驱逐方 memcg,替换页
经 `mem_cgroup_charge()` 记当前进程 memcg,不等则 `goto unlock` 三项计数全零),
旧负载 3 的重读在测试 cgroup 外 ⇒ 窗口恒零。计量规则定为「驱逐与重读同
memcg」,harness 已修订(同 memcg 窗口 + T0–T3 采样 + `VERDICT` 分判行);
修订后读数未上机,**不据此主张任何收益数字**。R0 压测第 3 轮中途设备从网络层整体失联(ICMP/adb/mdns 全
灭)——发生在**对照内核**上,就本批代码而言不是回归信号,机制未判别(回收/
写回死锁、zram 压力路径、或非内核原因,待 dmesg/pstore 归因);全程记录在
`research/mglru_reclaim_loop_device_20261003/REPORT.md`。逐组 go/no-go 待
R1–R3 开机窗口。**ABK CI 编译门禁已过**:PR #37(commit `30fb6364`)经
`.github/workflows/abk-kernel-compile.yml` 派发 `fan221153-blip/ABK` 的
`kernel-custom.yml`(run `37074017039`,`success`,27m46s),门禁取证 head_sha/
pinned_ref/模块版本三重自证全对、**96 组自报全部落地**(PR #36 门禁时 93 组,
Batch 49 +3 对账吻合)。

### 收益口径

上游数字(Kairui Song 系列自报,MongoDB/YCSB 服务器负载):整系列 "up to ~30%
吞吐、file refault 大幅下降";收益主角 `f37d3708b676` 单条:吞吐 62485 → 80857
ops/s(**+29%**)、平均延迟 500.97 → 386.65 us(**−23%**)、pgpgin 159.3M →
112.2M(**−30%**)、workingset_refault_file 34.5M → 19.5M(**−43%**)。手机侧的
机制映射:refault 下降 → 多任务切换的 /data 回读减少;逐批 flusher 唤醒 →
dirty-tail 的 memcg OOM/长停顿风险进一步下降(与既有 `mglru_wake_flushers` 同
一防线的粒度细化);`MIN_LRU_BATCH` 批次 → direct reclaim 单次持锁时间变短。
**不主张任何设备侧提速数字**:无 Snapdragon 实测,且既有真机 MGLRU 微基准
(`research/device_mglru_bench_20260917`)是纯匿名小样本负载(回收中位数 +3.45%、
各 2 轮无显著性判断),不是本系列的目标负载,既不能证明收益也不能证明回归。
目标负载(文件缓存压力下的切换/重启)的配对 A/B 与判读规则(≥15% refault 下降
为明确改善,OOM/panic 信号即回退)在真机闸门一并执行,实测多少写多少。
<a id="companion-v0200"></a>

## companion v0.20.0(二压 mark 时钟 3h → 1h;companion-only,单测全绿)

调优依据:mark 的唯一职责是把新冷页放进二压候选池;消化速率由扫描班次 ×
预算钉住(2 × 512 MiB/小时),与 mark 时钟无关——Batch 47 的跳过谓词让重打标
交回的已最优页零预算成本,重打标在机制上已无历史代价。mark 必须慢于扫描
(3600 > 1800,2 倍余量)仍是硬约束;45 分钟这类中间档位无法表达
(`_zs_per_mark = mark_interval / interval_sec` 整数除法,2700 会静默坍缩成
每 30 分钟一 mark)。收益:新冷页入选的最坏等待 3h → 1h,平均 ~1h45m →
~45min;代价:每天 8 → 24 次 1–2 秒的整表 mark 扫描,无新增唤醒。默认值
四处同步(tunables.conf / abk_cfg 回退 / abk_is_uint clamp / README 表格),
单测钉子随动(默认值断言 + supervisor 日志断言)。设备未重新刷入验证——
与 v0.17 实测走的是同一条执行路径,本次仅参数值与注释变化。

<a id="batch-48"></a>

## Batch 48(内存审查修复:二压 OOM 空指针与 MGLRU may_swap 回归,v0.74.0,无新增组;#38 回退后按 cherry-pick 重新落地于当前 main，与 Batch 49/70/71 共存已核验)

主题:**修复审查抓出的两个 P1 与一处发布文本违规**。三处改动全部落在既有组的
step/payload 或组描述内,core 68 组数量不变,`GROUP_COUNTS`/`PRE_APPLIED` 不变,
`ABK_MODULE_VERSION` 0.50.0 → **0.74.0**。

### 1. `zram_recompression`:zs_malloc 失败检测换回 5.15 合同

移植自 android15-6.6 的 `zram_recompress()` 用 `IS_ERR_VALUE(handle_new)` 判断
分配失败——那是 6.x 的合同(6.x 的 `zs_malloc` 失败返回 `ERR_PTR(-ENOMEM)`)。
5.15 的 `zs_malloc`(`mm/zsmalloc.c`,lts 逐行核对)三条失败路径全部 `return 0`,
`IS_ERR_VALUE(0)` 恒为假 ⇒ 检查是死代码,失败后继续 `zs_map_object(pool, 0, ...)`,
而 5.15 的 `handle_to_obj()` 就是 `*(unsigned long *)handle` ⇒ 空指针解引用
(`zs_map_object` 先行的 `pin_tag(handle)` 同样撞 NULL)。触发场景正是本模块的
主打场景:companion 在内存压力下周期驱动二压扫描,`__GFP_NOWARN` 还压掉了分配
失败警告。同树同文件 40 行外的原始写路径(`if (!handle)` + 双档 GFP 重试)即
5.15 惯用法。修复为 `if (!handle_new) { zcomp_stream_put(...); return -ENOMEM; }`,
与 CHANGELOG Batch 10-1 行记录的「两个 gfp 档都失败 ⇒ -ENOMEM」意图一致——代码
此前交付不出这个合同。三道文本审计看不见这一类缺陷(C 语法正确、能编译、报告
applied):它是逐行对照上游合同抓出来的,也是「移植组引用的每个 helper 都要对照
**目标树**核对合同」这条既有规则(route 陷阱)的又一实证。

### 2. `mglru_rework_aging_feedback`:补回 get_swappiness() 的 !may_swap 短路

该组把 `shrink_lruvec()` 里 `if (sc->may_swap) ... else ... swappiness = 0`
的三路 dance 换成无条件 `get_swappiness()`。上游敢这么写,是因为 v6.1+ 主线的
`get_swappiness()` 以 `if (!sc->may_swap) return 0;` 开头(v6.11 实测核对);5.15
基线的 `get_swappiness()` 没有这个 guard——被删的 dance 正是它在 MGLRU 路径上的
唯一持有者——且 `410abb20acae`/`68cd9050d871`(batch37 reclaim 链)两份 patch 都
不含 may_swap hunk(实测核对),原 docstring「guard 随 batch37 链落地」的声称是
事实错误,已随本批更正。不补 guard 的后果链,每一环都在 lts 5.15.220 上核对过:
memsw 限额路径(`reclaim_options &= ~MEMCG_RECLAIM_MAY_SWAP`)与
`memory.reclaim` 的 `noswap=1`(`.may_swap = !noswap`)把 `sc.may_swap` 置 0;
经典路径 `get_scan_count()` 的 `!sc->may_swap ||` 门 MGLRU 不经过;
`shrink_page_list()` 的 `add_to_swap()` 块只受 `__GFP_IO`/DMA-pinned 门控,
`add_to_swap()` 本身亦无 may_swap 检查 ⇒ may_swap=0 的 cgroup 回收以完整
swappiness 隔离 anon 并换出到 swap——在 memory+swap 总额超限时继续往 swap 写,
正是 may_swap=0 要防的事,对基线(file-only)与声称的上游终态都是行为回退。
修复:同组新增一步,按上游形状给 `get_swappiness()` 补
`if (!sc->may_swap) return 0;`。与 dance 删除放在同一组是有意的:组内步骤
事务性,任一 required miss 两者都不写,保护不会只落一半。其余调用方不受影响:
kswapd 路径 `age_lruvec()` 与 debugfs `run_cmd` 的 sc 均 `.may_swap = 1`,guard
不触发;batch37 的 `_GET_SWAPPINESS_HOOK` 锚点起于 can_demote 块,与本次插入
区域零重叠(引擎实测该组 18 hunk 照常落地)。

### 3. `vmscan_tasks_rcu_qs` 的 PatchGroup 描述更正

组描述仍写「no-op on this target's config (Tasks-RCU off), no device benefit
claimed」,而同文件的设备核查记录早已推翻它(vermeer `CONFIG_TASKS_RCU=y`,
classic holdout 清除确实编入,组在目标机上有真实作用)。描述改为与核查一致,
「不主张提速」的原因写为「未测速」。这是 Batch 45 定下的「发布文本不得与既录
事实矛盾」的违规残留。

### 4. 验证与未验证

- `py_compile` 全过;`stable_5_15_test.py` 全绿(组计数不变);
- 参考树 android13-5.15-lts **实测 SUBLEVEL 220**(此前目录名 217-review 有误,
  已改名为 `build/abk-trees/220-review`),引擎实跑两遍:第一遍 68 组全部成功
  状态(59 applied + 9 already_present,零降级;`zram_recompression` 31 hunk、
  `mglru_rework_aging_feedback` 34 hunk 全中——新增的 guard 步锚点逐字节命中);
  第二遍 68 组全部 `already_present` 且树逐字节不变(幂等);
- `abk_rollback.sh --apply` 还原后与原始树 `diff -r` 零差异;两处修复落点
  `grep` 实证(`!handle_new` 在、`IS_ERR_VALUE` 计 0;guard 在、dance 计 0);
- **树级三审计与 ABK CI 编译未跑**:lts 分支已滚到 5.15.220 而矩阵行仍钉 217,
  审计按设计拒绝该树(drift defence);re-key 属 lts-only 维护流程,另行处理;
- **真机已验证**(vermeer,`5.15.220-20261002-Batch48`,本地构建 + fastboot 刷入):
  运行内核 `/proc/kallsyms` 含 286 个 `abk_*` 符号;zram 四节点齐全;同步/异步
  二压扫描冒烟通过;may_swap 行为对照三组全中——`memory.limit_in_bytes` 限压组
  换出 200 MiB(允许 swap 时 memcg 回收确实换出)、同形状组
  `memory.reclaim 100M noswap=1` 换出 **0 字节**(guard 生效)、不带 noswap 的
  对照组换出恰好 100 MiB(装置有效性对照)。不主张任何性能数字。



## Batch 47(二压扫描跳过已无可改进的槽位,v0.50.0)

v0.17.0 把 mark 时钟修对后，mark 每 3 小时把页龄未刷新的页重新标成 `ZRAM_IDLE`——该条件对
「上一趟刚压过的页」恒成立（`zram_recompress()` 走 `zram_read_from_zspool()` 不走
`zram_accessed()`），而内核 sweep 每趟从 index 0 重走、把 `max_pages` 预算花在"压不出改进的
attempt"上，于是预算在碰到新冷页前就用完。`zram_recompress()` 的优先级循环对这类条目本就返回
0，但走到那里之前已付过 slot lock、一次完整 decompress 和一次 `ZRAM_IDLE` 清除，异步节点还多
排一笔 job。

落地 1 组（core 67 → 68）：`zram_recomp_best_prio_skip`，三步全 required——谓词
`abk_zram_recompress_pointless()`（挂在 `zram_recompression` 机制前边界，条件与优先级循环逐字
同义，自带 `CONFIG_ZRAM_MULTI_COMP` 守卫，否则无机制的构建里未使用 static 是 `-Werror`）+ 同步
节点过滤器（`num_recomp_pages--;` 之前，跳过不占 cap）+ 异步节点过滤器（`candidate = true;`
之前，不排 job）。**不是上游移植**：上游没有「重标与排空频率不同」的旋钮，不存在这个区分。本
模块第三个改写别组生成文本的组，挂点全部是块边界，register 排在三个被依赖组之后。

另含审计基线重键 216 → 217（rolling 分支滚动，与设备 `5.15.217-Sailboat` 一致）。抓取工具
教训：`base64.b64decode(validate=False)` 会把 503 错误页静默解成"像文本"的垃圾（74/92 文件
中招），需 `validate=True` + Makefile 的 `SUBLEVEL`/`VERSION` 断言。

验证：新增 22 条单测断言 + `implementation_audit.py` 的 5 条 `REQUIRED_CONTENT` 与 2 条
`REQUIRED_IN_FUNCTION`（顺序用 `must_not_have` 反着钉），全套 1361 项全绿，四道门禁重跑。
**未验证：编译（本组引入 C，只有 ABK CI 能证明）与真机长窗口推进形态。**

<a id="batch-46"></a>

## Batch 46(erofs readmore EOF 收口,v0.49.0)


主题：**把 erofs readmore 的预读循环在 EOF 处收口**。来源
`docs/survey_erofs_upstream.md` §4.1 —— 该 survey 的 §7 建议是"先单独落地这
一条"。落地 **1 组**（全 core，core 66 → 67 组），`ABK_MODULE_VERSION` /
`ABK_MODULE_SET_VERSION` 0.48.0 → **0.49.0**。

### 1. 落了什么

| 组 | 来源 | 文件 | 步数 |
|---|---|---|---|
| `erofs_readmore_past_eof` | `936aa701d82d`（mainline v6.5，Chunhai Guo / vivo，2023-07-10，"erofs: avoid useless loops in z_erofs_pcluster_readmore() when reading beyond EOF"） | `fs/erofs/zdata.c` | 1（required） |

一字改动：

```c
-	while (cur >= end) {
+	while ((cur >= end) && (cur < i_size_read(inode))) {
```

`z_erofs_pcluster_readmore()` 从 `map->m_la + map->m_llen - 1` 开始**倒着**每次
一页地预读正在读的那一页身后的页，它的上界是**映射范围**而不是**文件大小**，所以
一次大页偏移的小文件读会让循环从 EOF 很远处启动，把整个文件的页数都走一遍。
上游复现例：`offset = 19217289215`、`inode_size = 1442672` —— 4,691,368 次
迭代，约 27 秒。

**范围判定**：这个提交带 `Fixes: 386292919c25`（最早的 readmore 系列）但**没有
`Cc: stable`**，所以它是一个 v6.5 性能改动而不是被回移植的修复，任何 5.15 树都不
会自带 —— 这正是本组不可能在滚动 lts 上以 `already_present` 到达的原因。
commit message 只把问题说成白跑（"which is unnecessary should be
prevented"），**没有 CVE、没有安全措辞**，因此落在本模块"feature/优化/重构"范围
内。触发场景是一次非常大的页偏移越界读，正常访问模式碰不到，**不声称任何提速**。

### 2. 安全论证是查出来的，不是推出来的

整条论证依赖"5.15 的目标形状与上游修复后一致"，所以把
`z_erofs_pcluster_readmore()` 在**取回的 216 树**与**tag v6.5** 之间做了整函数
diff。三处差异，没有一处落在循环上：

| 差异 | 内容 | 影响 |
|---|---|---|
| 签名 | v6.5 是 `(f, rac, backmost)`，去掉了 `end`（从 `f->headoffset` 重算）和 `pagepool` | 无，本组不改签名 |
| `backmost` 分支 | v6.5 用 `headoffset + readahead_length(rac) - 1` 算 `end`、用 `headoffset` 展开；5.15 从调用方取 `end`、用 `readahead_pos(rac)` 展开。v6.5 还顺手修了该分支注释里 "expend"→"expand" 的拼写 | **这就是 survey 警告的那个坑**：锚点必须够不着它 |
| 循环体控制流 | v6.5 是 `if (page) { ... } else { ... }`，5.15 是 `if (!page) goto skip;` … `skip:` | 语义等价（NULL → 跳到收尾；已 uptodate → 解锁 put 后跳到收尾；其余落到收尾） |

**锚点因此从 `cur = map->m_la + map->m_llen - 1;` 起**：那一行、`while` 行、`pgoff_t
index` 行在两边逐字节相同，而 `backmost` 分支不是。216 树上这三行锚点**只出现
一次**（实测 count=1）。

**guard 只会把预读变窄，不会把读出错。** readmore 是预读：调用者真要的那一页由
`z_erofs_readpage()` 里 `backmost` 调用**之后**的 `z_erofs_do_read_page()` 无条件读，
`z_erofs_readahead()` 则由自己的循环读。被 guard 跳过的每一个页都在 `i_size`
之后，不含文件数据；谁需要它，同步路径会带着自己的映射重新进来读对。

一个边界细节**写明而不是抹过**：guard 判的是**字节偏移** `cur` 而不是页索引，
所以落在最后一个不完整页内但 `>= i_size` 的 `cur` 也会被跳过。这是上游原形、
不是移植选择，而且只有第一次迭代是非页对齐值（此后每个 `cur` 都是页对齐减一），
代价是少一次预读而不是错一次读。

### 3. 锚点前置检查

* 三行锚点在 `fs/erofs/zdata.c` 中 **count = 1**；
* `inode` 是函数顶部绑定的非 const `struct inode *`，匹配 `i_size_read()` 的
  `const struct inode *` 形参；
* `i_size_read` 在该文件中**出现 0 次** —— 没有别的读取点会混淆，也没有同名局部量
  会被遮蔽；
* `i_size_read()` 是 `include/linux/fs.h` 里**无条件**的 `static inline`（只有
  32-bit-SMP 函数体带 `#if`，arm64 无关），而该头文件可达：
  `zdata.c` → `zdata.h` → `internal.h` → `<linux/fs.h>`。
  **这一项必须查**：缺声明正是三道文本审计看不见的 C 级缺陷（AGENTS.md 里
  Batch 12 的 `module_param` 那一类）。
* `fs/erofs/zdata.c` 自 Batch 40 起就在 `FETCH_FILES` 里，**没有 fixture 缺口**。

上游 patch 已存到 `research/erofs_readmore_eof/patches/936aa701d82d.patch`
（`research/` 仅本地保留）。

### 4. 与 Batch 40 的同文件共存

Batch 40 在同一文件里有 7 步（`compress.h` 的请求结构、两个
`erofs_allocpage()`、collector 与请求初始化器、collection teardown），本组的
三行锚点与其中任何一个都不重叠 ⇒ 无顺序约束、无 trap-5 暴露。
本组也不自带 shape probe：它只有一步上游形状改写，而 `replace_once` 先查 `new`
块，所以自带该提交的树直接 `already_present` 且保持逐字节相同。

### 5. 顺手补的两个口子

1. **`tests/smoke.sh` 从来没断言过 `fs/erofs/zdata.c` 的回滚。** Batch 40 是第一个
   写该文件的组（3 步），但 smoke 的回滚清单只列了 `fs/file.c`、drm、
   `mm/filemap.c`、`mm/swap.c`、`mm/page_io.c`、`mm/truncate.c`、
   `include/linux/mm.h`。实测回滚后该文件逐字节还原，已按仓库惯例（"第一个写 X 的
   批次"注释 + `diff -q` 断言）补上。
2. **`module.conf` 里 Batch 40 遗留的措辞。** `ABK_MODULE_DESCRIPTION` 与 core 子
   描述各有一句 `The request that prompted the batch -- whether any erofs patch
   could speed up zram compression -- is answered no: ...`，是工作日志式归因。
   Batch 45 的清扫只覆盖了中文措辞，英文叙述漏了。已按 AGENTS.md 规范改成
   "Whether erofs can speed up zram compression is answered no: ..."（问题作为
   设计事实陈述）。同处另有一句仍把 android15-6.6 zram backport 描述成落在
   `5.15.167 GKI baseline` 上 —— Batch 44 撤基线时漏的第 5 处，已改为
   `android13-5.15-lts`。

### 6. 验证

六道门禁，四档实测（参考树 `build/abk-trees/216`，SUBLEVEL 216）：

```text
python3 -m py_compile scripts/*.py tests/*.py      OK
bash -n setup.sh scripts/*.sh tests/*.sh tools/*.sh ksu/*/*.sh   OK
python3 tests/stable_5_15_test.py                   all checks passed
python3 tests/step_audit.py build/abk-trees/216     STEP AUDIT OK (92 组)
python3 tests/implementation_audit.py build/abk-trees/216   IMPLEMENTATION AUDIT OK
bash tests/smoke.sh build/abk-trees/216            SMOKE OK
```

单测新增 `test_batch46_erofs_readmore_eof()`（26 条断言）：组已注册、只拥有
`fs/erofs/zdata.c`、一步 required、`new` 不在 `old` 内、无 ABK 标记、锚点够不着
`backmost`、锚点起于映射范围行、三行里只有 `while` 行改变、EOF 测试是**第二个**
合取项且 `cur >= end` 仍在、上界与 EOF 测试都写对、落地、二次 pass
`already_present` 且逐字节相同、自带该提交的树（上游自己的 `(f, rac, backmost)`
签名形状）也报 `already_present` 且不被重写、锚点缺失时降级且不写盘。

`implementation_audit.py` 三处钉住：`REQUIRED_CONTENT` 钉整条合取条件 +
`cur < i_size_read(inode)`；`REQUIRED_ABSENT` 钉 `zdata.c` 不得出现 ABK 标记；
`REQUIRED_IN_FUNCTION` 在 `z_erofs_pcluster_readmore()` 体内同时要求合取条件与
映射范围行、并**禁止**两条形状：裸的 `while (cur >= end) {`，以及
`	while ((cur >= end) || (cur < i_size_read(inode))) {
` —— 后者是极性错误，
它是 `cur >= end` 的**超集**，pathological 循环会活过这次修复而 guard 仍读作存在。

`tests/sublevel_matrix.py`：`stable_backport_core` 66 → **67**，
`PRE_APPLIED` / `KNOWN_DEBT` 不变（无 `Cc: stable`，不可能先到）。
smoke 的 pass1 `{'already_present': 8, 'applied': 59}` 合计 67，与矩阵一致。

**尚未做的**：ABK CI 编译闸门未跑，真机未验证。
<a id="batch-45"></a>

## Batch 45(文档规范清扫,无新增组)

主题：**把本仓库的文档改成面向外部读者,而不是工作日志**。`scripts/*.py`、
`tests/*`、`module.conf` 一行未动 ⇒ 91 个组、`GROUP_COUNTS`、
`ABK_MODULE_VERSION`（保持 **0.48.0**）全部不变,与 Batch 43 同为纯政策/文档批次。

### 1. 规则

`AGENTS.md` 的 "Source-of-truth docs" 里 `CHANGELOG.md` 那一条新增写作规范,
适用范围是**本仓库发布的每一份文档**（`CHANGELOG.md`、`plan.md` 的批次索引行、
`docs/survey_*` 等）,不是只针对新写的内容:

- 不写归因 —— 去掉 `用户要求：…` / `维护者要求：…`;
- 不用第一人称 —— `我` / `我们` / `笔者`;
- 不写 `已与用户确认` / `未代用户删除` 这类过程叙述;
- **需求是一件设计事实,就按设计事实写**:"目标:只维护 `android13-5.15-lts`",
  而不是"用户要求只维护 lts"。

两条豁免写进规则本身,免得后来者误删:「用户」在 *userspace* / *终端用户* 意义
上是技术术语（`fs/file.c` 的 fd table、`kernfs` 的用户态写入者等处大量出现）;
`自我 DoS` 这类 `自我` 是 self- 的技术前缀,不是第一人称。

### 2. 清扫范围与结果

扫的是全部发布文件的类型（`*.md` / `*.py` / `*.sh` / `*.conf` /
`*.properties` / `*.rule` / `*.bp` / `*.bzl` / `*.txt`），排除 `build/`、
`research/` 这类 git-ignored 本地目录。命中 5 行,全部改掉:

| 位置 | 改前 | 改后 |
|---|---|---|
| `plan.md` Batch 38 索引 | （用户要求「该 PR 的优化全部默认开启」） | （本条 PR 的优化全部默认开启） |
| `plan.md` Batch 37 索引 | （用户拍板「6、7 收益不高难度大」） | （6、7 收益不高、难度大） |
| `plan.md` Batch 37 索引 | 无 KABI 槽可用,经用户确认接受 | 无 KABI 槽可用,予以接受 |
| `plan.md` Batch 37 索引 | 我们的 skip 判定在扫描**内** | 本模块的 skip 判定在扫描**内** |
| `plan.md` companion v0.16.0 索引 | (先问过用户 A/B 两条路,最终确认「…」) | (A/B 两案比较后取「…」) |
| `docs/survey_popsicle_w_611.md` | 用户提出「从小米 17 Pro 内核分支…」 | **目标**:从小米 17 Pro 内核分支… |

其中 `plan.md` 的 companion v0.16.0 那条是唯一一处**删掉会丢信息**的:原文用
「问过用户 A/B 两条路」记录「这个取舍是被认真做过比较的」。改成「A/B 两案比较后
取」保留了这层信息,只去掉了对提问对象的指称。

Batch 43/44 里同类措辞在同一批前一次改动中已清（见 `CHANGELOG.md#batch-44` §1、
§3、§9 与 `#batch-43` §1）。

### 3. 验证与残留

- 复扫全部发布文件类型，归因/第一人称模式命中 **0**;
- `自我 DoS`（`CHANGELOG.md`）与 userspace 意义的「用户」为豁免项，保留；
- `py_compile` / `bash -n` / `stable_5_15_test.py` 与三道树级审计不受影响
  （本批不改任何代码），实测 `all checks passed`。

<a id="batch-44"></a>

## Batch 44(v0.48.0)

主题：**撤掉 `5.15.167 / .178 / .194`，只维护 `android13-5.15-lts` 滚动分支**。
本批次 `scripts/*.py` 的组一行未动 —— 91 个组、`GROUP_COUNTS`
（core 66 / perf 24 / display 1）、`KNOWN_DEBT`（空）全部保持。真正被改的是
**期望矩阵与门禁**，外加一份文档漂移修正。

### 1. 目标与范围判定

目标：只维护 `android13-5.15-lts` 滚动分支，撤掉 `5.15.167 / .178 / .194`
三个发布基线。

第一个问题是「这到底改不改 registry」。答案是**不改**，且证据是查出来的而不是
引用文档：

- `scripts/abk_backport_engine.py` 的 `sub_level` 只有 4 处：`:38` 存、
  `:309` 进报告字典、`:344` 进 markdown 行、CLI 贯通 `:371`→`:382`，
  **没有任何比较**；
- `scripts/stable_backport.sh` 的 family 门禁（`:29-46`）只按
  `VERSION.PATCHLEVEL` 分支，从不看 `SUBLEVEL`；`abk_stable_backport_sub_level()`
  （`:21-27`）读了之后原样传给 `--sub-level`，没有白名单；
- 全 `scripts/` 用正则 `["'](1[0-9]{2}|2[0-9]{2})["']` 扫数字 sublevel，
  命中 **0** —— 那些 `batchNN_*.py` 里的 167/178/194 全是注释与 docstring；
- 看起来「只匹配部分基线」的 shape probe（kstack 的 slot 2..8 RESERVE 运行段、
  `get_swappiness()` ACK hook、`swap_writepage()` frontswap hook、fd-table 的
  5.15.191 形状）全是**文本**探针，形状不认时输出 `blocked_by_shape`，
  没有一个读 Makefile 来决定是否写入。

所以 `AGENTS.md` 那句「引擎只按锚点门控」是真的，撤档不改变任何组的形态。

**为什么值得做**：CI 本来只编 lts —— `.github/workflows/abk-kernel-compile.yml`
派发的 payload 是 `sub_level: "X"` + `os_patch_level: "lts"`，`STATUS_CONTEXT`
就是 `ABK kernel compile (android13-5.15-lts)`，`ABK_JOB_PREFIX` 是
`5.15.X-android13-lts`。也就是说「支持四档」这句话此前只由
`tests/sublevel_matrix.py` 的四行 `PRE_APPLIED` 承载，而没有任何 CI 组合去
验证前三行。本批是让**已验证的事实追上文档的声明**，不是缩小覆盖面。

### 2. 期望矩阵（`tests/sublevel_matrix.py`）

- 删掉 `"167"` / `"178"` / `"194"` 三行 `PRE_APPLIED`，只留 lts 行；
- `DEFAULT_SUB_LEVEL` `"167"` → `"216"`；`SUPPORTED = tuple(PRE_APPLIED)`
  随之变成单元素，无需另改；
- `KNOWN_DEBT` 仍是空（每个组在受支持基线上都真的落地）；
- `pre_applied()` 的 `SystemExit` 从一行扩成自解释的四段：点名 Batch 44、说明
  唯一一行是滚动 lts 且按 Makefile SUBLEVEL 为键、给出「分支滚了 → 重新建键并
  逐项重新证明」的处方，并明确 `ABK_TEST_SUB_LEVEL` 不能替代重新证明。

lts 行的内容本身未动：core 9 组、perf 8 组、display 0 组 pre-applied，
与实测一致（core pass1 = 58 applied + 8 present，perf = 16 applied + 8
present，display = 1 applied）。

### 3. 滚动键的取舍

唯一一块需要拍板的设计：lts 是滚动分支，矩阵那一行的键怎么定。

- **维持以 Makefile `SUBLEVEL` 为键**；
- 否掉的是改成稳定 `lts` 标签 —— 那样 `pre_applied()` 会继续按旧行的答案回答，
  陈旧期望**静默通过**；而以 SUBLEVEL 为键时，roll 到 220 会让所有审计以
  `no expectation recorded for sublevel '220'; supported sublevels: 216`
  硬失败，强迫一次有意识的重新建键。

代价写在这里：每次 lts 前进都要改矩阵并重新证明。

### 4. 单测：把跨基线断言换成单基线等价物

`tests/stable_5_15_test.py` 原来的

```python
check("167 is the all-applied baseline for forward grafts",
      all(not sublevel_matrix.pre_applied("167", c)
          for c in registries if c != "stable_display_fix"))
```

撤档后会 `SystemExit`，必须重写。它守的东西在单基线世界里换了个更尖锐的
形式：**一个把本模块仍需要的组悄悄吃掉的 `PRE_APPLIED` 行，会让三道树级审计
全部变成空转却一片绿**。所以换成：

```python
only = sublevel_matrix.SUPPORTED[0]
for child, groups in registries.items():
    if child == "stable_display_fix":
        continue
    keys = {g.key for g in groups}
    leftover = keys - sublevel_matrix.pre_applied(only, child)
    check(f"{child} still really grafts on {only}", leftover, ...)
# display 是 revert，恒等式反向：滚动分支带 5.15.185，其组必须真的 apply
check("display revert really applies on the rolling baseline",
      not sublevel_matrix.pre_applied(only, "stable_display_fix"), ...)
check("the default baseline is a supported one",
      sublevel_matrix.DEFAULT_SUB_LEVEL in sublevel_matrix.SUPPORTED, ...)
```

顺带清掉硬编码 sublevel 的 fixture：`GraftContext(..., "167", ...)` 三处、
`sub_level="194"` 一处、`sub_level = "167"` 一处、autofdo 的
`SUBLEVEL = 167` Makefile fixture（连同它那条 `kernel_version=5.15.167`
断言）、以及把 `_BATCH31_PGTABLE_167` 改名为 `_BATCH31_PGTABLE_PRECOMMIT`
——那个 fixture 描述的是 commit 之前的 pgtable 形状，不是「167 的形状」。
`tests/implementation_audit.py:2157` 的 ctx sublevel 改用
`sublevel_matrix.DEFAULT_SUB_LEVEL`（并补上 `import sublevel_matrix`）。

### 5. 顺手堵两个洞

**(a) `tests/smoke.sh` 没有 SUPPORTED 预检。** 撤档后把一棵 194 的树喂给它，
脚本会先完整跑一遍 graft —— 真的把树改写一遍 —— 再在矩阵查询处 `SystemExit`。
两分钟白跑，外加一棵被动过的树。现在在 pass 1 **之前**就拒：

```
supported: 216
unsupported baseline 5.15.194; the lts row in tests/sublevel_matrix.py must be re-keyed and re-proven before this tree can be audited
exit=2
```

已实测：`.abk-orig` 快照数前后都是 0，即树未被触碰。
（第一版用了 `fail()`，但那个函数定义在 207 行、晚于检查块，会
`fail: command not found`；改成与紧邻上一支一致的 `echo >&2; exit 2`。）

**(b) `tests/step_audit.py:detect_sub_level()` 静默回落。** Makefile 缺失或
没有 SUBLEVEL 行时，它返回 `sublevel_matrix.DEFAULT_SUB_LEVEL`，而 `:559` 的
`SUB_LEVEL not in SUPPORTED` 成员检查**又恰好被同一个默认值满足** —— 等于用
一棵认不出的树去审 lts 的期望，而日志声称审的是那棵树。单基线下这是该审计
唯一可能看错树的路径，所以改成 `raise`。`detect_sub_level` 只有 `main()` 一处
调用，改动安全。

### 6. 取树与文档

- `tests/fetch_sublevel_tree.sh`：抬头只列 `android13-5.15-lts`，并写明这是
  滚动分支、重取后要重新建键；用法提示的 `sed -n '2,17p'` 跟着改成 `2,23p`；
- `tools/fetch_all_trees.sh`：只取 lts，并在最后自报「分支滚到 5.15.X 但
  `SUPPORTED` 是 216」的不一致；
- `docs/porting_policy.md`：`## Supported baselines` 整节重写（只剩一行表格，
  数字按当前 registry 重测），新增 `## Lts-only maintenance` 一节，写清重键
  处方与「CI 编译闸门**不**能替代本地树级审计」的理由；
- `AGENTS.md`：抬头改为「只维护 android13-5.15-lts」，新增 `## Lts-only
  maintenance` 一节，dry-run 示例的 `--sub-level` 改 216；
- `README.md` / `README_en.md`：支持基线块与本地验证命令的树路径；
- `module.conf`：`ABK_MODULE_DESCRIPTION` / `ABK_MODULE_SET_DESCRIPTION` 的
  基线表述；`ABK_MODULE_VERSION` / `ABK_MODULE_SET_VERSION` `0.47.0` →
  **`0.48.0`**；
- `docs/group_recipe.md`：`--sub-level 216`、「每档基线重复干跑」改为单基线下
  的取树指引；
- `docs/survey_erofs_upstream.md`（Batch 43 的产物）：§2 从「两个形状组」改为
  「受支持基线只有一个形状组」，保留三档作为 provenance 说明 —— 那些 delta
  是 `latest` 评估器同样会撞上的，也是当初钉住这些 commit 的方式；
- `scripts/stable_backport.sh` / `files/README.md`：overlay 注释里「在
  5.15.167/.178/.194 上是 no-op」改为历史陈述（门禁是文本标记，对任何树都成立）。

### 7. 顺带修掉一处与本批无关的文档漂移

`AGENTS.md` 原先两处写「`patches/` 和 `files/` 两个目录刻意留空」，但
`files/drivers/of/address.c` **真实存在**，且 `files/README.md` 自述它是
「唯一例外」。没有任何测试钉这条，所以漂移一直没有暴露。现已改为准确的
`### File payloads (the one exception)` 小节，说明它存在的理由（整文件 revert
上游 `ranges` flags parser rework，是锚点 graft 表达不了的一类改动）、它的文本
标记门禁、以及 `.abk-orig` 快照/回滚约定；同时保留「`patches/` 为空、不要再加
`.patch`」这条仍然成立的红线。

### 8. 验证

四道门禁，全在当前 registry 上跑过：

| 门禁 | 结果 |
|---|---|
| `python3 -m py_compile scripts/*.py tests/*.py` | 过 |
| `bash -n setup.sh scripts/*.sh tests/*.sh tools/*.sh ksu/*/*.sh` | 过 |
| `python3 tests/stable_5_15_test.py` | **all checks passed** |
| `python3 tests/step_audit.py build/abk-trees/216` | STEP AUDIT OK（91 组，二遍幂等） |
| `python3 tests/implementation_audit.py build/abk-trees/216` | IMPLEMENTATION AUDIT OK |
| `bash tests/smoke.sh build/abk-trees/216` | SMOKE OK（两遍 + 回滚逐字节） |

**反向检查**（证明撤档真的生效、且报错清楚而不是静默通过）：

| 命令 | 结果 |
|---|---|
| `python3 tests/sublevel_matrix.py 194` | exit 1，报 `supported sublevels: 216` + 重键指引 |
| `python3 tests/step_audit.py build/abk-trees/194` | exit 1，报 `no expectation matrix for 5.15.194` |
| `bash tests/smoke.sh build/abk-trees/194` | exit 2，**在 pass 1 之前**拒绝；树未被触碰 |

另外：重取后的四棵树各 92 个文件，`fs/erofs/` 五个文件已到位（改用前是
Batch 40 的组会在四档上失败的空目录状态）。

### 9. 已知风险（写明而不是略过）

1. **CI 编译闸门抓不到矩阵漂移。** 它把 `already_present` 归入
   `GOOD_STATUSES`（`:430`）并且从不读矩阵，所以「lts 吸收了某 commit、而该组
   不在 `PRE_APPLIED`」这一类漂移在 CI 上永远绿，而唯一能抓到的树级审计从来
   不在 CI 里跑。**每次重取 lts 之后跑本地 `step_audit` / `implementation_audit` /
   `smoke` 是强制项。**
2. **滚动前进必然震断门禁。** 这是 SUBLEVEL 为键的故意代价；`tools/fetch_all_trees.sh`
   会在取树时给出提示，但提示不等于重新证明。
3. **未做**：`build/abk-trees/{167,178,194}` 三个旧夹具仍在原处（git-ignored 的
   本地文件，不随仓库发布）；ABK CI 编译闸门未跑；真机未验证 —— 本批不改 graft
   形态，真机行为与 v0.47.0 逐场景相同，但这只是推论，不是实测。
4. `docs/porting_policy.md` 里指向 `build.yml KNOWN_KERNEL_PAIRS` 的引用已随
   重写移除（该文件在 ABK 仓库，不在此仓库；本仓库只有
   `abk-kernel-compile.yml`）。

<a id="batch-43"></a>

## Batch 43(政策变更，无新增组)

主题：**撤销 `fs/f2fs` / `drivers/scsi/ufs` 两条 sibling 红线，换为注入顺序硬
约束**。本批次 `scripts/*.py` 与 `tests/*` 一行未动 ⇒ `GROUP_COUNTS` 不变
（core 66 / perf 24 / display 1）、无新 `PatchGroup`、无新 Kconfig，
`ABK_MODULE_VERSION` 保持 **0.47.0** 不递增（按 `plan.md` 抬头惯例，只有真正
落地 graft 的批次才 bump）。

### 1. 问题与目标

目标有两个，必须分开回答：**(a) 从小米 17 Pro 的内核分支
`MiCode/Xiaomi_Kernel_OpenSource` 的 `popsicle-w-oss` 里，有没有可移植的
**f2fs** 优化（用以改善 `/data` 读取）；(b) 能不能撤掉 `fs/f2fs` /
`drivers/scsi/ufs` 的写入限制。

### 2. popsicle-w-oss 复核实测：没有 f2fs 载体

仓库既有的 `docs/survey_popsicle_w_611.md` 断言「`fs/` 整目录不在库内」。本次
把它从推断升级为计数 —— GitHub API 拉整棵递归树（`?recursive=1`，返回
`truncated: False`，非截断），结果：

| 度量 | 实测值 |
|---|---|
| 全树条目（非截断） | **2686** |
| `modules.bzl` 个数（kleaf 片段标记） | **141** |
| `fs/` 条目 | **0** |
| `block/` 条目 | **0** |
| `crypto/` 条目 | **0** |
| `mm/` 条目 | **2**（`modules.bzl`、`zsmalloc.c`） |
| `drivers/scsi/` 条目 | **2**（`modules.bzl`、`sg.c`） |
| 路径含 `f2fs` 的条目 | **0** |

即这不是「f2fs 少几个文件」，而是**整棵 `fs/` 树不存在**；`blocks/`、`crypto/`
同样为 0。合理解释：`popsicle-w-oss` 是 bazel/kleaf 的 out-of-tree 模块片段树
（141 个 `modules.bzl`），GKI 公共内核的 `fs/`、`block/`、`crypto/`、`mm/` 主体
由 AOSP 侧单独提供，小米仓库只放高通自研胶水。`git ls-remote --heads` 得 267
个分支，其中相关的只有 `popsicle-w-oss` 与 `sunstone-u-oss`，**没有
f2fs/common 源分支**。

存储侧仅存三份文件，逐条判定：

- `mm/zsmalloc.c`（57806 B）—— zram，不是 f2fs；链长与多算法本模块
  Batch 4/6 已覆盖；
- `drivers/ufs/host/ufs-qcom.c`（172220 B）、`ufs-qcom.h`、
  `ufshcd-crypto-qti.c` —— 高通 SoC 专用胶水，**且没有 `ufshcd.c` 核心**
  （核心在 AOSP GKI），AOSP GKI 上无锚点，与既有 survey 第 1/8 行结论一致。

**结论 (a)：从该分支一个 f2fs 候选也取不到。** 「解除红线」没有「为了搬小米
的 f2fs」这个收益支撑。

### 3. f2fs 优化的正源

`/data` 在 android13-5.15 上就是 f2fs，读性能的真实杠杆在**上游**：
`docs/batch8_long_term.md` C 节原「属于 sibling suite」的三条随红线撤销变成本
模块合法候选，来源一律取 android15-6.6 / 5.15.y stable，其中
**`f2fs_lookup_mode_perf` 投入最小**（casefold 目录线性 fallback 回退 → 6.6 的
`lookup_mode=perf` hash-only 路径），最值得先做；`f2fs_readonly_large_folio`
需先有 `large_folio_mthp_substrate` 基建；`ufs_command_priority_rt` 依赖硬件。
本模块范围内、不属 f2fs 的 `/data` 读路径杠杆（`mm/` readahead、
`block/elevator.c`、`fs/erofs`）已由 Batch 9-1 / Batch 42 / Batch 40 覆盖，
继续维持。

### 4. 红线撤销后换成什么（本批次的实际改动）

撤掉的不是一条边界，而是把它换成一条**顺序硬约束**。原因写死在
`docs/porting_policy.md` 的三模块契约里：`ABK_F2FS_FIX_MODULE` 的四条 rollback
子模块（`storage_ufs_rollback` / `storage_block_rollback` /
`storage_f2fs_rollback` / `storage_common_fixups`）回滚靠
`git apply --reverse --check`，patch context 钉在 `android13-5.15-2024-11_r14`；
本模块一旦先改写 f2fs/ufs 或 `block/` 的 F2FS 区域，它的反打就失败。原先
「Keep footprint disjoint（保持不相交）」因此改为「**必须能检测到重叠**」——
重叠不再被政策阻止，就得靠审查。任何落在该重叠里的新组须同时满足：重查 suite
的 patch context 可反打、在每个携带该 suite 的组合里都排在其后、
`block/blk-mq.c` 的 hunk 继续留在 `blk_mq_hctx_notify_offline()`
（那是历史上唯一真实共享文件，保持不清）。`implementation_audit.py` /
`step_audit.py` 都不建模第二注入者，所以这是**人工审查项**。当前无组落在
重叠里，故这是已记录的约束而非当前故障。

改动清单（纯文档）：

| 文件 | 改动 |
|---|---|
| `AGENTS.md` | Red lines 的 "Do not touch `fs/f2fs` or `drivers/scsi/ufs`" → "Storage lanes are open"，并写清新顺序约束；Composition order 补「Batch 43 把存储顺序从客气变成唯一可组合配置」 |
| `docs/porting_policy.md` | 三模块顺序 item 1 展开约束；`Footprint disjointness` → `Footprint overlap`（含落地要求三条） |
| `docs/survey_suite_absorption.md` | §5 第一条从「off limits」改为「Batch 43 起开放 + 顺序约束」 |
| `docs/batch8_long_term.md` | C 节改题「存储路径候选（f2fs / UFS，Batch 43 起开放）」并注明来源是上游不是小米；执行顺序第 4 条重写并给出候选排序 |
| `plan.md` | 禁区清单该行改为「Batch 43 撤销 + 换成什么」；新增 Batch 43 索引行 |
| `docs/survey_popsicle_w_611.md` | 补「复核实测（2026-09-26）」一节，含上表与结论 (a) |
| `scripts/stable_backport.sh` | 抬头 composition 注释 item 1 展开为「不是客气，是唯一可组合配置」 |

`scripts/abk_common.py` 的 `F2FS_BLOCK_MONTHLY_SENTINEL` 注释与
`public.md` 的注入说明仍然成立，未改。

### 5. 验证

- `py_compile` / `bash -n` 不涉及（无代码改动）；
- 单元测试 `tests/stable_5_15_test.py` 不改也不应改 —— `GROUP_COUNTS` 与
  `PRE_APPLIED` 均未变，矩阵与注册表仍一致；
- 三道树级审计（`step_audit.py` / `implementation_audit.py` / `smoke.sh`）对
  已嫁接树行为不变，因为没有 graft 变化；
- 复核实测计数可由
  `curl -s ".../git/trees/<sha>?recursive=1"` 复现（sha
  `45705be1220b4cfa8100516ad86711656c0b634e`）。

### 6. 未验证 / 未做

- **ABK F2FS suite 与打开后的共存从未实测**：没有跑过「本模块含 f2fs 组 +
  ABK_F2FS_FIX_MODULE」这一组合的 CI，因为现在还没有这样的组。§4 的三条要求
  是设计约束，不是已验证行为；真落地第一条 f2fs 组时应同时跑该组合。
- 没有注册任何 f2fs/UFS 组，因此 `/data` 读取性能**没有任何本批次带来的
  变化**，也不主张任何提速。
- `popsicle-w-oss` 只做了树结构与文件计数，未逐行审计那三份存储文件的内容
  （判定「不可移植」依据的是载体不存在与 SoC 专用性，不是内容缺陷）。

<a id="batch-42"></a>

## Batch 42(v0.47.0)

主题：**把 WALT `smart_freq` 四件套里唯一没落地的那件补上 —— `freq_cap[]` → `freq = min(freq, cap)`
上限钳制**。落地 **1 组**（`scripts/batch42_perf_schedutil_smart_cap.py`，perf 23 → **24**，
模块 `0.46.0` → `0.47.0`），组名 `schedutil_smart_cap`，落点 `kernel/sched/cpufreq_schedutil.c`，
hook `android_vh_cpufreq_resolve_freq`。

> **编号说明（与需求的原话不一致，属账目冲突而非设计变更）**：需求写的是「Batch 40,
> v0.44.0 → 0.45.0」，但本仓库当时已经落了两批 —— Batch 40 = `erofs_readahead_relaxed_gfp`
> (v0.45.0)、Batch 41 = `vm_kcompressd_swapout` (v0.46.0)。复用 `Batch 40` 会让同一个编号指向
> 两个不同组，所以本批取 `Batch 42`、版本 `0.46.0` → `0.47.0`。组名、落点、旋钮名、语义、
> 闸门与需求逐条一致，未自行扩张。

### 1. 补的是哪一半，以及它从来没有落地的原因

`CHANGELOG.md#batch-10-2` 的 Batch 10-2 设计草案把范围定为「reason 选举 + 去激活迟回 +
**freq 上限钳制** + per-cluster 阈值表」四件。`schedutil_smart_policy`（Batch 10-2/10-4c/10-5）
落地的是前两件（per-policy 持续高载 reason 选举 + resolve 时抬底的 floor），**上限钳制那一件
从设计草案起就写着、从未实现**。本批只补这一件，不多做。

上游出处（行号指 `research/popsicle_w_oss/walt_extract/` 的抽取件）：

| 位置 | 内容 | 本批对应物 |
|---|---|---|
| `smart_freq.c:433` `smart_freq_update_one_cluster()` | `max_cap` 初值取 `NO_REASON_SMART_FREQ` 的 `freq_allowed`，只有某 reason 仍活着才向 `max_possible_freq` 长；结果发布为 `freq_cap[SMART_FREQ][cluster->id]` | `abk_sc_policies[policy->cpu]` 的 `released`/`capped` 二态阶梯 |
| `smart_freq.c:505` `#define UNCAP_THRES 300000000` / `UTIL_THRESHOLD 90` | 「持续」的两个常量 | `abk_sc_hold_ms`(默认 300) / `abk_sc_entry_pct`(默认 90) |
| `cpufreq_walt.c:264` `get_smart_freq_limit()` | `if (freq > smart_freq) { freq = smart_freq; ... }` | `*target_freq = cap;` 一行照搬 |

挂点沿用 `research/popsicle_w_oss/walt_pelt_survey.md` §3B 的结论：`android_vh_cpufreq_resolve_freq`
的调用点在 `drivers/cpufreq/cpufreq.c` 的 `__resolve_freq()` 里，位于 policy min/max clamp 之后、
查频表之前，**fast_switch 与 slow 两路都覆盖** —— 这正是「smart_freq 上限钳制最佳落点」。
§4.1 列的四项可保留物 (a) reason 位图+去激活迟回、(b) `freq_cap[]`→`min()` 钳制、
(c) per-cluster 阈值表中，(a) 已由 `schedutil_smart_policy` 落地，**(b) 即本批**；(c) 不落 ——
5.15 cpufreq 没有 `walt_sched_cluster`，按 cpufreq policy 取状态是等价且更小的形态。

### 2. 语义（按需求逐条，未扩张）

- `cap = mult_frac(policy->cpuinfo.max_freq, abk_sc_cap_pct, 100)`；`cap_pct > 100` 一律按 100 算。
- 目标频率 `> cap` 且未放开 → 压到 `cap`，并记下这次「高于 cap」的请求时间戳。
- **放开判据是频率请求方向驱动**：最近一次被压制的请求**仍然**高于 `cap`，且这种状态**连续**持续
  `abk_sc_hold_ms`（上游 `UNCAP_THRES`）= 持续需求 → 放开通涨到 100%。
- 一次 `target <= cap` 的请求把时间戳清零（窗口要求「连续」），**但不收回已放开的 cap** ——
  否则一帧之间的塌陷就会把一场持续会话已经放开的 cap 重新压上。
- `util` 跌破 `abk_sc_release_pct` 并保持 `abk_sc_release_ms` → 收回 cap、清时间戳。
- `abk_sc_entry_pct`（上游 `UTIL_THRESHOLD`）只喂 `abk_sc_boosting` 那个只读 reason 位图
  （上游 `thres_based_uncap()` 的判定，逐窗重算、不锁存），**不 gate 任何决策**。

旋钮全部在 `/sys/module/cpufreq_schedutil/parameters/`，0644：

| 旋钮 | 默认 | 含义 |
|---|---|---|
| `abk_sc_enable` (bool) | `false` | 总开关 |
| `abk_sc_cap_pct` (uint) | `100` | 上限占 `cpuinfo.max_freq` 百分比，100 = 不压 |
| `abk_sc_hold_ms` (uint) | `300` | = 上游 `UNCAP_THRES`（300 ms） |
| `abk_sc_entry_pct` (uint) | `90` | = 上游 `UTIL_THRESHOLD` |
| `abk_sc_release_pct` (uint) | `70` | 全 policy CPU 都低于它才算退让 |
| `abk_sc_release_ms` (uint) | `250` | 退让保持这么久才收回 cap |

只读诊断两个（0444）：`abk_sc_boosting`（当前持有上游形状 reason 的 CPU 位图）、
`abk_sc_capped`（当前被压制的 policy 位图，按 `policy->cpu` 编号，一个三核大簇只置一位）。
全部 `abk_sc_` 前缀，与既有 `abk_sf_` 零重名 —— 同一 TU 里两个同名函数是编译错误而不是第二意见，
所以 `abk_sc_dvfs_owned()` 是 `abk_sf_dvfs_owned()` 的本 payload 私有副本（已在注释里点明）。

### 3. 死区教训：为什么放开判据不用 util 时间窗（需求第 4 条，硬性）

`abk_sc_resolve_freq` 上面的注释块以 `ABK_SC_RELEASE IS NOT A UTIL WINDOW` 开头，逐字引用了这条
教训及其成因：`schedutil_smart_policy` 第一种形态按 util 时间窗退出（≥90% 进入、≥70% 续期、
连续 250ms <70% 才退出），**实机上它造成 70%–90% 死区** —— 滑动/后台负载把 util 稳在 75–85%，
退出窗口永不成立，reason 永不清除，频率被摁住不降（实测复现过）。

所以本批的放开判据**只看频率请求方向**。剩下的那个 util 窗口只负责**另一侧**：把一个**已经放开**的
cap 重新收回。这个不对称是刻意的，也是安全的那一侧 —— **一个只能让功能重新上线的窗口不可能把频率
摁住不放**，于是旧故障形态在这里没有可咬的东西：util 稳在 75–85% 时请求窗口照常开，cap 被放开，
频率是自由的。单测与 `implementation_audit` 都把这一点钉住了：`abk_sc_resolve_freq` 的函数体
`must_not_have` 里列了 `util * 100 >= cap * abk_sc_entry_pct` 与 `abk_sc_entry_pct` 本身。

### 4. 与 `schedutil_smart_policy` 的耦合：cap 先于 floor，且 cap 得赢

两者注册同一个 hook、同一个文件，而 `android_vh` 探针**按注册顺序执行**（5.15
`tracepoint_add_func()` 在相同 prio 下 FIFO 追加，`__DO_TRACE()` 从头走链表）。需求规定
「cap 先于 floor」：floor 先跑会把目标抬到 cap 之上，cap 再压就压不到它了。两者都是
`late_initcall`、又在同一个 TU，所以在 TU 内就是文本顺序 —— 于是本 payload 被嫁接在
`cpufreq_governor_init(schedutil_gov);` **这一行的前面**（floor 跟在它后面追加）。

这个位置同时是三件事的唯一解：

1. 文本上先于 floor payload ⇒ cap 的 `late_initcall` 先跑 ⇒ clamp 是 floor 看到的第一个值；
2. 与引擎先跑哪个组无关（两个顺序收敛到同一个文件，单测双向断言）；
3. **对两个组都幂等**。若改成接在锚点之后，本 payload 就落在锚点与 floor payload 之间，
   第二遍时 floor 组的 `new` 不再匹配而它的 `old`（同一行）仍匹配 ⇒ 再 append 一份 floor ——
   正是 group_recipe §2 trap 5（Batch 21 的 `psi_account_irqtime()` 重复定义事故）。
   `step_audit.py` 的 patched-tree 断言能抓到它，单测也用双向顺序断言钉住。

「cap 先跑」本身还不够：floor 后跑且只会抬。所以 cap 在 `late_initcall_sync`（7s，排在所有
7 级条目之后，含 floor 的 `late_initcall`）再注册一个尾探针，**只在本趟已经压过、且有后来的探针
把目标抬回 cap 之上时**重压回 cap —— cap 生效时 floor 让位。之所以在 cap 这一侧实现而不是去改
floor payload：floor payload 是 Batch 10-5 的字节冻结迁移锚点，改它会让已嫁接的树同时不匹配
`has_current_policy` 也不匹配 `has_legacy_policy`，于是 `has_unknown_policy()` 判它「不可命名」整组
`blocked_by_shape`，把每棵已嫁接的树都堵死。两者各自的只读节点（`abk_sc_capped` /
`abk_sf_boosting`）让人能看见当前谁在管事，不用再靠频率猜。

### 5. 闸门（一条不少，否则就是 Batch 10-4c 棘轮事故重演）

`abk_sc_owns()` 是两趟探针共用的前置，四条全在其中：

1. `abk_sc_enable` 默认 `false`；
2. `abk_sc_dvfs_owned()`：`policy->governor` 名不是 `"schedutil"` 直接 return（vendor FAS/WALT
   以 `min == max == 自己的目标` 驱动 cpufreq，压它等于把它变成锁频）；
3. `policy->min == policy->max` 拒绝（thermal / perf cap 把范围塌成单点的同一死路）；
4. `cap <= policy->min` 或 `cap >= policy->max` 直接 return —— `__resolve_freq()` 自己的
   `[policy->min, policy->max]` clamp 已经满足前者，后者没有可压区间，应用任何一个都是锁频。

### 6. 状态与并发

per-**policy**（不是 per-CPU）状态 + `raw_spinlock_t`：`__resolve_freq()` 在 `fast_switch` 路径上、
在 `rq->lock` 下被同一 policy 的多个 CPU 并发调用，共享 policy 的两个 CPU 必须看到同一把阶梯，
而不是两把。**没有抄社区 schedhorizon fork 那个无锁 `current_step` 的写法** —— 那个实现带类型
不匹配、阈值表长度自相矛盾、调试打印残留，一处都没搬。tick 侧只写自己 CPU 的条目；`abk_sc_cooled()`
在 `p->lock` 外读这些值（两个方向都只朝「已退让」移动，陈旧读最多晚一个 tick），并在需求第 6 条
之外顺手解决了 NO_HZ_IDLE：退让判据由 `jiffies` 与"最后一次 ≥ release_pct 的 tick 时刻"相减得出，
空闲 CPU 不打 tick 也会到期，不是靠 tick 推进的窗口（`schedutil_smart_policy` 曾在这一点上把 flag
锁到 CPU 重新忙碌）。

### 7. 质量红线

- 不碰 iowait boost、不碰 `arch_scale_freq_invariant()`；不加 Kconfig（`config_gate_audit.py` 的
  新增门因此为 0）；不动任何 KABI/结构体 —— 嫁接文件的非 static 顶层声明数、`EXPORT_SYMBOL` 数
  (0)、`ANDROID_KABI` 数 (0) 与嫁接前逐项相同 ⇒ `abi_symbollist` 不变。
- 每步 `replace_once` 精确锚点；`ABK stable_515_backport:` marker 只加在模块自产行上。
- 两个 `kcalloc()` 配 `kfree()`；除"hook 不可用"的 `pr_warn` 与一条自述 `pr_info` 外
  **无任何 `pr_err`/`pr_debug`/`printk` 调试残留**（单测与 `implementation_audit` 双向钉住）。
- 树形不匹配就报 `blocked_by_shape`，不半 patch：`has_unknown_cap()` 遇到不可命名的 cap payload
  宁可整组拒写（与 batch10 的 `has_unknown_policy()` 同一个理由），include 块形状不认识时 required
  锚点不中 ⇒ `apply_steps` 事务性回滚，一字不写。

### 8. 验证结果（如实报告）

| 门禁 | 167 | 178 | 194 | 216 |
|---|---|---|---|---|
| `tests/stable_5_15_test.py` | 全绿（含本批 63 项新断言） | 同左 | 同左 | 同左 |
| `tests/step_audit.py` | STEP AUDIT OK | STEP AUDIT OK | STEP AUDIT OK | STEP AUDIT OK |
| `tests/implementation_audit.py` | IMPLEMENTATION AUDIT OK | 同左 | 同左 | 同左 |
| `tests/smoke.sh` | SMOKE OK | SMOKE OK | SMOKE OK | SMOKE OK |
| perf 子 child dry-run | `schedutil_smart_cap: applied` | 同左 | 同左 | 同左 |

- `python3 -m py_compile scripts/*.py tests/*.py`、`bash -n setup.sh scripts/*.sh tests/*.sh
  tools/*.sh ksu/*/*.sh` 均通过。
- `tests/sublevel_matrix.py` `GROUP_COUNTS["stable_perf_backport"]` 23 → **24**；`PRE_APPLIED` /
  `KNOWN_DEBT` 不变（本组是本模块自己的 payload，四条基线都不可能自带它），四档 dry-run 全是
  `applied`，没有 `blocked_by_shape`。
- `implementation_audit.py` 为本组新增 `REQUIRED_CONTENT` 25 条、`REQUIRED_IN_FUNCTION` 5 项
  （含 `abk_sc_resolve_freq` / `abk_sc_reassert_freq` 的 `must_not_have`：`pr_info(`、`pr_err(`、
  `printk(`、`uclamp`、以及 util 时间窗 idiom），另加 `abk_sc_init` 的 `must_not_have pr_err(/pr_debug(`。
- `tests/smoke.sh` 四档通过，rollback 逐字节还原。

**ABK CI 编译闸门未跑**：那是在 ABK 仓库的 `build.yml` 里、需要 API key 与完整内核构建的外部工作流，
本机没有。能做的是静态等价论证（见 §7：无新增导出符号、无 KABI、无 Kconfig），以及复用 batch10
同一挂点同一 include 集已在 CI 编过这一事实 —— 本 payload 只用那两个组已用的符号
（`mult_frac` / `strcmp` / `sprintf` / `kcalloc` / `register_trace_android_vh_*` /
`cpu_util_cfs` / `arch_scale_cpu_capacity` / `for_each_*cpu` / `time_after` / `msecs_to_jiffies`），
外加 5.15 就有的 `late_initcall_sync` 与 `<linux/spinlock.h>`（本文件 pristine 侧第 408/516 行
已经在调 `raw_spin_lock()` / `raw_spin_lock_irqsave()`，第 30 行已在用 `raw_spinlock_t`，所以锁族
与 `sprintf`/`kcalloc`/`for_each_*cpu` 的可见性由既有代码保证，不需要新增 include）。**这不能替代 CI，需在 CI 上复跑编译确认。**

**config_gate_audit 在补丁树上失败一处，且与本批无关**：
`mm/page_alloc.c:1403` 的 `CONFIG_HIGHMEM` 在 `research/config_audit/vermeer-5.15.216-ci.config`
里是absent。已用 `git archive HEAD` 取 pristine 模块在同一棵补丁树上复现**完全相同**的失败，
确认是 `AGENTS.md` 明说的「拿旧 `.config` 跑会（正确地）报 tier/config 矛盾」：那份 `.config` 是
v0.23.0（Batch 18）的真机构建产物，之后的批次新增了 tier。本批不新增任何 Kconfig 符号，对它既无
贡献也无恶化。

### 9. 补漏：companion 的节点清单（交付后回填）

第一轮交付漏了 runtime companion：`ksu/abk_runtime_tunables` 的节点清单里只有 Batch 10-5
的 `abk_sf_enable` / `abk_sf_floor_pct` / `abk_sf_boosting` 三个，Batch 42 的 cap 一个都不显示
—— 真机 `action.sh status` 的日志（vermeer，companion v0.13.0）证实了这一点。已补齐：

- `action.sh`：新增 `abk_sc_enable` / `abk_sc_cap_pct` / `abk_sc_capped` / `abk_sc_boosting`
  四个 `abk_show_or_absent` 行。`abk_sc_capped` 按 `policy->cpu` 编号，是「cap 和 floor 谁在管事」
  的答案：`abk_sc_capped` 有位而 `abk_sf_boosting` 全 0，就是 cap 在压。
- `common.sh` 的 `abk_report_dvfs_state()`：开机那一行补上 `abk_sc_enable=` / `abk_sc_capped=`；
  实测两种内核下分别打 `... abk_sc_enable=N abk_sc_capped=0x0` 与 `... abk_sc_enable=absent
  abk_sc_capped=absent`。
- `abk_apply_sched_knobs()` + `abk_known_keys()` + `tunables.conf`：新增五个可写旋钮
  （`abk_sc_enable`/`abk_sc_cap_pct`/`abk_sc_hold_ms`/`abk_sc_release_pct`/`abk_sc_release_ms`），
  默认同样写死 0（与 floor 一致：内核默认关，companion 也声明关，避免一个"armed 的谎言"）。
  **必须同时登记进 `abk_known_keys()`**，否则 `abk_cfg_lint()` 每次开机都会 warn
  "unknown key ignored"，companion 就成了"看得见但驱动不了"。
- **`sched.abk_sc_entry_pct` 故意不给 knob**：它只喂只读的 `abk_sc_boosting` 选举、不 gate 任何
  决策，给一个可写副本会让人为了追 floor 那个 70-90% 死区去改一个改不动的数字。
- **本设备要求两个 enable 都置 1，并按「频带」而不是「拔河」理解**（既定约定）。真机实测：跑游戏时
  scheduler profile 把 policy 留在 **schedutil**，这正是两个载荷唯一接受的 governor；开机日志里
  三个 policy 是 `walt`，是因为那条 `dvfs:` 记录在 post-fs-data 打、profile 还没切 governor ——
  两句都成立，要调的是后面那个状态。最终配置 `floor_pct=85` / `cap_pct=95`，间隔 10 点。
- **`cap_pct` 必须大于 `floor_pct`，这条已从注释升级成单测断言**。cap 在 `late_initcall_sync`
  再注册一个尾探针，所以它跑在 floor 抬升**之后**；一旦 `cap_pct <= floor_pct`，每次
  `resolve_freq` 都是「floor 抬到 floor_pct → cap 压回 cap_pct」，簇在持续高载出现的那一刻被钉死在
  同一个频率上 —— 那正是 Batch 10-4c 的事故，也正是这个 cap 被写出来的原因。所以把 cap_pct 往下调
  去贴 floor_pct 不是「更大的 cap」，是锁频；想要更紧的天花板，先降 floor_pct 保住间隔。单测直接读
  `tunables.conf` 里的两个值，断言 `cap_pct - floor_pct >= 5`，并把不等式写进文件注释。
- 内核载荷的两个静态默认**保持 `false` 不动**：载荷层「出货即关」的红线、以及 `implementation_audit`
  的 `static bool abk_sc_enable = false;` 都不改，改的只有 companion 的 `tunables.conf`。这样已嫁接树的
  `has_current_policy()` / `has_current_cap()` 仍逐字匹配，不会掉进 `blocked_by_shape`。
- `module.prop` v0.13.0 → v0.14.0（versionCode 17 → 18），`common.sh` 的 `ABK_VERSION` 同步
  （单测钉住两者一致，历史上漂过一次）；README 补 5 行表格 + 一段 cap 说明。
- 单测新增 10 项断言：四个节点的显示、开机行读写的是 cap 自己的节点、五个 knob 都是 known key
  且都真的被 `abk_apply_sched_knobs` 驱动、`entry_pct` 在两层里都没有 knob、两层都写死关。
- 另在 `tests/implementation_audit.py` 与 `tests/sublevel_matrix.py` 无改动（本项不涉及 graft）。

### 10. 一个自己造出来的缺陷：Windows 文本模式把 LF 写成了 CRLF

补 companion 时用 `python3 Path.write_text()` 回写文件，Windows 上 `newline=None` 会把 `
`
翻成 `

`，于是 `ksu/abk_runtime_tunables/common.sh` 变成全 CRLF。后果不是"看起来不整齐"：

- harness 一 `. common.sh`，bash 就满屏 `$'
': command not found`，`abk_zram_supervisor_main`
  静默不跑，`supervisor_runs` 空串，单测在 `int('')` 上抛 ValueError。**这同时证明了它是由本轮
  改动引入的**：`/tmp/pristine_mod`（`git archive HEAD`，LF）在同一 harness 上 `supervisor_runs=4`。
- 更要紧的是 `scripts/build_ksu_module.py` 是按**工作树**打包的，所以一个 CRLF 的 `common.sh`
  会直接进 anykernel3 的 companion zip，Android 的 mksh 会像 bash 一样噎死 —— 正是
  `AGENTS.md`「bash -n 不是手机上跑的那个 shell」那一课。已实测打包产物：修复后
  `common.sh` crlf=0 / lf=905，打包幂等。

已把 8 个格式写坏的文件按 `.gitattributes` 的 `eol=lf`（索引 LF）全部归位，`.patch` 文件是
`-text` 且索引本就是 CRLF，未动。教训：在这个仓库里改文件用文本编辑器/Edit，不要用
`Path.write_text()`；`read_text`/`write_text` 这一对在 Windows 上不守恒。

doc 同步两处（`README.md` 的 companion 职责清单里补上 cap；`docs/porting_policy.md` §5 的
「不夺 DVFS 所有权」规则补上天花板那一侧，以及 per-policy raw spinlock 与「放开判据不能用 util
时间窗」两条，留给以后在同一文件加 cpufreq 组的人）。

**运行时未验证 —— 需刷带 payload 的内核后复测。** 当前真机 vermeer（Redmi K70 Pro，23113RKC6C）
刷的是 `5.15.216-android13-8-g5bfe2b8c1439`，该构建里 `abk_sf_*` 符号 **0 个**、且
`/sys/module/cpufreq_schedutil/parameters/` **整个目录都不存在** —— 这台机器上没有任何本模块的
payload，因此**不能声称在真机上验证过**。要做真机验证必须先用一个注入了
`stable_perf_backport` 的 build（ABK CI `after_patch` 产物）刷机，然后至少核查：两个
`abk_sc_*` 只读节点出现、默认 `applied` 后频率行为与嫁接前逐场景对比、以及 §3 那条死区是否真的
不再出现（util 稳在 75–85% 时 cap 是否如期放开）。**未做，不主张任何设备侧效果数字。**

---

<a id="batch-41"></a>

## Batch 41(v0.46.0)

主题：**kcompressd —— 把 kswapd 在 `swap_writepage()` 里的压缩/换出工作搬到 per-node 的
`kcompressd%d` kthread**。落地 **1 组**（`scripts/batch41_core_vm_kcompressd.py`，
core 65 → **66**，模块 `0.45.0` → `0.46.0`）；这是本模块第一个 `mm/page_io.c` 组。

上游是 [firelzrd/kcompressd-unofficial](https://github.com/firelzrd/kcompressd-unofficial) 的
**Kcompressd-Unofficial 0.5**（作者 Masahito Suzuki，fork 自 MediaTek 的 Kcompressd，作者
Qun-Wei Lin），补丁副本存 `research/upstream-5.15.y/patches/kcompressd-unofficial-0.5-linux6.12.44.patch`。
**上游只发行 6.12.44 / 6.18 / 7.1-rc1 三个内核的 patch，没有 5.15 版**，所以本批不是回移，
而是**改写载体**。交付时同时纠正 `plan.md` 里「kcompressd 这条线已由 Batch 10-1 接走」这个
**不成立**的判断：Batch 10-1 的 `zram_async_recompress` 卸载的是**已入库页的二次重压缩**（省已用内存），
kcompressd 卸载的是**首次换出时的压缩**（省回收延迟 / 分配停顿），两者对象不同，不互相覆盖。

### 1. `struct pglist_data` 被 KMI 完整钉死 —— 上游载体不可用（硬约束，已查实）

上游往 `struct pglist_data` 加 4 个字段（`kcompressd_wait` / `kcompressd` / `kcompress_fifo` /
`kcompress_fifo_lock`），位置在 `kswapd_failures` 之后、`#ifdef CONFIG_COMPACTION` 之前。这条路
在本树封死，证据（沿用前批做法：拉 `android/abi_gki_aarch64.xml` 逐结构核对，见 Batch 36 §1）：

- `android/abi_gki_aarch64.xml`（14.6 MB，本批从 `android13-5.15-lts` 重新拉取并直接解析，
  不是沿用前批结论）对 `struct pglist_data` **带完整布局**：`<class-decl name='pglist_data'
  size-in-bits='56320' ... filepath='include/linux/mmzone.h' line='1023'>`，22 个成员从
  `node_zones`(offset 0) 到 `totalreserve_pages`(offset 41280) **每一个都带
  `layout-offset-in-bits`**。上游那 4 个字段本应插在 `kswapd_failures`(offset 40768) 之后、
  `android_oem_data1`(offset 40832) 之前 —— 那会移动 `android_oem_data1` 及其后全部成员
  ⇒ KMI 破坏。**量化的破坏**：`wait_queue_head_t` 192 bit + `struct task_struct *` 64 bit +
  `struct kfifo`（5×`unsigned int`+指针，对齐到 32 B）256 bit + `spinlock_t` 32 bit = **544 bit
  (68 B)**，会让 `android_oem_data1` 的 offset 从 40832 推到 41376、其后 15 个成员全部平移，
  结构 `size-in-bits` 从 56320 变成 56864。XML 里该结构实际记了 30 个 `data-member`
  （22 个手写成员 + `_pad1_`/`_pad2_` 等展开项）。
- 该结构**没有 `ANDROID_KABI_RESERVE` 运行段**可花 —— 同一份 XML 里 `struct zone` 有
  `android_kabi_reserved1` … `android_kabi_reserved4`（4 个空槽，`size-in-bits=12800`），
  而 `pglist_data` 的成员名列表里 `reserve` 出现 6 次、全是 `lowmem_reserve` /
  `nr_reserved_highatomic` 这类语义字段，**一个 KABI 槽都没有**。
- 唯一看着空着的成员 `ANDROID_OEM_DATA(1)`（源码 `include/linux/mmzone.h:1075`，宏定义来自
  `include/linux/android_vendor.h`）经本批核实**正是 `u64 android_oem_data1`**，而且它在 XML 里
  有名字有 offset（40832 ⇒ 已计入 ABI）。宏本身 `#ifdef CONFIG_ANDROID_VENDOR_OEM_DATA`
  下才是这句，`#else` 分支展开为空 —— 8 字节单成员，塞不下 4 个字段，且归 OEM 私有，
  不是本模块能用的 KABI 槽。

### 2. 设计：7 个上游文件 → 本树 1 个文件，零结构体改动

整包载荷落 `mm/page_io.c`，照 Batch 10-1 的既有范式（「模块私有状态代替改内核结构体」——
Batch 10-1 用 `struct abk_zram_recomp_map` / `abk_zram_recomp_map_head` / `abk_zram_recomp_map_lock`
三件套装 per-device worker，docstring 原文 "no struct zram change"）：

| 上游 | 本树替代 |
|---|---|
| `struct pglist_data` 的 4 个字段 | `static struct abk_kcompressd_node abk_kcompressd[MAX_NUMNODES];`（`wait` / `task` / `fifo` / `lock`） |
| `mm/mm_init.c` 的 `init_waitqueue_head` | 静态 BSS 零初始化 + initcall 里 `init_waitqueue_head()` |
| `kswapd_run()` / `kswapd_stop()` 建/拆线程 | 一个 `late_initcall` 遍历 online node 建线程 |
| `kernel/sysctl.c` 的 `vm_table[]` 项 | 同一 initcall 里 `register_sysctl("vm", table)` |
| `include/linux/swap.h` 的 `extern int vm_kcompressd` | 变量 `static` 在 `mm/page_io.c` |

索引用 `page_to_nid(page)`，不是上游的 `NODE_DATA(numa_node_id())`：语义上更正确（FIFO 上的页归它
**自己**所在 node 的线程服务，压缩缓冲区也在本 node 上分配），并且不必为此新增
`#include <linux/topology.h>`。`MAX_NUMNODES` 的取值已核实：`arch/arm64/Kconfig:1290` 的
`NODES_SHIFT` 是 `range 1 10` / `default "4"` / `depends on NUMA`，而 `include/linux/numa.h`
在 5.15 还是 `#ifdef CONFIG_NODES_SHIFT` 的老形状（v6.3 才改成 `NODE_DATA(nid)->nr_pages` 那套），
所以要么 NUMA 关（=1），要么开（=16）；静态数组最多 16 × ~64 B ≈ 1 KB，零分配成本可忽略。
`kfifo_alloc()` 放在 initcall 里而不是把 `DECLARE_KFIFO` 内嵌进结构体，是为了守住「per-node 静态
足迹最小」；失败路径就是上游自己的处置——`pr_err` 后该 node 保持「无线程 → 同步」。

**`mm/vmscan.c` 一行不碰。** 附带收益：照抄上游会在本树漏建线程——android13-5.15 的
`kswapd_run()` 是 `void kswapd_run(int nid)`，**没有** `__meminit`，**没有** 6.x 的
`pgdat_kswapd_lock()` 包裹，而是 `if (pgdat->kswapd) return;` + Android 的
`trace_android_vh_kswapd_per_node(nid, &skip, true)`，`skip` 为真就提前 return。改用 initcall 后
这个陷阱直接消失。

**node 热插拔后新 node 拿不到线程**，`abk_kcompressd_store()` 读 `kcd->task == NULL` 就退回同步写。
这是已论证过的安全退化（不是 BUG、不是内存泄漏、不产生半打补丁状态）：`mm/vmscan.c` 不碰，没有地方
挂 memory notifier；代价只是那台新 node 上的回收线程得不到此项优化。

### 3. 六道准入门：上游 5 道 + 本模块自己的政策 1 道

上游 `kcompressd_store()` 的五道门，逐一在 5.15 上核实后处置；另加本模块政策一道（第 4 条）：

1. `current_is_kswapd()` —— 5.15 自带（`include/linux/swap.h:39-42`，`mm/vmscan.c` 自己用了 20 处），
   **原样保留**，且**不得放开到 direct reclaim**（详见 §5）。
2. `vm_kcompressd != 0` 且线程已起 —— 保留。`vm.kcompressd` 的**双重语义**照上游：`0` = 整个功能
   关闭；`>0` = FIFO 的**软上限**（提前多少个页就启动 head-drain），**不是队列容量**，物理容量恒为
   `ABK_KCOMPRESS_FIFO_SIZE 256`（上游写死在 `mmzone.h`）。默认 24、范围 0..256、mode 0644、
   `proc_dointvec_minmax` + `extra1 = SYSCTL_ZERO`。
3. `folio_test_anon()` → `PageAnon(page)` —— 只匿名页。
4. `mem_cgroup_zswap_writeback_enabled(folio_memcg(folio))` —— **5.15 无此符号，删掉**，换成
   **本模块自己的政策**：`memcg_is_dying(page_memcg(page))`（Batch 38 `memcg_dying_bailout` 加进
   `include/linux/memcontrol.h`）。这不是「上游有所以就抄」，是政策一致性：本模块的回收政策是
   「memcg 一旦进入拆除，回收就停」，kcompressd 是回收链上新出现的一个写者。零新 include 成本——
   `page_memcg()` 与 `memcg_is_dying()` 经 `mm/page_io.c` 已有的 `linux/swap.h` → `linux/memcontrol.h`
   已可达。
5. swap 设备「同步高效」：上游 `!zswap_is_enabled() && !(swp_swap_info(folio->swap)->flags &
   SWP_SYNCHRONOUS_IO)`。`zswap_is_enabled()` **5.15 无此符号**（5.15 还叫 `zswap_enabled()`，
   6.12 才改名成 `zswap_is_enabled()`）⇒ 换成 `frontswap_enabled()`——同一问题的 5.15 拼法，
   因为 5.15 的 zswap 是 frontswap 后端。**这道门在 zram 上是通的**（否则整套补丁在 Android 上就是
   空转），两份时代各自的证据：
   - **6.12**：`mm/swapfile.c` 用 `bdev_synchronous(si->bdev)`（queue 的 SYNC 标志）；zram 在
     `drivers/block/zram/zram_drv.c` 用 `BLK_FEAT_SYNCHRONOUS` limit 声明 ⇒ 置位。
   - **android13-5.15**：`mm/swapfile.c:3252` 是 `if (p->bdev && p->bdev->bd_disk->fops->rw_page)
     p->flags |= SWP_SYNCHRONOUS_IO;`，而 zram 在同一 `zram_drv.c` 里实现了
     `.rw_page = zram_rw_page` ⇒ **同样置位**。所以「纯 zram、没开 zswap」的 Android 设备上
     offload 真实生效。这道门的用意是排掉异步慢速设备（网络 swap、慢 SSD）——那种场合把提交搬到
     另一个线程只是把等待搬了个地方。
6. FIFO 深度检查 → 队列到软上限时走 **head-drain**（§4）。

### 4. 核心机制：FIFO 满时的顺序保持（Unofficial 相对 MediaTek 原版的主要改进，必须实现）

```
scoped_guard(spinlock_irqsave, &pgdat->kcompress_fifo_lock)      /* 5.15 手写成
    if (kfifo_len(&pgdat->kcompress_fifo) >= sysctl_kcompressd * sizeof(folio) &&
        unlikely(!kfifo_out(&pgdat->kcompress_fifo, &head, sizeof(folio))))
        return false;                    /* 出队失败 → 退回同步 */

get_page(folio)                          /* ← 承重墙，见 §5 */
ret = kfifo_in(&pgdat->kcompress_fifo, &folio, sizeof(folio));
if (likely(ret))  wake_up_interruptible(&pgdat->kcompressd_wait);
else              put_page(folio);

if (head)  do_swapout(head);             /* 把队头最老那个同步做掉，再返回 */
return ret;
```

即：**队列到软上限时，把队头最老那一页取出来同步做掉，再把新页塞进去**。MediaTek 原版是「新请求走
同步、老请求留在队列」，导致完成顺序与提交顺序颠倒 + 老数据饿死。Unofficial 的做法顺带得到背压：
队列满后每入队一个新页都要先阻塞等一次老页的同步写，等于满了就自动退化回接近同步，但顺序仍是
先到先服务。

`do_swapout()` 上游形态就是 5.15 `swap_writepage()` 后半段的照搬（构造 `writeback_control`
`WB_SYNC_NONE` / `nr_to_write=SWAP_CLUSTER_MAX` / `range_start=0` / `range_end=LLONG_MAX` /
`for_reclaim=1`；先试 frontswap/zswap，成功则 `set_page_writeback` + `unlock_page` +
`end_page_writeback`；否则 `__swap_writepage()`（其内部隐含解锁）；最后 `put_page`）。
kcompressd 线程本体照上游：`current->flags |= PF_MEMALLOC | PF_KSWAPD;` +
`wait_event_interruptible()` + `while (kfifo_out_locked(...)) do_swapout(page);`，
无节流、无批合并、无 cgroup 限速。上游注释原文说 `PF_KSWAPD` 是 "prevents Intel Graphics driver
from crashing the system in `i915_gem_shrinker_scan()`"；副作用是 shrinker 会把它当 kswapd 对待。

### 5. 两处本批对上游的修正（a：页锁；b：引用计数的源码级论证）

**(a) `do_swapout()` 必须自己 `lock_page(page)` —— 上游带着一个潜伏双解锁。**
静态分析没能闭合的页锁/PG_writeback 时序问题，四问都已在 android13-5.15 源码上查实：

| 问题 | 结论（源码位置） |
|---|---|
| stock zram rw_page 路径上 PG_writeback 由谁置位 | **`block/bdev.c` 的 `bdev_write_page()`**：`set_page_writeback(page)` 在 `ops->rw_page()` **之前**无条件调用（`bdev.c:370` on .216，`bdev.c:373` on 167/178/194）。`mm/page_io.c` 的 `bdev_write_page` 成功分支自己不调，所以在 `page_io.c` 里找是找不到的——它低一层 |
| 页锁最终由谁释放 | 同步路径下是同一个 `bdev_write_page()`（成功分支 `unlock_page(page)`；之后 `rw_page` 里 `zram_rw_page()` 成功时经 `page_endio()` → `end_page_writeback()` 只清 PG_writeback、不解锁）。**offload 路径下不是它**——页在 `__remove_mapping()` 失败后走 `cannot_free` → `keep_locked:`（`mm/vmscan.c:1874`），那一段**自己 `unlock_page()`** 再把页放回 LRU（标签名是历史遗留，实际执行解锁）。所以 kcompressd 接手时 `PG_locked` 已无人持有 |
| 搬到 kcompressd 线程后 (a)(b) 是否仍成立 | PG_writeback 仍由 `bdev_write_page()` 在 kcompressd 线程里置、由 `page_endio()` 清，链不变；但**页锁必须在 `do_swapout()` 里重新取**，因为 `keep_locked:` 已经放掉了。`__swap_writepage()` 是 `->writepage` 实现、每个出口（`bdev_write_page()`、`__swap_writepage()` 的 SWP_FS_OPS 分支、bio 分支）都 `unlock_page()`，而 `unlock_page()` 带 `VM_BUG_ON_PAGE(!PageLocked(page))`（要 `CONFIG_DEBUG_VM` 才可见）。不带 `CONFIG_DEBUG_VM` 时它表现为对已清的 PG_locked 位做一次无害 `clear_bit_unlock`，所以错误长期看不见 |
| `end_page_writeback()` 里 `BUG()` 的触发条件 | `if (!test_clear_page_writeback(page)) BUG();` —— PG_writeback **未置位**时才触发。本路径上 `bdev_write_page()` 在 `rw_page` 前已置位，`zram_rw_page()` 成功时 `page_endio(page, op_is_write(op), 0)` 走 `end_page_writeback()` 直接清（`mm/filemap.c:1626`，err==0 分支不清 PG_writeback），⇒ **不触发** |

上游 6.12 的 `keep_locked:`（`mm/vmscan.c:1531`）同样 `folio_unlock(folio)`，`__swap_writepage()` 的
`swap_writepage_bdev_sync()` / `_async()` 也照样 `folio_unlock(folio)` ⇒ **上游 0.5 自己带着这个潜伏
双解锁**，只因 `CONFIG_DEBUG_VM` 关着而没暴露。本批修掉它。

**(b) 只有 kswapd 能 offload —— `page_ref_freeze()` 机制的必然推论，不是保守选择。**
`shrink_page_list()` 自己持锁跑完整个 body（`mm/vmscan.c:1455` `if (!trylock_page(page)) goto keep;`），
`pageout()` 返回 `PAGE_SUCCESS` 后落到 `__remove_mapping()`（`mm/vmscan.c:1829`）。它的门是
（`mm/vmscan.c:1166-1168`）：

```c
	refcount = 1 + compound_nr(page);
	if (!page_ref_freeze(page, refcount))
		goto cannot_free;
```

`page_ref_freeze()` 是 `atomic_cmpxchg(&page->_refcount, count, 0)`，要求 refcount **恰好相等**。
base 页 `compound_nr()==1` ⇒ 要求 == 2（隔离引用 1 份 + LRU 上 1 份）。`kcompressd_store()` 里
`get_page(page)` 把 refcount 变成 3 → `page_ref_freeze` 失败 → `cannot_free`（`mm/vmscan.c:1225`）→
`__remove_mapping()` 返 0 → `shrink_page_list` 走 `keep_locked`，页回 LRU，**swap cache 项保持存活**，
等 kcompressd 写完 `put_page()` 后下一轮才真正释放。

**这个引用计数是承重墙，不是可选项**：没有它，`__remove_mapping()` 会走到
`__delete_from_swap_cache()` + `put_swap_page()`，swap slot 在 kcompressd 还没写的时候就归还空闲池、
可能被别人领走，之后 kcompressd 往这个 slot 写 = 覆盖别人的换出数据。`remove_mapping()` 的注释原文：
"If it is dirty or if **someone else has a ref on the page**, abort and return 0."

而 `cannot_free` 路径**不计 `nr_reclaimed`**（`nr_reclaimed += nr_pages` 只在 `free_it:`
`mm/vmscan.c:1840`）。于是 kcompressd 让**每一页**都走 cannot_free → 整趟 `shrink_page_list()` 返 0：

- **kswapd**：`sc->nr_reclaimed` 也是 0，水位没达到，kswapd 继续转；下一轮 `put_page()` 落下后
  `page_ref_freeze` 成功，页真被释放，水位达标。代价只是多扫一轮、多一会儿延迟 —— **收敛，不炸**。
- **direct reclaim**：`shrink_inactive_list()` 返 0 → `do_try_to_free_pages()` 达不到
  `sc->nr_to_reclaim` → 上报「什么都没回收」→ `__alloc_pages_slowpath()` 升级 →
  **在有大量可回收内存的情况下走进 OOM killer**。

另一条已排除的顾虑：推迟的页回 LRU 时 PG_dirty 已被 `clear_page_dirty_for_io()` 清掉，下一轮
`if (PageDirty(page))` 为假，根本不进 `pageout()`，**不会重复入队**。

顺带一个可观测的行为差异（已写进载荷注释）：offload 路径上 `pageout()` 回头看
`!PageWriteback(page)` 为真（PG_writeback 还没置），于是执行 `ClearPageReclaim(page)`；同步路径上
`bdev_write_page()` 已经置了 PG_writeback，那句不执行，最后由 `end_page_writeback()` 里的
`rotate_reclaimable_page()` 把页塞进 LIFO 延迟移到尾。offload 路径少了这一次 rotate —— 而那页
本来下一轮就会被（`put_page()` 之后的）释放掉，rotate 只会是白做的功。**净效果是少一次 lruvec
操作，不改变任何正确性判定**（`rotate_reclaimable_page()` 还要求 `!PageLocked`，在 kcompressd 线程里
恰好在 `bdev_write_page()` 刚解锁后成立，若真走到也是安全的）。

### 6. AOSP vendor hook 契约：一个 step 覆盖不了的形状问题

`mm/page_io.c` 在 5.15 全文只有 2 处 `#if`（THP、memcg+blkcg），**没有任何 `CONFIG_SWAP` 包裹**，
所以这个组不需要 config 门。**但**：`android13-5.15-lts` 在 `swap_writepage()` 的三个解锁点、
`__swap_writepage()` 的两处、以及 `block/bdev.c` 的 `bdev_write_page()` 成功分支里，各插了一个
`trace_android_vh_shrink_page_lock_owner_clear(page)`（vendor hook 同批加进
`include/trace/hooks/vmscan.h` 的 `DECLARE_HOOK`，并由 `mm/page_io.c` 的
`#undef CREATE_TRACE_POINTS` + `#include <trace/hooks/vmscan.h>` 定义 tracepoint）。
**167/178/194 三个基线既没有调用也没有 `DECLARE_HOOK`**（逐字节核实：.216 的
`include/trace/hooks/vmscan.h` 比 194 只多这两段 `DECLARE_HOOK`）。

所以 `do_swapout()` 接管的两条分支里，frontswap 那条要在本树复刻这个调用 —— 而它是
**每基线不同的文本，不是 config gate**（无符号可 gate）。处置：`_vm_kcompressd_swapout_apply`
按 `swap_writepage()` 的 `frontswap_store()` 块**探针**两个形状，载荷文本跟着变；两个形状都不匹配
就报 `blocked_by_shape` 且一个字节都不写。`__swap_writepage()` 那半不需要复刻——它携带的 hook
（`page_io.c:266` / `:308`、`bdev.c:380`）在 callee 里，跟着调用走。

**一处精度修正（写进载荷注释与本章）**：`current_is_kswapd()` 测的是 `current->flags &
PF_KSWAPD`，而 kcompressd 线程**自己就设了 `PF_KSWAPD`** —— 所以这道门机械上放行的是
「kswapd **或 kcompressd 自己**」，不是严格的「只有 kswapd」。当前不构成危害：5.15 的 offload
路径（`frontswap_store()` → zswap / `__swap_writepage()` → `bdev_write_page()` → `zram_rw_page()`
→ `zcomp_compress()`）**没有任何一处会回调 `swap_writepage()`**，因此不存在自入队。但这是潜在
的递归入队面（上游 0.5 完全一样），将来若给 `do_swapout()` 加任何会走回收或写回的路径，必须同时
加一道「当前是 kcompressd」的排除，否则会把页重新塞回自己正在 drain 的 FIFO。

**这是本模块第一个「非上游形态改写、且形状差异无法用 CONFIG 表达」的组**，`docs/porting_policy.md`
的 shape registry 段落已补一段说明为什么它也不能用 `already_present` 收场（没有上游 5.15 patch，
不存在 pre-apply）。

### 7. 可观测性：三个只读计数器

上游零计数器、零 tracepoint。本仓库有前车之鉴（Batch 8 的 RCU `offload_all` 报 `applied` 实际没
生效；Batch 10-4 的 `[zram_recompd]` 线程建了但没有一页被重压缩），所以**同一个 sysctl table 里
必须带只读计数器**：`vm.kcompressd_enqueued` / `kcompressd_swapped` / `kcompressd_sync`
（mode 0444、`proc_doulongvec_minmax`，`atomic_long_t`——它的值就是第一个成员，`.data` 可以
直接指过去）。`enqueued - swapped` 就是**实时队列深度**，一眼看出 offload 是活的还是死的。
**没有动 `include/linux/vmstat.h`**（不在 fixture 里，会引入多余文件）。
`vm.kcompressd` 落在 KSU 伴生模块已经在写的同一接口域
（`ksu/abk_runtime_tunables/common.sh` 的 `swappiness` / `page-cluster` / `watermark_scale_factor` /
`min_free_kbytes`），**不引入新政策域，伴生模块不用改**。

### 8. 与现有模块的冲突分析（三层；标 `[复核]` 的是本批实测复核过的）

**第一层：文本锚点 —— 零冲突 `[复核]`。** `mm/page_io.c` 出现在 **0 个**组的文件列表里
（把 89 个 `PatchGroup` 的 `files` 枚举过一遍），本组载荷落在完全未被认领的文件上，不存在 trap 5
（后组改前组生成的文本）的压力。没有任何组改写 `pageout()` / `add_to_swap()` /
`clear_page_dirty_for_io()` / `__swap_writepage()` / `zram_rw_page()` / `zram_bvec_write()` /
`zram_bvec_rw()`。相邻文件全都拥挤（`mm/vmscan.c` 8 组、`mm/memcontrol.c` 10 组、
`include/linux/swap.h` 4 组、`include/linux/mmzone.h` 2 组），这印证「只动 page_io.c」是对的。
**一个例外要知道** `[复核]`：`mglru_wake_flushers` 拿 `mm/vmscan.c` 的
`reclaimed = shrink_page_list(&list, pgdat, sc, &stat, false);` 当锚加了 unqueued-dirty 统计与
flusher 唤醒，位置紧贴 pageout 循环上游 —— 不同文件，不影响本组，但**别去动那行**。

**第二层：同一个热路径 —— 三个交错点。**

1. `[复核]` Batch 37 的 reclaim 链（`memcg_memory_reclaim` / `cached_freeze_reclaim` /
   `reclaim_swappiness_defines` / `proactive_reclaim_swappiness_arg` /
   `proactive_reclaim_suspend_abort` / `lru_add_drain_dead_folios` 六组按依赖顺序反复改同一处
   `memory_reclaim()` 调用点）触发的是 **direct reclaim**，与 kcompressd 正好互补：
   它由 userspace 发起 → `current_is_kswapd()` 为假 → kcompressd 不介入。**不重叠，也不冲突。**
   但**别去动这条链**，它的顺序是载荷的一部分。
2. `[复核]` Batch 38 的 `memcg_is_dying()`：本组 `abk_kcompressd_store()` 里用它替换上游那道
   memcg 作用域门（适配清单 #4）。已实测：`memcg_dying_bailout` 在 167/178/194/216 四档都报
   `applied`，`include/linux/memcontrol.h` 的 `mem_cgroup_soft_limit_reclaim()` 声明/存根锚点四档
   俱在 ⇒ **`memcg_is_dying()` 四档都真的存在**（`plan.md` / Batch 40 记录的 167/178 红项在本批
   复核时已不存在）。若它降级，失败形态是编译期报找不到 `memcg_is_dying`，不是静默半打补丁。
3. 页锁 / PG_writeback 时序 —— §5(a)，本批的主要技术工作，已闭合。

**第三层：运行时政策叠加 —— 一致，无需改伴生模块 `[复核]`。**
KSU 伴生模块已在写四个 vm tunable，`vm.kcompressd` 落在同一既有接口域；`zram_algo_lock`（Batch 11）
锁压缩算法、`zram_secondary_comp`（Batch 10-4）注册第二压缩算法，kcompressd 只搬执行上下文、不改
算法选择 ⇒ 无冲突。Batch 10-1 的 per-device `zram_recompd` kthread_worker 与 per-node
`kcompressd%d` 线程名不撞，且分居 `zram_drv.c` / `page_io.c` 两个文件。
`abk_kcompressd_*` 新符号与 suite-detection marker 清单（`dead_grafts_review.md`：`abk_zram_*` /
`abk_sf_*` / `abk_gfp_*` / `abk_dra_*`）**交付前 grep 过，零撞名**。

### 9. 未闭合风险清单（交付时明确标出，没有默默略过）

1. **`try_to_free_swap()` 的 swap 项摘除路径（原题，未闭合）。**
   `free_swap_cache()`（`mm/swap_state.c`）→ `try_to_free_swap()`（`mm/swapfile.c`）里
   `page_swapped()` 只看 swap_map 计数、**不看 kcompressd 持有的那个引用**。页在 FIFO 期间若有人走
   这条路，swap 项理论上仍可能被摘掉。**本批把它的可达性往上追了一层**：`try_to_free_swap()`
   第一句就要 `VM_BUG_ON_PAGE(!PageLocked(page))`，`free_swap_cache()` 用 `trylock_page()`，
   `release_pages()` / `free_page_and_swap_cache()` 都要求调用方**已持有该页引用**，而推迟的页当时
   挂在 LRU 上、引用由 reclaim 与 kcompressd 各持一份，没有第三个持有者会去调 `release_pages()`。
   另一条可达路径是 `do_swap_page()` 的缺页：它 `lock_page_or_retry()` 后会检查
   `!PageSwapCache(page) || page_private(page) != entry.val`，但 `try_to_free_swap` 不在它的路上，
   而它找到 swap cache 里的页时**跳过 `swap_readpage()`**（把页当已 uptodate 直接映射）——
   映射到的就是同一份 RAM 内容，kcompressd 随后往**仍然有效**的 slot 写同一份数据，
   **不构成数据损坏**。
   ⇒ **仍未静态证死，但已把可达面压到「调用方持引用」这一类。** 设计上额外规避：`do_swapout()`
   起手 `WARN_ON_ONCE(!PageSwapCache(page))` 然后放弃这次写（宁可丢一页也不能覆盖别人的换出数据）。
   **未采纳「排队期间置 PG_writeback」这个规避**：它能挡 `try_to_free_swap()` 的
   `if (PageWriteback(page)) return 0;`，但会让 `set_page_writeback()` 被调两次、
   `NR_WRITEBACK` / `NR_WRITEBACK_TEMP` 计数失衡，并且把 `pageout()` 的 `ClearPageReclaim(page)`
   判定改掉（`rotate_reclaimable_page()` 改成从 kcompressd 线程跑），需要重新推演一圈才敢用。
   代价大于收益。
2. **编译未验证。** 本地没有内核源码树，ABK CI 的「编译内核」闸门本轮**没有跑**。本文档所有
   编译期结论（含 §13 新引入的 `<linux/memory.h>`、`register_memory_notifier()`、
   `struct memory_notify`、`pfn_to_nid()`、`NOTIFY_OK` 的可达性）（`register_sysctl()` 在 `!CONFIG_SYSCTL` 下退化为同一个 inline 存根；
   `atomic_long_t` 的 `.data` 指针兼容；`CONFIG_SYSCTL` 由 `fs/proc/Kconfig` 的 `PROC_SYSCTL`
   `select`，而 `PROC_SYSCTL` 只 depend 于 `PROC_FS` 的 `default y`；`LLONG_MAX` /
   `WARN_ON_ONCE` / `memcg_is_dying()` 的可达性）都是**源码静态分析**结论，不是编译证据。
3. **`register_sysctl()` 的返回值没有检查 —— knob 可能静默消失。**
   `!CONFIG_SYSCTL` 下它是返回 `NULL` 的 inline 存根，本组的 `vm.kcompressd` 与三个计数器就
   **一个都不会出现在 `/proc/sys/vm/`**，而载荷本身照常编译照常运行、阈值停在编译期默认 24。
   上游 6.12 用 `kernel/sysctl.c` 的 `vm_table[]` 项，那个文件整个由 `CONFIG_SYSCTL` 门控，
   **不存在「编得进但 knob 不在」这个中间态** —— 所以这是本组换载体后新引入的一个静默失败面。
   GKI 必然 `PROC_FS=y` ⇒ `PROC_SYSCTL=y` ⇒ `select SYSCTL`（已核实 `fs/proc/Kconfig`），
   实际上不可达；若要收紧，就在 `abk_kcompressd_init()` 里判空并 `pr_err_once`。
4. **设备侧收益未测。** 没有做 A/B，不主张任何具体数字；上游 0.5 自己也没有 5.15 口径的实测。

### 10. 验证（四档全跑，一个没省）

```bash
python3 -m py_compile scripts/*.py tests/*.py                       # 绿
bash -n setup.sh scripts/*.sh tests/*.sh tools/*.sh ksu/*/*.sh      # 绿
python3 tests/stable_5_15_test.py                                   # all checks passed
bash tests/fetch_sublevel_tree.sh <branch> <tree>                   # 四档 gap-fill
python3 scripts/abk_stable_core.py ... --dry-run                    # 见下表
python3 tests/step_audit.py <tree>                                  # 见下表
python3 tests/implementation_audit.py <tree>                        # 见下表
bash tests/smoke.sh <tree>                                          # 见下表
```

| 门槛 | .167 | .178 | .194 | .216(lts) |
|---|---|---|---|---|
| dry-run 本组 | `applied` | `applied` | `applied` | `applied` |
| dry-run 全 child | `{applied: 66}` | `{applied: 66}` | `{already_present: 3, applied: 63}` | `{already_present: 8, applied: 58}` |
| step_audit | OK（core 349 步，二次幂等） | OK（core 350 步） | OK（core 341 步） | OK（core 341 步） |
| implementation_audit | IMPLEMENTATION AUDIT OK | 同左 | 同左 | 同左 |
| smoke | SMOKE OK | SMOKE OK | SMOKE OK | SMOKE OK |

四档**都没有** `missing_anchor` / `blocked_by_shape`（`tests/sublevel_matrix.py` 的
`GROUP_COUNTS["stable_backport_core"]` 65 → **66**，本组四档全 `applied`、**不进 `PRE_APPLIED`**）。
fixture 三处同步：`tests/fetch_sublevel_tree.sh` 的 `FETCH_FILES`、`tests/step_audit.py` 的
`AUDIT_FILES`、`tests/smoke.sh` 的 `SMOKE_FILES` 各加 `mm/page_io.c` —— 顺带把参考树里缺失的
`mm/vmstat.c` 与五个 erofs 文件 gap-fill 掉（它们只是没下载全，`buddyinfo_nolock` 与
`erofs_readahead_relaxed_gfp` 因此在本批复核前报过 `blocked_by_shape`，四档补齐后与本组同轮
全部 `applied`）。

新增/改动的门禁：

- `tests/stable_5_15_test.py::test_batch41_kcompressd_offload` —— **两个 fixture 形状**
  （plain / hook）各跑一遍全三步 `applied` + 二次幂等 + 字节不变；trap 1（`new` 不能已存在于
  pristine）、trap 2（任一步的 `new` 不能包含后一步的 `new`）、hook 复刻随形状走、
  `do_swapout()` 只取一次锁、两个分支都计数、无残留 `goto out`、载荷不开 `#if`；
  未知形状与缺文件都 `blocked_by_shape` 且不写树。
- `tests/implementation_audit.py` 的 `REQUIRED_CONTENT["core:vm_kcompressd_swapout"]` ——
  行为可见符号逐条钉（线程名 `kcompressd%d`、三个计数器、六道门、`get_page` / `put_page`、
  head-drain、`__swap_writepage(page, &wbc, end_swap_bio_write)` 的 `&wbc` 三参形态、
  `memcg_is_dying` 检查、线程体 `PF_MEMALLOC | PF_KSWAPD`）。**vendor hook 那条不能无条件钉**
  （三个基线没有该符号），新增 `REQUIRED_CONTENT_IF_PRESENT`：以 pristine 文件自身是否已带该调用为
  条件，只在带的基线上断言复刻存在。
- `tests/smoke.sh` —— 新增 grep 断言（线程名、`abk_kcompressd_do_swapout` /
  `abk_kcompressd_enqueue` 定义、`register_sysctl`、kswapd-only 门、FIFO 引用、head-drain、
  `vm.kcompressd=0` 的关闭检查）+ hook 形状条件分支（带的基线上必须复刻且不得
  `#define CREATE_TRACE_POINTS`；不带的基线上一个都不许出现）+ `mm/page_io.c` 的
  rollback 字节同一断言。

### 11. 结论分类（哪些是源码静态分析、哪些实测、哪些没有）

- **实测（本机四档参考树上逐字节读源码 + 跑门禁）**：`struct pglist_data` 的 KMI 钉死结论 ——
  本批从 `android13-5.15-lts` 重新拉取 `android/abi_gki_aarch64.xml`（14,707,593 字节）并**直接
  解析**（不是沿用 Batch 36 的结论）：`size-in-bits=56320`、22 个手写成员各带
  `layout-offset-in-bits`、无 `ANDROID_KABI_RESERVE`、`android_oem_data1` 是在册成员且为单
  `u64`；同一次解析也确认 `struct zone` 有 4 个 `android_kabi_reserved1..4`；`keep_locked:` 会解锁页；`bdev_write_page()` 是 PG_writeback 的置位点且成功分支不解锁；
  `zram_rw_page()` 的返回 0 / 1 / <0 三分支；`SWP_SYNCHRONOUS_IO` 在两个时代的置位路径；
  `NODES_SHIFT` 与 `MAX_NUMNODES` 的取值；`node_online()` / `page_to_nid()` 无条件可用；
  `register_sysctl()` 由 `CONFIG_SYSCTL` 门控而 `PROC_SYSCTL` 只 depend 于 `default y` 的
  `PROC_FS`；`proc_doulongvec_minmax` 对 NULL `extra1/extra2` 有判空；vendor hook 只存在于 .216；
  `memcg_is_dying()` 四档俱在。§12 追加四类：`VM_BUG_ON`/`VM_BUG_ON_PAGE`/`VM_BUG_ON_PGFLAGS`
  全部由 `CONFIG_DEBUG_VM`/`CONFIG_DEBUG_VM_PGFLAGS` 门控（`include/linux/mmdebug.h:16-65`，
  所以 `__swap_writepage()` 与 `unlock_page()` 的断言在生产内核上都不是 panic）；
  `zs_free()` 的 `if (unlikely(!handle)) return;` 是上游自带、不是 Batch 33 引入的；
  `__test_set_page_writeback()`/`test_clear_page_writeback()` 的加减收支平衡（压缩失败重投路径
  两升两降）；`shrink_page_list()` 的 `if (!PageSwapCache(page))` 包着 `add_to_swap()`。
- **源码静态分析（未运行内核）**：`page_ref_freeze()` → `cannot_free` → direct reclaim OOM 的论证；
  `do_swap_page()` 缺页路径不构成数据损坏的论证；`try_to_free_swap()` 可达面的收窄；head-drain 的
  背压与顺序性质；`rotate_reclaimable_page()` 少跑一次的净效果；`kthread_stop()` 只置位不唤醒
  因而上游谓词会持写锁死锁的论证；`MEM_OFFLINE` 与 `MEM_GOING_OFFLINE` 的时序取舍；
  并发 bring-up 覆盖 `kcd->task` 的竞态论证（判为保险而非活竞态）。
- **完全没做**：**`CONFIG_MEMORY_HOTPLUG_SPARSE=n` 的构建没有实测**；**真机热插拔没有跑过**
  （本地没有可热插拔的内核树）；编译未验证；设备侧收益未测。
- **编译：第一轮 CI 已跑并抓到两个真缺陷**（见 §14 —— `mm/page_io.o` 四个 error 同源成
  两个：`abk_kcompressd_store` 缺前向声明、数组与线程函数同名不同类符号）。§14.3 的编译级
  自查（去注释后的定义/声明/使用顺序、同名异类符号、goto/label 配对、comment/brace 平衡）
  是**静态自查，不等于编译通过** —— 它只证明这两类不再存在，不证明没有第三类。
  修复后尚未重新过 CI。
- **设备侧收益未测**（无 A/B，不主张数字）；`kcompressd` 线程在真机上的实际排队深度与 CPU
  占用**未观测**；真机热插拔（含节点增删）**从未跑过**。

### 12. 安全加固一轮：移除自找的 panic 面、关闭自入队活锁、knob 改为失败即关

本批落地后按「有没有安全防护 / 有没有潜在 panic / 压缩失败会怎样」三个问题把载荷重审了一遍。
结论先说：**压缩失败这条路径载荷完全不碰，由 5.15 自己的重试机制兜住，且计数收支平衡**；
真正改掉的是四处自找的暴露面。四处都落在同一个组内，不新增文件、不改任何 anchor
（`REQUIRED_CONTENT` / `REQUIRED_ABSENT` / 单测相应加针）。

#### 12.1 压缩失败：已核实由 stock 机制全额兜住，载荷不引入新行为

逐层读源码（`drivers/block/zram/zram_drv.c` 的 `__zram_bvec_write()` / `zram_bvec_rw()` /
`zram_rw_page()`、`block/bdev.c` 的 `bdev_write_page()`、`mm/page_io.c` 的
`__swap_writepage()`、`mm/page-writeback.c` 的 `__test_set_page_writeback()` /
`test_clear_page_writeback()`），`__zram_bvec_write()` 返回负值只有三个出口：

1. `zcomp_compress()` 失败 —— `pr_err("Compression failed! err=%d\\n")` 后
   `zs_free(zram->mem_pool, handle)`。**`handle` 在这里恒为 0**，而 5.15 原版
   `mm/zsmalloc.c` 的 `zs_free()` 第一句就是 `if (unlikely(!handle)) return;`
   （已核实是上游自带、不是 Batch 33 graft 引入的）⇒ 空操作，无解引用、无 VM_BUG。
2. `zs_malloc()` 两个 gfp 档都失败 ⇒ `-ENOMEM`。
3. `zram->limit_pages` 超限 ⇒ 先 `zs_free(handle)` 再 `-ENOMEM`。

三条都返回负值 → `zram_rw_page()` 按它自己的注释走"不调 `page_endio()`，直接返回错误，
让上层 `rw_page` 用 bio 重投"→ `bdev_write_page()` 见 `result != 0` 走
`end_page_writeback(page)` 并返回错误 → `__swap_writepage()` 回落到 **bio 路径**
（`bio_alloc(GFP_NOIO, 1)` → `set_page_writeback()` → `unlock_page()` → `submit_bio()`），
由 `zram_submit_bio` 再压一次。**这正是 stock 的行为，kcompressd 只是换了执行线程。**

PG_writeback 记账收支平衡（已逐行核）：`set_page_writeback()` →
`__test_set_page_writeback()` 只在 `TestSetPageWriteback()` 返回 0（原本未置位）时
`inc_lruvec_page_state(page, NR_WRITEBACK)`；`test_clear_page_writeback()` 只在返回 1
时 `dec`。上面的序列是 set(++)→clear(--)→set(++)→bio 完成时 clear(--)，**两升两降，零漂移**，
`end_page_writeback()` 里那条 `BUG()` 也不会触发（`bdev_write_page()` 在 `rw_page` 前已置位）。
唯一与线程相关的是 `bio_alloc(GFP_NOIO, 1)` 跑在带 `PF_MEMALLOC` 的 kcompressd 上 ——
那只会更容易成功，不会更难。

#### 12.2 四处实际改动

1. **"不可能"守卫从 `WARN_ON_ONCE()` 改成 `pr_warn_once()`。**
   原实现里 `do_swapout()` 起手的 `WARN_ON_ONCE(!PageSwapCache(page))` 是整棵树上唯一一个
   WARN。它守的条件（排队期间 swap 项被 `try_to_free_swap()` 摘掉）判定不可达，而
   **触达时的动作（放弃这次写）本身就是安全动作** —— 所以 WARN 在这里不增加任何价值，
   只增加一个风险：`WARN` 是一个 oops，而 `panic_on_oops` / `panic_on_warn` 会把 oops
   变成 panic。也就是说，用 WARN 守一个"不可能"，等于**自己给内核装了一个 panic 引信**，
   比它守的条件更糟。改成 `pr_warn_once()` 后在 dmesg 里照样留一行（带 `page_private()`
   的 swap entry 号），`once` 版也不会变成热路径成本。
   已在 `tests/implementation_audit.py` 的 `REQUIRED_ABSENT` 加针：本组**一个 WARN 都不许有**
   （注释里也不许出现 `WARN_ON_ONCE` / `WARN_ON(` / `WARN(` —— 所以解释"为什么不用"的那段
   注释特意改写措辞，用"WARN family"指代）。单测另有一条更精确的断言：**只查代码行**，
   注释行不算。
2. **关掉 kcompressd 自入队活锁。** `current_is_kswapd()` 测 `PF_KSWAPD`，而 **kcompressd
   线程自己就设了 `PF_KSWAPD`**，所以那道门机械上放行"kswapd 或 kcompressd 自己"。
   现在补一道 `if (unlikely(kcd->task == current)) goto sync;`。选"直接比 task 指针"而不是
   per-cpu 标记：kthread 会迁移，per-cpu 标记在迁移后会失效，而 task 指针比较天然跟着线程走，
   且零新 include、零新分配。
   **当前不可达**（5.15 的 offload 链 `frontswap_store()`→zswap、`__swap_writepage()`→
   `bdev_write_page()`→`zram_rw_page()`→`zcomp_compress()` 没有任何一处回调
   `swap_writepage()`），所以这是**防未来路径**，不是修活 bug。若不防会发生什么：
   enqueue 把页塞回自己正在 drain 的 FIFO → `kfifo_out_locked()` 那层循环永不清空 →
   既不睡也不退出，每轮多钉一页 ⇒ **活锁，终点是 OOM killer**（不是 panic）。
3. **`register_sysctl()` 失败即关。** 原实现丢掉返回值。`!CONFIG_SYSCTL` 下它是返回 `NULL`
   的 inline 存根，`vm.kcompressd` 与三个计数器会**一个都不出现**，而载荷照常编译照常运行、
   阈值停在默认 24 —— 也就是"功能在跑但操作者没有任何把手"。现在改成：返回值 NULL 就
   `pr_err` + `return 0`，一个线程都不建。这既是"失败即关"，也更接近上游的真实形态：
   上游 6.12 把 `vm_kcompressd` 和 `vm_table[]` 项都放在 `kernel/sysctl.c` 里，那个文件整体
   由 `CONFIG_SYSCTL` 门控，**不存在"编得进但 knob 不在"这个中间态**。
4. **`memcg_is_dying(page_memcg(page))` 移到六道门的最后。** `page_memcg()` 是这串门里
   唯一带页形状前提的 helper（它的 `VM_BUG_ON_PGFLAGS(PageTail(page), page)` 是
   `CONFIG_DEBUG_VM_PGFLAGS` 才有，所以不会 panic，但会把尾页的 `memcg_data` 当 slub objcg
   读）。把它放到所有与形状无关的门之后，它就只会看见已经通过那些门的页。
   **纯防御性**：`swap_writepage()` 只会被以 compound head page 调用，尾页根本到不了这里。
   已加一条顺序断言把"memcg 门最后求值"钉住。

#### 12.3 复核过但判定"不是新暴露面"的（不重复劳动，理由留档）

- **双解锁**：`unlock_page()` 的 `VM_BUG_ON_PAGE(!PageLocked(page))` 已核为
  `CONFIG_DEBUG_VM` 门控（`include/linux/mmdebug.h:55-65`），生产内核上不 panic；
  `lock_page()` 那一处上一轮已经修掉。
- **`__swap_writepage()` 的 `VM_BUG_ON_PAGE(!PageSwapCache(page), page)`**：同为
  `CONFIG_DEBUG_VM` 门控，所以 12.2.1 那个守卫防的是**静默数据损坏**（把数据写进已回收的
  slot），不是 panic。结论方向一致，措辞已按这个事实校正。
- **排队页被重新隔离**：`shrink_page_list()` 在 `add_to_swap()` 外面套了
  `if (!PageSwapCache(page))`（`mm/vmscan.c:1627`），已在 swap cache 的页**永远不会**走到
  `add_to_swap()`，也就不可能撞上 `add_to_swap_cache()` 的
  `VM_BUG_ON_PAGE(PageSwapCache(page), page)`。
- **引用计数双释放**：`put_page()` 在 `do_swapout()` 里只出现两次、且互斥
  （`pr_warn_once` 早退一条、if/else 之后一条）；`enqueue` 的 `kfifo_in` 失败路径另有一次，
  与成功写入 FIFO 的那次互斥。每页恰好一放。
- **迁移路径**：排队页"解锁 + PG_writeback + 在 LRU"这个组合与 stock bio 路径的窗口
  逐状态相同，不是新暴露面。
- **死锁**：`lock_page()` 在 kcompressd 上等待的持锁者（缺页、后续回收轮次）都不需要
  FIFO 排空才能推进，无环。head-drain 在 `spin_unlock_irqrestore()` **之后**才调
  `do_swapout()`，调用时不持 FIFO 锁，也不会自锁。

#### 12.4 仍未做（本批明确不扩大范围）

- 无（§13 把上一轮唯一剩下的拆除路径做完了）。§9 未闭合清单也随之收窄，见该节更新。
- 编译仍未验证（本轮的四处改动同样是源码静态分析 + 文本审计，没有跑编译器）。


### 13. 节点生命周期做完：memory notifier + 拆除路径

上一轮把「`kswapd_stop()` 侧拆除路径」明确标为未做，原因是它要动 `memory_notifier` 且
drain 时序必须与 `offline_pages()` 里 `kswapd_stop()` 的调用点对齐。本节把它做完。

**为什么并进同一个组、不另起一批。** 原话写的是"独立批次的工作量"，但拆组会造一对
trap-5（两个组写同一个 `abk_kcompressd_init` 函数体文本），而这条路的功能边界就是本组
自己的线程生命周期。所以并进 `vm_kcompressd_swapout`：**不新增 `PatchGroup`、不动
`GROUP_COUNTS`、不进 `PRE_APPLIED`、不动 `sublevel_matrix.py`、不新增 fixture 文件**，
`module.conf` 也停在 0.46.0（本批尚未提交，见 `git status`）。改的是三个 anchor 里的
include 块与 append 块，以及 import 步骤新加的一个 include 行。

#### 13.1 全部源码事实（逐条读的不是记忆）

| 事实 | 出处 |
|---|---|
| `struct memory_notify { start_pfn; nr_pages; status_change_nid_normal; status_change_nid_high; status_change_nid; }` | `include/linux/memory.h:95-101`，**在 `CONFIG_MEMORY_HOTPLUG` 之外** |
| `MEM_ONLINE`/`MEM_OFFLINE` 是 `#define (1<<0)`/`(1<<2)` | `include/linux/memory.h:88-90` |
| `register_memory_notifier()` 的一真一存根两个定义按 **`CONFIG_MEMORY_HOTPLUG_SPARSE`** 分（不是 `CONFIG_MEMORY_HOTPLUG`），`!SPARSE` 版是 `static inline ... return 0;` | `include/linux/memory.h:112-131` |
| 链是**阻塞**链：`static BLOCKING_NOTIFIER_HEAD(memory_chain)` + `blocking_notifier_chain_register()` + `blocking_notifier_call_chain()` | `drivers/base/memory.c:91-103,173-176` |
| `NOTIFY_OK == 0x0001`，`notifier_to_errno()` 返回 0 | `include/linux/notifier.h:176-178,196-199` |
| online 顺序：`init_per_zone_wmark_min()` → `kswapd_run(nid)` → `kcompactd_run(nid)` → `writeback_set_ratelimit()` → `memory_notify(MEM_ONLINE, &arg)` | `mm/memory_hotplug.c:1144-1153` |
| **offline 顺序**：`node_states_clear_node()` → **`kswapd_stop(node)`**（仅当 `arg.status_change_nid >= 0`）→ `writeback_set_ratelimit()` → **`memory_notify(MEM_OFFLINE, &arg)`** → `remove_pfn_range_from_zone()` | `mm/memory_hotplug.c:2063-2082` |
| `arg.status_change_nid` 只在节点真的变成无内存时置为该 nid，否则 `NUMA_NO_NODE` | `node_states_check_changes_offline()`，`mm/memory_hotplug.c` |
| `pfn_to_nid()` 在所有配置下都有定义：`CONFIG_FLATMEM` → `(0)`；`CONFIG_SPARSEMEM` + `CONFIG_NUMA` → `page_to_nid(pfn_to_page(pfn))`；其余 → `(0)` | `include/linux/mmzone.h:1490,1782-1790` |
| `__kfifo_free()` 完整重置 in/out/esize/data/mask；`__kfifo_alloc()` 也重置后重新分配 ⇒ 节点可以先拆后建 | `lib/kfifo.c:24-63` |
| `gki_defconfig` 有 `CONFIG_MEMORY_HOTPLUG=y`，arm64 选 `SPARSEMEM` ⇒ 目标是 `MEMORY_HOTPLUG_SPARSE` 实函数 | `arch/arm64/configs/gki_defconfig:117` |

#### 13.2 实现的四件事

**① `wait_event_interruptible()` 的谓词并入 `kthread_should_stop()`。**
上游 0.5 的谓词只有 `!kfifo_is_empty()`。**照抄会在内存热拔时死锁**：
`kthread_stop()` 只置位 `KTHREAD_SHOULD_STOP` 然后等线程退出，**它不唤醒线程**；
线程睡在 `kcompressd_wait` 上，FIFO 空着，没人 `wake_up_interruptible`，于是
`kthread_stop()` 永久阻塞，而它持着**写模式的 `mem_hotplug_lock`** ——
`/sys/devices/system/memory/.../online` 的 write 永不返回，后面每个热插拔操作全部堵死。
（5.15 自己的 kswapd 靠 `wakeup_kswapd()` 在每次分配时被叫醒逃过这一劫，`mm/vmscan.c:7129`
的谓词同样不含 stop；本模块的线程没有这种流量，**必须显式**。）

**② `abk_kcompressd_del_node()`：NULL 任务指针 → `wake_up_interruptible` → `kthread_stop` → drain → `kfifo_free`。**
三步的先后是设计核心：

- **先 `spin_lock_irqsave` 里把 `kcd->task` 置 NULL**，再干别的。`abk_kcompressd_store()`
  对 `kcd->task` 的读是**不带锁的**快路径，所以一个"已经看过线程存在"的回收页仍可能在
  `abk_kcompressd_del_node()` 释放环形缓冲后才调进来 —— **在已释放的 ring 上
  `spin_lock_irqsave`**。把置空挪进 lock 里，再在 `abk_kcompressd_enqueue()` 已有的
  临界区里加一道 `if (unlikely(!kcd->task)) return false;`，二者就变成互斥而不是竞态。
- **`wake_up_interruptible()` 放在 `kthread_stop()` 之前**：没有谓词配合它没用，
  没有它谓词白写。
- **drain 放在 `kthread_stop()` 返回之后**：线程自己会 drain 到 FIFO 空，但"最后一次
  drain 结束"与"看到 stop 位"之间仍可能有页入队（那时 `kcd->task` 已 NULL，只会是拆
  之前入的），所以调用方必须兜底。**ring 必须在 free 前为空**：每个 entry 持一个页引用
  加一个活着的 swap slot，而那些页正是被拆节点的页 —— 丢弃而不写 = 留下"数据从未写出、
  干净位却已清掉"的 swap-cache 页，没有任何代码路径会替它重新弄脏它。

**③ 拆除点选 `MEM_OFFLINE`，不是 `MEM_GOING_OFFLINE`。**
`MEM_GOING_OFFLINE`（`mm/memory_hotplug.c:1992`）发出时，页区正在
`start_isolate_page_range()` 后被 `scan_movable_pages()`/`do_migrate_range()` 迁移，
那时 drain 会踩到正在被 isolate 的页；而且 `MEM_CANCEL_OFFLINE` 还可能回滚。
到 `MEM_OFFLINE`（`:2076`）时：`node_states_clear_node()` 已跑完（节点已出 `N_MEMORY`，
不会有新工作路由进来）、`kswapd_stop(node)` 已跑完（该节点的 kswapd 已停）、
`remove_pfn_range_from_zone()` 还没跑（页仍在 zone 里但已孤立）。这正是题面要求的
"与 `kswapd_stop()` 对齐"：kswapd 先停，本模块后停。

**④ `abk_kcompressd_add_node()` 同时服务开机 initcall 循环和 `MEM_ONLINE`。**
"节点怎么拿到线程"只有一处定义。`MEM_ONLINE` 用 `pfn_to_nid(arg->start_pfn)` 而不是
`arg->status_change_nid`：`online_pages()` 对**每一次** block 加入都调 `kswapd_run(nid)`，
不只第一次 —— 一个只认 `status_change_nid` 的 notifier 会漏掉"本模块加载前该节点已有
内存、后续才加第二个 block"那种情况。`add_node()` 幂等，多覆盖不花钱。
另加一道 `kfifo_alloc()`（会睡眠）之后的**锁内复检**：两次并发 bring-up 会让输家覆盖
`kcd->task`，泄漏它的线程同时它正在 drain 的 ring 被释放。内存通知由写模式的
`mem_hotplug_lock` 串行化、开机循环在注册前单线程跑，所以这是保险而不是修活竞态。

删除点与加建点都加了 `nid >= 0 && nid < MAX_NUMNODES` 边界检查：notifier 的 data 来自
别处，静态数组越界索引是不容许存在的形状。

#### 13.3 一个配置维度的说明

`register_memory_notifier()` 在 `!CONFIG_MEMORY_HOTPLUG_SPARSE` 下是返回 0 的 inline 存根，
所以**无条件下发调用**即可：没有热插拔的内核上注册是 no-op，回调永不发生，开机循环覆盖
系统将拥有的全部节点。因此这一处不需要 config gate，也不需要 `#ifdef`。
新 include 只有一个 `<linux/memory.h>`（`struct memory_notify`、`MEM_*`、`NOTIFY_OK`、
`struct notifier_block`、两个注册函数都在里面），**没有引入 `<linux/memory_hotplug.h>`** ——
那里面有 `CONFIG_MEMORY_HOTPLUG` 门控的东西，本组一行都不碰。

#### 13.4 仍未做

- **只覆盖节点变空**（`status_change_nid >= 0`）。节点不为空的内存 block 级别增删不需要
  动线程（`kcd->task` 幂等挡着），所以这不是缺口，是边界。
- **`MEM_GOING_OFFLINE` 不提前停新工作**：从那一步到 `MEM_OFFLINE` 之间仍可能有页入队。
  已论证安全（到 `MEM_OFFLINE` 时节点已出 `N_MEMORY`，且入队的页照样被 drain）。要更早
  停可以另加，但会引入"offline 可能取消"的回滚路径，代价大于收益。
- **编译仍未验证**：本节同样是源码静态分析 + 文本审计，没有跑编译器。
- **`CONFIG_MEMORY_HOTPLUG_SPARSE=n` 的构建没有实测**：该路径退化成"无 notifier"，
  与本节之前的行为逐字节等价，但没有在真机上跑过热插拔。

#### 13.5 验证

| 门槛 | .167 | .178 | .194 | .216(lts) |
|---|---|---|---|---|
| dry-run 本组 | `applied` | `applied` | `applied` | `applied` |
| dry-run 全 child | `{applied: 66}` | `{applied: 66}` | `{already_present:3, applied:63}` | `{already_present:8, applied:58}` |
| step_audit | OK | OK | OK | OK |
| implementation_audit | OK | OK | OK | OK |
| smoke | OK | OK | OK | OK |
| 单测 | 全过（新增 9 条生命周期断言 × 两个形状） | | | |

新断言分三处：`REQUIRED_CONTENT` 钉 add/del/notifier 的符号与三个"没有就会出事的"
形状（stop-aware 谓词、先唤醒后 stop、锁内置空）；`REQUIRED_ABSENT` 继续禁止 WARN 家族；
`tests/smoke.sh` 加 9 条 grep（其中"谓词必须含 stop"与"必须唤醒后 stop"两条是上面
①/② 的回归防线）；单测里另逐条断言 `wake_up_interruptible` 的偏移小于 `kthread_stop`。


### 14. CI 编译门禁抓到的两个 C 级错误（文本审计看不见）

PR #27 推送后 ABK CI 的「内核编译」job（android13-5.15-lts）失败，
`fan221153-blip/ABK` run 35852802085，`mm/page_io.o` 四个 error
（`mm/page_io.c:217 / 689 / 802 / 950`）。四个 error 同源，实际是**两个**缺陷：

```
error: implicit declaration of function 'abk_kcompressd_store'
       [-Werror,-Wimplicit-function-declaration]
error: static declaration of 'abk_kcompressd_store' follows non-static declaration
error: redefinition of 'abk_kcompressd' as different kind of symbol
error: incompatible pointer types passing 'struct abk_kcompressd_node[1]'
       to parameter of type 'int (*)(void *)'
```

**这正是 AGENTS.md 陷阱 6 的原样复现**：C 级错误，四道文本审计（`step_audit.py` 查
comment/brace/`#ifdef` 平衡与幂等，`implementation_audit.py` 查内容）一个都看不见，
编译器是唯一的门。上一轮的结论分类里写的是「编译未验证」，现在它验证了，而且一下就
抓到两条。

#### 14.1 缺陷一：调用点在定义点之前，缺前向声明

`swap_writepage()` 在文件第 217 行调 `abk_kcompressd_store(page)`，而引擎整个 append 在
文件尾部（第 689 行起）。设计注释里的理由是"引擎 append 在最后一个函数之后，
所以它调用的东西都已声明，不需要发明前向声明"——**这个理由只涵盖了引擎调用的东西，
漏了引擎自己也是被调用方**：`swap_writepage()` 在 append 点之前。

上游 0.5 永远不会撞上这个：它的 patch 把 `do_swapout()`/`kcompressd_store()` 插在
`@@ -234,6 +236,101 @@` 那个 hunk，**位置在 `swap_writepage()` 的 hunk
（`@@ -276,6 +373,15 @@`）之前**。本树选择 append 到文件尾，于是顺序反了。

**修法**：新增第 3 个 step（第 2b 步），在 `swap_writepage()` 之前插一行
`static bool abk_kcompressd_store(struct page *page);`。
锚点是 **pristine 的 doc comment + 函数签名整块**，声明 emit 在 comment **上方**
而不是 `*/` 与函数之间 —— 插在中间会让那段 pristine 注释读起来像在描述
`abk_kcompressd_store()` 而不是 `swap_writepage()`，而这种回归同样没有审计能看见。
锚点在四个基线上各出现一次（已逐个 grep 验证）。步骤数 3 → 4。

#### 14.2 缺陷二：数组与线程函数同名，不同类符号重定义

上游的载体是 `pgdat->kcompressd`（结构体**成员**）对 `int kcompressd(void *p)`
（**函数**）—— 两个名字空间，永不相撞。本树把 pglist_data 成员换成文件内静态数组，
数组和线程函数就都成了同一 TU 的普通标识符，且都叫 `abk_kcompressd`：

```c
static struct abk_kcompressd_node abk_kcompressd[MAX_NUMNODES];   /* 502 行 */
...
static int abk_kcompressd(void *p)                                 /* 802 行 */
```

第三个 error（`incompatible pointer types passing 'struct abk_kcompressd_node[1]' to
'int (*)(void *)'`）是同一个根因的连带：名字先解析到数组，于是函数指针类型不对。

任务简报里写的是"命名前扫一遍 `docs/porting_policy.md` 与既有组名，避免撞名或撞
suite-detection marker"——扫过**跨组**撞名（`abk_kcompressd_*` 与 `abk_zram_*` /
`abk_sf_*` / `abk_gfp_*` / `abk_dra_*` 零撞），**漏了本 TU 内部自己两个符号相撞**。

**修法**：数组改名 `abk_kcompressd_nodes`（复数），线程函数保持 `abk_kcompressd`。
5 处引用同步改。数组不是任何必需 marker（`REQUIRED_CONTENT` 钉的是
`abk_kcompressd_store` / `abk_kcompressd_do_swapout`，smoke 钉的是
`'kcompressd%d', nid;`），所以改名没有门禁代价。

#### 14.3 之后做的编译级自查（本地无内核树，只能静态）

不能本地编译，所以把这两类错误系统性地自查了一遍，写进一次性脚本
（跑完即弃，非仓库文件）：

1. **去注释后逐标识符核对「定义点 / 前向声明点 / 第一个使用点」**，含**取函数地址**
   的用法（`kthread_create_on_node(abk_kcompressd, ...)`、`.notifier_call =
   abk_kcompressd_memory_notifier` —— 这两处不产生 `name(`，只查 `name(` 会漏）。
   结果：8 个符号全部"先定义后使用"，唯一需要前向声明的就是 `abk_kcompressd_store`。
2. **同一 TU 内同名不同类符号**：清零。
3. **goto / label 配对**：`out` / `sync` / `reprobe` / `bad_bmap` 四个，无悬空。
4. **comment / brace 平衡**：`/* : */ ` 54:54，`{ : }` 65:65。

**这些是静态自查，不等于编译通过** —— 它只能证明"这两类已发现的错误不再存在"，
不能证明没有第三类。

#### 14.4 门禁同步

- `tests/stable_5_15_test.py`：步骤数断言 3 → 4，并加两条 shape 断言
  （原型步保持 pristine 注释与函数相邻；`_C_DECL_OLD` 与新的
  `b41.DECL_ANCHOR` 常量逐字节相等 —— 常量单独存在就是为了让"锚点不再是
  comment+签名"这种改动失败在测试上，而不是静默产出拆注释的形状）。
- 夹具 `pristine_text()` 补上那段 doc comment，否则新锚点匹配不上、整组退化成
  `blocked_by_shape`。
- 数组名断言改为 `abk_kcompressd_nodes[`，并把"为什么是复数"写进注释。
- `tests/implementation_audit.py` 的 `REQUIRED_CONTENT` 增加
  `static bool abk_kcompressd_store(struct page *page);`。
- 引擎步索引 2 → 3。


---

<a id="batch-40"></a>

## Batch 40(v0.45.0)

主题：**erofs 预读解压的临时缓冲放开**，外加对「上游有没有 erofs 优化补丁能提升 zram 压缩性能」
这个问题的完整调查与裁决。落地 **1 组**（`scripts/batch40_core_erofs_readahead.py`，
core 64 → **65**，模块 `0.44.0` → `0.45.0`）；这是本模块第一个 `fs/erofs/` 组。

### 1. 调查结论（本批的起点）：erofs 补丁**无法**提升 zram 压缩性能

原始需求是「查看上游是否有 erofs 相关的优化补丁，移植下来以此优化 zram 等的压缩性能」。
调查结论是**这条桥不存在**，五条证据（已写进 `plan.md` 的「排除记录（不再重议）」）：

1. **代码上不共享压缩路径。** erofs 的解压实现全在 `fs/erofs/` 内——LZ4 走
   `decompressor.c` 的 `z_erofs_lz4_decompress()` → `LZ4_decompress_safe_partial()`，
   LZMA 走 `decompressor_lzma.c`；而 zram 经 crypto 层：`drivers/block/zram/zcomp.c` 的
   `zcomp_strm_init()` 调 `crypto_alloc_comp()`，落到 `crypto/lz4.c`（它 `#include <linux/lz4.h>`）、
   `crypto/zstd.c` 等。**唯一真正共用的是 `lib/lz4`。**
2. **上游 `lib/lz4` 在 `v5.15..v7.2` 只有 6 个提交，其中零个是性能优化：**

   | sha | 主题 | 性质 |
   |---|---|---|
   | `f0ef073e213a` | `include/linux/lz4.h: add some missing macros` | 宏搬移，提交信息明写 "No logic changes" |
   | `5f60d5f6bbc1` | `move asm/unaligned.h to linux/unaligned.h` | treewide 头文件改名 |
   | `751884743025` | `lib: lz4hc: export LZ4_resetStreamHC symbol` | 符号导出 |
   | `2d8867f3e083` | `lib: make LZ4_decompress_safe_forceExtDict() static` | 消 build warning |
   | `eafc0a02391b` | `lz4: fix LZ4_decompress_safe_partial read out of bound` | 安全修复（5.15.y 已带；按政策安全修复出局） |
   | `22c033989c3e` | `include/linux/unaligned: replace kernel.h …` | 头文件清理 |

   方法：`git.kernel.org` cgit 按 **tag 可达性**逐页走完（`log/lib/lz4/?id=v5.15..v7.2`），
   不是 committer-date 窗口——后者会把子系统树的提交日期误当发布边界（`docs/survey_7_2_mm_reclaim.md`
   的方法论，本批沿用）。
3. **跨越方向是反的。** `751884743025`（导出 `LZ4_resetStreamHC`，提交信息写着 "needed to enable
   lz4hc dictionary support"）是 Sergey Senozhatsky 的 **zram 字典系列**，同一系列的
   `eb826a01909a`「zram: recalculate zstd compression params once」是第 15 篇；而
   `f0ef073e213a` 那次宏搬移才是 Gao Xiang 的 erofs 侧清理。**是 zram 动了 `lib/lz4`，不是 erofs。**
4. **erofs 自身的「压缩优化」全是读路径解压**：LZ4 预留页池、per-CPU 解压 kthread、
   compressed large folio、Zstd/DEFLATE 解压器支持（`7c35de4df105` / `ffa09b3bd024`）——
   都不碰 zram 的压缩/解压。而且 `EROFS_FS_PCPU_KTHREAD` / `_HIPRI` **ACK 5.15 早已自带**
   （`fs/erofs/Kconfig` 里两个 config 都在，真机 `/proc/config.gz` 亦均为 `y`）。
5. **设备侧的致命一击。** 真机 `CONFIG_ZRAM_DEF_COMP="lz4kd"`（厂商编解码器，
   `CONFIG_CRYPTO_LZ4KD=y`）、二级 `zstd`。即便 `lib/lz4` 将来有了优化，也落在
   「既不是主算法、也不是 lz4 二级」的位置。

顺带说明 **`lib/zstd`**：上游 v5.16（1.4.10）、v6.4（1.5.2）、v6.15（1.5.7）三次整库导入确实会惠及
二级 zstd，但那是 ~40 文件的库替换 + `crypto/zstd.c` API 改写，属子系统重写、且与 erofs 无关，
记为**另立项目**，不并入本批。

### 2. 落地：`erofs_readahead_relaxed_gfp`（`d9281660ff3f`，v6.9）

调查同时找出**上游唯一在 ARM64 Android 5.15 真机上实测过的 erofs 解压优化**，即本组。

**机制。** erofs 用**原地解压**：压缩数据所在的页直接当输出缓冲复用。LZ4 是 LZ77 家族、需要滑动
窗口，当窗口跨出已映射的输出页时，内核只能分配临时「短生命周期」bounce 页
（`Z_EROFS_SHORTLIVED_PAGE`）。5.15 的两个解压器都无条件用

```c
victim = erofs_allocpage(pagepool, GFP_KERNEL | __GFP_NOFAIL);
```

**无论前台同步读还是后台预读，一律死等**——预读本来可以失败（下一次同步访问会重读），却仍会进
直接回收。上游给 `struct z_erofs_decompress_req` 加了 `gfp_t gfp`，按 pcluster 设值，预读路径用
`GFP_NOWAIT | __GFP_NORETRY`，同步读保持 `GFP_KERNEL | __GFP_NOFAIL`。

**上游数字**（ARM64 Android、8 核 8 GB、5.15 LTS、EROFS 4k pcluster，多应用启动平均）：
3364 → 2684 ms（**−20.21%**，64k 滑窗）/ 2079 → 1610 ms（**−22.56%**，16k 滑窗），
镜像体积几乎不变。**这是上游口径、上游负载；本批不主张设备侧提速。**

### 3. 真机前提核查：按 inode 逐条核，不看 superblock

`d9281660ff3f` 只在挂载的 erofs **确实带压缩**时才是活代码，所以先核前提（本仓先例：Batch 38 的
真机核查纠正过两处错误前提）。**但 superblock 的 `feature_incompat` 位单独不够**：`LZ4_0PADDING`
（0x1）与 `u1.lz4_max_distance` 的默认值会让未压缩镜像看起来一样——本机读到的正是
`feature_incompat = 0x1`（**无** `COMPR_CFGS` 0x2、**无** `BIG_PCLUSTER`）。

于是改成**逐 inode 判定**：从挂载的 `/dev/block/dm-N` 拉 16 MB 头部，按 5.15 的 on-disk 格式走目录树，
读真正被目录项引用到的普通文件 inode 的 `i_format` datalayout：

| 镜像 | 文件 | nid | `i_size` | datalayout |
|---|---|---|---|---|
| `dm-1` = `/` | `init.environ.rc` | 135 | 621 | `FLAT_INLINE`（2，未压缩） |
| `dm-1` = `/` | （子目录内） | 640 | 12880 | **`FLAT_COMPRESSION`（3）**，`compressed_blocks=2` |
| `dm-3` = `/vendor` | `build.prop` | 110 | 16314 | **`FLAT_COMPRESSION`（3）**，`compressed_blocks=2` |

`/vendor/build.prop` 16314 B 压进 2 个块（8192 B）≈ 2:1，正是 LZ4 在 prop 类文本上的典型比值。
**前提成立 ⇒ 解压路径在真机上确实是活的。** 目录走查的正确性自证：`/` 的目录项还原出 Android
真实根目录（`adb_keys apex bin bootstrap-apex config cust data … opconfig opcust postinstall proc
product sdcard second_stage_resources storage sys system system_dlkm system_ext tmp vendor`），
`/vendor` 还原出 `app bin bt_firmware build.prop dsp etc firmware firmware_mnt framework gpu lib
lib64 odm odm_dlkm overlay rfs` ⇒ 取到的 nid 不是误报。

**滑窗与 pcluster 尺寸**：`u1.lz4_max_distance = 0xFFFF = 65535` ⇒ **64 KiB 滑窗**；
无 `BIG_PCLUSTER` ⇒ **4 KiB pcluster**。正落在上游表的 64k 窗那一列（−20.2%），不是 16k 窗那列。

**顺带核实的 5.15 on-disk 格式要点**（后续 erofs 工作复用，两个坑）：

- `struct erofs_dirent` 在 5.15 是 **12 字节**（`__le64 nid; __le16 nameoff; __u8 file_type;
  __u8 reserved;`），不是上游后来的 16 字节（上游把 `reserved` 扩成 `reserved[5]`）。按 16 字节走
  会得到一堆看似「垃圾 nid」的错位。
- `struct erofs_xattr_ibody_header` 是 **12 字节**，`erofs_xattr_ibody_size() = 12 + 4*(icount-1)`
  （`icount` 为 0 时整体 0）。inline 目录数据起点 = inode 偏移 + 32 + 该值；算成 `4*(icount-1)`
  会整体错位 4 字节。
- `nameoff` 相对**目录数据块起点**（不是相对目录项自身）；每块 `maxsize` = 第一个目录项的
  `nameoff`，目录项数组占 `[0, maxsize)`、名字区占 `[maxsize, blocksize)`，各名字正序连续、无 NUL 终止。
- `EROFS_INODE_FLAT_COMPRESSION = 3` / `_LEGACY = 1` / `FLAT_INLINE = 2` / `FLAT_PLAIN = 0`，
  位域在 `i_format` 的 `[1,4)`（`EROFS_I_DATALAYOUT_BIT 1`、`_BITS 3`）。

复现方法、四档 config 抄录与可执行探针见 `research/erofs_readahead/vermeer_check_20260922.md`
与 `research/erofs_readahead/erofs_probe_inode.py`。

### 4. 5.15 形态六处差异，以及一个会静默把行为写反的极性陷阱

全部是**上游形态改写**（同 Batch 35 的 FUSE 前缀缺页），所以**不加 `ABK stable_515_backport:` marker**：
将来某个基线自己带上 `d9281660ff3f` 时必须逐字节不动并报 `already_present`。

1. **`struct z_erofs_pcluster` 在 5.15 位于 `fs/erofs/zdata.h`**（上游 v6.6 才搬进 `zdata.c`），
   上游锚点 `bool multibases;` 在本基线不存在。新位放在 `algorithmformat` 之后、`compressed_pages[]`
   柔性数组之前；槽位由 `struct_size(a, compressed_pages, maxpages)` 自动增长，`kmem_cache_zalloc()`
   保证初值 `false`（这正是「复位为假」的前提）。
2. **不需要上游新加的 `bool ra` 参数。** 5.15 的 `struct z_erofs_decompress_frontend` 本来就有
   `bool readahead`——`DECOMPRESS_FRONTEND_INIT()` 不初始化它（即 false），只有
   `z_erofs_readahead()` 置 `true`，且 `z_erofs_pcluster_readmore()` 已在读 `f->readahead`。
   所以 `z_erofs_do_read_page()` **直接读 `fe->readahead`**，签名与三个调用点一个不动——
   比上游形态更小、更安全。另外 `fe->pcl` 在 5.15 也不存在，pcluster 是 `clt->pcl`
   （`clt = &fe->clt`）；`z_erofs_collector_begin()` 在返回 0 前的 `out:` 块自己就解引用
   `clt->pcl`，故**非空可证**，新加的解引用不会触空。
3. `z_erofs_decompress_pcluster()` 里的 rq 字面量末项是无逗号的 `.partial_decoding = partial`，
   加 `.gfp` 要补一个逗号（上游末项是 5.15 没有的 `.fillgaps = pcl->multibases,`）。
4. **复位点**跟 `cl->nr_pages = 0; cl->vcnt = 0;` 走（5.15 没有上游那个 pcluster 状态块），
   位置相对消费者（`z_erofs_decompress_pcluster()` 尾部）与上游一致。顺序保证了过期位是**安全**的：
   只有「某个 pcluster 的收集者全是预读」才可能带着 `false` 进解压，而过期的 `true` 只是退化回
   打补丁前的 NOFAIL，绝不会让同步读失败。
5. 两个上游 hunk **无 5.15 载体、不落**：`decompressor_deflate.c`（5.15 没有 DEFLATE 解压器），
   以及 LZMA 里 `rq->fillgaps` 去重分支那一处（5.15 的 LZMA 解压器不用 `fillgaps`）。
   LZMA 的 bounce 页 hunk 与它新加的 `failed:` 标号**都落**——5.15 的该函数只有两处 `again:`、
   没有 `failed:`，标号是空的。
6. LZMA 的参数改名（`pagepool` → `pgpl`）是化妆品，**不落**。

**极性陷阱（本批最容易写反的一处）。** 上游把字段命名为 `besteffort`、注释写「whether extra buffer
allocations are best-effort」，却用 `besteffort |= !ra` 置位、用
`besteffort ? GFP_KERNEL | __GFP_NOFAIL : GFP_NOWAIT | __GFP_NORETRY` 读取——
**true 表示「必须成功」，名字与语义相反**。极性由上游自己的调用点确证：`z_erofs_read_folio()`
传 `false`（同步 ⇒ NOFAIL）、`z_erofs_readahead()` 传 `true`（⇒ NOWAIT）、
`z_erofs_pcluster_readmore()` 传 `!!rac`。照名字抄就会把两侧对调。
故 `tests/stable_5_15_test.py` 与 `tests/implementation_audit.py` **都按标志串钉**而不是按字段名：
`REQUIRED_IN_FUNCTION` 里 `z_erofs_decompress_pcluster` 必须同时含
`GFP_KERNEL | __GFP_NOFAIL :` 与 `GFP_NOWAIT | __GFP_NORETRY`，`z_erofs_do_read_page` 必须含
`clt->pcl->besteffort |= !fe->readahead;`。

**安全性按调用图追过（不是假定）。** 预读时 `z_erofs_lz4_prepare_dstpages()` 返回 `-ENOMEM`
⇒ 页保持 not-uptodate（`SetPageError()`），下一次同步访问走 `z_erofs_readpage()`——
它既不检查 error 位也不看 `readahead`，以 `GFP_KERNEL | __GFP_NOFAIL` 重读。**不能失败的那条路
仍然不能失败。** 这是上游的设计，本模块不主张独立测量。

### 5. 另一条裁决：`0f6273ab4637` 不可移植

`0f6273ab4637`（「erofs: add a reserved buffer pool for lz4 decompression」，v6.10，同作者）
看起来是本组的天然后续（默认 `reserved_pages=0` 即关闭，上游报相机冷启动平均省 150 ms），
但**全部上下文是上游 v6.8 才有的全局 `z_erofs_gbufpool`**（`zutil.c` 的 `z_erofs_gbuf_init()`、
`module_param_named(global_buffers, ...)`）。android13-5.15 的 `fs/erofs/` 里 `gbuf` /
`global_buffers` / `z_erofs_gbuf_init` / `z_erofs_gbufpool` **grep 全为 0**
（`internal.h`/`zdata.c`/`compress.h`/`pcpubuf.c` 逐文件核对）——5.15 是 **per-call 局部 pagepool**
（`z_erofs_readpage()`/`z_erofs_readahead()` 各自 `struct page *pagepool = NULL;`，
`erofs_allocpage()` 定义在 `fs/erofs/utils.c`）。硬移植要先补那层基底 ⇒ **前置链，不是单批
bounded graft**，同 `fb176750266a`（erofs file-backed mount）与 `9909b088b1f0`（zsmalloc `pool->lock`）
的裁决形态。已记入排除记录。

非性能项一并记录、不落：`cf7f2732b4b8`（per-CPU kthread 打开时默认开 HIPRI）只是 1 行 Kconfig
且真机 config 早已显式选 `EROFS_FS_PCPU_KTHREAD_HIPRI=y`，属 config 层；
`1001042e54ef`（短生命周期页不再用 refcount 记账）是 memdescs 铺垫重构、无收益主张。

### 6. 验证

六道门禁，四档参考树（167/178/194/216）实测：

| 门禁 | 结果 |
|---|---|
| `python3 -m py_compile scripts/*.py tests/*.py` | 通过 |
| `bash -n setup.sh scripts/*.sh tests/*.sh tools/*.sh ksu/*/*.sh` | 通过 |
| `python3 tests/stable_5_15_test.py` | 全绿（新增 `test_batch40_erofs_readahead`，含双遍幂等、`already_present`、post-v6.9 形态降级与未知形态降级四条行为断言） |
| `python3 tests/step_audit.py <tree>` | **194/216 全绿**；167/178 红一处（见下） |
| `python3 tests/implementation_audit.py <tree>` | **四档全绿** |
| `bash tests/smoke.sh <tree>` | **194/216 `SMOKE OK`**；167/178 红一处（见下） |

单 child 干跑（四档一致）：`erofs_readahead_relaxed_gfp | applied | d9281660ff3f | 8 hunk(s)
applied, 0 already present`。

**已知局限（一处既有红项，非本批引入）。** 167/178 档 `step_audit.py` 与 `smoke.sh` 各红一处，
都是 **Batch 38 的 `memcg_dying_bailout`**：它的 `include/linux/memcontrol.h` 锚点
（`extern int mem_cgroup_init(void);
#else /* CONFIG_MEMCG */` 与其 `#else` 存根）在 167/178
计数为 **0**、在 194/216 为 1，即该组在 167/178 上本就 `blocked_by_shape`。已用 **pristine HEAD**
在同一批参考树上复现同一失败以排除本批嫌疑：167 档 pristine 为 `applied 63 + blocked 1`（期望 64），
本批后为 `applied 64 + blocked 1`（期望 65）——**本批恰好 +1 个 applied，那处红项原样不动**。
（本批新引入的 `erofs` fixture 缺口一度让 194/216 也红，原因是漏了 `tests/smoke.sh` 的
`SMOKE_FILES`——smoke 有自己的一份最小 fixture 列表，与 `FETCH_FILES`/`AUDIT_FILES` 是三处独立清单；
补上后 194/216 即 `SMOKE OK`。）

产物侧：`module.conf` 的 `ABK_MODULE_VERSION` 与 `ABK_MODULE_SET_VERSION` 均 `0.44.0` → `0.45.0`，
两个 description 各追加一段；`tests/sublevel_matrix.py` 的 `GROUP_COUNTS["stable_backport_core"]`
64 → **65**（不进 `PRE_APPLIED`：`d9281660ff3f` 是 v6.9 性能提交、无 `Cc: stable`，
四档基线均不带）；fixture 三处同步
（`tests/fetch_sublevel_tree.sh` FETCH_FILES、`tests/step_audit.py` AUDIT_FILES、
`tests/smoke.sh` SMOKE_FILES，各加五个 erofs 文件）；上游补丁存
`research/upstream-5.15.y/patches/d9281660ff3f.patch`。

### 7. 未做 / 明确不做

- **未做设备 A/B，不主张提速。** 上游的 −20% 是上游负载与上游口径；本批只证前提成立（真机 erofs
  确实带 LZ4 压缩）与移植忠实（极性、复位、重读路径逐条核对）。
- 不落 `0f6273ab4637`（前置链，见 §5）；不落 `cf7f2732b4b8` / `1001042e54ef`（见 §5）。
- 不动 `lib/lz4`（上游无性能提交可搬）、不动 `lib/zstd`（子系统重写，另立项目）。
- 不碰 `fs/f2fs`、`drivers/scsi/ufs`（sibling suite 红线）。
- 本模块的 C 只有编译能真证伪（AGENTS.md trap 6/7）：本组不新增 `module_param`、也不引用任何
  `CONFIG_*` 门内符号（`gfp_t` 是基础类型），两条陷阱均不适用；发布时仍以 ABK CI 编译门禁为准。

---

<a id="batch-39"></a>

## Batch 39(v0.44.0)

主题「v7.2 分配器批量清页」+「MGLRU 系列的不可移植结论」。前者落地 1 组（`scripts/batch39_core_pagealloc_batch_clear.py`，
core 63 → **64**）；后者不落地，但把 survey §1 从「强烈推荐」改判为「不可移植」，证据一并记入
`docs/survey_7_2_mm_reclaim.md`。

### 1. 落地：`pagealloc_batch_clear`（`b001cf7d16dd`，v7.2）

`kernel_init_free_pages()` 在 `!CONFIG_HIGHMEM` 下把 numpages 次
`kmap_atomic()`/`clear_page()`/`kunmap_atomic()` 换成对整个连续区间的一次 `memset()`，
HIGHMEM 分支逐字节保留 5.15 原循环（那些页面确实需要 kmap）。

上游数字：8192×2MB HugeTLB（16 GB）+ `init_on_alloc=1`，0.445 s → 0.166 s（**−62.7%**）；
Graph500 内核态时间 −50.3%（64C128T）/−39.0%（16C32T）。**全是服务器负载，本批不主张设备侧提速。**

### 2. 实现时推翻了 survey 初版的两个结论

**（a）5.15 的连续清页原语不是 `clear_huge_page()`。** survey 写它在
`include/linux/highmem.h`；实测它在 `include/linux/mm.h:3266` 声明、`mm/memory.c:5899` 定义，
而且**不是**连续清页——它经 `process_huge_page()`/`clear_subpage()` 仍然逐 subpage 调
`clear_user_highpage()`。5.15 根本没有 7.2 的 `clear_pages()`，所以批量原语只能内联书写
（上游自己的 author note "move clear_highpages_kasan_tagged() to page_alloc.c" 也是这个路子）。
**影响**：`include/linux/highmem.h` 不必进三处 fixture，改动收缩到 `mm/page_alloc.c` 一个文件。

**（b）「`CONFIG_INIT_ON_ALLOC_DEFAULT_ON=y` + `CONFIG_KASAN_HW_TAGS=y` ⇒ 每次分配都走这个逐页循环」
是错的。** 5.15 的 `kasan_has_integrated_init()` 就是 `kasan_hw_tags_enabled()`
（`include/linux/kasan.h:86`），而后者是 `static_branch_likely(&kasan_flag_enabled)`——
一个**默认 false** 的 static key（`include/linux/kasan-enabled.h`）。于是：

| 运行时状态 | `should_skip_kasan_unpoison()` | `post_alloc_hook()` | 循环是否活 |
|---|---|---|---|
| HW-tags KASAN **开** | false（普通 flag） | `kasan_unpoison_pages()` 自己清零，`kasan_has_integrated_init()` 清掉 `init` | **否** |
| HW-tags KASAN **关** | true（`!kasan_hw_tags_enabled()` 分支） | 整块跳过，`init` 保持 true | **是** |

free 路径两条都不通：`CONFIG_INIT_ON_FREE_DEFAULT_ON` 在 `gki_defconfig` 未设。

### 3. 为什么移植仍然安全（可证明，不是假定）

唯一语义差异是去掉逐页 KASAN tag 对，逐条 discharge：

- `page_kasan_tag_reset()` 就是 `page_kasan_tag_set(page, 0xff)`（`include/linux/mm.h:1587`），
  而 `page_kasan_tag_set()` 用 `try_cmpxchg` 把存下的值写回去（`:1571`）。所以这一对是
  「读-改-写回到原点」，`page->flags` 的可观测状态不变，删掉它不可能改变任何已记录 tag。
- reset 的另一个可能影响是改变传给 `clear_highpage()` 的地址——**没有**：arm64 的
  `page_address()` 是 `lowmem_page_address()`（`include/linux/mm.h:1702` → `__va()`），
  不带 KASAN tag。`kasan_reset_tag()` 仍按上游写法带上，在本基线上可证明是恒等操作。
- 「KASAN 开着且本函数仍被调用」这一唯一危险 regime **不可达**：绕过
  `kasan_has_integrated_init()` 只有 `should_skip_kasan_unpoison()` 末行
  `init_tags || (flags & __GFP_SKIP_KASAN_UNPOISON)`（`mm/page_alloc.c:2537`）一条路，
  而 `__GFP_ZEROTAGS` 被上面的 `init_tags` 分支自己消费（该分支已置 `init = false`），
  `__GFP_SKIP_KASAN_UNPOISON` 在**全树无任何使用方**（已 grep）。
- `free_pages_prepare()` 断言 `!PageTail(page)`，两个调用点都从 head page 传 `1 << order`，
  区间确实连续——这正是单次 `memset` 的前提。`!IS_ENABLED(CONFIG_HIGHMEM)` 即 arm64 的配置，
  所有可达页面都在线性映射内，`page_address()` 有效。

**不改函数名**：上游把 `kernel_init_pages()` 改名 `clear_highpages_kasan_tagged()`（改完后它不只服务
free 路径），5.15 的 `kernel_init_free_pages()` 同样服务 `post_alloc_hook()`，但改名零收益、
却要在整棵树最热的分配路径上多两个锚点，故不携带。

### 4. 不落地：MGLRU 回收循环系列（12 commit，封面 `0491e9f75c15`）

survey 初版把它评为「强烈推荐」，理由是「5.15 已有 `isolate_pages()`/`evict_pages()` 这对拆分，
与 7.2 的 `scan_folios()`/`evict_folios()` 一一对应，移植性质与 Batch 37-mglru 同族」。
**逐条取回 12 个补丁对照基线后，这个理由是错的：名字对应，分解方式不对应。** 系列踩在五项
5.15 没有的中间重构之上：

- `should_run_aging()`：7.2 是 4 参纯谓词；5.15 是 **6 参**且**自己算** `nr_to_scan`
  （遍历所有 generation，`mm/vmscan.c:4282`）。
- `get_nr_to_scan()`：7.2 3 参返回 `>0`；5.15 4 参，用返回 0 表达「该 aging 了」（`:4949`）。
- 顶层循环：7.2 叫 `try_to_shrink_lruvec()`；5.15 叫 `lru_gen_shrink_lruvec()`，
  且贯穿辅助函数的是 `can_swap` 而不是 `swappiness`（`:5033`）。
- `scan_folios()` 返回 `scanned` + `isolatedp` 出参、`isolate_folios()` 跨 type 累加
  `total_scanned`；5.15 的 `isolate_pages()` 遇到第一个非零 `scanned` 就 break 并返回它（`:4800`）。
- `for_each_evictable_type()` 与 `root_reclaim()`：5.15 的 `mm/vmscan.c` 里各 **0 次**出现。

逐条结论（详见 survey §1 表格）：`790d3abeca09`（改名，5.15 名字不同，无事可做）、
`16b475d2ac3c`（5.15 的 `isolate_pages()` 只在 `scanned == 0` 时才回退 type，**已是修复后形状**）、
`acd22fbb9f47`（5.15 的 `isolate_page()` 没有那条 swap-constrained 检查，且它的
`sc->may_writepage` 守卫是更晚的细化，**已是修复后形状**）三条是 no-op；
`12316f7902f8`（survey 里最被看好的手机向那条）**大部分已是 5.15 行为**——5.15 把中止放在
`get_nr_to_scan()` 里，aging 之后它*返回 `nr_to_scan`*（即先 age 再扫），
只有 `DEF_PRIORITY`（刻意不 age）和 kswapd 两条例外，没有那个无条件 `break` 可删；
`6cbdd9726fb5` 碰 `mm/swap.c`，5.15 无此文件；其余七条都被上述中间重构挡住。

`f37d3708b676`（系列里唯一有实测数字的，+29%/−23%/−43%）另有一层障碍：它要搬移的那段
flusher 唤醒，正是**本模块自己**的 `mglru_wake_flushers`（Batch 37，v6.13 `1bc542c6a0d1`）
在 `lru_gen_shrink_lruvec()` 尾部生成的文本。后注册的组不能改先注册组重写过的文本——
那会破坏该组的幂等探针（`docs/group_recipe.md` trap 5，Batch 21/24 的补救办法是排序而非改写），
而它需要的逐批 `isolated` 计数又来自被挡住的 `3a72e078b4a3`；其 `reclaim_throttle()` 载荷
还需要 5.15 没有的 `VMSCAN_THROTTLE_WRITEBACK`。

**结论**：忠实移植不是 graft 而是对设备主回收路径约 500 行的重构，要连带搬六项中间重构，
换来的还是服务器数字。按「性能移植不能以稳定性为代价」的口径，不值得这个 panic 风险。
若将来要做，正路是先把中间重构成独立的、各自可审计的组，再动回收循环本身。

### 5. 验证

```
1. py_compile scripts/*.py tests/*.py                     OK
2. bash -n tests/smoke.sh                                 OK
3. python3 tests/stable_5_15_test.py                      all checks passed
4. python3 tests/step_audit.py <194>                      STEP AUDIT OK (5.15.194)
5. python3 tests/implementation_audit.py <194>            IMPLEMENTATION AUDIT OK
6. ABK_TEST_SUB_LEVEL=194 bash tests/smoke.sh <194>       SMOKE OK (exit 0)
   core: pass1={'applied': 61, 'already_present': 3}  pass2={'already_present': 64}
   .abk-orig leftovers: 0
```

另外单独驱动新组做了施前/施后目视核对（不依赖门禁结论）：`applied` → 1 hunk，
第二遍 `already_present` 且字节相同；生成的函数体与上文 §1 描述逐字一致，两个调用点
（`mm/page_alloc.c:1500`、`:2600`）未改动。

`tests/implementation_audit.py` 补了本组的行为门禁（recipe §3）：`kernel_init_free_pages`
内 must-have 钉住 `kasan_disable_current()`/`kasan_enable_current()` 这对、`!IS_ENABLED(CONFIG_HIGHMEM)`
守卫、`memset(kasan_reset_tag(page_address(page)), 0,` 与 `(unsigned long)numpages * PAGE_SIZE);`，
并保留 `clear_highpage(page + i);` 证明 HIGHMEM 分支没被顺手删掉。**已做反向验证**：把
`kasan_reset_tag()` 从 graft 里去掉，审计报
`AUDIT FAIL: core/pagealloc_batch_clear: kernel_init_free_pages missing required text: 'memset(kasan_reset_tag(page_address(page)), 0,'`
并以 1 退出。

**rebase 后复跑**：本批最初在 Batch 38 的父提交上开发，开 PR 前 rebase 到已合入的
main（含 `717c046` 把 `LRU_GEN_ENABLED` 搬进默认层、`243ac34` 的真机核查更正）。
`module.conf` / `plan.md` / `docs/survey_7_2_mm_reclaim.md` 三处有冲突，按「主线侧保留、
本批只叠加」解掉：主线侧的两处 description 与 Batch 38 索引行原样保留，只把版本号抬到
0.44.0；survey 的设备实测表与 §6 的 Tasks-RCU 更正保留，本批改写的 §1/§3 覆盖旧结论。
解冲突后**六道门禁全部重跑一遍**，结果与上表一致（core 64，pass2 全 already_present，
0 个 `.abk-orig` 残留）——`717c046` 动过 `scripts/abk_stable_core.py` 的 config 分层和
`tests/stable_5_15_test.py` 的 runner，不复跑无法确认两者兼容。

**已知局限**：只跑了 194 一档；`config_gate_audit.py` 需要真实构建的 `.config`，本地没有，
未跑。**未做设备 A/B，不主张提速。**

<a id="batch-38"></a>

## Batch 38(v0.43.0)

主题「Linux 7.2 MM/Reclaim 筛选后首批落地」。调研全文见 `docs/survey_7_2_mm_reclaim.md`，本批只落地其中
按「真实性能收益 + 真能移植」口径筛出的 6 组，全部在 `scripts/batch38_core_mm_safety_perf.py`，
core 组数 57 → **63**。

### 0. 调研口径：为什么不能用 committer date 界定一个内核版本

v7.2 触及 `mm/` 的 commit 共 **366** 条。这个数字是拿 tag 可达性比出来的：GitHub API 在
`sha=v7.1` 与 `sha=v7.2` 下分别列 `path=mm`，取差集；再用 cgit 的 `log/mm/?id=v7.1..v7.2`
全量翻页交叉核对，两者一致（差集的 245 条全部落在 cgit 的 366 条内，零遗漏）。

最初的窗口法（committer date 2026-06-13..08-16）只覆盖到 **121** 条、漏掉 **245** 条，
而且混入了 **432** 条 v7.2 之后才进 master 的 commit——原因是子系统树在 Linus 拉取前几周
就提交了补丁，committer date 落在 4/5 月。**教训记在这里，后续任何按版本筛选的调研都适用。**

> kernel.org 现已不可访问（解析到假 IP，TLS 握手失败）。取补丁改走
> `https://api.github.com/repos/torvalds/linux/commits/<sha>`（返回 `commit.message` +
> `files[].patch`），未认证 60 次/小时（IP 级）。

### 1. 六组明细

| # | 组名 | 上游 | 落点 | 性质 |
|---|---|---|---|---|
| 1 | `huge_memory_imap_split_uaf` | `e923bd21058e`（v7.2）；**以 5.15.y 回移 `f87c08060818` 为移植文本** | `mm/huge_memory.c` | 稳定性/UAF |
| 2 | `swap_readahead_lru_add_drain` | `a4519e5b648a`（v7.2） | `mm/swap_state.c` | 锁竞争 |
| 3 | `vmscan_tasks_rcu_qs` | `25f52e812168`（v7.2）；以 5.15.y `4cdc1bdf4094` 为移植文本 | `mm/vmscan.c` | 停顿类 |
| 4 | `filemap_mmap_miss_tried` | `9b0fcac3cfe7`（v7.2，1/2） | `mm/filemap.c` 的 `filemap_map_pages()` | 预读 I/O |
| 5 | `memcg_dying_bailout` | `0beeaf14e7b9` + `e13f634f50d5` + `757dd8193f6c` + `10228e0a5123`（v7.2） | `include/linux/memcontrol.h` + `mm/memcontrol.c` | 尾部延迟 |
| 6 | `buddyinfo_nolock` | `aaa98b100ea8`（v7.2） | `mm/vmstat.c` | 锁竞争 |

### 2. 安全性逐条核对（移植前查，不是移植后补）

**组 1（i_mmap split UAF）**：`split_huge_page_to_list()` 在 5.15 `mm/huge_memory.c:2680` 取
`i_mmap_lock_read()`，原先是跨过 `__split_huge_page()` 一直持到 `out_unlock`（`:2758`）才释放；
而 `__split_huge_page()` 内部会解锁并释放 after-split 子页，页面没了之后 `mapping` 及其 inode
可能被并发 `evict()`/`iput()` 先释放，最后一次 `i_mmap_unlock_read(mapping)` 就成了解引用已释放内存。
三条 required 步骤缺一不可：签名加 `mapping` 参数、在释放子页的循环**之前**提前解锁、调用点传参后
立刻 `mapping = NULL`。安全性依据（逐条在 5.15.194 树上核实）：
- `__split_huge_page()` 全文件**只有一个**调用点（`:2740`），签名改动不会遗漏第二处；
- anon THP 走 `mapping = NULL` + `anon_vma_lock_write()`（`:2668`），新的 `if (mapping)` 天然跳过，
  而外层 `out_unlock` 的解锁本来也跳过 ⇒ 既不会双解锁也不会漏解锁；
- file THP 路径提前解锁后调用点把 `mapping` 置 NULL，`out_unlock` 的释放随之跳过；该分支此后只碰
  `ret = 0`，`xa_unlock(&mapping->i_pages)` 在 `else`/`fail` 路径，到不了这里；
- 提前解锁发生在 head page 仍持锁时，这正是钉住 inode 的前提，也是该修复「正确」而非仅仅「更早」的原因。

**组 2（删 swap readahead 的 lru_add_drain）**：这里读进来的页面由调用方
（`do_swap_page()` → `lru_cache_add()`）挂到 per-CPU pagevec，该批次由后续分配的
`lru_add_drain()`/`lru_add_drain_all()` 自然排空，LRU 驻留本就是异步语义；两点之间没有任何代码
读 LRU 驻留状态，所以不移除任何正确性依赖。5.15 有三处 `lru_add_drain()`，删的是
`swap_cluster_readahead()`（`:659`）与 `swap_vma_readahead()`（`:831`）两处，
`:317`（另一函数）保留。**trap 1 专项处理**：删行类改动的 `new` 是 `old` 的前缀，会让
`replace_once` 直接短路成 `already_present` 而永不落地，所以两个锚点都把 `skip:` 标签和
空行/注释上下文一并带进去，使 `new` 不再是 `old` 的子串。

**组 3（Tasks-RCU QS）**：5.15 的 `cond_resched_tasks_rcu_qs()` 在 `include/linux/rcupdate.h`
是**无条件宏** `do { rcu_tasks_qs(current, false); cond_resched(); } while (0)`，没有
`CONFIG_TASKS_RCU` 门，所以永远编得过。`rcu_tasks_qs()` 在 `CONFIG_TASKS_RCU_GENERIC` 下展开为
`rcu_tasks_classic_qs()` + `rcu_tasks_trace_qs()`，其中 classic 那个清
`current->rcu_tasks_holdout` 需要 `CONFIG_TASKS_RCU`。

> **设备核查后更正**：初版这里写「本机 GKI 开 `TASKS_TRACE_RCU` 而非 `TASKS_RCU`，编译后与原先
> 等价」——**错**。真机（vermeer，`5.15.216-...-pr22-4152336`）上 `zcat /proc/config.gz` 给出
> `CONFIG_TASKS_RCU_GENERIC=y`、`CONFIG_TASKS_RCU=y`、`CONFIG_TASKS_TRACE_RCU=y`，
> `/proc/kallsyms` 里 `call_rcu_tasks`/`synchronize_rcu_tasks` 是真实全局符号（`#else` 分支会
> 把它们别名成 `call_rcu`/`synchronize_rcu`）。所以 classic holdout 清除**确实编进去了**，
> 本组在这台设备上有真实作用：回收任务成为 holdout 时每轮扫描都上报静止状态。方向是「少报了
> 收益」而非「多报」，但陈述已改正。仍未测速，不主张具体提速数字。

**组 4（mmap hit 不误计 TRIED）**：锚点是 `filemap_map_pages()` 逐 PTE 循环里的
`if (mmap_miss > 0) mmap_miss--;`，全文件唯一（另一处递减是 `filemap_fault()` 的
`WRITE_ONCE(ra->mmap_miss, --mmap_miss)`，递增侧是 `++mmap_miss`）。
范围限制：mainline 那个块还带 `(map_ret & VM_FAULT_NOPAGE)` 与
`!folio_test_workingset(folio)` 两项，5.15 的无条件递减两者都没有，不重构循环无法移植，
故只加 `FAULT_FLAG_TRIED` 一项。与 Batch 30 的 `readahead_mmap_miss_race` 不冲突：那一组改的是
`do_async_mmap_readahead()` 里的递减，本组改 `filemap_map_pages()` 里的递减。

**组 5（memcg dying bailout）**：只在 css 已标记 dying 时触发，也就是 `cgroup_rmdir()` 已经决定拆它、
页面反正要被 reparent 的时候，提前停手不损失任何东西。5.15 的 `kill_css()`
（`kernel/cgroup/cgroup.c:5720`）先 `css->flags |= CSS_DYING` **再** `css_clear_dir()`，
正是该修复依赖的顺序，已在 2025-12 基线上核实。5.15 既无 `memcg_is_dying()` 也无
`css_is_dying()`，只有 `include/linux/cgroup-defs.h` 里的 `CSS_DYING` 标志；按上游位置把
`memcg_is_dying()` 补进 `include/linux/memcontrol.h`（`CONFIG_MEMCG` 块 + `#else` 存根），
直接测标志。memcg-v1 两处按 5.15 布局重锚到 `mm/memcontrol.c`（`:3433`/`:3575`）——5.15
**没有** `mm/memcontrol-v1.c`。

### 3. 本批踩到并修掉的一个真陷阱（trap 5）

`memcg_dying_bailout` 的主动回收那条，上游把它紧贴在 `signal_pending()` 判断之后。但 5.15 上那个
循环是 Batch 37 `memcg_memory_reclaim` **生成**的 `memory_reclaim()`（在 `mm/memcontrol.c`，
不是 vmscan.c），而 Batch 37 的 `proactive_reclaim_suspend_abort` 组正好重写那一段并把
`/* This is the final attempt...` 注释作为自己 `new` 块的结尾。**插入操作落在它中间，就把那个
`new` 块劈成两半**：第二遍时它的 `old`（`-EINTR`）匹配不上、`new` 也匹配不上，于是在已打补丁的树上
降级成 `blocked_by_shape`。这是 `step_audit.py` 的第二遍断言抓到的，第一遍全绿。

修法：把检查挪到那条注释**之后**——仍在同一个 `while` 循环里、仍在
`try_to_free_mem_cgroup_pages()` 之前，行为完全一致，而锚点是 Batch 37 从不改写的文本；
附带好处是本组从此只依赖 `memcg_memory_reclaim` 落地，不再依赖 suspend-abort 组。

### 4. 顺带修掉的两个既有缺口（不是本批引入，是挡门禁的）

1. `drivers/of/address.c` 不在 `tests/fetch_sublevel_tree.sh` 的 `FETCH_FILES`、也不在
   `tests/smoke.sh` 的 `SMOKE_FILES` 里，而 `scripts/stable_backport.sh` 的
   `abk_stable_backport_overlay_of_address()` **无条件** `abk_require_file` 它 ⇒ 任何新取的参考树
   跑 `smoke.sh` 必炸 `required file not found`。这是文件 overlay、不是 Python graft，所以没有组声明它，
   `step_audit` 的 fixture 覆盖检查看不见这个缺口。已在两处补齐。
2. `tests/smoke.sh` 还留着 v0.42.0 移除 `madvise_pt_reclaim`/`madvise_batch_tlb_flush` 之后的
   六条陈旧断言（4 个 `grep -q` 符号断言 + `zap_page_range_single_batched` 调用点断言 +
   `madvise_dontneed_single_vma()` 的 `tlb_gather_mmu` awk 断言）——那两个组已从
   `build_groups()` 删掉，`scripts/` 里 `reclaim_pt_is_enabled` 零命中，断言只可能失败。
   已删除并留注释说明原因。

两个缺口都用 `git stash` 在 HEAD 上复现过（同样失败、同样错误），确认非本批引入。

### 5. 验证

五道树级门禁全绿（`build/abk-trees/194`，5.15.194）：

```bash
python3 -m py_compile scripts/*.py tests/*.py     # OK
bash -n tests/smoke.sh tests/fetch_sublevel_tree.sh  # OK
python3 tests/stable_5_15_test.py                 # all checks passed
python3 tests/step_audit.py build/abk-trees/194   # STEP AUDIT OK, second pass idempotent
python3 tests/implementation_audit.py build/abk-trees/194  # IMPLEMENTATION AUDIT OK
bash tests/smoke.sh build/abk-trees/194           # SMOKE OK (exit 0)
```

本批按 `docs/group_recipe.md` §3 补齐了 `tests/implementation_audit.py` 的行为门禁
（Batch 37 有、本批原先漏了）：六组全部进 `REQUIRED_IN_FUNCTION`，`memcg_dying_bailout`
另在 `REQUIRED_CONTENT` 里钉住 `memcg_is_dying()` 的 `CONFIG_MEMCG` 体与 `#else` 存根。
已做反向验证：把 `filemap_mmap_miss_tried` 的锚点改回**错误的那个 decrement**
（`filemap_fault()` 的那处），审计报
`filemap_map_pages missing required text … has forbidden text …` 并退出 1——
也就是说门禁真的能抓住「 guard 落错站点」这类回归，不是摆设。

**已知局限：只跑了 194 一档。** recipe §3 要求「在每个受支持基线上重复 dry-run」，
本批没有做，167/178/216 三档未取树、`mm/vmstat.c` 在本地仅有 194 一份。
`mm/vmstat.c`、`drivers/of/address.c` 已同时加进 `FETCH_FILES` / `AUDIT_FILES` /
`SMOKE_FILES`，新取的树会自动带上；但 `buddyinfo_nolock` 与 `memcg_dying_bailout`
在另三档上的落点尚未实测。

另外单独做了一次真实施加后目视核对生成代码（`memory_reclaim()` 中 `memcg` 在作用域内、检查在循环内
且在回收调用之前、Batch 37 的 `-ERESTARTSYS` 块保持完整连续），并跑了第二遍幂等：63 组全部
`already_present`，`memcg_is_dying()` 恰好出现两次（`CONFIG_MEMCG` 块 + `#else` 存根），无重复施加。

`tests/sublevel_matrix.py`：`GROUP_COUNTS` core 57 → 63；`huge_memory_imap_split_uaf` 加入
`PRE_APPLIED["216"]`（lts 已含 `f87c08060818`，已取该树核对三处 hunk 均在）。另三组在 lts 上
确认**不**是 already_present（`mm/swap_state.c` 仍是 3 处 `lru_add_drain()`；`mm/vmscan.c` 无
`cond_resched_tasks_rcu_qs`；`mm/filemap.c` 里那处 `FAULT_FLAG_TRIED` 是既有的
`filemap_fault()` 门，不是本组落点）。

### 6. 未做设备 A/B，不主张提速

上游数字全部来自服务器负载：组 4 的 20 GiB 大于内存随机访问（预读 I/O 降约 21×）、
组 5 的 `cgdelete` 159 s / 无关读者 182 s。**没有任何 Snapdragon 数据**，故本批每个收益数字
都标注来源，不写成设备侧结论。组 3 更明确：在本机配置下编译后与原先等价。

> **更正**：本节省览初版把「吞吐 +29%／延迟 −23%／
> `workingset_refault_file` −43%」记在组 1 名下。那组数字属于 survey §1 的
> MGLRU 回收循环系列（`f37d3708b676`），**本批没有落地**；组 1 是
> `huge_memory_imap_split_uaf`，它自己的 docstring 写的是「no performance
> benefit」。已删去这组错记的数字。

> **更正（设备核查后）**：本节省览初版写「组 3 在本机配置下编译后与原先
> `cond_resched()` 等价」——**错，真机推翻了它**。在 vermeer 上
> `zcat /proc/config.gz` 给出 `CONFIG_TASKS_RCU_GENERIC=y`、
> `CONFIG_TASKS_RCU=y`、`CONFIG_TASKS_TRACE_RCU=y`，且 `/proc/kallsyms` 里
> `call_rcu_tasks`/`synchronize_rcu_tasks` 是真实全局符号（`#else` 分支会把
> 它们别名成 `call_rcu`/`synchronize_rcu`），所以 5.15 的
> `rcu_tasks_classic_qs()`（清 `current->rcu_tasks_holdout`）**确实编进去了**。
> 组 3 在这台设备上有真实作用：回收任务成为 holdout 时每轮扫描都会上报静止状态。
> 方向是「少报了收益」而不是「多报」，但事实陈述已改正。仍未测速，不主张提速数字。

### 7. 组 4 的落点更正（本地 code review 抓到的真问题）

5.15 的 `mm/filemap.c` 里有**两处** `mmap_miss` 递减，形状相近、都在预读路径上：

| 5.15 站点 | 形状 | mainline 对应物 | `9b0fcac3cfe7` 是否改它 |
|---|---|---|---|
| `filemap_fault()` ~`:3121` | `if (!(vmf->vma->vm_flags & VM_RAND_READ) && ra->ra_pages) { … WRITE_ONCE(ra->mmap_miss, --mmap_miss); }` | `do_async_mmap_readahead()`（今天 `mm/filemap.c:3477`） | **否** |
| `filemap_map_pages()` ~`:3421` | `if (mmap_miss > 0) mmap_miss--;`（函数局部计数，函数尾一次性写回） | 上游改的那块（`mm/filemap.c:3984`） | **是** |

survey 初版写成「递减在 `mm/filemap.c:3119-3125`，`filemap_map_pages()` 的逐 PTE
循环内」——行号属于 `filemap_fault()`、函数名也错，于是第一版 graft 把 guard 加到了
错误的那个 decrement 上（锚点是 `!(VM_RAND_READ) && ra->ra_pages` + `unsigned int
mmap_miss = READ_ONCE(ra->mmap_miss);`，行号对、函数错，`replace_once` 照样 applied）。
已改成 `filemap_map_pages()` 的 per-PTE 递减，并在 `implementation_audit.py` 里用
`must_not_have` 钉住旧文本（见 §5 的反向验证）。

范围限制：mainline 那个块还带 `(map_ret & VM_FAULT_NOPAGE)` 与
`!folio_test_workingset(folio)` 两个条件，5.15 的无条件 per-PTE 递减两者都没有
（`do`-`while` 里每个页都减，包括 PTE 本就存在的那些）。不重构循环就无法移植这两项，
所以只加新的 `FAULT_FLAG_TRIED` 一项，既有的多减行为保持上游所见。该改动只可能
**跳过**一次递减（`mmap_miss > 0` 边界检查保留），不会引入下溢。

### 9. MGLRU 改为默认开启（既定要求「该 PR 的优化全部默认开启」）

`LRU_GEN_ENABLED` 从 `_ALIGN_CONFIGS`（opt-in）挪进 `_MODULE_CONFIGS`（默认层），
`/sys/kernel/mm/lru_gen/enabled` 开机即非零。

> **【Batch 70/71 更正】** 该默认已被推翻:真机 SM8550 vermeer 持续内存 thrash 下本模块 MGLRU 回收循环重写(Batch 37/49)不收敛——两个 kworker 卡在 `lru_gen_shrink_lruvec` 占满内核态、lmkd 饿死、QCOM 看门狗整机冷复位,且 MGLRU 开启时三方大应用(bilibili)启动即 SIGSEGV(dex 预加载 mmap 路径)。故 `LRU_GEN_ENABLED` 移回 `_ALIGN_CONFIGS`(opt-in)、companion `lru_gen.enable=0`,默认回退厂商经典 LRU(同压力下存活);MGLRU 的全部 graft 仍编译在树内、仅运行时默认关,`ABK_515_DEFCONFIG_ALIGN=1` 可开启测试。回收循环收敛修复另开 PR。下文是当时「默认开启」那次决定的原始记录,按历史保留。

**为什么这是正确性要求而不是偏好。** 基线本来就 `CONFIG_LRU_GEN=y`，MGLRU 整套实现都编得进去；
但这个符号决定 `mm/vmscan.c` 里 `lru_gen_caps` 取 `DEFINE_STATIC_KEY_ARRAY_TRUE` 还是
`_FALSE`：

```c
#ifdef CONFIG_LRU_GEN_ENABLED
DEFINE_STATIC_KEY_ARRAY_TRUE (lru_gen_caps, NR_LRU_GEN_CAPS);
#define get_cap(cap)	static_branch_likely (&lru_gen_caps[cap])
#else
DEFINE_STATIC_KEY_ARRAY_FALSE(lru_gen_caps, NR_LRU_GEN_CAPS);
#define get_cap(cap)	static_branch_unlikely(&lru_gen_caps[cap])
#endif
```

不设它 ⇒ 每条 MGLRU 分支初始为假 ⇒ 跑经典 LRU。真机实测（vermeer，本 PR 自己的构建）：
`CONFIG_LRU_GEN=y`、`CONFIG_LRU_GEN_ENABLED` 未设、`/sys/kernel/mm/lru_gen/enabled` = `0x0000`
——**编译进去了，运行时空转**。

**后果：Batch 37 落地的 6 个 MGLRU 组（v6.14 系列）此前一直没生效，现在才第一次真正运行。**
这与 Batch 8 的 RCU graft「编出去了但组仍报 applied」是同一类失败，只是发生在低一层的 config
上——Batch 16 的 emptiness audit 抓的是 Kconfig 层，这次是运行时 static-branch 层。

**仍未落地：v7.2 的 12 条 MGLRU 回收循环重写。** 所以打开后设备跑的是 6.1「最小实现」回移 +
Batch 37 的 v6.14 六组，不是 survey §1 那版。若要 survey 里那组收益（吞吐 +29%／延迟 −23%／
refault −43%，服务器数字），得先把 12 条落地。

**按既定范围，其余 opt-in 层不动**：`TCP_CONG_ADVANCED`/`TCP_CONG_BBR`/`BLK_WBT`/
`BLK_DEV_THROTTLING`/`TASK_DELAY_ACCT`（align 层，6.6-GKI 对齐而非本模块优化）、
per-cgroup PSI（psi 层，删 `cgroup_disable=pressure` 的设备级开销）、`abk_sf_enable`
（vendor FAS/WALT 拥有 DVFS 时频率地板会变天花板锁）、伴生 `zram.writeback.trigger`（闪存磨损）。

**测试**：新增 `tests/stable_5_15_test.py::test_mglru_is_enabled_by_the_default_tier`，
四个断言分别钉住「在默认层」「`_INTRODUCED_KCONFIG` 已登记」「不再只在 opt-in 层」
「6 个 MGLRU 组仍注册」。反向验证：把符号挪回 align 层 → 6 个检查失败（含新测试 3 条），恢复后全绿。
`test_config_tiers()` 里原先拿 `LRU_GEN_ENABLED` 当「align 层标记」的三个断言改用
`TCP_CONG_BBR`（该符号现在是唯一还在 align 层的语义标记）。

> **【更正】** `LRU_GEN_ENABLED` 后来移回 `_ALIGN_CONFIGS`（理由见本节第 9 条的
> 「Batch 70/71 更正」），该用例已改名 `test_mglru_is_opt_in_only`，断言反转为
> 「不在默认层、在 align 层」；上文「新增…四个断言」是当时那次决定的记录。

defconfig 改写实测：`enable_configs` 在 `arch/arm64/configs/gki_defconfig` 里追加
`CONFIG_LRU_GEN_ENABLED=y`（带 `ABK stable_515_backport: config_enablement` 标记），
原有 `CONFIG_LRU_GEN=y` 不动，无行被删。

### 8. 真机核查（无线 adb，vermeer / Xiaomi 14）

内核正是本 PR 的构建：`uname -r` = `5.15.216-202609202-FanZiyun-pr22-4152336`。
先确认 graft 确实进了这颗内核：`/proc/kallsyms` 里有 `abk_sf_tick`、
`abk_eevdf_pick_eevdf`、`abk_zram_read_endio`、`abk_dra_adjust_readahead` 等
其它批次的 `abk_*` 符号 ⇒ module_set 的 after_patch 阶段真的跑了。

**组 6（buddyinfo_nolock）——最直接的验证。** `/proc/pagetypeinfo` 仍取 zone 锁，
它逐阶打印的就是 `buddyinfo` 无锁读的同一个 `zone->free_area[order].nr_free`
（5.15 按 migrate type 分行，需跨 type 求和）。200 组成对采样（设备侧连读、宿主机解析）：

| 指标 | 值 |
|---|---|
| 格式错误的读 | **0 / 200** |
| 均值 buddyinfo 总计 | 73620 页（287.6 MiB） |
| 均值 pagetypeinfo 总计 | 73605 页（287.5 MiB） |
| 两者均值比 | **0.9998** |
| 总计比范围 | 0.98988 – 1.05396（成对读相隔毫秒，系统同时在分配/释放，±5% 属正常漂移） |
| 逐阶最大相对偏差 | 0.53，落在 order 0（单页最易变） |

结论：无锁读回读的数据是对的，且同文件里带锁的那个读法（`pagetypeinfo_showfree`）
没有被误改——它仍返回正确数据。

> 过程中曾造过一个伪指标并弃用：「`nr_free[o+1] <= nr_free[o]` 是结构不变量」
> 判定撕裂读，报出 buddyinfo 200/2000 违反、pagetypeinfo 0/2000。**该不变量本身是错的**——
>  buddy 分配器的高阶空闲块不拆成低阶计数，`nr_free[1]` 完全合法地远大于 `nr_free[0]`；
> 修好 pagetypeinfo 解析后两个读法违反次数完全相同（各 200），证实是伪指标。

**组 2 / 3 / 4（swap 与回收路径）**：有界压力测试（shell 持有 20 MB + 260 MB 匿名内存造
zram 换出，再触摸已换出的页强制换入）后的 vmstat 增量：

```
pswpout                +10074     pgmajfault            +48
pswpin                    +30     pgscan_kswapd      +145992
swap_ra                   122     pgsteal_kswapd     +107012
pgactivate             +24676     pgdeactivate        +25045
workingset_refault_file +1598     oom_kill                 +0
```

`pgscan_kswapd`/`pgsteal_kswapd` 大幅为正说明页面**确实到达 LRU 并被回收**——这正是删掉
`lru_add_drain()` 后最该看的（若页面被搁在 LRU 之外，kswapd 扫不到、MemFree 会单调下滑）。
测试后 MemFree 回到 550 MB、MemAvailable 6.8 GB，无泄漏迹象；`oom_kill +0`。

**组 5（memcg_dying_bailout）**：这台设备的 cgroup v2 **没有委派任何控制器**
（`/sys/fs/cgroup/cgroup.controllers` 为空），memory 走 v1（`/dev/memcg`）。因此四个
bail-out 里只有三个有载体，实测均正常返回、无挂住：

| 写入 | 站点 | 耗时 |
|---|---|---|
| `echo 268435456 > /dev/memcg/abk_t/memory.reclaim` | `memory_reclaim()`（本模块自带） | 26 ms |
| `echo 33554432 > …/memory.limit_in_bytes` | `mem_c_group_resize_max()` | 15 ms |
| `echo 1 > …/memory.force_empty` | `mem_c_group_force_empty()` | 225 ms |
| `rmdir /dev/memcg/abk_t` | `cgroup_rmdir()` 路径 | 28 ms（快速失败，非挂住） |

`memory.high` / `memory.max` 两个 v2 站点在这台设备上不可达。

**组 1（huge_memory_imap_split_uaf）**：lts(216) 基线本身已含 `f87c08060818`，本组在该档
报 `already_present`、不写任何字节 ⇒ **本组无法在真机上与上游区分**。能做的是确认内核没有
因 THP 分裂路径出问题：全程 `dmesg` 无 `BUG:` / `WARNING:` / `soft lockup` / `rcu.*stall`。

**未做**：设备侧 A/B 提速测量（上游数字全是服务器负载）；MGLRU 系列本身未落地，且设备上
`/sys/kernel/mm/lru_gen/enabled` = `0x0000`（编译进去了但运行时关着）。

<a id="batch-37"></a>

## Batch 37(v0.39.0)

> **编号让位（已合并完成）**：本批起草时叫 Batch 34 / v0.36.0，与同时并行开着的两条
> 都自称 Batch 34 的分支撞号（PR #12「`fuse_fill_write_pages()`」与 PR #15「arm64
> load LSE percpu 原子」，都基于 `110749f`，即 Batch 33 落地点）。按本仓先例改号
> 34 → **37**、版本 0.36.0 → **0.39.0**，锚点 `#batch-37`：主线用 34/v0.36.0 落了 arm64
> LSE、35/v0.37.0 落了 page-cache/page-table 那一对、36/v0.38.0 落了 FUSE 预缺页，本批
> 排在它们之后。`GROUP_COUNTS` core 由 46 计为 **52**（主线 46 + 本批六组），四节按倒序
> 相邻排列（`#batch-37` 在 `#batch-36` 之前）。

内存回收路径系列六组，全部落在 `mm/` 的主动回收（`memory.reclaim`）与页面归还热路径上。原始补丁均来自
`torvalds/linux` 归档在 `research/upstream-5.15.y/patches/`，通过 `python research/hunks.py` 转换。
六个 commit 按依赖与调用链顺序排列（`0388536ac291`、`287d5fedb377`、`410abb20acae`、`68cd9050d871`、
`dc37771a43d4`、`9669b87065a6`）。

### 1. 为什么这六个 commit 是一条不可分割的链条

| # | commit | 版本 | 角色 |
|---|---|---|---|
| 1 | `0388536ac291` | v6.6 | 修复主动回收严重过量：单次调用限制在 `SWAP_CLUSTER_MAX`（32 页） |
| 2 | `287d5fedb377` | v6.9 | `Fixes: 0388536ac291`：32 页固定批量启动停止开销过大，改成衰减批量 `(reclaim-reclaimed)/4` |
| 3 | `410abb20acae` | v6.11 | 新增 `MIN_SWAPPINESS 0` / `MAX_SWAPPINESS 200` 宏，第 4 条的语法解析器直接引用它们 |
| 4 | `68cd9050d871` | v6.11 | `memory.reclaim` 新增 `swappiness=` 嵌套键（改写 UAPI，同步改 `Documentation/admin-guide/cgroup-v2.rst`） |
| 5 | `dc37771a43d4` | v7.2 | `Fixes: 287d5fedb377`：suspend 冻结提早中止主动回收，返回 `-ERESTARTSYS` 使系统恢复后透明重试 |
| 6 | `9669b87065a6` | v7.2 | `mm/swap.c` `lru_add` 批次提早释放死页面，免去两次无意义的 `lruvec` 锁竞争 |

- **第 1、2 条必须同批**：第 1 条把批量卡死在 32 页，大请求吞吐暴跌（上游数据：整 cgroup 回收由 68047 页/秒跌至 13742 页/秒）；第 2 条改成衰减批量才拉回到 67352 页/秒。单落一条是退化。
- **第 3、4 条是同一上游系列**（Dan Schatzberg，Meta）：第 4 条的解析器 `match_int()` 后直接用 `MIN_SWAPPINESS` 与 `MAX_SWAPPINESS` 校验，第 3 条是其前置依赖。
- **第 5 条由第 2 条引出**：第 2 条引入衰减批量后，初始单步可能高达数百 MB，MGLRU 的内层循环 `should_abort_scan()` 之前没有检查 `signal_pending`，导致 Android 设备实测触发 PM freezer 超时；本组直接配合本模块已有的 `cached_freeze_reclaim`。
- **第 6 条单文件优化**：`mm/swap.c` 适配 5.15 的 `struct pagevec` 与 `page_ref_freeze()`，不需要任何结构体改动。

### 2. 落地明细（`scripts/batch37_core_reclaim_paths.py`）

新增六个 `PatchGroup`，全部编入 `core` 子脚本：

1. `core:proactive_reclaim_batch_fidelity`：改写 `memory_reclaim()` 内部对 `try_to_free_mem_cgroup_pages()` 的调用参数为 `min(nr_to_reclaim - nr_reclaimed, SWAP_CLUSTER_MAX)`。自身探针阻止在后续组生效后重复应用。
2. `core:proactive_reclaim_decaying_batches`：引入 `unsigned long batch_size = (nr_to_reclaim - nr_reclaimed) / 4;`，并将调用参数改为 `batch_size`。
3. `core:reclaim_swappiness_defines`：在 `include/linux/swap.h`、`mm/vmscan.c` 和 `mm/memcontrol.c` 中落地 `MIN_SWAPPINESS` / `MAX_SWAPPINESS` 宏及使用点。
4. `core:proactive_reclaim_swappiness_arg`：18 步事务性替换，涉及 `include/linux/swap.h`（原型新增 `int *swappiness`）、`mm/vmscan.c`（`scan_control` 增加字段、两个 `sc_swappiness()` 访问器、`get_scan_count()`/`get_swappiness()` 接入、`try_to_free_mem_cgroup_pages()` 赋值）、`mm/memcontrol.c`（包含 `<linux/parser.h>`、六处既有调用传 NULL、parser 与 match 表、`memory_reclaim` 传参）、以及 `Documentation/admin-guide/cgroup-v2.rst`。
5. `core:proactive_reclaim_suspend_abort`：`mm/vmscan.c` 的 `should_abort_scan()` 增加 `unlikely(sc->proactive && signal_pending(current))` 提早退出；`mm/memcontrol.c` 中的退出码由 `-EINTR` 替换为 `-ERESTARTSYS`。
6. `core:lru_add_drain_dead_folios`：`mm/swap.c` 在 `__pagevec_lru_add()` 循环中调用 `page_ref_freeze(page, 1)` 截断死页面并清 `PG_active` 与 `PG_unevictable`，直接移入 `pages_to_free` 走 `free_unref_page_list()`；`release_pages()` 增加空槽容忍。

### 3. 陷阱与处置（Trap 5 与 ACK Vendor Hook 适配）

- **Trap 5（前置生成文本改写）**：`memory_reclaim()` 并非 5.15 原生函数，而是本模块 `memcg_memory_reclaim` 组生成的文本；Batch 37 的前三个组又接连三次改写该函数里的调用行。为防第二遍执行时因找不到未修改前的原块而重新追加整个函数，`memcg_memory_reclaim` 增加了基于 `MEMORY_RECLAIM_MARKER` 的幂等探针，前序被取代组也增加了对应探针。
- **ACK Vendor Hook 形态适配**：在 `get_swappiness()` 处，167/178 基线直接返回 `mem_cgroup_swappiness(memcg)`，而 194 与 216（lts）基线带有 `trace_android_vh_tune_swappiness(&swappiness);`。`_get_swappiness_step(ctx)` 通过块探针自适应选择两套锚点之一，确保全四档基线均能精准匹配并保持幂等。

### 4. 验证结论

- `tests/sublevel_matrix.py`：`GROUP_COUNTS` 的 `stable_backport_core` 由 46 递增为 52，四档基线 `PRE_APPLIED` 保持全空（六组在四档均需实际落地且全部成功）。
- 五道/七道门禁全绿：`py_compile`、`bash -n`、`stable_5_15_test.py`（167 项断言全部通过）、`step_audit.py`（四档 167/178/194/216 步数全平且二遍幂等）、`implementation_audit.py`（四档全部通过）、`smoke.sh`（四档二遍幂等 + 回滚逐字节恢复原状）、`config_gate_audit.py`（使用 216 真实 CI 配置验证无暗门与无用代码）。

---

<a id="batch-36"></a>

## Batch 36(v0.38.0)

主题「文件系统 —— FUSE 与 erofs」。候选三条，**只落一条**：FUSE 的预缺页搬移
（`faa794dd2e17`）。erofs 那对（`fb176750266a` + `6422cde1b0d5`）与 lib/iov_iter 的
`770c8d55c428` 都按「前提不存在」排除，FUSE passthrough 按决定不做 —— 四条的去留与证据见 §1/§3，
完整记录在 `plan.md` 的「排除记录」。原始 patch 存 `research/upstream-5.15.y/patches/`。

### 1. erofs file-backed mount 为什么不能落

上游这两条是**一个特性的头和尾**，中间还夹着两条本批未点名的 commit：

| 顺序 | commit | 内容 |
|---|---|---|
| 1 | `fb176750266a`（v6.12） | 挂载管道：Kconfig `EROFS_FS_BACKED_BY_FILE`、`sbi->fdev`、`erofs_fc_get_tree()` 的 `-ENOTBLK` 回退 |
| 2-3 | `ce63cb62d794` / `283213718f5d`（v6.12） | **新建 `fs/erofs/fileio.c`**：非压缩与压缩 inode 的 file-backed 数据通路 |
| 4 | `6422cde1b0d5`（v6.13） | 默认行为切换，改写的正是第 2-3 条新建的那个文件 |

`fb176750266a` 自己在 `inode.c` 里写得很清楚：`/* XXX: data I/Os will be implemented in the
following patches */`，并把 fileio 模式的 inode 直接判 `-EOPNOTSUPP`。**只落点名的两条，得到的
是一个能挂上、而每个 inode 的数据都返回 `-EOPNOTSUPP` 的挂载** —— 上游自己的中间态。那是桩，
不是嫁接；本模块的 `implementation_audit` 正是为「编译得过、行为等于源内核」这种形状准备的。

要在这棵树上真跑起来，得先回移 5.15 → 6.12 的整段 erofs 演进。实测前提（167/178/194/216
**四条基线**的 `fs/erofs/` grep；四条 `internal.h` 同为 15955 字节且逐字节相同）：

| 符号 / 文件 | 上游用到它的地方 | android13-5.15 |
|---|---|---|
| `erofs_is_fscache_mode()` | `data.c` 选 metabuf mapping | **0 处** |
| `erofs_bread()` / `struct erofs_buf` | 整套元数据读取（上游约 5.19 起的 metabuf 层） | **0 处** |
| `devs->flatdev` / `sbi->s_fscache` / `packed_inode` | device / ondemand / inline 打包 inode | **0 处** |
| `erofs_pos()` / `erofs_fill_from_devinfo()` | `erofs_map_dev()` 的 6.x 形态 | **0 处** |
| `fs/erofs/fileio.c` | 数据通路本体 | **不存在** |
| `super_set_sysfs_name_generic()` | `erofs_set_sysfs_name()` | **0 处** |

ACK 的 5.15 erofs 是 **iomap 时代**的树，三处结构性差异各自都是一堵墙：

- 元数据：`erofs_get_meta_page()` 直接读 `sb->s_bdev->bd_inode->i_mapping`，**没有**可指向
  某个文件 mapping 的间接层（上游那个 `buf->mapping` 字段就是为此加的）；
- 数据：`erofs_iomap_begin()` 把 `iomap->bdev = mdev.m_bdev` 交给 iomap，**无 bdev 的映射无处
  提交** —— 这正是上游必须让 erofs 走自己的 `fileio.c` 而不是 iomap 的原因；
- 设备：`struct erofs_device_info` 里是 `struct block_device *bdev`，上游要的是
  `struct file *bdev_file`。

顺带说明**为什么也不单独落** `fs/super.c` 的 `get_tree_bdev_flags()`（上游 `4021e685139d`，
`erofs_fc_get_tree()` 的回退要用它）：它的唯一消费者就是 erofs，而 5.15 的 `get_tree_bdev()`
走 `blkdev_get_by_path()` → `lookup_bdev()`，对非块设备**本来就以 `-ENOTBLK` 返回**（实测
`block/bdev.c`：`error = -ENOTBLK; if (!S_ISBLK(inode->i_mode)) goto out_path_put;`
—— 顺带一条容易踩空的事实：**这仓的块设备代码在 `block/bdev.c`，不是上游的
`fs/block_dev.c`**，后者在本树里不存在、按上游路径去找会 404） ——
回退逻辑在 5.15 上不需要这个 helper。上游引入它只是为了让 `GET_TREE_BDEV_QUIET_LOOKUP` 能压掉
那句误导性的 `Can't lookup blockdev` 打印（上游 **v6.6** 把 `get_tree_bdev()` 改成了
`lookup_bdev()` + `sget_dev()` 的形态 —— v6.5 还是 `blkdev_get_by_path()`，错误路径才变得需要区分）。在没有消费者的树里加一个
死 helper，只会多一份要跟着上游走的 VFS 面。

### 2. 落地明细

新组 `core:fuse_prefault_out_of_write_path`（`scripts/batch35_core_fuse_erofs.py`，
2 步全 required，注册在 core 末尾、`__main__` 守卫之前）。源是 mainline `faa794dd2e17`
（「fuse: Move prefaulting out of hot write path」，Dave Hansen，Miklos Szeredi 收，v6.16）。

`fuse_fill_write_pages()` 在重试循环**头部**做 `fault_in_iov_iter_readable()`，于是经 daemon 的
每次 `write(2)` 要碰两次用户态：显式预缺页一次，`copy_page_from_iter_atomic()` 里再一次。
`generic_perform_write()` 不这么做 —— 它只在拷贝**没进展**（返回 0）时才补一次预缺页，而那正是
保证前进所必需的那一次。本组把这个判断搬进 `!tmp` 分支：

| 位置 | 改动 |
|---|---|
| ` again:` 标签 | 删掉 `err = -EFAULT;` + `if (fault_in_iov_iter_readable(...)) break;`，标签之后直接就是原有的 `err = -ENOMEM;` + 取页 |
| `if (!tmp) { … goto again; }` | `unlock_page()`/`put_page()` 之后、`goto again` 之前插入预缺页，失败则 `err = -EFAULT; break;` |

**是按 5.15 的 page 形态重写，不是照抄。** 上游那条 hunk 写的是 6.x 的 folio 形态
（`__filemap_get_folio()` / `copy_folio_from_iter_atomic()` / `folio_unlock()` /
`folio_put()`，并且 `err` 由取 folio 的错误推出），5.15 还是 page 形态，连被删的那两行都不在
同一个文本位置。因此本组是**上游形态改写、不加 ABK 标记**：将来若有基线自带这条 commit，
必须逐字节不动地报 `already_present`，而标记会正好落进幂等短路要比对的那段文本里，把
`already_present` 变成 `blocked_by_missing_anchor`。`implementation_audit.py` 为此按文件钉了
**标记的缺席**（与 `customize_alloc_gfp_vh` 同规格）。

`err` 语义逐条对齐：旧代码是靠「重试跳回循环头、循环头先设 `err = -EFAULT` 再 fault」来兜底的，
新代码在分支里设同一个值，于是 `return count > 0 ? count : err` 在「没写进任何字节」时仍返回
`-EFAULT`、在「写进去一部分」时仍返回计数。行为差异只落在**真出错**那一支：现在会先分配再释放
一个 page 才发现指针坏了 —— 这正是上游拿来做交换的那一项。

### 3. 另外两条的评估

- **`770c8d55c428`（lib/iov_iter：「fix to increase non slab folio refcount」）：不适用。**
  这是 `Fixes: b9c0e49abfca`（"mm: decline to manipulate the refcount on a slab page"）的回移，
  修的是 `__iov_iter_get_pages_alloc()` 里 `page_folio(page)` 该取 `page + k` 的 bug。
  5.15 的 `lib/iov_iter.c` 里 `page_folio()` 与 `folio_test_slab()` **一个都没有** —— 缺陷不存在。
- **FUSE passthrough（mainline v6.9）：按决定不做。** android13-5.15 已自带另一套实现，
  ioctl 编号 `_IOW(229,126)`（上游是 `_IOW(229,1)` / `_IOW(229,2)`）。两者不冲突，但
  MediaProvider 的 `FuseDaemon` 没有迁到上游 API，装了也没有调用者 ⇒ 等于往树里加第二份不可达
  实现。本批与 FUSE 同域、最容易顺手带上，所以写进 `plan.md` 的排除记录，并且单测里加了一条
  「没有任何组注册 passthrough / fs/erofs / lib/iov_iter」的守卫。

### 4. 验证

- **四条基线逐锚点核对**（167/178/194/lts-.216）：两个 `old` 各**唯一**（各 1 处）、两个 `new`
  各 0 处、`fs/fuse/file.c` 里 ABK 标记 0 处。四条基线的文件只差三处、且都在别处
  （`fuse_dax_break_layouts()` 的第三参数 `0` vs `-1`、`fuse_direct_io` 的
  `.len = len` vs `.len = min_t(size_t, len, UINT_MAX & PAGE_MASK)`、194+ 多一句
  `if (!err && outarg.size > len) err = -EIO;`），锚点区域逐字节相同（167/178 各 84609 字节，
  194/216 各 84695 字节）。用的是手写校验脚本而非 `research/hunks.py`：`.patch` 的上下文是
  6.x 的 folio 形态，转换器在这里用不上（同 Batch 33）。
- **四档全绿**（167/178/194/216）：`py_compile`、`bash -n`（含 mksh 口径的 tools/ksu 脚本）、
  `stable_5_15_test.py`（新增 `test_batch35_fuse_prefault_out_of_write_path`：27 项检查，含
  trap-2 互斥、「两半不许对调」、上游形态无标记、第二遍逐字节幂等、未知形状降级且不写树，
  以及那条排除守卫 —— 它同时把 `plan.md` 里的排除记录本身钉住，将来谁要移植 erofs 就得先删它
  并证明前提）、`step_audit`（core **245 / 246 / 237 / 237** 步，四档第二遍全部幂等）、
  `implementation_audit`（四档本组均 `applied`，并打出 upstream-shape 的
  `no module marker` 说明）、`smoke.sh`（两遍 + 回滚；core pass1 167/178 为
  `{'applied': 46}`、194 为 `{'already_present': 3, 'applied': 43}`、216 为
  `{'already_present': 7, 'applied': 39}`，四档 pass2 均 `{'already_present': 46}`）。
  **这些数字是两次 merge `main` 之后重测的**：本分支开着的时候主线并行落地了两批 —— arm64
  LSE 组取走了「Batch 34」与 v0.36.0（core 40 → 41），page-cache/page-table 组取走了 35 与
  v0.37.0（core 41 → 45，四组），于是本批两次改名、终为 **Batch 36 / v0.38.0**，core 计为
  **46**。`step_audit` 的步数与 smoke 的 pass1 字典都随之变动，差值全部来自那两批，
  本组自己那两处编辑没有变。
  本批的「两半」是标准审计看不出的那种失败（少一半都能编译、行为都错），所以专门做了
  **变异验证**：把「循环头预缺页加回来」与「重试预缺页删掉」两种错法分别打进已嫁接的树，
  `REQUIRED_IN_FUNCTION` 的函数切片断言两次都报错；`smoke.sh` 的那条否定探针在原始文件上
  触发、在嫁接后安静。
- 三处 fixture 同步加 `fs/fuse/file.c`（`FETCH_FILES` / `AUDIT_FILES` / `SMOKE_FILES`）——
  `step_audit.py` 的 `check_fixture_coverage()` 会拒收只加一半的树。
- **`config_gate_audit.py`：没有构建产物，跑不出结论，如实记下。** 本机工作树里没有 `.config`，
  该审计按设计拒绝在缺 `.config` 时打出绿色（AGENTS.md：它「要构建产物，所以是发布时跑，
  不是按组跑」）。把 `gki_defconfig` 当 `.config` 顶上去跑只能得到其它组的假红（它不是构建产物），
  这个动作没有意义。本批与它的关系可以**机械地**确认：本组新增的 10 行里
  `#if` / `IS_ENABLED(` **0 行**，因此 class-A / class-B 的归因扫描根本看不见它 ——
  实测用那棵临时嫁接树的输出里，归到 `fs/fuse/` 或 `fs/erofs/` 的行数为 **0**。
  连带地，`DARK_GATES` 不需要新增条目：本批**没有**新增任何 `CONFIG_EROFS_FS_*`
  （erofs 整条排除），而 GKI 的 `gki_defconfig` 里本来只有 `CONFIG_EROFS_FS=y` 这一条与 erofs 有关。
- `GROUP_COUNTS` core 40 → **46**（三次并行落地各 +1，加上本组自己的 +1）；README 普查
  同步到 core 46、合计 70，并把三次并行落地的组与本组一起补进那串枚举（主线的 README 当时
  连它自己的 Batch 34 都没列，只算了 44）；`module.conf` 0.35.0 → **0.38.0**（单测里钉的
  那对版本号同步改），两个描述字段各补一句。
  顺带修掉两处陈旧数字：三份文档里的「~44 files」（`FETCH_FILES` 实际已是 77 条，本批 +1 后
  78 条）统一改成 **~78**；`docs/porting_policy.md` 的基线表按 v0.37.0 重新实测
  （core 41/41/38+3/34+7、perf 23/22+1/20+3/15+8）—— 那张表标着 v0.34.0，Batch 33 落了组
  却没更新，已经落后两批。

### 5. 审查（两轴：Standards / Spec）与修订

两轴各一个 sub-agent：Standards（本仓 `AGENTS.md` / `docs/group_recipe.md` /
`docs/porting_policy.md` + Code Smell 基线）与 Spec（动手前的约定，含「erofs 那对到底能不能落」
这一条）。Spec 轴跑了**两轮**（第一轮 sub-agent 被推理网关 502 掐断，换一轮重跑），第二轮在
第一轮的基础上继续追。两轮查出并修掉的：

| 轴 | 发现 | 处理 |
|---|---|---|
| Spec | **`generic_perform_write()` 的论据在本树上不成立**：按上游 commit message 写成「只在无进展分支 fault」，但 5.15 的 `mm/filemap.c` 里它**仍在循环头** fault（`Bring in the user page that we will copy from _first_`）。那句话对 v6.15+ 的上游为真 | docstring 改写成可核对的形态：分别陈述「上游为什么这么做」与「5.15 上为什么仍然安全」（新 fault 落在 `unlock_page()`/`put_page()` 之后，且 `copy_page_from_iter_atomic()` 不 fault），并显式声明这是**上游的**理由、本模块没有独立测量。plan.md 的「与 `generic_perform_write()` 同形」同样加了限定。见 §6 |
| Spec | 「5.15 的 `get_tree_bdev()` 对非块设备以 `-ENOTBLK` 返回」这条论据，初稿只写到函数名、没写可核对的出处（而按上游路径去 `fs/block_dev.c` 找会 404 —— 这仓的块设备代码在 `block/bdev.c`） | 实测 `block/bdev.c` 的 `lookup_bdev()`（`error = -ENOTBLK; if (!S_ISBLK(inode->i_mode)) goto out_path_put;`）并把路径这条容易踩空的差异写进模块 docstring / plan.md / 本节 §1 |
| Standards | 模块 docstring 的 grep 证据表把符号拼成 `super_sysfs_name_generic`（真名是 `super_set_sysfs_name_generic`），`plan.md` / CHANGELOG 用的是对的 —— 一张「grep 结果」的表列了一个从未被搜索过的串 | 改成真名并把表格重排（每行一个符号），三处拼写现在一致 |
| Standards | 同一段说前提是「194 与 lts 两棵树的 grep」，而 `plan.md` / CHANGELOG 都写成「四条基线」—— 两边必有一处夸大 | 补测 167/178 的 `fs/erofs/`，把「四条基线」**做成事实**：四条 `internal.h` 同为 15955 字节，列出的 10 个符号在四条上各 0 处，`fileio.c` 不在任何一条的 `Makefile` 里 |
| Standards | 「文件跨基线只差两处」与 CHANGELOG 的「三处」不一致 | 统一成三处（`fuse_dax_break_layouts()` 第三参数、`->len` 截断、`outarg.size` 检查） |
| Standards | `tests/implementation_audit.py` 里留了一句起草期的死表达式 `"copy_page_from_iter_atomic" if False else "..."`，同时那条 `fault_in_iov_iter_readable(ii, bytes)` 钉的串在两种形态下都成立、没有判别力 | 死表达式删掉；只留两条真正能判别 5.15 page 形态的钉子，顺序与两半由 `REQUIRED_IN_FUNCTION` 负责 |
| Standards | `docs/porting_policy.md` 的基线表标着 v0.34.0、core 39/39/36/32，落后两批（Batch 33 落了组没更新） | 按 v0.37.0 重新实测更新（见 §4） |

表里的行是两轴各自的产出；**第二轮 Spec 审查另外揪出四处「记录不准」**，都不改结论、但都会让记录
本身不可信，已逐条改掉：

| 轴 | 发现 | 处理 |
|---|---|---|
| Spec | **「原生 `read_folio` 取代了 iomap」是错的**：上游 erofs 到 v6.12、乃至 v6.16 的 bdev 通路**仍然是 iomap**（`erofs_read_folio()` → `iomap_read_folio(..., &erofs_iomap_ops)`，v6.12 里 `iomap` 出现 37 次、v6.16 里 41 次）。file-backed mount 是**并列**加一套 `erofs_fileio_aops`，不是替换 iomap —— 这反而让「前置链」变短了 | 模块 docstring / `plan.md` / 本节 §1 全部改写：前置是 **metabuf 层 + `fileio.c`**，并显式写明「不是取代 iomap」以及上游仍在 iomap 的版本证据 |
| Spec | **fscache/ondemand 被当成前置，其实不是**：上游把 fileio 与 fscache 当**互斥模式**（`erofs_is_fileio_mode()` 为真时 `erofs_is_fscache_mode()` 返回假），回移它是另一个独立选择 | 从三处前置链里去掉，`plan.md` 的 `[~]` 追问项里补一句「不在链上」 |
| Spec | 两处版本归属错：`struct erofs_buf`「6.4 的 metabuf 层」（实测 v5.19/v6.0–v6.3 各 7 处，早已存在）；`get_tree_bdev()` 改成 `lookup_bdev()`+`sget_dev()`「6.11」（实测 **v6.6**：v6.5 仍是 `blkdev_get_by_path()`、v6.6 起才是新形态并带上那句 `Can't lookup blockdev`） | 分别改成「约 5.19 起」与「**v6.6**（v6.5 还是 `blkdev_get_by_path()`）」 |
| Spec | 「只有 167 的 `inode.c` 有差异」对 lts 不成立（216 另有 `decompressor.c`/`dir.c`/`zdata.c`/`zdata.h` 差异）—— 初版只比了下载到的 6 个文件就写成了全目录结论 | 收窄成实测到的那一条：四条 `internal.h` 同为 15955 字节**且逐字节相同**（结论不受影响：11 个符号在四条上仍各 0 处） |

Spec 轴没有推翻本批的结论 —— erofs 那对确实不能落（`fileio.c` 与 metabuf 层是硬前置），
`get_tree_bdev()` 确实以 `-ENOTBLK` 返回（它在真实基线里追到了 `block/bdev.c` 的 `lookup_bdev()`），
`770c8d55c428` 确实无处可改，边界（无 f2fs/ufs、无 passthrough）也确实没被越过。
改完按 §4 的数字复跑了四条基线的 `step_audit` / `implementation_audit` / `smoke.sh`，全绿。

### 6. 已知边界

- **不主张设备侧提速。** 上游这条 commit 的收益是「每次 `write(2)` 少一次用户态访问」，
  属系统性开销；本模块没有做真机 A/B，也不拿它当提速项报。
- 只动 `fuse_fill_write_pages()` 的预缺页位置，**不改** FUSE 的写路径结构：`fuse_perform_write()`
  的循环、`fuse_send_write_pages()` 的 daemon 往返、`ia->write.page_locked` 的单页锁定分支
  全部原样。
- 5.15 上这条路径的读者是 FUSE 的普通写（含 MediaProvider 的 FuseDaemon 场景）；passthrough
  路径不经过这里，而本批也没动 passthrough。
- **上游那条 commit 的理由在这棵树上不成立，已按事实写明。** 它的 commit message 说这是
  「Make fuse_fill_write_pages() consistent with generic_perform_write()」。这句话对上游成立：
  v6.15/v6.16 的 `generic_perform_write()` 只在**无进展**分支 fault，注释写着
  `'folio' is now unlocked and faults on it can be handled. Ensure forward progress by trying
  to fault it in now.`。但 **5.15 的 `generic_perform_write()` 仍把 fault 放在循环头**
  （`mm/filemap.c`，注释 `Bring in the user page that we will copy from _first_`），所以
  「同形」在 167/178/194/216 上**都不成立**。真正保证安全的是新 fault 的**落点**：
  它在 `unlock_page()`/`put_page()` **之后**，没有在持页锁的情况下取缺页，而
  `copy_page_from_iter_atomic()` 本身不会 fault —— 这也正是上游注释点名的那个条件。
  因此本组是**快路径的启发式**，不是正确性要求；本模块不主张自己独立测过这一点，
  只主张与上游 v6.16 的形态、以及 5.15 自己的锁序一致。（这条是 Spec 轴审查的产物：
  初稿把「上游 `generic_perform_write()` 不在循环头预缺页」写成了对**本树**的描述。）

<a id="batch-36-memcg"></a>

## Batch 36(v0.38.0)

主题「memcg 统计结构的 per-cpu 瘦身」。来源 torvalds/linux v6.10 两条一组：
`70a64b7919cb`（memcg: dynamically allocate lruvec_stats）+ `ff48c71c26aa`（memcg: reduce
memory for the lruvec and memcg stats），Shakeel Butt，patch 存
`research/upstream-5.15.y/patches/`。落地 **1 组**（core）：`memcg_stats_percpu_slim`
（mm/memcontrol.c + include/linux/memcontrol.h，19 步全 required，单事务）。两条必须一起落：
动态分配那条单独上是**纯开销**（每 node 多一次 kzalloc、零节省），节省只在数组砍短后出现。

### 1. KMI 实测推翻原判，落地形态因此改写（本批的主线故事）

任务下达时的调研判「只动 mm/memcontrol.c 内部、`struct lruvec_stats` 不是 KABI 可见」——
**实测为错**：

- `struct mem_cgroup` 被一批导出符号直接纳入 KMI（`mem_cgroup_from_task()`、
  `get_mem_cgroup_from_mm()`、`mem_cgroup_from_id()`、`lock_page_memcg()` 等），而 5.15 把
  `struct memcg_vmstats vmstats` **内嵌**在它里面；`struct mem_cgroup_per_node` 经
  `mem_cgroup::nodeinfo[]` 指针进入 KMI 类型图，同样**内嵌** `struct lruvec_stats`。
- 拉取 android13-5.15 的 `android/abi_gki_aarch64.xml`（libabigail 格式，14.6 MB）逐一核对，
  四个结构全部带完整布局在案（`class-decl` + `size-in-bits`）：`lruvec_stats` /
  `lruvec_stats_percpu` 各 5120 bit（640 B）、`memcg_vmstats` 17024 bit（2128 B）、
  `memcg_vmstats_percpu` 17216 bit（2152 B）、`mem_cgroup` 32256 bit、
  `mem_cgroup_per_node` 16448 bit。
- 两个结构都**没有 `ANDROID_KABI_RESERVE` 槽**；而且本批的动作是「缩小/移除已存在的内嵌
  数组成员」，reserve 本来就只保护新增 ⇒ **没有任何掩护手段**。

结论：**不接受 KMI break**。忠实移植两条因此不可落地——它们省内存的全部手段就是改这些
内嵌布局（`ff48c71c26aa` 砍 `state[]`/`state_pending[]` 的宽度直接挪动 `mem_cgroup` 后续
所有成员；`70a64b7919cb` 把内嵌 `lruvec_stats` 变成指针直接挪动 `mem_cgroup_per_node`）。
改走 **KMI 中性的私有改写**（偏离上游形态的理由写进组 banner 注释与
`scripts/abk_stable_core.py` 的注册块）：

- **头文件的结构体定义逐字节不动**——ABI XML 看不出任何差别；唯一的 header 改动是把
  `lruvec_page_state_local()` 从 inline 挪成 memcontrol.c 里的真函数（static inline 不进
  ABI、无结构体成员移动、不加导出；它的 inline 体直接按原始下标索引 percpu 对象，对象压缩后
  会读错槽，所以必须挪）。树内调用者只有 memcontrol.c 自己和 `workingset.c`（实证：整棵
  mm/ 树 grep，出线后两者都是 built-in，无需导出）。
- 真正压缩的是**两个 percpu 堆上对象**：它们躺在 `__percpu` 指针字段后面，指针字段的声明
  类型不变，实体换成 memcontrol.c 私有的 `struct abk_vmstats_percpu` /
  `struct abk_lruvec_stats_percpu`（字段布局镜像原结构、只缩数组宽度），用
  `__alloc_percpu_gfp(自定义尺寸)` 在 `mem_cgroup_alloc()` /
  `alloc_mem_cgroup_per_node_info()` 分配，`free_percpu()` 路径不变。
- 聚合侧保持全宽、按**原始 enum 下标**（布局 KMI 冻结），于是 rstat flush
  （`mem_cgroup_css_rstat_flush()`）把每个紧凑 percpu 槽位**映射回 item** 再写聚合数组
  （state 用 node/memcg 两段表拼接定槽，events 直接查 `memcg_vm_event_items[]`）。这是本组
  与上游形态最大的分叉点：上游连聚合数组一起缩、两侧同下标，flush 不需要映射。
- `memcg_stats_index()` / `memcg_events_index()` 对无 memcg 记账的 item 返回 -1、percpu 写
  丢弃——与 6.10 自己的索引表语义一致（上游同样丢弃表外 item）。`init_memcg_stats()` /
  `init_memcg_events()` 挂在 root `css_alloc` 分支（上游同位），BUILD_BUG_ON 兜
  `S8_MAX`。

### 2. 两张 item 表为 5.15 重新推导（不是抄 6.10），并逐项钉死

漏一项 = 该项统计**静默归零**，编译和四道树级审计都看不见（trap 7 的变体：索引查表是运行期
行为）⇒ 表本身被 `implementation_audit.py` 逐项钉死，访问点被 REQUIRED_IN_FUNCTION 逐函数
钉死（任何一处漏改都是编译全绿 + 读写错槽）：

- **state 表 = 26 个 node item + 3 个 MEMCG item**。与 v2 `memory_stats[]`、v1
  `memcg1_stats[]` 两张读出表交叉验证一致，且恰好等于 6.10 自己的
  `memcg_node_stat_items[]` 去掉 5.15 没有的 `NR_SECONDARY_PAGETABLE`（5.15 的
  `memcg_stat_item` 只有 MEMCG_SWAP/SOCK/PERCPU_B，没有 VMALLOC/KMEM/ZSWAP_*）。
  `NR_SWAPCACHE` 与 enum 同门（CONFIG_SWAP）。
- **events 表 = 15 项**（PGPGIN/PGPGOUT/PGFAULT/PGMAJFAULT/PGREFILL/PGSCAN_KSWAPD/
  PGSCAN_DIRECT/PGSTEAL_KSWAPD/PGSTEAL_DIRECT/PGACTIVATE/PGDEACTIVATE/PGLAZYFREE/
  PGLAZYFREED + THP 门内 THP_FAULT_ALLOC/THP_COLLAPSE_ALLOC）。枚举方法：gitiles 打包下载
  ACK 基线整棵 mm/（114 个文件），`count_memcg_events*`/`count_memcg_page_event`/
  `count_memcg_event_mm` 写者闭合于八个文件（filemap/huge_memory/khugepaged/memcontrol/
  memory/shmem/swap/vmscan），并覆盖全部读者（`memory_stat_format()`、v1
  `memcg1_events[]`、`memcg_events_local()`）。5.15 没有 PSWPIN/PSWPOUT 的 memcg 记账，
  也没有 ZSWP*/PGSCAN|PGSTEAL_KHUGEPAGED（6.10 表里有，抄不得）。
- 表内 `#ifdef` 与 enum 定义门严格同门 ⇒ **不新增任何 CONFIG 门**，config_gate 无新增归属。

### 3. 收益（arm64 GKI，SCS=y，单 node 8 核，每 memcg 常驻）

`NR_VM_NODE_STAT_ITEMS` 实测 40、`MEMCG_NR_STAT` 43、`NR_VM_EVENT_ITEMS` 90：

| 结构 | 前 | 后 | 省 |
|---|---|---|---|
| `memcg_vmstats_percpu` | 2152 B | 736 B | 1416 B / cpu |
| `lruvec_stats_percpu` | 640 B | 424 B | 216 B / cpu |

合计 ≈ **13.2 KB/memcg**（8 核）；几百个 memcg 即 MB 级常驻。事件数组是大头：5.15 还是
90 项全宽（上游在 6.10 之前已缩到 NR_MEMCG_EVENTS=27，`ff48c71c26aa` 不含这一步），所以
**忠实移植两条在这棵树上反而只有 ~4 KB/memcg**——KMI 约束逼出的私有改写收益更大。代价是
每次 percpu 访问多一次 int8_t 查表（写路径 O(1)，表在 `__read_mostly`）。上游提交原文的
21 项/x86_64 数字不适用于本树：5.15 没有 `state_local` 一层，6.10 的 x86_64 配置枚举也更宽。

### 4. 验证（六道门禁四档全绿；ABK CI 真编译与构建闸门未跑）

参考树按新增 `FETCH_FILES`（+`include/linux/memcontrol.h`，同 Batch 31 的 fixture 三处
先例）**全量重拉**（AGENTS 规则：树缺文件就重拉，不绕过）。

- `python3 -m py_compile scripts/*.py tests/*.py` ✓、`bash -n` 全套 ✓、
  `python3 tests/stable_5_15_test.py` ✓（matrix 与注册表一致，core 45 → 46）。
- 四档干跑（167/178/194/216）：`memcg_stats_percpu_slim` **applied 全四档**；194/216 的
  already_present 计数与 Batch 35 基线状态一致。
- `step_audit` ×4 OK（每步 applied、注释/括号/#if 平衡、两遍幂等）；`implementation_audit`
  ×4 OK；`smoke.sh` ×4 OK（端到端两遍 + 回滚逐字节）。
- **提交前复审抓到并修复一处漏网站点**：`uncharge_batch()` 对
  `vmstats_percpu->nr_page_events` 的直接访问在首轮站点枚举中被截断输出漏掉——
  编译照常通过、字段名相同，但紧凑结构里偏移已变，等于每次 uncharge 都在读写错位
  内存。已补第 19 步，并把「整文件禁裸访问」（`vmstats_percpu->`/`lruvec_stats_percpu->`
  的字段访问串）加进 REQUIRED_ABSENT，让这类半移植从今往后必被门禁拦下。
- **未跑（合并前必须补）**：ABK CI 真编译——本组新增 C 符号多（两个私有结构、4 个 helper、
  2 张表、1 个出线函数），trap 6/7 类风险只有真编译能兜底；`config_gate_audit` 需当期 tier
  构建产出的 .config（本组不新增 CONFIG 门，无新增归属可报，陈旧 .config 反而会误报）。

### 5. 并行工作隔离（存档）

本批落地时，工作树里同存着另一份**未提交**的 Batch 37（MGLRU v4 系列，6 组）在制品；其
`mglru_clean_workingset` / `mglru_rework_aging_feedback` 两组当时在 194/216 上
`blocked_by_shape`（锚点未过），会连带共享工作树的 step_audit 报红。本批提交经临时 index
**只包含 Batch 36 的文件集**（不含任何 mglru 改动），上述门禁全部在「HEAD + 仅本批」的隔离
worktree 里验证；Batch 37 在制品原样留在工作树，由其后续批次自行收尾。

<a id="batch-35"></a>

## Batch 35(v0.37.0；MADV_DONTNEED 页表对已于 v0.42.0 移除）

> **v0.42.0 移除 `madvise_pt_reclaim` + `madvise_batch_tlb_flush`（本节其余为历史原文，保留备查）**
>
> **真机现象**：vermeer（Redmi K70，SM8550）运行中 panic 黑屏重启。rawdump/`md_kmsg`
> 抓到 `Kernel panic - not syncing: Oops: Fatal exception`，崩溃线程 CPU5 PID 631
> `[GT]ColdPool#8`（GameTurbo 内存轮询）读 `/proc/pid/smaps`：
> `sys_read → smaps_pte_range → _raw_spin_lock`，取页表页锁时踩野指针
> （`pmd_page(*pmd)` 落在未映射 vmemmap，`FSC=0x06` level-2 translation fault，
> pgtable dump `pmd=0`）。同一刻 CPU6 在 `zap_pte_range` 拆页表 —— smaps 遍历 vs
> 页表拆除的竞态。
>
> **根因**：`madvise_pt_reclaim`（`6375e95f381e`）让 `MADV_DONTNEED` 在**只持
> `mmap_read_lock`** 时经 `try_to_free_pte()` 把空 PTE 页还给 buddy。上游敢这么做，
> 是因为同期带了 6.5 的 “free retracted page table by RCU” 全套（`pmdp_get_lockless()`
> + RCU `pte_offset_map*`），让**所有**页表遍历者（含 `smaps_pte_range`）能重校验并安全
> 失败退出。5.15 没有这套地基；本端口只搬了 `try_to_free_pte()` **函数内部**的 pmd-锁
> 重校验，**保护不了别的遍历者**。移植时留的读者屏障 `smp_call_function(wait_for_smp_sync…)`
> 又被圈在 `#if ALLOC_SPLIT_PTLOCKS` 里，而本机 config（无 `DEBUG_SPINLOCK`/`LOCKDEP`/
> `PREEMPT_RT`，spinlock 是裸 qspinlock）恰好 `ALLOC_SPLIT_PTLOCKS = 0`，屏障被编译掉，
> 形同虚设。
>
> **为何删而不修**：收益与进程 `VmPTE` 大小成正比，只在“超大稀疏映射 + 高频
> `MADV_DONTNEED`”的服务器分配器场景显著（上游示例 `VmPTE 102640KB → 240KB`，VIRT 55TB），
> 手机负载上可忽略。且上游把 `PT_RECLAIM` 挂在 `ARCH_SUPPORTS_PT_RECLAIM` 上，**arm64 在
> v6.14 根本没选它** —— 上游自己就没在 arm64 打开这条路。为一个无实测收益的优化换一次随机
> panic 不划算。`madvise_batch_tlb_flush`（`43c4cfde7e37`）的锚点是 `pt_reclaim` 改写后的
> 产物（`madvise_dontneed_single_vma` 走单-VMA `zap_page_range_single` 带 `zap_details`），
> 无法单独保留，一并移除。保留的是与本竞态无关的两组影子项清账
> `truncate_shadow_batch` / `truncate_shadow_batch_sweep`。core 组数 59 → 57。

> **编号让位（已合并完成）**：本批起草时叫 Batch 34 / v0.36.0，撞上了当时并行开着的两条
> 都自称 Batch 34 的分支（PR #12「`fuse_fill_write_pages()`」与 PR #15「arm64 load LSE
> percpu 原子」，都基于 `110749f`，即 Batch 33 落地点）。按本仓先例（Batch 33 为三条并行
> 批次让位三次）**改号 34 → 35、版本 0.36.0 → 0.37.0**，锚点 `#batch-35`。随后 **PR #15
> 以 Batch 34/v0.36.0 合入 main**（PR #12 未合），本分支已 `git merge origin/main` 收进它：
> `GROUP_COUNTS` core 由 41（对方）与本批 4 组合并为 **45**，`module.conf` 版本取 0.37.0，
> CHANGELOG / plan.md 里两节按倒序相邻排列（`#batch-35` 在 `#batch-34` 之前）。

主题「页缓存、readahead 与缺页/页表路径」。来源 torvalds/linux 原文，patch 存
`research/upstream-5.15.y/patches/`。候选 **7 条：落地 4 条、按「前提不存在」排除 3 条**。
落地的四条分两对，各自按上游提交顺序注册成两个组，都在 core。

### 1. 三条被排除的候选：5.15 上没有载体

`grep` 实测，167/178/194/216 四条基线结果一致：

| 候选 | 它改的东西 | 5.15 实测 | 结论 |
|---|---|---|---|
| `7a1eb89f7918` readahead: don't shorten readahead window in read_pages() | 删掉 `read_pages()` 里 `rac->ra->size -= nr` 那段（回调没读满就缩窗） | `read_pages()` 里**没有任何** `ra->size`/`async_size` 写入（`grep` 0 处，五条基线同样）；那段是 5.18 readahead 重构引入的 | 缺陷在 5.15 上**不存在** |
| `d5ea5e5e50df` readahead: properly shorten readahead when falling back to do_page_cache_ra() | 修 `page_cache_ra_order()` 的 fallback 分支（重复读已读过的页、窗口中间多插一个预读标记） | 5.15 整文件**没有** `page_cache_ra_order()`（该函数 5.18 才有）；5.15 的对应路径 `page_cache_ra_unbounded()` 本身就按 `i = ractl->_index + ractl->_nr_pages - index - 1` 跳过已在缓存里的页 | 函数不存在 |
| `0faa77afe72b` filemap: optimize folio refount update in filemap_map_pages | 省掉 `filemap_map_folio_range()`/`filemap_map_order0_folio()` 与 `filemap_map_pages()` 之间那次「先加后减」的引用计数 | 5.15 的 `filemap_map_pages()` 仍是单页 `head`/`first_map_page()` 形态，**没有**那两个 helper（`grep` 0）；页引用由 `next_uptodate_page()` 取走，成功路径不释放（转移给 PTE 映射）、失败路径 `put_page()` —— 净引用已经是 1 | 重复更新不存在 |

三条都是「前提不存在」⇒ **不注册组**（与该系列在 Batch 33 的处置同族：`zsmalloc` 系列
patch 1/2 也是因为 `pool->lock` 在 5.15 上整文件不存在而只落 patch 3），记入 plan.md 的
排除记录。第 1、2 条的落点还与同文件的 `dynamic_readahead_lowmem` 组对过：那组落在
`readahead.c` 顶部的 `#include "internal.h"` 之后，与 `read_pages()`（行 128 附近）不相邻，
锚点不互踩——但因为载体不存在，这条核对没有转化为改动。

### 2. 落地明细（两对四组）

| 组 | 提交 | 落点 | 做什么 |
|---|---|---|---|
| `truncate_shadow_batch` | `61c663e020d2`（v6.11） | `mm/truncate.c` | 一次持有 `i_pages` 锁清掉**整个 pagevec** 的影子项，而不是每项一次「取锁 → 走树 → 放锁」；删掉 `invalidate_exceptional_entry()`/`invalidate_exceptional_entry2()` 两个逐项包装，它们的 shmem/DAX 判定搬进新 helper，DAX 判定搬到 `invalidate_inode_pages2_range()` 的调用点 |
| `truncate_shadow_batch_sweep` | `d3db2c042591`（v6.13） | `mm/truncate.c` | 重构上一组写下的 helper：`xas_for_each()` 一次遍历 pagevec 的 `[start, max]` 索引区间，取代每项一次 `__clear_shadow_entry()`；两个调用点改用 `indices[0]`/`indices[nr-1]`，两个循环因此多一个 `int nr = pagevec_count(&pvec);` |
| `madvise_pt_reclaim` | `6375e95f381e`（v6.14） | `include/linux/mm.h`、`mm/internal.h`、`mm/memory.c`、`mm/madvise.c` | `MADV_DONTNEED` 把刚清空的**PTE 页**还给 buddy：`zap_details` 加 `bool reclaim_pt`，`zap_pte_range()` 尾部在 `addr == end` 时调 `try_to_free_pte()`（持 pmd 锁重扫 `PTRS_PER_PTE` 项，全 none 才 `pmd_clear()` + `pte_free_tlb()` + `mm_dec_nr_ptes()`） |
| `madvise_batch_tlb_flush` | `43c4cfde7e37`（v6.16） | `mm/internal.h`、`mm/memory.c`、`mm/madvise.c` | 一次 `madvise(MADV_DONTNEED)` 的 TLB flush 收进**一个** `mmu_gather`：`zap_page_range_single()` 拆成「取 gather 的壳」与 `zap_page_range_single_batched()`（喂 gather），`do_madvise()` 取/收 gather 并用 `madvise_batch_tlb_flush()` 决定是否批 |

第 4 条提交里记录的那次 **11 秒 soft-lockup**（`watchdog: BUG: soft lockup - CPU#29 stuck for
11s! [fio]`，栈为 `clear_shadow_entry` → `mapping_try_invalidate` → `invalidate_mapping_pages`
→ `invalidate_bdev` → `blkdev_common_ioctl`）就是第一对的动因：不是每项一次持锁慢，而是
**每项一次「持锁 + 走树」**，文件一大就把一个 CPU 钉在里面。

#### 2.1 5.15 形状差异（逐符号核对，不是照抄；本模块一贯做法）

第一对（mm/truncate.c）：

| 上游写法 | 5.15 对应 |
|---|---|
| `struct folio_batch` / `folio_batch_count()` | `struct pagevec` / `pagevec_count()`（5.15 还没有 folio_batch） |
| patch 5 用 `xas_lock_irq(&xas)` | `xa_lock_irq(&mapping->i_pages)`（两者等价；取后者与该文件其余部分一致，且 5.15 的 xarray 头就带 `XA_STATE` 迭代） |
| `clear_shadow_entry()` 里另有 `spin_lock(&mapping->host->i_lock)` 与 `mapping_shrinkable()`/`inode_add_lru()` | 5.15 的对应函数**两者都没有**（那是 5.15 之后加的）⇒ 不引入，port 只做「一次持锁 + 一次遍历」 |
| patch 5 删掉 `__clear_shadow_entry()` | **保留**：5.15 的 truncate 路径 `truncate_exceptional_pvec_entries()` 还在用它（四条基线行 93/96 各一处），而那条路先取页面锁，与这里要解决的不是同一条 |

第二对（缺页/页表路径）：

| 上游写法 | 5.15 对应 |
|---|---|
| `try_get_and_clear_pmd()` 快路径（`pmdp_get_lockless()` 无锁读 pmd，锁内试锁） | 5.15 **没有** `pmdp_get_lockless()`（四条基线 `grep` 0）⇒ 只落上游自己的 fallback `try_to_free_pte()`：它持 pmd 锁后重扫整页，因而**不依赖** zap 循环是否漏项（上游为快路径额外维护的 `any_skipped`/`can_reclaim_pt` 在 5.15 形状里不需要） |
| `pte_offset_map_rw_nolock()` 返回 ptl，再 `if (ptl != pml) spin_lock_nested()` | `ptl = pte_lockptr(mm, pmd)` + `start_pte = pte_offset_map(pmd, addr)`，同样的 `if (ptl != pml)`。5.15 的 `pmd_lockptr()` 取**承载 pmd 项的那张表页**的锁、`ptlock_ptr()` 取 pmd **指向的**表页的锁，split ptlocks 下两者不同；折叠配置下相同，`if` 就是为此 |
| `should_zap_cows()` 加 `details->reclaim_pt` 分支、调用点写 `even_cows = true` | 不需要：5.15 的 `should_zap_cows()` 返回 `!details->check_mapping`，`check_mapping` 为空本来就是一齐 zap |
| 新建 `mm/pt_reclaim.c` + `mm/Kconfig` 的 `PT_RECLAIM`/`ARCH_SUPPORTS_PT_RECLAIM` + `mm/Makefile` | 不新建文件、不引入 Kconfig：三个 helper 都是 `static` 且只被 `mm/memory.c` 用。**上游 6.14 把 PT_RECLAIM 挂在 `ARCH_SUPPORTS_PT_RECLAIM` 上，而 arm64 当时没有选它**；本端口只落持锁路径（不需要 `pmdp_get_lockless()` 那类 arch 支持），而真正的内存安全前提 `MMU_GATHER_RCU_TABLE_FREE` 由 arm64 无条件 `select`（`arch/arm64/Kconfig:202`），与上游 Kconfig 的 `select` 是同一条 |
| `free_pte()` = `pte_free_tlb()` + `mm_dec_nr_ptes()` | 同，但**多一层本树特有的屏障**：`free_pte_page()` 照抄 `free_pte_range()` 的 `#ifdef CONFIG_SPECULATIVE_PAGE_FAULT`（先取放一次 pmd 锁；`ALLOC_SPLIT_PTLOCKS` 下再 `smp_call_function(wait_for_smp_sync, …)`），因为本树允许一个不持 pmd 锁的读者握着 pte 表页的 ptl —— 上游 helper 没有对应物 |
| `struct madvise_behavior` 携带 `*tlb` | 5.15 没有这个结构体 ⇒ `struct mmu_gather *tlb` 显式穿到 `madvise_walk_vmas()` 的 visit 回调（`NULL` = 不批），两个回调（`madvise_vma_behavior`、CONFIG_ANON_VMA_NAME 的 `madvise_vma_anon_name`）一起改签名 |
| `madvise_batch_tlb_flush()` 列 `MADV_DONTNEED`/`MADV_DONTNEED_LOCKED`/`MADV_FREE` | 只列 `MADV_DONTNEED`：5.15 **没有** `MADV_DONTNEED_LOCKED`（`grep` 0），而 `madvise_free_single_vma()` 在 5.15 仍自己取/收 gather，批它属另一笔 |
| `MADV_DONTNEED` 走 `zap_page_range_single()`（上游早已如此） | 5.15 走**多 VMA** 的 `zap_page_range()` ⇒ 本批先用 `zap_page_range_single()`（去掉 `static`、在 `mm/internal.h` 声明，即上游 6.x 的形状）把它换成能带 `zap_details` 的单 VMA 入口。**等价性**：`madvise_walk_vmas()` 交给该回调的 `end <= vma->vm_end`，而 `zap_page_range()` 的 `for ( ; vma && vma->vm_start < range.end; vma = vma->vm_next)` 在这个条件下恰好只跑一次 |

### 3. 试错记录

**3a. `new` 块是 `old` 块的子串 ⇒ 整步静默跳过。** 把 `zap_page_range_single()` 由
`static void …` 改成 `void …` 时，`new`（`"void zap_page_range_single(struct
vm_area_struct *vma, …)`）**逐字包含于**原始行的 `"static void zap_page_range_single(…)"`，
`replace_once` 先查 `new` ⇒ 报 `already_present`、什么都没改，而组状态仍是 `applied`。
`step_audit` 的 trap-1 检查抓住了它（`replacement block already exists in pristine mm/memory.c`）。
修法：把上方的 kernel-doc 末两行（`" * The range must fit into one VMA.\n */\n"`）一起放进
`old`/`new`，两个块就不再互为子串。这是 AGENTS.md trap 1 的一个新面孔——**不是「new 太常见」，
而是「new 是 old 去掉一个存储类」**，正好落在「前缀」这一类里。

**3b. 负向探针被自己的注释骗过（Batch 33 §3 的同族，第二次）。** `smoke.sh` 里
`grep -q "invalidate_exceptional_entry"` 直接红，因为删掉那两个函数的**替换文本自己**
在注释里写了它们的名字。与 Batch 33 的 `__free_zspage`/`free_zspage` 是同一族教训：
**正向锚点要够宽才唯一，负向探针要够窄才有效**。改为 `"static int invalidate_exceptional_entry"`。
同一族还出现两次：单测里数 `__clear_shadow_entry(` 时把注释里的名字也数了进去（改成带
调用形状的 `"\t__clear_shadow_entry(mapping, index, page);"`）；`truncate_shadow_batch_sweep`
的负向探针则换成带缩进的整行。

**3c. 新函数插在别人 kernel-doc 与函数体之间。** 第一版把 `zap_page_range_single_batched()`
与 `madvise_batch_tlb_flush()` 插在各自前一个函数的 `/** … */` 之后，于是那份 kerneldoc
挂到了新函数上（名字对不上）。两处都改为**追加到前一个函数之后**（`memory.c` 把 batched
半段放到 `zap_page_range_single()` 之后；`madvise.c` 把 `madvise_batch_tlb_flush()` 放到
`madvise_walk_vmas()` 之后），这是 `apply_patch` 语义下的可见副作用，四道门禁都看不见。

**3d. 参考树被自己写坏一次。** 用「非 dry-run」的调试脚本对 `build/abk-trees/167` 跑了全部
组，把 35 个文件改成嫁接后的形态（`.abk-orig` 一起留下）。发现后删目录重拉。教训写在这里：
**对着 `build/abk-trees/*` 跑组只能带 `--dry-run`**，其余入口（`smoke.sh`、
`implementation_audit.py`）都在临时副本上工作，这也是它们安全的原因。顺带发现这批参考树里有
43 个文件被 fetch 过程前置了 6 字节垃圾（`44 44 8e 51 10 84`），已删掉重拉并复验全树 UTF-8 可解。

### 4. 验证

- **五道门禁（本地可跑的四道 + 逐档全部基线）**：`py_compile`、`bash -n`（含 mksh 口径的
  tools/ksu 脚本）、`stable_5_15_test.py`（新增 `test_batch35_pagecache_pt`：**191 项检查**，
  含 trap-2 互斥、「两个调用点的替换文本必须逐字不同」、四个 trap-5 探针的**行为**断言
  （载荷在 → `True`，不在 → `False`）、`zap_page_range_single` 那一步的锚点形状、以及一对
  影子项组在合成树上的端到端与第二遍幂等）、`step_audit`（core **241 / 242 / 233 / 233** 步，
  四档第二遍全部幂等）、`implementation_audit`（四档四组均 `applied`；新增 REQUIRED_CONTENT
  四组、REQUIRED_ABSENT 三组、REQUIRED_IN_FUNCTION 三组——后者按函数切片钉「判定在
  `zap_pte_range()` 尾部」「空判定在 `pmd_clear()` 之前」「`free_pte_page()` 带 SPECULATIVE
  屏障」「gather 由调用方持有」）、`smoke.sh`（两遍 + 回滚；167/178 core pass1
  `{'applied': 44}` → pass2 `{'already_present': 44}`，194 pass1
  `{'applied': 41, 'already_present': 3}` → pass2 44，216 pass1
  `{'applied': 37, 'already_present': 7}` → pass2 44；`mm/truncate.c` 与 `include/linux/mm.h`
  的回滚逐字节比对已加入）。四组都不在任何基线的 `PRE_APPLIED` 里，`KNOWN_DEBT` 仍为空。
- **`config_gate_audit.py` 未跑**：它要一份构建产物的 `.config`，本机没有构建树（与 Batch 32
  同一处置）。本批**不引入任何 Kconfig 符号**，新增行也不引用任何配置门内符号：唯一的新
  `#ifdef CONFIG_SPECULATIVE_PAGE_FAULT` 块内部的 `wait_for_smp_sync`/`smp_call_function`
  本来就在同一个门内（`free_pte_range()` 的既有用法），`#if ALLOC_SPLIT_PTLOCKS` 同层。
  真正的编译门是 ABK CI 的那次构建。
- 参考树要补两个文件：`mm/truncate.c`、`include/linux/mm.h`（已进三处 fixture 列表：
  `FETCH_FILES` / `AUDIT_FILES` / `SMOKE_FILES`）。
- `GROUP_COUNTS` core 40 → **44**；`module.conf` 0.35.0 → **0.37.0**；registry 未新增 KMI 槽、
  config 符号或导出符号（`zap_page_range_single()` 由 `static` 变外部链接，但它不是
  `EXPORT_SYMBOL`，不进 KMI）。

### 5. 已知边界

- **不主张提速。** 第一对的上游数字（200GiB fuse 文件上 `fadvise(DONTNEED)` 5.12s → 4.19s）
  与第二对的（50G mmap 循环里 VmPTE 102640KB → 240KB）都是上游合成负载，本机一次都没测；
  本批交付的是「同样的活少走一遍树」与「空 PTE 页会还回去」，不是设备侧数字。
- **`madvise_pt_reclaim` 是这批里最需要真机验证的一条。** 它动的是缺页/页表路径的
  `pmd_clear()` + 释放页表，风险不在文本审计能覆盖的范围（本模块的既有先例是 MADV_COLLAPSE
  与 arm64 `pte_mkwrite()`）。四条基线都不带上游那个 arch 门，接的是 arm64 的
  `MMU_GATHER_RCU_TABLE_FREE`；真机上建议先跑 `MADV_DONTNEED` 密集的分配器负载（ART /
  jemalloc 场景）再上。
- 只批 `MADV_DONTNEED`。`MADV_FREE` 在 5.15 仍按 VMA 各自 flush，`MADV_DONTNEED_LOCKED`
  在这个基线上不存在；两者都是「另一笔」而不是「漏了」。
- 四条都没进 `mm/filemap.c` 与 `mm/readahead.c`：本批在这两个文件上**零改动**，Batch 30
  的 `readahead_mmap_miss_race` 仍是该文件唯一的组。
<a id="batch-34"></a>

## Batch 34(v0.36.0)

**未做设备 A/B,不主张提速。全部上游证据(SRCU 发现与 fentry 回归 alike)都来自 Neoverse V2 /
ARM 服务器核,本模块目标是 Qualcomm Snapdragon,收益迁移性未经验证。上游该 commit 后来造成过
实测回归(见 §3),本批把它连同「为何不适用于 5.15 arm64」一起归档。**

mainline `535fdfc5a228`(v6.18,Catalin Marinas;Will Deacon 经 arm64-fixes 收,
2025-11-11;Reported-by / Tested-by Paul E. McKenney,Reviewed-by Palmer Dabbelt)。提交本身
**没有基准数字**:它修的是 Paul 在 SRCU 锁路径上发现的 per-CPU 原子行为问题,讨论串
<https://lore.kernel.org/r/e7d539ed-ced0-4b96-8ecd-048a5b803b85@paulmck-laptop>。
原始 patch 存 `research/upstream-5.15.y/patches/`。

### 1. 机制与改动本体

FEAT_LSE 下,非返回型 `this_cpu_*()` 原子编译为 STADD/STCLR/STSET;在不少微架构上这类 store
形态倾向**「远」执行**(互联/内存子系统,除非数据已在 L1),而背靠背的 STADD(如
`srcu_read_{lock,unlock}*()`)还要额外付默认 posting 行为的开销。load 原子(LDADD/LDCLR/LDSET,
目的寄存器**不用但不写 XZR**)倾向**「近」执行**(L1)。per-CPU 变量极少被并发访问同一地址,
所以上游选择鼓励硬件「近」执行。

改动只在 `arch/arm64/include/asm/percpu.h`,+11/−4,两个 hunk:

| hunk | 改动 |
|---|---|
| `__PERCPU_OP_CASE()` 的 LSE 分支 | `#op_lse "\t%" #w "[val], %[ptr]\n"` → `#op_lse "\t%" #w "[val], %" #w "[tmp], %[ptr]\n"`(store 形态 → load 形态;`[tmp]` 在输出操作数里本来就有,`"=&r"`,零新增寄存器压力) |
| 三个 `PERCPU_OP()` 实例化 | `stadd`/`stclr`/`stset` → `ldadd`/`ldclr`/`ldset`,带上游自己的注释与 lore 链接。`PERCPU_RET_OP(add, add, ldadd)` **本来就是 ldadd,不动** |

非 LSE 回退路径(stxr/ldxr 循环)逐字节不变;LSE 编码是 `ARM64_LSE_ATOMIC_INSN` 启动期
alternative,无 FEAT_LSE 的核运行时仍走回退分支。**KMI 中性**:纯头文件 asm 宏,不动任何结构体、
导出符号或 KABI 槽位。归 core(先例 Batch 31 的 `arm64_pte_mkwrite_clean`),组名
`arm64_lse_percpu_load_atomics`,`scripts/batch34_core_arm64_lse_percpu.py`,2 步全 required,
注册在 core 末尾。core **40 → 41** 组。

**上游形态改写,不加 ABK 标记**(Batch 31 先例):两个 hunk 都是逐字上游原文,目标形态兼作
幂等探针 —— 将来若某基线自带 `535fdfc5a228`,逐字节不动、报 `already_present`。
**未进 linux-5.15.y**(gregkh/linux compare 确认:diverged),按 porting_policy 规则 2 取
主线形态;四档基线(167/178/194/216)上 `old` 锚点与上游 old 形态**逐字节相同**(在
android13-5.15-2025-12 的 percpu.h 上核对;8199 字节,与 kci515 参考树一致)。

### 2. 落地前必须核的反面证据:上游曾因此回归

bpf-next 系列「bpf: Optimize recursion detection on arm64」(merge `c2f2f005a1c2`,
2025-12-21)在提交正文写明:Catalin 的 `535fdfc5a228` 「seems to have caused a regression on
the fentry benchmark」,并给出 Neoverse-V2(KVM,8 CPU)上的 `bench trig-fentry`:

| 形态 | 吞吐 |
|---|---|
| revert 掉该修复 | **51.770 M/s** |
| bpf-next/master(含该修复) | **43.271 M/s** |

同文另写明:该改动在 **x86-64 上启用会回归 30%**,所以那个 BPF 修复只在 arm64 启用;系列本身
改用非原子方式做递归检测来补回吞吐。**这是本批最容易被漏掉的证据,归档于此。**

**5.15 是否存在该回归面 —— 落地前已核,结论:不适用,但取舍照记:**

- 5.15 的 `kernel/bpf/trampoline.c` **确实有**这条 per-CPU 原子递归检测路径:
  `__bpf_prog_enter*()` 里的 `__this_cpu_inc_return(*(prog->active))` 是**返回型**
  (`PERCPU_RET_OP`,本来就是 ldadd,不受影响);`__bpf_prog_exit*()` 里的
  `__this_cpu_dec(*(prog->active))` 是**非返回型**,正是本批从 STADD 翻成 LDADD 的那条。
- 但 **5.15 的 arm64 没有 BPF trampoline 支持**:`arch/arm64/net/bpf_jit_comp.c` 整文件无
  trampoline 代码、arm64 Kconfig 无相应能力 select(两者都是更晚的上游产物),所以
  `__bpf_prog_enter*/__bpf_prog_exit*` 在 arm64 5.15 构建里**编译了但不可达** ——
  `bench trig-fentry` 的回归场景在这棵树上不存在。
- 因此本组不需要写成「BPF fentry 吞吐换 SRCU 锁延迟」的取舍声明;若未来把 BPF trampoline
  系列移植到 5.15,必须连同这条记录一起重估。SRCU 侧的收益动机(`srcu_read_{lock,unlock}` 的
  背靠背 STADD)在 5.15 上原样成立。

### 3. 证据强度(照 Batch 28 先例,如实标注)

- Paul 的 SRCU 发现、上表的 fentry 回归,**全部测在 Neoverse V2 / ARM 服务器核**。
  Snapdragon 上 store/load 形态的「远/近」执行分界是否同形,**未验证**;
- 本批**不主张提速**(未做设备 A/B)。它记录的是:改了什么、上游证据从哪来、回归面为何
  不适用、迁移性未知。真机 A/B(`tools/abk_fas_check.sh` 同族方法)留给后续;
- 收益方向上对本模块有一个间接理由:本模块自己的批次大量使用 per-CPU 计数(PSI、zram 统计、
  memcg 事件),SRCU 读锁也在调度/回收路径上 —— 但这些都不构成本批的数字依据。

### 4. 审计与 trap

- `FETCH_FILES` / `AUDIT_FILES` / `SMOKE_FILES` 三处 fixture 同步加
  `arch/arm64/include/asm/percpu.h`(Batch 31 同款),四棵参考树**重新拉取**(旧树缺该文件,
  审计会以 `reference tree is missing` 拒绝而不是静默);
- `implementation_audit.py` 加 `REQUIRED_CONTENT`(load 形态指令串、三个 ld* 实例化、
  RET_OP 的 ldadd 上下文、lore 链接 —— 后者是这条**无标记**改写留下的痕迹)与
  `REQUIRED_ABSENT`(store 形态指令串只存在于 `__PERCPU_OP_CASE`,其缺席证明宏真的翻了;
  三个 st* 实例化逐行钉死,半翻不能过);
- `smoke.sh` 加同款正反断言(负向用 `grep -E` 一次挡三个 store 实例化);
- **trap 6 全开**:该头文件被全树包含,改动落在 asm 内联里,四道纯文本审计一道也看不出宏展开
  是否还能编译。本批的最终门槛是 **ABK CI 四档编译全绿**,文本审计绿灯不收工。

### 5. 验证

- 五道门禁:py_compile / bash -n / stable_5_15_test / step_audit × 4 档 /
  implementation_audit × 4 档 / smoke × 4 档,全部在拉取的四棵参考树上跑;
- `sublevel_matrix.py`:core `GROUP_COUNTS` 40 → 41;`PRE_APPLIED` **不变**(四档都不预装,
  含 lts .216 —— 5.15.y 未收即滚动分支也未收);
- `module.conf` 0.35.0 → 0.36.0。

<a id="batch-33"></a>

## Batch 33(v0.35.0)

mainline「mm/zsmalloc: reduce lock contention in zs_free()」v6 系列（Wenchao Hao / Xueyuan Chen，
小米；akpm 收，Minchan Kim / Sergey Senozhatsky 在 Cc，Nhat Pham / Barry Song 给了 Reviewed-by）
共 4 个 patch，本批**只落第 3 个** `7ef28e8b8142`（把空 zspage 的页面归还搬到 `class->lock`
之外），前两个按「前提不存在」排除。原始 patch 存 `research/zsmalloc_lockfree/`。

### 1. 为什么只有第 3 个 patch 可移植

系列有两个命题：**(a)** 去掉 `zs_free()` 里的 `pool->lock` 读侧（patch 1+2）；**(b)** 把
`class->lock` 内的 `put_page()` 搬出去（patch 3）。逐条对 5.15 实测：

| | 现代树（系列针对的形态） | android13-5.15（实测） |
|---|---|---|
| `zs_free()` 起手 | `read_lock(&pool->lock)` | `pin_tag(handle)` |
| class 从哪来 | `zspage_class(pool, zspage)`（要 pool->lock 护着） | `get_zspage_mapping()` → `pool->size_class[]`（本来就免锁） |
| 迁移互斥 | `pool->lock` 读侧 | per-zspage `migrate_read_lock()` |
| 整文件 `pool->lock` 出现次数 | 有 | **0**（167/178/194/211/lts 全为 0） |

**(a) 在 5.15 上没有对象可去。** patch 1 要做的事（把 class 索引编码进 obj 以便免锁定位
class）在这棵树上本来就是这样：`zspage->class` 是索引位域，`get_zspage_mapping()` 免锁。
硬移植 patch 1 反而要动 handle 编码，而 5.15 的 obj **bit 0 是 `HANDLE_PIN_BIT`**
（`zs_page_migrate()` 必须 `trypin_tag()` 拿到它才改写 PFN）——零收益、真风险。

三套锁设计必须分清，否则会把「更早、更细的设计」误读成「已经优化过」：5.15/5.10 是
per-zspage `migrate_read_lock()` + pin bit（最细）；6.1/6.6 收成单把
`spin_lock(&pool->lock)` 管整条 free/alloc 路径（最粗，连 `class->lock` 都没有）；
2026 的现代树是第三种（`pool->lock` rwlock 读侧 + `class->lock`）。**patch 1/2 优化的是第三种。**

**(b) 则逐字成立：** `zs_free()` → `free_zspage()` → `__free_zspage()` 全程持 `class->lock`，
而 `__free_zspage()` 在锁内逐页 `put_page()` → buddy → 压力下撞 `zone->lock`；一个 CPU 卡在
zone->lock 上就握着 `class->lock`，同一 size class 的其它 `zs_free()` 全部排队。

### 2. 落地明细

新组 `core:zsmalloc_free_zspage_out_of_lock`（`scripts/batch30_core_zsmalloc_free.py`，
3 步全 required，注册在 core 末尾）：

| 位置 | 改动 |
|---|---|
| `__free_zspage()` | 拆出 `__free_zspage_lockless(pool, zspage)`（页面归还半段，无锁要求；两个 `VM_BUG_ON` 跟着它走，zs_free 路径因此不丢断言）+ 保留带 `assert_spin_locked()` 的外壳 |
| `zs_free()` 声明区 | 加 `struct zspage *zspage_to_free = NULL;` |
| `zs_free()` 尾部 | `trylock_zspage()` + `remove_zspage()` + `zs_stat_dec(OBJ_ALLOCATED)` 留在锁内并记到 `zspage_to_free`；`spin_unlock()` **之后**才 `__free_zspage_lockless()` + `atomic_long_sub(pages_allocated)` |

5.15 形状差异（逐符号核对，不是照抄）：

| 上游写法 | 5.15 对应 |
|---|---|
| `remove_zspage(class, zspage)` | `remove_zspage(class, zspage, ZS_EMPTY)` |
| `class_stat_sub(class, ZS_OBJS_ALLOCATED, …)` | `zs_stat_dec(class, OBJ_ALLOCATED, …)` |
| `ZS_INUSE_RATIO_0` | `ZS_EMPTY` |
| `cache_free_zspage(zspage)` | `cache_free_zspage(pool, zspage)` |
| `atomic_long_sub(pages_allocated)` 移出锁 | 同（本来就是 atomic） |

`zs_stat_dec(OBJ_ALLOCATED)` **必须**留在锁内：`class->stats.objs[]` 是普通 `unsigned long`，
`zs_stat_dec()` 用 `-=` 更新（不是 atomic），而 `zs_can_compact()` 经 `zs_stat_get()` 就在
`class->lock` 下读它（`zs_stats_size_show()` 走同一条路）；上游也把它留在锁内（只是从
`__free_zspage()` 挪进了 `zs_free()`）。5.15 **没有**现代的 `zs_pool_stats_read()`，别按现代
树的名字去找。
所有用到的符号（`trylock_zspage` / `kick_deferred_free` / `is_zspage_isolated` /
`remove_zspage`）在 5.15 上都**不在任何 `#ifdef` 内**（`kick_deferred_free` 在
`!CONFIG_COMPACTION` 下有空桩），所以新增行不需要再套配置门。

安全性逐条核对：zspage 已从所有 fullness 链表摘除（`remove_zspage()`）、页面已被
`trylock_zspage()` 锁住、且不是 isolated ⇒ `zs_compact()` / `async_free_zspage()` /
`zs_page_putback()` 都够不到它，迁移要 `lock_page()` 也拿不到。`isolated` 判定发生在持
`class->lock` 期间，而 isolate/putback 同样要 `class->lock`，判定到 `remove_zspage()` 之间
不可能翻转。`free_zspage()` / `__free_zspage()` 的锁内形态原样留给剩下的调用者
（`__zs_compact()` 与 `async_free_zspage()`）。

顺带一条本模块特有的理由：**这条临界区是本模块自己加长的**。Batch 6 的
`zsmalloc_chain_size` 把 `ZS_MAX_PAGES_PER_ZSPAGE` 从 5.15 的常量 4 提到
`CONFIG_ZSMALLOC_CHAIN_SIZE`（默认 8），一个空 zspage 在锁内归还的页面数上限因此从 4 变 8。

### 3. 试错记录（一）：`__free_zspage` 包含 `free_zspage`，负向探针被自己骗过

`smoke.sh` 的负向断言第一次直接红：

```
FAIL: zs_free() kept the class->lock-held free_zspage() call
```

而同一棵树里负向目标其实已经没了。原因：`free_zspage()` 自己的调用点
`__free_zspage(pool, class, zspage);`（**必须**保留）**包含**
`free_zspage(pool, class, zspage);` 这个子串——`__free_zspage` 的尾部就是这个名字。

锚点唯一性脚本查的是 `old` 块（带缩进与上下文），不会暴露这种「负向探针太松」。修法两处：
smoke 用 `grep "[^_]free_zspage(pool, class, zspage);"` 把 `__` 挡掉；
`implementation_audit` 的 `must_not_have` 换成带两个 tab 缩进的整行。

教训与「锚点必须逐字节取」同族，方向相反：**正向锚点要够宽才唯一，负向探针要够窄才有效**，
两者失效都是静默的——前者报 `already_present`，后者报「假 FAIL」，只有真跑一遍才看得见。

### 3b. 试错记录（二）：`module.conf` 的 row 里放单引号会截断整个 `ABK_MODULE_SET_ITEMS`

给 core 行描述补 Batch 33 那句话时写的是「a dead zspage's pages」，单测立刻两条红：

```
FAIL  every child row keeps the 12-field module-set shape {'stable_backport_core': 3}
FAIL  companion ships inside the kernel zip, not via an app download []
```

`ABK_MODULE_SET_ITEMS` 本身是**单引号**包起来的 shell 串，单测用
`re.search(r"ABK_MODULE_SET_ITEMS='(.*?)'", conf, re.S)` 取值，因而 `zspage's` 里的那个
撇号直接把匹配截断在行中间——12 个字段塌成 3 个。和 AGENTS.md 里那条 mksh/awk 单引号
事故是同一族（那次是 `awk '...'` 里的撇号），只是这次发生在自己的发布契约文件里，
而且**只有单测看得见**（三只树级审计都不读 module.conf）。

规则：`ABK_MODULE_SET_ITEMS` 的每行描述、以及任何被单引号包起来的配置串，**只能出现
双引号或不用引号**。

### 4. 验证

- 五条基线逐锚点核对：三条 `old` 在 167/178/194/211/lts 上各**唯一**（各 1 处），三条 `new`
  各 0 处。做的是手写校验脚本而不是 `research/hunks.py`：`.patch` 的上下文是现代树的
  `zpdesc` 形态（`obj_to_zpdesc()`/`zspage_read_unlock()`/`zram->class` 索引），与 5.15 差得
  太远，转换器在这里用不上。
- **三档全绿（167/178/194）**（数字是 rebase 到并行落地的 Batch 30 `readahead_mmap_miss_race`、
  Batch 31 `arm64_pte_mkwrite_clean` 与 Batch 32 `zram_wb_slot_preserve` 之后重测的——本批最初
  叫 30，随后改 31、再改 32，三次都撞上同时段落地的批次，最终让位改为 33）：
  `py_compile`、`bash -n`（含 mksh 口径的 tools/ksu 脚本）、
  `stable_5_15_test.py`（新增 `test_batch31_zsmalloc_free_out_of_lock`：17 项检查，含
  trap-2 互斥、「页面归还跟着 helper 走」（`put_page()` 必须出现在 `assert_spin_locked()`
  之前）、第二遍逐字节幂等、未知形状降级且不写树）、`step_audit`（core **207 / 208 / 199** 步，
  三档第二遍全部幂等）、`implementation_audit`（三档本组均 `applied`；新增 REQUIRED_CONTENT +
  REQUIRED_IN_FUNCTION，后者按函数切片钉「锁内摘链、锁外归还」的顺序与「wrapper 不再碰页面」）、
  `smoke.sh`（两遍 + 回滚；167/178 core pass1 `{'applied': 40}` → pass2
  `{'already_present': 40}`，194 pass1 `{'already_present': 3, 'applied': 37}` → pass2
  `{'already_present': 40}`）。另外三棵参考树要补 `arch/arm64/include/asm/pgtable.h`——
  Batch 31 把它加进了 `FETCH_FILES`，补 fetch 前的树会直接 `AUDIT FAIL`（AGENTS.md 早就写了）。
- `GROUP_COUNTS` core 39 → **40**；`module.conf` 0.34.0 → **0.35.0**（单测里钉的那对版本号
  同步改）；registry 未新增 KMI 槽、config 符号或导出符号。

### 5. 审查（两轴：Standards / Spec）与修订

两个 sub-agent 并行审：Standards（本仓 `AGENTS.md` / `docs/group_recipe.md` /
`docs/porting_policy.md` + Fowler 气味基线）与 Spec（动手前的约定）。查出并修掉的：

| 轴 | 发现 | 处理 |
|---|---|---|
| Spec | **`zs_pool_stats_read()` 是 6.x 的名字，5.15 没有**（`grep` 全文件 0 处）。初版拿它当了「每类统计必须留在锁内」的理由 | 换成可核对的事实：`class->stats.objs[]` 是普通 `unsigned long`，`zs_stat_dec()` 用 `-=` 更新，读者是 `zs_can_compact()`（经 `zs_stat_get()`、在 `class->lock` 下）。5 处引用（模块 / 单测 / 审计 / CHANGELOG / plan）全部改写，并在本节显式记下「别按现代树的名字去找」 |
| Spec | `README.md` 的组数普查没有把本组算进去（core 39、合计 63），而它同一段就断言「必须与 `GROUP_COUNTS` 一致」；顺带发现 Batch 31 的 `arm64_pte_mkwrite_clean` 也没进那一串枚举（那些批次只改了 `GROUP_COUNTS`，没改 README） | 改成 core **40** / perf 23 / 合计 **64**，并把**两个**缺的组都补进枚举（只补自己那半句的话，数字与实际枚举仍然对不上） |
| Spec | `research/zsmalloc_lockfree/` 未跟踪，而模块 / plan / CHANGELOG 都引它当证据 | 随本批提交 |
| Standards | 新 helper 自身没带 ABK 标记（标记落在了外壳函数上） | 标记注释移到 `__free_zspage_lockless()` 之前 |
| Standards | 上游是 `static inline`，模块写成了 `static` | 改回 `static inline`（签名换行，与该文件 `free_zspage()` 的续行风格一致）；探针改成不含存储类的签名前缀，去掉这层无谓耦合 |
| Standards | 「为什么 patch 1/2 不落」的论据在 4 处重复（模块 docstring / registry banner / CHANGELOG / plan），docstring 92 行远超 Batch 24 的 46 行——本仓先例（`e1f7874`「hand the landed-batch prose back to CHANGELOG.md」）是把落批叙事交回 CHANGELOG | docstring 收到 58 行、只留工程事实并指向 CHANGELOG；registry banner 收到 16 行；论据完整版只留在 CHANGELOG 与本条的排除记录 |
| Standards | 未用 `research/hunks.py` 转换 | 保留人工转换，理由见 §4（`.patch` 上下文是现代树的 `zpdesc` 形态，转换器在这里不适用） |

修订后复跑：五条基线锚点、三档 `step_audit` / `implementation_audit` / `smoke.sh` 全绿
（数字同 §4）。Standards 轴另指出 `module.conf` 的描述字段没按本批补文案——**已补**，而且补全
了三处：`ABK_MODULE_DESCRIPTION`、`ABK_MODULE_SET_DESCRIPTION` 各一句，外加
`ABK_MODULE_SET_ITEMS` 的 core 行那一句。依据是并行落地的 Batch 30 三个字段都补了（最近的先例；
Batch 26/27/28/29 没补，所以这条约定此前是松的，本次按「最近一次怎么做」对齐）。

### 6. 已知边界

- **不主张提速。** 上游那两个数字（RADXA O6 12 线程并发 `zs_free()` 20%；同系列 RPi4 上
  4 进程 1.83x）都是合成 microbench，后者测的还是并发 `munmap`。5.15 的 `class->lock` 是
  **per-size-class**，zram 压缩尺寸分散 ⇒ 争用也分散，能吃到多少要看真机 A/B。本批交付的是
  「临界区更短」，不是「去掉了一把锁」，且只在压力下才可能显现。
- 只搬 `zs_free()` 这一条路。`async_free_zspage()` 依旧在 `class->lock` 内
  `__free_zspage()`，`__zs_compact()` 依旧在锁内 `free_zspage()` —— 上游本批也没动它们
  （第 4 个 patch 只是把拆分后的三个变体写成文档，故未移植）。
- 本机 zram 的收益面本来就窄（`plan.md` 记过 writeback 从不触发一类事实），这条改动属于
  「平时不可观测」的那一类。

<a id="batch-32"></a>

## Batch 32(v0.34.0)

起因是一次提交核对：ACK 6.12（`android16-6.12`）的 `37b72d525502`
（`BACKPORT: FROMGIT: zram: do not slot_free() written-back slots`，richardycc）要不要回移。
结论是**要，而且它就命中本模块自己移植的那段载荷**：它是 mainline `b0377ee80429`
（mm-hotfixes-stable 2026-03，`Fixes: d38fab605c667`，Acked-by Minchan Kim）的回移，而
`d38fab605c667` 正是 Batch 17 移植的 compressed writeback 系列（见 [Batch 17](#batch-17)）。

**当时为什么没被覆盖（本批顺手修正的一条历史结论）**：不是「太新」。修复 2026-03-19 就落地了，
而 Batch 17 是 2026-09-14 落的 —— 它**本来就在审计窗口之内**。Batch 17 那一段的三路核对各自都
漏得开它（原文见 [Batch 17](#batch-17)）：

- `Fixes:` 搜索的查询串是 **12 位**的 `d38fab605c66`，而这条修复写的是 **13 位**的
  `Fixes: d38fab605c667`，短一位的 token 命不中；
- 文件提交列表那一路取的窗口是 `since=2026-05-25`，**晚于**修复的 2026-03-19，结构上不可能
  包含它；
- 第三路拿的是 v7.3-rc3 期的 master 快照逐行核对，同样晚于该修复的合入点。

**更能说明问题的是**：这条修复的补丁**早就在仓库里** ——
`research/upstream-zram/patches/b0377ee80429.patch`，与 Batch 17 同一天作为研究工件提交
（`2d4f117`，2026-09-14）。所以真正的教训是过程性的：`Fixes:` 搜索的结论必须与
`research/upstream-zram/patches/` 里已有的补丁集**对账**（当时那里有 84 个补丁），否则
「唯一后续修复就是 X」这类否定结论会掩盖已经下载、但没读到的补丁。本批是 ACK 6.12 的一次提交
核对把这条补丁重新翻出来的。

它也**不会**随 5.15 子级自己漂进来 —— 5.15 线根本没有这个特性（四条基线的
`drivers/block/zram/zram_drv.c` 里 `wb_compressed` 命中 0）。

### 1. 命中的是两处缺陷，触发条件是精确的

Batch 17 的 `zram_writeback_complete()` 是**修复前形状**：先 `zram_free_page()`，再在
`if (zram->wb_compressed)` 里回填 `huge` / `obj_size` / `priority`。由此：

| 缺陷 | 机制 | 触发条件 |
|---|---|---|
| `->huge_pages` 下溢（**可观测的那个**） | 完成时 `zram_free_page()` 已经减过一次（当时 `ZRAM_HUGE` 是置着的），而回填只把**标志**放回去、计数没补回来 ⇒ 槽最终释放时 `zram_free_page()` 在 `ZRAM_WB` 提前返回**之前**又经过同一个 HUGE 块，每个写回过的 huge 页多减一次。`ZRAM_HUGE` 在 HUGE_WRITEBACK 模式下被 selector 选中，所以这条路径是常规路径而不是角落 | `compressed_writeback=1` **且** huge 槽被 `trigger=huge` 写回，**且**该槽之后被释放/改写。**本机就是这套配置**：companion 的 `zram-policy.sh` 把 `compressed_writeback` 写成 1 |
| 槽元数据丢失（上游的另一半，**本机暂时是潜伏的**） | `zram_free_page()` 把 flags/attrs 整体重置，回填只覆盖了三个：`ZRAM_INCOMPRESSIBLE` 与 `ac_time` 在每个写回过的槽上直接丢掉。**如实说明影响**：读这两项的只有重压缩候选过滤与 `mark_idle` 的 `ac_time` 截止，而二者都**先跳过 `ZRAM_WB` 槽**；写在读路径上的 `zram_accessed()` 又会把 `ac_time` 刷新。所以本轮没有任何读者观察到这个丢失 —— 搬它是因为上游就是这么修的、而且删除它的同一处释放正是计数器缺陷的解，**不是**因为真机测到了它 | 任何 `ZRAM_WB` 槽（潜伏） |

**这个缺陷为什么不在这台设备上现形**：v0.30.1 那次 `trigger=huge` 全量扫描（[v0.30.1](#v0-30-1)
的表）结束时 `huge_pages` 本来就是 0，多出来的那一次递减落在槽**被释放**的时候，而那一轮只写回、
没释放，所以修复前后那张表逐项相同 —— 这条修复**不可**由那次测量判别，也不要拿它当验证。
本轮唯一必须**保持不变**的既有数字是 `pages_stored`（改动前它是什么、改后还得是什么）：它在两个方向上都动过（`zram_free_page()` 的 `out:` 标签
减、路径末尾加），修复把两步一起去掉，**净值仍是 0**，与那张表的 896 MB → 896 MB 逐字一致。

**范围依据（为什么一个纯 bug 修复算本模块的活）**：政策是「特性/优化/重构，纯安全修复排除」。
本批修的是**本模块自己移植的那段载荷**的正确形式 —— 上游对 `d38fab605c667` 的后续修复是这个特性的组成部分，
不搬就等于持续交付一个已知会下溢计数器、并在写回槽上丢掉元数据的版本。同类先例：Batch 23（就地修 Batch 17 的
配置门缺陷）、v0.30.1（修 Batch 14 的边界覆盖）。它**不是** 5.15 子级的例行回移（5.15 线根本没有这个特性），
也不动任何对外接口或 KMI。

### 2. 落地明细（core 38 → 39 组，新建文件）

| 组 | 文件 | 内容 |
|---|---|---|
| `zram_wb_slot_preserve` | `scripts/batch32_core_zram_wb_slot_preserve.py`（新）、`drivers/block/zram/zram_drv.c` | 3 步全 required：① 丢掉 save/restore 需要的三个局部量（`size`/`prio`/`huge`）② 完成路径改成 open-coded 释放（清 `ZRAM_IDLE`、`ZRAM_HUGE` 时减 `huge_pages`、`compr_data_size` 减 `obj_size`、`zs_free(mem_pool, zram_get_handle(...))`、清 `ZRAM_UNDER_WB`、置 `ZRAM_WB` + element=blk_idx），并删掉回填与 `pages_stored` 的加 ③ `zram_free_page()` 的 huge 块加 `ZRAM_WB` 守卫 |

**为什么是独立小组而不是改 Batch 17 的文本**（`docs/group_recipe.md` trap 5）：本组改写的
`zram_writeback_complete()` 是 `zram_writeback_batching` **生成**的，同批还要改
`zram_free_page()` 的 huge 块（那段文本 pristine 与 `zram_recompression` 改写后逐字相同，所以
两种形状都能落）。按 trap 5 的解法，前一个组必须对自己的载荷做探针短路
（`zram_account_writeback_submit()`，无基线自带）—— 这一步是本批加的，没有它第二遍会因为
自己的替换块已不在文件里而退化成 `blocked_by_shape`，而那是 `step_audit.py` 的**第二遍**断言才
看得见的失败。本模块又一例「改写别的组生成文本」的组：Batch 21（`psi_cgroup_pressure_switch` 改 `psi_irq_tracking` 追加的走查）是这条陷阱的发现者，Batch 24（`zram_recompress_max_pages`）把探针做成机制，本批沿用。

### 3. 为什么不是逐字 copy

ACK 形态用的是 ACK 自己的 slot API（`req->pps->index`、`zram->compressed_wb`、
`zram_set_handle`、`slot_free()`），本模块的写回是 v6.19 系列**重锚到 5.15 自己的
`ZRAM_UNDER_WB`/`ZRAM_IDLE` 协议**上的，多一段「bio 期间槽是否被改过」的复检和一个
`ZRAM_UNDER_WB` 清理，所以按自己的名字改写（`req->index`、`zram->wb_compressed`、
`zram_set_element`），释放的是 5.15 的 `zram_free_page()` 而不是某个 `slot_free()`。

上游把守卫插在 `clear_slot_flag(ZRAM_HUGE)` **之前**，本模块插在它**之后**（贴着 5.15 原行，
`ZRAM_HUGE` 与 `ZRAM_WB` 是同一个 `flags` 字里相互独立的位，顺序无影响），改动面因此最小。

### 4. 明确没做 / 不主张

- **不做真机验证**：判别它需要在 `compressed_writeback=1` 下写回 huge 槽、再释放它们，并读
  `huge_pages`（或看它下溢）。本轮没有跑这条序列，所以本批**不主张**任何设备侧结论；
  连同下面的构建闸门一起，留作后续可选验证。
- **不主张性能**：这是账目与元数据正确性修复，没有吞吐/延迟含义。
- `config_gate_audit` **未跑**：它需要一次构建真实产出的 `.config`，按 AGENTS.md 属发布期闸门。
  已静态核对：新增行中求值的部分全部落在既有 `#ifdef CONFIG_ZRAM_WRITEBACK` 内，`zram_free_page()`
  那一半（无门）只用无门符号（`ZRAM_WB`、`stats.huge_pages`），且本组用到的每个符号在同文件内
  都已有其它调用点（无新依赖）。

### 5. 验证

| 层级 | 检查 | 结果 |
|---|---|---|
| 语法 | `python3 -m py_compile scripts/*.py tests/*.py`、`bash -n setup.sh scripts/*.sh tests/*.sh tools/*.sh ksu/*/*.sh` | 通过 |
| 单测 | `python3 tests/stable_5_15_test.py`（新增 `test_batch32_zram_wb_slot_preserve`，23 条断言） | 全过 |
| 结构 | `tests/step_audit.py` × 5.15.167/.178/.194/.216 | 四棵树全过（core 202/203/194/194 步，第二遍逐字节一致） |
| 内容 | `tests/implementation_audit.py` × 四棵树 | 全过（新增 REQUIRED_CONTENT / REQUIRED_ABSENT / REQUIRED_IN_FUNCTION 三处，`zram_writeback_complete` 按**函数切片**断言：释放不再走 `zram_free_page()`、回填与 `pages_stored` 增量为 0 处） |
| 端到端 | `bash tests/smoke.sh` × 167/178/194/216 | 通过（pass1 core 39 applied，pass2 39 already_present），回滚逐字节一致 |
| 配置门 | `config_gate_audit.py` | **未跑**（需构建产物，见 §4） |
| 真机 | — | **未做**（见 §4） |

单测的 fixture 用的是 **Batch 17 自己生成的文本**（`_A_HELPERS_NEW`，含真实的
`zram_writeback_complete()`），不是本组 anchor 的副本，所以三步是对着「前一组真的会产出什么」
验的；`zram_free_page()` 那一半由本组 anchor 拼出，这一步由 `step_audit.py` 在四棵真树上补足。

### 6. 审计基线

`GROUP_COUNTS` core **38 → 39**；`PRE_APPLIED`/`KNOWN_DEBT` 不变（本组在四档基线上都
`applied`）。`module.conf` 0.33.0 → **0.34.0**。来源补丁：mainline 的
`research/upstream-zram/patches/b0377ee80429.patch` **本批之前就已在仓库里**（本批只把它读进来，
文件未改）；新增的是 ACK 形态 `research/upstream-zram/patches/37b72d525502.patch` 与两份提交
元数据 `research/zram_cwb/c_b0377ee.json` / `research/zram_cwb/c_37b72d_ack.json`。

<a id="batch-31"></a>

## Batch 31(v0.33.0)

起因是一次核查：**6.18 的 `143937ca51cc` 要不要 backport**。结论是「不是必须，但够格」，本批把它
落成一个最小的 core 组。`module.conf` 0.32.0 → **0.33.0**，`GROUP_COUNTS` core **37 → 38**
（本批与 Batch 30 同一天从各自的 PR 落地，两批都动了 core 计数：Batch 30 的
`readahead_mmap_miss_race` 先取走 0.32.0 与 37，本批合并 main 后顺延为 0.33.0 与 38）。

### 1. 候选溯源：上游 5.15.y 自己已经收过它

`143937ca51cc`（`arm64, mm: avoid always making PTE dirty in pte_mkwrite()`，Huang Ying，
Catalin Marinas 合入，v6.18）把 `pte_mkwrite_novma()` 里的无条件清 `PTE_RDONLY` 改成**只在
PTE 已经是 software-dirty 时清**，于是一个页可以「可写且干净」。关键的两条核对结果：

- **上游 5.15.y 已 backport**：stable 提交 `8a2375b0e9b8`，落在 **v5.15.196**（`.195` 仍是旧
  形态，`.196` 起是新形态，按 tag 逐个取文件核对）；AOSP `android13-5.15-lts`（SUBLEVEL 216）
  已带上，而三条发布基线 167/178/194 都还是旧形态。
- 所以**目标形态必须取 5.15.y 的形态**：5.15 里这个 helper 叫 `pte_mkwrite()`，没有
  `pte_mkwrite_novma()`（那是 v6.6 的改名 `2f0584f3f4bd` 才引入的名字，是 vma-aware
  `pte_mkwrite()` 三步计划的第一步，本身「No functional change」）。照抄 mainline 的 hunk 在四档
  基线上**一处锚点也匹配不上**。

### 2. 这个缺陷在 5.15 上为什么是真的（而不是照抄 commit message）

arm64 的 `PAGE_SHARED` 是**默认干净**的，`pgtable-prot.h` 的原话：
"shared+writable pages are clean by default, hence PTE_RDONLY|PTE_WRITE"。因此「清掉
`PTE_RDONLY`」**正是**把一个页标成 hardware dirty 的动作
（`pte_hw_dirty(pte) == pte_write(pte) && !(pte_val(pte) & PTE_RDONLY)`）：任何把**干净** PTE
改成可写的调用点，都会把一个没人写过的页报成脏页；而 `try_to_unmap()` 在回收时读 `pte_dirty()`
并 `set_page_dirty()`，于是这个页被写回去（本机是写进 zram）。

但**必须逐调用点核过**才算数，因为提交动机里那条在 5.15 不存在：

| 5.15 上真实存在 | 说明 |
|---|---|
| `remove_migration_pte()` | `mk_pte(new, vma->vm_page_prot)` 出来的是 `PAGE_SHARED`（`PTE_RDONLY|PTE_WRITE`），`PTE_DIRTY` 未置位，`maybe_mkwrite()` 一调就把干净页标脏 |
| `do_numa_page()` | 同一形态（`pte_modify()` 之后按 `was_writable` 补 `pte_mkwrite()`） |
| userfaultfd | `mfill_atomic_pte()` 同族 |

| 5.15 上**不存在** | 说明 |
|---|---|
| `do_swap_page()`「读缺页把独占页映射成可写且干净」 | 5.15 只在 `FAULT_FLAG_WRITE && reuse_swap_page()` 分支写 `maybe_mkwrite(pte_mkdirty(pte), vma)`，可写与脏**永远成对**（`mm/memory.c:3909`） |

**价值边界（写在最前面，别误读为普遍收益）**：commit message 里的 23.9% 是「arm64 服务器 +
磁盘 swap + redis 只读负载 + 工作集大于内存」量出来的。本机是 zram swap、且 writeback 在
本机基本不会被触发（见 Batch 17 §10），因此本批**只主张「少标脏」这一定性结论，不主张提速，
也没有做 A/B**。

### 3. 落地

单文件单步（`arch/arm64/include/asm/pgtable.h`，即 `pte_mkwrite()` 整个函数体）：

```c
 	pte = set_pte_bit(pte, __pgprot(PTE_WRITE));
-	pte = clear_pte_bit(pte, __pgprot(PTE_RDONLY));
+	if (pte_sw_dirty(pte))
+		pte = clear_pte_bit(pte, __pgprot(PTE_RDONLY));
```

- **上游形态改写，不加 marker**：目标形态本身就是幂等探针。不这么做的话，`.216` 上会先
  匹配不到 `new`、再匹配不到 `old`，直接退化成 `blocked_by_shape` —— 而不是 `already_present`。
  同理 `REQUIRED_CONTENT` 只钉带 guard 的那两行（裸 `pte_sw_dirty(pte))` 在 pristine 的
  `pte_modify()` 里本来就有，钉不住东西），`REQUIRED_ABSENT` 钉旧的两行仍在不在。
- 不做 `hard=True`：shape 不认识时按政策**降级报告**，不 abort 整条构建。

### 4. 验证

四档基线干跑（`scripts/abk_stable_core.py --dry-run`）+ 四道门禁：

| 基线 | `arm64_pte_mkwrite_clean` | core 首趟总计 |
|---|---|---|
| 167 | `applied` | 38 applied |
| 178 | `applied` | 38 applied |
| 194 | `applied` | 35 applied + 3 present |
| 216 | `already_present` | 31 applied + 7 present |

（合并 Batch 30 后重测；相较本批单独落地的 37/37/34+3/30+7 各多一组，就是 Batch 30 的
`readahead_mmap_miss_race`。）

`tests/sublevel_matrix.py` 的 `PRE_APPLIED["216"]` 因此多一条（5.15.196 在滚动分支上已经过去），
`docs/porting_policy.md` 的基线表**按本次实测重刷**（原先 core/perf 两列都落后于 registry 好几个
批次，顺带纠正 perf 列）。

这个组是**本模块第一个 `arch/arm64` C 落点**（此前只碰 `arch/arm64/configs/gki_defconfig`），
所以 fixture 三处同步新增，缺一处就会出现「组跑到不存在的文件上、报成形状问题」的假故障：

- `tests/fetch_sublevel_tree.sh` `FETCH_FILES`（参考树，四档已重取该文件）；
- `tests/step_audit.py` `AUDIT_FILES`（`check_fixture_coverage()` 会强制这条）；
- `tests/smoke.sh` `SMOKE_FILES`。

KMI 无影响：inline helper 内部两行，不增删任何导出结构成员、不新增符号。

### 5. 边界

- 不 port mainline 侧的名字（`pte_mkwrite_novma()`）与 6.3 的 vma-aware 拆分 —— 5.15 的形状不
  支持，且那属于「为改而改」。
- 不碰 `pte_modify()` / `ptep_set_wrprotect()`：它们在 5.15 已经自己处理 hw-dirty 的搬移
  （`pte_modify()` 尾部的 "if we end up clearing hw dirtiness for a sw-dirty PTE, set hardware
  dirtiness again"），本组与它们正交。
<a id="batch-30"></a>

## Batch 30(v0.32.0)

起因：候选问题「6.18 的 `e338d8353154` 要不要 backport」。逐条查证后落地**一组**：
`readahead_mmap_miss_race`。`module.conf` 0.31.1 → **0.32.0**，`GROUP_COUNTS` core **36 → 37**。
本批**不在**「九项优化」清单内（见 [交付日志总览](#overview-nine)）——它是 mm/readahead 启发式的
一次上游对齐；政策上属「优化/行为修正」而非 security-only，故在范围内。

### 1. 来源与判定：为什么搬

上游 `e338d8353154`《mm: readahead: improve mmap_miss heuristic for concurrent faults》
（Roman Gushchin，author 2025-08-15；GitHub API 上 committer 是 akpm、committer date
2025-09-13T23:55:04Z，即它进入 mm-stable 的时间点 ⇒ **v6.18** —— `.patch` 本身只带 author
日期与 `Signed-off-by`，合入日期取自 API，记在这里免得日后被当成无来源的数字）。
hunk 只有一处、11+/3−：`do_async_mmap_readahead()` 里那句 `--ra->mmap_miss` 加
`likely(!folio_test_locked(folio))` 守卫。

问题本身：多个线程同时 fault 同一个 page 时，**每一个**都会为**这一个** page 递减
`ra->mmap_miss`（per-file 计数器），于是它相对 `do_sync_mmap_readahead()` 的递增侧**长期偏低**，
而「这个文件是随机访问、别再预读」的判据（`mmap_miss > MMAP_LOTSAMISS`）就再也不触发 ——
文件页正在被逐出/重新 fault 的内存压力下，mmap read-around 仍然开着。上游给的是 Google 生产
（数十万台、数周）的观测：长期卡在 reclaim 循环里的容器数降 10–20×，全 fleet 直接回收的 CPU
明显下降，无回归。

三条「必须手动搬」的证据：

| 判定 | 证据 |
|---|---|
| 四档基线全无 | 167/178/194/216 的 `do_async_mmap_readahead()` 都是裸的三行递减；`.216`（android13-5.15-lts）也没有 |
| 不会随 sublevel 自己来 | 提交既无 `Fixes:` 也无 `Cc: stable` ⇒ 5.15.y 未回收，只有手动一条路 |
| 本模块从未覆盖 | registry 里没有任何组碰过 `mm/filemap.c`，也不含 `mmap_miss` 字样；Batch 9-1 `dynamic_readahead_lowmem` 只改 `mm/readahead.c` + `mm/Kconfig`（它的 read-around 挂点在 `do_sync_mmap_readahead`，与本处不同函数），无锚点冲突、无陷阱 5 风险 |

证据工件落盘在 `research/readahead_618/`：`e338d8353154.patch`（本次搬的）、
`eb4c458a9803.patch` / `2f5e0477276b.patch`（§3 判掉的后续笔）、`filemap_master.c`（master 现状，
用来确认上游后续形态）。

### 2. 落地：一组一步（upstream-shape，无 marker）

| 文件 | 改动 |
|---|---|
| `mm/filemap.c` | `do_async_mmap_readahead()`：`mmap_miss` 递减整块移进 `if (likely(!PageLocked(page))) { ... }`，注释逐字保留（`folio`→`page`），`if (PageReadahead(page))` 仍在其后 |

- **5.15 形态差异只有 folio→page**：`folio_test_locked()` → `PageLocked()`；其余与上游逐 hunk 一致。
  属**上游形态改写**，故**不加** ABK marker —— 将来哪条基线自带该 commit 时逐字节不动。
- **锚点唯一且四档通用**：锚从函数自己的 `VM_RAND_READ` 早返回起、到 `if (PageReadahead(page)) {`
  止，在 167/178/194/216 上 `count == 1`（实测）。lts 在同一函数里多一句 ACK 专有的
  `trace_android_vh_do_async_mmap_readahead(vmf, page, &skip)` 前导，锚不碰它，递减点在其后。
- **陷阱 1 检查**：`new` 不是 pristine 的子串（守卫把递减重新缩进了一级），`old` 也不是 `new` 的子串，
  故 `replace_once` 的「先查 new」语义在第二趟正确返回 `already_present`（单测钉住）。

### 3. 边界：刻意**不**搬的部分（写清楚，免得将来重议）

5.15 上动这个计数器的位置共**三处**递减 + 一处递增，本批只碰一处：

| 位置 | 本批处置 |
|---|---|
| `do_sync_mmap_readahead()`（**递增**侧） | 不动 —— 守卫正是为了恢复与它的平衡 |
| `do_async_mmap_readahead()`（并发 fault 递减） | **本批搬** |
| `filemap_map_pages()`（fault-around，把递减攒进局部变量最后写回一次） | 不碰：它是批量映射路径，不是本 commit 针对的并发 fault 路径 |
| `filemap_fault()` 的 `FAULT_FLAG_SPECULATIVE` 分支 | 不碰：上游把整条投机 fault 路径**删掉了**（master 里 `FAULT_FLAG_SPECULATIVE` 出现 0 次），所以**没有任何上游提交修它** —— 这是 5.15 私有残余，要修属本地造型决策，不是 backport |

后续上游对称系列按**决策**而非可移植性排除：`eb4c458a9803`（VM_SEQ_READ，v6.20）在 5.15 上
其实有**三处**可改（5.15 的 `do_sync_mmap_readahead()` 在递增**之前**就对 VM_SEQ_READ 早返回，
所以它要修的那种不对称在本树真实存在），`2f5e0477276b`（VM_EXEC，v6.20）则**完全无载体** ——
它长在 `exec_folio_order()` 与 VM_EXEC readahead 路径上，两样在四档基线里都不存在（实测）。
本批就是**单个** commit `e338d8353154`；对称系列会改变 VM_SEQ_READ/VM_EXEC 映射的行为，需要各自
的证据，另外立项。

### 4. 证据强度（先写明，别误读）

上游依据是 fleet 级生产观测，**没有单机 A/B**。所以本批**不主张提速**（与 Batch 28 同款口径）：
它主张的是「与上游对齐」+「消除了并发重复递减」，方向上是让计数器更忠实（该关 read-around 的文件
更早关掉），代价是极端随机访问文件少一点预取。

### 5. 门禁与 fixture 同步（三处清单这次是「两处已就位」）

`mm/filemap.c` 早已在 `tests/fetch_sublevel_tree.sh` 的 `FETCH_FILES` 与 `tests/smoke.sh` 的
`SMOKE_FILES` 里（Batch 9-1 读过它），只有 `tests/step_audit.py` 的 `AUDIT_FILES` 缺 —— 该审计第一条
就报 `touches mm/filemap.c, which is not in AUDIT_FILES`，加上即可，无需重取参考树。

本批新增的门禁：

- `tests/stable_5_15_test.py`：`test_batch30_readahead_mmap_miss_race` —— 组注册、单必需步、
  陷阱 1/2 的两条子串断言、「守卫里含递减、`PageReadahead` 在其后」、「无 folio API 漏到 5.15」、
  以及 fixture 上的 applied / 幂等 / 缺锚点降级为 `blocked_by_shape`（且不写任何文件）；
  版本钉子 `0.31.1` → `0.32.0`。
- `tests/implementation_audit.py`：`core:readahead_mmap_miss_race` 用 **`REQUIRED_IN_FUNCTION`**
  （不是整文件子串）钉 `do_async_mmap_readahead()` 本身 —— 因为 5.15 的 `filemap_fault()`
  里还有同样两行递减，整文件匹配分不出「落进了哪个函数」，而这一批的边界恰恰是「只修前者」。
- `tests/smoke.sh`：断言守卫文本存在（`if (likely(!PageLocked(page))) {`），并新增
  `mm/filemap.c` 的**回滚字节一致**校验（本组是第一个写这个文件的组，四档实测都打印了这行）。

### 6. 四档基线状态（本地审计）

| child | 167 | 178 | 194 | 216 |
|---|---|---|---|---|
| stable_backport_core (37) | applied 37 | applied 37 | applied 34 / already 3 | applied 31 / already 6 |
| stable_perf_backport (23) | applied 23 | applied 22 / already 1 | applied 20 / already 3 | applied 15 / already 8 |
| stable_display_fix (1) | already 1 | already 1 | applied 1 | applied 1 |

`step_audit` / `implementation_audit` / `smoke.sh`（两遍幂等 + 回滚字节一致）四档全部通过；
本批不新增任何 CONFIG 门，故 `config_gate_audit` 不受影响（它需要构建产物，由 CI 运行覆盖编译面）。

### 7. 编译门禁（ABK CI run 35058941428，success）

推送到 `origin/main`（`61fd88f`）后用 ABK CI 复跑完整构建（`kernel-custom.yml`，android13-5.15-lts，
`custom_external_modules` 与参考 run 34891009037 逐字相同），结论 **success**，22 分钟。

**先证「模块真的在跑」，再谈结果**：run 页面上不会出现外部模块（两次 run 的页面都一样），
模块的唯一痕迹在 build job 日志里。本 run 的日志逐条对上：

```
克隆自定义外部模块 #5 (after_patch/module_set_child): https://github.com/fanziyun/ABK_5.15_BACKPORT
克隆自定义外部模块 #6 (after_patch/module_set_child): https://github.com/fanziyun/ABK_5.15_BACKPORT
克隆自定义外部模块 #7 (after_patch/module_set_child): https://github.com/fanziyun/ABK_5.15_BACKPORT
  head_sha: 61fd88fa9787da614cca13f8d4fdc37098bf3eed      <- 本批提交
  branch: main
执行自定义外部模块 [after_patch] https://github.com/fanziyun/ABK_5.15_BACKPORT   ×3
[ABK stable_515_backport] stable_backport_core/readahead_mmap_miss_race: applied
[ABK stable_515_backport] stable_backport_core: {"already_present": 6, "applied": 31}
[ABK stable_515_backport] stable_perf_backport: {"already_present": 8, "applied": 15}
[ABK stable_515_backport] stable_display_fix: {"applied": 1}
[ABK module] injected abk-ksu-modules/abk_runtime_tunables.zip and the installer block into .../AnyKernel3/anykernel.sh
```

- 三档状态与本地 `.216` 审计**逐条一致**（core 6/31、perf 8/15、display applied 1），共 64 行报告；
- companion 也真的进了产物：`abk-ksu-modules/abk_runtime_tunables.zip` + 安装块被写进 AnyKernel3 的
  `anykernel.sh`（产物 `None_kernel-android13-5.15-X`，80.7 MB）；
- 全日志 ` error:` / `no member named` 命中 **0** 条 —— `PageLocked(page)` 这一笔在真实编译里过了。

一次真机/CI 侧的经验也记在这里：workflow_dispatch 的 run 页面**不显示**输入与外部模块，日志在
job 结束前也下载不到（`actions/jobs/<id>/logs` 一直 404），所以「绿了」本身**不能**当作「模块跑过」
的证据 —— 要落到日志里的 `head_sha` 与 `[ABK stable_515_backport]` 那几行才算数。

<a id="batch-29"></a>

## Batch 29(companion v0.12.0)

起因是 2026-09-16 的一次真机检查：`action.sh status` 报 `proactive reclaim not running`，而
2026-09-13 的检查已把它定性为「配置态、非故障」。本批把那个结论往下压了一层 —— **不只是配置态：
即使把 `cfr.enable` 打开，这台设备上它也不会回收一个字节。**

### 1. 「必然落空」是什么：工具的发现深度与这台 ROM 的组布局对不上

`cached_freeze_reclaim.sh` 的 `discover_groups()` 只扫 `$root` 与 `$root/apps` 两层，从不下降。
这台 ROM 的三层事实：

- `/dev/memcg/apps/` **没有子组**（v1 的 `apps` 是叶子，246 MiB）；
- `/sys/fs/cgroup/apps/uid_*` 存在，但 v2 这一层没有 `memory.reclaim`（内存控制器在 v1）；
- 真正的 per-UID 组：**87 个，全在 `/dev/memcg/mimd/uid_*`** —— 比默认根深一层。

于是默认根下可发现的组是 0 个：`CFR_ONE_SHOT` 每次都返回 1，监督器每分钟记一条
`found no reclaimable group`。不是挂死，也不是权限问题（`refused=` 在复跑中为 3/8/0/0，是组在
枚举与读取之间生灭的竞态，`dmesg` 里没有任何 `cgroup.pressure` 相关 avc）——**是发现路径够不到**。
同一次检查还纠正了 README 里一句旧话：这台 ROM「没有 `uid_*`」只在一层深度上成立。

### 2. 为什么不能只是「把 `mimd` 加进根里」

`mimd/uid_*` 是 **per-UID 树，不是 cached-app 树**。实测 88 个组里有前台应用
（`com.miui.home` uid_10154，以及当时的 pixiv uid_10321），而无差别 sweep 会对每个发现的组写
`memory.reclaim` —— 对前台应用就是把它的工作集换出去、下次触碰再换回来。AOSP 的
CachedAppOptimizer 正是为此只回收 cached 应用。

所以「够得到」与「限得住」是**同一个改动**，拆开做没有意义。

### 3. 改动

工具（`tools/cached_freeze_reclaim.sh`，模块经 `embed.conf` 逐字打进 `bin/`）：

| 新增 | 语义 |
|---|---|
| `--cgroup-root` ×N | 已存在；额外根**追加**到两个内置根之后，不是替换 |
| `--frozen-only` | 只保留平台**当前冻结着**的组；组自带 `cgroup.freeze`/`freezer.state` 时自答 |
| `--freezer-root PATH` | 组两个 freezer 节点都**没有**时（本机 v1 内存组即如此）按**组名**桥接到会冻结的那棵树：v1 的 `mimd/uid_N` 是否冻结 = v2 的 `apps/uid_N/pid_*/cgroup.freeze` 是否有 `1` |
| `--cached-only` | 只保留**每个任务**都被平台判为缓存应用的组：`oom_score_adj >= 900`（AOSP 的 `CACHED_APP_MIN_ADJ`），任何用户看得见的进程都到不了这一档 |

桥接的根与 `--cgroup-root` **同形**（给根，不给根下的 `apps/`），且**只认 `uid_*`**：命名组没有
可问的对应物，猜一个正是这个工具一直拒绝做的「擅自走进没人要的厂商组」。`--list` 在
`--frozen-only` 下把排除掉的组点名打成 `(not frozen)` —— 「不碰它」必须与「没看见它」可区分，
这正是 `--list` 存在的理由。顺带把 `usage()` 的 `sed -n '2,53p'` 改成「从 shebang 到第一行代码」，
往手册里加一行不会再静默截断 help。

companion（`ksu/abk_runtime_tunables`）：新增 `cfr.cgroup_root` / `cfr.frozen_only` /
`cfr.freezer_root` 三个键（`abk_known_keys` + 出厂 `tunables.conf` 注释），监督器拼进 argv；
**`cfr.frozen_only=0` 时 `cfr.freezer_root` 被丢掉**而不是原样传下去 —— 否则日志行会宣称一个
sweep 并没有施加的保护。出厂默认仍是 `cfr.enable=0`，态度不变。

### 4. 真机验证（vermeer / 5.15.216 / 无线 adb / 模块 v0.10.0 状态下测工具本体）

**第一段（frozen 方案，插件还开着时）**

- `--list --cgroup-root /dev/memcg/mimd --frozen-only --freezer-root /sys/fs/cgroup`
  → 选中 **7** 个组、排除 **81** 个（前台 `com.miui.home` uid_10154 在被排除之列）。
- 有界真回收（`--quota-mb 16`）：`cfr_reclaim_attempts` 1 → 12，`cfr_reclaim_requested`
  8 192 → 28 163，`cfr_reclaim_reclaimed` **8 349 → 35 480 页**。
- 单组对照（改动前做的）：对已冻结的 `mimd/uid_10194` 回收 32 MiB，
  `usage_in_bytes` 866 934 784 → 832 737 280，三个计数器同步增长 —— graft、工具、内核链路全通。

**第二段（重启关掉插件后，本批真正的结论）**

后续核查：先前那 9 个 v2 冻结 pid 不是平台行为，是外装的一个 LSPosed 插件。重启关掉后实测，
冻结档并没有归零，而是**大大收窄**——这比「平台不冻结」更值得记：

| 采样 | 冻结 pid 数 |
|---|---|
| 开机后 2–6 分钟（6 次采样） | **0** |
| 开机后 17 分钟起，连续 7 分钟（每分钟一次） | **1**，且 7 次都是同一个 |

唯一被冻结的是 `id.gms.unstable`（uid 10259，`oom_score_adj=945`）——**平台自己的
CachedAppOptimizer 在正常工作**，只是它只park 真正进了缓存档的进程，而且要有延迟；那个插件则连
`adj=201/410`（可感知档）的应用一起冻，那不是平台会做的事。`device_config get cached_apps_freezer`
在本机返回 `device_default` / `Bad arguments` 两种结果，不足为凭，实测才是准的。

同一时刻两个过滤器的选择面：

| 过滤器 | 选中组数 |
|---|---|
| `--frozen-only --freezer-root /sys/fs/cgroup` | **1**（uid_10259，156 MiB） |
| `--cached-only` | **14** |

即 frozen 是 cached 的**真子集**，且要等平台先动手；cached 在第一趟就正确。两者都保留：frozen 是更强的
承诺（冻结进程**不可能**把页换回来），cached 是更宽的覆盖。`--list` 在有 `--cached-only` 时对 75 个组
选中 **12–14** 个、其余点名排除；有界回收（`--quota-mb 16`）把 `cfr_reclaim_reclaimed` 从 **0 推到
29 448 页**。

**安全对照（本批最关键的一次测量）**：两个含可见进程的组在一次 sweep 前后只变了 **0.2% / 0.7%**
（`uid_10142`：107 438 080 → 107 192 320，组内最小 adj **0**；`uid_10205`：91 746 304 → 91 082 752，
min adj 100）—— 是运行时噪声，不是回收；若被回收，每组最多会掉 16 MiB（当时的 quota）。
两者在 `--list` 里都标为 `(not fully cached)`。

「必然落空」到此不再成立：默认仍然关闭，但**打开的时候它真的会回收**，且只回收平台自己判定
已缓存的应用。本机（无插件）用：

```
cfr.enable=1
cfr.cgroup_root=/dev/memcg/mimd
cfr.cached_only=1
```

### 5. 单测

守护进程夹具新增 13 项。frozen 侧 5 项：v2 自答的冻结/非冻结分组、`--list` 点名被排除的组、
v1→v2 的组名桥接、桥接对命名组拒绝猜测、以及「没有 `--frozen-only` 时同一棵树仍被整棵扫」这条
反向断言（flag 是选择，不是新默认）。cached 侧 6 项：满档组被回收、含一个可见任务的组被放过、
无任务组被放过、差 1 分（899）的组被放过、`--list` 三种排除原因各点一次名、以及两个 filter 的
合取；另 2 项钉住「阈值就是 AOSP 的 900」与「中途退出的任务不能把整趟 sweep 带崩」
（`cmd || true` 那处，`set -e` 下赋值会继承失败替换的状态）。夹具用 `CFR_PROC_ROOT` 把 rank
查询指向假树 —— 否则测的是宿主自己的 `/proc`。

模块侧新增 10 项：四个键的注册与出厂赋值、监督器三段拼装、`--cached-only` 的接线、
「没有 filter 就丢掉 freezer root」、以及工具手册确实写了两个 filter 和 `oom_score_adj`。
全套 `tests/stable_5_15_test.py` 通过。

<a id="v0-30-1"></a>

## v0.30.1（zram writeback 崩溃修复）+ companion v0.10.0

### 1. 起因：驱动 `writeback` 节点把内核打挂

2026-09-15 在 vermeer（5.15.216，batch17 构建）上，向
`/sys/block/zram0/writeback` 写入 `page_index=0` 之后又写 `page_index=1`，内核 panic 并重启
（黑屏，uptime 15748s）。pstore 是空的、mtdoops 的 `oops` 分区也没记这一条（环里最新是当天
00:46），backtrace 从 **rawdump minidump** 的 `md_kmsg` 里取出：

    Unable to handle kernel paging request at virtual address ffffffc05e6e5008
      ESR = 0x96000007   EC = 0x25: DABT (current EL)   FSC = 0x07: level 3 translation fault
    lr : writeback_store+0x36c/0x9a4
    Call trace:  zram_slot_lock+0x38/0xf0  <-  writeback_store+0x36c/0x9a4
    Kernel panic - not syncing: Oops: Fatal exception

### 2. 根因：Batch 14 的 `zram_writeback_bounds` 覆盖了 PAGE 模式的边界

`894913e2d35c` 这个 step 把 `nr_pages` 的推导挪到 mode 解析**之后**，而且是无条件的：

    else {                                  /* page_index=<N> 分支 */
        ...
        nr_pages = 1;                       /* 本意：只写一页 */
    }
    down_read(&zram->init_lock);
    ...
    nr_pages = zram->disksize >> PAGE_SHIFT;   /* ← 把上面的 1 覆盖掉 */
    if (index >= nr_pages) { ret = -EINVAL; goto release_init_lock; }

而 sweep 循环把 `nr_pages` 当**次数**用，不是 `index` 的上界：

    for (; nr_pages != 0; index++, nr_pages--) { ... zram_slot_lock(zram, index); ... }

于是 `page_index=N` 从 N 起跑 `nr_pages` 次，index 最大到 **N + nr_pages − 1**：

| 命令 | index 最大值 | 结果 |
|---|---|---|
| `page_index=0` | 4194303（最后一个合法槽） | 不炸，但静默扫全盘：`bd_stat` → `1261978 66144 1312914`（约 5 GiB 写入后备设备） |
| `page_index=1` | **4194304（越界一个）** | panic |

`CONFIG_ZRAM_TRACK_ENTRY_ACTIME=y` 下 `struct zram_table_entry` 是 24 字节，
`&zram->table[4194304].flags` = base + 4194304×24 + 8 = base + 100663304，正好越过 kvcalloc
出来的 100663296 字节 → 三级页表翻译失败。寄存器 `x1 = 0x400000 = 4194304`（`index`）与
fault 地址尾数 `008`（`.flags` 偏移）都对得上。

上界检查拦不住，因为它只校验**起始** index。上游 5.15 安全纯粹因为 `nr_pages = 1` 活了下来
—— 那正是 `page_index` 模式存在的意义。

### 3. 修复

`_B_POSTLOCK_NEW` 在范围检查之后恢复 PAGE 模式的单次边界：

    if (mode == PAGE_WRITEBACK)
        nr_pages = 1;

边界仍在读锁下推导（原 step 的意图不变），`idle`/`huge` 两种模式从 index 0 起跑，本来就在
范围内。

### 4. 同一批的 companion v0.10.0

- **writeback 触发器**：内核只在用户态要求时才搬页（先标 `idle`，再写 `writeback`），而这台
  ROM 上没有任何东西要求（`vendor.zram.disable=1`、`init.svc.mmd_setup=stopped`），所以
  `zram.writeback=auto` 只挂设备、`bd_stat` 恒为 `0 0 0`。新增 `zram.writeback.trigger`
  （`off` 默认 / `huge` / `idle`）、`budget_mb`（每趟预算，写前重置，并按后备设备大小夹取）、
  `interval_sec`（默认一天）、`idle_age_sec`。**故意不使用 `page_index=`**，因为上面那个缺陷
  会让它扫全盘、且在 N≥1 时 panic。
- **第二条 SELinux 规则**：`allow kernel extm_data_file file { read write }`。原规则只覆盖
  `zram_data_file`，而本机真正在用的后备文件是 `/data/extm/extm_file`，标签是
  `extm_data_file` —— 只带第一条规则的构建在这台机器上匹配不到任何文件，每页仍然 -EIO。

### 5. 离线验证

- `tests/step_audit.py` 在 `abk515_ref_167` 与 `abk515_ref_194` 上全绿（59 groups、二次幂等）。
- `tests/stable_5_15_test.py` 新增 5 条断言覆盖 writeback 触发器的 off/huge/idle/夹取/拒绝
  未知模式，并更新 sepolicy 规则形状（两条，仍逐条最小权限）。

### 6. 真机验证（2026-09-15，刷入修复后的内核）

**判别测试本身要先立住。** 修复后 `uname -r` 仍是 `5.15.216-android13-8-g5bfe2b8c1439`
—— 与修复**前**逐字相同（模板 commit 没变），所以版本串证明不了刷进去的是哪份构建，只能靠
行为判别。

`page_index=0` 正好是这个判别器：无补丁时它从 index 0 扫完全部 4194304 个槽位，有补丁时只
走一次迭代；而索引 0 在**两种**情况下都不越界（它恰好停在最后一个合法槽），所以这个测试既
有分辨力又不会把机器打挂。用一个内部对照把计时里混着的进程启动开销减掉 —— 越界的
`page_index=4194304` 会走完解析和加锁、在范围检查处返回 `-EINVAL`，**不进循环**：

| zram 状态 | 对照（越界，不进循环） | 测试（索引 0，进循环） |
|---|---|---|
| 近乎空（1 页） | 30 次写入 24 ms | 30 次写入 17 ms |
| 10 万 huge 页 | — | 7 ms，`bd_writes` 不变 |

测试**不比对照慢** ⇒ 循环没有跑 4194304 次；若无补丁，30 次就是 1.26 亿次迭代，必然秒级。
带数据那一条更直接：zram 里有 102,231 个 huge 页时执行 `page_index=0`，`bd_stat` `1 0 1` →
`1 0 1`，**一页没动**；无补丁时这里会把十万个合格页全部写回、`huge_pages` 归零。

`huge` 全量扫描（一次调用）—— 每个计数器逐项自洽：

| 计数 | 前 | 后 | 校验 |
|---|---|---|---|
| `huge_pages` | 207,973 | 0 | 全部搬走 |
| `bd_writes` | 1 | 207,974 | +207,973 个 bio |
| `bd_count` | 1 | 207,974 | 后备设备上的活块 |
| `compr_data_size` | 870 MB | 18.6 MB | zsmalloc 对象释放 |
| `writeback_limit` | 2,752,511 | 2,544,538 | 差值 **207,973**，与块数逐块对上 |
| `pages_stored` | 896 MB | 896 MB | 不变：页仍算"存在 zram"，只是数据在后备设备上 |

1.84 s 搬完 832 MB（约 452 MB/s）。`pages_stored` 不减不是账目错误 —— `zram_free_page`
只在 `ZRAM_WB` 分支走 `goto out` 才减，写回后的槽被标 `ZRAM_WB` 且元素换成块号，页从
shmem 视角看仍然"被换出"。

companion `abk_zram_writeback_sweep`（source 模块脚本后单独调用）：

- `trigger=huge, budget_mb=4096` → rc=0，`bd_writes` +347,524。
- `trigger=idle, budget_mb=1024, idle_age_sec=60` → `idle` 节点接受了 60 s 年龄，`bd_writes`
  +**262,144**，正好等于预算 262,144 块 ⇒ 这是预算限制而非内容限制，说明写前重置
  `writeback_limit` 那一步生效了。
- 日志落在 `state/abk_runtime_tunables.log`。

**读回正确性用正反对照**（两个随机文件写进 tmpfs，再用零页压力挤进 zram；零页在 zram 里是
`ZRAM_SAME`，`huge` 扫描会跳过，所以被搬动的只可能是目标文件）：

- 负对照：读只存在于 zram 的 f1 → `bd_reads` 增量 **0**（普通 zram 读不碰后备设备）。
- 正对照：写回后读 f2（256 MB）→ `bd_reads` 增量 **49,645**，整个文件 md5 与 ext4 上的参照
  **逐字节一致**；同期 `bd_count` 60,447 → 11,027，即页换回时块被释放。

删除写回过的页会释放后备块：清掉 5.6 GB 测试负载后 `bd_count` 555,690 → 8,245，`bd_writes`
累计值不变。

全程无 panic、无 BUG/Oops，`dmesg` 干净。

### 7. companion 修复：预算用满时的一条假 WARN

真机日志暴露出来的（离线断言覆盖不到，因为 `abk_write` 是通用 helper）：

    21:53:23 WARN write failed: /sys/block/zram0/writeback <- idle
    21:53:23 INFO writeback sweep mode=idle budget=262144 blocks: bd_stat 9050 … -> 271194 … (rc=1)

那趟扫描明明搬了 262,144 页（1 GiB），却先打出一条"写入失败"。原因是预算耗尽时
`writeback_store` 以 `-EIO` 跳出循环（活已经干完），sysfs 写入因此返回错误，而 `abk_write`
把这个返回值当失败报了出来。**只要扫描把预算用满就会触发，而预算用满恰恰是常态**（默认
256 MiB 预算下基本都是），所以模块日志每趟都会出现这条误导性警告。

改法：`writeback` 那一写不再走 `abk_write`，直接写并保留 rc；分类逻辑不变 —— 仍是
`rc≠0` **且** `bd_stat` 未动才算真失败，所以"哨兵规则缺失"和"生物 IO 错误"仍然报得出来。


<a id="batch-28"></a>

## Batch 28(v0.31.0 → v0.31.1)

起因是一次 **EEVDF 现代版本差异审计**：不再问「EEVDF 有没有」，而问「5.15 上这套 EEVDF
比 Linux 6.6 → 7.3 还缺什么」。审计原文 845 行，落在
[`docs/survey_eevdf_gap.md`](docs/survey_eevdf_gap.md)，逐候选给出 commit / 上游版本 /
5.15 是否已有等价物 / 缺失位置 / 依赖 / 可独立回移性 / 难度 / 对 8 Gen 2 与 Android
的收益。本批落地其 **S 与 A 两级**。

### 1. 审计的主要发现：Batch 15 收编的那套不是上游 EEVDF 的数据结构

Batch 15 的 graft 是**扫描式重建**，它自己就写明了：选择器保留旧 rb-tree 排序、靠扫描
重新推导 EEVDF 量，因为 5.15 没有 augmented cfs_rq。后果具体到代价：

- `abk_pick_eevdf()` 对**每一个节点**调用 `abk_eevdf_refresh_deadline()`；
- 而该函数每次要走 `avg_vruntime()`（**全树扫描**）与 `abk_eevdf_max_slice()`
  （**又一次全树扫描**，且每个节点再算一次 `sched_slice()`，后者还要走 cgroup 层级）。

⇒ 一次 `pick_next_entity()` 约 **O(n²)–O(n³)**，而它**每次上下文切换和每个 tick**
都会跑（`check_preempt_tick()` 也调它）；更糟的是它在**选择过程中改写**
`se->deadline` / `se->vlag` / `se->vruntime` —— 只是「问一下该跑谁」就扰动了调度器状态。

上游对此的解法是 6.6 的 `af4cf40470c2`（`cfs_rq::avg_vruntime` 累加器）加 6.8 的
`2227a957e1d5` + `ee4373dc902c`（按 deadline 排序的增强树 + O(1) 左侧快速路径）。

### 2. 落地明细（perf 22 → 23 组，registry 改的是既有文件）

三个组，都在 `scripts/batch15_perf_eevdf.py` —— **改既有文件而不是新建**，因为新建文件
再改它插入的 helper 块会踩 `docs/group_recipe.md` 的 trap 5（后置组改写前置组新增文本）。

| 组 | 文件 | 内容 |
|---|---|---|
| `sched_eevdf_pick_logic` | `kernel/sched/fair.c` | 21 步：累加器 + 重建的 helper 集 + `update_curr`/`update_min_vruntime`/`__enqueue_entity`/`__dequeue_entity`/`pick_next_entity`/`reweight_entity`/`enqueue_entity`/`dequeue_entity`/`place_entity`/`check_preempt_tick`/`set_next_entity`/`check_preempt_wakeup`/`yield_task_fair` 的改写 |
| `sched_eevdf_core_fields` | `include/linux/sched.h` | 四个 `ANDROID_KABI_USE` 槽（机制不变，槽 4 重新认领） |
| `sched_eevdf_modern_fields` | `kernel/sched/sched.h`、`kernel/sched/features.h` | 三个 `cfs_rq` 字段 + 两个开关 |

审计条目 → 落地的上游 commit：

| 审计等级 | commit | 落成什么 |
|---|---|---|
| S1 | `63304558ba5d`(v6.6) | `sched_feat(RUN_TO_PARITY)` + `abk_pick_eevdf()` 里的提前返回 + `set_next_entity()` 取的 `cfs_rq::abk_pick_deadline` 快照 |
| S2 | `147f3efaa241`(v6.6) 的 `check_preempt_wakeup()` hunk | 用 `abk_pick_eevdf(cfs_rq, se) == pse` 取代 `wakeup_gran()` 阶梯 |
| S3（部分） | `af4cf40470c2`(v6.6) + `ee4373dc902c`(v6.8) | `abk_avg_vruntime_*` 累加器、O(1) 的 `avg_vruntime()`、把 deadline 刷新搬进 `update_curr()`、只读的 O(n) 选择器 |
| A2 | `147f3efaa241` 的 yield hunk + `79104becf42b`(v6.17) | `yield_task_fair()` 的放弃 vruntime |
| A3 | `85e511df3cec`(v6.12) | `sched_feat(PREEMPT_SHORT)` + `abk_eevdf_preempt_short()` |
| A4 | `c40dd90ac045`(v6.12) | `abk_eevdf_place_entity()` 的 `initial` 分支按 `avg_vruntime()` 放置 |

**槽 4 的翻案**：Batch 16 把 `sched_entity` 槽 4 退回 `RESERVE`，理由是套件的 `u64 slice`
只写不读。Batch 28 把它**重新认领**，因为重建后的载荷真的读 `se->slice`（deadline 刷新、
yield 放弃、PREEMPT_SHORT 三处）。这一并**用尽**了 `sched_entity` 的保留槽游程 ——
上游 6.12+ 的 `min_slice` / `max_slice` / `vprot` / `sched_delayed` 四个字段没有槽可放，
这就是 delayed dequeue、slice protection、`min_slice` 传播被记为「超出边界」而不是
「暂未尝试」的**具体原因**。

### 3. 明确没做的（都写了理由，不再重议）

- `2227a957e1d5` + `b01db23d5923`(v6.8/v6.6) **按 deadline 排序的增强 rbtree**：改的是
  全树排序键，`__pick_first_entity()` 的语义对所有调用者（`update_min_vruntime()`、
  `check_preempt_tick()`）都变，还要补 5.15 没有的 `rb_add_augmented_cached()`。
  本批已消掉二次项，剩下的 O(n) → O(log n) 是**下一批**，也是审计里唯一「难度：高」的条目。
- `e8f331bcc270`(v6.6) **lag 化跨 rq 放置**：要 `enqueue_entity` + `dequeue_entity` +
  `detach_task_cfs_rq` + `attach_task_cfs_rq` + `task_fork_fair` 一起改，改一半会毁
  `vruntime`。
- `152e11f6df29`(v6.12) **delayed dequeue**：要 `se->sched_delayed`、`cfs_rq->nr_delayed`
  与 `dequeue_task()` 核心改写，且上游带着约 20 条后续修正。
- `d4ac164bde7a`(v6.12)：**不适用** —— 它修的是 `update_curr()` 侧的 preempt-short 路径，
  而本次把规则放在 `check_preempt_wakeup()` 里，那里不看 `rq->nr_running`。

### 4. 验证

| 层级 | 检查 | 结果 |
|---|---|---|
| 语法 | `python3 -m py_compile scripts/*.py tests/*.py` | 通过 |
| 单测 | `python3 tests/stable_5_15_test.py` | 全过 |
| 结构 | `tests/step_audit.py` × 5.15.167/.178/.194/.216 | 四棵树全过（perf 子模块 182/182/180/171 步，第二遍逐字节一致） |
| 内容 | `tests/implementation_audit.py` × 四棵树 | 全过 |
| 端到端 | `bash tests/smoke.sh` × .194/.216 | 通过，回滚逐字节一致 |
| 编译 | `rebuild.sh --reseed`（android13-5.15.216-lts，`CONFIG_WERROR=y`） | 无诊断；`kernel/sched/core.o` 与 `kernel/sched/fair.o` 均干净编译 |

`System.map` 里 `abk_pick_eevdf` / `abk_eevdf_preempt_short` 是真实符号，其余 helper
（`abk_avg_vruntime_add` / `abk_eevdf_refresh_deadline` / `abk_entity_key` …）被内联掉，
这是预期结果（都是 `static`/`static inline` 的薄函数）。

### 5. 真机：vermeer（红米 K70，SD 8 Gen 2）

`boot_a` 是**纯内核**分区（192 MiB，`magiskboot unpack` 报 `RAMDISK_SZ [0]`），所以流程是
「解当前 boot_a → 换进新 `Image` → repack → dd 回 boot_a」，不碰 ramdisk。刷前先
`dd` 出原 `boot_a` 存两处（设备 `/data/local/tmp/boot_a.orig` 与 PC `tmp/b27/`，
sha256 `1197110979…`）。

最终刷入的是 **`581bc3df…`** 那一次构建的 `Image`（即与仓库审计状态逐字对应的那一次），
回读 `cmp` 通过后才重启。判据链：

1. **回读逐字节一致** —— 刷写脚本只在 `cmp` 通过后才允许重启（`--reboot` 才重启），
   不匹配就 `exit 1` 不重启；
2. **运行中的内核确实是新的** —— `/proc/kallsyms` 里同时有 `abk_pick_eevdf` 与
   `abk_eevdf_preempt_short`（后者 Batch 15 没有），所以这个判据**有分辨力**；
   `uname -r` 与 `/proc/version` 两侧完全相同（localversion 与固定
   `KBUILD_BUILD_TIMESTAMP` 都不随这批变），**不能**用作判据；
3. **没有引入新告警** —— 见 §6；
4. **KMI 没破** —— KernelSU root 正常（`u:r:ksu:s0`），companion v0.10.0 模块在位，
   zram 正常；
5. **压得住** —— 8 个 CPU hog 跑 20 秒，`soft lockup` / `hung task` / `RCU stall` /
   `BUG: scheduling while` 全 0；重启后复测：`dmesg | grep kernel/sched` 的 WARN/BUG 数为
   **0**，stall 类计数为 **0**，`sys.boot_completed=1`。

### 6. 那些 `mm/page_alloc.c` 告警是**旧的**（做了 A/B）

刷完首次启动看到 `WARNING: CPU`，其中两条在 `mm/page_alloc.c`（`:4091 rmqueue`、
`:5865 __alloc_pages`）。**没有靠推断，而是回刷原 `boot_a` 实测了一次**：老内核上**同样的
5 条、同样的位置、同样的条数**，连 `drivers/base/core.c:1318` 与两条
`kernel/irq/manage.c:791` 都对得上。所以**这批一条新告警都没有**，最终镜像上复测仍是这 5 条
（外加见下的 PMIC 抖动）。

两条 mm 告警的性质（读代码即可定性，与调度器无关）：`:4091` 是
`WARN_ON_ONCE((gfp_flags & __GFP_NOFAIL) && (order > 1))`，`:5865` 是
`order >= MAX_ORDER` 且没带 `__GFP_NOWARN` —— 两者的触发条件都来自**调用方自己传的
gfp 标志**，而调用方是开机 `modprobe` 的一批厂商模块。调度器改不了别人传的 gfp 标志。

本次 A/B 附带**验证了回滚路径**：`dd` 原镜像回 `boot_a` → 重启 → 运行的是老内核
（`kallsyms` 只剩 `abk_pick_eevdf`）→ 再 `dd` 新镜像回去 → 重启 → 两个符号都在。
即 `tmp/b27/boot_a.orig.img` 是一条可用的退路。

另外：`drivers/spmi/spmi-pmic-arb.c:311 pmic_arb_wait_for_done` 超时告警**每次开机会随机出现
0～4 条**（老内核上也出现过），属于开机 PMIC 时序抖动，不是版本差异。

### 7. 「刷进去的到底是哪一个内核」：本机构建**不是逐字节可复现的**（实测）

这条是本批附带测出来的、对**整个仓库的对齐方法论**都有影响的事实。

本批一共构建了三次：`build27`（Batch 27 注释）、`build28`、`build28b`（与 build28
输入**完全相同**）。三个 `Image` 的 sha256 分别是 `78e0824d…`、`581bc3df…`、`eaae25aa…`。

- **build28 vs build28b（输入完全相同）：只有 1,110 字节不同**，且全部落在 40.7 MB 镜像的
  ~31 MB 与 ~38 MB 两处 —— 也就是 **BTF / 调试元数据**区。**代码段逐字节相同。**
- **build27 vs build28（只差 8 行注释）：8,554,807 字节不同**（约 20%）。

结论两条，都是测出来的：

1. **代码是可复现的，元数据不是。** 给定同样的源码，两次构建的函数布局与机器码一致，
   差异只在 BTF/debug 区（pahole 生成 BTF 的顺序不受控），所以**不能拿 `Image` 的
   sha256 当「同一个内核」的判据**。
2. **改一行注释会移动约 20% 的镜像。** ThinLTO 的分区由模块内容哈希决定，注释变了就换一整套
   分区，函数摆放随之重排。所以「本地构建和 CI 的 `Image` 成员一致」这件事**在
   ThinLTO + BTF 下本来就不该被期待** —— 用 `verify-parity.py` 对两个同源构建做成员比对时，
   `Image` 会报 DIFFERENT，而这不是分歧。真正的同源判据只能是（a）代码段对比，
   或（b）如上 `/proc/kallsyms` 这类带分辨力的功能判据。

> 本批**没有**回头去改 `SILENT-DIVERGENCES.md` / `verify-parity.py`；这条先记在这里，
> 因为它是本批实测出来的，而不是推断的。

### 8. 未做（本批的边界，如实写）

- **没有做性能 A/B**：`RUN_TO_PARITY` 上游给的 −31% 上下文切换是 `perf bench sched messaging`
  在 x86 上的数，**不是这台手机上的数**。本批只证明「装上了、跑得稳、没引入新告警」，
  **不主张提速**。要主张提速得先设计两臂测量（对照臂＝`tmp/b27/boot_a.orig.img`，
  且必须按 Batch 27 的教训保证亮屏已解锁）。
- **`RUN_TO_PARITY` / `PREEMPT_SHORT` 无法在设备上直接读**：它们是 `sched_feat`，
  走 `/sys/kernel/debug/sched/features`，而这台设备的 `CONFIG_SCHED_DEBUG` 关着
  （该目录不存在）。可验证的是编译期：两个 `SCHED_FEAT` 的 `enabled=true` 在
  `SCHED_DEBUG=n` 时会被展开成编译期常量 `1UL<<bit`，因此行为是「默认开」。

`module.conf` 0.30.1 → **0.31.0**，`GROUP_COUNTS` perf **22 → 23**。



### 9. 存活审计：这批有 4 处空实现，全部是本批次引入的

Batch 28 落地后做了一次**逐特性存活审计**（44 个 agent：13 个特性 × 初次判定 + 2 名独立复核，
外加配置门、上游 `custom_slice`、模块级空实现普查、回归四路横切）。结论是：**有 4 处"编译通过、
报告 applied、但在设备上不产生任何行为"的东西**，其中一处是真缺陷。

| # | 什么 | 为什么是空的 |
|---|---|---|
| 1 | `PREEMPT_SHORT` / `abk_eevdf_preempt_short()` | `se->slice` 只有两个写入点，都写 `sysctl_sched_min_granularity`；读取点的零回退也是同一个全局量 ⇒ `abk_eevdf_slice(pse) >= abk_eevdf_slice(se)` 是 **X ≥ X**，函数恒返回 false。`SCHED_FEAT(PREEMPT_SHORT, true)` 是**静态分支为真、toggle 它什么也不变**的开关，而 KABI 槽 4 花在一个常量上 |
| 2 | `wakeup_preempt_entity` / `wakeup_gran` / `__pick_next_entity` | 零调用者，ThinLTO 直接删掉（`nm` 与镜像 BTF 表里都没有）。所写注释 **"kept for out-of-tree users" 是假的** —— 它们是 `static`、无 `EXPORT_SYMBOL`，树外模块引用不到 |
| 3 | **缺了上游的 `curr = NULL if !eligible` 前置门** | 不是新加的行，是**漏加**的行。后果：RUN_TO_PARITY 的触发状态严格宽于上游；而且它**早于 skip 判定**就 `return curr`，于是 `yield_task_fair()` 设的 skip buddy 被遮住 —— `sched_yield()` 退化成"跑完当前 slice"，**比原版 CFS 还弱**，而 A2 声称修好了它 |
| 4 | `sched_vslice()` 的 START_DEBIT 计算被 `initial` 分支覆盖 | 属于"被取代的死计算"，非行为缺陷 |

第 2、3 条合起来还使 **EEVDF 版 yield 的放弃逻辑在常见路径上不生效**：`yield_task_fair()` 先调
`update_curr()`，当前实体的 vruntime 已经推高到平均值之上，`abk_eevdf_eligible()` 恒为假。

### 10. 修复（补全而非删除）

按"以补全代替删除"处理三处：

1. **补回前置门**。`abk_pick_eevdf()` 在做 RUN_TO_PARITY 判定**之前**加上上游那两行：
   `if (curr && (!curr->on_rq || !abk_eevdf_eligible(curr, avruntime))) curr = NULL;`
   这同时收窄了 RUN_TO_PARITY、放出了 skip buddy、并让 yield 的放弃逻辑可达。

2. **补上 `se->slice` 的生产者**。上游靠 `sched_setattr(sched_runtime)` →
   `__setparam_fair()` → `se->custom_slice = 1; se->slice = r`。本批补的就是这一环，落在
   `kernel/sched/core.c` 的 `__setscheduler_params()` 里那个本来就存在的
   `else if (fair_policy(policy))` 分支上（上游正是把这一行换成 `__setparam_fair(p, attr)` 的）。
   两个写入点改成 `if (!se->slice)` 守卫，于是用户态给的请求**能穿过**默认值填充。
   - **零编码**：上游用 `unsigned char custom_slice` 一位独立的标记，而 5.15 的
     `sched_entity` 保留槽已用尽，所以用 `se->slice == 0` 表示"无自定义请求"。
     可观测行为与上游一致（上游 `!custom_slice` 的分支同样是写 `sysctl_sched_base_slice`）。
   - **钳位是上游的**：100us .. 100ms。没有它，`sched_setattr` 就是一条来自非特权用户态的
     无界 slice 请求 —— 这一点在下面"未做"里再提。
   - 体量：core.c 一处分支 + fair.c 两处守卫。

3. **把三个死符号的调用者恢复回来**。不删它们，而是恢复 **EEVDF 系列自己带过的
   `SCHED_FEAT(EEVDF)` 开关**（`147f3efaa241` 加入、`5e963f2bd465` "Commit to EEVDF" 删除），
   把 CFS 选择阶梯与 CFS 唤醒粒度阶梯放回 `!EEVDF` 那一半：`pick_next_entity()`、
   `check_preempt_wakeup()`、`check_preempt_tick()` 三处各一个分支。于是
   `__pick_next_entity` / `wakeup_preempt_entity` / `wakeup_gran` 重新有调用者，
   `__maybe_unused` 与其上那句假注释一并去掉。
   - 这是**上游自己的中途形态**，不是自创的回退路径。
   - 它同时给了一个**运行期回到 CFS 选择的开关**——在刚刚发生过真机异常之后，这个价值不低于可读性。
   - 边界要写清楚：它不是"关掉 EEVDF"。`place_entity()` 仍做 EEVDF 放置，所以它是
     **选择/抢占面的回退**，不是整族回滚。

### 11. 让审计能抓住这类东西（否则下次还会漏）

审计本身指出，这个仓库的存活判据是**字符串匹配**——正是它放过了 Batch 8 的死 RCU graft 和
Batch 16 的只写字段，这次也放过了一个恒假函数。补了两处：

- **`tests/implementation_audit.py` 新增 `REQUIRED_PAIRING`（跨文件不变量）**：
  "开关只有两半都在才是开关；比较只有两侧能不同才是比较"。具体两条：
  `SCHED_FEAT(PREEMPT_SHORT, true)` 必须伴随 `core.c` 里的 `attr->sched_runtime`；
  `SCHED_FEAT(EEVDF, true)` 必须伴随两个 `!sched_feat(EEVDF)` 分支。
- **`tests/config_gate_audit.py` 补上 `SCHED_FEAT` 覆盖**（审计的 G7）：它此前只解析
  `#if/#ifdef` 里的 `CONFIG_*`，对 `SCHED_FEAT` 结构性地看不见。现在默认关的开关必须进
  `DARK_GATES` 并给出理由，默认开的开关必须**在模块新增的行上真的被 `sched_feat()` 读到**。

**分辨力验证（这条是关键）**：拿修复前的模块跑扩展后的 `implementation_audit.py`，它必须报红 ——
实测确实报红，且诊断正确：

```
AUDIT FAIL: perf/sched_eevdf_modern_fields:
  'SCHED_FEAT(PREEMPT_SHORT, true)' in kernel/sched/features.h has no counterpart
  'attr->sched_runtime' in kernel/sched/core.c -- PREEMPT_SHORT compares two
  request sizes; with no producer of a non-default se->slice the comparison is
  a tautology
```

对着修复后的模块则全绿。**"如果它没修好，这个测试会不会报红"的答案是会。**

同时要如实说明边界：`config_gate_audit` 新加的"开关必须有读者"这一条，**对本次这个缺陷没有
分辨力** —— 修复前的 `abk_eevdf_preempt_short()` 里也有 `sched_feat(PREEMPT_SHORT)`，
读者是存在的。抓住恒假的是 `REQUIRED_PAIRING`，不是它。它面向的是下一类缺陷（开关加了没人读）。

### 12. 修复后的验证

| 层级 | 检查 | 结果 |
|---|---|---|
| 语法 | `py_compile` | 通过 |
| 单测 | `stable_5_15_test.py` | 全过 |
| 结构 | `step_audit.py` × 四棵树 | 全过（perf 177 步；`__pick_next_entity`/`wakeup_preempt_entity`/`wakeup_gran` 三处 `__maybe_unused` 步骤因 `old == new` 撤掉，属 trap 1，已在锚点处注明） |
| 内容 | `implementation_audit.py` × 四棵树（含新不变量） | 全过 |
| 端到端 | `smoke.sh` × .194/.216 | 通过，回滚逐字节一致 |
| 配置门 | `config_gate_audit.py`（含新 `SCHED_FEAT` 覆盖） | 通过：3 个新增开关全部默认开且有读者，0 个默认关 |
| 编译 | `rebuild.sh --reseed`（`.216-lts`，`CONFIG_WERROR=y`） | `kernel/sched/core.o` 与 `kernel/sched/fair.o` **零诊断** |
| 符号 | `System.map` | `abk_pick_eevdf` + `abk_eevdf_preempt_short` 在；**`wakeup_preempt_entity` 从"被 ThinLTO 删除"变成真实符号**；`wakeup_gran`/`__pick_next_entity` 被内联 |
| KMI（审计 G5 部分关闭） | 导出符号计数 | `core.c` 66→66、`fair.c` 14→14，**未新增任何 `EXPORT_SYMBOL`**（生产者的体是内联进 `__setscheduler_params()` 的，不是新符号） |

产物：`Image` sha256 `e559237b0e8a7f4a8cf7c5d81297bae60102f84e3845fecdb20873367735551c`。

### 13. 修复后仍然未做的（不能因为改完就当没有）

- **没有上机**。修复后的镜像只过了编译与四道静态审计，**一次都没刷进手机**。上一版（缺陷版）
  在设备上跑过一次并触发了 workqueue lockup 事故，事故的成因仍未定论（见 §14）。
- **没有跑正式的 `abidiff`/GKI KMI 工具**。上面只有"未新增导出符号 + 四个 KABI 槽的
  `sizeof` 静态断言编译通过"这两条证据，比原来那句"KernelSU 还能 root 所以 KMI 没破"强，
  但**不等于**跑过 ABI 检查。
- **`sched_setattr(sched_runtime)` 现在对普通任务开放**。这是上游语义，钳位也是上游的
  （100us..100ms），但它确实是一条新的、非特权可达的调度策略面。Android 自己是否用它、
  以及要不要在 SELinux 侧收紧，都不是本批次能定的。
- **性能仍未测量**。上一轮的 A/B 因事故中断，一个有效采样都没有。而且审计里写的
  "旧选择器 O(n²)–O(n³)" **是夸大的**：旧代码对尚未用尽 slice 的实体是提前 return 的，
  常见代价是**每个节点一次 `sched_slice()`**，真实量级 **O(n)**，O(n²) 只在大量实体同时过期
  时出现。审计文档里那条结论已按此更正，**实际收益比原文写的小**。

### 14. 真机事故（未定论，如实留档）

2026-09-16 的一次 A/B 测量把设备搞挂了：**200 个 CPU-bound 任务用 `taskset` 钉在同一个
核（cpu3）**，用来放大调度器信号。后果见 dmesg：

```
BUG: workqueue lockup - pool cpus=3 node=0 flags=0x0 nice=0 stuck for 53s!
pwq 6: cpus=3 ... active=67/256
pending: psi_avgs_work ×67, kfree_rcu_monitor, lru_add_drain_per_cpu, vmstat_update
```

那个核的 kworker 池被饿死，看门狗如实报锁死，随后 Android 框架侧 watchdog 判定 system_server
无响应并重启它，最后整机自动重启。内核**没有 panic、没有 Oops、没有 hung task、没有 RCU stall**。

**直接原因是负载设计**：200 个同优先级任务钉死一核，在任何调度器上都是自我 DoS。
但有一点**用"公平分享"解释不通**：拿 1/201 的 CPU 也不该 53 秒毫无进展。当时内存已紧
（14951/15196 MB，swap 在用），所以可能卡在 direct reclaim 而非 CPU。**无法排除 Batch 28
的贡献** —— 事故发生时跑的是缺陷版（缺前置门 ⇒ RUN_TO_PARITY 触发面偏宽），而**旧内核在
同一负载下的对照一次都没测过**。

事故后的处置：立刻停负载、抓全量 dmesg（13541 行）、清掉设备上所有压测脚本；
`/data/local/tmp/boot_a.orig`（刷 Batch 28 之前的原厂内核，sha256 `1197110979…`）保留。
**没有再做任何钉核压测**，包括"用旧内核跑一遍对照"——那正是把手机搞挂的东西。


### 15. 修复版真机验证（2026-09-16，vermeer）

镜像 `Image` sha256 `e559237b0e8a7f4a8cf7c5d81297bae60102f84e3845fecdb20873367735551c`，
刷入 `boot_a` 前先 `dd` 备份了两份退路：`/data/local/tmp/boot_a.orig`（Batch 28 之前的原厂内核）
与 `/data/local/tmp/boot_a.b28`（缺陷版 Batch 28）。repack 后的回读 `cmp` 逐字节一致才重启。

| 判据 | 结果 |
|---|---|
| `boot_completed` | 1，重启后 70 s 内恢复 adb |
| **`/proc/kallsyms` 符号数** | **3**（`abk_pick_eevdf` / `abk_eevdf_preempt_short` / **`wakeup_preempt_entity`**）；缺陷版是 **2** —— `wakeup_preempt_entity` 在缺陷版里被 ThinLTO 删掉了，现在它是真实符号。这是"修复真的落地了"的**有分辨力**判据（`uname -r` 与 `/proc/version` 两侧永远相同，不能用） |
| workqueue lockup / soft lockup / hung task / RCU stall | 0 / 0 / 0 / 0 |
| `kernel/sched` 相关 WARN | 0 |
| `WARNING: CPU` 总数 | 4 条开机已知旧告警（`device_links_driver_bound`、`enable_irq`、`rmqueue`、`__alloc_pages`），随后只余 2 条 `enable_irq` |
| KernelSU root / companion | 正常（`u:r:ksu:s0`）/ `v0.10.0` 在位 ⇒ `sched_entity` 槽 4 的认领**没有破坏 KMI** |
| 温和负载（8 个**不钉核**的 hog，8 核各一） | ctxt ≈ 9,805/s，无 stall、无 lockup，负载退出后回落 |

### 16. 更正：那两个开关在设备上**是可观测的**（初版判断错了两处）

前文（§5、§8）称 `/sys/kernel/debug/sched/features` 不存在，并先把原因归给
"`CONFIG_SCHED_DEBUG` 关着"，后来改成"ROM 把 debugfs 藏了"。**两条都不对，正确的是**：

- `CONFIG_SCHED_DEBUG=y`、`CONFIG_JUMP_LABEL=y`（已从构建出的 `.config` 核实）；
- `/sys/kernel/debug/` 确实是空的，但那是挂载点的问题，不是配置；
  **另挂一个 debugfs 实例就能看到全部内容**：

```sh
mkdir -p /mnt/dbg && mount -t debugfs none /mnt/dbg
grep -E "EEVDF|RUN_TO_PARITY|PREEMPT_SHORT" /mnt/dbg/sched/features
# → ... ALT_PERIOD BASE_SLICE EEVDF RUN_TO_PARITY PREEMPT_SHORT
```

这把 §8 里"无法在设备上直接读这两个开关"的结论**推翻**了。三个新开关都真实存在。

### 17. 顺手做掉的一项验证：恢复的那半真的能跑

既然 `EEVDF` 可读写，就做了这件事——**翻转它并让系统在 `!EEVDF` 下承压**，用来验证
§10 第 3 条恢复的 CFS 阶梯在真机上是否可用：

```
state now      : EEVDF
state after off: NO_EEVDF      ← 写入 NO_EEVDF 生效
（8 个不钉核 hog 压 25 s：lockup 0、stall 0、WARNING:CPU 1）
state after on : EEVDF
```

**结论两条**：①`SCHED_FEAT(EEVDF)` 是一个**真的能改变行为的开关**，不是
`PREEMPT_SHORT` 那种静态分支恒真的摆设；②恢复进 `!EEVDF` 那一半的 CFS 选择与唤醒阶梯
**在真机上跑得起来**，没有 panic、没有 stall。这是本次修复里唯一能在设备上直接证伪一项的验证。

### 18. 修复版的边界（真机跑过之后仍然没有的）

- **`PREEMPT_SHORT` 的生产者仍未在设备上被行使。** 它现在编译通过、从 `sched_setattr` 可达、
  钳位与上游一致，但**没有任何 shell 工具能带 `sched_runtime` 调 `sched_setattr`**
  （toybox 只有 `taskset`/`nice`，没有 `chrt`/`sched`），设备上也没有编译器可以现编一个。
  所以"生产者存在"是**编译期与静态证据**，不是实测。这是修复后唯一还没被真机覆盖的一环。
- **仍然没有正式 `abidiff`**。证据是"未新增 `EXPORT_SYMBOL`（`core.c` 66→66、`fair.c` 14→14）
  ＋ 四个 KABI 槽的 `sizeof` 静态断言编译通过 ＋ KernelSU 与 vendor 模块照常加载"。
- **仍然没有性能数据**，且审计里"旧选择器 O(n²)–O(n³)"的写法是夸大的（真实常见代价 O(n)，
  见 §13）。
- **`sched_setattr(sched_runtime)` 现在对普通任务开放**（上游语义、上游钳位 100us..100ms），
  是否要在 SELinux 侧收紧不由本批次决定。

<a id="batch-27"></a>

## Batch 27(companion v0.11.0)

起因：需求「查找优化 `launch_boost` 解决冷启动过慢」。本批**不引入任何 `PatchGroup`**
—— registry 与 `GROUP_COUNTS` 未动，`module.conf` 本批不改（工作树里的 0.30.1 是并行的
zram writeback 修复批次改的），只 bump companion 的 `module.prop`，沿用 Batch 25 先例。
完整原文、脚本与原始输出：**`research/launch/vermeer_launch_20260915/FINDINGS.md`**。

### 1. 点名：`launch_boost` 不是内核特性，而且当前完全没在运行

真机逐条核实（vermeer）：

- 它是**小米的用户态应用启动预取栈**：`xiaomi.launch_boost.readahead-ndk.so` 暴露 AIDL
  `ILbReadahead`（`readahead_start` / `readahead_finish` / `readahead_abort` /
  `readahead_clear` / `readahead_flush_all`），由 `init.launch_boost.rc` 拉起 `iorapd`；
- **而且当前完全没在运行**：`iorapd=stopped`、`PrereadEnable=false`、AIDL 服务未注册、
  无内核节点、无 `CONFIG_LAUNCH_BOOST`、`kallsyms` 无符号。

内核侧没有这个东西可调，用户态那条链也没在跑 —— 所以按「先测量归因再定」的方针+
「先只做判定观测」，本批只交付工装，**不指名任何杠杆**。

### 2. 交付物

- `tools/abk_launch_bench.sh` —— 每次启动记录 `TotalTime`、启动窗口内每簇
  `cap_view`/`ceilings`、主线程落在最大簇的占比、应用 cpuset 是否含超大核、
  `pswpin`/`pgpgin` 与 PSI io。
- companion 接线（`embed.conf` / `action.sh launch` / README）+ 单测
  `test_batch27_launch_bench`。

工装的三条硬规则写进代码：**拒绝**把没测到的数报成数、拒绝从样本不足的窗口下结论、
**拒绝在息屏或锁屏的机器上测量**。

### 3. 工装自己在真机上暴露并修掉的四个缺陷

`${v%%|*}` 在本机 mksh 不可靠；processor 字段剥离正则在本机 comm 下永不匹配、`$37` 读到
恒 0 的 `cnswap`，**导致四十次启动报「0/714 在超大核」**；`echo "\t"` 不展开；中位数函数
键前缀错。

### 4. 一条已钉进工具的方法学结论

丢 page cache 后读页数涨 5–340 倍而 `TotalTime` 只涨 11–29%，故「**读了很多页**」≠
「**在等这些页**」：存储份额只能由 `--save`/`--compare` 的**两臂延迟差**给出，
**单臂不再允许判 I/O 受限**。

### 5. 为什么本批不引用任何数字

唯一一次两臂完整的会话（`mt_on_big 28.9%`、`cap_inv 2.1%`）原始日志被后一轮覆盖，而后一轮
同样「看似完整」却测的是一台**锁屏**手机 —— 两者在原始文件里**分不出来**，故不引用。
这是本批「**归因待重测**」的全部含义，也是 §2 那条「拒绝在锁屏机器上测量」的由来。

### 6. 版本号：为什么是 v0.11.0（而 v0.10.0 从未落盘）

本批与 v0.30.1 的 zram writeback 修复落在**同一个提交**（`25d8f30`）。那个批次的 companion
改动已声明 v0.10.0（见上方 v0.30.1 节 §4），而 companion 的 `module.prop` 全仓库只有一份，
于是本批取 **v0.11.0** 避开它 —— 实际结果是 `module.prop` 从 `v0.9.3` 直接跳到 `v0.11.0`，
**v0.10.0 从未写进文件**。

### 7. 重测前提（两条命令与判据不在这里另立）

设备必须**亮屏且已解锁**（`mDreamingLockscreen=false`）；`svc power stayon true` 在电池上
无效。远程预热、两臂命令与三条判据（ceiling bound / placement bound / 存储份额）见
`research/launch/vermeer_launch_20260915/FINDINGS.md` §5。

<a id="batch-26"></a>

## Batch 26(v0.30.0)

起因是真机复现：**Batch 21/25 的功能在这台设备上不可达**。

### 1. 症状

在 vermeer（本地构建 5.15.216，KernelSU root）上：

    su -c 'find /sys/fs/cgroup -name cgroup.pressure | wc -l'   # 0

不只是 `cgroup.pressure`：`cpu.pressure` / `memory.pressure` / `io.pressure` 一个都没有；
而 `/proc/pressure/*`（含本模块 Batch 3 的 `irq`）全在。于是 Batch 25 的两只工具给出的都是
正确但无用的答案：`abk_psi_policy.sh --status` → `no cgroup.pressure … nothing done`，
`abk_psi_bench.sh --mode ab` → `this kernel has no per-cgroup PSI switch`。

### 2. 根因不在 graft，在基线 defconfig 的一个启动参数

AOSP `android13-5.15-lts` 的 `arch/arm64/configs/gki_defconfig` 自带：

    CONFIG_CMDLINE="stack_depot_disable=on kasan.stacktrace=off kvm-arm.mode=protected cgroup_disable=pressure"
    CONFIG_CMDLINE_EXTEND=y

（本仓库 `research/config_audit/vermeer-5.15.216-ci.config:522` 是同一条值 ⇒ CI 构建也一样；
本模块自己的 `gki_defconfig.abk-orig` 快照里也有它 ⇒ 不是本模块加的。）后果两条，都在内核里：

- `psi_init()`：`if (!cgroup_psi_enabled()) static_branch_disable(&psi_cgroups_enabled);`
  ——**per-cgroup 记账整个关掉**；
- `cgroup_addrm_files()` / `cgroup_init_cftypes()`：`CFTYPE_PRESSURE` 的文件在创建阶段被跳过，
  Batch 21 的 `cgroup.pressure` 也在其中。

所以 `docs/psi_field_protocol.md` §2 那份「452 个组带 cgroup.pressure」的点名，只可能量自
**没有这个 token 的内核**；在本模板的任何构建上复现命令都返回 0。该文档已按此加注。

### 3. 被证伪的「便宜修法」

把 `cgroup.pressure` 条目的 `CFTYPE_PRESSURE` 标志去掉，节点在 token 存在时也会出现——但那是
**装饰性**的：`psi_cgroups_enabled` 静态分支仍关着，`psi_group_change()` 对非 root 组根本不推导状态，
写 0 与不写没有任何区别。**要先让记账跑起来，开关才有东西可关。**

### 4. 落地明细

| 文件 | 改动 |
|---|---|
| `scripts/abk_backport_engine.py` | 新增 `GraftContext.defconfig_drop_cmdline_token(token)`：按行改写 `CONFIG_CMDLINE="…"`，保留引号与其余 token 顺序；缺该行 → `blocked_by_missing_anchor`（不发明一行）；第二遍 → `already_present` 且逐字节不动；`KERNEL_ROOT` 之外 → `report_only` |
| `scripts/abk_stable_core.py` | 第 4 档 `ABK_515_DEFCONFIG_PSI=1`（默认关）：config lane 里去掉 `_PSI_CMDLINE_TOKEN = "cgroup_disable=pressure"`，档名进 detail 字符串 |
| `tests/stable_5_15_test.py` | `test_config_tiers` 扩到四档（只有 PSI 档碰 `CONFIG_CMDLINE`、档名进 detail、blocked 时组状态跟着变）；新增 `test_psi_cmdline_tier`：真文件上钉 token 落地 / 幂等 / CRLF / 缺行 / 越界 5 种形态 |
| `module.conf` | 0.29.0 → **0.30.0**（`GROUP_COUNTS` 不变：本批无新组） |
| `ksu/abk_runtime_tunables/module.prop` | companion v0.9.0 → **v0.9.1**（versionCode 11 → 12）：真机首跑暴露的 bench 缺陷已重写——不再读机器级 `/proc/stat` 忙 jiffies（那上面 45% 是别人的负载），改为读自己叶组的 `cpu.stat`；A/B 改成**一次引导内的两个兄弟组**（同量风暴、交替轮次），并且没有 `cgroup.pressure`、或该组没被记账时**拒绝出数**而不是报两个 0 |
| docs | 本文件、`plan.md`、`README.md`、`AGENTS.md`、`docs/porting_policy.md`、`docs/psi_field_protocol.md` |

设计判断：**默认关**。token 去掉后那 ~450 个组会各自推导/计时自己的状态，直到 companion 的
`psi.cgroup=aggressive` 把它们逐个关掉——这正是 token 免费做到的事。所以这一档是「把
Batch 21/25 变成可运行」的开关，不是性能选项，跟 `ABK_515_DEFCONFIG_ROM=1` 一样需显式打开。

### 5. 验证

- `python3 -m py_compile scripts/*.py tests/*.py` 通过；
- `python3 tests/stable_5_15_test.py` → **all checks passed**（新增 16 条断言，见上表；bench v2 的 8 条断言一并过）；
- 设备侧：五只脚本（含新增两只）在 vermeer 的 mksh 下 `sh -n` 全过；`abk_psi_policy.sh --selftest` PASS；`abk_psi_bench.sh --mode single` 报 `instrument live` 并正常计费（`groups left = 0`）；
- registry 未动 ⇒ `step_audit` / `implementation_audit` / `smoke.sh` 的期望状态不变：
  默认档位下 config lane 的输出与改动前逐字节相同。

### 5.1 真机验证（vermeer / 5.15.216，本批实测）

带 `ABK_515_DEFCONFIG_ROM=1 ABK_515_DEFCONFIG_PSI=1` 重编、magiskboot 重打包 boot_a 刷入（新
的 `Image` 为 5bd74221…：内置 cmdline 里 `cgroup_disable=pressure` 出现 **0** 次）。

| 检查 | 结果 |
|---|---|
| `/proc/cmdline` 里的 `cgroup_disable` | 0 处（token 真的没了） |
| `find /sys/fs/cgroup -name cgroup.pressure` | **355~369**（数目随 app 组的创建/销毁浮动） |
| `cpu.pressure` 节点数 | 与 `cgroup.pressure` 同步（369 → 369） |
| 根组 `cgroup.pressure` | 1（`psi_system` 未被碰） |
| 全局 `/proc/pressure/*` | cpu/io/irq/memory 全在且照常更新 |
| 临时组写 0 / 1 / 2 | rc=0 / 0 / **1**(EINVAL)，值 0/1 正确；**无需额外 sepolicy**（dmesg 无 pressure 相关 avc） |
| `--apply --mode aggressive`（手工一趟） | `nodes=369 disabled=122 protected=246 root=1 refused=0`，4.8s；随后 `--status` 报 `already_off=122` |
| 开机自动策略（supervisor） | 日志 `per-cgroup PSI supervisor up: mode=aggressive …` → `psi: … nodes=355 disabled=106 refused=0`；`action.sh` 显示 `per-cgroup PSI policy running (pid N)` |

两态 A/B（同一引导内，`abk_psi_bench.sh --mode ab`：两个兄弟组、交替轮次、读自己组的 `cpu.stat`）：

| 风暴规模 | on 组 system_usec | off 组 system_usec | 差（off 省） |
|---|---|---|---|
| 6000 fork × 3 轮 | 19,914,848 | 20,245,589 | **−330,741**（负） |
| 15000 fork × 3 轮 | 49,428,610 | 46,440,779 | **+2,987,831** |
| 15000 fork × 5 轮 | 82,830,578 | 81,205,084 | **+1,625,494**（1.9%） |

按 `docs/psi_field_protocol.md` §5 的判定规则（「几次百分比以内 = 没有可测收益」）：三次里有
一次为负、两次落在 +1.9%~+6.0%，**不可复现**；乘上设备上 root 组之外的状态变化占比（34.7%）后是 ~0.7% 量级
⇒ **出厂默认仍 `keep`**。设备侧只在展示那一趟手工用过 `aggressive`（关掉是**单向**的：九轮复测时 `--status` 仍见 `already_off=152`），当前 boot 的 `psi.cgroup` 已回到 `keep`，supervisor 不写任何节点。

上表三次用的是**旧工装**：它们测的都是 fork 风暴（fork 风暴本来就 fork，所以那部分是有效的），
但工装的唤醒面在目标 ROM 上把 12.6 ms 的 `fork+exec` 当成了一次「唤醒」—— 见 §5.3 第 1 条。
工装修正后用 **9 轮 fork 风暴**（`--forks 20000`，两臂交替，每轮开跑前重读两臂节点）复测：

| 风暴规模 | on 组 system_usec 合计 | off 组 system_usec 合计 | 差（off 省） |
|---|---|---|---|
| 20000 fork × 9 轮 | 233,200,435 | 231,614,753 | **+1,585,682**（+0.68% = 6 permille） |

逐轮两臂互有高低（on：24.2 / 21.7 / 26.0 / 26.3 / 24.2 / 25.7 / 28.1 / 28.8 / 28.3 s；
off：28.0 / 21.4 / 23.5 / 25.4 / 21.0 / 25.0 / 29.7 / 28.5 / 29.2 s 的 system_usec），合起来
+0.68% × root 组之外的状态变化占比 34.7% ≈ **0.24%** ⇒ **结论不变：不可复现、出厂默认仍 `keep`**。

### 5.2 真机暴露的两个 companion 缺陷（本批一并修，companion v0.9.2）

1. **bench 的 32 位溢出**：`_pmt=$(( _diff * 10000 / _on_tot ))` 在手机上（mksh，32 位）溢出，把
   −330,741 的**负**收益印成 `saving_permille=49`。改为先除后乘（`_diff / (_on_tot / 1000)`），并加单测。
2. **psi supervisor 的 pid 文件**：`abk_pid_write psi "$"` 写进去的是一个字面的 `$`（真展开成 pid 的是
   `"$$"`），于是 `abk_spawn` 轮询 10 秒后误报 `psi supervisor did not start`——而 supervisor
   其实在跑；任何按 pid 文件做的状态检查都是瞎的。修成 `"$$"`，并把「每个 supervisor 都写 `$$`」
   钉成断言（zram/cfr 本来就对，psi 是唯一一个写错的）。

### 5.3 工装修正后又暴露的两个缺陷（companion v0.9.3）

A/B 的**符号**第一次是不确定的（§5.1 上表：一次负、两次正），按 `docs/psi_field_protocol.md` 的
判定规则这已经是「没有可测收益」；但工装本身还有两个只在设备上才现形的问题，不修掉就没有资格下结论：

1. **唤醒风暴的 `printf` 在目标 ROM 上不是 shell 内建。** `/system/bin/sh` 是 Android mksh，
   `type printf` 的回答是 `printf is a tracked alias for /system/bin/printf` —— 每次调用都是一次
   `fork+exec`。设备实测 500 次调用 **6.3 s 墙钟**（12.6 ms/次，与 `fork+exec /system/bin/true` 同价），
   也就是每次名义「唤醒」创建两个进程、约记 30 ms CPU：默认一趟
   （`--storm both --forks 20000 --wakes 50000 --rounds 3`）需要按小时计，而它量的是进程创建，
   不是这个开关真正跳过的那个事件。改用 `echo`（同一 ROM 上 500 次 0.01 s）；
   单测原来只钉 `sleep 0`（第一版是 `sleep 0` 在循环里，toybox sleep 会 fork），
   现在钉「wake 风暴代码里不得出现 `printf`」+ `echo x >&3` + `echo y; done <`。
   工装还顺手把 `--help` 从固定行范围改成「第一个非注释行之前」——头部一长，用法段就被截断。
2. **策略 walk 把「走到一半消失的组」记成 `refused`。** 真机上任何一个正在退出的 app 都会制造一次，
   而 supervisor 的首趟规则是「没有一个 off、没有一个 disabled、**却有 refused** ⇒ 这个内核不允许写入」，
   于是一条退出记录就能在开机第一趟把策略**停掉整个 boot**。改为独立计数器 `vanished`
   （`gone/cgroup.pressure` 单独归类），`--selftest` 断言 `vanished=1`。

另加一道**臂完整性门**（同一批）：`psi.cgroup=aggressive` 时 supervisor 每
`psi.cgroup.interval_sec`（默认 300 s）关掉所有未保护组 —— **包括 bench 的两个臂**，跨 tick 的一轮
会把两个已经关掉的臂拿来比、并把差当成收益。现在每轮开跑前重读两个臂的 `cgroup.pressure`，
与期望值不符就**中止**并打印原因（操作者要么停掉 supervisor，要么改在 `keep` boot 上测）。
本轮 9 轮实测跑在 `psi.cgroup=keep` 下（supervisor 不写任何节点），这道门一次都没触发。

### 6. 收尾

- [x] 带 `ABK_515_DEFCONFIG_PSI=1` 重编 + 刷 boot：`cgroup.pressure` 节点 355~369 个；
- [x] 模块 root 写 `cgroup.pressure` 不需要额外 sepolicy（`refused=0`，dmesg 无 avc）；
- [x] `keep` vs `aggressive` 的 A/B 已做（§5.1）→ 判定：不可复现，默认 `keep`；工装修正后（§5.3）9 轮复测仍是 +0.68% 量级，结论不变；
- [ ] §2 的点名（452/314）需要在**带该档构建**的内核上重做一遍，才能替代文档里那份无法溯源的数字。

<a id="batch-25"></a>

## Batch 25(companion v0.9.0，已落地；两态 A/B 真机已做)

Batch 21 把 per-cgroup PSI 开关（`cgroup.pressure`）graft 进内核，Batch 22 收了 PSI 家族的
内部同步，**但那个开关从落地那天起没被按过一次**。这一批是它的设备侧策略：不加任何
graft（节点已经在本模块自己的树上），只做「谁该关、什么时候关、关掉之后怎么证明」。

### 1. 点名先行

先量再改，结论全部写进新文档 `docs/psi_field_protocol.md`（vermeer / 5.15.216 / v0.29.0）：

| 量到的事实 | 含义 |
|---|---|
| 452 个组带 `cgroup.pressure` | Android 每个 uid、每个 pid 一组 |
| 其中 **314 个当场有任务** | 有任务是常态，不是例外 |
| 全设备打开着 pressure 文件的只有 `lmkd` / `system_server` / `mimd`，且都是 `/proc/pressure/memory` | 全局账由根组服务，分组开关碰不到它 |
| **没有任何进程打开过 per-cgroup 的 PSI 文件** | 这份工没有主 |

由此推翻第一版默认：`auto`（只关空组）在这台机器上是**零收益的 no-op**——空组里
没有任务，就永远不会触发 `psi_group_change()` 那段被省的代码。有意义的对照只剩 `keep` vs
`aggressive`，而后者才是唯一真能省到东西的模式，也顺带是唯一可能拒绝掉「vendor 守护进程
明天开始 poll 某个组」的模式。所以出厂默认写回 `keep`，`auto` 保留并在工具头里注明它为什么
不算数。

### 2. 落地明细

| 文件 | 改动 |
|---|---|
| `tools/abk_psi_policy.sh`（新，shipped 进 `bin/`） | 一次遍历：根组**无条件**先跳（它的开关驱动 `psi_system`，写下去等于把全设备的压力信号从 lmkd 眼前摘掉）→ 前缀保护名单 → 已关的跳过（重开会白付内核侧 sync，也是周期 pass 的常态分支）→ 按 mode 决定写 `0`。**只写 0，永不写 1** |
| 同上 | `--selftest`：假树（根 / 受保护子树 / 前缀同名兄弟 / 有任务组 / 空组 / 已关组 / 不可写节点）逐条断言决策表，含「第二遍一个字都不写」。设备不在时这是唯一能证明决策正确的东西 |
| `tools/abk_psi_bench.sh`（新） | 两态 A/B 工装：固定量的 fork/wake 风暴 + `/proc/stat` 忙 jiffies；每轮用**从树里量出来的状态**贴标签（`state=nodes=N on=X off=Y`），因为一次被拒的写入就能把整轮标错 |
| `common.sh` | `psi.cgroup` / `.protect` / `.interval_sec` 进 `abk_known_keys`；`abk_psi_mode/protect/interval/pass/supervisor_main`；稳态（`disabled=0`）走 `abk_log_append` 不进 logcat；首轮「全被拒 + 一个没关成 + 一个原本没关」⇒ **自己退出**，而不是每 300 秒重走 452 个节点去再吃一次 EACCES |
| `service.sh` | `--supervise-psi` 分派；`keep` 时**根本不 spawn**（一个决策点，不留空转循环）。遍历带阻塞写，所以绝不在 `post-fs-data` 里跑 |
| `action.sh` | 新节 `-- per-cgroup pressure (PSI) --`：配置意图 + 树的实测状态两行都打；supervisors 节多一行 |
| `tunables.conf` | 三键 + 默认 `keep`；`psi.cgroup.protect=system,protect_memcg`（保护匹配是**字面前缀**，所以 `protect_memcg` 覆盖 ROM 自造的 `protect_memcg_001/002/...`，不必逐个点名） |
| `embed.conf` | 两只工具进 `bin/`（沿用「设备上只有一份实现」的约定） |
| `module.prop` | v0.8.0 → **v0.9.0**（versionCode 10 → 11） |
| `module.conf` | **不动**，仍 0.29.0。先例 `a50df6e fix(companion): ... (v0.6.2)`：companion-only 不 bump 内核版本，单测里钉的 `["0.29.0","0.29.0"]` 因此仍然成立 |
| `docs/psi_field_protocol.md`（新） | 点名数据 + 复现命令 + 两态协议 + 判定规则 + 明确「没测什么」 |
| `tests/stable_5_15_test.py` | 新断言 22 条（见 §4） |

### 3. 来源误判（这条最值得留）

初版在四处注释里写「这个开关是从上游 5.15 继承来的，所以本批只是策略不是 graft」。
**错**——`git log` 里 `534ede0 feat(perf): Batch 21 -- per-cgroup PSI accounting switch
(cgroup.pressure)` 一句话就推翻了它：那是**本模块自己 graft 进去的**（android13-5.15 没有
这个节点）。写错的代价不只是注释难看：它会让「老内核优雅跳过」这条分支被理解成「照顾十几年
前的内核」，而它真正照顾的是**没带 Batch 21 的 ABK 构建**和 ROM 自带内核。四处（工具头、
`common.sh`、`tunables.conf`、`module.prop`）都改了，并且把这件事本身钉成断言：
`"Batch 21" in tool and "inherited upstream" not in tool`——防止后续再写回去。

顺带一条同源的更正：上游那版开关的「重开不是可恢复状态」在**本模块的移植里并不成立**（Batch 21
把状态放在 cgroup 自己的 flags 位，什么都没释放，重开有 `psi_cgroup_restart()` 逐 cpu 重建
state mask）。工具仍然只写 0，但理由换成真理由：companion 会跑在它没构建过的内核上，而它在
用户态分不清两种实现。

### 4. 验证

- `py_compile` 全量、`bash -n` + `sh -n` 全量（含两只新工具，WSL 下 dash 也过）。
- `bash tools/abk_psi_policy.sh --selftest` → **PASS**（7 条断言）。
- `tests/stable_5_15_test.py` → **all checks passed**，新增 22 条里最值钱的几条：
  `the PSI walk only ever writes 0`（按 `abk_psi_walk()` 切片断言，因为自测里合法地会重开
  自己的 fixture）、`the root group is skipped before the protect list is consulted`（钉的是
  两个计数器的先后位置）、`the pass is a supervisor and never runs at the early boot stage`、
  `psi.cgroup=keep spawns no supervisor at all`、`the PSI tool names Batch 21 as the node
  origin, not upstream`、`embed.conf contributes exactly the five device tools`。
- 四档树级审计：`step_audit` / `implementation_audit` / `smoke`。本批无 graft，registry 未动，
  `GROUP_COUNTS` 与 `sublevel_matrix.py` 不改。
- **CI 不需要重跑编译门禁**（本批一行 C 都没有）。但 v0.9.0 的 companion 是打进 AK3 zip 的，
  要让它在设备上生效需要一次**发布构建**（不是验证构建）。
- 设备侧 `su -c 'sh -n ...'`（mksh 才是真 shell）与两态 A/B **未做**：本轮 adb 掉线。

### 5. 踩过的坑（都有对应修复与闸门）

1. **默认保护名单里放了 `apps`**：看着稳妥，实际把 Android 上数量最大的一批组全保下来，收益
   直接没了。自测第一轮就因 `protected=3` 对不上而暴露。改成 `system`，并加一条「`--protect`
   放宽必须被遵守」的断言。
2. **`echo 0 > node 2>/dev/null` 压不住 `Permission denied`**：重定向失败是 **shell** 报的、
   不是 `echo` 报的，`2>/dev/null` 作用在命令上而不是重定向的建立过程。WSL 真树上漏出 28 条
   才发现，改成 `if ( echo 0 > node ) 2>/dev/null`。
3. **bench 一开始恒报 `cpu_jiffies=0`**：awk 程序写成 `'^cpu  {...}'`，少了正则斜杠，gawk 报
   语法错——而读数函数套了 `2>/dev/null`，于是「测量失败」长得跟「读数为 0」一模一样。现在
   用 `/^cpu  /`、不吞 stderr、并且**读不到就退出**（`refusing to print a zero as a
   measurement`）。AGENTS.md 里「绿灯的坏代码」那一类，这次轮到工装自己。
4. **指标本身要先证明可信**：1000 / 4000 / 16000 次 fork → 145 / 590 / 2330 忙 jiffies，线性、
   轮间 4%，才敢说 A/B 不是在比噪声。指标也从「总 jiffies」换成「忙 jiffies」（含 idle 的话，
   8 核手机每秒白送 ~800 tick，信号被埋）。
5. **打包门禁拦下两只新工具**：`(?<!/devices)/system\b` 命中 `/system/bin/true` 和 fixture 里的
   `$_st_root/system/uid_0`。仓库里 `tools/*.sh` 一律 `#!/bin/sh` 的原因就在这。改 PATH 查找 +
   fixture 目录换中性名（前缀匹配机制一模一样），并保留 `ABK_PROTECT="system"` 这个字面值给
   Python 侧断言。
6. **zip 命名会造出第二个模块**：顺手打的 `abk_runtime_tunables-v0.9.0.zip` 触发 packager 的
   warning——KernelSU **按 zip 名命名模块目录**，刷它等于在现有模块旁边再装一份、两份监督器
   并跑。只打规范产物 `build/ksu/abk_runtime_tunables.zip`。
7. **`read` 的 2000 行默认上限**：对 1881 行的本文件做「读-改-写」把后 1557 行删掉了（`git diff
   --numstat` 当场露出来，已回滚重做）。同一条也差点发生在 3745 行的 `stable_5_15_test.py` 上，
   那两次是写之前抛错才没出事。规则：大文件一律走完整读写的 Python 补丁脚本，改完必查
   `git diff --numstat`；`scripts/abk_stable_perf.py` 是 CRLF，更不能这么重写。

### 6. 待办

- [ ] 设备回来：`su -c 'sh -n'` 过一遍三只脚本（mksh 是唯一真裁判）。
- [ ] 模块 root 写 `cgroup.pressure` 到底要不要额外 sepolicy 规则 —— 唯一还没证的前提（Batch 18
      需要规则是因为被拒方是内核线程；这里写文件的是模块自己的 root）。`--status` 的
      `refused=` 计数 + `dmesg | grep -i avc | grep cgroup` 就是这条的裁判。
- [ ] 两态 A/B（`docs/psi_field_protocol.md` §4）→ 按 §5 的判定规则决定出厂值是 `keep` 还是
      `aggressive`，并把结果回写本文件与 `tunables.conf` 的注释。
- [ ] 发布构建（把 v0.9.0 companion 打进 AK3 zip）。

<a id="batch-24"></a>

## Batch 24(v0.29.0)

结掉 `plan.md` 上唯一一条「溯源完成、未落地」的小项：重压缩扫描的**每趟上限**
`max_pages`（mainline `34efe1c3b688`，v6.10），顺带把同函数上后来的
`2f529e73d720`（v7.1，拒绝无法识别的 `type=` 值）一起收进来。
android13-5.15 两条都没有——它的重压缩面本来就是本模块从 android15-6.6 自己生成的，
所以这两条在这里也只存在于本模块生成的文本里。

### 1. 为什么要这条

companion 每 `zram.recomp.interval_sec`（默认 1800s）跑一趟重压缩。**没有上限的一趟
会按 index 顺序尝试设备上每一个 idle 条目**——满设备下这是几十秒的单核 CPU，而它跑的
时机恰恰是手机想安静的时候。上游加 `max_pages` 就是为了这个。

`2f529e73d720` 那条守卫看着像 cosmetic，其实不是：`mode` 的初值是 0，而 0 在这段
代码里的意思是「不做任何过滤」。所以打错一个字母（`type=huger`）今天的表现不是报错，
是**把整盘重压一遍**——正好是上限想避免的那件事。两条必须一起落。

### 2. 落地明细

新组 `core:zram_recompress_max_pages`（`scripts/batch24_core_zram_max_pages.py`，
6 步全 required，注册在 core 末尾）：

| 位置 | 改动 |
|---|---|
| `recompress_store()` 声明区 | 加 `u64 num_recomp_pages = ULLONG_MAX;`（上游同款） |
| 同函数参数循环 | `type` 分支内加 `if (!mode) return -EINVAL;`；分支后加 `max_pages` 解析（`kstrtoull`），带 ABK 标记注释 |
| 同函数扫描循环 | 循环体首 `if (!num_recomp_pages) break;`（在取 slot 锁**之前**）；调用点前 `num_recomp_pages--;` |
| `recompress_async_store()` | 同样三处——这个节点是 Batch 10-1 自造的，其 docstring 明说「与 recompress 同一套 type/threshold/algo 语法」，语法就不能只有一半 |

语义逐条对齐上游：**计的是「尝试」不是「成功」**。上游把减量放在
`recompress_slot()` 里 `zcomp_compress` 之后（哪怕这次压缩失败也扣，「计数器确实
花了这份资源」）。5.15 这边 `zram_recompress()` 内部自己按优先级循环，把减量放进去
要么改签名、要么被 Batch 10-1 的 async worker 一起继承——所以减量落在调用点：
上面每个候选过滤分支都是 `goto next`，能走到这一行就等于一次尝试，位置等价。
异步节点这边扣在 `abk_zram_recomp_enqueue()` 之前，一个 job 一次尝试，同一量。

### 3. 本批真正的坑：它改写的是「别的组生成的文本」

`recompress_store()` **不是** pristine 5.15——它是 `zram_recompression` 的载荷。
`replace_once` 先查 new 块，所以只要本组动了那段文本，那两个上游组第二遍就找不到自己
的 new、却仍能找到 pristine 的 old，于是**再追加一遍**（`docs/group_recipe.md`
trap 5，Batch 21 踩过一次；这是本模块**第一个**故意破「没有组改写别的组的块」这条约定的
批次）。做法就是 Batch 21 的解法，只是这次要给**两个**组加：

| 组 | 新增探针 |
|---|---|
| `zram_recompression` | 载荷里有 `static int zram_recompress(struct zram *zram, u32 index,` → 直接 `already_present` |
| `zram_async_recompress` | 载荷里有 `static ssize_t recompress_async_store(struct device *dev,` → 同上 |

探针用的符号只有该组自己会写（5.15 任何一档都不带 zram 重压缩），所以第一遍永远照写，
只有第二遍短路。单测把「这两个组必须带自身载荷探针」钉住（`inspect.getsource`），
删掉探针当场红；本组的注册顺序也钉在两个前置组之后。

### 4. 试错记录：锚点不能靠眼睛抄

第一次跑，本组在 216 上是 `blocked_by_shape`：
`required anchor missing (...:applied x5; ...:missing_anchor)`——第 6 步没锚上。
原因：`_ASYNC_ENQUEUE_OLD` 的续行照 registry 里 Batch 10-1 的写法「看着一样」抄了
**10 个 tab**，树里实际是 **9 个**（那行续行的缩进是 `_tabs()` 由 4 空格/层换算出来的，
人眼数不出来）。

教训与 AGENTS.md 里那条老话同型：**锚点必须从「已经打完前面各组的树」里逐字节取**，
不能从 registry 源码里目测。本轮取法：把 `tmp/b24_216`（当前 registry 全量打完的一棵
树）里目标片段用 `repr()` 打出来再照抄。顺带补上参考树缺的两只文件
（`Documentation/admin-guide/cgroup-v2.rst`、`block/blk.h`——`FETCH_FILES` 后来加过
它们，四档树都是旧的，导致 `step_audit` 直接报「reference tree is missing」）。

### 5. 验证

- 四档全绿（167/178/194/.216）：`py_compile`、`stable_5_15_test.py`（新增
  `test_batch24_zram_max_pages`：33 项检查，含六个步骤的 trap-2 互斥、两节点语义、
  第二遍逐字节幂等、缺前置组时降级为 `blocked_by_shape`）、`step_audit`
  （core 199/200/191/191 步，**第二遍 36 组全部 already_present**，说明那两个新探针
  生效）、`implementation_audit`（新增 REQUIRED_CONTENT / REQUIRED_ABSENT /
  REQUIRED_IN_FUNCTION 三条；后者按函数切片钉「上限检查在取锁之前、减量在调用点」——
  整文件 substring 匹配看不出这两条到底落在哪个节点上）、`smoke.sh`（两遍 + 回滚；
  167 档 pass1 `{'applied': 36}`，四档 pass2 全 `already_present`）。
- `GROUP_COUNTS` core 35 → **36**；`module.conf` 0.28.0 → **0.29.0**。
- companion：`zram.recomp.max_pages=16384`（= 64 MiB 页）进 `tunables.conf` /
  `abk_known_keys` / supervisor / `action.sh pass` / status 行；
  `tools/zram_recompress_trigger.sh` 加 `--max-pages N`，**不给这个选项时写出去的
  pass 字符串与改动前逐字节相同**（老内核行为不变，单测钉住），给了则
  `type=idle threshold=N max_pages=M`。模块版本 v0.7.0 → **v0.8.0**
  （versionCode 9 → 10）。四只 companion 脚本 `bash -n` + `sh -n` 全过（mksh 的
  真机复测留待下次装机；本轮改动不含算术，也没有 awk 单引号串）。
- 本地四档替代不了的仍是编译：本批引入 C，CI 记录见本节末尾/下一批。

### 6. 已知边界（写清楚，不留惊喜）

- 扫描从 index 0 起，**封顶后尾部拿不到机会**——这是上游同款行为，不是本模块的选择。
  缓解来自语义本身：一次尝试会清掉该条目的 `ZRAM_IDLE`，而 companion 的标记步骤按
  「多久没被访问」重新打，所以被尝试过的条目不会立刻重新变成候选，后续趟次自然往后走。
  要一口气把整盘压完就写 `zram.recomp.max_pages=0`（= 不发这个参数）。
- 上限是「尝试数」，所以 `type=huge` 这类大条目多的时候一趟的 CPU 差异仍然很大；
  `zram.recomp.threshold` 才是管那个的旋钮。
- 老内核收到 `max_pages=...` 会**静默忽略**（未知参数在解析循环里就是不匹配、继续下一
  个），所以 companion 的默认值对旧内核无害，但也**不会**在旧内核上产生上限。
  `--status` 与 `tunables.conf` 注释都明说了这一点。
- 本批之后 plan.md 的「溯源完成未落地」清单为空；剩下的都是需要新审计类型的多批次项目
  （per-VMA locks 读侧核）、或要新基线才能验的小项。

### 7. 编译门禁（ABK CI run 34891009037，success）

本批引入 C（`kstrtoull` 解析 + 每趟计数），本地四档审计看不到编译，以 ABK CI 为准：

- `编译内核` job run **34891009037**（同批双胞胎 34890998139），22m18s，`success`；
- 日志里的三件自证：`head_log: bb4c36d feat(core): Batch 24 -- recompression pass cap
  max_pages (v0.29.0)`（编的就是这个提交）、`[ABK module] version: 0.29.0`（版本进到了产物里）、
  `stable_backport_core/zram_recompress_max_pages: applied`（本组真的落在树上）。

一处更正：本节先前给出的另一个号 **34897210323 不存在**，那是笔误。取号的正确方式不是记号，
是把 run 的日志 grep 一遍、确认 `version:` 与 `head_log:` 跟自己的 HEAD 对得上——对不上就说明
那次编的不是这份代码，绿灯也无意义。

<a id="batch-23"></a>

## Batch 23(v0.28.0)

起因：Batch 21/22 的 CI 编译门禁（run 34876820533）**失败**，但失败点不在 PSI —— 而是
`drivers/block/zram/zram_drv.c` 里 Batch 17 的 compressed-writeback 辅助函数：

```
zram_drv.c:2098: error: no member named 'bdev' in 'struct zram'
zram_drv.c:2114: error: no member named 'bd_reads' in 'struct zram_stats'
zram_drv.c:2163: error: no member named 'wb_compressed' in 'struct zram'
```

### 1. 根因不是代码，是**调度载荷**

`struct zram` 的 `bdev`/`backing_dev`/`wb_limit_*`/`wb_compressed` 与 `struct zram_stats` 的
`bd_count/bd_reads/bd_writes` 全都在 `#ifdef CONFIG_ZRAM_WRITEBACK` **里面**（zram_drv.h），
而树里的 `gki_defconfig` 根本没有 ZRAM 的任何符号 —— 这个配置由 ABK 的 `use_zram` /
`custom_kernel_options` 注入，**默认不带** `CONFIG_ZRAM_WRITEBACK`。上一次跑绿（run 34871776161）
的 dispatch 带 `custom_kernel_options: "CONFIG_ZRAM_WRITEBACK=y"`，而仓库里存着的
`.commandcode/dispatch.json` 是**旧版**（该字段为空），复用了它 —— 于是模块在一份关闭了
writeback 的树上编译，Batch 17 加的那几个辅助函数就找不到字段了。

**但这暴露的是模块自己的问题，不是 dispatch 的问题**：模块把 `CONFIG_ZRAM_WRITEBACK` 当作
**可选 tier**（只有 `ABK_515_DEFCONFIG_ROM=1` 才打开，默认关），那么配置关掉时它应当**照常编译**
（特性随之消失），而不是把整个内核编译搞坏。上游自己的 writeback 代码就是带着这个 `#ifdef` 的，
Batch 17 加的三个块漏了。

### 2. 修复（把新增块放进同一道门）

| 位置 | 修复 |
|---|---|
| `_C_READ_NEW`（Batch 17 `zram_compressed_writeback`） | 新增的 `struct abk_zram_rb_req` + 四个 helper + `abk_zram_bvec_read()` 调度器整体包进 `#ifdef CONFIG_ZRAM_WRITEBACK` … `#endif`，紧接在**原函数头之前**闭合 |
| `_C_CALL1_NEW` / `_C_CALL2_NEW` | 两处 `__zram_bvec_read()` → `abk_zram_bvec_read()` 的重定向加 `#ifdef/#else/#endif`：配置关掉时回落到**pristine 那一行**（那时 WB slot 与 `wb_compressed` 都不存在） |

配置**打开**时编译结果与修复前逐字相同（`#ifdef` 透明），配置**关掉**时新增块整体消失、调用点回落
到上游原句 —— 也就是那份文件在该区域回到 pristine 形态。

### 3. 新增一道门禁：**配置门内的符号引用**

四道文本门禁全都只跑"树"，从不经过预处理器，所以这个失败它们**都看不见**（实测：报错前它们四档全绿）。
本批在 `tests/implementation_audit.py` 增加一张 `CONFIG_GATED_REFERENCES` 表与一个检查：
把 pristine 与 patched 做行级 diff，凡是**模块新增/改写**的行里出现只在该 CONFIG 门内声明的符号
（`zram->bdev`、`zram->wb_compressed`、`zram->stats.bd_*`、`zram->wb_limit_*`、`abk_zram_bvec_read(` …），
就必须有同一道门包着它，否则审计失败并打印行号。双向验过：修复后的树 0 条；把门故意铲掉后
立刻报 24 条（含 CI 那 4 行）。

### 4. 验证与后续

- 本地四档：`py_compile`、`stable_5_15_test.py`（新增 `test_batch23_zram_writeback_guard`）、
  `step_audit`、`implementation_audit`（含新检查）、`smoke.sh` 全绿。
- 修好的 dispatch 载荷已写回 `.commandcode/dispatch.json`（`custom_kernel_options:
  "CONFIG_ZRAM_WRITEBACK=y"`），并且**这一次要跑两种配置**才叫验完：带该选项的一次证明新代码与
  主路径没被改坏，不带该选项的一次证明"配置关掉也能编过"这个修复本身。run 记录见下一批或
  Batch 21 节末尾。
- 教训已写进 `AGENTS.md` 与 `docs/group_recipe.md`：**模块可以引用的符号必须是"无论如何都存在"的**，
  只在某个 CONFIG 门内存在的字段/函数，引用它的新增文本必须自己带上同一道门；树级文本门禁
  对这类错误没有分辨力。
- **本批之后 `custom_kernel_options` 不再是"能不能编过"的前提**：带不带 `CONFIG_ZRAM_WRITEBACK`
  都能编译（差别只是 compressed writeback 特性在与不在）。所以那个陈旧载荷的坑也随之消失，
  但要**真正跑到**那条 code path，dispatch 里仍需带上该选项（这也是两种配置各跑一次的原因）。
  dispatch 载荷本身在 `.commandcode/` 下（该目录被 `.gitignore` 排除），需要复现时按上面两行填
  `custom_kernel_options` 即可。

<a id="batch-22"></a>

## Batch 22(v0.27.0)

起因：Batch 21 之后，6.1 来源线 backlog 上只剩两条 —— per-VMA locks（真·架构项目）与本批这条
**PSI 内部同步**。本批把后者结掉：**TSK_ONCPU 从"任务计数"改成 state mask 里的一位**
（android14-6.1）。（未发布前就已推送的 `psi_oncpu_state_mask` 组，见 `GROUP_COUNTS` perf 21 → 22，
`module.conf` 0.26.0 → **0.27.0**。）

### 1. 为什么这不是"纯 refactor"

5.15 把 ONCPU 当成第 5 个任务计数（`psi_group_cpu::tasks[NR_ONCPU]`），于是：

- **它本来就不是计数**：一个 CPU 上只可能有一个任务在跑，计数器的唯一用途是让
  `test_state()` 能算"有 runnable 但没人跑"；一旦中途迁移/重排，计数就可能与事实不一致 ——
  这正是「`psi: task underflow!`」那类 splat 的来源；
- **它逼出了一个谎**：`psi_task_switch()` 设置 @next 的 ONCPU 时，无法从计数本身判断"这个祖先
  是不是 @prev 也占着"，于是 5.15 额外比较 `prev->psi_flags == next->psi_flags`（`identical_state`）
  来决定是否提前停 —— 状态相同才敢停，不同就一路设到根，靠 prev 分支再把计数减回去。
  ONCPU 变成位之后**不需要这个比较**：位是幂等的，设到已经置位的组就说明到了共同祖先，直接停。

换句话说：Batch 22 消掉的是一个真实的不一致窗口 + 一处为绕过它而写的启发式，而不是换个写法。

### 2. 落地明细

| 文件 | 改动 |
|---|---|
| `include/linux/psi_types.h` | 删 `NR_ONCPU` 枚举项与其注释；`NR_PSI_TASK_COUNTS` 5 → **4**；`TSK_ONCPU` 改为 `(1 << NR_PSI_TASK_COUNTS)`；新增 `PSI_ONCPU (1 << NR_PSI_STATES)` |
| `kernel/sched/psi.c` | `test_state()` 增 `bool oncpu` 形参（CPU_SOME/FULL 改问它）；`psi_group_change()` 开头按 clear/set/carry 三态设置 ONCPU 位并从计数循环里摘掉；underflow splat 少一个计数；memstall FULL 改看 `state_mask & PSI_ONCPU`；`psi_task_switch()` 去掉 `identical_state`、改探 state mask 的位；尾部条件 `if (sleep)` → `if ((prev->psi_flags ^ next->psi_flags) & ~TSK_ONCPU)` |

三条设计点：

1. **仍然不引入 `psi_group::parent`**：5.15 的 `iterate_groups()` 就是 cgroup 树走查，位化之后
   "提前停"只需要探位，父链依旧没有存在理由（`struct psi_group` 内嵌在 `struct cgroup` 里，
   加成员会移动布局）。
2. **尾部条件必须一起改**。提前停变得更容易命中（不再要求状态相同），所以"除 ONCPU 之外的
   差异"必须继续向共同祖先之上传播 —— 这正是 6.1 把 `if (sleep)` 换成
   `(prev->psi_flags ^ next->psi_flags) & ~TSK_ONCPU` 的原因；只改前半段会丢状态。
3. **与 Batch 21 的开关同一处文本**：`cgroup.pressure` 关账分支原本写 `groupc->state_mask = 0;`，
   位化后 ONCPU 是"状态"的一部分吗？——**要保留**（重开时靠它重建，6.1 同样写
   `groupc->state_mask = state_mask;`）。这条跨组编辑是安全的，因为 Batch 21 的组自带形状探针
   （`cgroup.pressure` 在 cgroup.c 里），第二遍不会重复注入 —— 也正是 Batch 21 那条陷阱 5 的
   第一个实际用例。

### 3. 未移植的一处（有意）

6.1 的 `psi_group_change()` 里还有一句 `lockdep_assert_rq_held(cpu_rq(cpu));`。它属于另一处
上游改动（把"调用者必须持 rq 锁"变成机械断言），本模块的调用点里 `psi_cgroup_restart()` 持锁、
`psi_task_change/switch` 由 scheduler 持锁，但把这条断言一起搬进来等于给全部路径加一个无法在
本仓库内证明的前置条件 —— 故记录在案、不移植。

### 4. 验证

- 本地四档（167/178/194/216）`step_audit`/`implementation_audit`/`smoke` 全绿；本组四档都
  `applied`（无 `PRE_APPLIED`/`KNOWN_DEBT` 变化）。
- 新增单测 `test_batch22_psi_oncpu_state_mask`：**合成 fixture 里先跑 Batch 21 再跑本组**，断言
  ONCPU 位化、四个计数、`identical_state` 与 `tasks[NR_ONCPU]` 双消失、尾部传播条件、以及
  "关账组仍保留 ONCPU 位"，最后验两遍幂等。
- `implementation_audit` 侧新增 `REQUIRED_CONTENT`/`REQUIRED_ABSENT`/`REQUIRED_IN_FUNCTION`
  三张表：`NR_ONCPU`/`tasks[NR_ONCPU]`/`identical_state` 必须**不在**（这是本组的存在意义），
  而三个使用点（`test_state()`、memstall 判断、switch 探位）必须**在**。
- 新增 C 只有编译能证明：本批同样以 **ABK CI 编译**为最终门禁，见 Batch 21 节的 run 与本节
  追加的 run。

### 5. PSI 家族结清后的下一步：per-VMA locks 实测结论

backlog 上只剩 **per-VMA locks** 与 DAMON sysfs（`[~]`，价值已经评过）。本轮顺手给它做了实测探针
（`tmp/ref515mm` vs `tmp/ref61mm`，同一批文件两边取）。三条结论，**前两条与旧记载不同**：

1. **KMI 不是阻塞点**：5.15 的 `struct vm_area_struct` 末尾就有 4 个 `ANDROID_KABI_RESERVE` 槽
   （`include/linux/mm_types.h:431-434`，共 32 字节），而 6.1 的方案只需要 `int vm_lock_seq` +
   `struct vma_lock *vm_lock`（锁体是**单独分配**的，不内联）—— 空间够，且用法正是模块已有的
   `ANDROID_KABI_USE` 规则。
2. **真正的工作量在写侧**：6.1 里 `vma_start_write()` 有 **42 处调用点**（仅在本次抽样的 11 个
   文件里就有），per-VMA 锁 API 合计 **83 处**（`mm/mmap.c` 27、`mm/userfaultfd.c` 17、
   `mm/memory.c` 14、`include/linux/mm.h` 15、`mmap_lock.h` 5、其余分散）。5.15 侧**一处都没有**
   （零基础设施）。真实总数还要加上本次未抽样的 `fs/userfaultfd.c`、`mm/mlock.c`、
   `mm/mempolicy.c`、`arch/arm64/mm/fault.c` 等 —— 也就是**上百处**需要正确插入写锁的 VMA
   变更点，漏一处就是**静默的内存损坏**，不是"降级"。
3. **6.1 的实现不能直接搬**：它长在 maple tree 上（`vma_lookup()`/`mas_walk()`，`mm.h` 里 4 处），
   5.15 是 rbtree —— 必须按 rbtree 时代的 RFC 形态写：`find_vma()` 在 RCU 下读 VMA，
   `vma->vm_lock_seq` 判定可读性，fault 入口仍走 `arch/arm64/mm/fault.c`。

**结论**：不是"能不能"的问题，而是**验证策略**的问题。现有四道门禁里只有 `implementation_audit`
能证明"内容在"，没有一道能证明"**没有漏掉写者**"。要动这个项目，得先加一类新审计：枚举树里所有
VMA 变更点（`vm_start`/`vm_end`/`vm_flags`/`vm_pgoff`… 的写者）并与 `vma_start_write()` 调用点
做集合比对，任何差集即失败。规模估计：`mm/` + `arch/arm64/mm/` + `fs/userfaultfd.c` 约 15-20 个
文件、100+ 步，属于"多批次项目"，不是单批 bounded graft。

**建议**：若要推进，先做**只读侧的核**（`lock_vma_under_rcu()` + `vma_start_read`/`vma_end_read` +
`vm_lock` 分配）并让写侧仍走 mmap_lock 写锁（即"per-VMA lock 只用于读，写者暂不 retouch"）——
这样可编译、可验证、fault 路径立刻受益，且**没有漏写者的静默风险**；写侧 retouch 作为后续批次，
与新审计一起落地。

<a id="batch-21"></a>

## Batch 21(v0.26.0)

起因：Batch 20 结清上游 5.15.y 来源线后，backlog 上剩下的**全是架构级**候选。本批啃掉第一条
—— android14-6.1 的 **per-cgroup PSI 开关（`cgroup.pressure`）**。

**设计输入（Batch 20 之后记录的可行性探针）**：5.15 树上 `struct cgroup` / `struct psi_group` /
`psi_group_cpu` **零 KABI 标记**（`cgroup-defs.h` / `psi_types.h` 里都没有 `ANDROID_KABI_*`），
对照 `include/linux/sched.h` 的 17 处 —— 也就是说「cgroup KMI 红线」这条理由**没有被机械检查
支撑**：它约束的是 out-of-tree 模块对 `struct cgroup` 布局的假设，不是本模块自己的 KABI 台账。
真正的约束是**布局**：`struct psi_group` 是 `struct cgroup` 的**内嵌成员**（其后还有
`struct cgroup_bpf bpf;`、`atomic_t congestion_count;`、`struct cgroup_freezer_state freezer;`
和柔性数组 `u64 ancestor_ids[];`），所以 ACK 6.1 的 `bool enabled` 加不进任何一方，开关只能
复用已有的位宽空间；而 5.15 的 `iterate_groups()` 本来就走 cgroup 树，6.1 新加的 `parent`
指针也不需要。

于是「cgroup KMI 红线」剩下的唯一约束就是**别动布局**：本批用 cgroup 自己的 `flags`
（`unsigned long`）承载状态位 `CGRP_PSI_DISABLED`，两个结构体一个字节都不动。
`module.conf` 0.25.0 → **0.26.0**，`GROUP_COUNTS` perf **20 → 21**。

### 1. 落地：psi_cgroup_pressure_switch（android14-6.1）

语义按 ACK/上游 cgroup-v2.rst `cgroup.pressure` **逐条对齐**：

- **非层级**：关一个 cgroup 不影响其后代，也不需要从 root 逐级开启；
- **关掉后仍然数任务**：`psi_group_change()` 保留 `groupc->tasks[]` 更新（上层与下层都要读这些
  计数），只跳过 `test_state()` 推导与 `record_times()` 计时，然后 `write_seqcount_end()` 直接
  返回；开关是在 state mask 推导处生效的，不是在某个热路径到不了的 helper 里；
- **重新打开要重建**：`psi_cgroup_restart()` 对**每个 possible CPU**加 rq 锁，调
  `psi_group_change(group, cpu, 0, 0, cpu_clock(cpu), true)`，用留下来的计数重算 state mask 并
  重启状态时钟（与 6.1 同形，`for_each_possible_cpu` 而不是 online，否则关掉期间离线的 CPU
  会带着旧 mask 复活）；
- **关掉就没有压力数据**：`psi_show()` 与 `psi_trigger_create()` 返回 `-EOPNOTSUPP`。

| 位置 | 改动 |
|---|---|
| `include/linux/cgroup-defs.h` | `CGRP_KILL` 之后新增 `CGRP_PSI_DISABLED`（**位**，不动任何偏移） |
| `kernel/sched/psi.c` | `psi_system_accounting_disabled` + `psi_group_enabled()`（`container_of` 反查 cgroup）；`psi_group_change()` 开关分支；`psi_account_irqtime()` IRQ 走查跳过；`psi_show()`/`psi_trigger_create()` 拒绝；`psi_cgroup_accounting_enabled/set()` + `psi_cgroup_restart()` |
| `include/linux/psi.h` | 三个新入口声明（`#ifdef CONFIG_CGROUPS` 内，与 `psi_cgroup_alloc()` 同块） |
| `kernel/cgroup/cgroup.c` | 改名 `cgroup_pressure_write()` → `pressure_write()`（与 6.1 同名，4 步全部 required）；新增 `cgroup_pressure_show()/cgroup_pressure_write()`；`cgroup_base_files[]` 增加 `cgroup.pressure` 条目 |
| `Documentation/admin-guide/cgroup-v2.rst` | 新增 `cgroup.pressure` 手册节（上游措辞 + 本实现的两条差异说明） |

三条设计判断，以及为什么：

1. **root cgroup 走 `psi_system`**。5.15 的 `cgroup_psi()` 只是 `&cgrp->psi`，
   `iterate_groups()` 又**永不返回 root 自己的组**（root 没有 parent），root 的 `*.pressure`
   文件由 `cgroup_ino(cgrp) == 1 ? &psi_system : &cgrp->psi` 兜住。因此 `psi_system` 没有
   cgroup 可挂旗标，它的开关状态落在 psi.c 的静态变量上 —— 这是 6.1 `psi_system.enabled` 的
   等价物，不是第二条真值来源（cgroup 侧只有一个 bit）。
2. **不隐藏压力文件，改为 `-EOPNOTSUPP`**。6.1 用 `kernfs_show()` + `KERNFS_HIDDEN` +
   `cgroup_file_show()` 把 `*.pressure` 从目录里摘掉，而这三个机制**正是随本特性一起进树的**
   （5.15 的 kernfs 里没有它们，已核对 `fs/kernfs/dir.c` 与 `include/linux/kernfs.h`）。为了一个
   目录可见性的 nicety 去移植 VFS 层隐藏机制，收益与风险不成比例；读一个关了账的 cgroup 得到
   `EOPNOTSUPP` 而不是**冻结的旧数字**，对消费者是同一个信号。手册节把这条写明。
3. **`psi_types.h` 保持不动**，并把它钉进单测与审计：本组 `files` 里**没有**
   `include/linux/psi_types.h`（单测直接断言这一条），`REQUIRED_ABSENT` 再钉死
   `psi_types.h` 不得出现 `\tbool enabled;`、`cgroup-defs.h` 不得出现 `struct psi_group *psi;`
   与 `psi_files[`。

### 2. 这次改动暴露出的**陷阱 2 变体**（已写进 `docs/group_recipe.md`）

本组要改写 `psi_irq_tracking`（Batch 3）**自己加进去**的那段 IRQ 走查文本，于是它的 `new` 块
在第二遍扫描时不再逐字存在，而 `old` 锚点仍在 —— 它**又追加了一遍整个函数**，树里出现两份
`psi_account_irqtime()`。`step_audit.py` 的第二遍断言当场抓住（`psi_irq_tracking reported
applied on the patched tree, expected already_present`）。修法是给 `psi_irq_tracking` 加形状探针
（`psi_account_irqtime` 在 `psi.c` 里即 `already_present`）：`apply_steps` 是事务性的，「函数在」
就等于「本组全在」。规则：**后置组只要改写前置组新增的文本，前置组就必须有探针**，否则第二遍
不是幂等而是重复注入。

### 3. 验证

本地四档（167/178/194/216）全绿：`python3 -m py_compile scripts/*.py tests/*.py`、
`stable_5_15_test.py`（新增 `test_batch21_psi_cgroup_pressure_switch`：合成 fixture 跑满 15 步 +
KMI/顺序/幂等断言）、`step_audit.py`、`implementation_audit.py`、`smoke.sh` 各四遍；
`smoke.sh` 四档 pass1 本组都 `applied`（216 行整体 `13 applied + 8 already_present`），两遍
幂等且回滚字节一致。`config_gate_audit.py` **不需要复跑**：本组没有引入任何新的 CONFIG 门
（唯一新增的 `#ifdef` 是既有的 `CONFIG_CGROUPS`），门禁结论不变。

顺手修掉两处存量缺口（都是这套门禁自己藏着的）：

1. `tests/stable_5_15_test.py` 的「released version」钉子还停在 **0.23.0** —— Batch 19/20 各升
   一次版本都没跟，也就是这套单测**已经红了两批**而没被当成失败读；本批跟到 0.26.0。
2. `step_audit.py` 的 `/* */` 平衡检查对**所有**被改文件生效。本批第一次改 `.rst` 文档，
   而文档里的 `/proc/pressure/*` 会贡献一个未闭合的 `/*` —— 检查已限定在 `.c/.h/.S`：该检查
   的语义只对 C 源码成立，对纯文本文档是噪声。

新增 C 只有编译能证明，所以本批次仍以 **ABK CI 编译**为最终门禁（本地 WSL 已按需关闭），
run 记录见 Batch 22 前后追加的 `CI 编译门禁`条目。

<a id="batch-20"></a>

## Batch 20(v0.25.0)

起因：本批把 survey 的「Deferred backlog」清账 —— 5.15.167→.218 里剩下的候选只有三条，
本批**落地两条**、**证伪一条**，至此上游 5.15.y 这条来源线没有未结候选。
`module.conf` 0.24.0 → **0.25.0**，`GROUP_COUNTS` perf **19 → 20**（Batch 19 已把 18 → 19）。

### 1. 落地：blk_mq_quiesced_elevator_switch（`9646443f28f3`，5.15.209）

上游 `8237c01f1696`（2022）。队列重初始化时 `blk_mq_elv_switch_none()/back()` 走的是
`elevator_switch_mq()`（只 freeze 队列，**不** quiesce），而 hctx 的 `run_work` 仍可能在跑，
于是它可能拿到正在拆的 elevator 指针 —— 上游给的现场是 `kyber_has_work()` 空指针 panic，
调用栈正是 `blk_mq_run_work_fn`。改成 `elevator_switch()`（quiesced 版）后，两者互斥。

实现是**三条链一起改**（改名 → 使用点，全部 `required`，事务性）：

| 文件 | 改动 |
|---|---|
| `block/elevator.c` | `int elevator_switch_mq()` → `static int`；`static int elevator_switch()` → `int` |
| `block/blk.h` | 声明 `elevator_switch_mq()` → `elevator_switch()` |
| `block/blk-mq.c` | 注释 + 两个调用点 `elevator_switch_mq(q, NULL/t)` → `elevator_switch(q, NULL/t)` |

半改一半是**链接错误**（blk.h 声明了没人定义的函数），更糟的是留下一个已无人调用的非 static
`elevator_switch_mq()`，所以没有可选步。

- **上游形态改写，无 marker**：`.209` 之后的基线自己就是目标形态，`already_present` 探针落在
  改写后的调用点上（`elevator_switch(q, NULL);`）。
- **陷阱 1**：`int elevator_switch(struct request_queue *q, struct elevator_type *new_e)` 是
  pristine 里 `static int elevator_switch(...)` 的**子串** —— 直接 replace 会短路成
  `already_present`，编辑永远不落地。改为把上一行注释尾 ` */` 一起锚进 old/new 才生效。
- survey 原先的延后理由「与 ABI 套件改写的 elevator 路径重叠」**自 Batch 15 起作废**：
  套件禁止共注入（`AGENTS.md` 红线），而本模块收编的 `blk_mq_async_depth` 占的是
  `__blk_mq_alloc_request()` / `blk_mq_init_allocated_queue()` / `blk_mq_update_nr_requests()`，
  与本组无交集。

### 2. 落地：sched_steal_time_excess_drop（`56135262c1f9`，5.15.179）

`update_rq_clock_task()` 在 steal time 超过本次 delta 时会把超出部分**记到未来**追赶
（`rq->prev_steal_time_rq += steal;`）。读 elapsed 与采样 steal 之间存在窗口，在那里被抢占
就会造出「steal > delta」——而这份多出来的 steal 会**记到下一个任务头上**。宿主挂起时
`clock_task` 会一直冻住、正在跑的任务一直跑。上游的处置是**直接丢弃**超出量。

本批落地的文本与上游逐字一致（样例见 `research/upstream-5.15.y/patches/56135262c1f9.patch`）。

**价值边界（写在最前面，别误读为普遍收益）**：整块代码在
`CONFIG_PARAVIRT_TIME_ACCOUNTING` 之下（GKI defconfig 里**是** `=y`，因为同一份 image 会以
KVM/AVF guest 身份启动），并且还在 `static_key_false(paravirt_steal_rq_enabled)` 之下 ——
后者只有**通告 steal time 的 hypervisor** 才会打开。所以：

- 裸机上该 static key 恒为关，本组是**构造性 no-op**（行为逐字节不变）；
- 作为 guest 运行时它才生效：宿主挂起期间不再冻结 `clock_task`，也不再把这笔 steal 记给下一个任务。

### 3. 证伪：sched_to_ratio_u64（`64d9b734b6fe`，5.15.210）—— 在 arm64 上是 no-op

`to_ratio()` 由 `unsigned long` 改 `u64`、`tg_rt_schedulable()` 的 `total/sum` 由 `unsigned long`
改 `u64`。commit 自己写明收益场景：**32 位构建**（`unsigned long` 32 位时会截断/回绕）。
本模块只跑 arm64（GKI 侧只认 `arch/arm64/configs/gki_defconfig`），LP64 下 `unsigned long` 就是
64 位，三行改动**不改变任何一处的位宽或取值**。为一个不可能发生的截断去改三个文件、并给
`to_ratio()` 树内唯一的调用链留下与上游不同的类型拼写 —— 与 survey §「churn without value」
同类，**按政策排除**并记录在此，不再重议。

`newidle_balance` 改名（.196）、iov_iter 初始化器改名（.210）、inode sysctls 文件搬动（.179）
维持原判：无用户可见价值的 churn。

### 4. 门禁与 fixture 缺口（本批唯一一次「审计全绿但 smoke 红」）

新增组第一次跑 smoke 时：`step_audit` / `implementation_audit` 四档全绿，167/178/194 的 smoke 却
报 `stable_perf_backport pass1={{'applied': 18, 'blocked_by_shape': 1}}` —— 因为 smoke 有**自己第三份**
文件清单 `SMOKE_FILES`（与 `tests/fetch_sublevel_tree.sh` 的 `FETCH_FILES`、
`tests/step_audit.py` 的 `AUDIT_FILES` 并列），新组要的 `block/blk.h` 不在里面。
216 之所以没红：本组的 `already_present` 探针在触碰 blk.h 之前就短路了 —— 正好演示了
「探针先于锚点」的价值。三处清单已同步加上 `block/blk.h`，`FETCH_FILES` 的 gap-fill 语义
（已有文件不重下）使重取只补这一个文件。

本批新增的门禁：

- `tests/stable_5_15_test.py`：新增 lts KABI 形态 fixture（槽 1 被 `user_dumpable` 占用 → 认 2..8 run），
  并断言该形态仍取槽 8、且不碰槽 1。
- `tests/implementation_audit.py`：三个新组的 `REQUIRED_CONTENT` / `REQUIRED_ABSENT`
  （改名三面一致、`elevator_switch_mq` 从 blk-mq.c 与 blk.h 消失、
  `rq->prev_steal_time_rq += steal;` 消失、per-CPU kstack 变量消失）。
- `tests/smoke.sh`：两条新断言（`elevator_switch(q, NULL);`、`rq->prev_steal_time_rq = prev_steal;`），
  两者在四档基线上都成立（本模块写入或基线自带）。

### 5. 四档基线状态（本地审计）

| child | 167 | 178 | 194 | 216 |
|---|---|---|---|---|
| stable_backport_core (35) | applied 35 | applied 35 | applied 32 / already 3 | applied 29 / already 6 |
| stable_perf_backport (20) | applied 20 | applied 19 / already 1 | applied 17 / already 3 | applied 12 / already 8 |
| stable_display_fix (1) | already 1 | already 1 | applied 1 | applied 1 |

`step_audit` / `implementation_audit` / `smoke.sh`（两遍幂等 + 回滚字节一致）四档全部通过。

### 6. config_gate_audit：第一次用**真机** `.config` 跑通

`tests/config_gate_audit.py` 是唯一需要**构建产物**的门禁（它 diff 每个文件的 `.abk-orig` 快照，
把「本模块新增的 CONFIG 门」与「新增代码落在的既有门」逐条归属，再拿 `.config` 判定死活）。
此前它只在本地 WSL 构建上跑过，而本轮 WSL 已按需求关闭。改用**设备上正在运行的那个内核**的
`/proc/config.gz` —— 那正是 ABK CI run 34863020987 用当前 tier 构建、并已刷入 `boot_a` 的产物
（`5.15.216-android13-8-g5bfe2b8c1439`，含 `custom_kernel_options=CONFIG_ZRAM_WRITEBACK=y`）。
证据文件：`research/config_audit/vermeer-5.15.216-ci.config`（7016 行，8 个 `ABK_*` 符号，
provenance 见同目录 README）。

针对 `.216` 打过补丁的树运行结果是 **`CONFIG GATE AUDIT OK`**：

- **class A** 36 条本模块新增的门行 —— 符号全部为 on；
- **class B** 22 个「新增代码落在其中的既有门」—— 全部为 on；
- 两个 `DARK_GATES` 仍是原样记录（`CONFIG_ZRAM_MEMORY_TRACKING` 的 `#else` 分支、
  `CONFIG_NO_HZ_FULL` 的掩码细化），都带理由，非失败。

这条门禁的价值不在「又绿了一次」，而在于它**独立于本地构建**：只要手上有一份跑着本模块的
内核，就能复核「有没有哪段 graft 被 `.config` 编译掉了」。

### 7. 编译门禁（ABK CI run 34871776161，success）

本轮改动推送到 `origin/main` 后（`8a73e95`）用 ABK CI 复跑了一次完整构建，结论 **success**，
模块报告与本地审计逐条一致：

```
[ABK stable_515_backport] stable_perf_backport/sched_steal_time_excess_drop: already_present
[ABK stable_515_backport] stable_perf_backport/randomize_kstack_pertask: applied
[ABK stable_515_backport] stable_perf_backport/blk_mq_suspend_wakeup_abort: already_present
[ABK stable_515_backport] stable_perf_backport/blk_mq_quiesced_elevator_switch: already_present
[ABK stable_515_backport] stable_perf_backport: {"already_present": 8, "applied": 12}
Applied custom kernel option: CONFIG_ZRAM_WRITEBACK=y
```

`no member named` 0 条、` error:` 0 条（日志里 7 处 `FAILED` 全部是 workflow 源码/环境变量名，
不是构建失败）。新组的改名链（`elevator_switch` 三面）与 steal-time 文本都在真实编译里过了。

<a id="batch-19"></a>

## Batch 19(v0.24.0)

起因：`plan.md` 里 Batch 5 记下的两个「.211（android13-5.15-lts）遗留阻塞」是**唯一还剩的
降级组**：整个模块只有这两组在滚动 lts 分支上报 `blocked_by_shape`（`tests/sublevel_matrix.py`
的 `KNOWN_DEBT`）。本批逐个定位**为什么锚点失配**，两组都能落地 —— 一个是真缺一条形态分支，
另一个是探针写错了对象。`module.conf` 0.23.0 → **0.24.0**，`GROUP_COUNTS` perf **18 → 19**，
`KNOWN_DEBT` **清空**。

### 1. randomize_kstack_pertask：不是「已自带」，是锚点认不出这个形态

lts 从 `5.15.211` 起，AOSP 把 `task_struct` 的 KABI 槽 1 占成了 `user_dumpable` 位域：

```c
	ANDROID_KABI_USE(1, struct {
		/* Save user-dumpable when mm goes away */
		unsigned	user_dumpable:1;
		});
	ANDROID_KABI_RESERVE(2);
	...
	ANDROID_KABI_RESERVE(8);
```

于是 `ANDROID_KABI_RESERVE(1)..(8)` 这条八连锚**在这条分支上根本不存在**（2..8 才是空闲 run），
而 `_sched_h_kstack_step()` 当时只会两种形态：八连 run → 槽 8、SysVIPC 形态（`USE(6, sysv_sem)`）
→ 槽 5。两者都不匹配 → `blocked_by_shape` → **per-task kstack 随机化在整条 lts 分支上一直没被登记**
（这正是 trap 4 的形态：早返回的探针让一整组永远不跑）。

修复：新增第三条形态分支（探针 `ANDROID_KABI_USE(1, struct {` + `user_dumpable:1;`），认 2..8 run，
仍然占**槽 8**，于是 `tests/smoke.sh` 里那句 `ANDROID_KABI_USE(8` 的断言在四档基线上一致成立。
`_verify_kstack_member()`（成员必须落在 `struct task_struct` 内）继续把关。

### 2. blk_mq_suspend_wakeup_abort：内容早就在，锚点盯错了那一行

lts 分支**已经带了** `8fe7de5d1c7f`（5.15.198）的全部 payload：`pm_wakeup_pending()` 逃逸、
`clear_bit(BLK_MQ_S_INACTIVE)`、`ret = -EBUSY`、`return ret`。唯一差别是 AOSP 把
`#include <linux/suspend.h>` 包在 `#ifndef __GENKSYMS__` 里（靠这个保持 CRC 不变），
而本组的第一个 `required` 步锚的是**未包裹的 include 对** → 整组 `blocked_by_shape`，
报的却是「锚点缺失」，读起来像缺功能。

修复：改为**探针 payload 本身**（四行 `if (pm_wakeup_pending()) {...}` 文本），命中即
`already_present` 且一个字节都不写；216 行因此从 `KNOWN_DEBT` 移到 `PRE_APPLIED`。
该探针同时覆盖第二遍幂等（自己的 graft 也是同一段文本）。

### 3. 结论：`KNOWN_DEBT` 为空

`tests/sublevel_matrix.py` 的 `KNOWN_DEBT` 现在是空表 —— **每个 child 的每个组，在四档受支持
基线（167/178/194/216）上都必须真的落地或真的是基线自带**，没有任何「已知降级」可以借道。
`smoke.sh` 的注释同步改写：它过去写着「矩阵记录了 .211 的已知债」，现在这句不再成立。

### 4. 编译门禁（ABK CI run 34871776161，success）

ABK CI 在本轮模块树（`8a73e95`）上跑完，**这条 lts 分支真的编译通过**，模块自己的报告与本轮
本地审计逐条一致：

```
[ABK stable_515_backport] stable_perf_backport/randomize_kstack_pertask: applied
[ABK stable_515_backport] stable_perf_backport/blk_mq_suspend_wakeup_abort: already_present
[ABK stable_515_backport] stable_backport_core: {"already_present": 6, "applied": 29}
[ABK stable_515_backport] stable_perf_backport: {"already_present": 8, "applied": 12}
[ABK stable_515_backport] stable_display_fix: {"applied": 1}
```

`no member named` 0 条、` error:` 0 条 —— 也就是新的 KABI 形态（`ANDROID_KABI_USE(8, u32
kstack_offset)` 落在这条分支的 2..8 run 上）不只是审计里「结构平衡」，而是**真的编过**。

### 5. 诚实边界

- 本地审计用的是 `build/abk-trees/216` 这份**只含 75 个被触碰文件**的参考树（gitiles 抓取），
  不是完整的 lts 源码树；编译证明来自上面的 CI，不是这条参考树。

<a id="batch-18"></a>

## Batch 18(v0.23.0)

起因：Batch 17 的真机验证在最后发现一个**与本批 graft 无关、但决定它在设备上是否可用**的缺口：
Enforcing 下 loop worker 读写 zram 后备文件被拒（`avc: denied { write } ... scontext=u:r:kernel:s0
tcontext=u:object_r:zram_data_file:s0`），每页退化成 `-EIO`，写回**报成功却一页都不搬**。
本批把这条路径打通。**本批不含任何 `PatchGroup`**：它只改 distribution asset（companion 模块）、
文档与测试，因此 `GROUP_COUNTS` / `sublevel_matrix.py` 不动，内核树一行不改。
`module.conf` 0.22.0 → **0.23.0**；companion **v0.6.2 → v0.7.0**（versionCode 8 → 9）。

### 1. 为什么内核侧无解、必须由模块解决

- 被拒的一方是**内核线程**（loop worker）：不论谁 `losetup` 打开文件，读写的 `current` 都是
  `u:r:kernel:s0`，而 AOSP/ROM 策略里**没有** kernel 域对 `zram_data_file` 的 file 规则。
- 失败形态是**静默**的：`alloc_block_bdev()` 返回的块在写失败后立刻 `free_block_bdev()` 归还，
  `writeback_store()` 仍返回成功，`bd_stat` 停在 `0 0 0`。Batch 17 里 ROM 自己挂在 zram0 上的
  `loop49` 从开机起就是这个状态。
- 换文件上下文也一样（`shell_data_file` 同样被拒），所以这不是「文件放错地方」，而是策略缺口。
- 这是**设备策略**，不是内核代码：内核树里的 graft 表达不了它；而「只打开 config tier」正是当初
  产生这个静默 no-op 的原因。所以修复落在 distribution asset 上，与 Batch 11 起的 companion 定位一致。

### 2. 方案：一条最小权限 allow + post-fs-data 提交

- 新增 `ksu/abk_runtime_tunables/sepolicy.rule`，**只有一条**语句：
  `allow kernel zram_data_file file { read write }`。只给 `read`/`write` 是因为内核从不解析路径
  —— 文件由 root 域的 `losetup` 打开，内核域只对**已打开的文件**做 I/O，所以不需要
  `open`/`getattr`/`search`（32MiB 写回+全量读回，实测零残留 AVC 证实）。
- `common.sh` 新增 `abk_selinux_apply_rules()`，由 `post-fs-data.sh` 在
  `abk_apply_early_knobs` 之后调用：**必须在任何东西挂上后备设备之前**，因为从那一刻起被拒的是
  内核线程。管理器自己会加载模块 `sepolicy.rule` 时，这次提交是幂等 no-op（同一 `ksud` 重复
  apply 返回 0）；加不上时只记 WARN 继续，**绝不切换 Enforcing/放宽策略**。
- `action.sh status` 增加 `bd_stat` 与 `selinux` 两行：规则生效与否写在策略里、没有可读节点，
  所以「backing device 已挂 + `bd_stat` `0 0 0`」才是被拒的形态，之前没有任何一处能看到它。

### 3. 真机证据（2026-09-14，vermeer / `5.15.216-android13-8-g5bfe2b8c1439`，全程 Enforcing）

| 场景 | 结果 |
|---|---|
| 独立 zram1 + 32MiB 数据，**规则前** | `rc=1`、`bd=[0 0 0]`、`io=[0 0 0 0]` |
| 同一脚本，`ksud sepolicy apply` 最小规则后 | `rc=0`、`bd=[7690 7690 7690]`、md5 写回前后一致、**0 条 zram AVC**（batch 1 与 32 各一遍） |
| ROM 自己的 zram0 路径，16MiB 预算、**未标 idle** | `rc=0`、`bd=[0 0 0]`：没有候选页（ROM 的 daemon 从不写 `idle`，这是它的真实形态） |
| 同上，先 `echo all > idle`（模块 sweep 的做法） | `rc=1`（预算耗尽）、`bd=[4096 0 4096]`：**恰好 4096 页 = 预算**，0 条 AVC，限流归零，随后已把 ROM 的 `writeback_limit`/`_enable` 原值（2752512/1）复原 |
| 重复 apply 同一规则 | `rc=0`（幂等，不会让 post-fs-data 失败） |
| `ksud sepolicy check`（剥注释后） | 通过；`apply` 本身也能正确跳过 `#` 注释行 |
| **重启后不手工 apply**（v0.7.0 装进 `modules_update` 后 `adb reboot`） | 开机日志出现 `selinux: submitted … via /data/adb/ksud`；独立 zram1 32MiB 写回 `rc=0 bd=[7690 7690 7690]`、md5 一致、0 AVC；zram0 `bd=[0 0 0] → [1 0 1]`（该时刻 swap 内只有 1 页，`orig_data_size=4096`） —— 规则由模块在 post-fs-data 重新提交，**全程无手工 apply** |

脚本与原始输出：`research/zram/vermeer_batch17_check/b17_enforcing.sh`、`b17_rompath.sh`、
`raw/08-enforcing-before-rule.txt`、`raw/09-enforcing-after-rule.txt`、
`raw/10-rom-zram0-writeback.txt`、`raw/11-ksud-sepolicy-probe.txt`、`raw/12-post-reboot.txt`。

### 4. 门禁与遗漏

- `tests/stable_5_15_test.py` 新增 12 条断言：规则文件**恰好一条**语句、逐字等于最小 allow、
  不含 `setenforce`/`permissive`/`neverallow`/`dontaudit`/`auditallow`/`type_transition`/`allowx`、
  post-fs-data 确实提交、失败非致命、`action.sh` 报 `bd_stat`/`selinux`、规则文件进 zip、
  以及「relax SELinux」扫描把该文件也纳入。
- 设备侧 `sh -n`（mksh）通过全部 5 个脚本；`ksud sepolicy check` 解析该规则文件通过。
- **诚实边界**：`ksud sepolicy apply` 对**无法解析的符号**同样返回 0（实测：不存在的 type、
  不存在的 permission 都 rc=0），所以返回码只代表「语句已提交」，**不代表规则生效**；真正的
  判据只有 `bd_stat` 与 I/O 正确性（`action.sh status` 因此新增 `bd_stat` 一行）。规则只在
  vermeer/HyperOS 这一台设备、这一个 ROM 上验证过；换 ROM 后 `zram_data_file` 类型是否存在、
  还有哪些权限被拒需重测。
- KernelSU 的策略补丁是**内存态**，重启即失效 —— 这正是模块必须每个 boot 重新提交一次
  `sepolicy.rule` 的原因，也是本批把提交放在 `post-fs-data` 的原因（重启验证见 §3 末行）。
- Batch 17 的性能数据仍然来自 permissive 那一轮：本轮只证明 Enforcing 下路径**可用**，
  **没有**在 Enforcing 下重测 batching/compressed writeback 的墙钟与 CPU（写回路径本身没变，
  但这是推断，不是测量）。

<a id="batch-17"></a>

## Batch 17(v0.22.0)

起因：Batch 14 把 zram writeback 的**正确性**补齐后，把「writeback bio 分批 + `writeback_batch_size`」
与「compressed writeback」两项判为**延后**，理由是前者要连 pp-slot 机制一起搬、后者真正阻塞在
5.15 没有现代 zsmalloc 映射 API（`zs_obj_read_begin/end`）。本批把这两条理由逐条查证，**两条都被
证伪**，于是两项一并落地。`module.conf` 0.21.0 → **0.22.0**，`GROUP_COUNTS` core **32 → 35**。

### 1. 上游复核（联网，GitHub API + 真实 patch）

系列一 v6「zram: introduce writeback bio batching」（2025-11-22，6 patch，v6.19）：

| commit | 处置 |
|---|---|
| `f405066a1f0d` 机制 | **移植**（组 1） |
| `e828cccb72ed` `writeback_batch_size`（默认 32） | **移植**（字段/默认值→组 1，sysfs→组 2） |
| `7c929664fddf` / `a4f506c569e1` wb limit 存写锁 / 删 `wb_limit_lock` | 不移植（§5） |
| `e87ddea34567` 块分配重写 | 只取「返回前释放保留块」语义 |
| `1b1a4e4d6797` 读 slot blk_idx 持锁 | 不移植（读路径加固，非本特性依赖） |

该系列后续 Fixes 两条，均 `Cc: stable` 且 `Fixes: f405066a1f0d`：`bf62f69574b1`
（`zram_writeback_endio()` 里 `wb_ctl` 被提前释放的 UAF，2026-05-12）与 `3e8d8eb8d7f5`
（循环可带一个「已保留未提交」的 blk_idx 返回 → 该块永久忙，2026-05-26）。
**两条修复从第一行新代码起内建**，本树里不存在的错误形态自然也不会被引入。

系列二「zram: introduce compressed data writeback」（2025-12-01 投递，2026-01-21 合入 v7.0，
声明 7 patch）：

| commit | 处置 |
|---|---|
| `d38fab605c66` 机制（1/7，227+/53−） | **移植**（写侧→组 1，读侧→组 3） |
| `4c1d61389e8e` `writeback_compressed` 属性（2/7） | **移植**（组 3） |
| `ba4c3698e696` 改名 `compressed_writeback`（`Fixes: 4c1d61389e8e`） | 采用最终 ABI 名 |
| `3bf1c285dc40` 尾字节清零（`Fixes: d38fab605c66`） | **内建**（组 1 的 raw 读） |
| `bf989ade270d` read_from_bdev_async 错误传播 | 不移植（无 `Fixes:` 指向本特性） |

复核方法与边界：`search/commits?q=repo:torvalds/linux+"Fixes: d38fab605c66"` 得 **total=2**
（命中 d38fab605c66 自身与 `3bf1c285dc40`），即**唯一后续修复就是尾字节清零**；
**[Batch 32](#batch-32) 修正**：这条否定结论漏了 `b0377ee80429`（`Fixes: d38fab605c667`，
2026-03-19 合入，补丁当时就在 `research/upstream-zram/patches/` 里），见该批 §1 的三条原因；
`commits?path=drivers/block/zram/zram_drv.c&since=2026-01-20&until=2026-01-23` 拉出合入窗口
12 条提交，其中与本特性相关的只有 d38fab605c66 与 4c1d61389e8e（其余属别的系列）；系列另 5 个
成员不改 `drivers/block/zram/*.c`，属 Documentation/清理，未逐条审计（诚实边界）。
`since=2026-05-25` 的该文件全部提交（15 条）+ 本地 `research/upstream-zram/zram_drv_master.c`
（v7.3-rc3 期）逐行核对：`845 kfree_rcu(wb_ctl, rcu)`、`962 rcu_read_lock()`、
`1123-1124` 未用 blk_idx 释放、`1126` drain、`3091 wb_batch_size = 32` —— 没有更晚的修复。
研究工件：`research/upstream-zram/patches/` 补齐了此前缺失的 3 个 batching 系列成员。

### 2. 5.15 等价改写（为什么不是 cherry-pick）

| 上游机制 | 5.15 事实 | 本批改写 |
|---|---|---|
| batching 由 pp-slot 机制驱动（`zram_pp_ctl`/`zram_pp_slot`/`ZRAM_PP_SLOT`，v6.13） | 5.15 **0 命中** | in-flight 窗口用 5.15 自己的 `ZRAM_UNDER_WB` + `ZRAM_IDLE` 表达：前者让 `recompress_store()` / `abk_zram_recomp_work()` 在 slot lock 下跳过飞行中的槽，后者（`zram_free_page()` 入口清 IDLE、`idle_store()` 拒绝给 UNDER_WB 标 IDLE）就是「这个槽还是此前那一个」的可靠判据 |
| 独立 `zram_writeback_slots()` | 5.15 循环**内联在** `writeback_store()` | 保留内联，不引入上游的函数切分（那是 pp-slot 两阶段选择才需要的） |
| `zram_read_from_zspool_raw()` 用 `zs_obj_read_begin/end` | 5.15 无此 API | 用 `zs_map_object(..., ZS_MM_RO)`：`mm/zsmalloc.c:1131 __zs_map_object()` **总是**把对象拷进 per-cpu `area->vm_buf` 再返回（`1149-1154` 从两页分别 memcpy，`1156 return area->vm_buf`），而 `vm_buf` 的注释就是 "copy buffer for objects that span pages" ——**映射本身就是 bounce buffer，不需要 zsmalloc 重写** |
| `zstrm->local_copy` | 5.15 `zcomp_strm` 只有 `void *buffer`（`__get_free_pages(..., 1)` = 2 页） | 解压中转用 `zstrm->buffer` |
| `zcomp_decompress(comp, zstrm, src, size, dst)` 5 参 | 5.15 是 4 参 `zcomp_decompress(zstrm, src, src_len, dst)` | 按 5.15 4 参调用 |
| `zcomp_stream_put(zstrm)` | 5.15 是 `zcomp_stream_put(struct zcomp *comp)` | 写 `zcomp_stream_put(zram->comps[prio])` —— 本批最容易踩的「编译干净、行为错」约定 |
| 压缩槽需同时保存 obj_size + priority + WB 位 + blk_idx | `.element` 是**独立 union 成员**（`zram_set_element()` 直接写 `.element`）；`zram_set_obj_size()` 只动 `flags` 低 24 位且保留高位；priority 在 `flags` 位 30–31 | **无位域冲突**，四项共存（`zram_set_element(zram, index, req->blk_idx)`） |
| `read_from_bdev()` 增 `index` 参数（改调用点） | 调用点在 `__zram_bvec_read()` 内 = **recompression graft 的替换块**，改它会破坏该组的连续性契约 | 改为在 **pristine 的 `zram_bvec_read()`/`zram_bvec_write()`** 上做两处调用改向，指向本批自己的 dispatcher；`read_from_bdev*` 的 5 参签名**一字不动** |
| `memset_page()`（6.19 助手） | 5.15 无 | `zero_user(page, 0, PAGE_SIZE)` |

### 3. 三个组

- [x] **`zram_writeback_batching`**（组 1，8 步全 required）——`f405066a1f0d` + `bf62f69574b1` +
  `3e8d8eb8d7f5` + `e828cccb72ed` 的字段/默认值 + `d38fab605c66` **写侧** + `3bf1c285dc40`。
  新增 `struct zram_wb_ctl`/`zram_wb_req`（含 `struct rcu_head rcu`）、`init_wb_ctl()`、
  `release_wb_ctl()`（`kfree_rcu`）、`zram_account_writeback_submit/rollback()`、
  `zram_writeback_complete()`、`zram_writeback_endio()`（整体 `rcu_read_lock()`）、
  `zram_submit_wb_request()`、`zram_complete_done_reqs()`、`zram_select_idle_req()`、
  `zram_read_from_zspool_raw()`；`writeback_store()` 的声明段/页分配段/扫描循环/收尾段四处改写；
  `zram_drv.h` 增 `bool wb_compressed; u32 wb_batch_size;`（上游字段顺序），`zram_add()` 置
  `32` / `false`。
- [x] **`zram_wb_batch_size`**（组 2，3 步）——`e828cccb72ed` 的 sysfs 面 + 上限夹取（见 §5）。
- [x] **`zram_compressed_writeback`**（组 3，5 步）——`d38fab605c66` **读侧** + `4c1d61389e8e`/
  `ba4c3698e696`：`struct abk_zram_rb_req`、`abk_zram_decompress_bdev_page()`（锁内重查 `ZRAM_WB`，
  否则 `zero_user()` 清页 + `-EIO`；`ZRAM_HUGE` 不参与解压）、sync/async 读、
  `abk_zram_deferred_decompress()`（`system_highpri_wq`，因为解压可睡眠而异步读在 IRQ 完成）、
  dispatcher `abk_zram_bvec_read()`，以及 `compressed_writeback` 属性。它的 `_apply` 先探测组 1 加的
  `bool wb_compressed;`，不在则 `blocked_by_shape`——**任一组单独缺失都不会留下编不过的树**。

为什么 compressed writeback 的**写侧**并进组 1：写侧是批处理循环与 completion 里的分支，编辑它们就是
编辑组 1 的替换块，而 graft 连续性契约（见 `scripts/batch10_core_zram_async.py`）禁止后面的组这么做。

### 4. 试错记录（都留在代码注释里，供后来者避免重犯）

1. **batch14 必须重锚，而且两处都要改**。原来 `_B_POSTLOCK` 一直伸到本批拥有的
   `page = alloc_page(GFP_KERNEL);`，而 `_B_LOOP_TAIL_NEW` 的注释写着 "a blocking
   `submit_bio_wait()`"（分批后不再成立）。第一次只缩短了 `_B_POSTLOCK`（old），忘了它的
   `_B_POSTLOCK_NEW`（new）——结果 batch14 把那一行**又插了一遍**，扫描循环里出现两个
   `page = alloc_page()`，本模块的页分配步替换掉了 pristine 那份，留下了刚插入的那份：
   **所有文本审计全绿**（锚点合法、结构平衡、两遍幂等、实现审计通过），因为这是一个纯 C 级错误。
   修法是把 `_B_POSTLOCK_NEW` 一并缩短到 `backing_dev` 检查的 `}`，并把这个不变量钉进单元测试：
   *后面步骤的锚点不得出现在前面步骤的替换文本里*。
2. **组 3 的 shape probe 必须接受两种形态**（`step_audit` trap 4）。第一版探测 pristine 的
   `ret = __zram_bvec_read(..., true);`，该组自己把它改向之后，第二遍就报 `blocked_by_shape`。
   修法是两种形态都接受。
3. **审计反向 needle 会被自己的注释打败**。`submit_bio_wait`、`zs_obj_read_begin`、
   `zstrm->local_copy` 作为「不得残留」的 needle 全部被本批的解释性注释误伤（注释里按名字提到了
   上游 API），而 `submit_bio_wait` 还额外被读回路径合法的同步读命中。同一条 needle 在
   `implementation_audit.py` 与 `smoke.sh` 里各犯一次（共 4 处），最终全部改成带调用形态
   （`err = submit_bio_wait(&bio);`、`zs_obj_read_begin(zram->mem_pool`、
   `, zstrm->local_copy)`），并把「为什么带形态」写进注释与单元测试。
4. **收尾步重复释放块**（同日，由**真实构建**发现）。`_A_TAIL_OLD` 只从 `__free_page(page);` 起锚，
   而 batch14 的 `_B_LOOP_TAIL_NEW` 只到 `if (blk_idx)` —— pristine 的
   `free_block_bdev(zram, blk_idx);` 仍在，它就是那个 `if` 的 body。新文本又写了一遍同一行，于是
   编译出来的形状是：
   ```c
   if (blk_idx)
       free_block_bdev(zram, blk_idx);   /* pristine 的 body */
       /* ABK stable_515_backport: 3e8d8eb8d7f5 ... */
       free_block_bdev(zram, blk_idx);   /* 重复释放 + 缩进误导 */
   ```
   clang 以 `-Werror,-Wmisleading-indentation` 报错（`drivers/block/zram/zram_drv.c:1323`），
   这正是「引入 C 时编译器是唯一的门禁」的字面例证 —— **所有文本审计依旧全绿**。修法是把 pristine
   那行并入 `_A_TAIL_OLD`，让「注释 + 那一次释放」成为一个替换。
   两个 C 级错误（本条的重复释放、第 1 条的重复页分配）合起来说明：文本审计能证明锚点与结构，
   证明不了语义；本批因此把「后面步骤的锚点不得出现在前面步骤的替换文本里」钉成单元测试，并把
   真实构建写进验收流程。

### 5. 不移植的项目（逐条理由）

- `7c929664fddf` / `a4f506c569e1`：本批不需要动 wb limit 的锁；删 `wb_limit_lock` 违反「不为了
  编译通过而删锁」，而且 batch14 的 `writeback_limit` 对齐护栏正锚在它的 store 文本上。
- `e87ddea34567` 的重命名与 `INVALID_BDEV_BLOCK` 哨兵：会波及 `zram_free_page()` 的 `ZRAM_WB` 分支
  （属 `zram_recompression` 领地）；5.15 的 `0` 哨兵语义自洽，只取「返回前释放保留块」的语义。
- `1b1a4e4d6797`：读路径加固，与本特性无关；5.15 的同一理论窗口今天已存在，不是本批引入的回归。
- `bf989ade270d`：无 `Fixes:` 指向本特性；本批读回 dispatcher 自带错误传播（sync 返回 / async `bi_status`）。
- `zs_obj_read_begin/end` 与 zsmalloc 重写、pp-slot 机制、huge_idle、6.16 writeback ABI、
  `be48c412f6eb`、Documentation 两处改写：见 §2 与 §5 首条。
- **对上游的一处有意偏离**：`writeback_batch_size` 夹取到 `ZRAM_WB_BATCH_SIZE_MAX`(256)。上游存任何
  非零 u32，而 `init_wb_ctl()` 按该值逐个 `GFP_KERNEL` 分配请求与页——即用户态可触发的分配循环；
  256 个请求在 4 KiB 页下约 1.1 MiB，远超任何后备设备需要的队列深度。

### 6. 验证结果

- [x] `python3 -m py_compile`（scripts+tests 全部）、`bash -n`（setup/scripts/tests/tools）；
- [x] `python3 tests/stable_5_15_test.py`：**all checks passed**（新增 `test_batch17_zram_writeback()`：
  注册与顺序、跨组锚点不重叠不变量、两条修复只允许一种形态、5.15 约定（`zram_set_element`、
  `zcomp_stream_put(zram->comps[prio])`、`zero_user`）、默认值/夹取、并集探测、以及
  「外来树必须降级且一个字都不写」）；
- [x] `python3 tests/step_audit.py`：**167/178/194/216 全部 `STEP AUDIT OK`**（core 185–194 步，
  第二遍全 `already_present` 且字节相同）——这也是 batch14 重锚正确的证明；
- [x] `python3 tests/implementation_audit.py`：**四个基线全部 `IMPLEMENTATION AUDIT OK`**（新增 3 组
  `REQUIRED_CONTENT` + 2 组 `REQUIRED_ABSENT`）；
- [x] `bash tests/smoke.sh build/abk-trees/194`：**SMOKE OK**（pass1 `applied 32 / already_present 3`，
  pass2 全部 `already_present`，回滚字节一致；新增 5 条 grep 断言 + 2 条反向断言）；
- [x] **本地 ROM tier 编译**（`ABK_515_DEFCONFIG_ROM=1`，否则 `CONFIG_ZRAM_WRITEBACK` 关闭、本批新代码
  整块编不到）：`~/kci515` 的 `rebuild.sh --reseed --allow-dirty-template`（模块以 `set:` 形式指向本
  工作副本）→ `[rebuild] build completed`，日志里 **0 个 `error:`、0 个 zram warning**
  （`-Werror,-Wmisleading-indentation` 曾在第一轮打断构建，见 §4 第 4 条），
  `drivers/block/zram/zram_drv.o` 产出，编出的 `.config` 含 `CONFIG_ZRAM=y`、
  `CONFIG_ZRAM_WRITEBACK=y`、`CONFIG_ZRAM_MULTI_COMP=y`、`CONFIG_ZRAM_TRACK_ENTRY_ACTIME=y`，
  AnyKernel3 zip 重新产出。**这一轮构建抓到两个文本审计看不见的 C 级错误**（重复页分配、重复块释放，
  见 §4）——「引入 C 时编译器是唯一的门禁」在本批得到两次实证。
- [ ] 仍待 ABK CI 复跑：本地构建已证明可编译，CI 用于确认同一 commit 在 CI 工具链/配置下一致。
- [x] **真机已验证**（2026-09-14，vermeer / 23113RKC6C，原文见 §8）：两个节点在且语义正确
  （含边界与 `-EBUSY` 窗口）；`compressed_writeback=0/1` 两种模式读回页面与原内容**逐字节一致**；
  batch 1 vs 32 的墙钟/上下文切换/写回 CPU 全部量化；`writeback_limit` 记账在三种批大小下都不超发。
  **其中一条预期被证伪**：compressed writeback **不减少**后备设备的 4K 写次数（bio 长度恒为
  `PAGE_SIZE`，尾部 `memzero_page()` 补零，上游 master 同形），它省的是**写侧 CPU**并把解压搬到
  读侧 —— 所以「读回密集时可能持平或略增」这半句成立，「后备设备少写的 4K 页数」那半句不成立。
- [ ] 未覆盖：`swapoff`/`reset` 与写回**并发**的竞态、以及多日稳定性（边界见 §8 末）。

### 7. 审计基线

- 参考树：`build/abk-trees/{167,178,194,216}`（5.15.167/.178/.194/.216），四者 zram 文本一致；
- 新增 3 个组后 `GROUP_COUNTS["stable_backport_core"] = 35`（32 + 3），`PRE_APPLIED`/`KNOWN_DEBT` 不变；
- `tests/sublevel_matrix.py` 的 core 注释已同步。

### 8. 真机验证（vermeer / 23113RKC6C，2026-09-14）

内核 `5.15.216-android13-8-g5bfe2b8c1439`（= 本轮 ROM tier 构建），伴随模块 v0.6.2。完整原文、
脚本与原始输出：**`research/zram/vermeer_batch17_check/`**。全部实验在 `hot_add` 出来的独立
zram1 上做（zram0 是在用的 swap，不碰；实验期间 zram0 的 `bd_stat` 保持 `0 0 0`），
数据用 `cat /system/lib64/*.so`（页页不同且可压缩），每例校验写回前/写回后读回的 md5 与原数据一致。

**节点与语义**：`CONFIG_ZRAM_WRITEBACK=y`；`writeback_batch_size` 默认 32，`0`→EINVAL、
`257/1000000`→**夹取到 256**、`abc/-1`→EINVAL；`compressed_writeback` **只能在 `disksize` 之前写**，
已 init 一律 `-EBUSY`（上游形态）——模块 `abk_zram_attach_writeback()` 的写入顺序正因此是对的。
顺带把 Batch 12 的三条待验一并结了：`abk_{comp,lock,recomp}_algo` 存在、0444、读出 `lz4kd`/`Y`；
dmesg 有 `comp_algorithm is locked, ignoring a write of 'lzo-rle'`；`backing_dev=loop49` 已挂且
`writeback_limit` 生效。

**batching（batching 是本批的收益主体）**，64MiB × 3 次，每例 `bd=[15379 0 15379]` 完全一致：

| batch | 墙钟 | voluntary ctx switches | 写回任务 CPU（jiffy，1 j = 4 ms） |
|---|---|---|---|
| 1 | 4457 ms | 15186 | 90.7（363 ms） |
| 32 | 263 ms | 1246 | 14.0（56 ms） |

→ **17× 墙钟 / 12× 上下文切换 / 6.5× CPU**；32MiB 那轮同向（7.3–9.1× / 3.6× / 6.2×）。
batch 256 把上下文切换再压到 1/17（439 vs 7673），但墙钟不再改善 —— 瓶颈已转到 loop/闪存。

**compressed writeback：写侧省、读侧花**（64MiB，batch=32，3 次，系统级数为 8 核 jiffy、噪声较大）：

| 阶段 | cwb=0 | cwb=1 |
|---|---|---|
| 写回：任务自身 CPU（中位） | 20 j | 17 j |
| 读回：系统级 CPU（中位） | 67 j | 99 j |
| 读回：任务自身 CPU | 1 j | 1 j（解压不在读者上下文） |

即：写侧省掉那次解压（任务 CPU 低 15–25%），但把 64MiB 全部读回时**读侧系统级 CPU 高约 48%**
（解压被搬到 `system_highpri_wq`，所以不计在读者 syscall 上，但机器要付）。上游的立论是
「写回的页大多不会被读回」，按这里的量级盈亏平衡点约在**读回率 25–30%** —— 因此**默认 0 是正确取舍**，
模块不应强行代为开启（`zram0` 上 `compressed_writeback=0` 是因为后备设备由 ROM 的 mmd 挂、
`abk_zram_has_writeback_owner()` 为真，模块按设计只保留不重写）。

**写回上限记账**：`writeback_limit=100` 块，batch 1/32/256 都**恰好写 100 页**（`bd=[100 0 100]`，
`limit` 归零）—— 这就是「提交前扣费」在真机上的证明：按完成扣费时 batch=256 最多可超发 256 页。
`rc=1`（`-EIO`）是上游形态（预算耗尽即 `break`），与 bio 错误同码。

**必须记录的平台缺口**：Enforcing 下 loop worker（`u:r:kernel:s0`）读写后备文件被 SELinux 拒，
`shell_data_file` 与 ROM 自己的 `zram_data_file` **两种上下文都一样被拒**：

```
avc: denied { write } for comm="kworker/u16:2" path="/data/per_boot/zram/b17_test.img"
     scontext=u:r:kernel:s0 tcontext=u:object_r:zram_data_file:s0 tclass=file permissive=0
```

每一页都退化成 `-EIO`，`alloc_block_bdev()` 随即归还 → `bd_stat` 全 0、写回返回 rc=1。切换
permissive 后同一脚本同一文件立刻全绿（`rc=0`、`bd=[7690 0 7690]`、md5 一致），实验结束已复原
Enforcing。含义：**这台 ROM 上 zram writeback 在 Enforcing 下不可用**，包括 ROM 自己挂在 zram0 上的
loop49（它至今没写回过一页）；这是 sepolicy 缺口，内核侧无解，要靠 ROM 集成或 KSU sepolicy 补丁。
**上面的性能数据是在 permissive 下测的** —— 它证明的是内核代码路径与代价，不代表当前设备在
Enforcing 下能拿到这个收益。

边界（没做到的也写清楚）：没在真实 swap 负载（zram0、多 GiB）下写回；没触发 `swapoff`/`reset`
与写回并发的竞态，也没做多日稳定性观察 —— bf62f69574b1 的 UAF 修复本轮**只验证了「不出错」**
（dmesg 全程无 zram 相关 splat；仅有的 5 条 `enable_irq` WARNING 是周期性设备问题，其中 2 条
早于本实验 200 秒以上）。写侧 `zram-policy.sh` 里「compressed writeback … halves the flash traffic」
的注释与实测不符，已改成 CPU 口径（纯注释，不改行为、不动版本号）。

### 9. 同日复测：直接测量并发深度（全程 Enforcing）

§8 的性能数据是在 permissive 下测的。同日用 `research/zram/vermeer_batch17_check/b17_inflight.sh`
在 **Enforcing** 下重测（Batch 18 的规则就位之后，原始输出 `raw/13-inflight-and-cwb-enforcing.txt`），
仪器是 `block_rq_issue` / `block_rq_complete` tracepoint。

**为什么不能靠数 bio / 数 I/O 来验证 batching**：移植后的路径**每页仍然只建一个请求**
（`bio_init(&req->bio, &req->bio_vec, 1)` + `bio_add_page(&req->bio, req->page, PAGE_SIZE, 0)`），
只是异步提交、最多 `wb_batch_size` 个同时在飞。所以请求数 / bio 数 / 总扇区数在 batch=1 与
batch=256 下**逐字节相同** —— 实测 **7690 请求 / 61520 扇区 / `bd_stat` 相同**，6 次重复无一例外。
**batching 买的是并发深度，不是更少的 I/O。** 这同时纠正了「打开 20 个应用看 `bd_stat`」这类
测法：它连方向都指错了。

| batch | 在飞峰值 | 时间加权平均 | issue 间隔 p50 | 请求数 | 扇区 | vcs | 任务 CPU |
|---|---|---|---|---|---|---|---|
| 1 | **1** | 0.60 | 90 µs | 7690 | 61520 | 7693 | 29 j |
| 8 | **8** | 6.36 | 8 µs | 7690 | 61520 | 1897 | 6 j |
| 32 | **32** | 28.69 | 10 µs | 7690 | 61520 | 1812 | 11 j |
| 256 | **128** | 108.07 | 9 µs | 7690 | 61520 | 324 | 9 j |

6 次重复下**在飞峰值恒等于 1 / 8 / 32**，无一次例外 —— batching 的机制到此不再依赖墙钟推断。
三点必须一起读：

1. **峰值 == batch，而请求数与扇区数完全不变**：这是「并发、未合并」的判据。
2. **batch=256 的峰值只有 128**：loop 设备的 `queue/nr_requests` 实测为 **128**，所以
   `wb_batch_size` 再往上加也压不进更深的队列。这是**设备属性，不是移植缺陷**；真实旋钮上限
   应视作 `min(wb_batch_size, 128)`。
3. **issue 间隔 p50 从 ~90–220 µs 掉到 4–13 µs**：batch=1 每页要等一个完整来回，batch≥8 是连续灌入。

**墙钟不是这台设备上的可靠判据**（方法论，重要）：同一配置 batch=1 在 6 次运行里墙钟
**430–1970 ms**（相差 4.6 倍），batch=32 为 140–420 ms —— 设备自身的负载波动远大于待测差异。
稳定判据是**自愿上下文切换**（batch=1 中位 ~7590，约等于页数；batch=32 中位 ~2043，**3.7×**）
与**任务 CPU jiffy**（中位 41 → 12 j，**3.6×**）。因此 §8 里那个「**17×**」不要当作可复现的
规格 —— 那是 64MiB 数据集、当时较空闲的设备、且 permissive 下的数字；本轮既没有复现也没有
推翻它（条件不同）。可复现的说法是「**上下文切换与任务 CPU 各降到约 1/3.7**」。

**cwb 只复现了方向**：读侧系统级 CPU 中位 **+39%**（§8 是 +48%，方向一致、量级本轮无法分辨），
写侧落在 jiffy 分辨率之内；`bd=[7690 7690 7690]` 两模式相同，**§8「cwb 不减少 4K 写次数」
再次成立**。12 个单元格全部 `rc=0` / `md5=EQ` / `zram_avc=0` —— Batch 18 那条规则在 Enforcing
下覆盖整个矩阵（§8 当时只验过 2 个单元格）。

### 10. 运行期现实：这台设备上 writeback 根本不会被触发

§8/§9 证明了代码路径正确，但同时暴露出一个更基础的事实 —— **当前配置下没有任何东西会去触发
writeback**，所以这两个特性在本机是「**不可达**」，而不是「收益小」：

| 证据 | 观察值 |
|---|---|
| `mmd` 进程 | **不存在**（`ps -A` 只有 `vendor.xiaomi.hardware.swap@1.0-service`） |
| `init.svc.mmd_setup` | `stopped`（开机 33.8s 跑过一次 oneshot 后退出） |
| `vendor.zram.disable` | **`1`** |
| `losetup -a` 的 loop49（zram0 的后备设备） | `/dev/block/loop49: [64819]:313194 ()` —— **文件名是空的**，即后备文件已被 unlink，loop 设备还挂着那个孤立 inode |
| `/data/per_boot/zram/` | 只剩本次实验的 `b17_probe.img`，**ROM 自己的后备文件不在** |
| zram0 本次开机 615 秒后 `bd_stat` | `[1 0 1]` —— 那 1 块来自本模块自己的实验 |
| companion 侧 | `abk_zram_attach_writeback()` 只**挂/保**后备设备，**没有任何一处写 `writeback` 节点** |

含义：**「连续打开 20 个应用」不可能测到这两个特性** —— 应用启动走的是 zram 压缩/换出热路径，
而 batching 与 cwb 都在 `writeback_store()` 里；本机连一次 writeback 都不会发生，预期差异恒等于 0。
这不是测法不够灵敏，而是**被测路径没有被进入**。因此 Batch 17/18 的代码在本机当前配置下是
**未被执行过的代码**（除本模块的实验）。它是否值得保留取决于是否要让 writeback 真的跑起来 ——
这是产品决策，不是性能决策：要跑起来必须有人 (a) 让 ROM 的 mmd 回来（其后备文件现在已被 unlink），
或 (b) 让 companion 自己按预算发 sweep（`echo <age> > idle` + `echo idle > writeback`，受
`writeback_limit` 约束）。后者会给闪存写入量，且 cwb 的盈亏平衡点在 §8 的读回率 ~25–30% ——
而**真实读回率目前无人测过**。下一个该测的不是启动 20 个应用，而是一次**计数研究**：在真实
使用的一段时间里记录 `bd_stat` / `io_stat` / `/proc/swaps` 的增量，以及写回后被读回的页比例。
本轮**没有改任何内核或模块代码**，版本号不动。

<a id="batch-16"></a>

## Batch 16(v0.21.0)

起因：Batch 15 收编完成后复查「有没有空实现的东西」。方法不是读代码，而是拿**完整
GKI 树**当消费者语料做静态反查，再把结果与 **CI 复刻构建真实产出的 `.config`** 对齐。

语料与工具：
- 消费者语料 = `~/kci515/AOSP_Kernel_A13_5.15/common`（完整 GKI 树，30,481 个 `.c`，
  Makefile `SUBLEVEL=216`，0 个 ABK 标记 = 干净）∪ 施加后的 194 子集。子集只有 74 个
  文件，单用它判「零调用者」会有假阴性，必须用全树。
- 可达性判据 = CI 复刻构建自己的 `.config`（module 检出在 `a016643`，v0.20.0）。
- 探针脚本留在 `tmp/`（未跟踪）：`empty_impl_audit.py`、`config_gate_probe.py`、
  `reachability_probe.py`、`python_deadcode_probe.py`。

### 查出并修掉的四处真空实现

- [x] **`se->slice` 只写不读（KMI 级）**。`include/linux/sched.h:582` 用
  `ANDROID_KABI_USE(4, u64 slice)` 占槽 4；全树里该字段只出现两次——声明，
  以及 `kernel/sched/fair.c:746` 的 `se->slice = slice;`。`abk_eevdf_slice()` 写它
  然后 `return slice;` 返回的是**局部变量**，全树 0 个读取点。修法：槽 4 退回
  `ANDROID_KABI_RESERVE(4)`，删掉那次写入，并修正 fair.c 里「四个字段它都读」的错误
  注释。另三个字段（`deadline`/`vlag`/`min_vruntime`）逐个查过，都有真实读点。
- [x] **nohz 四个谓词 + 两个 `EXPORT_SYMBOL_GPL` 全树零消费者**。
  `nohz_cpu_state_test()` / `nohz_cpu_inidle()` / `nohz_cpu_idle_active()` /
  `nohz_cpu_tick_stopped()` 在完整 GKI 树里文件外调用者为 0，而
  `nohz_cpu_state_test()` 的唯一调用者就是另外三个；`nohz_cpu_state_flags()` 的树内
  消费链整条终结在这堆死代码上，`nohz_cpu_idle_calls()` 的调用点全在定义它的文件里。
  Batch 15 当时是**有意**照抄套件的「surface parity」，本轮判定为死 KMI 面：删掉
  四个谓词与两个导出，`nohz_cpu_idle_calls()` 降为 file-local `static`（它确实还被
  两个 debugfs reader 用）。真正在干活的部分保留：`enum nohz_cpu_state` +
  `abk_tick_nohz_state_flags()` + tick-sched.c 的五个读取点。
- [x] **`offload_all` 恒为 false（Batch 8 的 rcu_nocb 嫁接被编译掉）**。
  `kernel/rcu/tree_nocb.h`：`bool offload_all = false;`，两处赋值分别落在
  `#if defined(CONFIG_RCU_NOCB_CPU_DEFAULT_ALL)` 与 `#if defined(CONFIG_NO_HZ_FULL)`
  里而**两个宏都没开**，于是 `if (offload_all) cpumask_setall(...)` 编译得进去、
  永远不执行。根因很具体：该组往 `kernel/rcu/Kconfig` 加了
  `config RCU_NOCB_CPU_DEFAULT_ALL`（`default n`），但**没有任何 tier 启用它**。
  修法：加进 `_MODULE_CONFIGS`，让嫁接真正生效。
- [x] **Batch 14 在出厂配置下等于调用一个空函数**。Batch 14 的 34 行新增代码全部落在
  `#ifdef CONFIG_ZRAM_WRITEBACK` 内，而实测 `.config` 是
  `# CONFIG_ZRAM_WRITEBACK is not set`（原始 gki_defconfig 只有 `CONFIG_ZRAM=m`，
  能打开它的是 `ABK_515_DEFCONFIG_ROM=1`）。唯一穿过预处理器的 Batch 14 产物是
  `zram_remove()` 里的 `reset_bdev(zram);`，而该配置下 `reset_bdev` 就是
  `zram_drv.c:1003` 的空 inline 桩。
  **处置：保持 ROM tier opt-in，不改默认行为**，依据是模块自己已经记录的实测结论
  （`ksu/abk_runtime_tunables/tunables.conf:47-50`：目标设备上 writeback 未启用——
  内核无该 config、ROM 设 `vendor.zram.disable=1`、其 mmd 从不完成）。默认打开只会
  在任何**别的** ROM 上白送一个吃闪存寿命的能力，在目标机上毫无收益。

### 另外三处小项

- [x] `scripts/abk_common.py` 的 `replace_once_any()`：全仓库只有定义，无调用者，删。
- [x] 运行时伴侣两个死函数：`common.sh: abk_checkpoint()`、`zram-policy.sh: abk_zram_dir()`，删。
- [-] `scripts/batch15_core_swap_table.py` 仍是 `REGISTER_AS_CHILD = False`、只被
  docstring 提到。这是 Batch 15 有意的「评估留档、不接线」，不属于空实现，保持原样。

### 新增的防回归闸门

- [x] `scripts/abk_stable_core.py` 新增 `_INTRODUCED_KCONFIG`：本模块引入基线树的每个
  Kconfig 符号 → 启用它的 tier（`None` 表示 Kconfig 自带可用默认值）。
- [x] `tests/stable_5_15_test.py::test_introduced_kconfig_tiers()`：正反双向断言该表与
  `_MODULE_CONFIGS`/`_ALIGN_CONFIGS`/`_ROM_CONFIGS` 一致。**这正是能提前抓住
  Batch 8 那条的闸门**——「引入了符号但没有任何 tier 能打开它」以后会直接红。
  （反向检查只覆盖 module tier：align tier 的符号来自 6.6 GKI defconfig，不是本模块引入的。）
- [x] `tests/implementation_audit.py` 增加 `REQUIRED_ABSENT`：上述被删符号不得回归；
  `tests/smoke.sh` 的槽位断言由「必须占槽 4」改为「必须退回 `ANDROID_KABI_RESERVE(4)`」。
  （**Batch 28 把这条槽位断言改了回去** —— `tests/smoke.sh` 现在断言
  `ANDROID_KABI_USE(4, u64 slice);`，因为重建后的 EEVDF 有真实读取点。`REQUIRED_ABSENT`
  里 nohz 那部分不受影响，仍钉着。）

### 验证

- 四棵基线树（167/178/194/216）`step_audit` + `implementation_audit` + `smoke` 全绿；
  `py_compile`、`bash -n`、`sh -n`、单测全绿。
- 编译验证见本批次末尾（CI 复刻构建）。

### 后续追问：被删的两处「是不是只是没挂上」

Batch 16 把四处真空实现分成「删掉」与「接上」两类；被删的是 `se->slice` 槽 4 和 nohz 的
四个谓词 + 两个导出。追问是合理的：**如果消费者本来就该由本模块的某个补丁挂进去而没挂上，
那数的就是本模块自己的 bug，然后把它删了。** 因此判据改回**套件原文**重取（不能在自家 graft
完的树上数调用者）：

- `ABK_ABI_PATCH_SUITE/scripts/abk_feature_porting.py` 里
  `nohz_cpu_state_test`/`_inidle`/`_idle_active`/`_tick_stopped` 只出现在头文件插入块
  （:2122-2174）和它自己的 presence 自检表（:2789-2793），**套件里也 0 个调用点**；
  套件 `tests/smoke.sh:494-507` 同样是 grep 存在性——自证式检查，检查「插入的是插入的
  东西」。`nohz_cpu_idle_calls` 的消费者只有 tick-sched.c 里两个函数，而那两个改写本模块的
  port **是有的**（`batch15_perf_sched_refinements.py:314-342` + 步骤 687-688），所以它
  降为 file-local `static` 后依然在干活。
- `se->slice`：套件里唯一出现就是 `abk_eevdf_slice()` 的那一次写入（:643-649），
  `abk_eevdf_vslice()` 用的是**返回值**（:653）。即使照套件原样，该字段也只写不读。
- 树外也扫过（`ABK`、`ABK_repo`、同目录其它模块）：无引用。
  **证据边界**：导出符号的消费者可以在树外，这里能证明的只是「现有这些树里没有」。
- 结论：这两处是**套件自带的死面**，不是本模块的接线遗漏。同类确有一例是真的——
  `offload_all`（见上），处置是**接上**而不是删除。

### 后续追问：把这一类做成闸门（`tests/config_gate_audit.py`）

`_INTRODUCED_KCONFIG` 只覆盖「本模块引入的符号」，对**依赖的既有符号**是盲区
（`IRQ_TIME_ACCOUNTING`/`PSI`/`ANDROID_VENDOR_HOOKS`/`NO_HZ_FULL`…）。新闸门补这一侧，
归属用 `.abk-orig` 快照做 diff，而不是「附近有没有标记」：

- **A 类**：本模块**新增的**门行（`#ifdef CONFIG_X` / `IS_ENABLED(CONFIG_X)`），符号在
  `.config` 里是关的。
- **B 类**：新增代码落在**上游既有**的门里，而该符号是关的。
- 两类的符号都必须在 `.config` 里开着，或在脚本的 `DARK_GATES` 里逐条写明理由；
  「某个 tier 声称启用它、而 `.config` 说没开」单独判硬失败——那正是 **Kconfig 依赖不满足**
  导致 tier 静默失效的特征（Batch 8 那条的形状）。

归属必须用 diff：先写的启发式版本（30 行窗口找标记）**既误报又漏报**——把上游的
`IS_ENABLED(CONFIG_FS_DAX_PMD)`（`mm/huge_memory.c:585`）和 `CONFIG_PREEMPT_RT`
（`mm/slub.c:3228`）当成本模块的门，同时漏掉 RCU 那条（它的标记在 `#if` **上方**，不在门内）。
两个错误都是实测撞出来的，记在这里以免下次退回启发式。

实测（对 CI 复刻构建的 `.config`；60 个 `.abk-orig`，A 类 37 行 / B 类 18 处）：

| 结果 | 符号 | 判定 |
|---|---|---|
| 硬失败 | `RCU_NOCB_CPU_DEFAULT_ALL` | tier 声称启用、`.config` 未开。该 `.config` 早于 Batch 16，属预期；按当前 tier 重建后应转绿 |
| 记录在案 | `ZRAM_WRITEBACK` | Batch 14 的 ROM tier 决策（见上） |
| 记录在案 | `ZRAM_MEMORY_TRACKING` | 5.15 用 `#ifdef .../#else` 决定 `zram_accessed()`，两个变体都已就地改写；符号关时走 `#else` 那个（`zram_drv.c:1115-1121`），带 ACTIME 门，已逐行核对 |
| 记录在案 | `NO_HZ_FULL` | 门内新增行是该配置下的精化，符号关时不存在竞争掩码，构造上正确 |

分辨力双向验过：对原 `.config` 报 1 条（RCU）并 exit 1；只把那一行翻成 `=y` 后输出
`CONFIG GATE AUDIT OK` / exit 0。四棵基线树既有三项审计仍全绿。本闸门需要一份**由当前
tier 产出的** `.config` 才有意义，因此不并入那三项（它们不需要编译）。

### 编译验证（本地复刻构建，第一次真正编到 Batch 16）

上面那条 RCU 硬失败要转绿，必须有一份**由当前 tier 产出**的 `.config`，而此前所有
`.config` 都来自 Batch 15 代码。本次补上，同时这也是 Batch 16 的代码第一次被编译。

- 注入方式：`env.sh` 的 `CUSTOM_EXTERNAL_MODULES` 里三个 `set:` 从
  `https://github.com/fanziyun/ABK_5.15_BACKPORT` 改为**本地工作副本路径**
  `/mnt/c/Users/Administrator/StudioProjects/ABK_5.15_BACKPORT`（`rebuild.sh` 对本地路径走
  `rsync --delete` 分支，改完直接编，不需要 commit/push）。备份
  `.local-build/env.sh.bak-precswitch`。
- `./rebuild.sh --reseed --allow-dirty-template`：`REBUILD_EXIT=0`，墙钟 **12m28s**
  （user 65m12s）。不是 CI 复刻对照——本轮没有参照 run，只做本地产出与闸门验证。
- 模块装载三方对账（`CUSTOM-MODULES.md` §6 判据）：`preparing` 7 行 == `running` 7 行 ==
  `state/custom_external_modules.tsv` 7 行；本模块三个子模块的 `entry_kind` 均为
  `module_set_child`，`child_id` 为 `stable_backport_core` / `stable_perf_backport` /
  `stable_display_fix`，`repo_url` 为上述本地路径（证明走的是路径分支而不是镜像）。
- **新 `.config` 实测**（`out/android13-5.15/common/.config`，11:36:25）：
  `CONFIG_RCU_NOCB_CPU_DEFAULT_ALL=y`（Batch 16 的 tier 修复生效，且符号的 Kconfig 依赖
  未被漏掉——这正是本地闸门要判的那条）、`CONFIG_ABK_DYNAMIC_READAHEAD=y`、
  `CONFIG_ZRAM_TRACK_ENTRY_ACTIME=y`、`CONFIG_ZRAM_MULTI_COMP=y`、
  `CONFIG_ZSMALLOC_CHAIN_SIZE=8`。
- `tests/config_gate_audit.py` 对这次产出：**`CONFIG GATE AUDIT OK` / exit 0**；A 类门行
  由 37 降到 36，差值恰为 Batch 16 删掉的那个 nohz `#ifdef CONFIG_NO_HZ_COMMON`。
- 产物：`android13-5.15.216-lts-AnyKernel3.zip`（22.9 MB / 23 个成员，含
  `abk-ksu-modules/abk_runtime_tunables.zip` 伴侣模块）+ 三个 boot 镜像；
  `build-meta.txt` 的 `template_common_commit=5bfe2b8c…`、`abk_source_commit=a8c738f0…`、
  `build_system=legacy` 与参照物一致。

**边界（未做与做不到的）**：本轮没有 CI run 作对照物，因此没有 `compare-patch-outcomes` /
`verify-parity.py` 级别的逐成员对齐；`.BTF`、`Image`（自签证书每次必变）、`revision` 与
辅助产物均未逐字节比对；模块是**本地路径**注入，与远端 `set:` URL 注入路径不同（后者需要
push，当前凭据不可用，远端仍在 `a016643`）。

<a id="batch-15"></a>

## Batch 15(v0.20.0)

### 政策变更：suite-preference 作废

原规则是「每个候选先查 ABK_ABI_PATCH_SUITE 清单，它覆盖的优化本模块**不**重复实现
（改为注入套件）」，叠加 KMI 红线「不 claim `sched_entity` 槽 1–4、`request_queue`
槽 1（套件领地）」以及「不改写套件硬失败组的函数体」。这套规则让本模块**永久依赖
第二个外部模块**，优化面被拆到两个仓库。Batch 15 全部撤销，改为**收编**：

- 本模块**自己**占用 `sched_entity` 槽 1–4（EEVDF：
  `deadline`/`min_vruntime`/`vlag`/`slice`）与 `request_queue` 槽 1
  （`async_depth`）。
- **两个模块从此互斥**：同一构建不得再注入 ABK_ABI_PATCH_SUITE——双占同一 KMI
  槽是硬冲突。注入本模块**而不是**套件。
- 原「不改写套件硬失败组函数体」限制作废：`alloc_pid()`、
  `pick_file()`/`__range_close()`、`select_idle_cpu()`、`pick_next_entity()`
  现在由本模块自己接管。
- F2FS/UFS sibling 边界与「不引入 .patch 载荷」不变。

依据与逐项证据：`docs/survey_suite_absorption.md`（英文，含文件布局探针结果）；
政策文本见 `docs/porting_policy.md` 的 "Suite absorption"。

### 落地（core 27→32，perf 13→18，共 51 组）

| 组 | 子模块 | 内容 |
|---|---|---|
| `pid_alloc_hotpath_phase2` | core | `alloc_pid()` 的 `idr_preload(GFP_KERNEL)` 单次重试 |
| `fd_alloc_hotpath` | core | `abk_expand_files_needed()` 预检 + 两个调用点 |
| `close_range_hotpath` | core | `__range_close()` 改走 `open_fds` 位图（5.15 形态） |
| `slab_alloc_free_hotpath` | core | 共享 `abk_slab_next_object()` + 批量分配预取 + free 侧单次解析 |
| `hugepage_fault_alloc_fastpath` | core | 匿名 THP fault 路径的 helper 拆分（huge_memory.c + memory.c） |
| `blk_mq_async_depth` | perf | 真正的 `q->async_depth` 队列深度策略（9 文件） |
| `sched_eevdf_pick_logic` | perf | 扫描式 EEVDF 选择器（14 步，`kernel/sched/fair.c`） |
| `sched_eevdf_core_fields` | perf | **KABI 槽认领**（`ANDROID_KABI_USE(1..4)`） |
| `nohz_field_refinement` | perf | `tick_sched` 状态字段命名化 + 访问器 |
| `avg_idle_preemption_mode` | perf | 退役 `wake_avg_idle` 唤醒侧预测，SIS_PROP 预算改由 `avg_idle` 直接给 |

注册顺序有两处**是载荷相关**的：`sched_eevdf_pick_logic` 必须排在
`sched_eevdf_core_fields` **之前**——后者是反漂移闸门，只有 fair.c 真的落地
（探测本模块 marker + 三个调用点）才认领槽位，否则槽位保持 `RESERVE`。
`fd_alloc_hotpath`/`close_range_hotpath` 必须在 `fdtable_alloc_conventions`
之后（`_fd_alloc_apply()` 用形状探针强制）。

### 收编过程中修掉的四个**套件自身缺陷**（都是「编译通过但行为错」类）

1. **`alloc_pid()` 重试用 `continue;`**（`for (i = ns->level; i >= 0; i--)`）——
   `continue` 会跑循环增量，于是重试的是**父级**（且重跑 `set_tid` 记账）；
   在 `ns->level == 0`（所有普通 fork）会跳出循环、落到函数尾的
   `retval = -ENOMEM;` 并返回一个 `numbers[0].nr` **从未写入**的 pid。
   本线改为 `goto retry_preload`，并加了每级一次的 latch。
2. **bfq/kyber 的 `async_depth` 量纲错**：`q->async_depth` 是**请求数**，而
   `kqd->async_depth`/`bfqd->word_depths[][]` 是**每 word 的 bit 上限**
   （`sbitmap_queue_get_shallow()` 只在一个 word 内限 bit）。套件只给 mq-deadline
   做了换算，bfq/kyber 直接赋值——256 深的队列上默认 192 ≥ 一个 word，
   **两个消费者永不限流（死代码）**。本线在两处内联同样换算。
3. **`update_rq_avg_idle()` 无条件采样**：`delta = rq_clock(rq) - rq->idle_stamp`，
   而 5.15 的 `idle_stamp` **只由 `newidle_balance()` 装载**，所以没走过那条路的
   CPU（boot CPU、idle→idle repick）`idle_stamp == 0`，采到的是「开机至今的
   纳秒数」并直接顶到 `2*max_idle_balance_cost`。原始 `ttwu_do_wakeup()` 正因
   如此才有 `if (rq->idle_stamp)`。本线恢复该护栏。
4. **`reweight_entity()` 整函数替换在 194/216 上必静默跳过**：这两个 sublevel 在
   `update_load_set()` 与 CONFIG_SMP PELT 块之间插了
   `trace_android_vh_reweight_entity(se);`，套件的整体 old 因此**不匹配任何
   sublevel**——而它的 `if old in text:` 会静默放过并报成功。本线在该接缝处
   把锚点拆成 head/tail，hook 留在原位。

另外 5.15 语义坑（已适配，见各组 docstring）：`khugepaged_enter()` 在 5.15 返回
**int**（非 0 = 失败），6.1 改名 `khugepaged_enter_vma()` 返回 void；`slab_free()`
在 5.15 是六参数且无 `struct slab`；5.15 没有 `SIS_UTIL`/`nr_idle_scan`，
套件的 6.1 分支会让 `nr = INT_MAX` 扫整个 LLC。

### 未收编（含证据，不再重议）

- **io_uring NOWAIT / cBPF / non-circular SQ / zcrx**：套件目标是 5.18 之后拆分的
  `io_uring/*.c` 布局，而 5.15 是**单文件 11,116 行** `io_uring/io_uring.c`；
  手搬到 monolith 是独立工程，不是收编。套件自己在旧布局上也判
  `blocked_by_missing_anchor`。
- **`swap_table_phase2_large_folios`**：`mm/swap.h` 在 5.15 **不存在**，
  且 5.15 没有 `struct folio`（`grep -rn "struct folio" include/linux mm` = 0）、
  12 个被调用者全缺、读路径约定不同（5.15 `int swap_readpage(struct page*, bool)`
  无 plug/unplug）。退化成 page-first 改写只是**行为中性的代码搬移**，按本模块
  范围规则排除。评估留在 `scripts/batch15_core_swap_table.py`
  （`REGISTER_AS_CHILD = False`，`build_groups()` 返回 `[]`，**未接线**）。
- **`bpf_timer_bpf_wq_lockless`**：`defer_timer_wq_op` / `bpf_wq` 在 5.15 **和**
  6.1 都是 0 命中——该组在套件自己的目标形态上也不成立。
- **`zram_compressed_writeback`**：套件版本只加 `compressed_wb` 标志 + sysfs 属性，
  **没有 I/O 实现**；真特性需要 `zs_obj_read_begin/end`（两棵树都没有）。
  与 Batch 14 审计（`research/zram_writeback_plan.md` §6）结论一致。
- **marker-only 组**：`sched_eevdf_runtime_state_phase3`、
  `io_uring_large_rx_buffer_zcrx` 只插一行注释，收编会造出 phantom 组。
- **`io_uring_support_modules`** 只做分类、不写文件；`tcp_socket_layout_reduction`
  /`ipv6_tcp_output_path` 套件自己就判 `blocked_by_layout`/`report_only`。

### 顺带修掉一个**审计漏洞**（影响 Batch 14）

`tests/step_audit.py` 通过猴补丁 `module.apply_steps` 采集每步状态，但
`scripts/batchNN_*.py` 用的是 `from abk_backport_engine import apply_steps`——
在 import 期就把**原函数**绑进了自己的模块全局，猴补丁够不到。后果：这些组的
步骤既不进 `group_steps`，于是 trap 1b（步骤级 `already_present`）、注释/括号/
`#ifdef` 平衡检查、以及**第二遍字节一致性**检查**全部静默跳过**，而组级状态断言
照常通过——**Batch 14 的三个组一直没被审计过**。修法：把仍指向原函数的已加载
模块一并重绑（并在 finally 恢复）。修复后 core 步数 151→177、perf 83→114，
四棵树仍全绿，Batch 14 首次真正过审。

审计基线：`step_audit.py` / `implementation_audit.py` 在 5.15.167/.178/.194/.216
四棵树全绿（`GROUP_COUNTS` core 27→32、perf 13→18）；`module.conf` 0.19.0→0.20.0。

<a id="batch-14"></a>

## Batch 14(v0.19.0)

来源：一次纯审计+上游溯源（`research/zram_writeback_plan.md`，英文，含逐提交
证据、依赖图、N/A 裁决与性能分轴评估；上游哈希复核见
`research/zram_wb_audit/verified_commits.tsv`）。结论：android13-5.15 的 zram
**writeback 原语是完整的**（backing_dev + 空闲块位图、huge/idle writeback、
`writeback_limit`/`_enable`、`bd_stat`、零长度设备拒绝都有），缺的是 2022 年
之后上游对这些代码的三处**修正**——而且 `linux-5.15.y`（SUBLEVEL 220）同样没有。

落地三组，全部只在 `drivers/block/zram/zram_drv.c`：

- [x] `zram_wb_teardown`（`74363ec674cb`，v6.16，Cc: stable）——**P0**：
  在 `disksize` 之前挂上 backing_dev 后，若设备从未 init 就 reset/移除，
  `zram_reset_device()` 的 `if (!init_done(zram))` 提前返回会跳过 `reset_bdev()`，
  于是独占的 `blkdev_get_by_dev` 持有者与 `struct file` 一直不释放，
  把 backing 块设备和 zram 自己钉死到模块卸载。上游删掉了那个提前返回；
  **本线不能照做**（见下），改为在 `zram_remove()` 里紧跟
  `zram_reset_device(zram);` 调一次 `reset_bdev(zram);`——语义等价
  （提前返回唯一漏掉的正是这一次释放），且 `CONFIG_ZRAM_WRITEBACK=n` 时
  `reset_bdev()` 是内联空实现，无条件调用安全。同事务带上
  `zram_meta_free()` 的 `if (!zram->table) return;` 护栏与 `zram->table = NULL;`
  （防止该函数被以未初始化设备进入时 `zs_destroy_pool(NULL)` 解引用）。
- [x] `zram_writeback_bounds`（`894913e2d35c`，v7.3，Cc: stable，Fixes:
  a939888ec38b + `424d0e5828ad`，v6.14）——**P0/P1**：`writeback_store()` 在
  `down_read(init_lock)` **之前**就把 `nr_pages` 从 `zram->disksize` 算好，
  而 `zram_reset_device()` 是在写锁下改写 `disksize` 并重建 `zram->table` 的；
  两者之间夹一次「reset 成更小 disksize」就会让扫描边界描述旧表、
  循环越界访问新表（Android 的 mmd/recompress 守护进程正好是这个模式）。
  上游补丁是写给 2024 年 `dev_lock` + `lo/hi` 形态的，本组按 5.15 的
  `init_lock` + `index/nr_pages` 形态逻辑移植：拆掉锁前的初值与范围检查，
  在 `init_done()` 检查之后、读锁内重新取边界并复检；同组带上
  `cond_resched()`（一次扫描可能遍历数 GiB 磁盘的全部 slot，且每页一次
  `alloc_page` + 解压 + 阻塞 `submit_bio_wait`）。
- [x] `zram_wb_limit_align`（主线 `writeback_limit_store()` 的对齐护栏）——
  **P1**：`bd_wb_limit` 每页扣 `1UL << (PAGE_SHIFT - 12)`，所以
  `PAGE_SIZE > 4KiB` 时预算 1..3 会在第一次成功回写后 u64 回绕成无限，
  磨损上限静默失效；加 `val = rounddown(val, PAGE_SIZE / 4096);`。
  当前 4K 页构建上不可触发，属保险（Android GKI 正在往 16K 页走）。

**一个必须记住的锚点冲突（不要"修回去"）**：`zram_recompression` 组注册在本批
**之前**，它重写 `zram_reset_device()` 且锚点就是该函数的**整段原始函数体**。
按上游删掉提前返回，等于改掉那个锚点 → 第二遍 `step_audit` 里
`zram_recompression` 报 `blocked_by_shape`（文件字节没变，但"可证幂等"不再成立）。
两个方向都试过（在 teardown 侧删、在 recompression 侧留标记），互相破坏。
所以本批**不动 `zram_reset_device()`**，改在 `zram_remove()` 闭环。

**已明确不做、不再重议**（理由逐条见 §4/§5/§10.5）：

- `type=` / `page_indexes=` / 区间（6.16 `cf42d4cccf0d`）——**N/A**：
  纯现代用户态接口，android13-5.15 没有任何消费者，且它依赖 2024 年的
  pp-slot 目标选择重写。
- writeback bio 分批 + `writeback_batch_size`（v6.19）与
  **compressed writeback**（v7.0 `d38fab605c66`）——**延后**：前者要连
  pp-slot 机制一起搬（4 个 series），且必须同时带上它自己的 UAF/泄漏修复
  （`bf62f69574b1`、`3e8d8eb8d7f5`）；后者的真实阻塞是 5.15 没有现代
  zsmalloc 映射 API（`zs_obj_read_begin/end`），并且与本模块
  `zram_recompression` 的 `zram_read_from_zspool()`、以及
  ABK_ABI_PATCH_SUITE 的 `compressed_writeback` 控制面**同名冲突**。

  > **后续更正（Batch 17 落地后回填）**：上面这条「延后」的**两条理由已全部证伪**，
  > 两者均已作为 **Batch 17(v0.22.0)** 落地。batching 不需要连 pp-slot 机制一起搬
  > （in-flight 窗口用 5.15 自己的 `ZRAM_UNDER_WB` + `ZRAM_IDLE` 表达）；
  > compressed writeback 也不卡在现代 zsmalloc 映射 API 上（5.15 `zs_map_object()`
  > 已为跨页对象返回连续副本，`zstrm->buffer` 就是 5.15 版的 bounce buffer）。
  > 那条「同名冲突」只在共注入 `ABK_ABI_PATCH_SUITE` 时成立，而该套件自 Batch 15 起
  > 已禁止共注入 —— 也就是说它是**组合约束**，不是本特性自己的阻塞点。
  > 「延后」这个判断本身没有错（当时的边界确实存在），错的是把它当成终局。
- `be48c412f6eb`（拒绝零长度 backing device，5.15.168 才进）——**不补**：
  5.15.167 是唯一缺它的基线，而它**不是**本批的编辑输入（teardown 不依赖它），
  单独成组也做不干净（替换文本必然包含原始护栏块，在 178/194/216 上无法区分
  "基线自带"与"前面步骤加的"，会误报 `applied`）。留作套件候选。
- 2023+ 的 writeback 重构（`330edc2bc059` / `5e99893444a0` / `b967fa1ba72b`）——
  **N/A**：换设计而非修 bug，5.15 要关的那个竞态 `idle_store()` 的
  `ZRAM_UNDER_WB` 检查已经关掉了。

审计基线：`step_audit.py` / `implementation_audit.py` / `smoke.sh` 在
5.15.167/.178/.194/.216 四棵树上全绿；`GROUP_COUNTS` core 24→27；
`module.conf` 0.18.0→0.19.0。

<a id="batch-13"></a>

## Batch 13(v0.18.0)

起因：调研两个 GKI vendor hook（全文见 `research/hooks_gfp_vs_wake_up_new_task.md`，
上游补丁存档 `research/upstream-5.15.y/patches/4466afd69452.patch`）。

- `android_rvh_wake_up_new_task`（受限钩子，`wake_up_new_task()` 首条语句，
  `include/trace/hooks/sched.h` 声明 + `kernel/sched/core.c` 调用）：**四条基线
  （.167/.178/.194/lts）逐字自带**，形状与 6.x 相同 → 不建 group；未来的
  FAS fast_start / 初始放置 payload 直接 `register_trace_android_rvh_wake_up_new_task`
  （与 Batch 10 挂 `android_vh_scheduler_tick` 同族）。已排除，不再重议。
- `android_vh_customize_alloc_gfp`（android15-6.6 引入，commit `4466afd69452`，
  Bug 337192903，OPPO；6.1 与 5.15 全线没有）：慢路径入口把**即将用于
  `__alloc_pages_slowpath()` 的 gfp** 按指针交给回调改写。落地两组：

- [x] `customize_alloc_gfp_vh` —— 3-hunk **upstream-shape** 逐字移植
  （`include/trace/hooks/mm.h` 声明 + `mm/page_alloc.c` 调用 +
  `drivers/android/vendor_hooks.c` 导出），不加 ABK 标记 ⇒ 未来基线自带该
  commit 时自动 `already_present` 且零写入。可行性前提已实测：ACK 早已把 6.1 的
  cpuset 快路径系列收进 android13-5.15，慢路径入口块与 6.6 逐字相同
  （变量即 `alloc_gfp`），三处锚点在 .167/.178/.194/lts 上各唯一。
- [x] `gfp_pressure_fastfail` —— ABK 策略载荷（`mm/page_alloc.c` 文件尾，
  `#ifdef CONFIG_ANDROID_VENDOR_HOOKS` 内）：`__alloc_pages()` 快路径失败进入
  慢路径前，若 `si_mem_available()` < high 水位和的 `abk_gfp_fastfail_pct`%
  （默认 50，水位和每秒采样一次，沿用 Batch 9-1 的门形状），order ≥
  `abk_gfp_fastfail_order`（默认 9 = 4K-page arm64 的 THP 级）的尝试加上
  `__GFP_NORETRY|__GFP_NOWARN`。5.15 的 NORETRY 语义（实测 `.167` 的
  `__alloc_pages_slowpath` @5408）= 各允许一轮直接回收+压缩、**不进**
  compact/reclaim 重试循环，请求快速失败回落到调用方既有 fallback（THP→4K 页、
  宽容调用方拿 -ENOMEM），消除碎片化近满内存下的毫秒级分配停顿。**默认档
  不是 no-op（评审质疑已实测排除）**：`.167` 的 `GFP_TRANSHUGE_LIGHT` 只带
  `__GFP_NOWARN`、不带 `__GFP_NORETRY`（`include/linux/gfp.h` @365），默认
  defrag=madvise 下 madvised fault 走 `LIGHT | __GFP_DIRECT_RECLAIM`、
  khugepaged defrag 走 `GFP_TRANSHUGE`（`vma_thp_gfp_mask` @688、
  `khugepaged.c` @837）——全是可重试类，正被本门捕获；外加 hugetlb 运行期
  扩池与驱动 order-9。`abk_gfp_fastfail_pct=0` = 移除压力门（恒快速失败），
  关开关用 `page_alloc.abk_gfp_fastfail=0`；启动期 CMA/hugetlb 池建立
  **故意**不在覆盖范围（`late_initcall` 之前发生，那类分配该重试）。
  knobs 全部
  0644，落在 `/sys/module/page_alloc/parameters/`（obj-y 按文件基名的
  module_param 归属约定，Batch 9-1 的 `readahead.dynamic_readahead` 已验证该
  形状）。两组都先探测三要素——mm.h 声明、page_alloc.c 调用行、同文件
  `#include <trace/hooks/mm.h>`；gate 的两次全局量读写走
  READ_ONCE/WRITE_ONCE（hook 从分配器上下文无同步触发）——缺一即
  `blocked_by_shape` 且零写入（守 AGENTS.md 陷阱 5 族：文本
  门禁全绿而编译死在 undefined `register_trace_`，或声明了却永不触发）。
- [x] KMI 自查：只**新增** `__tracepoint_android_vh_customize_alloc_gfp` 与
  key 的导出（纯增量），不动任何导出结构体字段、不占 KABI 槽，现有符号 CRC
  不变 ⇒ 既有 GKI vendor 模块照常加载；`CONFIG_ANDROID_VENDOR_HOOKS=y` 基线
  gki_defconfig 自带（.167 实测），config lane 无动作。
- [x] 配套：`tests/fetch_sublevel_tree.sh` FETCH_FILES 与 `step_audit.py`
  AUDIT_FILES 补 `include/trace/hooks/mm.h`、`drivers/android/vendor_hooks.c`
  两文件；`GROUP_COUNTS(core)` 22→24；单测三组（含 hook 顺序守卫、carried 树
  `already_present` 零写入、缺 include / 缺调用行的 `blocked_by_shape`
  负例、`module_param` 名≡变量名扫描、载荷 idempotency，以及
  wake_up_new_task 的**负面 pin**——pin 住"四条基线逐字自带、不建组"的
  调研结论，防止将来误建重复 graft）；`implementation_audit.py` 加两组
  REQUIRED_CONTENT + hook 组的 per-file REQUIRED_ABSENT（mm.h / vendor_hooks.c
  两文件必须零 ABK 标记——upstream-shape 的机检化；REQUIRED_ABSENT 因此
  新增 `[file, needle]` 作用域形态，page_alloc.c 混有他批标记不能整 blob
  扫）+ 载荷 handler 门与压力门（含 READ_ONCE/WRITE_ONCE、禁 racy
  `+=`）的 REQUIRED_IN_FUNCTION；lts 树已滚动到 SUBLEVEL **216**，
  `sublevel_matrix` 的 PRE_APPLIED/KNOWN_DEBT 行键 211→216（重取树后按
  Makefile 重新对键是 policy 既有要求）；`docs/porting_policy.md` 基线表
  core pass-1 计数随 registry 移动（17→19 / 14+3→16+3）。

待验证：ABK CI 编译（本批引入 C，编译是唯一真门禁）；真机上
`/sys/module/page_alloc/parameters/abk_gfp_fastfail*` 三节点存在、低内存高压下
`compact_failures`/direct reclaim 停顿与 THP 成功率的对照另立后续批次
（distribution asset，不进 registry）。

<a id="batch-12"></a>

## Batch 12(v0.15.0)

真机复勘（同一台 vermeer，`5.15.215`）暴露三个新事实，本批次按事实改设计：

| # | 事实 | 证据（adb 实测） |
|---|---|---|
| 1 | **算法仍可被 root 改掉** | 某次 boot 后 `comp_algorithm` 停在 `[deflate]`；`CONFIG_ZRAM_DEF_COMP="lz4kd"`，即 deflate 是**被写进去的**；`echo lz4hc > comp_algorithm` 返回 `EBUSY`（`dmesg: Can't change algorithm for initialized device`），唯一改写路径是 `swapoff + reset + 重写`，而模块当时要 30 min 才复检一次 |
| 2 | **ROM 的 zram 主不是 mmd** | `/product/etc/build.prop: vendor.zram.disable=1`；`mmd.setup_complete` 未设置、`init.svc.mmd` 不存在；真实 owner 是 `/vendor/bin/init.kernel.post_boot.sh: configure_zram_parameters()`（`disksize` + `mkswap` + `swapon -p 32758`，**完全不写算法**） |
| 3 | writeback 互斥的根因是窗口 | `backing_dev` 与 `comp_algorithm`/`recomp_algorithm` 都只在 `disksize` 之前可写，而 `zram_reset_device()` → `reset_bdev()` 在 reset 时关闭 backing device：所以"修算法"必然要重挂 backing device，旧模块选择了放弃一边 |

### 落地

- [x] 新 graft `zram_algo_lock`（`scripts/batch11_core_zram_algo_lock.py`，core `GROUP_COUNTS` 21→22）：
  - `zram.abk_comp_algo`（0444，默认 `lz4kd`）：`zram_add()` 里在创建磁盘前选定主算法；
    该 build 没有该 backend 时保留 `CONFIG_ZRAM_DEF_COMP` 并 `pr_warn`。
  - `zram.abk_lock_algo`（0444，默认 `Y`）：`late_initcall` 把
    `dev_attr_comp_algorithm.store` / `dev_attr_recomp_algorithm.store` 指向
    "记录并返回成功"的 store —— **接受写入但保留锁定值**。不用 `-EPERM`：Android 16 的
    `mmd_setup` 在算法写失败时会放弃整条 zram bring-up（含 writeback 与
    `mmd.setup_complete`），拒绝反而会重建本批次要消除的互斥。
  - 锁在 `reset` 后仍然有效：`zram_destroy_comps()` 只清 `comps[]`，不动 `comp_algs[]`。
  - 锚点全部落在**其它组的块边界或 pristine 文本**上（`default_compressor`、
    `zram_debugfs_register(zram);`、`module_init(zram_init);` 之后），不修改任何已有组的
    替换文本 —— 否则那些组的第二遍幂等会失效（实测踩过：把锁插进
    `__comp_algorithm_store` 会让 `zram_recompression` 报 `blocked_by_shape`）。
- [x] config 分档：新增 ROM 档 `ABK_515_DEFCONFIG_ROM=1` → `CONFIG_ZRAM_WRITEBACK=y`
  （默认关；`_config_enablement_apply` 现在报 `[module-owned symbols only, ROM integration]`）。
- [x] 模块侧（`ksu/abk_runtime_tunables`，v0.2.0）：
  - `abk_zram_ensure()`：只有"策略确实不成立"（算法不对 / 未初始化 / 无 swap /
    writeback 该有而没有）才改写；内核带锁时**完全不碰 bring-up**，只重设 `mem_limit`。
  - writeback 不再是"有节点就让位"：改写前先记住 `backing_dev` + `writeback_limit`，
    reset 后在同一个 pre-`disksize` 窗口**原样挂回**（同一个 loop，不新建）；
    内核支持且无人占用时按 `zram.writeback=auto` 自己建稀疏 `backing file`
    （`/data/per_boot/zram/zram_swap`，`losetup`，限额 4 KiB 单位，
    有 `compressed_writeback` 则打开）。
  - swap 在用 + 存在活跃 writeback 时明确记日志"keeping the live writeback device"并拒绝改写。
  - 监督循环改为 tick：`zram.reassert_interval_sec`（默认 60 s）复检策略、
    `zram.recomp.interval_sec` 跑 sweep；未加锁内核上算法被改在 60 s 内被改回。
  - `action.sh unlock` 说明锁只能从 cmdline 关（0444 参数）。
- [x] 测试：`test_batch11_zram_algo_lock`（单测夹具 + 幂等 + 空树降级）、
  `test_config_tiers`（三档互斥与内容）；模块夹具新增 5 个场景（自动建立 writeback、
  活跃 writeback 跨 reset 保留、活跃 writeback + swap 在用拒绝、锁内核零改写、
  监督 tick）；`implementation_audit` 新增 `core:zram_algo_lock` 整文件/函数级断言。
- [x] 门禁：`py_compile`、`bash -n`、单测 360 项全绿；`step_audit` /
  `implementation_audit` / `smoke` 在 167/178/194 全部 OK。
- [x] CI 编译修复：ABK CI run 34497599075（`5.15.X-android13-lts`）在 `编译内核`
  失败，clang 报 `drivers/block/zram/zram_drv.c:75:14: error: use of undeclared
  identifier 'abk_lock_algo'` —— `module_param(name, ...)` 会把 `name` **当作变量名**
  编译，而变量叫 `abk_zram_lock_algo`。已改用两名字形式
  `module_param_named(abk_lock_algo, abk_zram_lock_algo, bool, 0444)`。
  这类"文本门禁全绿、编译才炸"的错误已写进 `AGENTS.md` 的 step-authoring traps（第 5 条），
  并在单测里加了一条扫描：文件里每个 `module_param(X, ...)` 都必须有同名变量声明
  （真机树上验证：只有 `num_devices` 用单名字形式，且已声明）。
- [ ] 待验（需刷入新内核）：`zram.abk_lock_algo` / `zram.abk_comp_algo` 出现且 0444；
  root 写 `comp_algorithm=deflate` 后节点仍为 `[lz4kd]`（dmesg 有 "is locked to" 一行）；
  `ABK_515_DEFCONFIG_ROM=1` build 上 `backing_dev` 被模块挂上且 `writeback_limit` 生效。
- [ ] 待验（本模块刷入即可，无需新内核）：60 s 内把被改掉的算法改回；日志出现
  `rewrite: size=…`；`action.sh status` 的 `policy` 行。

### 本轮顺带修正（旧实现的两处判断）

- 旧模块把"内核暴露了 `writeback` 节点"当成"ROM 的 mmd 在管 writeback"而整体让位，
  在本机（节点不存在）看不出来，一旦开了 `CONFIG_ZRAM_WRITEBACK` 就会把算法策略
  白送出去：现在只有 `backing_dev` 非 `none` 或 `mmd.setup_complete=true` 才算"有人在用"。
- 旧模块每次 boot 都无条件接管，撞上 ROM 的 `init.kernel.post_boot.sh`（本机 32 s）
  就会 `swapon`/`disksize` 双双失败并留下半套状态（真机日志：`swapon failed` →
  `write failed: disksize` → `RECOVERY FAILED`）。现在算法已正确就根本不动设备。

### 真机验证（本轮已跑完，均为未加锁内核上的模块侧行为）

| 验证 | 结果 |
|---|---|
| 装 v0.2.0 模块 | `ksud module install` + 就地应用 `modules_update`，`action.sh status` 打出新字段（`zram.abk_lock_algo absent (module enforces the policy instead)`、`policy in force`） |
| 监督 tick | 日志每 60 s 一条（`reassert=60s`），与 `zram.reassert_interval_sec` 一致 |
| **用户切断算法** | 模拟 root 用户 `swapoff + reset + echo deflate + disksize + swapon`：60 s 内被模块发现并改写回 `[lz4kd]`，日志 `algorithms changed behind the module (primary=deflate …)` → `rewrite: size=17179869184 …` → `zram ready` |
| 容量保持 | 同一次改写把 ROM 配置的 **16 GiB 原样保留**（`/proc/swaps` 16777212 KB） |
| `mem_limit` | `mm_stat` f4 = `3983622144`（RAM 25%）真机写成功 |
| writeback 原语 | 在本机（无 `CONFIG_ZRAM_WRITEBACK`）直接调用 `abk_zram_create_backing_dev`：生成稀疏 1 GiB 文件（`ls` 显示 1073741824 B，仅占 ~1 MiB 块）、`losetup -f` 取到 `/dev/block/loop49`、挂载成功、`losetup -d` 卸载干净 |
| 未验证 | 内核锁本身（需要刷入用当前仓库重建的内核）；`backing_dev` 节点的真正写入（需要 `CONFIG_ZRAM_WRITEBACK`） |

### 真机踩到的两个 mksh 32 位陷阱（已修 + 测试锁定）
本机 `/system/bin/sh`（Android mksh）的算术与 `[ -gt ]` 都是 **32 位**：
`15561024 * 1024` = `-1245380608`、`$(( 17179869184 ))` = `0`、`[ 17179869184 -gt 0 ]`
为假；KernelSU 用的是自带 busybox ash（64 位），所以只有从终端/`adb shell`/ROM init
路径进入时才暴露。

1. `mem_limit`：`abk_mem_total_bytes` 与 `* 25 / 100` 在 shell 里算 → 得到负值 →
   内核拒绝写入 → **压缩内存上限静默失效**（真机日志 `write failed: … <- -10697441`）。
   现已改为 `abk_mul_div` / `abk_mem_pct_bytes`（awk 64 位）。
2. `disksize` 保持：`[ "$_sd_live" -gt 0 ]` 对 16 GiB 为假 → 模块把健康设备当成"没有容量"
   而回退到 `MemTotal/2`，**把 16 GiB 砍成 7.97 GiB**（真机实测）。现改为 `abk_gt`
   / `abk_le`（awk）。
   同类问题也在 `tools/cached_freeze_reclaim.sh`（`--quota-mb` 的 `* 1024 * 1024` 与
   每组的 `memory.current` 字节比较）里修掉。

### Batch 11 附带修复（两个既有缺陷）

- [x] `tools/autofdo_515_profile.sh` **在仓库里从未提交过**（README/plan 记为已落地，
  单测因此固定 7 项失败并在该处中断；测试自身还传 `C:\...` 路径给 WSL bash，在
  Windows 上根本无法运行该工具）。本次补齐完整实现：`init`（只接受 5.15 身份的树、
  写 `manifest.env`，记录 kernel 版本 / vmlinux sha256 / .config 指纹 / source revision /
  toolchain / `scripts/Makefile.autofdo` 是否存在）、`record`（adb + simpleperf，落
  `perf.data` 并记设备指纹）、`convert`（create_llvm_prof，可选 simpleperf inject 与
  llvm-profdata）、`validate`（重算 vmlinux sha256，哈希不符即失败）、`build-env`
  （打印 `CONFIG_AUTOFDO_CLANG=y` / `CLANG_AUTOFDO_PROFILE=`）。测试像其它 shell 测试
  一样做 WSL 路径映射；工具对 CRLF 的 Makefile/manifest 也能解析（Windows checkout）。
- [x] `tools/cached_freeze_reclaim.sh` 原本是 `#!/bin/bash` + `set -euo pipefail` +
  bash 数组 + 只认 cgroup v2，在这台把 memory 控制器挂在 **v1** 的设备
  （`/dev/memcg`、`memory.usage_in_bytes`、`freezer.state`）上完全跑不起来。已改为
  POSIX sh 并同时支持两种布局（v2：`memory.current`/`cgroup.freeze`；v1：
  `memory.usage_in_bytes`/`freezer.state`），新增 `--list`（只报不写，用于诊断
  "为什么 cfr 什么都不做"）、`--cgroup-root` 可重复、默认根为
  `/sys/fs/cgroup` + `/dev/memcg`；无组可扫时明确失败而不是静默成功。
  真机实测还发现两点并已修/接：这台 ROM 的 v1 **没有 `uid_*` 组**，用的是命名组
  （`freeze-app` / `game` / `mimd` / `protect_memcg_*`，`memory.reclaim` 由本模块的
  `memcg_v1_reclaim` 移植提供 ✓），因此新增 `--group NAME` 与 `cfr.group` 配置项
  （显式列出，绝不擅自扫厂商组）；`--list` 对"已发现但当前为 0 字节"的组也会打印
  （否则"无输出 + 退出 0"会被误读成"没找到"）。变量名 `GROUPS` 与 bash 内建的
  用户组列表冲突，已改名 `GROUP_NAMES`（默认分支曾被它污染）。
  模块改为把该工具打进 `bin/`（`embed.conf`）并在 `CFR_ONE_SHOT=1` 下调度，
  **删掉了此前模块内重复的 sweep 实现**，CLI 与模块共用一份代码。

### Batch 12 伴生模块 v0.4.0：门控 zsmalloc 压缩整理（真机实验驱动）

- [x] 来源：vermeer（5.15.215-FanZiyun）"极限挤压"真机实验：杀掉全部用户进程后
  `mem_used_total` 352 MB vs `compr_data_size` 186 MB（**89% 是 zsmalloc 碎片**），
  一次全量 `compact` 用时 <1 s、返还 105 MB；整理后开销降到 3.3%。
- [x] `zram-policy.sh` 新增 `abk_zram_compact_if_fragmented()`：双门（浪费字节
  > `zram.compact.min_waste_mb` **且** 开销 > `zram.compact.waste_pct`%）同时满足
  才写 `echo 100 > compact`；判定整体走 awk（操作数可越过 2^31，见上文 mksh
  32 位陷阱）；无 `compact` 节点的内核静默跳过。
- [x] 挂接在监督器 sweep tick 之后（搭重压缩时钟）：`zram.recomp.enable=0`
  同时停掉该门，配置注释与 README 均已写明。
- [x] `tunables.conf` 新键 + `abk_known_keys` 登记：`zram.compact.enable=1`
  （默认开）、`zram.compact.min_waste_mb=50`、`zram.compact.waste_pct=15`。
- [x] 测试：模块夹具新增场景 10（go / healthy-skip / disable / 无节点四路径）
  与监督 tick 断言（碎片态下 compact 节点被写 `100`）。
- [x] 元数据：伴生模块 `module.prop` author 更正为 `FanZiyun`（原为仓库镜像署名），
  versionCode 2→4、v0.2.0→v0.4.0（code review 后直接以 0.4.0 落地）；
  `module.conf` 0.15.0→0.16.0。
- [x] code review 修复：README "唯一默认开启" 旧句更正 + 作业清单补记 compact；
  enable 解析并入仓库 `= "1"` 白名单约定；两个数值键改 `abk_clamp_uint` +
  范围文档（1..1024 / 1..500）+ 非法值告警；判定/日志合并为单次 awk 解析、
  `after` 走 `abk_read`；`tunables.conf` 注释去重（测量叙事以 README/plan 为准）；
  测试锁定 shipped 默认值（`zram.compact.enable=1`/`50`/`15` 静态 pin +
  监督 up 行 `compact=1>50MB+15%` 动态 pin）。
- [x] 真机验证（就地升级安装中模块，v0.3.0）：监督器 up 行出现
  `compact=1>50MB+15%`；健康态（5.7MB 开销 < 50MB 门）门控**零日志零写入**；
  临时压门槛到 1MB/1% 单调用成功写真实 `compact` 节点（su 上下文无 avc 拒绝），
  日志出现 `zsmalloc compaction: used …`，实测额外回收 5.4MB
  （181.0→175.6MB，pages_compacted 43382→44699）。

<a id="batch-11"></a>

## Batch 11(v0.14.0)

真机勘查（vermeer / Redmi K70，`5.15.215-android13-8-g6c35ef5f7a13`，KernelSU
`ksud 3.3.0`，SELinux Enforcing，HyperOS 移植 ROM）：**嫁接已进内核且活着，
问题是没有任何用户态去驱动它**。

| # | 结论 | 证据 |
|---|---|---|
| 1 | 嫁接活着 | `abk_recomp_algo` 存在；`recomp_algorithm=#1: … [lz4hc]`；`recompress_async`/`idle`/`compact`/`mem_limit` 都在；`dynamic_readahead=Y`；`abk_sf_*` 都在；`/dev/memcg/memory.reclaim` 可写、`memory.stat` 有 `cfr_reclaim_*` |
| 2 | 重压缩从未执行 | 无人写 `idle`/`recompress*`；`mm_stat = 4096 62 …`（只存过 1 页），`io_stat` 全 0 |
| 3 | 主算法被 ROM 锁在最差档 | `comp_algorithm` 括号在 `lz4hc`，而 `CONFIG_ZRAM_DEF_COMP="lz4kd"`；启动后再写返回 `EBUSY`，用户态无法修复 |
| 4 | ROM mmd 整链死亡 | `CONFIG_ZRAM_WRITEBACK` 未开 → `init.rc` chown 的 `writeback*` 节点不存在 → `mmd_setup`（Android 16 Rust 实现）在 writeback 步失败 → `mmd.setup_complete` 永不设置、`mmd` 永不 enable |
| 5 | zram 大而不用 | `disksize=16 GiB`、`SwapFree=SwapTotal`、`Used=0`；`pgsteal_anon=0` / `pgsteal_file=2041656`、`pswpout=759`、`Cached≈4.9 GB` |
| 6 | 其他"编进去了但不动" | `transparent_hugepage=[never]`（MADV_COLLAPSE 无载体）、`lru_gen/enabled=0x0000`（MGLRU 有代码未开）、`ZRAM_WRITEBACK` 未开 |
| 7 | 本机多余的项 | cmdline 已带 `rcu_nocbs=0-7` → `CONFIG_RCU_NOCB_CPU_DEFAULT_ALL` 在本机无意义 |
| 8 | 根权限可用、无需 sepolicy | `su -c` 下 `idle`/`compact`/`mem_limit`/`recompress_async`/`swappiness` 写入成功，`dmesg` 无 ksu 域拒绝 |

### 算法实测（64 MiB 定长 ELF 语料，单核，`hot_add` 临时 zram 设备，不动 swap）

| 算法 | 压缩后 | 压缩率 | 压缩 | 解压 | 重复文本 64 MiB |
|---|---|---|---|---|---|
| `lz4` | 31.19 MB | 2.15× | 0.60 s (107 MB/s) | 865 MB/s | — |
| **`lz4kd`（主算法）** | **31.06 MB** | **2.16×** | **0.57 s (112 MB/s)** | **955 MB/s** | **901 KB** |
| `lz4hc` | 29.31 MB | 2.29× | 1.13 s (57 MB/s) | 901 MB/s | 999 KB |
| **`zstd`（二级算法）** | **24.21 MB** | **2.77×** | 0.73 s (88 MB/s) | 330 MB/s | **868 KB** |
| `deflate` | 23.51 MB | 2.85× | 2.29 s (28 MB/s) | 208 MB/s | — |

结论：`lz4hc` 在主/二级两个位置都是劣解（热路径压缩成本翻倍只换 5.6% 压缩率；
重复数据上甚至不如 `lz4kd`）。主算法取 `lz4kd`、二级取 `zstd`，
且**不允许运行时修改**：内核参数只读、模块无任何算法/容量配置项。

### Batch 11 落地进度

- [x] 内核侧：`zram_secondary_comp` 默认 `lz4hc` → `zstd`，参数 `0644` → **`0444`**
  （真机实测 0444 连 KernelSU root 写入都是 `Permission denied` → 运行时锁死）；
  同步 `abk_stable_core.py` 组描述、`implementation_audit.py`（含 0444 断言）、
  `smoke.sh`、`stable_5_15_test.py` 夹具、`tools/` 帮助文本、`module.conf`。
- [x] 新资产 `ksu/abk_runtime_tunables/`（KernelSU 模块，非 graft、不写内核树）：
  `common.sh` / `zram-policy.sh` / `post-fs-data.sh` / `service.sh` / `action.sh` /
  `tunables.conf` / `embed.conf` / `README.md`。策略硬编码（主 `lz4kd`、二级 `zstd`、
  `mem_limit`=RAM 25%、容量继承 ROM）；接管序列
  `swapoff → reset → 算法 → disksize → mem_limit → mkswap → swapon -p`，
  带安全门（swap 在用则不改写）、writeback 内核自动让位、`state/` pidfile 与监督循环。
- [x] 打包与注入：`scripts/build_ksu_module.py`（确定性 zip；`embed.conf` 把
  `tools/zram_recompress_trigger.sh` 注入 `bin/`，保持单一实现）、
  `scripts/ak3_bundle_ksu_module.py`（AnyKernel3 树/成品 zip 两种注入 + 幂等围栏 + `verify`）；
  `after_patch` 自动执行，无 AK3 树则告警跳过，`ABK_515_KSU_MODULE=0` 关闭。
- [x] `tools/zram_recompress_trigger.sh`：新增 `--idle-age SECS`（年龄语义）、
  标记与 pass 分离（`--daemon` 不再每轮重标）、`--mark-each-pass` 显式化、
  同算法护栏（退出码 3）、参数校验统一退出码 2。
- [x] 测试：`test_runtime_tunables_module`（打包确定性 / AK3 注入幂等与校验 /
  策略常量与接管顺序 / 夹具行为：接管改写、swap 在用拒绝、writeback 让位、
  监督循环在失败后仍继续、未知键告警、数值钳制）。
- [x] 门禁：`py_compile`、`bash -n`（含 `ksu/*/*.sh`）、单测全绿；
  接管序列已在真机逐条实测通过（含用 `swapon -p 0` 保持 ROM 的 swap 优先级）。
- [x] 真机复验（刷入本模块后）：`action.sh status`；重启后 +60/+120 s 算法未被 ROM 改回；
  swap 正常；`mm_stat.compr_data_size` 在冷页被重压缩后下降；无 `u:r:ksu:s0` 拒绝。
  （复验结论见 Batch 12：接管在某些 boot 会与 ROM 的 `init.kernel.post_boot.sh` 撞车，
  已被 Batch 12 的"无需改写就不改写 + 60 s 复检"取代。）
- [x] ~~可选（需另一次刷机，且与算法强制互斥）~~ → Batch 12 已解决互斥：内核锁使算法
  不再依赖抢占 pre-`disksize` 窗口，`ABK_515_DEFCONFIG_ROM=1` 的
  `CONFIG_ZRAM_WRITEBACK=y` 现在与算法策略并存。
- [x] ~~待验（Batch 10-4 遗留）：`abk_sf` 在 walt governor 下是否长期 boosting~~ → **会，而且必须禁止**。
  已在 Batch 10-5 收口：真机 `ftrace schedwalt/waltgov_next_freq` 抓到 governor 算出 766 MHz
  而簇恒为 1785600，`total_trans` 十余秒不动；`abk_sf_enable` 默认已改 `false` 并加三条
  调频权 gate，`bin/abk_fas_check.sh --probe` 可在 20 秒内判定。
  仍留一项（与本问题无关）：`dmesg | grep recompression` 注册日志因 ring buffer 滚动未取到。

<a id="batch-10-6"></a>

## Batch 10-6(v0.17.1)

### Batch 10-6 落地进度（超大核"不被调用"结案：上限持有者同时在决定放置，v0.17.1）

症状（上报）：刷机后打开应用时超大核很闲，负载基本落在别的核上。
设备 Redmi K70（vermeer / SM8550），`5.15.215-202609201-FanZiyun`，无线 adb + su。

**结案链（每一步都是真机实测，不是推理）**

| # | 事实 | 证据 |
|---|---|---|
| 1 | ABK 的 floor **在本机是执行的**，本批次一度误判为惰性（已还原并记录） | 三个 policy 的 governor 全是 `walt`，但载荷故意挂在 `android_vh_scheduler_tick` + `android_vh_cpufreq_resolve_freq`（与 governor 无关：见 `scripts/batch10_perf_sched_policy.py` 的模块 docstring 与 `_POLICY_V1` 注释、`late_initcall(abk_sf_init)`）；`/sys/module/cpufreq_schedutil/parameters/abk_sf_*` 存在且 `abk_sf_boosting` **不存在** ⇒ 刷机内核是 v1 载荷，无归属闸门，enable=Y 时会棘轮。真机验证：临时 `echo Y` 后本工具立即 RC=1 并给出修法，`echo N` 复原后 RC=0 |
| 2 | 谁在钉频：Scene 的 profile，不是 metis、不是内核 | `scene-daemon`（`/data/user/0/com.omarea.vtools/files/scene-daemon`）的 fd 里持有 `policy0/3/7/scaling_max_freq`（写）与 `scaling_cur_freq`（读），外加 `/proc/sys/walt/sched_per_task_boost`、`/dev/cpuset/top-app/3-7/tasks`；`/data/user/0/com.omarea.vtools/files/profile.json` 的 `features.limiter` 逐档给出每簇 `{max,min,margins}`：`idle` 档超大核 max=**1843200**、`inactive` 档 **2092800**、`p1..p4` 2476800/2476800/2726400/2995200（满血 3187200，即 58%~94%） |
| 3 | **上限会改写调度器眼中的核大小**（这是症状的直接机制） | `schedwalt/update_cpu_capacity` tracepoint 直读：`cpu=7 arch_capacity=1024 thermal_cap=1024 fmax_capacity=277 max_freq=864000 max_possible_freq=3187200 rq_cpu_capacity_orig=277`，同一时刻 `cpu=3 ... rq_cpu_capacity_orig=503..749`。即 **EAS/WALT 的 capacity 按 `scaling_max_freq/cpuinfo_max_freq` 缩放**，上限被压到 27% 的超大核在放置器眼里比中核还小 |
| 4 | 上限以 ~12.5 Hz 抖动，放置决策读到的是抖动快照 | 4 秒内 `update_cpu_capacity` 137 次、`cpu_frequency_limits` 44 次；超大核 `total_trans` 已达 5.4e5（little 1.3e5、mid 1.0e5），`--sample 10` 实测 trans/s ≈ 64~96 |
| 5 | 冷启动实测：主线程基本不上 prime | 4 个真实应用（网易云/微信/酷安/高德）冷启动，`sched_find_best_target` 的 `most_spare_cap` 直方图里 app 线程几乎全是 3/4/5/6；`start_cpu=7` 的扫描每次都退回非 prime；主线程 50 ms 采样落在 cpu7 的比例 1/40~16/40；启动瞬间超大核上限常为 729600~998400（23%~31%） |
| 6 | **A/B 证明归因** | `kill -STOP scene-daemon` + `echo 3187200 > policy7/scaling_max_freq`：该 policy 在整次启动窗口内 `cpu_frequency_limits` **0 次**（上限不再抖动），`rq_cpu_capacity_orig` 稳定 1024；网易云冷启动主线程在 50ms 采样里落在 prime 的次数 **5/36 → 11/37**，`TotalTime` 2661 ms → **2227 ms（−16%）**，cpu7 占用从"最低"变成与中核持平（91% vs 93%）。随后 `kill -CONT`，Scene 已在数秒内重新接管（下一轮 p7 上限又变回 1708800/864000） |
| 7 | 另有两处 Scene 主动改写、非 ABK | `/proc/sys/walt/sched_upmigrate` 从 `60 95` 变成 `70 70`（实验中途被 Scene 写入，最后一轮已交还给 Scene）；cpuset：`common_app` = `0-2 / 0-6 / 0-6 / 0-7`、`common_gaming` = `0-2 / 0-5 / 0-5 / 0-7`，实测王者荣耀 236 个线程全在 `top-app/0-5`（物理上碰不到 cpu6/7） |

**本批落地的修法（不越红线：ABK 不抢调频权，只把这件事变成可判定、可回归的观测）**

- [x] `tools/abk_fas_check.sh` 新增**容量翻转判定**：每 policy 计算
      `cap_view = cpu_capacity × scaling_max_freq / cpuinfo_max_freq`（就是
      `rq_cpu_capacity_orig`），快照给出 WARN，`--sample` 统计"最大核不再是最大核"
      的轮询占比，超过 `--invert-pct`（默认 5%）判 **新退出码 4** 并指名去改上限的持有者；
      表格新增 `ceilings=`（上限换了几个点，看的是"爬升"还是"钉死"）与 `cap_view=min-max`。
- [x] 修掉上一轮工具自身的两个缺陷（都在真机暴露）：
      ① 负载门控原来用 `/proc/loadavg`，1 分钟均值滞后会让空转手机被判
      `FROZEN_UNDER_LOAD`（实测误报）；现在用采样窗口内 `/proc/stat` 的**实测 busy 百分比**
      （新增 `--min-busy`，默认 5），loadavg 只作上下文打印；
      ② 轮询太重：`rd()` 原来是 `cat|tr` 两个进程，`policies()`/`cpuinfo_*`/`cpu_capacity`
      每轮重复读 —— 10 秒窗口只跑 3 轮，改成 `head -n 1` + 常量缓存 `CONSTS`/`POLICY_LIST`
      后同样 10 秒跑 16 轮；
      ③ **32 位溢出**：`cpu_capacity × scaling_max_freq` = 855×2803200 = 2.4e9 在 mksh 里
      溢出成负数（实测 `cap_view=-677`）。第一版改成 kHz 先除 1000 再乘，但那会在某些
      点上与内核的整数商（`arch × max / imax`）截断不一致；最终形态两侧都走 awk 精确
      乘除——工具 `cap_view()` 与 companion `abk_mul_div()` 同一公式——真机夹具
      855/949/1188 全对；
      ④ `usage()` 的 `sed -n '2,43p'` 改成 `# ----8<---- end of help` 标记，加选项不再悄悄截断帮助。
- [x] companion `abk_report_dvfs_state()`：每 policy 增记 `arch=`/`cap_view=`，翻转时 WARN；
      并把 `abk_sf_enable` 的判定改成诚实的三分支（无 schedutil policy → 惰性，只 log；
      schedutil policy 被钉 min==max → WARN；否则不提）。**companion v0.5.0 → v0.6.0**。
- [x] `docs/porting_policy.md` 红线 5 扩写：交出调频权要**同时**交出 `scaling_max_freq`，
      因为那个节点同时是容量节点；并记录"放置失败是静默的"这一事实。
- [x] 纠正 `tools/abk_fas_check.sh` 头部、companion README、根 README 里"非 schedutil governor
      会让 floor 棘轮"的错误说法（本表第 1 行）。
- [x] 单测 +10 条断言（RC=4 存在、busy 门控取代 loadavg、32 位安全公式、常量出循环、
      `abk_report_dvfs_state` 的 `cap_view=`/WARN/三分支/glob 路径）；版本 0.17.0 → **0.17.1**。
- [x] 真机 4 分支回归：healthy→RC=0（`cap inversion: 0/5`）、starved→RC=4（5/5）、
      ramp（上限来回翻）→RC=4（4/6=66%）且 `--invert-pct 60` 时降为提示 RC=0、
      live（本机现状）→RC=4（5/16=31%，worst `policy7=548/1024k vs policy3=626/855k`）；
      companion 报告在真机打印 `arch=/cap_view=` 正常。
- [x] 门禁：`bash -n`（含 `tools/`、`ksu/*/*.sh`）、`compileall`、单测全绿；
      本轮未动 registry（`scripts/*.py` 无改动），故沿用上批三档树级结果。
- [x] 待验（与上批同一项）：ABK CI 编译。——已验：本批载荷自 `a48d069` 起指纹不变
      （`4e2a7a19be82aba2`），其后 `a1d38d8` / `8b8bf5d` 两次构建均 success（见 10-6 节
      CI 表），编译结论对 10-5 载荷成立。

**Scene 侧执行项（本模块不能替它改，改了就是抢调频权）**

1. `profile.json` → `features.limiter` 里第三个条目（= `policy7`）的 `max` 提到 3187200，
   至少保证 `cap_view(超大核) > cap_view(中核)`：即 `max7 > max3 × 1024/855`；
   `idle/inactive` 两档同样处理（现在分别是 1843200/2092800，是启动瞬间最容易撞到的档）。
2. `margins` 是 Scene 自己的爬升限速（`"300 1977600:150"`），启动窗口的第一秒正落在
   它还没爬上去的时候；调小或允许超大核一步到位。
3. 若希望轻负载用上超大核，`common_app` 的 `@cpuset` 第二/三项（0-6）里至少给一个含 7 的组；
   游戏档 `common_gaming`（0-5）是刻意把游戏线程关在超大核之外的，那是它的稳帧策略，按需取舍。
4. `sched_upmigrate` 现在被 Scene 写成 `70 70`（原来是 `60 95`）——这一项本身无害，
   但在上限不放开的前提下它没有生效机会（实测改阈值对放置无影响，见上批实验）。

回归阈值（下次再看"超大核积极不积极"就按这几条量）：`abk_fas_check.sh --sample 20`
必须 RC≠4，且 `cap inversion: 0/N polls`；`policy7` 的 `ceilings` 在启动窗口内 ≤3、
`cap_view` 下界 ≥ 中核 `cap_view` 上界；网易云冷启动 `TotalTime` ≤2300 ms。

### Batch 10-6 审查收口（/code-review 两轴：Standards × Spec，fixed point = `beb3b4f`）

审查方式：`git diff HEAD`（16 文件 / +1397）交给两个互不共享上下文的子代理并行做——
Standards 轴对照 AGENTS.md、docs/group_recipe.md、docs/porting_policy.md 加 Fowler 味道基线；
Spec 轴以本文件的两节 + 当次需求为规格，**逐条去代码里验，不信声明**。

**Standards 轴 3 条硬伤（全部已修）**

| # | 问题 | 为什么是硬伤 | 修法 |
|---|---|---|---|
| S1 | 迁移路径只认 v1 一种旧形状 | 带 **Batch 10-2** 载荷（`android_vh_map_util_freq_new` 形状，commit `3cd05e8` 曾上线并编译通过）的树既不匹配当前载荷也不匹配 v1 锚点，却仍匹配 `_TAIL_OLD` ⇒ 走普通插入 ⇒ 同一文件**两份 `abk_sf_*` 定义**，而组状态照样报 `applied`。这正是 group_recipe §2「事务性：部分树不可能构建成功」与 AGENTS.md 陷阱 5 说的那一类：文本门禁全绿，只有编译会炸 | 新增 `has_unknown_policy()`：树里已声明 `static bool abk_sf_enable` 而两种已知形状都不匹配 ⇒ 组返回 `blocked_by_shape` 并**一字不写**；单测用 10-2 形状夹具钉住状态、无写入、且 v1/当前形状不被误伤 |
| S2 | 只读分区门禁的作用域自相矛盾 | 旧正则把 sysfs 的 `/devices/system/` 也当成 `/system` 分区，逼出 module 脚本里 `devices/*/cpu/` 的 glob 变形；而扫描只走 `module_dir.glob("*.sh")`，**漏掉 embed.conf 打进 `bin/` 的工具**——同一模块里两套规矩，规矩还被绕过了 | 规则改准：`/(vendor|odm|product)\b|(?<!/devices)/system\b`，并把同一套断言扩到归档里的 `bin/*.sh`（含 SELinux 那条）；common.sh / action.sh 里为躲旧正则而写的 glob 全部还原成字面路径 |
| S3 | 没有随组扩 `tests/smoke.sh` | group_recipe §3 要求"组落了承重标记就扩 smoke 断言"，而 `abk_sf_dvfs_owned` / `abk_sf_boosting` 一条都没有；smoke 的日志断言只比组状态，而载荷默认是**关**的，所以默认状态下"树里是哪一代载荷"完全没有门禁证据 | smoke 增三条标记断言（闸门函数、`= false` 默认、`module_param_cb` 可观测节点），并按 `sublevel_matrix` 的 debt/pre_applied 规则在该基线不该有标记时跳过 |

**Standards 轴判断类**：采纳 4 条 —— `cap_view` 三处公式不一致（现统一为**精确值**：工具与 companion 都用 awk 乘除，可直接与内核 `rq_cpu_capacity_orig` 对照，截断只剩在采样循环内部的相互比较中）；action.sh 内联 `abk_read \| tr` 改用同批新增的 `abk_read_flat`；提示路径由相对 `bin/...` 改成本文件既有约定 `$MODDIR/bin/...`；`_POLICY = _POLICY_V2` 死别名删除，而 `policy_sha256()` 从"导出却没人调用"改成拼进 graft 报告的 detail（载荷文本自身不能带摘要，带上就改变摘要），报告从此直接回答"这次构建写进去的是哪一代载荷"。
暂缓 2 条并记录理由 —— 载荷注释仍写 "Batch 10-4"（`implementation_audit.py` 把这行当承重钉在用，改名收益低于风险）；big/others 容量比较级联在三处重复（POSIX sh 没有跨文件共享库，强行抽出会造出 `tools/` 依赖 `common.sh` 的假耦合）。

**Spec 轴 5 条**

- **P1（缺失，已补）**：声称扩写了 `docs/porting_policy.md` 红线 5，实际文件里只有 10-5 的旧文本——**这条当时根本没写进去**。现已写真：`scaling_max_freq` 同时是容量节点，以及"放置失败是静默的，没有任何节点会报告这个核不可选"。
- **P2（本批最严重）**：Batch 10-6 的"更正"本身是错的（见上一节的证据行 1）。它让一份未提交的批次里同时存在两种矛盾叙述：工具/README/plan 说"惰性"，而载荷 docstring、`_POLICY_V1` 注释、10-5 自己的 A/B 说"会执行"。现已全部收敛为一种说法，并补上可操作的判别法（`abk_sf_boosting` 是否存在）。
- **P3（真机缺陷，已修）**：工具采样临时文件写死 `${TMPDIR:-/data/local/tmp}`，在没有该目录的测试机上被 `set -e` 直接打死 ⇒ 改为 TMPDIR → /data/local/tmp → /tmp → `.` 取第一个存在者。
- **P4**：即 S1，两轴各自独立发现同一件事。
- **P5（范围，保留）**：action.sh 的 "dvfs owners" / "fas health" 两行不在任何声明里，属小幅扩围；保留，因为它们是 companion 的展示面且全程只读。

**门禁与真机**

- `compileall` 0、`bash -n` 0、单测全绿（含 S1/S2/S3 的新钉）；`step_audit` / `implementation_audit` / `smoke` 在 **167 / 178 / 194** 三档全绿（本批动了 registry：新增形状守卫与载荷注释，故重跑）。
- 新增一道**设备 shell 语法门**，并已写进 AGENTS.md 的 Verification 节：`tools/*.sh` 与 `ksu/**/*.sh` 必须额外过真机 `sh -n`。理由是本批实测——单引号 awk 程序里一个撇号（`module's`）提前终结了字符串，`bash -n` 放过、本地全绿，设备上第一次进采样循环就 `syntax error: unexpected '('`。构建机专用脚本（`abk_rollback.sh` 等）按 `#!/usr/bin/env bash` 设计排除。
- 真机回归（Redmi K70）：healthy ⇒ RC=0 且 `cap_view=1024` 精确、starved ⇒ RC=4（277 vs 749）、**armed v1 载荷 ⇒ RC=1 并给出修法**、复原 ⇒ RC=0、companion 报告 `arch=` / `cap_view=` 正常。
- 载荷指纹：v1 锚点 `5b341516e8ca1e56` **未变**（逐字节冻结仍然成立），当前载荷 `4e2a7a19be82aba2`。

**ABK CI（本批的编译验，`待验` 项）**：按 run `34517053732` 的**完全相同输入**在 `fanziyun/ABK` 的 `dev` 分支重新派发 `Android 内核构建-自定义`（workflow id 276392595；android13 / 5.15 / X / lts / ksu None / zram+full_algo / ntsync / virt 678 / 同一条 7 段 `custom_external_modules`）。CI 克隆本仓库默认分支，故必须先推送 `main`。
构建结果：**run `34553441530` 一次通过（success）**，job
`103120927194`（`5.15.X-android13-lts / 5.15.X-android13-lts-None`）2026-09-11T02:08:16Z →
02:28:37Z，产物 `None_kernel-android13-5.15-X.zip`（80,649,905 B，artifact 10182112517）。
关键日志（逐条从 job log 取的，不是推断）：

- `[ABK module] version: 0.17.1` ×3 个子模块 ⇒ CI 克隆到的就是本批推送的 `main`；
- `stable_perf_backport/schedutil_smart_policy: applied` ⇒ v2 载荷（指纹
  `4e2a7a19be82aba2`）确实写进了这棵树，并且**编译通过**：AGENTS.md 陷阱 5 那一类
  （`module_param_cb` / `kernel_param_ops` / `strcmp` / `BITS_PER_LONG`）到此关闭；
- `ok: abk_runtime_tunables is bundled and its installer block is present` ⇒ companion
  v0.6.0 随 AnyKernel3 打包成功（本批改过它的 `common.sh` / `action.sh` / `embed.conf`）；
- perf 子模块汇总 `{already_present: 5, applied: 7, blocked_by_shape: 1}`，唯一的
  `blocked_by_shape` 是 `blk_mq_suspend_wakeup_abort`（lts 基线的既有债务，与本批无关）；
- 全日志无 `error:` 编译诊断。

复跑记录（同一条注入串、同一份 `dispatch.json`，只换被构建的提交）：

| 提交 | 改了什么 | run | 结果 |
|---|---|---|---|
| `a48d069` | 本批全部代码 | 34553441530 | **success**（job 103120927194） |
| `a1d38d8` | 更正启动采样计数 + 记录本结果 | 34591231732 | **success**（job 103236756742） |
| `8b8bf5d` | 两处注释/文档里的数字对齐 | 34593035429 | **success**（job 103242443028） |
| `5692b56` | 补跑设备门 + 工具 off 分支（`tools/` 进产物，载荷不动） | 34599579302 | **success**（job 103263329417） |
| `a50df6e` | 真机 status 快照揪出的 awk `%d` 钳位修复，companion **v0.6.2**（`common.sh` + 进包的 `tools/cached_freeze_reclaim.sh`，载荷不动） | 34611016147 | **success** |

第四跑（构建 `5692b56`，日志 `head_log` 行确认模块克隆就停在这个提交）的日志：`[ABK module] version: 0.17.1`、
`stable_perf_backport/schedutil_smart_policy: applied`、
`stable_perf_backport: {already_present: 5, applied: 7, blocked_by_shape: 1}`、
`ok: abk_runtime_tunables is bundled and its installer block is present`（这次随包打进的是
companion **v0.6.1**），过滤掉工作流自身回显之后编译诊断计数为 **0**——全日志唯一含
`error:` 的行是 `continue_on_error: false` 的配置回显。
前四次构建的载荷指纹都是 `4e2a7a19be82aba2`：`git diff a48d069..HEAD -- scripts/` 为空，
载荷字节未变（`5692b56` 改的是进包的 `tools/` 与 companion 版本号，不触载荷），
所以编译结论对 HEAD 成立。第五跑（`a50df6e`，v0.6.2）同样核验了这条 diff 为空，
指纹链延续成立。此后仅 `plan.md`
这类不进产物的文件再变化时，不再需要重跑。

- [x] 设备侧 shell 门（AGENTS.md 新增的 `sh -n`）已在无线调试重连后补跑，对 HEAD
      （含其后注释块改动，及本轮 off 分支新逻辑）：`su -c 'sh -n'` RC=0；容量夹具
      `855×2803200/2803200=855`、`1024×2956800/3187200=949`、溢出位
      `855×2803200/2016000=1188`、非数字输入 →0，四条全对；`--sample 8`（就是当初
      awk 撇号炸掉的那条循环路径）与 `--probe`（4s 加载 + 8s 衰减）均走通、RC=0。
      本机快照：三 policy 全 `walt`、`/proc/fas` uid:0、`abk_sf_enable=N`，无钉死无翻转。
- [x] 补跑时确认并修掉工具的一处口径缺口：`abk_sf_enable` 读出 off 时工具原先完全沉默，
      但那是**运行时状态**——10-5 之前的载荷没有所有权门控，而默认翻 N 之前的构建重启就
      重新武装。现在 off 分支在缺 `abk_sf_boosting` 节点（即 pre-10-5 载荷）时 WARN 并
      `flag 1`，指向 `tunables.conf` 的 `sched.abk_sf_enable=0` 或升级载荷；10-5 载荷上
      保持静默（本机实测：`enable=N` + `boosting` 节点存在 → 无 WARN、RC=0，正是设计意图）。
      单测加钉（`runtime-only` / `no abk_sf_boosting node`）。
- [x] 真机 CI 测试：刷入 `5692b56` 构建（`5.15.216-202609202-FanZiyun`，companion 随包
      装为 v0.6.1），首启 status 快照逐项判读全部符合设计——锁回读 `Y/lz4kd/zstd`、
      三 policy 全 `walt`（10-5 交接成立）、`abk_sf_enable=N`、sweeps 存活、
      `proactive reclaim` 按默认关。唯一异常恰是它的价值：boot 22:15:00 的
      `mem_limit readback is '536870912', wanted 536870911`。`536870911 =
      floor(2147483647×25/100)`——`abk_mul_div` 的 `printf "%d"` 要经过 awk 构建的
      int 转换，这一次（且仅这一次）服务上下文的 awk 把 `MemTotal` 字节
      `15889203200` 钳到了 INT32_MAX；内核又把 512MiB−1 向上取整回 512MiB，
      60 s 重设即自愈（快照与后来实机 `mm_stat f4` 都是真 25%）。属 README 记载的
      32 位陷阱家族，但依赖「awk `%d` 恰好 64 位」这个假设本身就不该留：
      字节输出的格式全部改 `%.0f`（double 对 2^53 以下整数精确，与 int 宽度无关），
      `cached_freeze_reclaim.sh` 的 4 GiB 配额换算（今天就会越 2^31）同改；
      `cap_view` 只打印容量（≤1024）保留 `%d`。设备门重过：`su -c 'sh -n'` 两文件、
      mksh 下 `15516800×1024`、`×25/100`、`4096×1048576=4294967296` 夹具全精确。
      companion **v0.6.2**（`a50df6e`），第五跑（34611016147）成功：载荷 `scripts/`
      与 `module.conf` 相对 `a48d069` 仍零改动（指纹链保持成立），`head_log` 确认
      模块克隆在 `a50df6e`，随包 companion 为 v0.6.2，perf 汇总不变，编译器格式的
      `error:` 诊断 **0**（31 处命中全部是工作流 YAML 自身的 `echo "::error::"`
      模板回显，非诊断）。「随包 companion 为 v0.6.2」的产物级证据链（构建 job
      103301236345 日志）：`head_log` 行即 `a50df6e …(v0.6.2)`，随后
      `[ABK module] injected abk-ksu-modules/abk_runtime_tunables.zip and the
      installer block into .../AnyKernel3/anykernel.sh` + `ok: bundled and its
      installer block is present`，打包行 `adding: abk-ksu-modules/abk_runtime_tunables.zip`，
      产物 `None_kernel-android13-5.15-X`（80,650,903 B）。
- [x] 第五跑真机验收（23:19 开机、23:20 快照）：刷入的正是这条流水线的 AnyKernel3，
      模块日志头第一行报 **v0.6.2**，内核版本串与第四跑构建完全同名
      （`5.15.216-202609202-FanZiyun`）——本身就是「载荷字节未变」主张的旁证。
      修复得到 before/after 闭环：v0.6.1 boot 记
      `mem_limit readback is '536870912', wanted 536870911`；v0.6.2 boot 直接
      `zram mem_limit=3972300800 bytes (25% of RAM)`（= `15889203200` 的精确
      25%），60 s 后 reassert `3983572992` 无 readback 不一致，快照 `mm_stat f4`
      与之一致；`disksize 17179869184` 等字节行在 mksh 下全部正常，无格式化报错。
      其余逐项同第四跑结论：三 policy 全 `walt`（2016000/2592000/864000，
      report-only 行工作正常）、锁回读 `Y/lz4kd/zstd`、`abk_sf_enable=N`、
      `floor_pct=85`、`boosting=0x0`、sweeps 存活、proactive 按默认关、pelt×4。
      本批真机 CI 至此闭环。

顺带一条副产品：这次构建的是 **android13-5.15-lts（SUBLEVEL 已被 ABK 解析为 X）**，
也就是本仓库 `sublevel_matrix.py` 还没有 216 条目的那条线——载荷在它上面 applied
且编译通过，说明"给 lts 补矩阵条目"只是审计覆盖问题，不是正确性问题（仍是独立待办）。

<a id="batch-10-5"></a>

## Batch 10-5(v0.17.0)

### Batch 10-5 落地进度（smart-freq 与 FAS 的调频权收口，v0.17.0）

真机（Redmi K70 / kalama / SM8550，`5.15.215-...-FanZiyun`，无线 adb + su）压测暴露：
**Batch 10-4c 把策略改成"governor 无关"是反向修复**——它让原本休眠的策略在高通
WALT/FAS 设备上真的活了，然后立刻变成缺陷。全部结论来自实测，不是推断。

| # | 事实 | 证据 |
|---|---|---|
| 1 | FAS 的调频方式是**把 `policy->min` 和 `policy->max` 同时写成自己的目标** | `ftrace schedwalt/waltgov_next_freq` 持续输出 `policy_min_freq=policy_max_freq=cached_raw_freq`，且 `abk_sf_enable=0` 时同样成立（所以 `min==max` 是 FAS 的正常签名，不是故障签名） |
| 2 | 于是 ABK 的 floor（`85% × cpuinfo.max` 再被 `policy->max` 夹住）退化成 **"目标 = 上一个目标"** | `waltgov` 按簇需求算出 **766 MHz**（util 187/855≈22%），实际恒为 **1785600**；`stats/total_trans` 4 秒只 +4（同窗 p0 +25、p7 +133） |
| 3 | 空载 A/B 直接闭环（息屏，唯一变量 = `abk_sf_enable`） | `1`：p0 恒 1555200 / p3 恒 1920000（= 当时的簇上限）、`total_trans` 十余秒零跳变 → `0`：4 个采样周期内落到 556800 / 614400 并恢复跳变 → 再 `1`：空载下频率自己爬回 1228800 / 1651200 |
| 4 | 棘轮几乎不可解除的两个放大器 | `boost_start` 只在 `<70% 且未 boosting` 时清零 ⇒ 70–90% 死区持续累积，"持续 300ms"实际退化为"很久以前高过一次"；解除只在 tick 里判定 ⇒ NO_HZ_IDLE 下 CPU 一 idle 就不再有 tick，flag 永久冻结 |
| 5 | 但游戏里那局 1785 **不是** ABK 造成的（本批次据此更正归因） | 出现同一 pin 时 `abk_sf_enable` 已是 `N`；放开 `policy3/scaling_max_freq` 后 mid 立刻铺开 13 个频点。同游戏同 profile 的 FAS 开/关对照：开=占用 67.9% 跑 1253 MHz（45% 上限）/3.97 W/57.2 ℃，关=占用 60.1% 跑 1868 MHz（67% 上限，1785 众数 67%）/5.04 W/67.9 ℃ |
| 6 | `sceneFAS` 的实际开关面 | `/proc/fas`（metis 的 `proc_show_fas`/`proc_write_fas`）：光遇那局恒为 `forground app uid:0`（未注册），王者局为 `uid:10085=com.tencent.tmgp.sgame`。**uid 非 0 才是"已注册"**，且退出游戏不会清空 |
| 7 | userspace 抢不到调频权 | `scaling_governor` / `scaling_min_freq` 权限位被**运行时反复 chmod**（观测到 0444↔0664、属主 root↔system，mtime 就在采样当下），root 直接写会 `EACCES` |

修法（`scripts/batch10_perf_sched_policy.py` 载荷 v2）：

- [x] `abk_sf_enable` **默认 false**：FAS/WALT 设备由厂商 FAS 独占调频；
- [x] 三条归属权 gate：`governor != schedutil` ⇒ 跳过、`policy->min == policy->max` ⇒ 跳过、
      `floor <= policy->min || floor >= policy->max` ⇒ 跳过（最后一条是**不变量**：
      `__resolve_freq()` 本就把 target 夹在 `[min,max]`，所以这两个边界外的 floor
      要么已满足、要么没有余量——"没有余量"正是把下限变成锁的唯一途径）；
- [x] `boost_start` 改真正滑动窗口（低于进入阈值的样本一律重置）；
- [x] 解除改为墙钟 `boost_release`，tick 与 resolve 两侧都判（补上 idle CPU 不再 tick 的空洞）；
- [x] 新增只读 `abk_sf_boosting`（`module_param_cb`，0444）：reason 位图。此前只能从
      频率反推状态，是这次排障绕了一圈的真正原因；
- [x] **旧树原地升级**：保留 `_POLICY_V1` 原文作锚点 + `build_upgrade_steps()`。
      单锚 `_TAIL_OLD` 在已 graft 的树上仍然命中（它就是载荷被追加的那行），
      走普通路径会在旧载荷**前面再插一份** → 重复定义、编译失败。
      单测 `the upgrade branch is load-bearing (plain insert duplicates)` 把这点钉住；
- [x] companion v0.5.0：`tunables.conf` 显式 `sched.abk_sf_enable=0`；
      `abk_report_dvfs_state()` 开机记录每簇 `gov/cur/min/max/total_trans` +
      `/proc/fas` + `abk_sf_enable/boosting`，并在 `enable=Y` 遇到非 schedutil governor 时 WARN；
- [x] 新工具 `tools/abk_fas_check.sh`（随模块打包为 `bin/abk_fas_check.sh`，只读不写）：
      `--sample N` 用"频点数/众数占比/跳变速率 + `/proc/loadavg` 负载门控"区分
      `MOVING / IDLE / PARKED_IDLE / FROZEN_UNDER_LOAD`，`--probe` 主动加负载再验回落
      （这是唯一能区分"park"与"lock"的手段）。已在真机两分支验证：空载 RC=0、
      `abk_sf_enable=Y` 撞 walt 时 RC=1 并给出修法。（Batch 10-6 一度把这条判据连同归因一起改掉，理由是"governor 是 walt 所以 floor 不执行"——**那个理由是错的**：10-4c 起载荷挂在 `android_vh_scheduler_tick` 与 `android_vh_cpufreq_resolve_freq` 上，两者与 governor 无关；现已还原，并加了一件事：按只读节点 `abk_sf_boosting` 是否存在区分两代载荷，v1 无闸门⇒FAIL，10-5 有闸门⇒降级为提示。）
- [x] 审计同步：`implementation_audit.py` 加 required/absent/function 三档钉（含
      `if (floor > policy->max)` 与 `static bool abk_sf_enable = true;` 必须消失）；
      单测新增 20 条断言（含 `module_param()` 与变量声明同名的扫描）。
- [x] 门禁：`compileall`、`bash -n`（含 `tools/`、`ksu/*/*.sh`）、单测全绿；
      `step_audit` / `implementation_audit` / `smoke` 在 **167 / 178 / 194 三档全绿**
      （`schedutil_smart_policy` 三档均 `applied`，二次 `already_present` 且字节一致；
      167 core 147 步、178 148 步、194 139 步）。
- [x] 顺带修 `tests/fetch_sublevel_tree.sh`（审计基础设施缺陷，本轮实测踩到）：它无条件
      `curl | base64 -d > "$dst"`，所以 gitiles 限流返回的短错误体会**覆盖已经下好的文件**
      ——"re-run to fill the gaps"实际上会制造新的空洞（实测 194 树里 `init/main.c`
      变 6 字节乱码、`kernel/fork.c` 变 0 字节，第二次重试又把 5 个好文件打成 6 字节，
      含本组要读的 `kernel/sched/cpufreq_schedutil.c`，表现为 `step_audit` 抛
      `UnicodeDecodeError`）。现在改为：先 `acceptable()` 判"是否已是源码"
      （≥200 B、无 NUL、开头不是 HTML），已合格的文件跳过，下载写进 `*.part`
      且只有合格才 `mv` 到位。完整树重跑从"重下 53 个文件并可能损坏"变成 1 秒 no-op。
- [x] 待验：ABK CI 编译（本批改的是 C，文本审计看不见 `module_param_cb`/`strcmp` 这类
      编译期问题，AGENTS.md 陷阱 5 的同类风险）。——已验：`a48d069` 起四次构建全绿
      （run 34553441530 / 34591231732 / 34593035429 / 34599579302，见 10-6 节 CI 表），
      载荷指纹不变。

遗留（超出本模块边界，记录以免重蹈）：FAS 未注册时 mid 簇停在 1785600 这一
"高位 park"是否由 Scene 的 profile 写死，需要在 Scene 侧核对每簇上限配置；
内核侧已经做到的是"ABK 绝不参与抢调频"，以及把这件事变成一条命令可查。
——**本问题已在 Batch 10-6 结案**（就是 Scene 的 limiter 写的）。

<a id="batch-10-4"></a>

## Batch 10-4(v0.13.0)

### Batch 10-4 落地进度（让已落地特性在真机上真正生效）

真机核查（vermeer，`5.15.215-android13-8-g6c35ef5f7a13`，即 run 34473748528
的构建）暴露出三个「编进去了但当前不生效」的机制性问题。三处都已修，
并补上触发工具。**注意这与编译正确性无关**：三处都能编过、三档锚点审计
全绿，问题在运行时触发条件。

- [x] **zram 重压缩空转（Batch 4 + 10-1，影响最大）**：
  `ZRAM_MULTI_COMP` 只提供机制。`recomp_algorithm` 为空时
  `zram->comps[1..3]` 全为 NULL，`zram_recompress()` 的
  `if (!zram->comps[prio]) continue;` 把每个算法都跳过 → `zstrm` 保持
  NULL → 直接 `return 0`。而 `recomp_algorithm_store()` 在设备已初始化后
  返回 `-EBUSY`，Android 开机早期就写了 `disksize`，用户态永远来不及。
  真机实测：`recomp_algorithm=[]`；写 `algo=zstd priority=1` → `rc=1`；
  dmesg `zram: Can't change algorithm for initialized device`；
  `[zram_recompd]` 线程确实被创建（说明派发链路通），但没有一页被重压缩。
  **修法**：新组 `zram_secondary_comp`（core）在 `zram_add()` 里、任何
  `disksize` 写入之前注册第二压缩算法；模块参数 `zram.abk_recomp_algo`
  （默认 `lz4hc`，置空关闭，可用内核 cmdline 覆盖）。
  选 `lz4hc` 的理由：比 lz4 / vendor lz4kd 压得更好，但解码与 lz4 同速，
  重压缩后的页不会拖慢缺页读；要更高压缩率可设 `zstd`（解码更慢）。
  `zram_destroy_comps()` 只清 `comps[]`、不清 `comp_algs[]`，所以 `reset`
  之后依然有效。
- [x] **schedutil 策略休眠（Batch 10-2）**：采样原挂在
  `android_vh_map_util_freq_new`——那是 schedutil 专用路径
  （`get_next_freq()`），而真机 governor 是高通 `walt`，钩子永不触发 →
  没有任何 CPU 进入 boosting → resolve 侧地板永不生效（参数可见但恒不动作）。
  **修法**：改到 `android_vh_scheduler_tick` 采样（对所有 governor 都触发）。
  关键前提已在源码核实：`scheduler_tick()` 里该钩子在 `rq_unlock()` **之后**
  调用（core.c 5437 解锁 → 5449 触发），所以 tick 上下文里无锁读 PELT 安全。
  状态按 CPU 记录，resolve 时按 `policy->cpus` 聚合。
- [x] **cgroup v1 缺口（Batch 5 + 10-3）**：真机 memory 控制器挂在 **v1**
  （`/dev/memcg`，`/sys/fs/cgroup/cgroup.controllers` 为空），而
  `memory.reclaim`（Batch 5）与 `cfr_reclaim_*`（Batch 10-3）都只挂在 v2
  路径（`memory_files[]` / `memory_stat_format()`）上。后果：
  `tools/cached_freeze_reclaim.sh` 在这台设备上完全跑不起来，
  计数器也读不到（厂商自己在 v1 上有 `memory.reclaim_once`）。
  **修法**：新组 `memcg_v1_reclaim`（core）—— 在
  `mem_cgroup_legacy_files[]` 前前置声明并复用 Batch 5 的
  `memory_reclaim()`（复用而非复制；它设置 `MEMCG_RECLAIM_PROACTIVE`，
  因此 v1 路径**自动**计入 Batch 10-3 的计数器），并在
  `memcg_stat_show()` 输出 `cfr_reclaim_*`（v1 的 stat 渲染器与 v2 不同）。
- [x] **触发工具 `tools/zram_recompress_trigger.sh`**：`--mark-idle` 把当前
  存活页标为冷（`idle=all`），之后周期性 pass 只重压缩期间没被读过的页
  （读到即清标志，正是 ZRAM_IDLE 语义），默认走 `recompress_async`。
  **第二压缩算法未注册时直接报错退出**——正是这次踩到的静默 no-op，
  工具的价值就在把它变成显式失败。`--sys-root` 供测试注入。
- [x] 验证：py_compile + `bash -n` 通过；单测新增 4 组夹具全绿
  （`zram_secondary_comp` / `memcg_v1_reclaim` / 改造后的 sched policy /
  trigger 脚本，含"未注册时必须失败"用例）；step_audit /
  implementation_audit / smoke 在 167/178/194 三档全绿
  （core 144/145/136 步，二次幂等；smoke core 21 组全 applied）。
- [x] 编译验证：ABK CI（run 34482384766，android13/5.15-X/lts）after_patch +
  编译内核 + Boot/AnyKernel3/签名 Bundle 全绿；已按惯例 bump `module.conf`
  至 v0.13.0，Batch 10-4 正式落地。
- [x] 真机复验（Batch 11 期间部分完成）：`/sys/module/zram/parameters/abk_recomp_algo`
  存在（Batch 11 起为**只读 `zstd`**）；`/sys/block/zram0/recomp_algorithm` priority 1
  = `[zstd]`（Batch 11 的模块接管后）；`/dev/memcg/memory.reclaim` 可写、
  `/dev/memcg/memory.stat` 的 `cfr_reclaim_*` 可读；`tools/zram_recompress_trigger.sh
  --status` 报 armed。
- [ ] 待验（Batch 11 遗留）：`dmesg | grep recompression` 注册日志（ring buffer 已滚动）、
  `abk_sf` 在 walt governor 下是否进入 boosting（`sched_pelt_multiplier=4` 有长期
  boosting 风险，见 Batch 11）。

<a id="batch-10-3"></a>

## Batch 10-3(v0.12.0)

### Batch 10-3 语义定义（cached_freeze_reclaim，通用名替代 MFZ）

MFZ 更名为通用名 `cached_freeze_reclaim`（组名），C 前缀 `abk_cfr_`。
范围：内核记账 + 守护进程，两件。**语义按"当前内核可无 KABI 改动实现"界定**，
不做超出实现能力的承诺（写明这一点是为了让 spec 与 registry 一致）。

内核件（观测，不做自动策略，不碰 KABI 导出结构）：

- 主动回收记账：在 `mm/vmscan.c` 的 `try_to_free_mem_cgroup_pages()` 中，
  **仅当 `MEMCG_RECLAIM_PROACTIVE`（即 memory.reclaim 路径）**时累加
  `abk_cfr_reclaim_{attempts,requested,reclaimed}` 三个进程级计数器，经
  `mm/memcontrol.c` 的 `memory_stat_format()` 输出到 `memory.stat` 文本。
  刻意不做 per-memcg 字段：`struct mem_cgroup` 属厂商可达结构，加字段有
  KMI 风险；计数器只做全局观测，per-UID 归属由守护进程侧按目录读取区分。
- freezer 观测：**不新增 tracepoint**。`kernel/cgroup/freezer.c` 的
  `cgroup_update_frozen()` 两个 `CGRP_FROZEN` 迁移点本就发上游
  `TRACE_CGROUP_PATH(notify_frozen, cgrp, frozen)`，Perfetto Freezer 轨迹与
  `am freeze/unfreeze` 验证消费的就是它。曾试过并列加
  `abk_cfr_freeze`/`abk_cfr_thaw` 私有事件，已回滚：
  (a) 与既有事件在同一迁移点重复；(b) 在 freezer.c 里写 `TRACE_EVENT`
  链接不到符号 —— 该文件 include `<trace/events/cgroup.h>` 但没有
  `CREATE_TRACE_POINTS`，`__tracepoint_/__traceiter_abk_cfr_*` 只有声明没有
  定义，ABK CI 在 `ld.lld` 报
  `undefined symbol: __tracepoint_abk_cfr_freeze`（run 34471008778）。

守护进程件（`tools/cached_freeze_reclaim.sh`，分发件，非树内 graft）：

- 默认只回收：按 cached UID 目录把 `memory.current` 全额写入
  `memory.reclaim`（= AOSP `CachedAppOptimizer` 的最大回收语义）；
  `--quota-mb N` 可选封顶（`配额`即此上限，默认 0 = 不封顶）。
- `--freeze` 可选：先 `cgroup.freeze=1` 静默该组，回收，再 `cgroup.freeze=0`
  解冻 —— 冻结是可选项，且总在同一轮内解除，不会把应用长期挂起。
  生命周期解冻（intent/job/activity 恢复）仍归平台 ActivityManager，
  脚本不重新实现它。
- 组不存在 `memory.reclaim`（未启用 memcg v2 接口）时跳过。

可观测标准（真机验证）：`memory.stat` 里 `cfr_reclaim_*` 增长、
`dumpsys activity` 冻结合集、`am freeze/compact` 手动复现、
Perfetto Freezer 轨迹有 Freeze/Unfreeze 切片。

### Batch 10-3 落地进度（cached_freeze_reclaim，已落地 + 三档审计全绿）

- [x] 实现：`cached_freeze_reclaim`（stable_backport_core，步骤脚本
  `scripts/batch10_core_cached_freeze_reclaim.py`，接线见
  `abk_stable_core.py` 尾部）；集团计数 core 18→19
  （`tests/sublevel_matrix.py` `GROUP_COUNTS`）。
- [x] 内核件：`mm/vmscan.c` 的 `try_to_free_mem_cgroup_pages()` 仅在
  `MEMCG_RECLAIM_PROACTIVE`（即 memory.reclaim 路径）时累加
  `abk_cfr_reclaim_{attempts,requested,reclaimed}`，经
  `mm/memcontrol.c` 的 `memory_stat_format()` 输出到 `memory.stat`；
  freezer 侧复用上游 `notify_frozen` 事件（不新增 tracepoint，理由见上）。
  **全部锚点均为 pristine 文本**，刻意避开 `memcg_memory_reclaim` 组安装的
  替换块 —— 否则会把该组二次幂等打断（同 zram 重压缩组的坑）。
  唯一跨组依赖是 `MEMCG_RECLAIM_PROACTIVE`（由 memcg 组定义，本组注册在其后）；
  若 memcg 组降级，本组的计数条件宏缺失会编译失败而非静默半打补丁。
- [x] 编译验证：第一轮 ABK CI（run 34471008778）在 `编译内核` 挂掉，实锤私有
  tracepoint 的 undefined symbol 问题；已按上述回滚 freezer.c 步骤并复跑全部
  本地门禁。第二轮 CI 见下方"编译验证"。
- [x] 守护进程：`tools/cached_freeze_reclaim.sh`（默认全额回收、
  `--quota-mb` 封顶、`--freeze` 可选静默后解除、`--dry-run` 演练、
  `CFR_ONE_SHOT=1` 单步可测）。
- [x] 验证：py_compile + 单测全绿（新增 cfr 夹具 + 守护进程夹具）；
  step_audit / implementation_audit / smoke 在 167/178/194 三档全绿
  （core 139/140/131 步，二次幂等；smoke core 19 组全 applied）。
- [x] 编译验证：第二轮 ABK CI（run 34473748528）after_patch + 编译内核 +
  Boot/AnyKernel3/签名 Bundle 全绿；已按惯例 bump `module.conf` 至 v0.12.0，
  本组正式落地。

<a id="batch-10-2"></a>

## Batch 10-2(v0.12.0)

### Batch 10-2 设计草案（schedutil smart_freq-PELT 策略层，未立项）

- 范围认定（据 walt_pelt_survey.md）：只保留 reason 选举 + 去激活滞回 +
  freq 上限钳制 + per-cluster 阈值表的"控制层子集"；pipeline 钉核/IPC-FMAX
  (AMU)/per-ms LRPB 闩锁不迁移。
- GKI 挂点：`android_vh_cpufreq_resolve_freq`（smart_freq 上限钳制最佳位，
  覆盖 fast/slow 两路）+ `android_vh_map_util_freq(_new)`（util→freq 改写）
  + `android_vh_scheduler_tick`/`android_rvh_tick_entry`（自维护 16ms 环形
  busy 记账窗口，替代 WALT per-ms bitmap）。per-cluster 状态放自有全局数
  组，不碰 KABI。
- 产出形态：GKI 内置策略模块（新文件 + Kconfig，仿 dynamic_readahead 的
  built-in 注册式），**明确标注为"受 smart_freq 启发的自行设计"**，非逐位
  复刻。待 Batch 10-1 落地后立项。

### Batch 10-2 落地进度（schedutil_smart_policy，已落地 + ABK CI 编译通过）

- [x] 实现：`schedutil_smart_policy`（stable_perf_backport，步骤脚本
  `scripts/batch10_perf_sched_policy.py`，接线见 `abk_stable_perf.py` 尾部）；
  集团计数 core 18（含 10-1）、perf 12→13（`tests/sublevel_matrix.py`
  `GROUP_COUNTS`）。
- [x] 验证：与 Batch 10-1 同轮审计 + 同轮 ABK CI（run 34418417022）全绿。

<a id="batch-10-1"></a>

## Batch 10-1(v0.12.0)

### Batch 10-1 设计草案（zram_async_recompress，方案 A，未注册）

- 语义：`recompress_store` 保持现扫描逻辑，但命中候选页后不再同步执行
  `zram_recompress()`，而是按现参（threshold/prio/prio_max）把
  {index, 参数} 提交到 per-device 作业队列，由专用 kthread 逐项执行；
  调用侧不再等待压缩完成（sysfs 返回"已排程"）。
- 复用 QPACE 骨架的通用件：作业队列 + kref 完成计数 + 溢出 list + 背压
  唤醒（去 QTI）；不引入 crypto_acomp —— 方案 A 的"异步"由自有 kthread
  承担（软件 scomp 的 acomp 本质同步，无收益还添 workqueue 上下文切换）。
- 5.15 锚点（全部为 `zram_recompression` 组已落地文本，跨 167/178/194
  同形）：`struct zram` 尾部（comps[] 之后）追加 per-device worker 字段；
  `recompress_store()` 的参数解析段与主循环体；`zram_reset_device()` 内
  comps 销毁前 flush 作业；`zram_add()`/destroy 建/销 worker。
- 安全要点：作业持自身 scratch page（不复用 store 的共享 page）；reset 与
  recompress 的互斥仍靠 init_lock（store 持 down_read 排程 → 返回前只排不
  等；kthread 执行时再取 down_read？—— 需按"reset down_write 先 flush 已
  排作业再销毁 comps"顺序锁死）；KMI 零改动（struct zram 非 ABI 面）。
- 开关：`type=…` 语法外新加 `async=1` 参（默认同步，行为零回归），或另立
  sysfs 属性；Kconfig 沿用 ABK 引擎行追加（参考 dynamic_readahead 惯例）。
- 验证：step/implementation/smoke 三审（重压缩组锚点已被多档断言覆盖，
  新组继承）+ ABK CI 编译门；CI 绿后 bump version 落 plan。

### Batch 10-1 落地进度（zram_async_recompress，已落地 + ABK CI 编译通过）

- [x] 实现：`zram_async_recompress`（stable_backport_core，步骤脚本
  `scripts/batch10_core_zram_async.py`，接线见 `abk_stable_core.py` 尾部）。
- [x] 验证：py_compile + 单测全绿；step_audit / implementation_audit /
  smoke 在 167/178/194 三档全绿；ABK CI（run 34418417022，
  android13/5.15-X/lts，实际 5.15.215）after_patch + 编译内核全绿。

<a id="batch-9-1"></a>

## Batch 9-1(v0.11.0)

### Batch 9-1 落地进度（dynamic_readahead_lowmem，已落地 + ABK CI 编译通过）

- [x] 来源实锤：`MiCode/Xiaomi_Kernel_OpenSource` 的
  `xiaomi-modules/mi_dynamic_readahead/dynamic_readahead.c`
  （GitLab 镜像 `MiCode-mirror/xiaomi_kernel_opensource`，`dijun-v-oss` 等
  分支），版权 © 2020-2022 Oplus。模块只注册两个 android vendor hook；
  android13-5.15 的 `include/trace/hooks/mm.h` + `mm/readahead.c`
  `ondemand_readahead()` + `mm/filemap.c` readaround 调用点均已自带
  （167/194 快照逐字节核实）→ 无需补 hook 声明/调用点。
- [x] 新组 `dynamic_readahead_lowmem`（stable_backport_core，mm/readahead.c
  + mm/Kconfig）：core_initcall 注册 `android_vh_ra_tuning_max_page` /
  `android_vh_tune_mmap_readaround` 回调，低内存 + cpuset "background"
  任务时预读上限减半、mmap readaround 收缩；剥离 xring 依赖，保留
  `readahead.dynamic_readahead=0` 运行时开关与 `CONFIG_ABK_DYNAMIC_READAHEAD`
  （defconfig lane 使能，进 `_MODULE_CONFIGS`；水位和每秒刷新跟踪
  min_free_kbytes/热插拔变化）。
- [x] 验证：py_compile + 单测全绿（新增 batch9 夹具：applied/标记/幂等）；
  step_audit OK（167 132 步 / 178 133 步 / 194 124 步 core，二次幂等）；
  implementation_audit OK（REQUIRED_CONTENT 新增断言，无 xring 残留）；
  smoke OK 三档（167/178/194：pass1 applied、pass2 already_present、
  回滚通过，核心计数 core 16→17）。
- [x] 编译验证：ABK CI（`fanziyun/ABK` run
  <https://github.com/fanziyun/ABK/actions/runs/34407686264>，
  android13/5.15-X/lts，实际 5.15.215）编译内核 + Boot 打包全绿；
  已按惯例 bump `module.conf` 至 v0.11.0，本组正式落地。

<a id="batch-8"></a>

## Batch 8(v0.10.1)

本批次从 android15-6.6 / android16-6.12 筛出的长期项目中，先落地当前模块边界
内、证据最强的 `mm/page_alloc` fallback 优化和 RCU NOCB opt-in；完整 MGLRU、large folio/mTHP、
Maple Tree + per-VMA locks 需要独立 MM/VFS rebase；F2FS/UFS/EROFS 项目留在
sibling suite。AutoFDO 仍作为独立构建工程先建立整机基线。

v0.10.1 修复：`pagealloc_fallback_reuse` 移植的 `find_suitable_fallback()`
在 5.15 基线（含 android13-5.15-lts 5.15.211）编译失败 —— 上游 6.x 使用
`MIGRATE_FALLBACKS`，5.15 无此枚举，改为按 5.15 本族的 `MIGRATE_TYPES` 哨兵
终止 fallback 遍历（`fallbacks[migratetype][i] != MIGRATE_TYPES`），保持组
`applied` 且幂等/回滚审计通过。

v0.10.2 修复：`zsmalloc_chain_size` 只搬了 sizing，漏搬了 6.2 重做里与之配套的
`ISOLATED_BITS` 3→5。`struct zspage.isolated` 是 3-bit 位域（max 7），而
`ZS_MAX_PAGES_PER_ZSPAGE` 改为 `CONFIG_ZSMALLOC_CHAIN_SIZE`（默认 8）后，8 页
zspage 的第 8 个子页隔离会让 `isolated` 7→0 回绕、`is_zspage_isolated()` 误判，
内存压缩迁移时 `putback_zspage()` 对已在链表头的 zspage 二次 `list_add` →
`kernel BUG at lib/list_debug.c:35` panic（红米 K70/vermeer 5.15.211 实测，
运行 ~4.7h 后 kcompactd 触发）。补第 5 步 `#define ISOLATED_BITS 3`→`5`
（与 android15-6.6 对齐），`implementation_audit` 的 `REQUIRED_CONTENT`
增加 `#define ISOLATED_BITS\t5` 断言。

详细来源、收益证据、依赖、验证门槛和排除项见
[`docs/batch8_long_term.md`](docs/batch8_long_term.md)。

- [x] `pagealloc_fallback_reuse`（P1，当前模块）— `rmqueue_bulk()` fallback
  mode 复用 + `find_suitable_fallback()` 清理；Android backport 测试报告
  `vm-scalability` 吞吐约 +31.6%、最坏 zone-lock 约 280ms→8ms；按 5.15
  AOSP vendor-hook 形状适配，覆盖 `mm/page_alloc.c`、`mm/compaction.c`、
  `mm/internal.h`，并完成矩阵、幂等、回滚审计
- [x] `rcu_nocb_cpu_default_all`（P1，源码已落地，默认不启用）— 增加
  `CONFIG_RCU_NOCB_CPU_DEFAULT_ALL` 和 5.15 形状的 all-CPU mask 初始化；
  `rcu_nocbs=` / `nohz_full=` 显式参数优先。目标产品是否在 defconfig 开启，仍需
  idle power、callback backlog、wakeup latency 和前后台切换 benchmark
- [x] `autofdo_515_profile`（P1，构建工程）— 针对精确 5.15/toolchain/device
  重新采集，不作为源码 graft；`tools/autofdo_515_profile.sh` 已落地（init→record→
  convert→validate→build-env，5.15 身份 + vmlinux hash 双重硬门，不注册 PatchGroup、
  不改内核树），真机采集与 A/B 基准仍属设备工程
- [x] `mglru_612_refresh`（P2，独立 MM 分支）→ **Batch 37 落地**（v0.39.0）：对象不是
  6.12，是 torvalds v6.14 的性能系列，落地 6 组；完整 v7.2 回收循环重写见 Batch 49
- [~] `large_folio_mthp_substrate`（P2，独立 MM/VFS 分支）— 完成 page cache、
  readahead、THP、rmap/migration 和 mapping order 基础设施后再接文件系统
- [~] `maple_tree_per_vma_lock`（P3，独立 MM 分支）— 高收益但涉及 VMA 生命周期、
  fault path 和 KABI，当前模块不做 bounded graft
- [~] `f2fs_readonly_large_folio` / `erofs_large_folio_zstd`（P2/P3，文件系统
  sibling suite，按镜像格式和 CPU 预算条件启用）

<a id="batch-7"></a>

## Batch 7(v0.8.0)

上游 5.15.185 合入 `drm: Add valid clones check`（Concurrent Writeback 系列，
`drivers/gpu/drm/drm_atomic_helper.c` 的 `drm_atomic_check_valid_clones()`）：
校验 CRTC `encoder_mask` 里每个 encoder 的 `possible_clones` 必须覆盖整个
mask，否则 `-EINVAL`。vendor `msm_drm`（按 5.15.178 之前 KMI 编译）的双 pipe
分屏 + CWB 拓扑不满足该校验 → 5.15.185+（2025-07/09/12 月度分支）与 lts
分支上 `drmModeAtomicCommit` 全部返回 -22，SDM 死循环提交失败，屏幕黑但
触摸/指纹/系统正常（Xiaomi 13 fuxi / 14 vermeer 实测）。

- [x] 新 child `stable_display_fix`，单组 `drm_valid_clones_revert`：两步
  required 删除（函数定义 + `drm_atomic_helper_check_modeset()` 内调用点），
  老块携带前后文使新块非空且唯一（纯空替换会撞 `replace_once` 的幂等前置
  检查永不生效；另一处 `drm_atomic_add_affected_planes()` 调用在
  `drm_atomic_helper_disable_all()` 内，锚定后续注释隔离）
- [x] 基线语义：167/.178 从未带该校验 → 组报 `already_present` 零写入
  （目标形态即 pre-185 上游形态）；194/lts 真正 `applied`；未知形态
  `blocked_by_shape` 不半打补丁
- [x] 逐分支核实 2025-07/09/12 与 lts 的函数/调用点字节一致（md5 相同），
  2025-05 确认 pre-185 形态与替换文本逐字节吻合
- [x] 矩阵/测试：GROUP_COUNTS +1，PRE_APPLIED 记录 167/.178 的
  `drm_valid_clones_revert`，`stable_5_15_test.py` 新增三夹具单测（185+ 形态
  applied/二次幂等、pre-185 already_present 零写入、未知形态降级零写入），
  "167 all-applied" 断言对 revert 子模块豁免并注明原因；
  step_audit/implementation_audit/smoke/fetch 全链路挂上新文件与新 child，
  `REQUIRED_ABSENT` 断言检查符号零残留
- [x] 注入方式：`set:...ABK_5.15_backport.git#stable_display_fix;after_patch`
  可单独注入；README/module.conf 版本与描述同步

<a id="batch-6.1"></a>

## Batch 6.1(v0.7.1)

CI run 33582771814 在「编译内核」步骤挂在 `mm/khugepaged.c` 4 个错误上
（`use of undeclared identifier 'res'`、`too many arguments to function call,
expected 4, have 5`）。组状态是 `applied`、10 步里 9 applied + 1
already_present，所以三档 step_audit / smoke 全绿也没拦住。

- [x] 根因：`_MC_FILE_STUB_NEW` 由 `_MC_FILE_SIG_NEW` 字符串拼出，桩函数先写
  之后文件里已字面包含下一步的替换文本，`replace_once` 的幂等前置检查
  （`abk_common.py:80-82`）直接返回 `already_present` → `CONFIG_SHMEM=y` 下真正
  生效的 `khugepaged_scan_file()` 定义留在 4 参数，函数体的 `*res = result`
  与两个调用点却已按 5 参数落地。**调换步序无效**（`replace_once` 无论如何都
  先看替换文本）；改成两种不同折行的同一 C 签名，文本不再可能撞车
- [x] 顺带修一个能编译但逻辑错的移植：5.15 的 `hugepage_vma_revalidate()`
  成功返回 0，6.1 返回 `SCAN_SUCCEED`（本枚举 = 1）。移植进来的
  `if (result != SCAN_SUCCEED)` 让每次释放 `mmap_lock` 后的重校验即使成功也
  退出 → 跨 PMD 区间的 `MADV_COLLAPSE` 几乎必然返回 `-EINVAL`。改为与同文件
  其它调用者一致的 `if (result)`；隔离编译 A/B 实测：旧式 3-PMD 返回 -22，
  新式返回 0
- [x] CI 拦截能力补齐（这次是编译当第一道真检查，不能再有第二次）：
  - `step_audit.py` 新增 trap-1b：消费 `apply_steps` 的逐步返回值，必须真正
    应用的组里任何一步报 `already_present` 直接失败（trap-1 只看原始文件，
    看不见同组前一步现场造出来的冲突）；`record_steps()` 同步支持
  - `stable_5_15_test.py` +11 项：`_MC_*_NEW` 两两不得互相包含、双定义夹具
    端到端两步都必须 `applied`、revalidate 约定断言
  - `implementation_audit.py` 的 `REQUIRED_CONTENT` 增加两个 scan_file 签名与
    revalidate 的 5.15 约定串（唯一能抓「编译过但按源内核语义跑」的机制）
  - `smoke.sh` 断言 4 参数定义零残留、`khugepaged_scan_file` 定义恰好 2 处
- [x] `.211` 矩阵刷新：lts 是滚动分支，已自带 5.15.202 的三个 RT hunk 与
  5.15.212 的 dst-group 统计修正，`sched_rt_optimizations` /
  `sched_dst_group_allowed_stats` 从「漂移债务」改记为 `PRE_APPLIED`
- [x] 验证：四档 step_audit 全绿（core 108/109/100/100，perf 81/81/80/80）、
  四档 implementation_audit OK、167/.178/.194 三档 smoke 双跑幂等 + 回滚、
  单测全绿；三处回归注入实测能被拦下

<a id="batch-6"></a>

## Batch 6(v0.7.0)

先把审查发现的三处"承诺没兑现"收口，再落三个新组；core 从 11 组到 14 组。
逐步审计步数：core 108/109/100/100（167/.178/.194/.211），perf 81/81/80/80；
四档 step_audit 全绿，167/.178/.194 三档 smoke 双跑幂等 + defconfig 回滚通过。

审查收口：

- [x] `--defconfig` 真正启用：`enable_configs()` 支持三种形态（已是目标值 /
  `# CONFIG_x is not set` 或异值改写 / 缺失追加），只写 `KERNEL_ROOT` 内的
  defconfig，越界 `report_only`，`.abk-orig` 快照可回滚
- [x] family 真门控：非 android13-5.15 时全部 `report_only` 且零读零写；
  `ABK_515_ALLOW_UNSUPPORTED=1` / `--allow-unsupported` 显式放行
- [x] 静默 no-op 双方向堵塞：`apply_steps()` 空 steps/全未命中返回
  `blocked_by_missing_anchor`；`run_child()` 同时拒绝"降级却写盘"与
  "报 applied 却没改任何文件"
- [x] 死代码/状态词收口：删 `count_needles` / `snapshot_original`，
  `skip_f2fs_rolled_back` 从状态词表移除，`block_rolled_back` 标注 informational，
  `report_only` 有了真实生产者

新组：

- [x] `config_enablement`（core）— 默认开 `ZRAM_TRACK_ENTRY_ACTIME=y` +
  `ZRAM_MULTI_COMP=y`（Batch 4 终于不是"代码在、开关没有"）；对齐档
  `ABK_515_DEFCONFIG_ALIGN=1` 追加 6.6 GKI 的 6 项（LRU_GEN_ENABLED / BBR /
  BLK_WBT / BLK_DEV_THROTTLING / TASK_DELAY_ACCT）
- [x] `zsmalloc_chain_size`（core，android15-6.6 来源）— 6.2 的 zspage chain
  定界重做：`CONFIG_ZSMALLOC_CHAIN_SIZE`（default 8 / range 4 16）+ 最小绝对
  浪费的 `calculate_zspage_chain_size()`；6.1.176 实测没有，5.15 四档基线
  `ZS_MAX_PAGES_PER_ZSPAGE`/`get_pages_per_zspage` 同形，单锚点集全兼容
- [x] `madvise_collapse`（core，android14-6.1 来源）— UAPI `MADV_COLLAPSE 25` +
  `madvise_behavior_valid()`/`madvise_need_mmap_write()`/`madvise_vma_behavior()`
  三处接线 + 5.15 形状的 `madvise_collapse()`/`madvise_collapse_errno()`
  （`khugepaged_scan_pmd/scan_file` 增加可选 `res` 出参，kthread 传 NULL，
  行为逐字节不变）；不引入 folio_walk，复用 5.15 既有 helper
  。声明点用上游同一位置 `include/linux/huge_mm.h`（`mm/madvise.c` 经
  `linux/mm.h` 已可见该头，无需再 graft include；这也是本轮审查补上的
  P0 —— 原先声明放在 `include/linux/khugepaged.h`，而 5.15 的 madvise.c
  并不 include 它，会撞 implicit-function-declaration）

多版本兼容底座（本轮实测）：

- `mm/zsmalloc.c` 167/178/194/211 只差 11–15 行、`ZS_MAX_ZSPAGE_ORDER` 每档
  3 命中；`mm/khugepaged.c` 178↔194 差 17 行、collapse helper 每档 6 命中
- 8 个 defconfig 符号四档全缺 → 追加分支三档一致；`TRANSPARENT_HUGEPAGE=y`
  四档都有，MADV_COLLAPSE 不会空转
- `.211` 成为第四夹具：matrix 记录两个已知债务（`randomize_kstack_pertask` /
  `blk_mq_suspend_wakeup_abort` = blocked_by_shape）与
  `sched_rt_optimizations` 的部分预置漂移，step_audit 可跑可预期

本轮实测排除（写进两份 survey，不再重议）：

- [x] `RT_SOFTIRQ_AWARE_SCHED`：基线已有，仅改名成
  `CONFIG_RT_SOFTINT_OPTIMIZATION` / `task_may_not_preempt()`
- [x] MGLRU 6.1 代际改进：167 与 6.1.176 的 `mm/vmscan.c` 同代
- [x] ACK 厂商特性 warp / cpu.exstat / taskhint / memory.async_fork /
  cpu.identity / id_boost / dl_server：6.1 与 6.6 两线都不存在
- [x] DAMON SYSFS/LRU_SORT：需要 6.1 core 长大（`core.c` 27→46KB，sysfs 系列
  约 10 万字节），维持延后

<a id="batch-5"></a>

## Batch 5(v0.6.0)

目标：一条注入串同时覆盖 CI `build.yml` 里 android13-5.15 的三个合法组合
（167/2024-11、178/2025-03、194/2025-12）。结论是**不需要 sublevel 门控**：
引擎的判定全在文本锚点，`ctx.sub_level` 只进报告；22 组里 21 组开箱即兼容。
真实 AOSP 树（三个分支各 40 个文件）实测缺口只有四个：

- [x] `pagealloc_cpuset_bailout` 的 `static_branch_enable` 改为上游一致的
  `static_branch_enable_cpuslocked`。194/.211 基线已带 .191 的 cpuset 改造，
  仅这一个 token 导致第 5 步 `missing_anchor` → 整组 `blocked_by_shape`；
  另外 `cpuset_write_resmask()` 路径已持 `cpu_hotplug_lock`，`_cpuslocked`
  才是正确变体
- [x] 拆出 `fdtable_replace_fd_errno`（`ff8ec0dbe0150`, 5.15.195）独立成组。
  原先是 fdtable 组的 optional 第 9 步，而该组在
  `fdtable_upstream_shape()` 为真时（.191 起）立即 `already_present` 返回，
  这个 .195 才有的 hunk 在 .191–.194 目标上永远落不下去
- [x] `memcg_memory_reclaim` 补 3 个调用点：`mem_cgroup_force_empty()` /
  `memory_high_write()` / `memory_max_write()` 仍传 `true`（=1），而
  `MEMCG_RECLAIM_MAY_SWAP` 是 `(1 << 1)`，`vmscan` 里
  `!!(reclaim_options & MEMCG_RECLAIM_MAY_SWAP)` 得 0 → **这三条回收路径
  静默丢掉换页**。与 sublevel 无关，167 生产基线同样中招
- [x] 测试设施参数化：新增 `tests/sublevel_matrix.py`（期望矩阵）与
  `tests/fetch_sublevel_tree.sh`（gitiles 只拉 40 个目标文件）；
  `smoke.sh` / `step_audit.py` 按被测树 Makefile 的 `SUBLEVEL` 取期望
  （`ABK_TEST_SUB_LEVEL` 可覆盖）。`step_audit.py` 的 trap-1 断言改为
  跳过"基线已自带"的组，并新增大括号与 `#if/#endif` 配平检查
- [x] 验证：三棵树 step_audit 全绿（core 94/95/86 步，perf 81/81/80 步）、
  smoke 双跑幂等 + 回滚、单测 +12 项新检查、结构配平（注释/括号/ifdef）
  在三棵树上均保持；CI 三次编译待跑

顺带修正文档中的一处误判：AOSP android13-5.15 线**从未收上游 .171 的 Gorman
ALLOC_HARDER→ALLOC_MIN_RESERVE 改造**（167/.178/.194/.211 四棵树
`mm/internal.h` 都还是 `ALLOC_HARDER 0x10`、`gfp_to_alloc_flags` 单参数），
所以两个 page_alloc 组在本基线族全线 `applied`，不随 sublevel 漂移。

### .211（android13-5.15-lts）遗留阻塞（后续批次）

- [ ] `randomize_kstack_pertask` — .211 已占用 `ANDROID_KABI_RESERVE(1)`
  （`user_dumpable` 位域），8 连 RESERVE 锚点失配，需补该形态的槽位分支
- [ ] `blk_mq_suspend_wakeup_abort` — .211 已自带
  `#ifndef __GENKSYMS__ #include <linux/suspend.h> #endif` 与
  `pm_wakeup_pending()` 逻辑，需补 `already_present` 探针

<a id="batch-4"></a>

## Batch 4(v0.5.0)

来源：android15-6.6 ACK 分支（survey 见 `docs/survey_6_6_ack.md`）。
ABK_ABI_PATCH_SUITE 覆盖对照：其余候选（EEVDF / io_uring / slab / hugepage / fdtable /
pid / zram-writeback）均属套件领地，排除；本轮仅落地 zram 重组（套件只覆盖 writeback）。

- [x] `zram_recompression`（core）— android15-6.6 / 6.2 系列：
  `ZRAM_MULTI_COMP` + `ZRAM_TRACK_ENTRY_ACTIME`，`comps[]`/`comp_algs[]`/
  `num_active_comps`（保留 `ZRAM_FLAG_SHIFT=24`），`zram_read_from_zspool`、
  `zram_recompress`、`recompress_store` + sysfs、`mark_idle` 龄期标记、
  comp_algorithm/recomp_algorithm 多 comp 机制、多 comp 初始化；zsmalloc 新增
  `zs_lookup_class_index()`
- [x] 验证：step_audit 通过（91 步 core，幂等）、smoke 计数更新（core 9→10）、
  py_compile + 单测全绿；CI 编译验证随 run 33309011902（后随 CI 结果更新）

<a id="batch-3"></a>

## Batch 3(v0.4.0)

来源：android14-6.1 ACK 分支（6.1 唯一 ACK 线），survey 见 `docs/survey_6_1_ack.md`。
ABK_ABI_PATCH_SUITE 覆盖对照：五组均未被 suite 覆盖（suite 特性来源为 7.0.12），
suite 已覆盖的热点路径（fdtable/close_range/pid/slab/hugepage/io_uring/zram-wb/EEVDF）列入排除清单、构建时注入 suite。

- [x] `memcg_memory_reclaim`（core）— 6.1 `memory.reclaim` 主动回收 + `MEMCG_RECLAIM_*` 选项替换 may_swap
- [x] `psi_irq_tracking`（perf）— 6.1 PSI_IRQ 中断压力（52b1364 形态适配 iterate_groups 步行）
- [x] `psi_trigger_kernfs_polling`（perf）— ACK 6.1 kernfs 轮询重构 backport（psi_trigger_ext/pending_event/1us 窗口；psi_group 布局不动）
- [x] `sched_lazy_preemption_hooks`（perf）— ACK 6.1 lazy preemption 厂商钩子族（含基线缺的 set_tsk_need_resched_lazy + resched_curr 门）
- [x] `locking_wakeup_patch_hooks`（perf）— ACK 6.1 mutex/rwsem 唤醒后 fixup 钩子
- [x] 验证：step_audit 146 步、smoke 双跑幂等 + 回滚、dry-run 全绿、WSL repo manifest 同步后本地 GKI 编译

<a id="batch-1"></a>

## Batch 1(v0.1.0)

- [x] `fdtable_alloc_conventions`（core）— 5.15.191 调用约定 + INT_MAX 防护；与 ABI 套件探测器握手
- [x] `pagealloc_min_reserve_semantics`（core）— 5.15.171 ALLOC_HIGH→ALLOC_MIN_RESERVE + RT 任务语义
- [x] `pagealloc_thisnode_thp_noreclaim`（core）— 5.15.202 THP __GFP_THISNODE 只压缩不回收
- [x] `pagealloc_cpuset_bailout`（core）— 5.15.191 cpuset 禁区早退
- [x] `pagealloc_high_fraction_lockfree`（core）— 5.15.200 sysctl 读路径去锁
- [x] `cgroup_root_list_rcu`（core）— 5.15.168 root_list RCU 化
- [x] `cgroup_destroy_wq_split`（core）— 5.15.194 销毁 wq 三分
- [x] `sched_nohz_idle_balance_series`（perf）— 5.15.174 四连
- [x] `sched_psi_flags_migration`（perf）— 5.15.179 psi_flags 差量
- [x] `sched_rt_optimizations`（perf）— 5.15.202/.202 RT 扫描自跳 + RT_PUSH_IPI 默认关
- [x] `randomize_kstack_pertask`（perf）— 5.15.210 每任务偏移（KABI 槽 8；CI 修正：ABK 的 Kernel 特定补丁会把槽 6/7/8 改造成 SysVIPC 形态，该形态自动改用仍空闲的槽 5，并带 task_struct 范围硬校验）
- [x] `release_sock_cond_resched`（perf）— 5.15.197 __release_sock 每 16 包让出
- [x] `semaphore_wake_q`（perf）— 5.15.180 唤醒移出临界区
- [x] `blk_mq_suspend_wakeup_abort`（perf）— 5.15.198 挂起遇 wakeup 中止

---

<a id="appendix-plan"></a>

## 附录：批次索引、候选、排除记录与禁区清单（原 `plan.md`）

- [x] Batch 85：仅将现有 XR 构建档改为默认开启，见 [Batch 85](#batch-85)。
- [~] Batch 84：HyperOS 系统 ABI、mctrl 扩展、move_charge 重归属与 SmartCache 兼容层；主机审计、参考树审计、本地编译和 CNB 完整构建通过，真机验收待完成，见 [Batch 84](#batch-84)。
- [x] Batch 83：原厂三项移植的默认配置，见 [Batch 83](#batch-83)。
- [~] XR Batch 83：XR 分组换页与安全 backing，静态门禁、独立 zram 真机 I/O 和普通/XR A/B 已通过，原厂自动接入与整机性能待验证，见 [XR Batch 83](#batch-83-xr)。
- [x] Batch 82：兼容原厂 `iorapd` 的旧式预读布局，保留 V3，见 [Batch 82](#batch-82)。
- [x] XR Batch 82：原厂 zram 诊断、伴侣 ExtM 持久属性和 XR 所有权保护，见 [XR Batch 82](#batch-82-xr)。
- [x] Batch 81：原厂 `dynamic_readahead` 双产物与 ROM ABI，替换 Batch 9-1/74，见 [Batch 81](#batch-81)。

> 2026-10-22 并入本文件；原 `plan.md` 已清空停用，此后只维护本节。

状态词：`[ ]` 候选 / `[~]` 延后（需更大 rebase）/ `[x]` 已落地 / `[-]` 无收获或按政策排除。
每批次落地后在 `module.conf` 递增 `ABK_MODULE_VERSION`。**只有 companion 的批次例外**：只 bump
`ksu/*/module.prop`（先例 `a50df6e`，Batch 25 同），否则单测里钉的内核版本对不上号。
已落地批次的完整原文（政策变更说明、落地明细表、调试/试错记录、验证结果、审计基线）在本文件正文按 Batch 倒序排列；本附录里每个已落地批次只保留一行索引。

### Batch 80（v0.82.0，原厂 UnfairMemory，core 77 → 78）→ [CHANGELOG.md](#batch-80) — 复用原厂用户态和 5.15 vendor hooks。

- [x] `mi_unfairmem`（core）— 现有厂商 proc ABI、线程名单、水位与 slab hook。

### Batch 79（v0.81.0，原厂 iorap2 V3，core 79 → 77）→ [CHANGELOG.md](#batch-79) — 替换独立预取，保留原装启动链。

### Batch 78（v0.80.0，5.15.226 参考树重证，无新增组）→ [CHANGELOG.md](#batch-78) — 固定 .226 参考提交，识别原生 cpuset 检查和网络 backlog 让步形状。

### Batch 77(v0.79.0:EEVDF 选择结果非空兜底;无新增组;已落地,单测 1748 项与 step_audit/implementation_audit/smoke 全绿;真机与全量编译未验证) → 详见 [CHANGELOG.md](#batch-77) — 主题「选择器返回 NULL 时不再把空指针交给 `group_cfs_rq()`」。`pick_next_entity()` 的 EEVDF 分支先取结果,为空回落仍在 rq 的 `curr`,再退 `__pick_first_entity()`;旧版 Batch 28 已应用的树只重写分支,干净树整块替换,第二遍幂等。这是 5.15 调用点契约修复,不证明选择器账目失衡的根因已找到。

### Batch 76(v0.78.0:zram 交换区容量由内核固定为物理内存的 1:1;core 78 → 79 组;已落地,单测 1742 项与 step_audit/implementation_audit/smoke 全绿;真机与全量编译未验证) → 详见 [CHANGELOG.md](#batch-76) — 主题「zram 大小不再由用户态决定」。`disksize_store()` 在解析请求值后、`init_lock` 前用 `totalram_pages() << PAGE_SHIFT` 覆盖,ROM bring-up、伴生 takeover 与 root 手写走同一路径;新增只读 `zram.abk_disksize_1to1`(默认开,`0444`,仅 cmdline 可关),`module_param_named()` 双名形态按 trap 6 处理。只改交换区容量,伴生 `mem_limit`(25% RAM)不动。同批把 `android13-5.15-lts` 矩阵行从 220 重键到 225,原 PRE_APPLIED 集合在 225 树上复核无新增吸收。

### Sailboat 进程命名(v0.76.0 / companion v0.24.0 / 附加模块（二）v0.2.0,无新增组:用户态 supervisor 用 <长名> -> /system/bin/sh 软链拿到 ps 长名、comm 写 15 字节短名,内核线程 kcompressd%d / zram_recompd 改短名 Sail_kcompd%d / Sail_recompd;已落地,单测 1742 项与 step_audit/implementation_audit/smoke 三道树级审计全绿,真机 /data/local/tmp 机制实测通过、完整重启链路未验证) → 详见 [CHANGELOG.md](#sailboat-process-naming) — 主题「让本模块的常驻进程有可读名字」。ps 的 NAME 取 argv[0] 的 basename ⇒ abk_spawn 在 run/ 幂等建 <长名> -> /system/bin/sh 软链再 exec service.sh <arg>,ps -o NAME 读到 Sailboat_{zram,cfr,psi,lrugen,iorap}_supervisor;comm 只有 15 字节(TASK_COMM_LEN-1),--supervise-* 分发处先 echo -n 写 /proc/$$/comm 为 Sail_{zram,cfr,psi,lrugen,iorap}。行为零变化:$0/$@、pid 文件、pkill -9 -f "service.sh <arg>" 全部照旧,软链建不出来回退 setsid sh 并记 WARN。内核线程只换短名(Sail_kcompd%d 最长 13 字节 / Sail_recompd 12 字节),/proc/sys/vm/kcompressd* 标识符、dmesg 前缀、组名、hook 名与 GROUP_COUNTS(78/24/1) 一律不动。附加模块（二）的 governor supervisor 同批取名 Sailboat_gov_supervisor / Sail_gov(module.prop v0.1.0 → v0.2.0)。长名与短名在同一张映射表里(一个 supervisor 一条 case 臂),回退 WARN 只在「查到长名但建链失败」时记。真机实测 ps -A -o PID,NAME,ARGS 与 /proc/<pid>/comm 与 pkill -f 三项均符合预期。

### Batch 72-74(v0.75.0:swap 缓存积压收敛 + 换入预读窗口 + fault-around uid 策略;core 75 → 78 组;已落地,六门禁全绿,本地构建 REBUILD_EXIT=0,真机 1h soak 峰值 60 MB、655,360 页 verify_swap 0 corrupt) → 详见 [CHANGELOG.md](#batch-72-74) — 主题「把延迟换出造成的 swap cache 积压收敛到 MB 级,并把换入预读与 fault-around 的策略面补成可调」。三组各自独立注册:① `kcompressd_swapcache_drop`(core)在 `PAGE_SUCCESS` 把仍 writeback 的同步换出页挂起,循环后在 drain 上下文之外 `wait_on_page_writeback()` 并 `goto retry` 摘除,drain 自身回收退回旧 prefilter 以免自等待;② `swapin_readahead_window`(core)给窗口加boost/shrink 两侧 clamp 与 `vma_ra` 第二句柄,boost 是地板(默认 8)、shrink 只作用于后台;③ `fault_around_app_policy`(core)在 vendor hook 之后按 uid 收紧 fault-around(90k 位图,默认只关系统 uid)。伴生模块 v0.23.0 增加 kcompressd 三计数/深度观测与两条不变量告警,并接管 `fault_around.*`/`swapin.*` 共 12 个键(周期重断言,Y/N 归一)。真机:8 GB fill 峰值3.0-3.3 GB → 7 MB、1h soak 60 MB、16/24 GB 压力存活、32 GB 超容量重启与 offload 开关无关(无 kernel panic)、verify_swap 655,360 页 0 corrupt;设计/参数/复现见 [docs/swap_cache_backlog.md](docs/swap_cache_backlog.md)。

### 交付总览（九项优化，按功能清单顺序）→ 详见 CHANGELOG.md#overview-nine — 把九项功能重排成一份交付日志并往下续写第 10 项（`8a73e95` → HEAD 的四个提交）：逐项给出批次、组名与到手证据，不新增任何批次

### companion v0.22.1（开机接管撞 ROM 自身的 zram bring-up：交换区缺失改为原地 mkswap+swapon，不再 reset；已落地，单测 1555 项全绿，真机未刷入验证、设备侧 mksh `sh -n` 未验）→ 详见 [CHANGELOG.md](#companion-v0-22-1) — 症状：12 GB vermeer 每次开机 service 阶段 `policy not in force (initstate=1) swap=off` → `rewrite:` → `swapon failed` → retry 重写 disksize 被内核 `-EBUSY` → `RECOVERY FAILED`，2~3 秒后 supervisor 的完整 takeover 才成功；16 GB 同内核机 2/2 次开机无接管 ⇒ 竞态而非确定性。根因：`wait_ready` 把 ROM bring-up 的中间态（AOSP fs_mgr `swapon_all` 只写完 disksize）当完成态，`need_rewrite` 又把 swap off 当重写理由 ⇒ 破坏性 reset 与 ROM 的 `mkswap`/`swapon` 撞车（内核 `reset_store`/`swapon` 的 `FMODE_EXCL` 契约可让两个写者双双失败）。修复：新增 `abk_zram_need_swap_area()` + `abk_zram_mount_swap_area()`（只 mkswap+swapon，3 次重试，ROM 抢先挂上也接受），`ensure` 走原地修复；takeover retry 按 `initstate` 分支，不再重写 disksize，重试成功不再误报失败。内核 graft 未动，`module.conf` 不动（companion-only 惯例）。

### companion v0.22.0（mem_limit 的假 WARN 与每 tick 一条的常驻 INFO；已落地，单测 1541 项全绿，真机重启复验通过：574 条 WARN → 0、常驻 INFO 只剩开机 1 条）→ 详见 [CHANGELOG.md](#companion-v0-22-0) — 同批还修了 `iorap-watch supervisor did not start`（整段 `abk_pid_write` 缺失 → spawn 轮询 pid 文件十秒落空，watcher 实际在跑；修复本体随 PR #41 已在 main，本条补的是它暴露的测试漏洞：旧断言只检查已存在调用的参数格式，实测删掉整行仍全绿，已改为按 `abk_spawn --supervise-X <name>` ↔ `abk_pid_write <name>` 集合配对，并补 `action.sh status` 缺失的 `lru_gen`/`iorap-watch` 两条报告，均做反向验证）。主题「读回失配是内核正常的页取整，不是故障」。`mem_limit` 是 `DEVICE_ATTR_WO`（无读节点），`mem_limit_store()` 存 `PAGE_ALIGN(limit)`、`mm_stat` f4 是唯一回读途径 ⇒ 目标只要不是页的整数倍，读回必然高一个页；模块却拿未对齐原值与读回逐字节比对，再叠加「reassert 每 tick 无条件重设并记一行」，同一份日志因此分成两段噪声：目标恰好对齐时每 tick 一条假 INFO（367 条，值一字未变），未对齐时每 tick 一条假 WARN（实测 574 条/次开机）。修复：写入前把 25% 目标向下取整到 `ABK_ZRAM_MEM_LIMIT_ALIGN=65536`（4K/16K/64K 三种构建的公共倍数，使内核自己的 `PAGE_ALIGN()` 成为恒等），取整为 0（内核语义 = 取消上限）时直接不写；节点已等于目标则不写不记 ⇒ 稳态 tick 静默，读回 WARN 只对应真实写入失败。`module.conf` 保持不动（companion-only 惯例），companion v0.21.0 → **v0.22.0**。

### companion v0.21.0（zram writeback 后备文件不再默认落在 /data/per_boot：默认关 + boot_completed 闸门 + 释放路径 + 清掉遗留后备文件；已落地，单测 1521 项全绿）→ 详见 [CHANGELOG.md](#companion-v0-21-0) — 起因：AOSP init.rc 每次 sys.boot_completed 会 rm -rf /data/per_boot 并用 per-boot key 重建，而模块在 service.sh 里往 /data/per_boot/zram/zram_swap 建稀疏 1 GiB 文件，抢在 wipe 之前就会被 unlink、loop 留在孤立 inode（仓库真机记录里 loop49 后备文件名为空即此形状，Batch 18 §10 的「mmd 从未完成」由此更正）；同批确认该路径利用率为 0（bd_stat [1 0 1]、trigger 出厂 off、模块从不写 writeback 节点），故默认 zram.writeback=off、auto 改 opt-in 且只在 boot_completed 之后 attach，off 下释放本模块自己的后备文件（外来设备永不释放）；内核 graft 与 CONFIG_ZRAM_WRITEBACK 档未动

### companion v0.17.0（二压 mark 时钟单位错 30 倍：二压其实一次都没跑过；已落地，真机复勘+过 mksh）→ 详见 [CHANGELOG.md](#companion-v0170mark-时钟的单位错-30-倍二压其实一次都没跑过)

### companion v0.16.0 + sailboat 附加模块（二）(已落地；单测全绿；**设备未刷入验证**)→ 详见 [CHANGELOG.md](#companion-v0160--sailboat-附加模块二调度侧拆成独立模块) — 主题「把调度相关的(abk_sc_*/abk_sf_*)从主模块完全分离,独立成另一个模块」。**拆的是 companion(用户态)这一侧**,内核 graft 一行未动:KernelSU 模块是用户态、无法携带编译后的内核代码(A/B 两案比较后取「搬迁原模块 1 的东西」)。搬迁是**字节级 move**:`common.sh` 里 449 行 / 10 个函数用 `sed -n '482,930p'` 从 addon 1 逐字节切出,`tunables.conf` 的 sched 块 94 行整段搬走;shared helper(`abk_cfg`/`abk_clamp_uint`/`abk_mul_div`/`abk_pid_*`)是**有意复制**——模块单独刷入,不能读另一个模块的文件。新模块 `ksu/abk_sched_tunables`,id=`abk_sched_tunables`、显示名「sailboat 附加模块（二）」、v0.1.0;addon 1 只改 `name=` 为「sailboat 附加模块（一）」、**id 保持 `abk_runtime_tunables`**(改 id 会让已安装的那份残留成独立模块),版本 v0.15.0 → **v0.16.0**。addon 1 侧删到干净并逐项验证:`common.sh` 1142 → 667 行,`abk_gov_*`/`abk_apply_sched_knobs`/`abk_report_dvfs_state`/`ABK_FAS_NODE`/十个 `sched.abk_*` 键全不在;`service.sh` 去掉 `--supervise-gov`;`action.sh` 去掉 governor 子命令与全部 abk_sf_/abk_sc_/dvfs/fas 行,改为一行指向 addon 2;`embed.conf` 摘掉 fas 工具;README 删段换指针。**打包链路不用改**:`ak3_bundle_ksu_module.py` 的安装循环本就是 `for ... in "$ABK_TU_SRC"/*.zip`,按 glob 装每一个 zip,两个模块一起进同一个 AnyKernel3 zip——这条被新单测钉住,防止将来收窄成单个 id 时 addon 2 静默不再随包下发。**期间自己制造并修掉两个缺陷**:① 在 `ABK_MODULE_SET_ITEMS` 单引号串里写了 `Batch 10-2's` 撇号,提前终止 shell 串(仓库此前特意全去掉过),表现为 12 字段形状断言失败,已去并 `source module.conf` 实测;② heredoc 里 `"\n"` 过度转义在测试文件里留下断串,`py_compile` 抓住。**测试**:新增 `test_sched_tunables_module()` 接管 34 条随搬迁移动的断言,并新增「拆分本身」的断言(addon 1 七个符号必须不在、11 个键两边必须不相交、addon 1 的 action.sh 必须指向这里、AK3 循环必须仍是 glob、显示名与 id 必须分开、cap_pct=90 的实测理由必须同时写在 README 与 tunables),CRLF 断言从硬编码清单升级为扫整个目录;全套 **1329 项全绿**。**设备未刷入验证**:刷入后 addon 2 会与仍在校内的 addon 1 v0.15.0 并存,需一次重启才能完成 v0.16.0(不再写这些节点)与 addon 2 的交接。

### companion v0.15.0(已落地；真机功能已验证；重启后未验)→ 详见 [CHANGELOG.md#companion-v0-15-0](#companion-v0-15-0) — 主题「把 cpufreq governor 全局钉在 schedutil」。**为什么只能在 companion 侧**：真机 `/proc/kallsyms` 的 `__ksymtab_cpufreq_*` 导出表里有 `cpufreq_register_governor`/`unregister_governor`/`get_policy`/`update_policy`/`register_notifier`,**没有任何切换 governor 的入口**(`cpufreq_set_policy` 未导出),而 `drivers/cpufreq/cpufreq.c` 属内建 vmlinux、外部模块塞不进去 ⇒ 唯一通道是 `scaling_governor` 节点。**机制全实测**:该节点出厂 0444 root:root,root 直接写 EACCES;同一 root `chmod 0644` 成功,随后写成功;属主不变故未给非 root 放权,也正是 ROM 自己游戏内切 schedutil 用的同一权限;**全程无 `allow`/`setenforce`/`permissive`**。**关键约束**:chmod 买到的是写权不是持久性 —— vendor 会把 `walt` 写回来(实测一次,约 15 分钟内,且权限位仍停在 0644,即只重写值不重新锁权限;60 秒监听内不回退)⇒ 事件驱动而非持续对抗,写入者未确认(最大嫌疑 `scene-daemon`,它对每 policy 的 `scaling_max_freq` 持 fd 且自行重启),故 `interval=30` 按「一分钟内追上一次变化」定。**耦合**:`abk_apply_early_knobs()` 里 governor 先于 band 生效 —— band 与 `abk_sf_owns()`/`abk_sc_owns()` 都只在 schedutil 下动作,顺序反了就有「band 已武装而 governor 不理它」的窗口;全局 schedutil 同时让 Batch 10-5/42 从「退让」变为「可能接管」(`_rs_foreign` 不再置位),这是预期耦合但未单独测。**交付**:`common.sh` 七个函数(含「先查 `scaling_available_governors` 防拼错旋钮后每轮空写」「写失败才 chmod」「写完回读」「supervisor 连续三轮全拒即自停」「只在行变化时打日志」)/ `tunables.conf` 两个新键(空 = 完全不碰)/ `service.sh` 的 `--supervise-gov`(空键连进程都不起)/ `action.sh governor` 命令 + status 三行。`module.conf` 保持 0.47.0 不动(companion-only 惯例),companion v0.14.0 → **v0.15.0**。**验证**:`stable_5_15_test.py` 新增 22 条断言,顺带把 CRLF 断言从硬编码清单升级为**扫整个目录**(清单外新文件原先可带 CRLF 静默上线),全套 **1292 项全绿**;`bash -n` 四文件过;真机 mksh 实跑四个状态分支 + supervisor 5 轮只留 3 行日志。**未验证**:重启后是否仍成立、写入方身份、性能 A/B(不主张任何数字)。


### Batch 38(v0.43.0,已落地)→ 详见 CHANGELOG.md#batch-38 — 主题「Linux 7.2 MM/Reclaim 筛选后首批落地」，来源 `docs/survey_7_2_mm_reclaim.md`（v7.2 触及 `mm/` 的 commit 共 366 条，用 tag 可达性而非 committer-date 窗口统计）。落地 **6 组**（全 core，core 57 → 63 组）：① `huge_memory_imap_split_uaf`（`e923bd21058e`/5.15.y `f87c08060818`）：`__split_huge_page()` 在释放 after-split 子页**之前**先解 `i_mmap_lock`，堵住并发 `evict()`/`iput()` 把 inode 释放掉之后的 use-after-free；三条 required 步骤，anon 路径 `mapping==NULL` 天然跳过，file 路径调用点随即 `mapping = NULL` 防 `out_unlock` 二次解锁；**lts(216) 已含此补丁 ⇒ PRE_APPLIED**。② `swap_readahead_lru_add_drain`（`a4519e5b648a`）：删掉 swap-in readahead 尾部多余的 `lru_add_drain()`（lru-drain 系列五条里唯一有 5.15 载体的），页面经调用方 per-CPU pagevec 自然入 LRU，省掉每次 swap-in 缺页一次 `lruvec_lock`。③ `vmscan_tasks_rcu_qs`（`25f52e812168`/5.15.y `4cdc1bdf4094`）：`shrink_lruvec()` 扫描循环改报 Tasks-RCU 静止状态；真机核查（vermeer，`5.15.216-...-pr22-4152336`）后**更正**：`/proc/config.gz` 给出 `CONFIG_TASKS_RCU=y` + `CONFIG_TASKS_TRACE_RCU=y`，`call_rcu_tasks`/`synchronize_rcu_tasks` 是真实全局符号，所以 classic holdout 清除确实编进去了——**本组在这台设备上有真实作用**，初版「编译后等价、不主张收益」的说法是错的（方向是少报而非多报）；仍未测速，不主张具体数字。④ `filemap_mmap_miss_tried`（`9b0fcac3cfe7`）：`filemap_map_pages()` 不再把 `FAULT_FLAG_TRIED` 重试计成 mmap hit，修掉 `mmap_miss` 长期低于递增侧导致随机 mmap 预读关不掉的病征（上游随机访问预读 I/O 降约 21×，x86 服务器数据）；与 Batch 30 的 `readahead_mmap_miss_race` 同一条记账线的延续。⑤ `memcg_dying_bailout`（`0beeaf14e7b9`/`e13f634f50d5`/`757dd8193f6c`/`10228e0a5123`）：`memory.high`/`memory.max`/`memory.reclaim`/memcg-v1 四个同步回收写入口在 memcg 已 dying 时提前退出，堵住 `cgroup_rmdir()` 持 `cgroup_mutex` 等在 `kernfs_drain()` 造成的整机卡顿（上游实测 159 s `cgdelete`、182 s 无关读者）；5.15 无 `memcg_is_dying()`，按上游位置补进 `include/linux/memcontrol.h`（CONFIG_MEMCG 块 + `#else` 存根），memcg-v1 两处按 5.15 布局重锚到 `mm/memcontrol.c`；主动回收那条**必须插在 Batch 37 `proactive_reclaim_suspend_abort` 的 `new` 块之后**，插在中间会劈坏该组的幂等探针（trap 5，`step_audit` 第二遍断言抓到）。⑥ `buddyinfo_nolock`（`aaa98b100ea8`）：读 `/proc/buddyinfo` 不再取每个 zone 的 `spin_lock_irqsave`——打印回调只读 `zone->free_area[order].nr_free`，而 lmkd/dumpsys 与厂商碎片监控恰好在分配器最热时轮询该文件；`walk_zones_in_node()` 第四参即 `nolock`，5.15 树上 `pagetypeinfo_showmixedcount()` 已有 `nolock=true` 先例，需要锁的同族回调（`pagetypeinfo_showfree_print`）保持 `false` 不动。**顺带修掉两个既有 fixture/断言缺口**：`tests/fetch_sublevel_tree.sh`+`tests/smoke.sh` 补 `drivers/of/address.c`（overlay 无条件要求该文件存在，新取的树必炸 smoke）、`tests/smoke.sh` 删掉 v0.42.0 移除 `madvise_pt_reclaim`/`madvise_batch_tlb_flush` 后残留的六条陈旧断言。**补上 `tests/implementation_audit.py` 的行为门禁**（recipe §3 要求、本批初版漏了）：六组全部进 `REQUIRED_IN_FUNCTION`，`memcg_dying_bailout` 另在 `REQUIRED_CONTENT` 钉住 `memcg_is_dying()` 的 CONFIG_MEMCG 体与 `#else` 存根；已做反向验证（把组 4 的锚点改回错误的那个 decrement，审计报 missing/forbidden 并退出 1）。**本地 code review 抓到的真问题**：survey 初版把 5.15 的 `mmap_miss` 递减站点写错了行号与函数名（`mm/filemap.c:3119-3125` 属于 `filemap_fault()`，不是 `filemap_map_pages()`），第一版 graft 因此把 guard 加到了错误的 decrement 上；已改到 `filemap_map_pages()` 的 per-PTE 递减并用 `must_not_have` 钉住。**已知局限：只跑了 194 一档**，167/178/216 未取树。**MGLRU 改为默认开启**（本条 PR 的优化全部默认开启）：`LRU_GEN_ENABLED` 从 `_ALIGN_CONFIGS` 挪进 `_MODULE_CONFIGS`，`/sys/kernel/mm/lru_gen/enabled` 开机即非零。理由不是偏好而是正确性：基线本来就 `CONFIG_LRU_GEN=y`，MGLRU 编得进去，但这个符号决定 `mm/vmscan.c` 里 `lru_gen_caps` 是 `DEFINE_STATIC_KEY_ARRAY_TRUE` 还是 `_FALSE`——不设它 MGLRU 每条分支初始为假、跑的是经典 LRU。真机实测（vermeer，本 PR 构建）`LRU_GEN=y` / `LRU_GEN_ENABLED` 未设 / `enabled=0x0000`。**后果：Batch 37 落地的 6 个 MGLRU 组（v6.14 系列）此前一直运行时空转，现在才第一次真正生效**——与 Batch 8 RCU graft 编出去是同一类失败，只是低一层 config。新增 `tests/stable_5_15_test.py::test_mglru_is_enabled_by_the_default_tier` 钉住该放置（反向验证：挪回 align 层 → 6 个检查失败），`_INTRODUCED_KCONFIG` 同步登记。**仍未落地**：v7.2 的 12 条 MGLRU 回收循环重写，所以打开后跑的是 6.1 最小实现 + v6.14 那 6 组，不是 v7.2 那版。其余 opt-in 层（BBR/BLK_WBT/BLK_DEV_THROTTLING/TASK_DELAY_ACCT、per-cgroup PSI、`abk_sf_enable`、伴生 `zram.writeback.trigger`）按用户划定范围**不动**。**未做设备 A/B，不主张提速**。落地脚本 `scripts/batch38_core_mm_safety_perf.py`。**【Batch 70/71 更正】**上面「MGLRU 改为默认开启、`LRU_GEN_ENABLED` 从 `_ALIGN_CONFIGS` 挪进 `_MODULE_CONFIGS`、开机即非零」已被推翻:真机 SM8550 vermeer 持续内存 thrash 下本模块 MGLRU 回收循环重写(Batch 37/49)不收敛(两个 kworker 卡 `lru_gen_shrink_lruvec` 占满内核态、lmkd 饿死、QCOM 看门狗复位),且 MGLRU 开启时三方大应用(bilibili)启动即 SIGSEGV;故 `LRU_GEN_ENABLED` 移回 opt-in 的 `_ALIGN_CONFIGS`、companion `lru_gen.enable=0`,默认回退厂商经典 LRU(同压力下存活),MGLRU graft 仍编译在树内、仅运行时默认关,`ABK_515_DEFCONFIG_ALIGN=1` 可开启测试;收敛修复另开 PR。**【更正】**该用例已改名 `test_mglru_is_opt_in_only`,断言反转为「不在默认层、在 align 层」
### Batch 71（v0.73.0：kcompressd 延迟换出用 `PG_writeback` 钉住 swap 槽，core 72 → 73 组；已落地，本地 `py_compile`/`bash -n`/`stable_5_15_test` 全绿；`step_audit`/`implementation_audit`/`smoke`/`config_gate_audit` 需参考树，待在取树主机或 ABK CI 复跑；与 Batch 70 共用 v0.73.0，同 Batch 10-1/10-2 之例）→ 详见 [CHANGELOG.md](#batch-71) — 主题「让 Batch 41 的延迟换出在整条 FIFO 排队期间把页保持在 `PG_writeback`，堵住换出 swap 页的数据损坏」。证据 `verify_swap` 逐页指纹真机 A/B（SM8550/5.15.220）：offload 开 10/614400 损坏、关 0/614400，向上表现为随机应用 ART SIGSEGV 与炸 data。归因：Batch 41 的 offload 分支 `unlock_page` + `return 0`，页在排队期既解锁又不带 `PG_writeback`，`try_to_free_swap()` 只在页非 writeback 时放槽，故排队期一次换入缺页即释放槽、槽被复用，kcompressd 的延迟写落进已易主的槽——静默跨页/跨文件损坏。处置：恢复异步回写契约，三处同标记 `sailboat_kcompressd_wb_pin`——入队（持锁）`set_page_writeback` 钉槽跨越排队期；drain 持锁后 `end_page_writeback` 还原成写入体期望的「持锁/非 writeback」态（写入体自管内部 set/end）；drop 路径（`!PageSwapCache` 提前返回，位于 drain 自己的 end 之前）在 `put_page` 前也 `end_page_writeback`，否则 set 过的页永卡 writeback（不可回收、带位释放触发 `bad_page()`）。保留 `lock_page` 而非改 trylock：writeback 中的页必须被 drain，页在排队期全程解锁故这把锁很短。形态：第二遍改写组（trap 5），注册在 `vm_kcompressd_swapout` 之后并在其引擎缺席时 `blocked_by_shape` 拒写；`vm_kcompressd_swapout` 补后继探针（见到 `sailboat_kcompressd_wb_pin` 即 `already_present`），否则其第二遍因 offload 分支与锁行已被改写而报 `partial`。验证：`stable_5_15_test`（全套 **1512 项**，真跑 Batch 41 → 71 两段链 × 两种引擎形态，断言入队 set 在 unlock+return 0 前、drain end 序在写入体前、drop end 在 put_page 前且序在 drain 锁前、无 trylock 残留、三处标记齐全、两组第二遍 `already_present` 且逐字节一致）；真机 `verify_swap` A/B 累计约 245 万页 0 损坏、0 tombstone、bilibili/相机正常启动。
### Batch 70（v0.73.0：smaps/pagemap 迁移项不再撞 `swapops.h:267`，core 71 → 72 组；已落地，本地七门全绿，**本地全量编译已过**；ABK CI 编译门禁与真机窗口待跑）→ 详见 [CHANGELOG.md](#batch-70) — 主题「`fs/proc/task_mmu.c` 的 smaps/pagemap 遍历器改用一个不带 `BUG_ON` 契约的 helper 解析迁移项」。证据 `MD_RST_STAT.BIN.txt:777`：`kernel BUG at include/linux/swapops.h:267`，链 `smaps_rollup -> smaps_pte_range -> smaps_pte_entry -> pfn_swap_entry_to_page`，当时 `AnrConsumer` 在读 `/proc/pid/smaps_rollup`。归因：`pfn_swap_entry_to_page()` 对迁移项带 `BUG_ON(!PageLocked(p))`，而这条遍历路只拿页表锁（`ptl`），从不持目标页的 PG_locked；PTE 快照与 `PageLocked()` 检查之间只要迁移完成一次（解锁 + `remove_migration_ptes`）或 pfn 被复用，就是一次无条件 BUG_ON。smaps 是受害者不是成因。处置：`smaps_pte_entry` 之上加文件内 static helper `abk_smaps_migration_page()`（`is_migration_entry` → `pfn_to_page(swp_offset(entry))` → `smp_rmb()`（顺序化 pfn 读先于 `PageLocked()` flags 读）→ `PageLocked()`，任一步不成立返回 NULL（`PageLocked(p)` 即 `pfn_swap_entry_to_page()` 自己 `BUG_ON` 的谓词，本组只消除 panic 并按 pfn 解析，不声称遍历器页表锁未给的页身份再验证），并把该文件**全部五处** `pfn_swap_entry_to_page()` 迁移项调用改走它：`smaps_pte_entry`（崩溃点 `:551`）、`smaps_pmd_entry`（`:586`）、`smaps_hugetlb_range`（`:734`）、`pte_to_pagemap_entry`（`:1442`）、`pagemap_pmd_range`（`:1505`，在树自己的 `VM_BUG_ON` 之下）；设备私有 / 设备独占项保留直连——它们的契约本来就不是 PageLocked。竞态语义：该条目这一轮不参与计数（smaps 三处本就在 `!page`/`IS_ERR_OR_NULL(page)` 返回，pagemap 两处本就当 `page` 可空），稳态逐字一致。为什么是 helper 而非五份内联守卫：一份语义只审一处，helper 本身兼作本组幂等探针（该文件是单写者文件，即 trap 5 的对侧条件）；`fs/proc/task_mmu.c` 随本批进 `FETCH_FILES`/`AUDIT_FILES`/`SMOKE_FILES`（此前无组碰过，本模块第一个 `fs/proc` 目标）。范围：安全类修复通常随子版本滚动到达，但这是支持树上实测到的稳定性修复，且与 Batch 35 记的同一族遍历器同处。验证：`py_compile`/`bash -n`/`stable_5_15_test`（全套 **1507 项**，计数由 runner 自己打印；新增用例覆盖 6 个锚点在 5.15.220 原文 fixture 上各命中一次、helper 自身不含 `pfn_swap_entry_to_page`、五处调用按 2+3 计数、必须直连的三处仍直连、helper 定义先于首个调用、迁移标志仍置位、调用点自带空指针容忍、不新增 `#include`/`#if`、无 WARN 族、第二遍 `already_present` 且逐字节一致、**缺标记的树被拒写且不产生第二份 helper**、未知形态与缺文件两条路径都不写盘）/`step_audit`（core 377 步）/`implementation_audit`（五处按**函数**级钉，hunk 落到邻居不能顶账）/`smoke`（两遍 73 组全 `already_present`，`fs/proc/task_mmu.c` 回滚逐字节一致）/ `config_gate_audit` 全绿；hugetlb 一处按 class B 记入 `DARK_GATES`（符号关掉时整函数随之消失、不留死代码，helper 另有三个调用点不受该门控制,第四个 `pagemap_pmd_range` 受 `CONFIG_ARCH_ENABLE_THP_MIGRATION` 控制,而 GKI 配置把它开着）。
### Stage 2b（v0.55.0：伴生模块接管启动触发，组数不变；已落地，本地门禁全绿，r3c 独立目录验证全链路通过——自动 record+kick、二次启动 kick-only 命中、后台自发进程自动捕获；LRU/512 槽内核改动随 r4 刷入后复验）→ 详见 [CHANGELOG.md](#batch-51b) — 主题「把"谁在启动瞬间写 UID"接到伴生模块」：iorap-watch.sh /proc 轮询（本 ROM 无 per-launch logcat 信号已实证）+ comm pid 差集 + UID 冷却戳文件；记录一代一记、平时只 kick 的经济学；内核记录表 96→512 槽 + LRU 逐出。
### Batch 51（v0.54.0：iorap2 采集/预取内核侧重建 Stage 2，core 72 → 73 组；已落地，本地七门全绿、r3c 已永久刷入 vermeer boot_a，采集/kick 机制链真机验证通过；at-fault 回放因 r3b 硬复位事故退到 abk_lp_fault_replay 旋钮后默认关闭，见 CHANGELOG）→ 详见 [CHANGELOG.md](#batch-51) — 主题「把 `iorap2.ko` 的 collect/compile/preread 半边在内核态重建为 `bg_launch_prefetch`，不移植 iorapd 的 `/dev/iorap` 握手协议」。写 UID 到 `abk_lp_record_uid` 开 `abk_lp_record_ms`（默认 4000）采集窗口，窗口内 `android_vh_filemap_read`（进程上下文、`d_path()` 记路径）与 `android_vh_filemap_map_pages`（调用点在 `pte_unmap_unlock()` 之后）把该 UID 触碰页记进按 `(dev, ino, mtime_sec, uid)` 键控的内联 4096 页位图——32 静态槽 ~23 KB bss、缺页路径零分配、记录零内核指针（UAF-free by construction）、mtime 变化自然失效；应用下次启动（年轻任务 `nvcsw < abk_lp_young_max`，独立旋钮避免跨 `CONFIG_CPUSETS` 门引用的 trap 7）触到已记录 inode 时经 `should_fault_around` 第二 handler 与 `filemap_read` handler 把位图区间 `page_cache_sync_readahead()` 打回页缓存（冷却 2×record_ms、单轮 `abk_lp_replay_kb`=2 MB），写 UID 到 `abk_lp_prefetch_uid` 触发 workqueue `filp_open()` 核验后按 `abk_lp_kick_kb`=16 MB 预启动预读（best-effort，SELinux 可能拒）。trap-5 纪律：纯追加于 Stage 1 载荷尾部、不改 Stage 1 文本、同钩子第二 handler。已核验三处调用点上下文（filemap_read 入口 / map_pages 在 pte_unlock 后 / do_read_fault 开头无锁）。`implementation_audit` 新增 15 条针脚。已知边界：位图每文件只覆盖前 16 MB、路径截断 160 B、pre-launch kick 受 SELinux 支配、at-fault 回放前置程度不及 iorapd 的启动前 fadvise。
### Batch 50（v0.53.0：iorap2 后台预读抑制 Stage 1，core 71 → 72 组；已落地，本地七门全绿，真机 A/B 全过：后台 IO −35%（两轮复现）、启动中性、suspend/resume ×8 零告警，r3c 连同 Batch 51 永久刷入 boot_a）→ 详见 [CHANGELOG.md](#batch-50) — 主题「把小米 launch-boost 模块 `iorap2.ko`（`mi_lb_*` 家族，driver v3.0.0，modko 反编译）六条 vendor hook 里**不依赖用户态契约的常驻半边**转写成新 C 落地」。四个 handler 挂到树里已在位的 ACK hook（`should_fault_around`/`do_async_mmap_readahead`/`ra_tuning_max_page`/`tune_mmap_readaround`）：background cpuset cgroup 内且 `nvcsw > abk_bg_ra_nvcsw_min`（默认 99，年轻任务豁免——启动突发正是预读机制该干的事）的进程被跳过 fault-around/async mmap readahead、`ondemand_readahead` 窗口上限减半、mmap read-around 收窄（start `pgoff-ra/4`、size `ra/2`、async `ra/8`），让后台任务停止驱逐前台页缓存。反编译偏移逐个对本树解析：cgroup 判定 = `task_css(cpuset)->cgroup->kn->name`（真机实证 cpuset 挂 v1 `/dev/cpuset` 且有字面 `background` 目录，cgroup v2 `apps/uid/pid` 层级无命名子组）、年龄判定 = `task->nvcsw`、上限 = `ractl->ra->ra_pages`。**有意不移植**：上游经 `/dev/iorap` ioctl 由 iorapd 喂的 per-UID 豁免表（本模块无用户态契约；真机证据链：iorapd fork 69 KB 无 perfetto、引 `/dev/iorap_dev`、设备节点缺失时静默 `exit(1)` 循环、`persist.sys.stability.PrereadEnable=false` 门控关闭）与 collect/compile/preread 半边（Stage 2 候选，需先逆向 daemon 握手协议）。双旋钮 `module_param` 同名形式落 `/sys/module/filemap/parameters/abk_bg_ra_{suppress,nvcsw_min}`（r1 易失启动实证 `core_param` 会剥掉模块前缀、把旋钮埋进 `/sys/module/kernel/parameters/`，已改）。trap-7 防线：载荷整体在 `#ifdef CONFIG_CPUSETS` 内，`implementation_audit.py` 新增 `mm/filemap.c` 的 `CONFIG_GATED_REFERENCES` 表项机械强制；trap-6：`module_param` 两处同名形式进 `REQUIRED_CONTENT`。验证：`py_compile`/`bash -n`/`stable_5_15_test`（发布版本触点同步 0.53.0）/`step_audit`（97 组、两遍幂等）/`implementation_audit`（15 条针脚全过）/`smoke`（回滚字节一致）全绿；dry-run `bg_readahead_tune: applied`；本地构建见 CHANGELOG。


### Batch 49（v0.52.0：MGLRU v7.2 回收循环重写，core 68 → 71 组；已落地，本地七门全绿、构建阶梯 R0–R3 完成、ABK CI 编译门禁已过；真机 R1–R3 窗口待跑）→ 详见 [CHANGELOG.md](#batch-49) — 主题「把 `docs/survey_7_2_mm_reclaim.md` §1 判为 not portable 的 Kairui Song 系列（cover `0491e9f75c15`，12 条）按该节自己的 honest route 落地」。12 条是一条线性 diff 链（23 个 hunk 全部归档记账），按链自然段拆 **3 个原子组**：① `mglru_reclaim_loop_rework`（`790d3abeca09`+`aa6ef5b159dc`+`163bc3d68c9f`+`6e9be217a3ce`+`3a72e078b4a3`+`16b475d2ac3c`+`12316f7902f8`）：`should_run_aging()` 4 参纯谓词 + `lruvec_evictable_size()` 抽出、`get_nr_to_scan()` 只算预算、主循环预算入环一次算好/aging 显式化/批次钳 `MIN_LRU_BATCH`、隔离侧精确计数（`*isolatedp`、跨 type `total_scanned`、`try_to_inc_min_seq` void 双 flush、删防活锁与 min-GENS hack）；② `mglru_dirty_reclaim_rework`（`75d4c3f5fb98`+`acd22fbb9f47`+`f37d3708b676`+`32d87083ee97`）：dirty/writeback 页改走公共 `shrink_page_list()` 重新激活、flusher 唤醒逐批判据（收益主角，上游单条 `f37d3708b676` 实测 workingset_refault_file **−43%**/pgpgin −30%/吞吐 +29%，服务器口径、不主张设备数字）、`page_inc_gen()` 去 PG_reclaim dance；③ `mglru_prefault_accessed_placement`（`6cbdd9726fb5`）：prefault 文件页 `mark_page_accessed()` 落第二老一带、WORKINGSET_ACTIVATE 只记真正 activate。**trap-5 全碰撞处置**：三组整链改写 `mglru_wake_flushers` 全部五处生成文本及 aging_feedback/type_selection 的部分生成文本，被改写方各补组级探针（`evictable_min_seq` 宏、2 参 `get_type_to_scan` 签名、被搬移的 flusher 注释），两遍实测 pass1 62+9 / pass2 71 全 `already_present` 无二次追加；trap-1 教训入档（纯删行步骤的 new 是纯净树子串 → 整函数单步化）。**5.15 偏差入档**：kswapd aging 延后保留（`lru_gen_age_node` 拥有 min_ttl/OOM 政策）、`may_writepage && __GFP_IO` 守卫保留（`acd22fbb9f47` 为 no-op）、`reclaim_throttle(VMSCAN_THROTTLE_WRITEBACK)` 无载体裁剪、`isolate_scanned`/`lru_gen_set_refs` hunk 不搬、`need_rotate` 丢弃、`isolate_page()` 导出签名冻结。**顺带 roll 维护**：矩阵行 re-key `217`→`220`（`vmscan_tasks_rcu_qs` 被 5.15.220 吸收迁入 `PRE_APPLIED`，关闭 Batch 48 记录的「re-key 另行处理」欠账）、三处文件清单补 `include/linux/mm_inline.h`。验证：`py_compile`/`bash -n`/`stable_5_15_test`/`step_audit`（core 371 步）/`implementation_audit`（三组针脚全双向）/`smoke` 全绿，`config_gate_audit` 对 R3 构建 `.config` 通过（七门收口；顺带补 Batch 39 取反 HIGHMEM 守卫的 DARK_GATES 记录）；构建阶梯 R0–R3 完成（R1/R2/R3 `REBUILD_EXIT=0`，产物 `/mnt/d/Kernel/b49-r*`）；真机 R0 对照窗口部分完成（四判别签名在案、校验和全对；refault 计量缺口已定位为 `lru_gen_refault()` 的 `memcg_id` 匹配门对跨 memcg 重读静默丢计，harness 修订为同 memcg 窗口 + T0–T3 采样，读数待补），压测第 3 轮中途设备从网络层整体失联——发生在对照内核上、非本批回归信号，机制待 dmesg/pstore 归因（`research/mglru_reclaim_loop_device_20261003/REPORT.md`）；R1–R3 开机窗口（逐组 go/no-go + 收益实测，判读规则 ≥15% refault 改善、OOM/panic 即回退）待跑；ABK CI 编译门禁已过（PR #37 / ABK run `37074017039` `success`，三重自证 + 96 组全落地）。

### Batch 48（v0.74.0：内存审查修复——二压 OOM 空指针与 MGLRU may_swap 回归，无新增组、core 组数不变；#38 回退后按 cherry-pick 重新落地于当前 main；本地 `py_compile`/`bash -n`/`stable_5_15_test` 全绿，`step_audit`/`implementation_audit`/`smoke`/`config_gate_audit` 需参考树待复跑）→ 详见 [CHANGELOG.md](#batch-48) — 主题「审查抓出的两个 P1」。① `zram_recompression`：移植自 6.6 的 `zram_recompress()` 用 `IS_ERR_VALUE(handle_new)` 判分配失败是 6.x 合同；5.15 的 `zs_malloc` 三条失败路径全部 `return 0`（lts 5.15.220 逐行核对），检查恒假 ⇒ 失败后 `zs_map_object(pool, 0, ...)`，而该树 `handle_to_obj()` 即 `*(unsigned long *)handle` ⇒ 空指针解引用；修复为 `if (!handle_new) → -ENOMEM`。② `mglru_rework_aging_feedback`：该组删掉的 may_swap dance 是基线 MGLRU 路径唯一的 may_swap 门，基线 `get_swappiness()` 无 guard、`410abb20acae`/`68cd9050d871` 也不含 may_swap hunk——不补则 memsw 限额与 `memory.reclaim noswap=1` 以完整 swappiness 换出 anon；同组新增一步按上游 v6.11 形状补 `if (!sc->may_swap) return 0;`，与 dance 删除同组、事务性保证同落同缺。③ `vmscan_tasks_rcu_qs` 组描述更正。**与当前 main 共存已核验**：may_swap 步在 `mglru_rework_aging_feedback` 组、注册早于 Batch 49 的回收循环重写，第一遍即落在纯净 `get_swappiness()` 上，两组两遍幂等由单测验证。

### companion v0.20.0（二压 mark 时钟 3h → 1h；随 Batch 48 一并 #38 回退后重新落地；单测全绿、设备未重刷）→ 详见 [CHANGELOG.md](#companion-v0200) — 消化速率由扫描×预算钉住（2×512MiB/小时），mark 只管新冷页入选节奏；约束 mark>sweep 不变（3600>1800）；默认值四处同步（`tunables.conf` / `abk_cfg` 回退 / clamp / README）+ 顺带对齐 `action.sh` 的显示回退，单测钉子随动；`module.prop` v0.19.0 → v0.20.0（versionCode 23 → 24）。

### Batch 47（v0.50.0：二压扫描跳过已无可改进的槽位，core 67 → 68；已落地，单测全绿，CI 编译与真机长窗口未验）→ 详见 [CHANGELOG.md](#batch-47)

### Batch 46(v0.49.0,已落地；六道门禁四档实测全绿；**ABK CI 编译闸门未跑**,**真机未验证**)→ 详见 [CHANGELOG.md](#batch-46) — 主题「**erofs readmore 循环在 EOF 处收口**」。来源 `docs/survey_erofs_upstream.md` §4.1（该 survey 的 §7 建议「先单独落地这一条」）。落地 **1 组**（全 core，core 66 → 67 组）：`erofs_readmore_past_eof`（`936aa701d82d`，mainline v6.5，Chunhai Guo/vivo，2023-07-10，「erofs: avoid useless loops in z_erofs_pcluster_readmore() when reading beyond EOF」）。一字改动：`while (cur >= end)` → `while ((cur >= end) && (cur < i_size_read(inode)))`。**触发场景罕见、不声称提速**：上游复现例是 offset=19217289215、inode_size=1442672，循环 4,691,368 次约 27 秒；commit message 只说「unnecessary should be prevented」，无 CVE、无安全措辞（有 `Fixes:` 但**无 `Cc: stable`**，所以 v6.5 性能修复、任何 5.15 树都不会自带，sublt lts 也不会先到）。**安全论证是查出来的、不是推出来的**：把 `z_erofs_pcluster_readmore()` 在 216 树与 tag v6.5 之间做了整函数 diff——签名（v6.5 后来去掉了 `end`/`pagepool`）、`backmost` 分支（v6.5 改成从 `f->headoffset` 重算 `end`）、循环体控制流（`if (page){}else{}` vs `goto skip`，语义等价）三处差异，没有一处落在循环条件上；所以补上游结论可以直接搬。**锚点因此从 `cur = map->m_la + map->m_llen - 1;` 起**，这三行在两边逐字节相同，而 `backmost` 分支不是。**guard 只会把预读变窄、不会把读出错**：readmore 是预读，调用者真要的那一页由紧随其后的 `z_erofs_do_read_page()` 无条件读；被跳过的页由同步路径自己重新进来读。一个边界细节写明而非抹过：guard 判的是字节偏移 `cur` 而不是页索引，所以落在最后一个不完整页内但 `>= i_size` 的 `cur` 也会被跳过——这是上游原形、不是移植选择，且只有第一次迭代是非页对齐值，代价是少一次预读而非错一次读。**`i_size_read` 可用性查过**：它是 `include/linux/fs.h` 里无条件的 `static inline`（只有 32-bit-SMP 函数体带条件，arm64 无关），而该头文件经 `zdata.c` → `zdata.h` → `internal.h` → `<linux/fs.h>` 可达——这条必须查，因为缺声明正是三道文本审计看不见的 C 级缺陷（AGENTS.md 的 Batch 12 一类）。**顺手补了 Batch 40 留的两个口子**：① `fs/erofs/zdata.c` 是 Batch 40 首次写入的文件（3 步），但 `tests/smoke.sh` 从没断言过它的回滚可还原性，实测还原后逐字节相同，已按仓库惯例补上；② `module.conf` 里 Batch 40 遗留一句 `The request that prompted the batch`（工作日志式归因，Batch 45 只扫了中文措辞所以漏掉），以及一句仍把 zram backport 描述成落在 `5.15.167` 上（Batch 44 撤基线时漏的第 5 处），都已按AGENTS.md 规范改正。`tests/sublevel_matrix.py` 的 `stable_backport_core` 66 → 67，`PRE_APPLIED`/`KNOWN_DEBT` 不变（此提交 `Cc: stable` 无，不可能先到）。

### Batch 45(v0.48.0,已落地；纯文档,零代码改动)→ 详见 [CHANGELOG.md](#batch-45) — 主题「**文档写作规范:面向外部读者,不写工作日志**」。触发点是 `CHANGELOG.md` 里出现「用户要求:xxx」这类归因。**规则已写进 `AGENTS.md` 的 Source-of-truth docs**,适用范围是本仓库发布的每一份文档(`CHANGELOG.md`、`plan.md` 批次索引行、`docs/survey_*`),不是只针对新写内容:不写归因、不用第一人称(我/我们/笔者)、不写「已与用户确认」这类过程叙述;**需求是一件设计事实,就按设计事实写**(「目标:只维护 lts」而非「用户要求只维护 lts」)。**两条豁免也写进了规则**,防后来者误删:「用户」在 userspace/终端用户意义上是技术术语(`fs/file.c` 的 fd table、`kernfs` 的用户态写入者等处大量出现);`自我 DoS` 这类 `自我` 是 self- 的技术前缀。**清扫**:扫全部发布文件类型(`*.md`/`*.py`/`*.sh`/`*.conf`/`*.properties`/`*.rule`/`*.bp`/`*.bzl`/`*.txt`),排除 `build/`、`research/` 等 git-ignored 本地目录;命中 **5 行**(`plan.md` Batch 37/38 索引行 4 处、companion v0.16.0 索引行 1 处、`docs/survey_popsicle_w_611.md` 1 处),全部改掉。其中 companion 那条是唯一删掉会丢信息的:原文「先问过用户 A/B 两条路」记录的是「这个取舍被认真比较过」,改成「A/B 两案比较后取」保留这层信息、只去掉对提问对象的指称。Batch 43/44 的同类措辞在 Batch 44 时已清。**残留 0**(复扫同范围)。`scripts/*.py`/`tests/*`/`module.conf` 一行未动 ⇒ 91 组、`GROUP_COUNTS`、`ABK_MODULE_VERSION` 均不变。

### Batch 44(v0.48.0,已落地；单测与三道树级审计四档全绿,**ABK CI 编译闸门未跑**,**真机未验证**)→ 详见 [CHANGELOG.md](#batch-44) — 主题「**撤掉 5.15.167/.178/.194,只维护 android13-5.15-lts 滚动分支**」。**目标**:撤掉 5.15.167/.178/.194,只维护 android13-5.15-lts 滚动分支。**这不是 registry 变更**：引擎只按文本锚点门控,`ctx.sub_level` 只进报告(`abk_backport_engine.py:38,309,344`),`scripts/` 里数字 sublevel 作为逻辑出现 **0 次**(shape probe 是文本探针,输出 `blocked_by_shape`),`stable_backport.sh` 只有 family 门禁、没有 sublevel 白名单 ⇒ **91 个组一个不改**,`GROUP_COUNTS` 不变。**真正被改的是矩阵与门禁**,因为「支持四档」这句话此前由 `tests/sublevel_matrix.py` 的 `PRE_APPLIED` 四行承载,而 **CI 早就只编 lts**(`abk-kernel-compile.yml` 的 `sub_level:"X"` / `os_patch_level:"lts"`,STATUS_CONTEXT 就是 `ABK kernel compile (android13-5.15-lts)`)——所以本批是让**已验证的事实追上文档的声明**,不是缩小覆盖面。**落地**:`sublevel_matrix.py` 删 167/178/194 三行、`DEFAULT_SUB_LEVEL` 改 "216"(`SUPPORTED` 自动变单元素),`pre_applied()` 的 SystemExit 改写成自解释的滚动重键指引;`stable_5_15_test.py` 把「167 是全 applied 基线」这条跨基线断言**换成单基线等价不变式**——每个前向 graft child 必须仍有组真的改写基线(否则 lts 滚动到把 commit 全收走时,三道树级审计会全部空转却一片绿),另加 `DEFAULT_SUB_LEVEL in SUPPORTED`;硬编码 sublevel 的 fixture 全部改 216(含 autofdo 的 Makefile fixture 与 `_BATCH31_PGTABLE_PRECOMMIT` 改名)。**顺手堵两个洞**:① `smoke.sh` 原先**没有** SUPPORTED 预检,拿一棵不受支持的树来跑会先完整跑一遍 graft、把树全改写、再中途 SystemExit——现在 pass 1 之前就拒;② `step_audit.py:detect_sub_level()` 原先在 Makefile 缺失/畸形时**静默回落到 `DEFAULT_SUB_LEVEL`**,而成员检查又恰好被同一个默认值满足,等于用一棵认不出的树去审 lts 的期望——现在改成 raise。**滚动键的取舍**:维持以 Makefile `SUBLEVEL` 为键(不用稳定 `lts` 标签),因为稳定标签会让陈旧期望静默通过;roll 到 220 时所有审计以 `no expectation recorded for sublevel '220'; supported sublevels: 216` 硬失败,强制重新建键并逐项重新证明。**已写明的真实风险**:CI 编译闸门把 `already_present` 当 GOOD、从不查矩阵,所以 "lts 吸收了某 commit 而该组不在 `PRE_APPLIED`"这一类漂移 **CI 永远绿**,只有本地 step/impl/smoke 能抓到——因此每次重取 lts 后跑本地审计是**强制项**,已写进 `AGENTS.md` 的 "Lts-only maintenance" 与 `docs/porting_policy.md` 同名节。`tools/fetch_all_trees.sh` 也会在取树后自报键与目录不一致。**另修一处与本批无关的文档漂移**:`AGENTS.md` 原写 "`patches/` 和 `files/` 两个目录刻意留空",但 `files/drivers/of/address.c` 真实存在(`files/README.md` 自述是唯一例外,无任何测试钉这条)——已改为准确的 "File payloads (the one exception)" 小节。**未做**:本地 `build/abk-trees/{167,178,194}` 三个旧夹具留在原处(git-ignored,不随仓库发布)。

### Batch 43(政策变更,无新增组)→ 详见 [CHANGELOG.md](#batch-43) — 主题「撤销 `fs/f2fs` / `drivers/scsi/ufs` 两条 sibling 红线，换为注入顺序硬约束」。**目标**：从小米 17 Pro 内核分支 `popsicle-w-oss` 找可移植的 f2fs 优化以改善 /data 读取，并解除 `fs/f2fs` / `drivers/scsi/ufs` 的写入限制。**实测结论——该分支无可用载体**：`popsicle-w-oss` 全树递归 **2686 条目**（GitHub API `truncated:False`，非截断）、**141 个 `modules.bzl`**，是 kleaf/bazel 的 out-of-tree 模块片段树，不含 GKI 主体：`fs/` **0 条目**、`block/` 0、`crypto/` 0、`mm/` 仅 `modules.bzl` + `zsmalloc.c`、`drivers/scsi/` 仅 `modules.bzl` + `sg.c`；f2fs 关键词全树命中 **0**。存储侧仅存的三份文件是 `mm/zsmalloc.c`（zram，Batch 4/6 已覆盖）与 `drivers/ufs/host/{ufs-qcom.c,ufs-qcom.h,ufshcd-crypto-qti.c}`（高通 SoC 专用，且无 `ufshcd.c` 核心，AOSP GKI 无锚点）。267 个分支里也没有 f2fs/common 源分支 —— GKI 公共内核的 `fs/`、`block/`、`crypto/` 由 AOSP 侧提供，MiCode 仓库只放高通胶水层。**因此从该分支一个 f2fs 候选也取不到**；红线撤销并非「为了搬小米的东西」—— 该分支没有可搬载体 —— 而是路径本身按目标放开。f2fs 候选的正源是上游 android15-6.6 / 5.15.y stable（见 `docs/batch8_long_term.md` C 节，其中 `f2fs_lookup_mode_perf` 投入最小、最值得先做）。**撤销后换成什么**：`ABK_F2FS_FIX_MODULE` 的四条 rollback 子模块仍须跑在本模块之前（或干脆不同注该 suite）—— 它的回滚是 `git apply --reverse --check`、patch context 钉在 `android13-5.15-2024-11_r14`，本模块先改写 f2fs/ufs/`block/` 的 F2FS 区域它就会反打失败；原先「保持 footprint 不相交」因此改成「必须能检测到重叠」。**改动范围**：纯文档 —— `AGENTS.md`（Red lines 的 Do-not-touch → Storage lanes are open，Composition order 补顺序约束）、`docs/porting_policy.md`（三模块顺序 item 1 + Footprint disjointness → Footprint overlap）、`docs/survey_suite_absorption.md` §5、`docs/batch8_long_term.md` C 节与执行顺序第 4 条、`plan.md` 禁区清单、`docs/survey_popsicle_w_611.md`（补本次复核实测）、`scripts/stable_backport.sh` 抬头注释。`scripts/*.py` 与 `tests/*` 一行未动 ⇒ `GROUP_COUNTS` 不变、无新 PatchGroup、无新 Kconfig，`ABK_MODULE_VERSION` 保持 **0.47.0** 不递增。

→ 详见 [CHANGELOG.md#batch-42](#batch-42) — 主题「把 WALT `smart_freq` 四件套里唯一没落地的那件补上：`freq_cap[]` → `freq = min(freq, cap)` 上限钳制」。落地 **1 组**（`scripts/batch42_perf_schedutil_smart_cap.py`，perf 23 → 24，模块 `0.46.0` → `0.47.0`），组名 `schedutil_smart_cap`，落点 `kernel/sched/cpufreq_schedutil.c`，hook `android_vh_cpufreq_resolve_freq`（`__resolve_freq()` 里，policy min/max clamp 之后、查频表之前，fast/slow 两路都覆盖，`walt_pelt_survey.md` §3B 认定的最优落点）。**编号说明**：需求原话写「Batch 40, v0.44.0 → 0.45.0」，但仓库当时已落 Batch 40 = erofs（v0.45.0）与 Batch 41 = kcompressd（v0.46.0），复用 `Batch 40` 会让一个编号指向两组，故取 42 / v0.47.0；组名、落点、旋钮、语义、闸门与需求逐条一致。**补的是哪一半**：`CHANGELOG.md#batch-10-2` 的范围是「reason 选举 + 去激活迟回 + freq 上限钳制 + per-cluster 阈值表」四件，`schedutil_smart_policy` 落了前两件，**上限钳制从设计草案起就写着、从未落地**；§4.1 四项可保留物 (a) 已落、(b) 即本批、(c) 不落（5.15 cpufreq 无 `walt_sched_cluster`，按 policy 取状态是等价且更小的形态）。**上游行号**：`smart_freq.c:433` `smart_freq_update_one_cluster()`（cap 选举）、`smart_freq.c:505` `UNCAP_THRES 300000000` / `UTIL_THRESHOLD 90`（= `abk_sc_hold_ms` / `abk_sc_entry_pct`）、`cpufreq_walt.c:264` `get_smart_freq_limit()` 的 `if (freq > smart_freq) freq = smart_freq`（= `*target_freq = cap;`）。**死区教训（硬性）**：`schedutil_smart_policy` 第一种形态按 util 时间窗退出（≥90% 进入、≥70% 续期、连续 250ms <70% 才退出），实机上造成 **70%–90% 死区** —— util 稳在 75–85% 时退出窗口永不成立，reason 永不清除、频率被摁住不降（用户实测复现过）。故本批放开判据**只用频率请求方向**（最近一次被压制的请求仍高于 cap 且连续持续 `abk_sc_hold_ms`），util 窗口只用于**相反一侧**（util 跌破 `abk_sc_release_pct` 保持 `abk_sc_release_ms` → 收回已放开的 cap）—— 一个只能让功能重新上线的窗口不可能把频率摁住不放，旧故障形态在这里没有可咬的东西；`abk_sc_entry_pct` 只喂只读 reason 位图、不 gate 任何决策。payload 里以 `ABK_SC_RELEASE IS NOT A UTIL WINDOW` 注释块逐字引用了该教训。**耦合与定序**：两者同一 hook 同一文件，`android_vh` 探针按注册顺序执行 ⇒ 规定「cap 先于 floor」；两者都是 `late_initcall` 且在同一个 TU，所以就是文本顺序 —— cap payload 嫁接在 `cpufreq_governor_init(schedutil_gov);` **这一行前面**，这是同时满足「文本先于 floor」「与引擎先跑哪个组无关（两序收敛，单测双向断言）」「对两组都幂等」的唯一位置（接在锚点之后会把 payload 夹在锚点与 floor 之间，第二遍 floor 的 `new` 不匹配而 `old` 仍匹配 ⇒ 再 append 一份，即 group_recipe §2 trap 5 / Batch 21 `psi_account_irqtime()` 事故）。「cap 先跑」还不够（floor 后跑且只会抬），故 cap 在 `late_initcall_sync`（7s，排在所有 7 级条目之后含 floor 的 `late_initcall`）再注册一个尾探针，只在本趟已压过且有后来的探针抬回 cap 之上时重压 —— **cap 生效时 floor 让位**；之所以不靠改 floor payload：它是 Batch 10-5 的字节冻结迁移锚点，改它会让已嫁接的树同时不匹配 `has_current_policy`/`has_legacy_policy` ⇒ 整组 `blocked_by_shape` 堵死每棵已嫁接的树。**状态**：per-policy + `raw_spinlock_t`（`__resolve_freq()` 在 `fast_switch` 路径、`rq->lock` 下被同 policy 多 CPU 并发调用），**没有抄社区 schedhorizon fork 那个无锁 `current_step`**（类型不匹配、表长度自相矛盾、调试打印残留）。**闸门四条全在** `abk_sc_owns()`：默认 `false`、`policy->governor` 名非 `"schedutil"` 即 return、`policy->min == policy->max` 拒绝、`cap <= policy->min` 或 `cap >= policy->max` 直接 return（后两者任何一个应用了都是 Batch 10-4c 锁频，从这一侧看）。旋钮 6 个 0644（`abk_sc_enable`/`abk_sc_cap_pct`=100/`abk_sc_hold_ms`=300/`abk_sc_entry_pct`=90/`abk_sc_release_pct`=70/`abk_sc_release_ms`=250）+ 只读 0444 两个（`abk_sc_boosting` CPU 位图、`abk_sc_capped` policy 位图按 `policy->cpu` 编号），全 `abk_sc_` 前缀与 `abk_sf_` 零重名；`abk_sc_dvfs_owned()` 是 ownership gate 的本 payload 私有副本（同名同 TU 会编译冲突）。**验证**：`stable_5_15_test.py`（本批 63 项新断言，含 cap/floor 双向顺序、payload 不含 util 窗口 idiom、未知形状拒写）/ `step_audit.py` / `implementation_audit.py` / `smoke.sh` 在 **167/178/194/216 四档全绿**，`GROUP_COUNTS["stable_perf_backport"]` 23 → 24，四档 dry-run `schedutil_smart_cap: applied`、无 `blocked_by_shape`；`py_compile` + `bash -n` 过。`abi_symbollist` 论证不变（嫁接文件非 static 顶层声明数、`EXPORT_SYMBOL`=0、`ANDROID_KABI`=0、`#if` 数均与嫁接前一致；不新增 Kconfig）。**`config_gate_audit.py` 在补丁树上失败一处、与本批无关**：`mm/page_alloc.c:1403` 的 `CONFIG_HIGHMEM` 在 `research/config_audit/vermeer-5.15.216-ci.config` 里 absent；已用 `git archive HEAD` 的 pristine 模块在同一棵树上复现同一失败，确认是 `AGENTS.md` 明说的旧 `.config`（v0.23.0/Batch 18 真机构建产物）tier/config 矛盾。**ABK CI 编译闸门未跑**（外部工作流，本机无 API key/构建），**运行时未验证**：当前真机 vermeer 刷 `5.15.216-android13-8-g5bfe2b8c1439`，该构建 `abk_sf_*` 符号 0 个、`/sys/module/cpufreq_schedutil/parameters/` 整个目录不存在 —— 机上没有本模块任何 payload，**不能声称真机验证过**；须刷带 `stable_perf_backport` 的 build 后复测（两个只读节点出现与否、默认行为与嫁接前逐场景对比、§3 死区是否真的不再出现）。

### Batch 41(v0.46.0,已落地；六道门禁四档实测全绿；**ABK CI 首轮编译失败已修**（`mm/page_io.o` 四个 error 同源成两个 C 级缺陷：引擎 append 在 `swap_writepage()` 之后导致 `abk_kcompressd_store` 缺前向声明；数组与线程函数同名不同类符号 ⇒ 数组改名 `abk_kcompressd_nodes`。文本审计对此类一律瞎眼，见 CHANGELOG.md#batch-41 §14），复跑待推)→ 详见 [CHANGELOG.md#batch-41](#batch-41) — 主题「kcompressd：把 kswapd 的首次换出压缩搬出回收线程」，来源是 [firelzrd/kcompressd-unofficial](https://github.com/firelzrd/kcompressd-unofficial) 0.5（Masahito Suzuki fork 自 MediaTek Qun-Wei Lin 的 Kcompressd）。**上游没有 5.15 版 patch**，只发行 6.12.44 / 6.18 / 7.1-rc1 三份 ⇒ 本批是**改写载体（re-carriage）而不是回移（backport）**，理由已查实：上游往 `struct pglist_data` 加 4 个字段（`kcompressd_wait`/`kcompressd`/`kcompress_fifo`/`kcompress_fifo_lock`），而 `android/abi_gki_aarch64.xml` 把该结构**完整钉死**（`size-in-bits=56320`、22 个成员各带 `layout-offset-in-bits`），且它**没有 `ANDROID_KABI_RESERVE` 运行段**（4 个空槽在 `struct zone`），唯一看着空着的 `ANDROID_OEM_DATA(1)` 是 `#ifdef CONFIG_ANDROID_VENDOR_OEM_DATA` 下的单个 `u64` 且归 OEM 私有 ⇒ 加字段必改 offset 或 size = KMI 破坏。于是整包落 `mm/page_io.c` 一个文件：pglist_data 4 字段 → 模块私有 `static struct abk_kcompressd_node abk_kcompressd_nodes[MAX_NUMNODES]`（BSS 零初始化、`page_to_nid()` 索引；arm64 `NODES_SHIFT` 4 ⇒ NUMA 开 16 项 / 关 1 项，`include/linux/numa.h` 在 5.15 还是 `CONFIG_NODES_SHIFT` 老形状）；kswapd_run()/kswapd_stop() 建拆线程 → 一个 `late_initcall`（**`mm/vmscan.c` 一行不碰**，顺带消掉上游 `kswapd_run()` 在本树的陷阱——它是 `void`、无 `__meminit`、无 `pgdat_kswapd_lock()`，且 `trace_android_vh_kswapd_per_node()` 可能提前 return）；`kernel/sysctl.c` 的 `vm_table[]` 项 → `register_sysctl("vm", ...)`；`include/linux/swap.h` 的 extern → 文件内 `static`。core 65 → 66 组。**5.15 逐条适配**（详见报告）：folio→page；`do_swapout()` 的 `zswap_store()` → `frontswap_store()`（5.15 的 zswap 是 frontswap 后端）；`__swap_writepage(folio,&wbc)` → 三参 `__swap_writepage(page,&wbc,end_swap_bio_write)`；`scoped_guard` → 手写 `spin_lock_irqsave`；四道上游门被改两道——`mem_cgroup_zswap_writeback_enabled()` 5.15 无此符号 ⇒ 换成**本模块自己的政策** Batch 38 `memcg_dying_bailout` 的 `memcg_is_dying()`（经 `swap.h` 已可达，零新 include）;`zswap_is_enabled()` 5.15 无此符号（6.12 才改名）⇒ 换成 `frontswap_enabled()`。**准入第 5 道门在 zram 上确实是通的**（否则整套在 Android 上就是空转）：`mm/swapfile.c:3252` 的 `p->bdev->bd_disk->fops->rw_page` 被 zram 的 `.rw_page = zram_rw_page` 命中 ⇒ `SWP_SYNCHRONOUS_IO` 置位；纯 zram、没开 zswap 的设备也照样 offload。**本批修掉上游一个潜伏双解锁**：`shrink_page_list()` 的 `cannot_free` 分支落进 `keep_locked:`（`mm/vmscan.c:1874`），那一句**会解锁页**并把页放回 LRU，所以 kcompressd 接手时 `PG_locked` 已无人持有，而 `__swap_writepage()` 是 `->writepage` 实现、每个出口都解锁（`unlock_page()` 有 `VM_BUG_ON_PAGE(!PageLocked())`，要 `CONFIG_DEBUG_VM` 才可见）⇒ `do_swapout()` 先 `lock_page(page)`。上游 6.12 的 `keep_locked:`（`vmscan.c:1531`）同样解锁，所以这个潜伏缺陷上游自己带着。**未闭合风险已标出而非略过**：`try_to_free_swap()`（`mm/swapfile.c`）只看 `page_swapped()`、不认识本队列，理论上 FIFO 排队期间 swap 项仍可能被摘走；已在 `do_swapout()` 起手 `pr_warn_once(!PageSwapCache())` 把这个"理论上"变成显式失败而不是覆盖别人的换出数据（用 `pr_warn_once` 而不是 WARN 家族：WARN 是 oops，`panic_on_oops` 下会把自己装的"不可能"守卫变成 panic，比它守的条件更糟）。**节点生命周期已做完**：`memory_notifier` 在 `MEM_ONLINE` 建线程、`MEM_OFFLINE` 拆线程，三点硬约束都落实了——拆除点必须对齐 `mm/memory_hotplug.c:2070` 的 `kswapd_stop()`（早一步到 `MEM_GOING_OFFLINE` 会踩到正在被 isolate 的页）、`wake_up_interruptible()` 必须先于 `kthread_stop()`（后者只置位不唤醒，上游那个不含 `kthread_should_stop()` 的谓词会持写模式的 `mem_hotplug_lock` 死锁）、拆完前必须 drain（ring 里每个 entry 都是一个页引用加一个活着的 swap slot）。**报告同时逐条给出**：§4 的 PG_writeback 由谁置（`block/bdev.c` 的 `bdev_write_page()` 里 `set_page_writeback()`）、页锁由谁放、端到端链、`end_page_writeback()` 的 `BUG()` 触发条件（因 `bdev_write_page` 已置位故不触发）、以及"只给 kswapd"的完整源码级理由（`page_ref_freeze()` 精确相等 → `cannot_free` 不累加 `nr_reclaimed` → direct reclaim 会走到 OOM killer）。**未做设备 A/B，不主张提速**。落地脚本 `scripts/batch41_core_vm_kcompressd.py`，上游 patch 副本 `research/upstream-5.15.y/patches/kcompressd-unofficial-0.5-linux6.12.44.patch`
### Batch 40(v0.45.0,已落地；六道门禁四档实测，167/178 上另有一处**既有**红项见末段)→ 详见 CHANGELOG.md#batch-40 — 主题「erofs 预读解压临时缓冲放开」，来源是对「上游有没有 erofs 优化补丁能提升 zram 压缩性能」这个问题的调查。**答案是「这条桥不存在」**，五条证据：① erofs 的解压全在 `fs/erofs/` 内（`decompressor.c` + `decompressor_lzma.c`），zram 走 crypto API（`drivers/block/zram/zcomp.c` 的 `crypto_alloc_comp()` → `crypto/lz4.c`），唯一共用的是 `lib/lz4`；② 上游 `lib/lz4` 在 `v5.15..v7.2` 只有 **6 个**提交、**零个性能优化**（逐条：宏搬移「No logic changes」、treewide 头文件改名、符号导出、`static` 化、OOB 安全修复、头文件清理），方法用 cgit tag 可达性而非 committer-date 窗口；③ **跨越方向是反的**——`751884743025`（导出 `LZ4_resetStreamHC`）是 Sergey Senozhatsky 的 **zram 字典系列**，`f0ef073e213a` 那次宏搬移才是 erofs 侧清理，即「是 zram 动了 lib/lz4，不是 erofs」；④ erofs 自身的「压缩优化」全是**读路径解压**，且 `EROFS_FS_PCPU_KTHREAD(_HIPRI)` 早在 ACK 5.15 就有；⑤ 真机 `CONFIG_ZRAM_DEF_COMP="lz4kd"`（厂商编解码器）+ 二级 `zstd`，连 `lib/lz4` 都够不着。于是改落**上游唯一在 5.15 ARM64 Android 真机实测过的 erofs 解压优化**：`d9281660ff3f`（v6.9，Chunhai Guo/vivo）落成 **1 组**（core，core 64 → 65）：`erofs_readahead_relaxed_gfp` —— 给 `struct z_erofs_decompress_req` 加 `gfp_t gfp`，LZ4/LZMA 的原地解压临时 bounce 页（`Z_EROFS_SHORTLIVED_PAGE`）在**预读路径**改用 `GFP_NOWAIT|__GFP_NORETRY`，**同步读**保持 `GFP_KERNEL|__GFP_NOFAIL`；上游实测（ARM64 Android 5.15、EROFS 4k pcluster）多应用启动 3364→2684 ms（64k 窗 −20.2%）/2079→1610 ms（16k 窗 −22.6%），镜像体积几乎不变 —— **那是上游口径、本批不主张设备侧提速**。**真机前提按 inode 逐条核，不看 superblock**：`LZ4_0PADDING` 与 `lz4_max_distance` 的默认值会让未压缩镜像看起来一样（本机 `feature_incompat=0x1`，无 `COMPR_CFGS`/`BIG_PCLUSTER`），所以拉了 16 MB 头部、按 5.15 的 on-disk 格式（**12 字节 `struct erofs_dirent`**、**12 字节 `erofs_xattr_ibody_header`** —— 按上游后来的 16 字节走会错位）走目录树，取到被目录项真实引用的 `/vendor/build.prop`（nid 110，16314 B，`compressed_blocks=2`）标记为 `EROFS_INODE_FLAT_COMPRESSION` ⇒ **解压路径在真机上确实是活的**（64 KiB 滑窗、4 KiB pcluster，落在上游 64k 窗那一列）。**5.15 形态六处差异**：① pcluster 结构在 `fs/erofs/zdata.h`（上游把它搬进 `zdata.c`），槽位由 `struct_size()` 自动增长、`kmem_cache_zalloc()` 保证初值 false；② **不需要上游新加的 `bool ra` 参数** —— 5.15 的 `struct z_erofs_decompress_frontend` 本来就有 `bool readahead`（`DECOMPRESS_FRONTEND_INIT()` 不初始化即 false，只有 `z_erofs_readahead()` 置 true，`z_erofs_pcluster_readmore()` 已在用），直接读 `fe->readahead` 即可，**签名与调用点一个不动**，比上游形态更小；`fe->pcl` 在 5.15 也不存在，pcluster 是 `clt->pcl`（`z_erofs_collector_begin()` 在返回 0 前的 `out:` 块自己就解引用它，故非空可证）；③ `z_erofs_decompress_pcluster()` 里的 rq 字面量末项是无逗号的 `.partial_decoding = partial`，要补逗号（上游末项是 5.15 没有的 `.fillgaps`）；④ 重置点跟 `cl->nr_pages = 0; cl->vcnt = 0;` 走（5.15 没有上游那个 pcluster 状态块）；⑤ `decompressor_deflate.c` 与 LZMA 的 `rq->fillgaps` 去重分支两个 hunk **无 5.15 载体，不落**；⑥ LZMA 参数改名（`pagepool`→`pgpl`）是化妆品，不落。**极性陷阱**：上游字段名 `besteffort` 与它自己的注释相反 —— true 表示**必须成功**（`|= !ra`，同步读置真 → NOFAIL），照名字抄就会把两侧对调，故单测与 `implementation_audit` 都按**标志串**钉而不是按字段名。**安全性按调用图追过**：预读时 `z_erofs_lz4_prepare_dstpages()` 返回 `-ENOMEM` ⇒ 页保持 not-uptodate（`SetPageError()`），下一次同步访问走 `z_erofs_readpage()`，它既不检查 error 位也不看 `readahead`，以 `GFP_KERNEL|__GFP_NOFAIL` 重读 —— 不能失败的那条路仍然不能失败（上游设计，非独立测量）。**另一条上游补丁改判不可移植**：`0f6273ab4637`（同作者的 LZ4 预留页池，v6.10，默认 `reserved_pages=0` 即关闭）的全部上下文是上游 v6.8 的全局 `z_erofs_gbufpool`/`zutil.c`，而本基线 `fs/erofs/` 里 `gbuf`/`global_buffers`/`z_erofs_gbuf_init` **grep 全为 0**（5.15 是 per-call 局部 pagepool）⇒ 属前置链，不是单批 bounded graft。非性能项一并记录不落：`cf7f2732b4b8`（per-CPU kthread 时默认开 HIPRI）是 1 行 Kconfig，且真机 config 早已显式选它；`1001042e54ef`（短生命周期页不再用 refcount 记账）是 memdescs 铺垫重构、无收益主张。上游戏列还查过 `lib/zstd`（v5.16/v6.4/v6.15 三次整库导入），属 ~40 文件子系统重写且只惠及二级 zstd，记为独立项目、不在本批。fixture 三处同步（`FETCH_FILES`/`AUDIT_FILES`/`SMOKE_FILES`，五个 erofs 文件）；**未做设备 A/B，不主张提速**。落地脚本 `scripts/batch40_core_erofs_readahead.py`；真机核查记录 `research/erofs_readahead/vermeer_check_20260922.md` + 可复现探针 `research/erofs_readahead/erofs_probe_inode.py`。**已知局限**：167/178 档 `step_audit.py`/`smoke.sh` 仍各红一处，是 **Batch 38 的 `memcg_dying_bailout` 既有缺口**（`include/linux/memcontrol.h` 的 `mem_cgroup_init()` 声明/存根锚点只在 194/216 存在，167/178 计数为 0），**非本批引入** —— 已用 pristine HEAD 在同一批参考树上复现同一失败（167：applied 63 + blocked 1 vs 期望 64；本批后 applied 64 + blocked 1 vs 期望 65），194/216 档本批六道门禁全绿
### Batch 39(v0.44.0,已落地)→ 详见 CHANGELOG.md#batch-39 — 主题「v7.2 分配器批量清页」，来源 `docs/survey_7_2_mm_reclaim.md` §3（`b001cf7d16dd`）。落地 **1 组**（core，core 63 → 64 组）：`pagealloc_batch_clear`——`kernel_init_free_pages()` 在 `!CONFIG_HIGHMEM` 下把 numpages 次 `kmap_atomic()`/`clear_page()`/`kunmap_atomic()` 换成对整个连续区间的一次 `memset()`；HIGHMEM 分支逐字节保留 5.15 原循环。上游数字（8192×2MB HugeTLB −62.7%、Graph500 内核态 −50.3%/−39.0%）是服务器负载，**不主张设备侧提速**。**实现时推翻了 survey 初版两个结论**：① 5.15 的连续清页原语不是 `include/linux/highmem.h` 的 `clear_huge_page()`（它在 `include/linux/mm.h:3266` 声明、`mm/memory.c:5899` 定义，内部仍按 subpage 走 `clear_user_highpage()`，不是连续清），5.15 根本没有 `clear_pages()`，只能内联；② 「CONFIG_INIT_ON_ALLOC_DEFAULT_ON + KASAN_HW_TAGS ⇒ 每次分配都走这个循环」是错的——5.15 的 `kasan_has_integrated_init()` 就是 `kasan_hw_tags_enabled()`（`include/linux/kasan.h:86`），HW-tags KASAN 开着时 `post_alloc_hook()` 由 KASAN 自己逐页清零并清掉 `init`，本函数根本不被调用；只有 HW-tags KASAN 关闭时才活（`CONFIG_INIT_ON_FREE_DEFAULT_ON` 未设，free 路径两条都不通）。**移植仍然安全且可证明**：唯一语义差异是去掉逐页 KASAN tag 对，而 `page_kasan_tag_reset()` 即 `page_kasan_tag_set(page, 0xff)`、`page_kasan_tag_set()` 用 `try_cmpxchg` 写回原值（`include/linux/mm.h:1571/1587`），`page->flags` 终点即起点；reset 也不可能影响传给 `clear_highpage()` 的地址，因为 arm64 的 `page_address()` 是 `lowmem_page_address()`（`:1702`）不带 tag。「KASAN 开着且本函数仍被调用」这一唯一危险 regime 不可达：绕过 `kasan_has_integrated_init()` 只能靠 `should_skip_kasan_unpoison()` 末行 `init_tags || (flags & __GFP_SKIP_KASAN_UNPOISON)`（`mm/page_alloc.c:2537`），其中 `__GFP_ZEROTAGS` 被上面 `init_tags` 分支自己消费（已置 `init = false`），`__GFP_SKIP_KASAN_UNPOISON` 全树无用户（已 grep）。**不改函数名**（上游 `kernel_init_pages`→`clear_highpages_kasan_tagged` 的改名零收益、却要在最热的分配路径上多两个锚点）。落地脚本 `scripts/batch39_core_pagealloc_batch_clear.py`
### Batch 37(v0.39.0,已落地；**编号由 34 让位而来**，见 CHANGELOG.md#batch-37 抬头)→ 详见 CHANGELOG.md#batch-37 — 内存回收路径六组（`0388536ac291`、`287d5fedb377`、`410abb20acae`、`68cd9050d871`、`dc37771a43d4`、`9669b87065a6`）：① 批量精度限 `SWAP_CLUSTER_MAX`、② 衰减批量 `(reclaim-reclaimed)/4`、③ `MIN_SWAPPINESS`/`MAX_SWAPPINESS` 宏、④ `memory.reclaim` 的 `swappiness=` 嵌套键（改写 UAPI、同步改手册 `cgroup-v2.rst`，借由 `sc_swappiness()` 穿透给 `get_scan_count()`/`get_swappiness()`）、⑤ suspend 冻结提早中止主动回收（`should_abort_scan()` 加 `sc->proactive && signal_pending`，返回 `-ERESTARTSYS` 使恢复后透明重启，针对 MGLRU 实测超时）、⑥ `lru_add` 批次提早释放死页面（`page_ref_freeze(page, 1)` 截断直进释放队列，省去两次 lruvec lock）。全链落入 `scripts/batch37_core_reclaim_paths.py`，三层改写前置生成文本（同族 trap 5，给 `memcg_memory_reclaim` 及被取代组各补自身探针）；`mm/swap.c` 首次入树，四档单测/审计全绿；core 46 → 52 组
### Batch 37(v0.39.0,已落地；六道门禁四档全绿（四档实测）；ABK CI 首轮编译失败已修、待复跑)→ 详见 CHANGELOG.md#batch-37-mglru — 主题「MGLRU v6.14 性能优化系列」，重新定性延后项 `mglru_612_refresh`（不是 6.12，是 torvalds v6.14 的 "mm/mglru: performance optimizations, v4"，封面 `9cbfd1c3c83b` 0/7 + 7 补丁）。基线 MGLRU 是 6.1「最小实现」回移（page 基 `lru_gen_struct`/`lists`/`sort_page`/`evict_pages`，四档逐字节同形），系列的 folio 期 diff 全部按 5.15 形状重写锚点。**落地 6 组**（全 core）：`mglru_clean_workingset`（`9cbfd1c3c83b` 可携带余量：锁断言进 `workingset_refault()` 入口，`workingset_test_recent` 重构无载体不搬）、`mglru_optimize_deactivation`（`cc8ec7be78ff`，pagevec 形状重写：`lru_gen_clear_refs()` 原地清 refs、最老代免搬移）、`mglru_rework_aging_feedback`（`798c0330c2ca`，`protected[]` 补齐 tier 0、`can_swap:bool`→`swappiness:int` 带 `>MAX_SWAPPINESS` 哨兵、aging feedback 简化、`MIN/MAX_SWAPPINESS` 进 swap.h）、`mglru_rework_type_selection`（`37a260870f2c`，逐 type 求和的 `read_ctrl_pos()` + 2:3 margin + 总 tier 比较，依赖前组、trap 5 已探针）、`mglru_rework_refault_detection`（`b1a71694fb00`，recency 改 `max_seq` 窗口 `MAX_NR_GENS` 距离——TPC-C −57% workingset_refault_file 的主角；基线无 `abs_diff()` 就地内联）、`mglru_wake_flushers`（`1bc542c6a0d1`，v6.13：MGLRU 路径全程无 flusher 唤醒，dirty-tail memcg OOM 防护）。**放弃 2 条**（6、7 收益不高、难度大）：`4d5d14a01e2c` workingset protection（`LRU_REFS_FLAGS` 语义重定义，四处文件联动）与 `a52dcec56c5b` PTE-mapped large folios（收益依赖大 folio，本机 4KB + madvise THP ≈ 0，且要 6.12/6.13 基础设施，挂回 `large_folio_mthp_substrate` 后再议）。**already_present 一条**：`3af0191a594d`（workingset accounting，LMKD 依赖的 refault 统计）逐行核对 ACK 回移已带修复后记账，不注册。**KMI**：唯一布局位移是 `lru_gen_struct.protected[]` 3→4 项（+64B，`lruvec` 内后移），无 KABI 槽可用，予以接受；页标志布局零变化。core 46 → 53（45 + 并行两批 Batch 36 各 1 组 + 本批 6 组；合并 origin/main 后按注册表实数重算）。**ABK CI 首轮编译失败已定位并修复**（`mm/swap.c` 两处，见 CHANGELOG.md#batch-37 §6），待复跑
### Batch 36(v0.38.0,已落地)→ 详见 CHANGELOG.md#batch-36 — 文件系统批次（FUSE + erofs），**只落 FUSE 一条**：mainline `faa794dd2e17`（v6.16「fuse: Move prefaulting out of hot write path」，Dave Hansen，Miklos Szeredi 收）把 `fuse_fill_write_pages()` 的源缓冲区预缺页从重试循环**头部**挪进**无进展分支**（`copy_page_from_iter_atomic()` 返回 0 那支），于是经 daemon 的每次 `write(2)` 在快路径上只碰用户态一次而不是两次；重试路径保留 fault-in，前进保证不变。上游的理由是「与 `generic_perform_write()` 同形」—— 那只对**上游 6.15+** 成立，5.15 自己的 `generic_perform_write()` **仍在循环头预缺页**，差异与为什么这不影响安全见 CHANGELOG.md#batch-35 §6。上游 hunk 是 6.x 的 folio 形态（`__filemap_get_folio`/`copy_folio_from_iter_atomic`），本组按 5.15 的 page 形态（`grab_cache_page_write_begin`/`copy_page_from_iter_atomic`）重写同样两处 ⇒ 上游形态改写、**不加深色 marker**。**erofs 半边（file-backed mount 的 `fb176750266a` + `6422cde1b0d5`）整条排除**，`770c8d55c428`（lib/iov_iter）不适用，FUSE passthrough 按决定不做 —— 三条都在「排除记录」。core 40 → **46** 组（并行落地两批：arm64 LSE +1、page-cache/page-table +4，再加本组 +1；本批因此两次改名、终为 36）
### Batch 36(v0.38.0,已落地；六道门禁四档全绿（隔离 worktree 验证）；ABK CI 真编译与构建闸门未跑)→ 详见 CHANGELOG.md#batch-36-memcg — 主题「memcg 统计结构的 per-cpu 瘦身」：`70a64b7919cb` + `ff48c71c26aa`（v6.10，Shakeel Butt，两条一组：动态分配单独上是纯开销）落成 **1 组** `memcg_stats_percpu_slim`（mm/memcontrol.c + include/linux/memcontrol.h，19 步全 required）。**KMI 实测推翻原判**：android13-5.15 的 `abi_gki_aarch64.xml` 对 `mem_cgroup`（vmstats 内嵌）/`mem_cgroup_per_node`（lruvec_stats 内嵌）/`memcg_vmstats`/`lruvec_stats` 全部带完整布局追踪，且两结构无 `ANDROID_KABI_RESERVE` 槽、缩小无法掩护 ⇒ 按用户决定**不接 KMI break**，改 **KMI 中性私有改写**：头文件结构体逐字节不动（ABI XML 零差别），只压两个 percpu 堆对象（私有 `struct abk_vmstats_percpu`/`abk_lruvec_stats_percpu` + `__alloc_percpu_gfp`，指针字段类型不变）；聚合侧保持原始下标（KMI 冻结），rstat flush 逐槽映射回 item；`lruvec_page_state_local()` 出线（树内调用者仅 memcontrol.c/workingset.c，均 built-in）。两张 item 表为 5.15 重推导（26+3 state 项 ↔ `memory_stats[]`/`memcg1_stats[]` 读出侧与 6.10 自己的表双向吻合；15 事件项 = 整棵 mm/ 树写者枚举闭合、覆盖全部读者），漏项=静默归零 ⇒ 逐项钉进 implementation_audit，访问点逐函数钉（REQUIRED_IN_FUNCTION）。收益 ≈ **13.2 KB/memcg**（单 node 8 核；事件数组 90→15 是大头，忠实移植两条在这棵树上反而只有 ~4 KB）。core 45 → 46。**落地时工作树同存未提交的 Batch 37（MGLRU v4）在制品**：本批提交经临时 index 只含 Batch 36 文件集，门禁在 HEAD+仅本批的隔离 worktree 验证，见 CHANGELOG.md#batch-36 §5
### Batch 35(v0.37.0,已落地；**MADV_DONTNEED 页表对于 v0.42.0 移除**，见 CHANGELOG.md#batch-35 抬头)→ 详见 CHANGELOG.md#batch-35 — 主题「页缓存、readahead 与缺页/页表路径」：候选 7 条，**现存落地 2 条、排除 3 条、移除 2 条**。现存的是一对两组，都在 core：影子项清账（`61c663e020d2` 一次持锁清整个 pagevec + `d3db2c042591` 再一次遍历走完索引区间）——上游那次 **11 秒 soft-lockup** 就出在这里（`clear_shadow_entry` → `invalidate_mapping_pages` → `invalidate_bdev`）；无 `folio_batch` ⇒ 影子项 helper 用 `pagevec`，**保留 `__clear_shadow_entry()`**（5.15 的 truncate 路径还在用）。**已移除**：`MADV_DONTNEED` 的页表回收 `madvise_pt_reclaim`（`6375e95f381e`）与其配套 `madvise_batch_tlb_flush`（`43c4cfde7e37`）——5.15 的 smaps/reclaim 页表遍历者不重校验 pmd（无 `pmdp_get_lockless()`/RCU `pte_offset_map*`），只持 `mmap_read_lock` 就经 `try_to_free_pte()` 释放空 PTE 页会与之竞态，真机 vermeer 上崩在 `smaps_pte_range`；arm64 在 v6.14 也没选 `ARCH_SUPPORTS_PT_RECLAIM`，且收益只在超大稀疏映射的服务器负载显著，手机上可忽略（详见 CHANGELOG）。排除了 `7a1eb89f7918`/`d5ea5e5e50df`（5.15 的 `read_pages()` 不缩窗、整文件没有 `page_cache_ra_order()`）与 `0faa77afe72b`（没有 `filemap_map_folio_range()`/`filemap_map_order0_folio()`，净引用已是 1）——见「排除记录」。core 41 → 45（含同一合并进来的 Batch 34 的 `arm64_lse_percpu_load_atomics`）→ v0.42.0 移除两组后 57
### Batch 34(v0.36.0,已落地)→ 详见 CHANGELOG.md#batch-34 — arm64 非返回型 per-CPU 原子改用 load LSE 原子(mainline `535fdfc5a228`,v6.18,Catalin Marinas,arm64-fixes):`__PERCPU_OP_CASE()` 的 LSE 分支加一个未使用(但非 XZR)的 `[tmp]` 目的寄存器,`stadd`/`stclr`/`stset` 三个实例化翻成 `ldadd`/`ldclr`/`ldset` —— store 形态倾向「远」执行(互联/内存子系统),load 形态「近」执行(L1),起因是 Paul E. McKenney 在 `srcu_read_{lock,unlock}*()` 的背靠背 STADD 上发现的开销。纯头文件 asm 宏改写,KMI 中性(不动任何结构体);未进 linux-5.15.y,四档基线全部适用。**反面证据已核**:上游后来在 bpf-next(merge `c2f2f005a1c2`)证实该 commit 造成 fentry 基准回归(Neoverse-V2 revert=51.770 M/s vs 含修复=43.271 M/s;x86-64 启用回归 30%),但 **5.15 的 arm64 没有 BPF trampoline**(`arch/arm64/net/bpf_jit_comp.c` 无 trampoline 代码、Kconfig 无能力 select),递归检测的 enter/exit 辅助函数在 arm64 上不可达,回归面不适用 —— 取舍已记入 CHANGELOG。**全部上游证据来自 Neoverse V2 服务器核,Snapdragon 迁移性未验证,未做设备 A/B,不主张提速**(Batch 28 先例)。core 40 → 41 组;trap 6 全开:asm 内联文本审计看不见,四档 ABK CI 编译必须全绿才算数

### Batch 33(v0.35.0,已落地)→ 详见 CHANGELOG.md#batch-33 — zsmalloc `zs_free()` 的 `class->lock` 临界区收窄（mainline `7ef28e8b8142`，系列 "mm/zsmalloc: reduce lock contention in zs_free()" v6 的第 3 个 patch）：空 zspage 的页面归还 buddy 的动作搬到 `class->lock` **之外**，锁内只留 `trylock_zspage()` + `remove_zspage()` + 每类统计（`class->stats.objs[]` 是普通 `unsigned long`、`zs_stat_dec()` 用 `-=` 更新，`zs_can_compact()` 在 `class->lock` 下经 `zs_stat_get()` 读它，那条搬不出去）。**系列前两个 patch 不移植**（`9909b088b1f0` 把 class 索引编码进 obj、`59e88952a827` 据此在 64 位免 `pool->lock`）：它们要去掉的是 `pool->lock` 读侧，而 android13-5.15 的 `mm/zsmalloc.c` **整文件没有 `pool->lock`**（五条基线 grep 均为 0）——见「排除记录」。**未做性能 A/B，不主张提速**

### Batch 32(v0.34.0,已落地；未做真机验证；构建闸门未跑)→ 详见 CHANGELOG.md#batch-32 — 核对 ACK 6.12 的 `37b72d525502` 是否需要回移：**需要**，它是 mainline `b0377ee80429`（`Fixes: d38fab605c667`）的回移，而那条正是 Batch 17 移植的 compressed writeback ⇒ 本模块的 `zram_writeback_complete()` 是**修复前形状**（先 `zram_free_page()` 再回填 huge/obj_size/priority）。落到两处：① 完成路径改成 open-coded 释放（`huge_pages` 只减一次），② `zram_free_page()` 的 huge 块加 `ZRAM_WB` 守卫；`pages_stored` 两个方向一起去掉 ⇒ 净值仍是 0，与 v0.30.1 真机表的 896 MB → 896 MB 逐字一致。**该缺陷不可由那次测量判别**（多减的一次落在槽被释放时，而那轮只写回）⇒ 不主张设备侧结论。本模块又一例「改写前置组生成文本」的组（同族于 Batch 21/24），按 trap 5 给 `zram_writeback_batching` 补了自身载荷探针；**顺带修正 Batch 17 的一条历史结论**：这条修复 2026-03-19 就合入、Batch 17 是 2026-09-14 落的（本就在审计窗口内），且补丁当时就在 `research/upstream-zram/patches/` 里 —— 当时三路核对各自漏得开它（搜索串少一位、窗口晚于合入点、快照晚于合入点），且没与同目录补丁集对账；core 38 → 39 组

### Batch 31(v0.33.0,已落地；四档干跑+四道门禁已过)→ 详见 CHANGELOG.md#batch-31 — 6.18 的 `143937ca51cc`（`pte_mkwrite()` 不再无条件清 `PTE_RDONLY`）**不是 6.18 独有**：上游 5.15.y 自己已 backport（`8a2375b0e9b8`，v5.15.196），而 167/178/194 仍是旧形态、216 已带上 ⇒ 目标形态取 **5.15.y 的 `pte_mkwrite()`**（5.15 没有 `pte_mkwrite_novma()`，照抄 mainline 一处锚点也匹配不上），上游形态改写不加 marker（216 逐字节不动、报 `already_present`）。core **37 → 38**（Batch 30 先取走 0.32.0/37）；这是本模块第一个 `arch/arm64` C 落点，fixture 三处（`FETCH_FILES`/`AUDIT_FILES`/`SMOKE_FILES`）已同步
### Batch 30(v0.32.0,已落地；ABK CI run 35058941428 success，模块侧已核到 head_sha + 报告行)→ 详见 CHANGELOG.md#batch-30 — 首条 **mainline 6.18 来源线**（前九项清单外）：搬 `e338d8353154`《mm: readahead: improve mmap_miss heuristic for concurrent faults》一组 `readahead_mmap_miss_race` —— 并发 fault 同一个 page 时每个线程都递减 per-file 的 `ra->mmap_miss`，计数器长期低于递增侧，于是「该文件随机访问、别再预读」的判据不再触发、内存压力下 mmap read-around 仍然开着（上游口径：Google 生产 fleet 卡在 reclaim 循环的容器数降 10–20×，**本批不主张单机提速**）。5.15 形态差异只有 `folio_test_locked`→`PageLocked`，锚点四档唯一（lts 的 ACK 钩子不影响）；刻意不搬：5.15 私有的 `FAULT_FLAG_SPECULATIVE` 那条递减（上游整条路径已删，无提交可搬）、fault-around 的 `filemap_map_pages()` 批量递减，以及后续对称系列两笔（`eb4c458a9803` 在 5.15 上其实有三处可改、`2f5e0477276b` 则无载体）。`GROUP_COUNTS` core 36→37

### Batch 29(companion v0.12.0,已落地；真机已验证)→ 详见 CHANGELOG.md#batch-29 — 修「主动回收在这台设备上**必然落空**」：v1 树的 per-UID 组一个也不在默认根下，87 个全在 `mimd/` 之下，而工具只扫根与根下 `apps/` 一层 ⇒ 默认配置下 sweep 永远 0 组（不是权限、不是挂死，是够不到）。新增 `cfr.cgroup_root`（额外根，追加而非替换）+ 两个「平台自己怎么判缓存」的过滤器：`cfr.frozen_only`/`cfr.freezer_root`（冻结档，v1 内存组自带 freezer 节点时自答，否则按组名桥接到 v2 冻结树、只认 `uid_*` 不猜厂商组）与 `cfr.cached_only`（rank 档，`oom_score_adj >= 900` = AOSP 的 `CACHED_APP_MIN_ADJ`，每个任务都要满档）；工具侧 `--frozen-only` / `--freezer-root` / `--cached-only`，`--list` 点名被排除的组。**用户随后证明那批冻结是他外装的 LSPosed 插件**（连 adj=201/410 的可感知档应用一起冻，平台不会这么做）；关掉后平台自己的冻结档**没有归零而是收窄**：开机 2–6 分钟 0 个，17 分钟后稳定 1 个（`id.gms.unstable`，adj 945，连续 7 分钟不变）⇒ frozen 是 cached 的**真子集**（同一次 1 组 vs 14 组），rank 档才是第一趟就正确、覆盖更宽的那个（75 组中选 12–14 排 61–63，`cfr_reclaim_reclaimed` 0 → 29 448 页，含可见进程的对照组只动 0.2%/0.7%）；registry 未动，只 bump companion

### v0.30.1(zram writeback 崩溃修复；已落地；真机已复测)→ 详见 CHANGELOG.md#v0-30-1 — 往 `page_index=1` 写 `writeback` 把内核打挂：Batch 14 的 `zram_writeback_bounds` **无条件**覆盖了 PAGE 模式的单次边界，而 sweep 循环把 `nr_pages` 当**次数**用（不是 `index` 上界）⇒ index 跑到 `N + nr_pages − 1` 越界；修复是在范围检查之后恢复 PAGE 模式 `nr_pages = 1`，同批带 companion v0.10.0 的 writeback 触发器与第二条 SELinux 规则

### Batch 28(v0.31.1,已落地；已刷已复测；存活性修复版同版本已刷已复测)→ 详见 CHANGELOG.md#batch-28 — EEVDF **现代版本差异审计**（`docs/survey_eevdf_gap.md`，对 6.6 → 7.3 逐提交比对）落地 S/A 两级：`cfs_rq` 累加器让选择器 O(1)、deadline 刷新搬进 `update_curr()`、`RUN_TO_PARITY`、EEVDF 唤醒抢占、`PREEMPT_SHORT`、EEVDF yield、新任务放置；槽 4 由 Batch 16 的「退回 RESERVE」翻案重新认领 `u64 slice`（保留槽因此用尽 ⇒ 6.12+ 的 `min_slice`/`max_slice`/`vprot`/`sched_delayed` 记为超出边界）。随后的逐特性存活审计（44 agent）查出 4 处空实现且全为本批引入，按「补全而非删除」修完并真机复测；**未做性能 A/B，不主张提速**

### Batch 27(companion v0.11.0,已落地；归因待重测)→ 详见 CHANGELOG.md#batch-27 — `launch_boost` 不是内核特性（是小米用户态预取栈，且**当前完全没在运行**），故本批**不引入任何 `PatchGroup`**、不指名杠杆，只交付测量工装 `tools/abk_launch_bench.sh` + companion 接线，并把「单臂不再允许判 I/O 受限」钉进工具；重测前提是**亮屏且已解锁**，原始证据见 `research/launch/vermeer_launch_20260915/FINDINGS.md`

### Batch 26(v0.30.0,已落地；真机复测已完成)→ 详见 CHANGELOG.md#batch-26 — 修「Batch 21/25 在设备上没有节点可操作」这个真问题：AOSP lts 的 `gki_defconfig` 自带 `CONFIG_CMDLINE="… cgroup_disable=pressure"`，它同时关掉 per-cgroup 记账与全部 `CFTYPE_PRESSURE` 文件；新增第 4 档 `ABK_515_DEFCONFIG_PSI=1`（默认关）在 config lane 里去掉该 token。registry 未动，`module.conf` 0.29.0 → 0.30.0
### Batch 25(companion v0.9.0,已落地；两态 A/B 真机已做)→ 详见 CHANGELOG.md#batch-25 — Batch 21 的 `cgroup.pressure` 开关第一次被按下去：`tools/abk_psi_policy.sh`（`keep`/`auto`/`aggressive`，**只写 0 不写 1**）+ `tools/abk_psi_bench.sh`（两态 A/B 工装）；点名结果是 **`auto` 为零收益 no-op**，出厂默认仍 `keep`；registry 未动，`module.conf` 保持 0.29.0

### Batch 24(v0.29.0,已落地)→ 详见 CHANGELOG.md#batch-24 — 重压缩每趟上限 `max_pages`（`34efe1c3b688`）+ 拒绝无法识别的 `type=`（`2f529e73d720`），同步与异步两个节点一起；本模块第一个**改写别的组生成文本**的批次，故给 `zram_recompression`/`zram_async_recompress` 各加自身载荷探针（trap 5 解法）；companion v0.8.0 默认 `zram.recomp.max_pages=16384`

### Batch 23(v0.28.0,已落地)→ 详见 CHANGELOG.md#batch-23 — 修 CI 暴露的真问题：zram compressed-writeback 新增块放进 `CONFIG_ZRAM_WRITEBACK` 门内（配置关掉也能编译），并新增"配置门内符号引用"审计

### Batch 22(v0.27.0,已落地)→ 详见 CHANGELOG.md#batch-22 — PSI 内部同步收口：`TSK_ONCPU` 改为 state mask 的位（去掉 `NR_ONCPU` 计数与 `identical_state` 启发式），仍不引入 `psi_group::parent`

### Batch 21(v0.26.0,已落地)→ 详见 CHANGELOG.md#batch-21 — android14-6.1 的 per-cgroup PSI 开关（`cgroup.pressure`）：KMI 中性实现（cgroup `flags` 位承载状态，`struct psi_group`/`struct cgroup` 一字节不动），语义与上游逐条对齐；顺带补上「后置组改写前置组新增文本 → 前置组必须有探针」这条陷阱变体

### Batch 20(v0.25.0,已落地)→ 详见 CHANGELOG.md#batch-20 — 上游 5.15.y 剩余候选清账：`blk_mq_quiesced_elevator_switch`（`9646443f28f3`）与 `sched_steal_time_excess_drop`（`56135262c1f9`）落地，`64d9b734b6fe` 按 arm64 no-op 排除 —— 这条来源线至此无未结候选

### Batch 19(v0.24.0,已落地)→ 详见 CHANGELOG.md#batch-19 — 关闭 lts 行的两个降级组（kstack KABI 槽形态分支 + blk-mq suspend 的 already_present 探针），`KNOWN_DEBT` 清空：四档基线上不再有任何「已知降级」

### Batch 18(v0.23.0,已落地)→ 详见 CHANGELOG.md#batch-18 — zram writeback 的 Enforcing 策略缺口（companion 模块 sepolicy.rule）

### Batch 17(v0.22.0,已落地)→ 详见 CHANGELOG.md#batch-17 — zram writeback bio batching + compressed writeback（§9 在 Enforcing 下直接测到并发深度；**§10 记明本机 writeback 根本不会被触发**，这两个特性在这台设备上属于未被执行过的代码）

### Batch 16(v0.21.0,已落地)→ 详见 CHANGELOG.md#batch-16 — 空实现审计 + 清理

### Batch 15(v0.20.0,已落地)→ 详见 CHANGELOG.md#batch-15 — 撤销 ABK_ABI_PATCH_SUITE 红线 + 收编其优化特性

### Batch 14(v0.19.0,已落地)→ 详见 CHANGELOG.md#batch-14 — zram writeback 正确性补齐

### Batch 13(v0.18.0,已落地)→ 详见 CHANGELOG.md#batch-13 — `android_vh_customize_alloc_gfp` 挂点 + 高阶慢路径快速失败策略

### Batch 12(v0.15.0,已落地)→ 详见 CHANGELOG.md#batch-12 — 内核侧算法锁 + writeback 并存

### Batch 11(v0.14.0,已落地)→ 详见 CHANGELOG.md#batch-11 — 运行时伴随模块 + zram 算法策略

### Batch 9 候选（popsicle-w-oss 调研 + Batch 9-1 dynamic_readahead 已落地）

来源：`MiCode/Xiaomi_Kernel_OpenSource` 分支 `popsicle-w-oss`
（小米 17 系，Android W，`Makefile` = 6.11.0）。调研结论与逐项证据见
[`docs/survey_popsicle_w_611.md`](docs/survey_popsicle_w_611.md)，
diff 工件与源树元数据见 `research/popsicle_w_oss/`。本批次主体仍是调研登记；
**Batch 9-1 `dynamic_readahead_lowmem` 组已落地**（见下文进度块，代码已入
registry、三档锚点/幂等/回滚审计全绿、ABK CI 编译通过，
`GROUP_COUNTS` core 16→17，`module.conf` 已递增至 v0.11.0）。
其余候选项零落地。

要点（决定本线的可移植性结论）：

- 该分支是 bazel 增量树：tip 全树仅 2370 文件（parent 约 79k），
  `mm/` 只有 zsmalloc、`kernel/sched/` 只有 qcom `walt/` 模块，
  readahead / fair.c / cpufreq_schedutil.c / `fs/` 均不在库内。
- tip 文件语义比 parent 新（出现 6.12+ 主线形态的 bdev API、zsmalloc
  锁重构），说明小米导入基座晚于仓库 parent → 无法做干净的小米增量归因。
- zram 侧最大厂商增量 = Qualcomm **QPACE** 硬件压缩引擎接入
  （`CONFIG_QTI_PAGE_COMPRESSION_ENGINE` + `zram_comp` 线程），
  依赖 SoC 硬件；调度侧新增文件（smart_freq/pipeline/voter…）版权均为
  Qualcomm，属 WALT 套件。
- 与模块现状的交集：`zsmalloc_chain_size`、`zram_recompression`
  （多压缩 + TRACK_ENTRY_ACTIME）已在 Batch 4/6 落地。

- [x] `zram_writeback_limit_audit`（P3）— **Batch 14(v0.19.0) 已落地**（组名
  `zram_wb_limit_align`，原文见 CHANGELOG.md#batch-14）。完整证据、上游溯源与全部裁决见
  [`research/zram_writeback_plan.md`](research/zram_writeback_plan.md)，
  上游哈希复核结果见 `research/zram_wb_audit/verified_commits.tsv`。
- [x] `zram_recompress_max_pages`（P3）— **Batch 24(v0.29.0) 已落地**（组名同名，原文见
  CHANGELOG.md#batch-24 §3/§4，含「为什么它必须是注册在 `zram_recompression` 之后的独立组、
  以及两个前置组为什么各自要先加自身载荷探针」的 trap 4/5 依据）。上游锚点：
  `research/upstream-zram/zram_drv_master.c:2580` 解析 `max_pages`，
  而 `research/upstream-zram/zram_drv_linux-5.15.y.c` 与 android13-5.15 都没有。
- [x] QPACE / kcompressd 异步压缩：popsicle diff 已抽读完毕（异步骨架 =
  整 bio 提交 + ring + 完成回调，绑定 6.12 形态与 QTI 硬件）→ 选定
  **方案 A**：把同一套"kthread + 队列 + 完成回调"骨架嫁接到本模块已落地的
  `zram_recompress()` 重压缩路径，使其成为后台异步作业；见 **Batch 10-1**

  > **2026-09 更正（Batch 41）**：本条曾被读成"kcompressd 这条线已由 Batch 10-1
  > 接走"，那是不成立的判断，`kswapd 被压缩卡住`这一侧因此一直空着。三条理由：
  > ① popsicle 里那个 kcompressd 是 Qualcomm **QPACE 硬件引擎**版，需 SoC 硬件，
  > 本模块搬不了；② Batch 10-1 落的是"**已入库页的二次重压缩**"（省已用内存），
  > kcompressd 落的是"**首次换出时的压缩**"（省回收延迟 / 分配停顿），两者对象不同、
  > 不互相覆盖；③ 真正可用的上游件是 firelzrd 的
  > [kcompressd-unofficial](https://github.com/firelzrd/kcompressd-unofficial)
  > 0.5（Masahito Suzuki fork 自 MediaTek Qun-Wei Lin 的 Kcompressd），**只发行
  > 6.12.44 / 6.18 / 7.1-rc1 三个内核的 patch，没有 5.15 版**，所以必须重写载体。
  > 已按 Batch 41 落地（组名 `vm_kcompressd_swapout`，见 CHANGELOG.md#batch-41）。
- [x] MFZ 内存冻结 / 页面配额：MiCode 全仓 264 分支 + 厂商模块目录普查
  （dijun/violin 的 xiaomi-modules 全递归）= **零 freeze 载体**；5.15 kalama
  分支（fuxi/sheng 等）mm/freezer/zram 全部为 upstream 原样。媒体证据指向
  HyperOS"后台冻结"为用户态框架行为 → 内核侧无源可搬，已按 AOSP 官方
  冻结器链条（frozen cgroup + `memory.reclaim` 最大回收）自行定义语义，
  更名为通用名 **`cached_freeze_reclaim`**（C 前缀 `abk_cfr_`，节点前缀
  `cfr_`，范围：内核记账 + 守护进程；见 **Batch 10-3**）—— 已落地
- [x] dynamic_readahead：已落地 —— 见上方 **Batch 9-1 落地进度**
- [x] schedutil smart_freq / LRPB：walt 源码已抽读并落盘
  （`research/popsicle_w_oss/walt_extract/` + 报告 `walt_pelt_survey.md`）；
  结论：控制层子集可保留、信号层必须自造，GKI 侧有现成
  `android_vh_map_util_freq(_new)`/`android_vh_cpufreq_resolve_freq`/
  `android_vh_scheduler_tick` 等 hook 作策略挂点，**无 PELT 化先例需自行设计**
  —— 已按 GKI 策略模块落地，见 **Batch 10-2**

### Batch 9-1(v0.11.0,已落地)→ 详见 CHANGELOG.md#batch-9-1 — dynamic_readahead_lowmem

### Batch 10（三线调研 → 移植设计，进行中）

调研工件：popsicle walt 源码抽读件 `research/popsicle_w_oss/walt_extract/`
（smart_freq/pipeline/voter/cpufreq_walt）；LRPB/smart_freq PELT 化报告
`research/popsicle_w_oss/walt_pelt_survey.md`；QPACE 骨架
`research/popsicle_w_oss/zram_drv_tip_vs_parent.diff`；MFZ 全仓普查结论见上。

### Batch 10-1(v0.12.0,已落地)→ 详见 CHANGELOG.md#batch-10-1 — zram_async_recompress（方案 A）

### Batch 10-2(v0.12.0,已落地)→ 详见 CHANGELOG.md#batch-10-2 — schedutil smart_freq-PELT 策略层

### Batch 10-3(v0.12.0,已落地)→ 详见 CHANGELOG.md#batch-10-3 — cached_freeze_reclaim（通用名替代 MFZ）

### Batch 10-4(v0.13.0,已落地)→ 详见 CHANGELOG.md#batch-10-4 — 让已落地特性在真机上真正生效

### Batch 10-5(v0.17.0,已落地)→ 详见 CHANGELOG.md#batch-10-5 — smart-freq 与 FAS 的调频权收口

### Batch 10-6(v0.17.1,已落地)→ 详见 CHANGELOG.md#batch-10-6 — 超大核“不被调用”结案：上限持有者同时在决定放置（含交给用户在 Scene 侧的执行项与回归阈值）

### Batch 8(v0.10.1,已落地)→ 详见 CHANGELOG.md#batch-8 — page_alloc fallback + RCU NOCB

#### 延后项（原文见 CHANGELOG.md#batch-8）
- [x] `mglru_612_refresh`（P2，独立 MM 分支）→ **Batch 37 落地**（v0.39.0）；重新定性：
  不是 6.12，是 v6.14 的 7 补丁系列；落地 6 组，workingset protection 与
  PTE-mapped large folios 两条按用户决定放弃，见 CHANGELOG.md#batch-37
- [~] `large_folio_mthp_substrate`（P2，独立 MM/VFS 分支）— 完成 page cache、
  readahead、THP、rmap/migration 和 mapping order 基础设施后再接文件系统
- [~] `maple_tree_per_vma_lock`（P3，独立 MM 分支）— 高收益但涉及 VMA 生命周期、
  fault path 和 KABI，当前模块不做 bounded graft
- [~] `f2fs_readonly_large_folio` / `erofs_large_folio_zstd`（P2/P3，文件系统
  sibling suite，按镜像格式和 CPU 预算条件启用）

### Batch 7(v0.8.0,已落地)→ 详见 CHANGELOG.md#batch-7 — display 修复子模块 stable_display_fix

### Batch 6.1(v0.7.1,已落地)→ 详见 CHANGELOG.md#batch-6.1 — 修 Batch 6 的 MADV_COLLAPSE 半应用

### Batch 6(v0.7.0,已落地)→ 详见 CHANGELOG.md#batch-6 — 审查收口 + 6.1/6.6 三新组

### Batch 5(v0.6.0,已落地)→ 详见 CHANGELOG.md#batch-5 — 多 sublevel 兼容 167/.178/.194（含 `.211` 两条遗留阻塞，**已由 Batch 19(v0.24.0) 全部关闭**，原文见 CHANGELOG.md#batch-19）

### Batch 4(v0.5.0,已落地)→ 详见 CHANGELOG.md#batch-4 — android15-6.6 来源线

### Batch 3(v0.4.0,已落地)→ 详见 CHANGELOG.md#batch-3 — android14-6.1 来源线

### Batch 1(v0.1.0,已落地)→ 详见 CHANGELOG.md#batch-1

### Batch 2 候选（延后，见 survey 的 Deferred 节）

- [x] Gorman 深水区：ca8527f25736（AOSP 已自带拆分）→ c1b8856c5a7d → 17dedfd6de69 → 85f58ee33c6c → 4c4e238d3ada → 735457683e23 → `pagealloc_highatomic_reserve_semantics`（12 步，vendor CMA 块与 trace 保留）
- [x] d99f14f8b142（.212）sched/fair dst-group 统计跳过 → `sched_dst_group_allowed_stats`（AOSP fair.c 锚点无漂移）
- [x] 9646443f28f3（.209）blk-mq quiesced elevator 切换 → **Batch 20(v0.25.0) 已落地**
  （`blk_mq_quiesced_elevator_switch`；原「与 ABI 套件重叠」的延后理由自 Batch 15 起作废）
- [x] 56135262c1f9（.179）steal time 追赶封顶 → **Batch 20 已落地**
  （`sched_steal_time_excess_drop`；裸机上 static key 恒关故为构造性 no-op，KVM/AVF guest 内生效）
- [-] 64d9b734b6fe（.210）带宽比值 u64 化 → **排除**：commit 自己写明收益场景是 32 位构建，
  本模块只跑 arm64（LP64 下 `unsigned long` 即 64 位），三行改动不改变任何位宽 —— 见
  CHANGELOG.md#batch-20 §3

### 排除记录（不再重议）

- [-] **erofs 优化补丁 → zram 压缩性能：无桥**（Batch 40 调查的主要结论，后续若再被提议按此条驳回）。五条证据：① erofs 的解压实现全在 `fs/erofs/` 内（`decompressor.c` 的 `z_erofs_lz4_decompress()` → `LZ4_decompress_safe_partial()`，及 `decompressor_lzma.c`），而 zram 经 crypto 层（`drivers/block/zram/zcomp.c` 的 `crypto_alloc_comp()` → `crypto/lz4.c`，后者 `#include <linux/lz4.h>`），两者唯一真正共用的是 `lib/lz4`；② 上游 `lib/lz4` 在 `v5.15..v7.2` 只有 **6 个**提交、**零个性能优化** —— `f0ef073e213a`（宏搬移，提交信息明写 "No logic changes"）、`5f60d5f6bbc1`（treewide `asm/unaligned.h` → `linux/unaligned.h`）、`751884743025`（导出 `LZ4_resetStreamHC`）、`2d8867f3e083`（`LZ4_decompress_safe_forceExtDict()` 改 `static`，消 build warning）、`eafc0a02391b`（`LZ4_decompress_safe_partial()` 越界读安全修复，5.15.y 已带、且按政策安全修复出局）、`22c033989c3e`（头文件清理）。方法：`git.kernel.org` cgit 按 **tag 可达性**（`log/lib/lz4/?id=v5.15..v7.2`）逐页走完，不是 committer-date 窗口；③ **跨越方向是反的** —— `751884743025` 是 Sergey Senozhatsky 的 **zram 字典系列**（同系列 `eb826a01909a`「zram: recalculate zstd compression params once」是第 15 篇），`f0ef073e213a` 那次宏搬移才是 Gao Xiang 的 erofs 侧清理；即「是 zram 动了 `lib/lz4`，不是 erofs」；④ erofs 自身的「压缩优化」全是**读路径解压**（LZ4 预留页池、per-CPU 解压 kthread、compressed large folio、Zstd/DEFLATE 解压器支持 —— `7c35de4df105`/`ffa09b3bd024`），且 `EROFS_FS_PCPU_KTHREAD`/`_HIPRI` **ACK 5.15 早已自带**（真机均为 y）；⑤ 真机 `CONFIG_ZRAM_DEF_COMP="lz4kd"`（厂商编解码器，`CONFIG_CRYPTO_LZ4KD=y`）+ 二级 `zstd` —— 即便 `lib/lz4` 有优化，也落在「既不是主算法、也不是 lz4 二级」的位置。**顺带说明**：`lib/zstd` 的三次整库导入（v5.16 的 1.4.10、v6.4 的 1.5.2、v6.15 的 1.5.7）确实会惠及二级 zstd，但那是 ~40 文件的库替换 + `crypto/zstd.c` API 改写，属子系统重写，且与 erofs 无关；要做另立项目，不并入本批
- [-] `0f6273ab4637`（mainline「erofs: add a reserved buffer pool for lz4 decompression」，v6.10，Chunhai Guo/vivo，默认 `reserved_pages=0` 即**关闭**）：**不可移植（前提不存在）**。它的全部上下文是上游 v6.8 才有的**全局** `z_erofs_gbufpool`（`zutil.c` 的 `z_erofs_gbuf_init()`、`module_param_named(global_buffers, ...)`），而 android13-5.15 的 `fs/erofs/` 里 `gbuf` / `global_buffers` / `z_erofs_gbuf_init` / `z_erofs_gbufpool` **grep 全为 0**（四档 `internal.h`/`zdata.c`/`compress.h`/`pcpubuf.c` 逐文件核对）—— 5.15 是 **per-call 局部 pagepool**（`zdata.c` 的 `z_erofs_readpage()`/`z_erofs_readahead()` 各自 `struct page *pagepool = NULL;`，`erofs_allocpage()` 定义在 `fs/erofs/utils.c`）。硬移植要先补上游 v6.8 的全局缓冲池基底 ⇒ **前置链，不是单批 bounded graft**，同 `fb176750266a`（erofs file-backed mount）与 `9909b088b1f0` （zsmalloc `pool->lock`）的裁决形态。收益也只有相机冷启动平均 150 ms（上游口径），且默认关闭、要设 `erofs.reserved_pages` 才生效
- [-] erofs file-backed mount（mainline `fb176750266a`「erofs: add file-backed mount support」v6.12 + `6422cde1b0d5`「erofs: use buffered I/O for file-backed mounts by default」v6.13）：**排除（前提不存在）**。这两条只是该特性的**挂载管道**与**默认行为开关**，真正的数据通路夹在它们中间、本批未点名的两条里（`ce63cb62d794` + `283213718f5d` —— `fs/erofs/fileio.c` 正是它们新建的，而 `6422cde1b0d5` 改写的就是这个文件）。只落点名的两条，结果是**挂载能成功、而每个 inode 的数据都返回 `-EOPNOTSUPP`**：那是上游自己的中间态，代码里写着 `XXX: data I/Os will be implemented in the following patches`。那是桩，不是嫁接，所以排除的是整个特性。要在 android13-5.15 上真正跑起来，得先回移 5.15 → 6.12 的整段 erofs 演进（`erofs_buf`/`erofs_bread` 元数据层 —— 上游约 5.19 起就有、5.15 没有，且上游那些 hunk 的**上下文**本身就是它 → `fileio.c` 本身。注意别误读形态：file-backed mount 是**并列**加一套 `erofs_fileio_aops` 与无 bdev 提交路径，**不是取代 iomap** —— 上游 v6.12 乃至 v6.16 的 bdev 通路仍走 `erofs_read_folio()` → `iomap_read_folio(..., &erofs_iomap_ops)`；fscache/ondemand 也**不是**前置，上游把两者当互斥模式），属子系统重写而非单批 bounded graft。因此这不是「永远不做」，而是**要有一个前置批次**：
  `[~]` erofs 前置链（`erofs_buf`/`erofs_bread` metabuf 层 → 并列的 `erofs_fileio_aops` + 无 bdev
  提交路径，即 `fileio.c`）作为独立的多批项目推进，做完整链后才谈 `EROFS_FS_BACKED_BY_FILE`。
  fscache/ondemand **不在链上**（它与 fileio 是互斥模式，不是前置）。实测前提（167/178/194/216 **四条基线**的 `fs/erofs/` grep，四条 `internal.h` 同为 15955 字节且逐字节相同）：`erofs_is_fscache_mode` / `erofs_bread` / `erofs_buf` / `erofs_read_metabuf` / `devs->flatdev` / `s_fscache` / `packed_inode` / `erofs_pos` / `erofs_fill_from_devinfo` / `super_set_sysfs_name_generic` / `fs/erofs/fileio.c` —— **出现次数全部为 0**。ACK 的 5.15 erofs 是 iomap 时代：元数据由 `erofs_get_meta_page()` 直接读 `sb->s_bdev->bd_inode->i_mapping`（没有可指向文件 mapping 的间接层），数据由 `erofs_iomap_begin()` 把 `iomap->bdev = mdev.m_bdev` 交给 iomap（无 bdev 的映射无处提交），`struct erofs_device_info` 里是 `struct block_device *bdev` 而不是 `struct file *bdev_file`。因此本批**也不单独落** `fs/super.c` 的 `get_tree_bdev_flags()`（上游 `4021e685139d`）：它的唯一消费者就是 erofs，而 5.15 的 `get_tree_bdev()` 走 `blkdev_get_by_path()` → `lookup_bdev()`，对非块设备本来就以 `-ENOTBLK` 返回（实测：`lookup_bdev()` 里写着 `error = -ENOTBLK; if (!S_ISBLK(inode->i_mode)) goto out_path_put;`。**注意这仓的块设备代码在 `block/bdev.c`，不是上游的 `fs/block_dev.c`** —— 后者在本树里根本不存在，按上游路径去找会 404），该 helper 在上游只解决「误导性的 Can't lookup blockdev 打印」，在没有消费者的树里就是个死 helper。证据：`research/upstream-5.15.y/patches/fb176750266a.patch`、`6422cde1b0d5.patch`、`4021e685139d.patch`；守卫见 `tests/stable_5_15_test.py::test_batch35_fuse_prefault_out_of_write_path` 的
  「no group grafts erofs file-backed mounts」
- [-] `770c8d55c428`（mainline「lib/iov_iter: fix to increase non slab folio refcount」）：**不适用**。它修的是 `b9c0e49abfca`（"mm: decline to manipulate the refcount on a slab page"）引入的回归，而 5.15 的 `lib/iov_iter.c` 里 `page_folio()` 与 `folio_test_slab()` **一个都没有** —— 缺陷不存在，改也无处可改。
- [-] FUSE passthrough（mainline v6.9）：**按决定不做**。android13-5.15 已自带另一套实现，ioctl 编号是 `_IOW(229,126)`（上游是 `_IOW(229,1)` / `_IOW(229,2)`）；两者不冲突，但 MediaProvider 的 FuseDaemon 没有迁到上游 API，装了也没有调用者 ⇒ 等于往树里加第二份不可达实现，还多一份要维护的 KMI 面。本批次之后若有人提议（它为 FUSE 侧，与本批同域，最容易顺手带上），按此条驳回。

- [-] `9909b088b1f0` + `59e88952a827`（mainline「mm/zsmalloc: reduce lock contention in zs_free()」
  v6 的 patch 1/2）：**排除（前提不存在）**。两条的目标是把现代树的 `read_lock(&pool->lock)`
  读侧去掉——patch 1 把 size_class 索引编码进 obj，patch 2 据此在 64 位下不再取 `pool->lock`。
  而 android13-5.15 的 `mm/zsmalloc.c` **没有 `pool->lock`**：167/178/194/211/lts 五条基线
  整文件 grep 均为 **0**，`zs_free()` 走 `pin_tag(handle)` → `obj_to_location()` →
  `get_zspage_mapping()` → `pool->size_class[class_idx]`。三套锁设计必须分清，否则会把
  「更早、更细的设计」误读成「已经优化过」：5.15/5.10 = per-zspage `migrate_read_lock()`
  + pin bit（最细）；6.1/6.6 = 单把 `spin_lock(&pool->lock)` 管整条 free/alloc 路径（最粗）；
  2026 那棵现代树 = 第三种（`pool->lock` rwlock 读侧 + `class->lock`）。patch 1/2 优化的是
  **第三种**。硬移植 patch 1 还要动 handle 编码，而 5.15 的 obj bit 0 是 `HANDLE_PIN_BIT`
  （迁移路径 `trypin_tag()` 取到后才改写 PFN），等于零收益纯风险。Batch 33 只取 patch 3。
  证据：`research/zsmalloc_lockfree/*.patch` + 本节 §2 的逐符号核对
- [-] `7a1eb89f7918` + `d5ea5e5e50df`（mainline readahead 窗口系列「Reintroduce fix for
  improper RA window sizing」，v6.14，Jan Kara）：**排除（前提不存在）**。这两条针对的是
  5.18 readahead 重构之后的形态——patch 1 要删掉 `read_pages()` 里「回调没读满就缩窗」的
  `rac->ra->size -= nr`，patch 2 要修 `page_cache_ra_order()` 的 fallback 分支。而
  android13-5.15 的 `mm/readahead.c`：**`read_pages()` 里一处 `ra->size`/`async_size` 写入都没有**
  （167/178/194/216 四档 `grep` 均为 0），**整文件没有 `page_cache_ra_order()`**（该函数 5.18 才有）。
  5.15 的对应路径是 `page_cache_ra_unbounded()`，它自己就按
  `i = ractl->_index + ractl->_nr_pages - index - 1` 跳过已在页缓存里的页。两条都没有可改的文本，
  故不注册组
- [-] `0faa77afe72b`（mainline「filemap: optimize folio refount update in filemap_map_pages」，
  v6.18，Jinjiang Tu）：**排除（前提不存在）**。它省的是 `filemap_map_folio_range()` /
  `filemap_map_order0_folio()` 里「先 `folio_ref_add`」与 `filemap_map_pages()` 里
  「再 `folio_put`」那对重复更新。5.15 的 `filemap_map_pages()` 仍是单页 `head` /
  `first_map_page()` 形态，**没有那两个 helper**（四档 `grep` 均为 0），页引用由
  `next_uptodate_page()` 取走后直接转移给 PTE 映射（成功路径不 `put_page()`，失败路径才放），
  净引用本来就是 1。无载体，故不注册组
- [-] 4edae3ff6d4e mark_victim tracepoint：AOSP 2024-11 树已自带
- [-] `1119609dce0875`（ACK：「EEVDF scheduling fail → 取 leftmost」）：**已覆盖**。选择器的 `if (!best)` leftmost 回退早在 `scripts/batch15_perf_eevdf.py:1138`（效果等价于它的 hunk 1），hunk 2 依赖 5.15 没有的 `se->sched_delayed`，而它那条 `printk_deferred` 照抄会误报（本模块的 skip 判定在扫描**内**）；本次只补上缺的钉子。逐调用点核对与理由见 `docs/survey_eevdf_gap.md` §7.1
- [-] mm/kfence：5.15.y 无特性提交
- [-] timer_shutdown 全套 / NLM_F_BULK / PTP / netns defer free / dst 访问器改名 / hugetlb 系 / 纯重命名类：政策排除（见 survey）

### 6.1 来源线后续批次（backlog）

- [~] per-VMA locks（android14-6.1 全量移植；5.15 需 RCU VMA 生命周期 + fault 路径改造 + vma KABI 槽位，参照 rbtree 时代 RFC 设计）
  - **2026-09-14 可行性探针的三条结论与推荐推进方式已归档**（实测，Batch 21/22 后）：
    见 CHANGELOG.md#batch-22 §5。要点：**KMI 不是阻塞点**、**真正的工作量在写侧**
    （漏一处是静默的内存损坏，不是"降级"）、**6.1 的实现长在 maple tree 上不能直接搬**；
    建议先做**只读侧**，写侧 retouch 与新审计一起作为后续批次。
  - 结论：不是"能不能"的问题，而是**验证策略**的问题 —— 现有四道门禁里没有一道能证明
    "**没有漏掉写者**"，要先加一类新审计（枚举树里所有 VMA 变更点并与
    `vma_start_write()` 调用点做集合比对），属"多批次项目"，不是单批 bounded graft。
- [~] DAMON sysfs 控制面（实测需要 6.1 core 长大：`core.c` 27→46KB + sysfs
  约 10 万字节，不再是"中等体量"，价值一般）
- [x] per-cgroup PSI 开关（cgroup.pressure enable/disable）→ **Batch 21(v0.26.0) 已落地**
  （组名 `psi_cgroup_pressure_switch`）：卡点从来不是「cgroup KMI 红线」本身，而是
  **不能给 `struct psi_group` 加成员**（它内嵌在 `struct cgroup` 里），故用 cgroup 自己的
  `flags` 承载 `CGRP_PSI_DISABLED` 位，两个结构体一个字节不动。设计输入（Batch 20 后的
  探针结论）与落地时发现的 root/`psi_system` 面，见 CHANGELOG.md#batch-21 §1。
- [x] MADV_COLLAPSE（Batch 6 已落地，按 5.15 helper 重写，非 UAPI-only）
- [x] zram recompression（Batch 4 落地）+ zsmalloc chain-size（Batch 6 落地；
  6.2 来源、6.1.y 未收，来源线取 android15-6.6）
- [x] PSI 内部全量同步（NR_ONCPU 移除 / TSK_ONCPU 掩码 / 父链）→ **Batch 22(v0.27.0) 已落地**
  （组名 `psi_oncpu_state_mask`）：ONCPU 从"任务计数"改成 state mask 的一位，`NR_ONCPU` 与
  `tasks[]` 第 5 个计数一起消失，`identical_state` 启发式随之作废。**父链依旧不移植**
  （5.15 的 `iterate_groups()` 本来就是 cgroup 树走查）；6.1 同处的
  `lockdep_assert_rq_held()` **有意未移植** —— 三条设计点见 CHANGELOG.md#batch-22 §1-§3。

### 禁区清单（与 sibling 模块的硬边界）

**Batch 15 起 ABI 套件红线已撤销**（依据见 `docs/porting_policy.md` 的
"Suite absorption"）：套件的优化特性全部并入本模块，因此下面两条原红线作废。

- 本模块**自己**占用 `sched_entity` KABI 槽 1–4（EEVDF：
  `deadline`/`min_vruntime`/`vlag`/`slice`）与 `request_queue` 槽 1
  （`async_depth`）。槽 4 的归属改过两次：Batch 15 收编时认领、Batch 16 因「全树
  只写不读」退回 `ANDROID_KABI_RESERVE`、**Batch 28 重建 EEVDF 载荷后重新认领**
  （`se->slice` 有了真实读取点），于是保留槽用尽 —— 6.12+ 的
  `min_slice`/`max_slice`/`vprot`/`sched_delayed` 无槽可放，这是它们被记为
  「超出边界」的具体原因。同一构建**不得**再注入 ABK_ABI_PATCH_SUITE：套件无条件
  占 1–4，两个模块争同一槽位是 KMI 硬冲突，所以「本模块怎么用槽 4」都与共存无关。
- 原「不改写 ABI 套件硬失败组函数体」的限制作废：`alloc_pid()`、
  `pick_file()`/`__range_close()`、`select_idle_cpu()`、`pick_next_entity()`
  现在由本模块自己接管。
- ~~不在本模块内回滚/前向改写 `fs/f2fs`、`drivers/scsi/ufs`（F2FS 套件领地）~~
  **Batch 43 撤销**：两条均开放为合法 graft 目标。撤销的不是一条边界，而是把它
  换成了一条**硬顺序约束** —— 本模块必须排在 `ABK_F2FS_FIX_MODULE` 的 rollback
  之后注入（或干脆不同注该 suite），因为该 suite 的回滚是
  `git apply --reverse --check`（`android13-5.15-2024-11_r14` 的 patch context），
  本模块先改 f2fs/ufs/`block/` 的 F2FS 区域，它就反打不过。具体要求见
  `docs/porting_policy.md` "Footprint overlap"；截至 Batch 43 尚无组落在这两条
  路径上，因此这是已记录的约束而非当前故障。
- 不引入 .patch 载荷；全部嫁接保持 anchor 脚本形态
