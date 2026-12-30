"""只观察状态机已接纳的轮次。批次统计不决定主任务、灯效或提示期限。"""


class Batch:
    def __init__(self):
        self.members = set()
        self.finished = set()
        self.active = False
        self.previous = set()

    def reset(self):
        self.previous.update(self.members)
        self.members.clear()
        self.finished.clear()
        self.active = False

    def sync(self, active: set[int], result, *, clear: bool) -> int:
        """用观察器内唯一的轮次编号记账。Stop 到终态核验之间可能短暂无活跃项。"""
        if clear:
            self.reset()
            return 0
        joined = active - self.members
        if result is not None and result.state == "completed":
            # 极短的真实轮次可能在第一次核验时已完成，从未出现在运行列表中。
            if not self.members or (result.number not in self.members and result.number not in self.previous):
                joined.add(result.number)
        if joined and not self.active:
            self.reset()
        self.members.update(joined)
        self.active = bool(active)
        if result is not None and result.number in self.members:
            if result.state == "completed":
                self.finished.add(result.number)
            else:
                # 同一轮出现相互矛盾的终态时，状态机撤回先前的完成结论。
                self.finished.discard(result.number)
        return len(self.finished)
