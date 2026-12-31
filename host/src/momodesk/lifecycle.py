"""通过系统休眠通知管理串口和观察器。锁屏只计数，不读取屏幕内容。"""
from AppKit import NSWorkspace, NSWorkspaceWillSleepNotification, NSWorkspaceDidWakeNotification
from Foundation import NSDistributedNotificationCenter, NSObject


class Lifecycle(NSObject):
    def attach_(self, runtime):
        self.runtime = runtime
        self.sleeps = self.wakes = self.locks = 0
        center = NSWorkspace.sharedWorkspace().notificationCenter()
        center.addObserver_selector_name_object_(self, "sleep:", NSWorkspaceWillSleepNotification, None)
        center.addObserver_selector_name_object_(self, "wake:", NSWorkspaceDidWakeNotification, None)
        NSDistributedNotificationCenter.defaultCenter().addObserver_selector_name_object_(
            self, "lock:", "com.apple.screenIsLocked", None)

    def sleep_(self, notification):
        self.sleeps += 1
        self.runtime.commands.put(("sleep", None))

    def wake_(self, notification):
        self.wakes += 1
        self.runtime.commands.put(("wake", None))

    def lock_(self, notification):
        self.locks += 1

    def detach(self):
        NSWorkspace.sharedWorkspace().notificationCenter().removeObserver_(self)
        NSDistributedNotificationCenter.defaultCenter().removeObserver_(self)
