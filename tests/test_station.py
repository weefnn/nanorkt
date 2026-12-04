import unittest
from unittest.mock import MagicMock, patch

from app.core.exceptions import ReceiverInitError
from app.core.station import RTKBaseStation


class RTKBaseStationTests(unittest.TestCase):
    def test_initialize_receiver_returns_false_when_initializer_raises(self):
        station = RTKBaseStation()
        station.serial_reader = MagicMock(serial=object())

        with patch("app.core.station.QianxunInitializer") as initializer_cls:
            initializer_cls.return_value.initialize.side_effect = ReceiverInitError(
                "init failed"
            )

            result = station.initialize_receiver()

        self.assertFalse(result)


if __name__ == "__main__":
    unittest.main()
