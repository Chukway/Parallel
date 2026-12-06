"""The trade wait loop must not adopt one-off misreads or read through dialogs."""
import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import trade_scanner
from trade_scanner import TradeScanResult, TradeScanner


def _trade(*names):
    items = [SimpleNamespace(url_name=n, display_name=n, slot_index=i) for i, n in enumerate(names)]
    return TradeScanResult(account_name_seen="me", name_verified=True, offered_items=items)


class WaitLoopTests(unittest.TestCase):
    def _scanner(self, reads, dialog_open=False):
        scanner = TradeScanner.__new__(TradeScanner)
        frames = iter(range(1000))
        scanner.grabber = SimpleNamespace(capture=lambda preprocess=False: np.zeros((4, 4, 3), np.uint8))
        shown = {"n": 0}

        def success(frame):
            shown["n"] += 1
            return shown["n"] > len(reads)          # success dialog after the last read

        scanner._is_success_dialog = success
        scanner._center_dialog_open = lambda frame: dialog_open
        queue = iter(reads)
        scanner._scan_current_trade_frame = lambda frame, known_items=None, log=False: next(queue)
        return scanner

    def _run(self, scanner, first):
        import config
        from unittest.mock import patch
        clock = {"t": 1000.0}

        def fake_time():
            clock["t"] += 1.1
            return clock["t"]

        with patch.object(config, "TRADE_SUCCESS_POLL_SECONDS", 0.0), \
                patch.object(config, "TRADE_SUCCESS_REQUIRED_HITS", 1), \
                patch.object(trade_scanner.time, "time", fake_time), \
                patch.object(trade_scanner.time, "sleep", lambda s: None):
            return scanner.wait_for_completed_trade(first, timeout_seconds=500)

    def test_a_single_misread_is_ignored(self):
        first = _trade("barrel")
        done = self._run(self._scanner([_trade("barrel"), _trade("junk"), _trade("barrel")]), first)
        self.assertEqual([i.url_name for i in done.offered_items], ["barrel"])

    def test_a_change_seen_twice_is_adopted(self):
        first = _trade("barrel")
        done = self._run(self._scanner([_trade("barrel", "stock"), _trade("barrel", "stock")]), first)
        self.assertEqual([i.url_name for i in done.offered_items], ["barrel", "stock"])

    def test_nothing_is_read_while_a_dialog_covers_the_window(self):
        first = _trade("barrel")
        scanner = self._scanner([], dialog_open=True)
        scanner._scan_current_trade_frame = Mock(side_effect=AssertionError("must not scan"))
        scanner._is_success_dialog = Mock(side_effect=[False, False, True])
        self.assertIs(self._run(scanner, first), first)


if __name__ == "__main__":
    unittest.main()
