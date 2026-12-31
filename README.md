# MomoDesk · 默默桌宠

MOMO 面向微雪 ESP32-S3-LCD-1.3-B。目标是在 240 × 240 小屏上用像素橘猫或电子表情显示 Codex 状态、CPU 占用、内存用量和电池状态。

**M5 · Mac 菜单栏助手**　点菜单栏的像素橘猫，查看运行、等待、本批已完成的任务，以及 CPU、内存和电量。通过 USB 连接微雪 B 款后，设备会绘制两款形象、中文、动画和灯光。性能监控默认关闭应用角标，无需辅助功能权限。

## 安装和使用

1. 本机 Apple 芯片版要求 macOS 13 或更高版本。在 Finder 中解压项目根目录的 `MomoDesk-0.1.0-macOS-arm64.zip`，将 `MomoDesk.app` 拖到自己的「应用程序」目录。当前为本机构建的临时签名版，未公证。ZIP 不含个人配置或固件备份。
2. 退出旧的 `live`、`trace` 或菜单栏助手，双击应用。入口在屏幕顶部菜单栏。首次连接时在「设备与连接」中选已确认的开发板，已有配对会自动恢复。出现「已连接」说明已收到匹配的板端回报。
3. 选择「显示模式 → 智能模式」或「性能模式」。等待确认优先于未查看的异常和普通工作，解除后按原模式显示。菜单栏的问号旁是等待数。通过「任务列表」查看匿名编号、项目简称和用时，或将异常标为已查看。审批和回答仍在 Codex 内完成。
4. 在「桌宠形象」换肤，拖动亮度滑块，或单独关闭「RGB 提醒灯」。在「设置」中调整完成提示和轮播间隔，默认分别为 2 分钟和 10 秒。锁屏、短暂休眠或拔插原板后，同一助手进程会保留尚未回答的问答。
5. 如需随登录启动，安装好后自行选择「设置 → 登录时打开」。卸载前先关闭该选项，点「退出 MomoDesk」，将应用移到废纸篓。偏好保存在 `~/Library/Application Support/MomoDesk/preferences.json`，退出后可单独备份或移走。应用不会安装或删除 Codex Hooks。

桌面端任务需要已信任的[只读 Hooks](#只读-hooks-的安装与撤销)。已有七项时请保留项目路径和 `host/.venv`。如需核实完成状态并接续运行中的轮次，开启「设置 → 本机终态核验与接续」。更改核验或角标来源会重建任务列表。退出应用会清除内存中的任务，接续需要后续事件，不能凭历史记录恢复所有问题。普通 Stop 不代表成功。桌面端选项问答已实测，命令审批的受控测试使用真实 CLI。

## 从源码启动和打包

在项目根目录执行。开发时可直接用 `uv run --project host --locked momodesk menu`。打包前先退出旧实例。

```bash
uv sync --project host --locked --group build
bash tools/build_app.sh
bash tools/package_app.sh
```

构建产物位于 `host/dist/MomoDesk.app`。打包脚本在项目根目录生成 ZIP，解压后校验签名、可执行文件和菜单，输出 SHA-256，遇同名包停止。详见本机 [Mac 安装与验收](doc/08-macos.md)。

用 `uv run --project host --locked momodesk settings` 查看菜单栏偏好。退出应用后可用 `settings --page auto --pet cat --brightness 90 --hold 120 --interval 10` 修改显示，或用 `settings --port none` 解除配对。菜单偏好会保留，以下独立 CLI 命令沿用各自参数。

## 常驻 Mac 性能页

在项目根目录执行。先用 `ports` 核对端口。已配置 Codex Hooks 时，推荐使用下面的常驻模式。终端保留任务列表，小屏持续显示性能和底部任务状态。收到等待确认或未查看失败时，立即切回 Codex，解除后恢复性能页。

```bash
uv sync --project host --locked
uv run --project host momodesk ports
PORT=/dev/cu.usbmodemXXXX  # 换成上一步实际列出的端口
uv run --project host momodesk live --source hooks --verify --page performance --port "$PORT"
```

只看系统指标时用 `uv run --project host momodesk live --source mac`。加 `--port "$PORT"` 同步到设备。此模式不连接 Codex，设备底部的「状态未知」仅指任务来源。按 Ctrl+C 退出。不同命令不要同时占用同一个串口。

| 指标 | 显示方式 |
| --- | --- |
| CPU | 每 2 秒读取系统总占用率。首个样本预热，随后显示百分比、进度条和最近约一分钟的趋势，新样本靠右 |
| 内存 | 每 2 秒更新。占用容量按总量减可用量计算，显示已用和总量（GiB）。百分比使用 psutil 的占用率，与 macOS 内存压力含义不同 |
| 电量 | 每 30 秒更新。区分充电中、已接电和电池供电。无电池或不可用显示「—」 |

- 在 `live` 和 `trace` 中，用 `--page performance` 固定性能页，用 `--page codex` 固定任务页。Codex 来源默认 `--page auto`，工作和结果期间显示任务页，空闲或状态未知时每 10 秒轮换有数据的页面。性能页底部保留任务状态。可以用 `--no-metrics` 关闭性能采集。
- 系统监控不依赖消息数量。仅显式使用 `--badges` 时额外尝试读取 Dock 数字角标，`--page unread` 需搭配此参数。实际应用的数字变化尚未核实。未授权、无数字、红点和「99+」都按未知处理。
- `uv run --project host momodesk trace --source mac --port "$PORT" --seconds 68` 用真实 Mac 指标比对设备回传。确认「性能匹配」大于零、「不符」为零。用 `uv run --project host python tools/check_board.py --performance --port "$PORT"` 核对合成任务抢占与恢复。两者都不写固件。

## 查看多个任务

在项目根目录执行以下命令。第一条用合成事件演示 38 秒，不占用串口。第二条在 Mac 终端观察启动后收到的真实轮次，按 Ctrl+C 退出。两条均可加 `--port "$PORT"` 同步到下方选定的设备，加 `--pet neon` 使用电子表情。

```bash
uv run --project host momodesk multi
uv run --project host momodesk live --source hooks --verify
```

```text
MomoDesk    运行 2    等待 1    完成 2
────────────────────────────────────────────────────────────────────
  编号    对话   项目          状态      用时      距上次活动  详情
› T2      C2     MyLifeOS      等待确认  00:00:07  00:00:00    回答
  T1      C1     ESP32         正在工作  00:00:07  00:00:07
  T3      C3     MyLifeOS      正在工作  00:00:07  00:00:07
本批已完成
最近完成  T5  Python  用时 00:00:06  对话 C5
       ✓  T4  ESP32  用时 00:00:06  对话 C4
```

- 终端中 `›` 指向桌宠正在展示的任务，依次优先显示最早等待、未查看的失败、最早运行及短时结果。列表高度不足时可拉高窗口。用时包含等待时间。重启后编号重新分配，默认不补录既有对话。
- 「距上次活动」从最近一次观察到的轮次活动或确认结束时间算起。心跳和轮询不会重置这个时间。等待详情分为「回答」「审批」和「回答+审批」，同一任务只计一次。板上统一显示「等待确认」。交互终端收到新失败时发一次响铃信号，是否出声取决于终端设置。
- 顶部绿色三角代表运行，黄色问号代表等待，青蓝对勾代表本批完成。三项互斥，分别超过 99 时显示 99+。等待时底部仍显示编号和项目简称，无简称时提示回到 Mac 处理。
- 有任务运行或等待时，新任务加入同一批。每个已核实成功的轮次只记一次，超过两分钟仍保留。终端按完成时间倒序列出结果，最近两分钟内的最新一项标注「最近完成」。列表太长时优先保留待处理任务。普通 Stop、失败、主动停止、手动清理和未知均不增加完成数。
- 部分完成只更新统计，不抢占等待或运行画面。最后一项正常完成时，桌宠显示「本轮完成」和「已完成 N 项」。原有两分钟提示到期进入休息时清零，期间开始新一批也会清零。串口重连和换肤保留批次，退出 Mac 助手后不保存历史。
- `multi` 的五项合成任务依次经历九个阶段。第 14 秒有两项等待，第 18 秒另一项完成，等待主任务保持 T2，完成数从 2 增至 3。两项依次解除，最后显示完成 5 项。指定串口时会核对板端状态、三项计数、简称长度和提醒次数。旧版固件仍能接收快照，无法通过新增的完成数核对。
- 选项问答与命令审批的支持范围不同，详见下文。模拟演示中的审批不能证明当前桌面客户端能上报真实权限等待。

### 对话结束后桌宠仍在工作

先对照「最近完成」和 `›` 指向的编号。`T` 表示轮次，`C` 表示本次观察中的匿名对话编号。两个相同简称的项目行若分别显示 C2 和 C3，说明来自不同会话。编号仅供本次运行对照，被过滤的候选可能使编号跳号。对话编号仅在 Mac 显示。

建议使用 `live --source hooks --verify`。助手先检查线程来源及父子关系，再按会话和轮次精确匹配。未核实事件不进任务表、不抢屏，新的当前轮次核实后会替换同一对话仍在运行或等待的旧轮次。其他对话独立计数。若本机服务不可用，真实任务也可能暂时无法显示。此时可用 `trace --verify` 检查 check_unavailable 或 check_unmatched。未开启核验时只依赖 Hook，无法进行相同的过滤。

已核实的运行项若连续至少 30 秒无法核验且无新活动，会转为「状态未知」，标注「核验中断」，继续尝试核验。Hook 的未知行最多保留 30 秒，不会因为重复核验失败而延长。移出列表不代表成功。如果没有任何可确认的结果，主显示仍为「状态未知」。独立的问答提醒会保留。若服务仍能匹配这轮但无法证明结束，单纯沉默不会触发清理。普通 Stop 也不代表成功。

确认某行已失效后，在 **运行 live 的终端内** 输入 `clear T2` 并回车，使用实际编号。按 Esc 取消输入。此操作也能移除已查看的失败。它只移除本次观察的指定行，忽略该轮后续事件，不会终止 Codex、答复请求或触发成功。仅交互式 `live --source hooks` 接受此操作。未核实任何结果时，清空列表后仍可能显示「状态未知」。

### 设置项目简称

以下三条命令依次查询目录、为已有子目录设置简称、删除该目录的单独映射。移除后重新按上层目录匹配。

```bash
uv run --project host momodesk project .
uv run --project host momodesk project ./host --set MacHost
uv run --project host momodesk project ./host --remove
```

默认将 `~/code/ESP32` 及其子目录映射为 `ESP32`，将 `~/MyLifeOS` 及其子目录映射为 `MyLifeOS`。要自行配置，将 [示例](host/examples/projects.json) 复制为 `host/projects.local.json` 后编辑。此文件由 Git 忽略。键使用绝对目录或 `~/` 路径，值为 1 到 12 个英文字母、数字、减号或下划线，以字母或数字开头。配置会替换默认映射，写入 `{}` 可以全部关闭。

本机 Hook 在主轮次提交或接续时按工作目录匹配最具体的上级目录。未匹配、目录缺失或配置无效时，列表显示 `-`。不使用目录名兜底，不传完整路径、问题或回答。配置改变后对新收录的轮次生效。已有七项 Hook 无需重新安装。真实模式下仅 hooks 来源提供项目简称。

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

## 观察真实 Codex

先按上文同步依赖、确认端口并退出演示。使用已信任的 [只读 Hooks](#只读-hooks-的安装与撤销) 时，先启动观察器，再在 Codex 发起新任务。

以下命令默认在 MomoDesk 根目录运行。若当前在其他项目，将 `--project host` 替换成 `--project "/完整路径/ESP32/host"`，也可直接运行该目录下的 `.venv/bin/momodesk doctor --codex`。

```bash
uv run --project host momodesk doctor --codex
uv run --project host momodesk live --source hooks --port "$PORT" --pet cat
```

选择电子表情用 `--pet neon`。省略 `--port "$PORT"` 时只在终端显示匿名状态。可用 `--seconds 60` 限时运行，或按 Ctrl+C 退出。任务列表的串口状态表示主机侧发送情况，设备实际接收可用下方 trace 核对。

| 来源 | 能确认什么 | 限制 |
| --- | --- | --- |
| `hooks` | 主轮次开始、并发、明确中断，已有轮次继续请求模型时可恢复运行。安装问答两项后，匹配的问答调用可显示等待并恢复 | 不能补收历史。普通 Stop 回到 unknown，PermissionRequest 不能单独确认等待。静默丢失终态时可能保留运行状态 |
| `exec` | 从标准输入读取一次 [codex exec --json](https://learn.chatgpt.com/docs/non-interactive-mode) 的 turn.started、turn.completed 和 turn.failed | 仅覆盖这条管道，输入提前中断时显示 unknown。观察器退出码不表示 Codex 的执行结果 |
| `server` | 只读轮询本机已有 [App Server](https://learn.chatgpt.com/docs/app-server) 可见的主线程 | 无已加载线程、连接断开或状态不全时显示 unknown。不能保证覆盖桌面端，轮询可能漏掉短任务 |

每次只选一种来源。刚启动、无法确认空闲或终态时显示「未知」。串口停发约 10 秒才会显示「连接中断」。使用 `exec` 连接设备时，若输入很快结束，默认会维持心跳至启动后至少 6.5 秒，让设备有时间接收状态。显式时限和 Ctrl+C 优先。以下命令分别用于限时探测、离线集成测试和标准输入格式演示。集成测试使用已安装的真实 CLI、临时用户目录和本机模拟模型，不使用个人账号。

```bash
uv run --project host momodesk live --source server --seconds 10
uv run --project host python tools/test_codex_exec.py
printf '%s\n' '{"type":"turn.started"}' '{"type":"turn.completed"}' | uv run --project host momodesk live --source exec
```

连接已确认的设备后，可用 `uv run --project host python tools/test_codex_exec.py --port "$PORT"` 将受控测试结果逐项回放到板上。橘猫显示运行和完成，电子表情显示运行和失败。按板端回报核对状态和提醒次数，仅完成时增加一次提醒。测试只回放匿名状态，故意延长各状态以等待回报。

### 桌面端让我选选项，桌宠却还在工作

命令权限审批和向用户提问走不同的事件。原有五项 Hook 没有问答事件。当本机服务看不到桌面实时线程时，仅打开 `--verify` 也收不到等待标志。

1. 如已安装原版五项，先在原终端按 Ctrl+C 退出旧观察器。确认允许对当前用户的所有 Codex 项目生效后，运行 `uv run --project host python tools/hooks_config.py --add-questions`。仅支持原版未改动的五项文件，先在同目录备份。新安装见下文。
2. 在 Codex 的 Hooks 设置中核对并信任新增的 PreToolUse、PostToolUse。两项只匹配 `^request_user_input(_async)?$`，命令末尾为 `momodesk/hook.py`。用 `momodesk doctor --codex` 核对启用数。只撤销这两项可用 `uv run --project host python tools/hooks_config.py --remove-questions`。
3. 运行下方带端口的 trace，在另一桌面对话发起新轮次并要求 Codex 使用选项提问。停留约 10 秒再回答。观察同一轮次的 PreToolUse → waiting、回答后的 running 或终态，以及板端回报。多个问题全部结束后才解除等待。只收到普通 Stop 时仍不能判定成功。

桌面端可能在卡片刚出现时就发出 PostToolUse。两次回调间隔不足 1 秒时，助手保留等待，直到同轮有新的 UserPromptSubmit、已核实的输入等待解除或轮次结束。模型继续请求不会清除问答。间隔达到 1 秒时按同步问答处理，工具返回即解除对应请求。

这个时间阈值是经验值。极快的回答、投递延迟或同轮追加的其他消息可能使提示提前消失或多停留一段时间。纯文字提问和无工具事件的界面无法覆盖。命令审批仍要求已核实的等待标志。诊断不读取对话记录。

### M3 事件诊断与可选核验

先退出占用串口或 Hook 入口的旧观察器。以下命令任选一条。先启动观察，再在桌面端提交新轮次。原有五项 Hook 可继续核验终态。要监控选项问答，需要另加两项并亲自审阅信任。

```bash
uv run --project host momodesk trace --seconds 600
uv run --project host momodesk trace --verify --port "$PORT" --seconds 600
uv run --project host momodesk live --source hooks --verify --port "$PORT" --pet neon
uv run --project host momodesk live --source hooks --verify --recover --port "$PORT"
```

- `trace` 默认观察 hooks 600 秒。终端显示本地时间、事件对应的匿名编号和主显示状态。可改用 `--source exec` 或 `--source server`。不保存事件文件。只有一项 PermissionRequest 或 Stop 时，分别保留原状态或显示未知。
- 指定端口时，trace 同时核对固件报告的序号、状态、形象、页面、亮度及缺字标志。统计中的匹配次数只表示收到的周期报告，约两秒一次，短状态可能没有回报。正常到时如未收到匹配报告、出现不符或端口断开，返回非零。用 Ctrl+C 可提前退出。
- `--verify` 仅适用于 hooks。开启时，当前用户各项目新主轮次的会话 ID 会经专用私有套接字传给观察器，只在本机内存使用。观察器通过已有 App Server 查询该会话最近四轮的元数据，省略对话条目，按轮次摘要精确匹配。核对线程归属时使用 `thread/read` 并关闭 includeTurns，只采用归属字段。只有带有效时间的明确完成或失败才会被采信。无法匹配或接口不可用时不推断终态。前台 CLI 每次启动需重新传参。菜单栏应用单独记住用户设置。
- 可选的 `--verify --recover` 让已在进行的主轮次也能在下一次 PreModelRequest 时加入观察。此时模型请求事件也会经私有入口附带会话 ID 和可选简称。接续行标注「接续」，用时从接续时刻起算。没有后续请求的轮次和先前已打开的问答卡片无法凭空恢复。助手不读取历史正文，不将标识写入磁盘，退出即停用。
- 受控 CLI 中断测试用 `uv run --project host python tools/test_codex_exec.py --interrupt`。它只向临时环境的测试子进程发 SIGINT。若 JSONL 只有开始，管道结束时显示 unknown。单凭退出码无法区分中断与失败。
- 受控审批测试用 `uv run --project host python tools/test_codex_approval.py`。在临时 HOME 中启动只用标准流的 CLI App Server，本地模拟模型请求一次 pwd 审批。测试程序只观察并取消自己的测试轮次，不答复审批。追加 `--port "$PORT"` 可同步核对等待和撤销后的设备回报。此测试无法证明日常桌面会话的审批可见性。

确认完成后，「本轮完成」从实际结束起默认保留 2 分钟，主动停止保留 3 秒。没有其他待处理或不确定的轮次时，提示到期进入「休息一下」。这是本机已观察任务的待机画面。新任务、等待确认、失败或事件源失效会立即替换完成画面，之后不再补播旧结果。启用灯光时，完成只闪三次绿灯。换肤、重复事件和串口重连均不重新计时。

## 真机诊断与本地编译

```bash
uv run --project host python tools/check_board.py --port "$PORT"
uv run --project host python tools/check_board.py --port "$PORT" --replug
uv run --project host python tools/check_board.py --port "$PORT" --hold
```

第一条用 80 秒核对板端回传、三个页面、两种形象的八种状态、亮度和提醒。第二条测试串口独占和拔插，看到等待提示后再拔插同一个接口。第三条用合成事件按真实时间验证 120 秒完成提示，第 60 秒换肤，到期核对休息状态和提醒次数。三条分别执行。程序只解析已定义的状态统计，颜色、方向和灯光可见性需人工观察。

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

`doctor` 无板时报告未连接、真实事件尚未验证，正常退出。演示用模拟时钟快速走完 137.1 秒。两次运行各接收 77 帧，完成和主动停止各提醒一次。每行给出观察时刻与最近接收的序号，序号不变表示没有新帧。重新连接后使用新会话。

| 模拟时间 | 虚拟设备应显示的结果 |
| --- | --- |
| 300 / 500 / 600 ms | T2 等待 → T1 未查看失败 → T2 运行 |
| 1500 / 1600 / 121500 ms | 完成 → 换肤仍为 N1，累计播放一次 → 空闲 |
| 123200 / 124000 ms | 普通 Stop 显示 unknown，明确主动停止才显示 stopped |
| 127000 / 137000 / 137100 ms | 来源未知 → 断线满 10 秒 offline → 重连同步最新空闲状态 |

## 回放与排障

```bash
uv run --project host momodesk demo --transport pty --pet neon --replay host/tests/two_tasks.jsonl
uv run --project host momodesk scenario | uv run --project host momodesk demo --replay -
```

第一条通过 macOS 临时伪终端回放双任务样例，121500 ms 结束。若环境限制创建伪终端，使用 `--transport memory`。第二条生成完整合成场景并通过标准输入回放。只用合成数据，避免传入真实日志。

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
| 如何安装、配对、验收和卸载菜单栏应用 | [08 · Mac 菜单栏](doc/08-macos.md) |

本机开发先读 [工作约定](AGENTS.md)。仅使用 Git 中的文件即可运行上面的无板演示和测试。

## 只读 Hooks 的安装与撤销

[配置模板](host/examples/hooks.json) 包含 7 个事件。运行 `uv run --project host python tools/hooks_config.py` 只预览展开本机路径后的 JSON。已装七项时无需再装。请保持当前项目和 Python 环境的位置不变，移动前先撤销。

1. 本人同意对当前用户所有项目生效后，执行 `uv run --project host python tools/hooks_config.py --install`。仅新建默认位置 `~/.codex/hooks.json`，已有文件会拒绝覆盖。已有配置需先备份，再手动合并缺少的事件组。使用自定义 CODEX_HOME 时请核对实际路径。
2. 在桌面端设置中的 Hooks 或 CLI 的 `/hooks` 中审阅 [命令](host/src/momodesk/hook.py) 并自行信任。用 `doctor --codex` 检查本机服务报告的启用数，再用新轮次验证实际投递。
3. 停用时在 Codex 的 Hooks 页面禁用相应命令。撤销用 `uv run --project host python tools/hooks_config.py --remove`，仅移除与当前模板完全一致的文件。若文件有其他更改，手动移除 MomoDesk 对应条目并保留其他配置。

默认向当前用户私有套接字传送事件类别及会话、轮次标识的摘要。匹配项目时附加配置的简称。问答两项额外传递工具调用标识的摘要，不传问题、选项或回答。使用 `--verify` 的额外范围见上文。观察器退出后仍静默放行。不读取 transcript，不记录原始事件，不提供审批决定。事件含义见 [Codex Hooks](https://learn.chatgpt.com/docs/hooks)。
