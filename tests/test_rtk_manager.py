import threading
import time
import unittest
from unittest.mock import patch

from app.web.services.rtk_manager import RTKManager, reset_manager


class RTKManagerConcurrencyTest(unittest.TestCase):
    def tearDown(self) -> None:
        reset_manager()

    def test_concurrent_start_only_creates_one_station(self) -> None:
        gate = threading.Event()
        created = []
        created_lock = threading.Lock()

        class FakeStation:
            def __init__(self) -> None:
                self.stop_calls = 0

            def start(self) -> bool:
                gate.wait(timeout=2.0)
                return True

            def stop(self) -> None:
                self.stop_calls += 1
                gate.set()

            def get_status(self) -> dict:
                return {"fake_station": True}

        def station_factory() -> FakeStation:
            station = FakeStation()
            with created_lock:
                created.append(station)
            return station

        manager = RTKManager()
        barrier = threading.Barrier(3)
        results = []

        def start_worker() -> None:
            barrier.wait()
            results.append(manager.start_service())

        t1 = threading.Thread(target=start_worker)
        t2 = threading.Thread(target=start_worker)
        t1.start()
        t2.start()

        with patch("app.web.services.rtk_manager.RTKBaseStation", side_effect=station_factory):
            barrier.wait()
            t1.join(timeout=2.0)
            t2.join(timeout=2.0)

            self.assertEqual(results.count(True), 1)
            self.assertEqual(results.count(False), 1)
            self.assertEqual(len(created), 1)

            self.assertTrue(manager.stop_service())

        time.sleep(0.05)
        self.assertFalse(manager.is_running())


if __name__ == "__main__":
    unittest.main()
