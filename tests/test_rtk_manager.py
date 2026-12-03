import importlib.util
from pathlib import Path
import sys
import threading
import time
import types
import unittest
from unittest.mock import patch

# 为避免测试环境依赖 FastAPI，直接按文件加载被测模块。
_fake_station_module = types.ModuleType("app.core.station")
_fake_station_module.RTKBaseStation = object
sys.modules.setdefault("app.core.station", _fake_station_module)

_rtk_manager_path = (
    Path(__file__).resolve().parents[1] / "app" / "web" / "services" / "rtk_manager.py"
)
_spec = importlib.util.spec_from_file_location("rtk_manager_under_test", _rtk_manager_path)
if _spec is None or _spec.loader is None:
    raise RuntimeError("无法加载 rtk_manager 模块")
rtk_manager = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(rtk_manager)


class FakeStation:
    instances = []

    def __init__(self):
        self.started = 0
        self._stop_event = threading.Event()
        FakeStation.instances.append(self)

    def start(self):
        self.started += 1
        self._stop_event.wait(timeout=1.0)

    def stop(self):
        self._stop_event.set()

    def get_status(self):
        return {}


class SlowStartThread(threading.Thread):
    def start(self):
        # 放大并发窗口，稳定复现并发 start 竞争。
        time.sleep(0.05)
        super().start()


class RTKManagerConcurrencyTests(unittest.TestCase):
    def setUp(self):
        FakeStation.instances = []

    def test_start_service_only_allows_one_concurrent_success(self):
        manager = rtk_manager.RTKManager()
        caller_count = 8
        start_gate = threading.Barrier(caller_count)
        result_lock = threading.Lock()
        results = []
        real_thread = threading.Thread

        with patch.object(rtk_manager, "RTKBaseStation", FakeStation), patch.object(
            rtk_manager.threading, "Thread", SlowStartThread
        ):
            def invoke_start():
                start_gate.wait()
                started = manager.start_service()
                with result_lock:
                    results.append(started)

            callers = [real_thread(target=invoke_start) for _ in range(caller_count)]
            for caller in callers:
                caller.start()
            for caller in callers:
                caller.join()

            self.assertEqual(sum(results), 1)
            self.assertEqual(len(FakeStation.instances), 1)
            self.assertEqual(FakeStation.instances[0].started, 1)
            self.assertTrue(manager.is_running())

            self.assertTrue(manager.stop_service())
            self.assertFalse(manager.is_running())


if __name__ == "__main__":
    unittest.main()
