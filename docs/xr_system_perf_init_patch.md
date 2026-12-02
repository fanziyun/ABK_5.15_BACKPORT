# `system_perf_init` 安全接入补丁说明

当前 ROM 的 `/system_ext/xbin/system_perf_init` 已经识别 `/sys/block/zram0/zgroup_enable`，并在 XR 路径上写 `/dev/memcg/memory.xswapd.umrenable`。它仍使用裸块 + FIEMAP ioctl 设置 backing；该协议不保留文件 inode，不能直接接受。

## 推荐接入方式

在 ROM 源码的 `system_perf_init` backing provisioning 分支中，用 [XR controller](../tools/xr_zram_controller.sh) 替换原有 FIEMAP/裸块映射。controller 复用 [XR provisioning helper](../tools/xr_zram_provision.sh)，执行以下顺序：

1. 创建 root:root 0700 私有目录中的 unlinked 普通文件。
2. 校验 `extm_data_file` SELinux 标签。
3. 绑定专用 loop，删除文件路径，pin 住 loop 映射。
4. 写 `backing_dev`，再写 `zgroup_enable=1`。
5. 设置 `disksize`、`mkswap`、`swapon`。
6. 写 `memory.xswapd.umrenable=1`。

调用示例：

```sh
/system_ext/bin/xr_zram_controller.sh \
    zram0 /data/extm/configured_file 6144 15360
```

参数依次为 zram 设备、原厂配置路径、backing MiB、zram MiB。示例为 6 GiB backing 和 15 GiB zram；ROM 配置若使用 KiB 或字节，须先换算为 MiB。配置文件只作为策略输入，controller 不修改原厂 `/data/extm` 权限。ROM 安装 controller 与 provisioning helper 时应设置为 `0755`，因为 controller 要求 helper 可执行。

## 失败与回退

- provisioning 失败：helper 发布同 boot_id 的 `fallback`，ROM 可走 RAM-only。
- `disksize`、`mkswap` 或 `swapon` 失败：controller 先 swapoff（如需要），reset zram，确认 `backing_dev=none`、`zgroup_enable=0` 后发布 `fallback`。helper 已设置 autoclear，最后一个引用释放时 loop 自动解绑；controller 不重复 detach。
- reset 未完成：返回状态 2，保留 loop 绑定，明确禁止 RAM-only 回退。
- 不允许第二个 daemon 在 zram0 已启用后抢占或重配。

## 二进制样本已确认的行为

- `access("/sys/block/zram0/zgroup_enable", F_OK)` 决定是否进入 XR 路径。
- `persist.sys.umms=true` 是二进制实际读取的 UMMS 总开关；只设 `persist.sys.umms.v2=true` 不足以进入该路径。
- XR 路径会写 `/dev/memcg/memory.xswapd.umrenable`。
- 原厂 ioctl 请求为 `0x40a05c01` / `0xc0a05c02`，参数来自 `FS_IOC_FIEMAP`。
- 当前样本是 stripped AArch64 PIE；没有 ROM 源码时不做二进制硬补丁，也不通过 LD_PRELOAD 拦截 init 服务。

## 当前 blocker

本仓库未包含 ROM `system_perf_init` 源码，因此只能交付 controller、测试和补丁说明，不能宣称原厂自动初始化已经接通。实际合入需要 ROM 测试包提供上述调用点或等效的唯一初始化入口。
