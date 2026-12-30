"""Mac 终端的多任务列表，共用状态机的排序，只显示公开字段。"""
from contextlib import contextmanager
import os
import shutil
import sys

LABELS = {"waiting": "等待确认", "running": "正在工作", "failed": "执行失败",
          "completed": "本轮完成", "stopped": "已停止", "unknown": "状态未知",
          "idle": "休息一下"}
COLORS = {"waiting": 220, "running": 84, "failed": 203, "completed": 84, "stopped": 215}


def duration(seconds):
    if seconds is None:
        return "—"
    hours, rest = divmod(seconds, 3600)
    return f"{hours:02}:{rest//60:02}:{rest%60:02}"


def table(task, rows, *, color=False, limit=None):
    def tint(state, text):
        return f"\033[38;5;{COLORS.get(state, 110)}m{text}\033[0m" if color else text

    running = tint("running", f"运行 {task.active-task.waiting}")
    waiting = tint("waiting", f"等待 {task.waiting}")
    lines = [f"MomoDesk    {running}    {waiting}", "─" * 68]
    if not rows:
        return "\n".join([*lines, LABELS[task.state]])
    lines.append("  编号      项目          状态      用时      距上次活动  详情")
    for row in rows[:limit]:
        mark = "›" if task.id == row.id else " "
        label = tint(row.state, LABELS[row.state])
        lines.append(f"{mark} {row.id:<8} {(row.project or '-'):12}  {label}  {duration(row.elapsed_s)}"
                     f"  {duration(row.quiet_s)}    {row.detail}".rstrip())
    if limit is not None and len(rows)>limit:
        lines.append(f"还有 {len(rows)-limit} 项，拉高终端窗口可查看更多")
    return "\n".join(lines)


class Dashboard:
    def __init__(self):
        self.tty = sys.stdout.isatty() and os.getenv("TERM") != "dumb"
        self.previous = None

    @contextmanager
    def screen(self):
        if self.tty:
            print("\033[?1049h\033[?25l", end="", flush=True)
        try:
            yield self
        finally:
            if self.tty:
                print("\033[?25h\033[?1049l", end="", flush=True)

    def update(self, tasks, task, connection):
        rows = tasks.rows()
        recent = tasks.recent_completion() if task.active else None
        note = ""
        if recent:
            note = f"\n最近完成  {recent.id}  {recent.project or '-'}  用时 {duration(recent.elapsed_s)}"
        if self.tty:
            height = shutil.get_terminal_size().lines
            table_text = table(task, rows, color="NO_COLOR" not in os.environ,
                               limit=max(1, height-7-int(bool(note))))
            display = f"{table_text}{note}\n\n{connection}    Ctrl+C 退出"
            if display != self.previous:
                print("\033[H" + display.replace("\n", "\033[K\n") + "\033[J", end="", flush=True)
            self.previous = display
        else:
            signature = (task.state, task.id, connection, note,
                         [(r.id, r.project, r.state, r.detail) for r in rows])
            if self.previous != signature:
                print(table(task, rows) + note, connection, sep="\n", flush=True)
            self.previous = signature
