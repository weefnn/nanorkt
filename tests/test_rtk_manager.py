import importlib.util
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest.mock import patch


class ImmediateExitThread:
    """测试用线程：调用 start() 时同步执行 target 并立即结束。"""

    def __init__(self, target=None, args=(), kwargs=None, name=None, daemon=None):
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}
        self._alive = False

    def start(self):
        self._alive = True
        if self._target:
            self._target(*self._args, **self._kwargs)
        self._alive = False

    def is_alive(self):
        return self._alive

    def join(self, timeout=None):
        return None


class BlockingStation:
    """测试用基站：start 阻塞，直到 stop 被调用。"""

    def __init__(self):
        self._stop_event = threading.Event()

    def start(self):
        self._stop_event.wait(timeout=1.0)
        return True

    def stop(self):
        self._stop_event.set()

    def get_status(self):
        return {}


class RTKManagerTestCase(unittest.TestCase):
    @staticmethod
    def _load_module():
        """按文件路径加载 rtk_manager，避免依赖完整 Web 运行环境。"""
        module_name = "rtk_manager_under_test"
        module_path = (
            Path(__file__).resolve().parents[1]
            / "app"
            / "web"
            / "services"
            / "rtk_manager.py"
        )

        # 提供最小依赖桩，避免导入 app.core.station 的真实依赖链
        sys.modules.setdefault("app", types.ModuleType("app"))
        sys.modules.setdefault("app.core", types.ModuleType("app.core"))
        station_module = types.ModuleType("app.core.station")
        station_module.RTKBaseStation = object
        sys.modules["app.core.station"] = station_module

        spec = importlib.util.spec_from_file_location(module_name, module_path)
        module = importlib.util.module_from_spec(spec)
        assert spec and spec.loader
        spec.loader.exec_module(module)
        return module

    def test_start_service_fails_when_thread_exits_immediately(self):
        """服务线程瞬时退出时，不应保留 running=True 的假状态。"""
        module = self._load_module()
        manager = module.RTKManager()

        with patch.object(module, "RTKBaseStation") as mock_station:
            mock_station.return_value.start.return_value = False
            with patch.object(module.threading, "Thread", ImmediateExitThread):
                started = manager.start_service()

        self.assertFalse(started)
        self.assertFalse(manager.is_running())
        self.assertIsNone(manager.station)
        self.assertIsNone(manager.thread)

    def test_start_and_stop_service_updates_state(self):
        """正常启动后可停止，状态应与线程生命周期一致。"""
        module = self._load_module()
        with patch.object(module, "RTKBaseStation", BlockingStation):
            manager = module.RTKManager()
            started = manager.start_service()
            self.assertTrue(started)

            # 等待后台线程真正进入运行态，避免调度抖动导致偶发失败
            for _ in range(30):
                if manager.thread and manager.thread.is_alive():
                    break
                time.sleep(0.01)

            self.assertTrue(manager.is_running())
            self.assertIsNotNone(manager.thread)
            self.assertTrue(manager.thread.is_alive())

            stopped = manager.stop_service()
            self.assertTrue(stopped)
            self.assertFalse(manager.is_running())
            self.assertIsNone(manager.station)
            self.assertIsNone(manager.thread)


if __name__ == "__main__":
    unittest.main()
