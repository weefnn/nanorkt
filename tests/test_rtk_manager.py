import threading
import time
import unittest
import importlib.util
import sys
import types
from pathlib import Path
from unittest.mock import patch

# 为被测模块注入最小依赖桩，避免导入完整运行时依赖（fastapi/pydantic 等）
app_pkg = types.ModuleType("app")
app_pkg.__path__ = []  # type: ignore[attr-defined]
core_pkg = types.ModuleType("app.core")
core_pkg.__path__ = []  # type: ignore[attr-defined]
station_pkg = types.ModuleType("app.core.station")
station_pkg.RTKBaseStation = object
sys.modules.setdefault("app", app_pkg)
sys.modules["app.core"] = core_pkg
sys.modules["app.core.station"] = station_pkg

_MODULE_PATH = Path(__file__).resolve().parents[1] / "app" / "web" / "services" / "rtk_manager.py"
_SPEC = importlib.util.spec_from_file_location("rtk_manager_module", _MODULE_PATH)
rtk_manager_module = importlib.util.module_from_spec(_SPEC)
assert _SPEC and _SPEC.loader
_SPEC.loader.exec_module(rtk_manager_module)


class DummyStation:
    def start(self) -> None:
        return None

    def stop(self) -> None:
        return None

    def get_status(self) -> dict:
        return {"dummy": True}


class SlowStartThread:
    def __init__(self, target=None, args=(), kwargs=None, name=None, daemon=None):
        self._target = target
        self._args = args
        self._kwargs = kwargs or {}
        self.name = name
        self.daemon = daemon
        self._alive = False

    def start(self) -> None:
        # 拉长 start() 调用窗口，稳定复现并发 start 竞争场景
        time.sleep(0.05)
        self._alive = True

    def is_alive(self) -> bool:
        return self._alive

    def join(self, timeout=None) -> None:
        self._alive = False


class RTKManagerConcurrencyTests(unittest.TestCase):
    def test_concurrent_start_only_one_succeeds(self) -> None:
        manager = rtk_manager_module.RTKManager()
        barrier = threading.Barrier(3)
        results = []
        errors = []
        real_thread = threading.Thread

        def worker() -> None:
            try:
                barrier.wait(timeout=1)
                results.append(manager.start_service())
            except Exception as exc:  # pragma: no cover - 仅用于调试并发异常
                errors.append(exc)

        with patch.object(rtk_manager_module, "RTKBaseStation", DummyStation), patch.object(
            rtk_manager_module.threading, "Thread", SlowStartThread
        ):
            t1 = real_thread(target=worker)
            t2 = real_thread(target=worker)
            t1.start()
            t2.start()
            barrier.wait(timeout=1)
            t1.join(timeout=1)
            t2.join(timeout=1)

            # 清理状态，避免影响其他测试
            manager.stop_service()

        self.assertFalse(errors)
        self.assertEqual(sorted(results), [False, True])

    def test_start_thread_receives_bound_station_instance(self) -> None:
        manager = rtk_manager_module.RTKManager()

        with patch.object(rtk_manager_module, "RTKBaseStation", DummyStation), patch.object(
            rtk_manager_module.threading, "Thread", SlowStartThread
        ):
            started = manager.start_service()
            self.assertTrue(started)
            self.assertIsInstance(manager.station, DummyStation)
            self.assertEqual(len(manager.thread._args), 1)
            self.assertIs(manager.thread._args[0], manager.station)


if __name__ == "__main__":
    unittest.main()
