# MomoDesk · 默默桌宠

MOMO 面向微雪 ESP32-S3-LCD-1.3-B。目标是在 240 × 240 小屏上用像素橘猫或电子表情显示 Codex 状态、Mac 性能和应用未读。

**当前可用（M2）**　Mac 助手能通过 USB 向已烧录 MomoDesk 的微雪 B 款发送合成快照。两款形象、中文、灯光、亮度、状态和附页均由设备本地绘制。真实 Codex 事件、性能与未读采集尚未接入。命令均在前台运行，不安装后台服务。

## 已烧录设备的演示

在根目录同步依赖并列出候选。只选择确认属于这块板的路径，列表命令不会打开串口。

```bash
uv sync --project host --locked
uv run --project host momodesk ports
```

将下方占位值替换成上一步确认的完整路径。仅支持 1a86:55d3 且有序列号的串口。端口被占用时请退出其他串口程序。

```bash
PORT="/dev/cu.usbmodem替换为实际编号"
uv run --project host momodesk show --port "$PORT" --pet cat --brightness 60 --seconds 76
```

按真实时间演示。每 36 秒切换形象，其中 24 秒演示状态，12 秒刻意停发以观察超时。可选 `--pet neon`，`--page codex|performance|unread|cycle`，亮度 10–100。等待与失败会优先显示 Codex 页。按 Ctrl+C 可退出。停止发送后约 10 秒出现「连接中断」属于预期。拔插只会重连原路径和原 USB 身份，换了路径需重新选择。

### 真机诊断与本地编译

```bash
uv run --project host python tools/check_board.py --port "$PORT"
uv run --project host python tools/check_board.py --port "$PORT" --replug
```

第一条用 80 秒核对板端回传、三个页面、两种形象的八种状态、亮度和提醒。第二条测试串口独占和拔插，看到等待提示后再拔插同一个接口。两条分别执行。程序只解析已定义的状态统计，颜色、方向和灯光可见性需人工观察。

编译使用 macOS arm64、Arduino CLI 1.3.1。将官方可执行文件放在 `.runtime/tools/arduino-cli`，依次执行以下命令。工具链和库均安装到项目隔离目录。资源已随仓库提供，不依赖原型或网络字体。

```bash
bash tools/firmware.sh install
bash tools/firmware.sh test
bash tools/firmware.sh build
```

编译只生成 `.runtime/build/` 产物，不写设备。首次烧录前确认板型、授权和备份。16 MiB ESP32-S3 可使用下列只读备份工具，会复位设备。每次指定不同的备份名称，文件留在忽略的 `captures/`，可能含私人数据，勿上传。

```bash
uv run --no-project --python 3.11.14 --with esptool==5.1.0 python tools/backup.py --port "$PORT" --name factory1
```

## 无板快速开始

在项目根目录运行。已验证 macOS arm64、uv 0.9.15 和 Python 3.11.14。首次同步需要可用的包源或本地缓存。环境创建在 `host/.venv`。

```bash
uv sync --project host --locked
uv run --project host pytest -q host/tests
uv run --project host momodesk doctor
uv run --project host momodesk demo --transport memory --pet cat
uv run --project host momodesk demo --transport memory --pet neon
```

`doctor` 无板时报告未连接、真实事件尚未验证，正常退出。演示用模拟时钟快速走完 25.1 秒。两次运行各接收 21 帧，完成和主动停止各提醒一次。每行给出观察时刻与最近接收的序号，序号不变表示没有新帧。重新连接后使用新会话。

| 模拟时间 | 虚拟设备应显示的结果 |
| --- | --- |
| 300 / 500 / 600 ms | T2 等待 → T1 未查看失败 → T2 运行 |
| 1500 / 1600 / 9500 ms | 完成 → 换肤仍为 N1，累计播放一次 → 空闲 |
| 11200 / 12000 ms | 普通 Stop 显示 unknown，明确主动停止才显示 stopped |
| 15000 / 25000 / 25100 ms | 来源未知 → 断线满 10 秒 offline → 重连同步最新空闲状态 |

## 回放与排障

```bash
uv run --project host momodesk demo --transport pty --pet neon --replay host/tests/two_tasks.jsonl
uv run --project host momodesk scenario | uv run --project host momodesk demo --replay -
```

第一条通过 macOS 临时伪终端回放双任务样例，9500 ms 结束。若环境限制创建伪终端，使用 `--transport memory`。第二条生成完整合成场景并通过标准输入回放。只用合成数据，避免传入真实日志。

自定义 JSONL 每行含非递减整数 `ms` 和 `event`。轮次事件用 `turn`，等待和解除还需同一个 `request`。用 `{"ms":1600,"event":"switch"}` 切换本次演示形象，`tick` 推进到指定时刻。文件格式错误时按报告的行号检查，`expect` 只供测试断言。协议样例在 [protocol/snapshots.jsonl](protocol/snapshots.jsonl)，不可作为任务输入。

## 体验原型

本机完整工作区可用浏览器打开 [MOMO.html](MOMO.html)。按 1 选橘猫，按 2 选电子表情，点「同屏对比」同步查看。原型内的任务、负载和通知均为示例，原型按钮不操控设备。命令行回放与原型各自独立。

## 开发入口

目标 Git 远端为 `git@github.com:jareb1278515513/MomoDesk.git`。Git 管理代码、测试和可复现的构建配置。以下链接用于本机完整工作区。仅克隆远端时，请另行取得被 .gitignore 排除的开发文档和原型。个人记录留在 Obsidian，路径和更新规则见工作约定。

| 先解决的问题 | 文档 |
| --- | --- |
| 做到什么程度，多个任务时显示谁 | [01 · 产品与交互](doc/01-product.md) |
| Mac 与设备如何分工，程序怎么启动 | [02 · 架构和工程](doc/02-architecture.md) |
| Codex、性能和未读数据如何取得 | [03 · 数据源与状态机](doc/03-sources.md) |
| 串口如何编码、去重、恢复 | [04 · 通信协议 v1](doc/04-protocol.md) |
| 怎样在 B 款上还原两只桌宠 | [05 · 固件和显示](doc/05-firmware.md) |
| 如何接入 Git、分阶段交付和验收 | [06 · 开发计划与验收](doc/06-delivery.md) |
| 给 Codex 发什么 | [07 · 开发提示词](doc/07-prompts.md) |

本机开发先读 [工作约定](AGENTS.md)。仅使用 Git 中的文件即可运行上面的无板演示和测试。

## 只读 Hook 示例

[配置模板](host/examples/hooks.json) 仅用于查看。运行 `uv run --project host python tools/hooks_config.py` 将本机路径填入模板并输出 JSON，不修改配置。只在本人授权的范围内，把生成的事件组追加到项目的 `.codex/hooks.json` 或用户的 `~/.codex/hooks.json` 其中一处。先备份原文件，保留其他事件与命令。已有同名命令不重复添加。在 Codex 中审阅并信任具体命令，重新开始一个轮次验证。

接收端退出后 Hook 仍然静默放行。停用时在 Codex 的 Hooks 页面禁用对应命令。撤销时仅移除 MomoDesk 的事件组，保留其他改动。仅当文件由本次创建且无其他配置时可移除该文件。普通 Stop 仅表示可能结束，不能触发成功提醒。助手不读取 transcript，不写原始事件，不提供审批决定。
