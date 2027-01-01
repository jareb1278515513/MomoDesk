<h1 align="center">MomoDesk · 默默桌宠</h1>

<p align="center">一只放在桌角的像素橘猫，帮你留意 Codex 进度和 Mac 性能。</p>

<p align="center">
  <a href="https://github.com/jareb1278515513/MomoDesk/releases/tag/v0.1.0"><img src="images/version.svg" alt="查看 v0.1.0 发布说明"></a>
  <a href="https://github.com/jareb1278515513/MomoDesk/releases/download/v0.1.0/MomoDesk-0.1.0-macOS-arm64.dmg"><img src="images/download-dmg.svg" alt="下载 DMG 安装包（推荐）"></a>
  <a href="https://github.com/jareb1278515513/MomoDesk/releases/download/v0.1.0/MomoDesk-0.1.0-macOS-arm64.zip"><img src="images/download-zip.svg" alt="下载 ZIP 压缩包"></a>
</p>

<p align="center">Apple 芯片 Mac · macOS 13 及以上 · 微雪 ESP32-S3-LCD-1.3-B</p>

<p align="center">
  <img src="images/desk.gif" width="752" alt="像素橘猫正在工作、电子表情等待确认、橘猫庆祝五项任务完成">
</p>

<p align="center">
  <a href="#快速开始">快速开始</a> ·
  <a href="#界面预览">界面预览</a> ·
  <a href="#接入-codex">接入 Codex</a> ·
  <a href="#开发与测试">开发与测试</a> ·
  <a href="#常见问题">常见问题</a>
</p>

用一根 USB-C 数据线连接 Mac 和桌宠，随时切换像素橘猫和电子表情。

- **多任务统计**　屏幕顶部从左到右显示运行、等待和本批完成数。上图中间有 2 项运行、1 项等待、2 项完成。
- **等待优先**　只要还有任务等你处理，桌宠就会显示「等待确认」。其他任务完成时只更新计数。
- **完成提醒**　最后一项正常结束后，「本轮完成」默认保留 2 分钟，随后进入「休息一下」。有新任务时立即切换。

## 快速开始

> [!IMPORTANT]
> 下载包只包含 Mac 助手，应用采用本地临时签名，尚未通过 Apple 公证。新开发板需要[单独编译和烧录固件](#开发板固件)。

1. 下载 **DMG**，双击打开，将 MomoDesk 拖到「应用程序」后弹出镜像。选用 ZIP 时，先解压再拖入。
2. 启动 MomoDesk，点击菜单栏的**橘猫图标**。只看 Mac 性能无需配置 Codex 或授予辅助功能权限。
3. 接入已烧录的开发板，在「设备与连接」中选择对应串口，等待显示「已连接」。
4. 要查看任务，请先[接入 Codex](#接入-codex)，再发起新对话。

目前仅在 [微雪 ESP32-S3-LCD-1.3-B](https://docs.waveshare.net/ESP32-S3-LCD-1.3/)（带外壳、无棱镜）上完成真机验证。该板配备 1.3 英寸 240 × 240 屏幕、16 MB Flash 和 8 MB PSRAM。

## 界面预览

| Mac 菜单栏 | 开发板性能页 |
| :---: | :---: |
| <img src="images/menu.png" width="310" alt="菜单栏中的任务统计、系统性能、形象和亮度设置"> | <img src="images/performance.png" width="240" alt="桌宠显示 CPU 趋势、内存用量、电池状态和当前任务"> |
| 查看任务、切换形象、调节亮度和 RGB 灯光 | 查看近一分钟的 CPU 趋势、内存和电量 |

智能模式在空闲时默认每 10 秒轮换页面。也可以固定显示桌宠或性能页。出现等待或未查看的异常时，屏幕会临时切回任务页，处理后恢复原模式。

### 哪个对话在等我？

<p align="center">
  <img src="images/tasks.png" width="752" alt="终端列表中 T2 来自 API 项目，正在等待回答，另有两项运行、两项完成">
</p>

点击菜单栏的「任务列表」查看详情。上图是同一批任务在终端中的显示。`›` 指向桌宠当前显示的任务。图中的 `T2` 属于 API 项目，正在等待回答。`T` 代表任务轮次，`C` 区分同一项目的不同对话。编号在助手重启后重新分配。

以上画面由固件和 Mac 助手使用示例数据生成。

## 接入 Codex

桌宠只观察状态。回答问题、批准或拒绝请求都在 Codex 中完成。

### 只读 Hooks 的安装与撤销

即使装了 Mac 助手，Hooks 仍需使用本仓库的脚本和 Python 环境。请下载或克隆源码，安装 [uv](https://docs.astral.sh/uv/)，然后在仓库根目录操作。

1. 查看[事件模板](host/examples/hooks.json)和[处理脚本](host/src/momodesk/hook.py)。以下命令不会修改 Codex 配置。

   ```bash
   uv sync --project host --locked
   uv run --project host python tools/hooks_config.py
   ```

2. 运行下方命令，为当前用户的**所有 Codex 项目**安装 Hooks。已有 `~/.codex/hooks.json` 时工具会停止，请先备份，再手动合并缺少的事件。

   ```bash
   uv run --project host python tools/hooks_config.py --install
   ```

3. 在 Codex 的 Hooks 设置中审阅并信任这 7 项。打开 MomoDesk 的「设置 → 本机终态核验与接续」，再发起新任务。用 `uv run --project host momodesk doctor --codex` 检查启用情况。

**停用或撤销**　可在 Codex 中禁用对应命令。移动或删除仓库前，请先运行 `uv run --project host python tools/hooks_config.py --remove`。如果混用了其他 Hooks，请手动移除 MomoDesk 的条目。

<details>
<summary>能识别哪些事件？会传输什么数据？</summary>

- 桌面端选项卡已实测等待和回答后恢复。普通文字提问没有对应工具事件，无法识别。
- 命令审批已在受控 CLI 环境验证。桌面端能否显示取决于本机服务提供的等待标志，仅收到 `PermissionRequest` 不足以判定。
- 普通 `Stop` 不代表成功。只有核实正常结束的轮次才计入完成数。主动停止、异常和未知均不计入。
- 默认只传事件类型、关联号摘要和可选项目简称。开启核验后，助手通过本机私有套接字接收会话 ID，在内存中查询轮次元数据。提示词、命令、回答、完整路径和真实会话 ID 不会发往开发板。

</details>

## 开发与测试

[Mac 助手](host/src/momodesk/) 使用 Python 3.11 和 uv，[ESP32 固件](firmware/MomoDesk/) 使用 C++ 和 Arduino。所有命令均在仓库根目录运行。

### 无板演示

```bash
uv sync --project host --locked
uv run --project host momodesk multi
```

终端会用 38 秒演示五项任务如何等待、恢复和分批完成。无需开发板或 Codex 账号。

<a name="开发板固件"></a>
<details>
<summary>开发板固件 · 编译、备份和烧录前检查</summary>

已验证 Arduino CLI 1.3.1 和 Arduino-ESP32 2.0.12。将 Arduino CLI 放到 `.runtime/tools/arduino-cli`，执行以下命令。编译结果在 `.runtime/build/`，不会自动写入设备。

```bash
bash tools/firmware.sh install
bash tools/firmware.sh test
bash tools/firmware.sh build
uv run --project host momodesk ports
```

首次烧录前，退出占用串口的程序，确认板型、端口和 16 MiB Flash 容量。将下方占位符替换为实际端口。只读备份会复位设备。

```bash
PORT=/dev/cu.usbmodemXXXX
uv run --no-project --python 3.11.14 --with esptool==5.1.0 python tools/backup.py --port "$PORT" --name factory1
```

整片校验和备份回读都成功后，再按实际分区表和本次编译生成的烧录参数写入。烧录会覆盖原程序，切勿将单个应用镜像当作整片固件写入。备份可能含私人数据，请妥善保管。

</details>

<details>
<summary>命令行观察、虚拟设备和自动化测试</summary>

菜单栏与命令行请分别运行。先退出旧观察器，再按需选择命令。

```bash
# 启动菜单栏
uv run --project host momodesk menu

# 在终端查看真实任务，按 Ctrl+C 退出
uv run --project host momodesk live --source hooks --verify --recover

# 仅查看 Mac 性能
uv run --project host momodesk live --source mac

# 使用虚拟设备回放示例
uv run --project host momodesk demo --transport memory --pet cat
uv run --project host momodesk demo --transport pty --pet neon --replay host/tests/two_tasks.jsonl

# 自动化测试
uv run --project host --locked pytest -q host/tests tools
```

在 `live` 后追加 `--port "$PORT"` 可同步到已确认的设备。用 `uv run --project host momodesk show --port "$PORT" --seconds 76` 演示换肤和断连恢复。更多示例见[串口协议样例](protocol/snapshots.jsonl)和[测试工具](tools/)。

</details>

<details>
<summary>自行打包 DMG 或 ZIP</summary>

先退出助手，执行第一条命令构建应用。后两条按需选择。

```bash
bash tools/build_app.sh
uv run --project host --locked --group build python tools/package_dmg.py
bash tools/package_app.sh
```

应用位于 `host/dist/MomoDesk.app`，安装包保存到 `release/`。脚本会保留已有同名文件，并在成功打包后输出 SHA-256。

</details>

## 常见问题

**找不到开发板怎么办？** 确认线缆支持数据传输，退出其他串口程序。助手仅列出 `1a86:55d3` 串口，配对需要 USB 序列号。

**「状态未知」和「连接中断」有什么区别？** 前者表示缺少可靠的任务信息，性能页仍可使用。后者表示开发板有电，但已连续 10 秒未收到有效数据。

**唤醒后还会显示等待吗？** 助手保持运行时，休眠和拔插不会清除待回答的问题。退出助手或切换采集来源会重建任务列表，旧卡片可能无法恢复。

**如何设置项目简称？** 运行 `uv run --project host momodesk project . --set Web`，后续新任务会使用 `Web`。用 `--remove` 删除该映射。

**如何卸载？** 关闭「登录时打开」，退出助手，再将应用移到废纸篓。已安装的 [Hooks 需单独撤销](#只读-hooks-的安装与撤销)。

## 致谢

感谢 Tibo 在圣诞节至元旦期间每日提供的额度重置，这个“玩具”由此产生！
