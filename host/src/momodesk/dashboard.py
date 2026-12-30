"""Mac 终端的多任务列表，共用状态机的排序，只显示公开字段。"""
from contextlib import contextmanager
import os
import re
import shutil
import sys
import termios
import tty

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
    lines.append("  编号    对话   项目          状态      用时      距上次活动  详情")
    for row in rows[:limit]:
        mark = "›" if task.id == row.id else " "
        label = tint(row.state, LABELS[row.state])
        lines.append(f"{mark} {row.id:<7} {row.conversation or '-':<6} {(row.project or '-'):12}"
                     f"  {label}  {duration(row.elapsed_s)}"
                     f"  {duration(row.quiet_s)}    {row.detail}".rstrip())
    if limit is not None and len(rows)>limit:
        lines.append(f"还有 {len(rows)-limit} 项，拉高终端窗口可查看更多")
    return "\n".join(lines)


class Dashboard:
    def __init__(self):
        self.tty = sys.stdout.isatty() and os.getenv("TERM") != "dumb"
        self.previous = None
        self.keyboard = None
        self.entry = self.feedback = ""
        self.alerted = set()

    @contextmanager
    def screen(self, *, controls=False):
        if controls and self.tty and sys.stdin.isatty():
            self.keyboard = sys.stdin.fileno()
            saved = termios.tcgetattr(self.keyboard)
            tty.setcbreak(self.keyboard)
        try:
            if self.tty:
                print("\033[?1049h\033[?25l", end="", flush=True)
            yield self
        finally:
            if self.keyboard is not None:
                termios.tcsetattr(self.keyboard, termios.TCSADRAIN, saved)
                self.keyboard = None
            if self.tty:
                print("\033[?25h\033[?1049l", end="", flush=True)

    def keypress(self, key, tasks):
        # 只接受本地终端输入的完整命令。错误字符使整行无效，绝不执行 shell。
        if key in (b"\r", b"\n"):
            match = re.fullmatch(r"clear (T[1-9][0-9]{0,8})", self.entry, re.ASCII | re.I)
            self.entry = ""
            if match:
                number = match[1].upper()
                event = tasks.dismiss(number)
                self.feedback = f"已移除 {number}" if event else "没有可清理的对应任务"
                return event
            self.feedback = "请输入 clear T编号"
        elif key in (b"\x1b", b"\x15"):
            self.entry = self.feedback = ""
        elif key in (b"\x7f", b"\b"):
            self.entry = self.entry[:-1]
        elif len(self.entry) < 18:
            self.feedback = ""
            self.entry += chr(key[0]) if key in b"clearCLEARtT0123456789 " else "?"

    def update(self, tasks, task, connection):
        rows = tasks.rows()
        recent = tasks.recent_completion() if task.active else None
        note = ""
        if recent:
            note = f"\n最近完成  {recent.id}  {recent.project or '-'}  用时 {duration(recent.elapsed_s)}"
            if recent.conversation:
                note += f"  对话 {recent.conversation}"
        if self.tty:
            failed = {r.id for r in rows if r.state == "failed"}
            if failed - self.alerted:
                print("\a", end="", flush=True)
            self.alerted = failed
            height = shutil.get_terminal_size().lines
            table_text = table(task, rows, color="NO_COLOR" not in os.environ,
                               limit=max(1, height-7-int(bool(note))-int(self.keyboard is not None)))
            display = f"{table_text}{note}\n\n{connection}    Ctrl+C 退出"
            if self.keyboard is not None:
                display += f"\n仅移除本地记录，例 clear T2 ↵  > {self.entry or self.feedback}"
            if display != self.previous:
                print("\033[H" + display.replace("\n", "\033[K\n") + "\033[J", end="", flush=True)
            self.previous = display
        else:
            signature = (task.state, task.id, connection, note,
                         [(r.id, r.project, r.state, r.detail) for r in rows])
            if self.previous != signature:
                print(table(task, rows) + note, connection, sep="\n", flush=True)
            self.previous = signature
