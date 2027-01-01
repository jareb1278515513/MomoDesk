# MomoDesk · 默默桌宠

把 Codex 的工作状态放到桌角。用一根 USB-C 数据线连接 Mac 和 **微雪 ESP32-S3-LCD-1.3-B**，让像素橘猫或电子表情告诉你，哪些任务还在跑，什么时候该回到电脑前。

<p align="center">
  <img src="images/desk.gif" width="752" alt="开发板上的三种状态，橘猫正在敲键盘、电子表情等待确认、橘猫举爪庆祝五项任务完成">
</p>

一批任务里，哪怕只剩一项需要你回答，桌宠也会优先显示黄色的 **等待确认**。看上图中间那块屏幕，顶部的绿色三角、黄色问号和蓝色对勾分别代表 **2 项运行中、1 项等待、2 项已完成**。底部的 `T2 API` 可以帮你在 Mac 上找到对应任务。

[硬件要求](#硬件要求) · [界面预览](#界面预览) · [快速体验](#快速体验) · [连接开发板](#连接开发板) · [接入 Codex](#接入-codex) · [常见问题](#常见问题)

## 硬件要求

目前仅在 **[微雪 Waveshare ESP32-S3-LCD-1.3-B](https://docs.waveshare.net/ESP32-S3-LCD-1.3/)** 上完成真机验证。选购时请核对型号末尾的 **B**，对应带外壳、无棱镜版。

| 部件 | 已验证的配置 |
| --- | --- |
| 显示屏 | 1.3 英寸，240 × 240，ST7789V2，SPI |
| 存储 | 16 MB Flash，8 MB PSRAM |
| 连接 | USB Type-C 数据线供电与通信，115200 波特。助手仅列出 `1a86:55d3` 串口，配对需要 USB 序列号 |
| 电脑 | Apple 芯片 Mac，打包应用最低系统版本为 macOS 13 |
| 开发环境 | Mac 端使用 Python 3.11 和 uv，固件使用 C++ 和 Arduino 框架 |

其他 ESP32-S3 开发板、同系列裸板和棱镜版均未验证。移植前请核对屏幕方向、引脚、背光、RGB 灯、串口识别和分区布局。

## 界面预览

<table>
  <tr>
    <th>Mac 菜单栏</th>
    <th>开发板 · 性能模式</th>
  </tr>
  <tr>
    <td align="center" width="50%"><img src="images/menu.png" width="310" alt="Mac 菜单显示任务统计、CPU、内存、电量、形象、亮度和设备连接"></td>
    <td align="center" width="50%"><img src="images/performance.png" width="240" alt="开发板性能页显示 CPU 趋势、内存 12.2/16 GiB、电量 78% 和正在工作的橘猫"></td>
  </tr>
  <tr>
    <td>点菜单栏的橘猫查看任务列表，切换形象、调节亮度或单独关闭 RGB 提醒灯。</td>
    <td>查看近一分钟的 CPU 趋势、内存用量和电池状态。屏幕底部仍保留当前任务状态。</td>
  </tr>
</table>

**智能模式**在工作时显示桌宠，空闲时默认每 10 秒轮播有数据的页面。也可以固定显示桌宠或 Mac 性能。等待确认和未查看的异常会临时切回任务页，处理后恢复原来的显示模式。

### 在 Mac 上找到需要处理的对话

<p align="center">
  <img src="images/tasks.png" width="752" alt="终端任务列表，T2 对应 C2 对话和 API 项目，正在等待回答，Web 和 Docs 仍在运行，Tests 和 Build 已完成">
</p>

- `›` 指向桌宠当前显示的任务。上例中，T2 来自 API 项目，详情为「回答」。回到 Codex，找到这个项目中等待回复的选项卡即可。
- `T` 表示任务轮次，`C` 用来区分同一项目的多个对话。两者都是助手临时分配的编号，重启后会重新编号。
- **等待确认 → 未查看的异常 → 正在工作 → 最近结果** 是主画面的显示顺序。部分任务完成只更新计数，不会盖住等待提醒。
- 最后一项正常结束后，「本轮完成」默认保留 **2 分钟**，随后进入「休息一下」。新任务会立即取代完成提示。

以上预览使用示例数据。小屏动图和性能页由[固件绘制代码](firmware/MomoDesk/display.h)生成，电脑端展示 [AppKit 菜单](host/src/momodesk/menu.py)和[终端任务列表](host/src/momodesk/dashboard.py)的输出。

## 快速体验

在仓库根目录运行。只需安装 [uv](https://docs.astral.sh/uv/)，以下演示无需开发板、Codex 账号或 Hooks。

```bash
uv sync --project host --locked
uv run --project host momodesk multi
```

终端会用 38 秒演示五项并发任务，包括两项等待、分批完成和依次解除等待。想检查串口协议或换肤，可将示例事件回放到虚拟设备。

```bash
uv run --project host momodesk demo --transport memory --pet cat
uv run --project host momodesk demo --transport pty --pet neon --replay host/tests/two_tasks.jsonl
```

### 启动 Mac 菜单栏

```bash
uv run --project host momodesk menu
```

点击屏幕顶部的橘猫图标。没有主窗口。仅查看 CPU、内存和电量时，无需配置 Codex 或授予辅助功能权限。应用数字角标默认关闭。

<details>
<summary>构建可双击启动的 MomoDesk.app</summary>

先退出正在运行的助手。在 macOS 上执行以下命令，构建应用和拖放安装镜像。

```bash
bash tools/build_app.sh
uv run --project host --locked --group build python tools/package_dmg.py
```

应用构建在 `host/dist/MomoDesk.app`，安装包统一输出到仓库的 `release/` 目录。双击 DMG，把左侧的 MomoDesk 拖到右侧的「应用程序」，复制完成后弹出镜像，再从「应用程序」打开。

如需 ZIP，可另运行 `bash tools/package_app.sh`。两个脚本都会保留已有同名文件，成功打包后输出 SHA-256。两种格式使用同一份本地临时签名应用，未做 Apple 公证。

应用会记住设备配对、显示模式、形象、亮度和提醒时长。登录时打开需自行开启。卸载前关闭该选项，退出应用，再移到废纸篓。需要重置偏好时，在退出后移走 `~/Library/Application Support/MomoDesk/preferences.json`。Codex Hooks 需单独撤销。

</details>

## 连接开发板

**已装好 MomoDesk 固件**时，用数据线连接开发板，在「设备与连接」里选择已核实的串口。收到匹配的板端回报后，菜单会显示「已连接」。拔插或睡眠唤醒后，助手会重新查找已配对的原板。

<details>
<summary>新开发板的固件编译与备份</summary>

已验证 Arduino CLI 1.3.1 和 Arduino-ESP32 2.0.12。将 Arduino CLI 可执行文件放在 `.runtime/tools/arduino-cli`。脚本会把依赖安装到项目隔离目录，使用仓库自带的字形和动画资源。

```bash
bash tools/firmware.sh install
bash tools/firmware.sh test
bash tools/firmware.sh build
uv run --project host momodesk ports
```

编译产物在 `.runtime/build/`。以上命令不会烧录。首次写入前，退出占用串口的程序，确认板型、端口和 16 MiB Flash 容量。下方只读备份会复位设备，请先替换端口占位符。

```bash
PORT=/dev/cu.usbmodemXXXX
uv run --no-project --python 3.11.14 --with esptool==5.1.0 python tools/backup.py --port "$PORT" --name factory1
```

检查整片校验和备份回读结果。备份可能含私人数据，请保留在本机。烧录会覆盖板上程序，需根据实际分区表和本次编译生成的烧录参数操作。不要将单个应用镜像当作整片固件写入。

</details>

<details>
<summary>通过命令行测试已烧录设备</summary>

菜单栏助手和命令行不能同时占用同一串口。先退出旧观察器，运行 `ports`，再将占位符替换为确认过的端口。

```bash
uv run --project host momodesk ports
PORT=/dev/cu.usbmodemXXXX
uv run --project host momodesk show --port "$PORT" --pet cat --seconds 76
```

演示会换肤并刻意停发 12 秒，用于检查断连和恢复。只想常驻显示系统性能，可运行 `uv run --project host momodesk live --source mac --port "$PORT"`。按 Ctrl+C 退出。

</details>

## 接入 Codex

桌面端可通过只读 Hooks 观察新轮次、并发任务和选项问答。打开「设置 → 本机终态核验与接续」后，助手会查询本机 App Server 的轮次元数据，核实结束状态，并在后续模型请求到来时尝试接续任务。

| 事件来源 | 能确认什么 |
| --- | --- |
| 桌面端选项卡 | 已实测等待和回答后恢复。需要问答工具事件，普通文字提问无法识别 |
| 命令审批 | 已在受控 CLI 环境验证等待与撤销。桌面端能否显示取决于本机服务提供的等待标志，仅收到 `PermissionRequest` 不足以判定 |
| 轮次结束 | 普通 `Stop` 不代表成功。核验不到明确结果时保留未知，主动停止不计入完成 |
| CLI 单次任务 | `live --source exec` 可从标准输入接收 `codex exec --json` 的轮次事件，仅覆盖该次调用 |

### 只读 Hooks 的安装与撤销

1. 先查看[配置模板](host/examples/hooks.json)和[处理脚本](host/src/momodesk/hook.py)。以下命令仅预览展开本机路径后的配置。

   ```bash
   uv run --project host python tools/hooks_config.py
   ```

2. 确认要对当前用户的所有项目启用后，执行 `uv run --project host python tools/hooks_config.py --install`。工具仅新建默认位置的 `~/.codex/hooks.json`。已有配置时会拒绝覆盖，请先备份，再合并缺少的事件组。
3. 在 Codex 的 Hooks 设置中自行审阅并信任这七项。用 `uv run --project host momodesk doctor --codex` 核对，启动菜单栏助手后发起一轮新对话。
4. 要停用，可在 Codex 中禁用对应命令。要撤销，可执行 `uv run --project host python tools/hooks_config.py --remove`。若配置已混合其他内容，请手动移除 MomoDesk 条目，保留其他配置。

即使安装了打包版，Hooks 仍会调用仓库中的 Python 环境和脚本。移动或删除项目目录前，请先撤销相关 Hooks。

**隐私边界**　助手不替用户回答、批准或拒绝请求。默认传递事件类型、关联号摘要和可选项目简称。启用核验后，会话 ID 仅经当前用户私有套接字传递并在内存中使用。提示词、命令、回答、完整目录和真实会话 ID 不发往开发板。

## 常见问题

**如何在终端查看多任务列表？** 退出菜单栏助手后执行以下命令。省略端口只在 Mac 上显示，追加 `--port "$PORT"` 可同步到已确认的设备。

```bash
uv run --project host momodesk live --source hooks --verify --recover
```

**项目简称为什么是空的？** 只有匹配了目录规则的任务才显示简称。用 `uv run --project host momodesk project . --set Web` 为当前仓库设置简称，对后续新轮次生效。用 `--remove` 删除该映射。

**「状态未知」和「连接中断」有什么区别？** 前者表示暂时缺少可靠的任务证据，性能页仍可使用。后者表示开发板仍有供电，但已连续 10 秒未收到有效快照。检查数据线、设备配对和串口占用。

**唤醒或重启后会恢复等待吗？** 同一助手进程会在休眠和拔插后保留尚未回答的卡片。退出应用或切换采集来源会重建任务列表，旧卡片不一定再次产生事件。

## 测试与源码

```bash
uv run --project host --locked pytest -q host/tests tools
bash tools/firmware.sh test
```

固件测试需要先安装上文的 Arduino 依赖。可从 [Mac 助手](host/src/momodesk/)、[ESP32 固件](firmware/MomoDesk/)、[协议样例](protocol/snapshots.jsonl)和[测试工具](tools/)查看实现。

感谢 Tibo 在圣诞节至元旦期间每日提供的额度充值，这个“玩具”由此产生！
