# HyperOS dynamic_readahead：构建与接口

`SAIL_515_DYNAMIC_READAHEAD=n|m|y` 是 core `after_patch` 的构建选项，默认 `y` 把同一份源码内置并建立与原厂同名的参数命名空间；`m` 只用于已配对内核的测试 `.ko`，`n` 只作诊断关闭。三个已有的 Android vendor hook 在所有档位保留，不引入 large-folio 的空钩子。移植范围与依据见 [Batch 81](../CHANGELOG.md#batch-81)。

| `/sys/module/dynamic_readahead/parameters/` | 权限及所有者 | 行为 |
|---|---|---|
| `enable` | `0600`，默认 `Y`；KSU 的 `readahead.dynamic_readahead` 保持设定值 | 只控制两个低内存文件预读回调。晚加载测试模块后，伴生 supervisor 在下一轮读回并纠正；不依赖 zram 重压缩。 |
| `fault_around` | `0660`；原厂 `init.rc` 的 `on boot` 尝试将组设为 `system`。ROM 策略必须允许该操作和 `system_server` 写入。 | 单次写入一个十进制 UID，写 `0` 清表；`1..9999` 拒绝为 `EINVAL`，`uid % 10000 >= 512` 为 `ENOSPC`。读回每行一个 `10000 + 位索引`，空表零字节。系统 UID `<10000` 的否决不受 `enable` 影响。 |

Batch 9-1、Batch 74 和各自旧节点已被替换；旧 `fault_around.*` 伴生配置不再生效。用干净的源树重新注入，不把新旧内容叠加。Batch 73 的匿名页换入窗口和配置保留，不依赖新模块。框架的 `DisableFaultAroundPolicy` 查 `fault_around` 的存在性，找不到会自行禁用；没有已验证的 Android 属性可以取代这个探测。启用预读不能强制 ROM 下发 UID 策略。

## 内置发布与外置测试

- 发布档 `y` 由 CNB 从干净源码重新构建，检查最终 `CONFIG_SAIL_DYNAMIC_READAHEAD=y`，不要复用已打补丁的源码树快照。
- 内置模块的原厂参数和 vendor hook 在内核启动时就绪，早于 `on boot` 权限设置和框架探测，不需要 `Module.symvers` 或外置模块签名。
- 若仍要临时验证 `m` 档，必须从同一次完整构建留存完整 Kbuild 输出、`.config`、`Module.symvers`、生成头、工具链和签名链；仅有相同 `uname -r` 或 `modules_prepare` 不能证明 CRC、CFI、签名和 KMI 兼容。CNB 5.15 流水线默认不把这些作为产物发布，测试任务需单独收集，本地只重建 `.ko`。

真机验收：确认旧 `/sys/module/readahead/parameters/dynamic_readahead` 不再存在，新 `/sys/module/dynamic_readahead/parameters/enable` 为 `Y`；在 SELinux enforcing 下由真实 `system_server` 完成清零/逐 UID 写入，并观察对应 UID 的实际效果。root 手写节点只能验内核 ABI，不能算用户态接通。旧启动镜像应始终可恢复。

## ROM 权限接入

内置 `y` 档已证实原厂 `DisableFaultAroundPolicy` 会在启动时读取本地 `1817` 包名输入。未改权限的开机测试中，节点标签是通用 `sysfs`，`init.rc:1542` 的 `chown root system` 被 SELinux 拒绝，节点留在 `root:root 0660`，随后 `system_server` 的 `open` 返回 `EACCES`。本机原厂云控库没有 `DisableScenarioCode`，这是独立于权限的另一项限制。

[ROM 专用策略片段](dynamic_readahead_fault_around.cil) 只给该文件设置专用 `genfscon`，允许 `init` 查询/设置属性和 `system_server` 查询/打开/写入。它不授权写通用 `sysfs`，不改 `enable`，不由伴生模块代写 UID。将它合入匹配 ROM 的私有 SELinux 策略，由 ROM 构建链生成配套的分区策略和预编译策略；不能仅改拆分 CIL 而继续复用过时的预编译策略，也不把此片段放进 KSU 的运行时规则文件。

伴生模块 v0.26.2 默认启用节点权限修复。`readahead.fault_around_permissions=1` 只在 HyperOS 的内置 `CONFIG_SAIL_DYNAMIC_READAHEAD=y` 档运行；显式 `0` 关闭。`post-fs-data` 在框架初始化前加载独立的 KernelSU 规则，把单个节点标成专用类型并核对 `root:system 0660`。它保留 ROM 已设置的其他专用标签；规则加载、重标记或设置属组失败时停止，不放宽通用 `sysfs`，也不写 UID。切回 `0` 后重启可撤掉启动时的临时权限修复；更新伴生 ZIP 会保留已有的显式 `0` 或 `1`。实际 ROM 的运行时重标记能力仍需实机确认。

部署后保持 Enforcing，检查 `fault_around` 是 `root:system 0660` 且具有专用标签，`enable` 权限不变。再以合规的本地包名启动一次，用同一条测试核对原厂 `Wrote 1/1`、MIRIM 的 `AppliedUids` 和内核读回；恢复空测试配置。不以 root 手写或仅看到节点作为通过。

## 验证结果与边界

- `.226` 的 1730 项仓库检查、六项针对性测试、step/implementation 审计和 `n/m/y` 重复注入及回滚通过。配置门测试以真机运行内核的 `.config` 对照固定参考树的 graft，也通过。C 桩覆盖三个注册失败位点、逆序撤销与同步、512 项 UID 名单、预读窗口以及水位刷新与 jiffies 回绕。
- 运行中的内核确认 `CONFIG_SAIL_DYNAMIC_READAHEAD=y`、`enable=Y`，两个旧接口缺失；`fault_around` 成功读回，证明三个钩子已注册。真机 [单次缺页探针](../tests/dynamic_readahead_device_test.c) 使用热缓存的 256 KiB 测试文件，并只读进程自己的 `pagemap`。名单为空时四轮交错测试都观察到 UID 0 只映射 1 页、未入名单的普通 UID 映射 16 页。该差异验证系统 UID 的 `fault_around` 否决行为，不等同于实机低内存缩窗测试或跑分收益。
- 验证内置驱动时，伴生 v0.26.1 的权限实验开关仍为 `0`，`fault_around` 留在通用 `sysfs`、`root:root 0660`。这不是重标记失败：启动脚本没有执行这一步。原厂 `system_server` 在 Enforcing 下写入本地测试名单并改变对应 UID 的缺页映射，尚未验收。
