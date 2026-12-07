import unittest
import importlib.util
from pathlib import Path
import sys
import types


def _load_rtk_manager_module():
    # Inject minimal stubs so this test can run without full project deps.
    if "app" not in sys.modules:
        app_module = types.ModuleType("app")
        app_module.__path__ = []
        sys.modules["app"] = app_module
    if "app.core" not in sys.modules:
        core_module = types.ModuleType("app.core")
        core_module.__path__ = []
        sys.modules["app.core"] = core_module
    if "app.core.station" not in sys.modules:
        station_module = types.ModuleType("app.core.station")

        class _DummyStation:
            def start(self):
                return False

            def stop(self):
                return None

        station_module.RTKBaseStation = _DummyStation
        sys.modules["app.core.station"] = station_module

    project_root = Path(__file__).resolve().parents[1]
    module_path = project_root / "app" / "web" / "services" / "rtk_manager.py"
    spec = importlib.util.spec_from_file_location("rtk_manager_under_test", module_path)
    if spec is None or spec.loader is None:
        raise RuntimeError("Failed to load rtk_manager module")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


rtk_manager = _load_rtk_manager_module()


class _ImmediateExitStation:
    """Simulates a station that exits immediately."""

    def start(self):
        return False

    def stop(self):
        return None

    def get_status(self):
        return {}


class _ImmediateThread:
    """
    Synchronous Thread substitute.

    It reproduces the race where the worker exits before start_service returns.
    """

    def __init__(self, target, args=(), name=None, daemon=None):
        self._target = target
        self._args = args
        self._alive = False

    def start(self):
        self._alive = True
        try:
            self._target(*self._args)
        finally:
            self._alive = False

    def is_alive(self):
        return self._alive

    def join(self, timeout=None):
        return None


class RTKManagerRaceConditionTests(unittest.TestCase):
    def setUp(self):
        self._orig_station = rtk_manager.RTKBaseStation
        self._orig_thread = rtk_manager.threading.Thread
        rtk_manager.RTKBaseStation = _ImmediateExitStation
        rtk_manager.threading.Thread = _ImmediateThread

    def tearDown(self):
        rtk_manager.RTKBaseStation = self._orig_station
        rtk_manager.threading.Thread = self._orig_thread

    def test_fast_exit_does_not_leave_running_stuck_true(self):
        manager = rtk_manager.RTKManager()

        self.assertTrue(manager.start_service())
        self.assertFalse(
            manager.is_running(),
            "running should not stay True after fast worker exit",
        )

        status = manager.get_status()
        self.assertFalse(status["running"])
        self.assertFalse(status["thread_alive"])

    def test_service_can_restart_after_fast_exit(self):
        manager = rtk_manager.RTKManager()

        self.assertTrue(manager.start_service())
        self.assertFalse(manager.is_running())

        # If running is incorrectly stuck True, this would return False.
        self.assertTrue(manager.start_service())


if __name__ == "__main__":
    unittest.main()
