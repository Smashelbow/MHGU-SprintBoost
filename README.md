# MHGU-SprintBoost

Monster Hunter Generations Ultimate / XX (MHGU) 1.4.0 的 Forge 插件：强化收刀奔跑与攀爬，并在 **Forge 菜单 → Plugin UI** 中提供动画速度滑块。

- 游戏：Monster Hunter GU / XX 1.4.0
- 运行环境：Android Recomp / PC Recomp（Forge 2.0.0 ABI）
- 插件显示名：`SprintBoost`
- Mod / 安装文件夹：`SprintBoost`
- 当前版本：**v1.0.0**

- 仓库：<https://github.com/Smashelbow/MHGU-SprintBoost>
- 最新 Release：<https://github.com/Smashelbow/MHGU-SprintBoost/releases/latest>

> 项目名：`MHGU-SprintBoost`（为了在 GitHub 上看出是 MHGU 的 mod）；插件名、mod 文件夹名、压缩包内目录仍是 `SprintBoost`。

## 功能

### 收刀奔跑（任务 / 村庄）

需要同时满足：

1. 在任务中或村庄中；
2. 处于收刀状态；
3. 按住 R 并推动左摇杆，进入正常收刀冲刺（任务 `0002:0002` / 村庄 `0002:03ea`）；
4. 在任务中时，同区域没有存活的大型怪物正在注意或已经仇恨你（脱战）。

效果：

- **代表性移速**：任务中奔跑位移为原来的 **2 倍**；村庄中为原来的 **1.5 倍**；
- **动画速度**：默认 **1.2 倍**，可在 Forge 菜单中调整（100%–200%，见下文）；
- **无限耐力**：加速奔跑期间，每帧被扣掉的耐力会立即补回；
- **坡度不额外加快动画**：上坡/下坡动画固定跟随平地动画目标，不再比平地快；
- **冲刺惯性链**：跨沙丘/台阶时的腾空 `0004:0000` / `0004:0003`、落地滑步 `0002:0015` / `0002:0016` / `0002:0017`、下台阶 `0001:0004` / `0002:000c` 会继承冲刺惯性；它们不是同一个动作，但接入同一条冲刺状态链。

其中：

- 沙丘顶部腾空 `0004:0000` / `0004:0003` 的水平位移固定为原来的 **约 1.67 倍**（5/3），只缩放 X/Z，Y 不变；
- 下台阶 `0001:0004` / `0002:000c` 单独处理，水平位移按与平地一致的 **2 倍**（任务中）缩放；
- 调整动画速度时，根位移补偿会自动重算，以上移速不受影响。

### 攀爬（仅任务、脱战）

- 普通上下爬、横爬、墙边/结束过渡：位移和动画均保持游戏原速；
- **B 上下攀爬跳跃**（真实跳跃段 `0001:002a` / `0001:002c`）：X/Y/Z 位移 **3 倍**，动画保持原速；
- 按 B 的短垂直爆发：在攀爬上下文中新按下 B 时触发 15 帧短爆发，这 15 帧内上下方向位移 ×3、横向不缩放；真正进入 `002a/002c` 时保持到跳跃段结束；
- 攀爬上下跳不要求按住 R，也不检查收刀状态；
- 攀爬上下文期间耐力不下降（独立基线回补），不按 R、不按 B 也有效。

### 什么时候不生效

- 只推左摇杆、不按 R：只是普通走路；
- 收刀但按住 R 不推方向：没有进入奔跑动作；
- 拔刀状态：奔跑不触发；
- 同区域存活的大型怪物注意计量 > 0 或仇恨值 > 0：奔跑/攀爬加速和攀爬耐力回补立即停止（小怪、其他区域、已死亡/尸体不触发关闭）；
- 攀爬增强只要求任务中 + 脱战，不检查 R 和收刀；
- 菜单、过场等既非任务也非村庄的场景：不触发；村庄只触发奔跑，不触发攀爬增强；
- 离开冲刺惯性链（翻滚、拔刀、攻击、受击、硬直、长时间停步）或松开 R：立即恢复原速。

> 排障提示：在有大型怪的地图里测试时，`diag` 若显示 `active=0 (large monster noticing/aggro)` 说明怪物正在注意/仇恨你，此时任何冲刺/腾空/下台阶增强都不会生效；需要等脱战（`large=0` 或 `notice/aggro=0`）后再测。

## Forge 菜单：自己调整动画速度

1. 打开 **Forge 窗口**：
   - PC Recomp：按 `Insert`；
   - Android Recomp：从游戏设置菜单的 Mods 页打开 Forge 入口。
2. 展开 **Plugin UI**（插件 UI）。
3. 找到 **SprintBoost - animation speed**，拖动 **Animation speed** 滑块：
   - 显示单位是百分比：`100%` = 游戏原速，`120%` = 1.2 倍（默认）；
   - 范围 `100%`–`200%`，步进 1%；
   - 拖动立即生效，不用重启（下一帧起重新设置两路动画速率）；
   - 只改动画速度，不改任务 2 倍 / 村庄 1.5 倍 / 下台阶 2 倍 / 沙丘约 1.67 倍等任何移速。
4. 每次调整会写入日志：
   ```text
   [sprint-boost] animation speed set to 140% (x1.40)
   ```

**注意：滑块设置只在本次运行内有效。** 完全退出游戏再重启后会恢复默认 120%。  
原因：本插件面向的 Forge 2.0.0 port 没有通用的插件配置存储 API，端口导出的 `forge_fs_*` 只有读取/文件存在性查询；为避免写坏游戏存档，本版不自行写文件持久化。默认值在源码 `ANIMATION_PERCENT_DEFAULT` 中（当前 120）。

## 安装

1. 从 GitHub **Releases** 下载 `SprintBoost.zip`（或者自行用 `build.py` 构建）。
2. 如果装过旧版，先删除游戏 `mods` 目录里的 `SprintX5`（以及短暂用过的 `SprintX2`）文件夹。
3. 解压 `SprintBoost.zip` 到游戏的 `mods` 目录，确保结构为：
   ```text
   mods/SprintBoost/说明.txt
   mods/SprintBoost/romfs/nativeNX/plugins/sprint_boost.nro
   ```
   Android 常见路径：`/storage/emulated/0/gu/mods/SprintBoost`。也可以把仓库根目录作为 mod 文件夹使用（含 `romfs/`、`src/` 等，游戏只读 `romfs`）。
4. 编辑 `mods/load_order.txt`：把旧的 `SprintX5` / `SprintX2` 改成 **`SprintBoost`**（没有的话在末尾单独加一行）。load order 里不要同时放会覆盖奔跑速率/耐力的旧 mod。
5. **完全退出游戏再重启**。插件在 Android 上不支持热重载，覆盖 NRO 后必须重新启动进程。

本 mod 不需要 Forge 本体；Recomp 会自己加载 `romfs/nativeNX/plugins/*.nro`。

## 实机快速确认

在游戏目录的 log 里搜索 `sprint-boost`，应看到类似：

```text
[sprint-boost] armed: will install rate0 main+0x53a0f8 + rate1 main+0x53a154 + motion main+0x954a68 hooks after entering quest/village; move x2.0, village x1.5, animation x1.2, climbjump x3.0
[sprint-boost] control loop running (forge_onUpdate reached)
[sprint-boost] installed for quest/village: rate0 main+0x53a0f8 orig 0x..., rate1 main+0x53a154 orig 0x..., motion main+0x954a68 orig 0x..., move x2.0, village x1.5, animation x1.2, climbjump x3.0
[sprint-boost] ON: hunter=... slot=... action=0002:0002 area=... large_monsters=... -> move x2.0, animation x1.2, stamina free
[sprint-boost] diag: hunter=... slot=... mode=... local_flag=... drawn=... action=... R=... large=... aware_id=... aggro=... notice=... -> active=1 (active) jump=0 climbboost=0
[sprint-boost] trace: action=0002:0002 base0=... ... motions=... m0=4 m1=... pos=x,y,z
```

村庄中按 R 奔跑应对应 `action=0002:03ea ... -> move x1.5, animation x1.2, stamina free`。

`diag` 每约 5 秒打印一次，列出本地槽位、模式、收刀值、动作号、R 状态、怪物判定、当前是否生效（active）以及原因；`m1=90` 是上坡修正动画层、`m1=91` 是下坡修正动画层。`trace` 在坡道/地面冲刺生效时每约 0.5 秒打印当前动画槽位速率和位置，用于排查。

## 从源码构建 / 测试

需要 Python 3、`zig`（推荐，需支持 `arm-freestanding-eabihf`）或 `arm-none-eabi-gcc`。本插件必须使用 **hard-float ABI**（游戏 `SetMotionRate` 的浮点参数在 s0），不能改成 softfp。

```bash
# 构建：生成 build/sprint_boost.elf、build/sprint_boost.nro，并写入仓库内 romfs 的插件 NRO
python build.py

# 离线模拟测试（Unicorn + Keystone；会在 build/ 下读取 ELF）
pip install -r requirements-dev.txt
python test_emulation.py
```

- 如果 `zig` 不在 PATH，可以设置环境变量 `ZIG=<zig.exe 路径>`，或设置 `ARM_CC=<arm-none-eabi-gcc 路径>`。
- 从源码构建出的 NRO 与 Release 中的 `sprint_boost.nro` SHA-256 相同：`a235738e37e355c656427b996d85e261d08628beb80abf01115691d065dbb282`（20,480 字节）。
- 当前离线测试：**164/164 通过**。测试覆盖三组：基础倍率（平地/上坡/下坡/腾空/落地/下台阶/村庄）、攀爬（普通/横爬/B 跳跃/短爆发/耐力/门控）、Forge 菜单（`igSliderInt` 范围/默认值/修改后动画目标与总移速补偿）。
- 本仓库的原版工作区版本使用同样的源码和构建参数；发布副本只调整了路径与测试依赖的写法，NRO 哈希保持一致。

## 仓库结构

```text
MHGU-SprintBoost/
├─ README.md
├─ LICENSE                (MIT)
├─ .gitignore
├─ build.py               (自包含构建脚本)
├─ test_emulation.py      (164 项离线测试)
├─ requirements-dev.txt   (keystone-engine, unicorn)
├─ src/
│  ├─ sprint_boost.c
│  ├─ nro_start.S
│  ├─ nro.ld
│  └─ exports.map
└─ romfs/nativeNX/plugins/sprint_boost.nro
```

发布版 zip 结构：

```text
SprintBoost/
├─ 说明.txt
└─ romfs/nativeNX/plugins/sprint_boost.nro
```

## 验证 / 已知限制

- 适配 MHGU / XX 1.4.0 与 Forge 2.0.0 ABI；其他游戏版本/其他 Forge 版本未验证。
- 只处理本地猎人（`sGameControl + 0x30` 取本地槽位）。
- 任务与村庄的奔跑强化依赖动作号：任务 `0002:0002`、村庄 `0002:03ea`；不同版本/构建若动作号不同需要重新确认。
- 为防读档卡死，插件启动时不安装钩子，只在 `forge_onUpdate` 找到真实本地任务/村庄猎人后才安装三个钩子。
- Forge 菜单滑块是**会话内设置**，重启恢复默认 120%；见上文原因与说明。
- 菜单标签是英文（`SprintBoost - animation speed` / `Animation speed`），因为 Forge 的 ImGui 字体不含中文；滑块显示为百分比，`120%` 即 1.2 倍。
- 本仓库不包含游戏本体、ROM、密钥、NSO 或任何 Capcom 的素材/数据文件。

## 许可

代码以 **MIT License** 发布，见 `LICENSE`。  
Monster Hunter / 怪物猎人系列及相关素材版权归 Capcom 所有；本仓库只是 Forge 插件，不分发游戏文件，也不包含任何 Capcom 素材。

## English summary

**MHGU-SprintBoost** is a Forge plugin for Monster Hunter Generations Ultimate / XX 1.4.0 on Android / PC Recomp (Forge 2.0.0 ABI). It boosts sheathed sprinting (2x movement in quests, 1.5x in villages, infinite stamina, no extra slope animation speed-up) and vertical climbing jumps (3x displacement, original animation speed). The animation speed multiplier (default 1.2x) is exposed as an **Animation speed** slider (100%–200%) in Forge's **Plugin UI** panel. The slider is session-only and resets to 120% on restart; movement speeds are unaffected by the slider. This repository contains source, build script, offline tests, and the built NRO. No game files are included. MIT-licensed code; Monster Hunter assets belong to Capcom.
