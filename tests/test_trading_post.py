"""Trading Post: unsent listing edits, and removing some or all of a listing (fake market only)."""
import inspect
import os
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QTimer
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QPushButton

import config
import main
import qt_ui
from account_store import AccountStore

_app = QApplication.instance() or QApplication([])

BARREL = "lex_prime_barrel"
RECEIVER = "lex_prime_receiver"
SET = "lex_prime_set"


class FakeMarket:
    """The account's sell orders, behind the real listing update and delete code."""

    def __init__(self, **quantities):
        self.orders = {
            slug: main.ExistingListing("order_" + slug, slug, "id_" + slug, 10, quantity, True)
            for slug, quantity in quantities.items()
        }
        self.updates, self.deletes = [], []

    def ensure_item_id_manifest(self):
        pass

    def get_existing_sell_listing_map(self):
        return dict(self.orders)

    def update_order_price(self, order_id, platinum, quantity=1, visible=True):
        slug = order_id[len("order_"):]
        self.updates.append((slug, platinum, quantity, visible))
        self.orders[slug] = main.ExistingListing(order_id, slug, "id_" + slug, platinum, quantity, visible)

    def delete_order(self, order_id):
        slug = order_id[len("order_"):]
        self.deletes.append(slug)
        return self.orders.pop(slug, None) is not None

    def quantity(self, slug):
        return self.orders[slug].quantity if slug in self.orders else 0


class TradingPostCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "account.json"
        for name, value in (
            ("ENABLE_LIVE_LISTING", True), ("ACCOUNT_STATE_PATH", self.path),
            ("LISTING_REQUEST_DELAY_MIN_SECONDS", 0), ("LISTING_REQUEST_DELAY_MAX_SECONDS", 0),
        ):
            patcher = patch.object(config, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target, name, value in ((QMessageBox, "question", QMessageBox.StandardButton.Yes),):
            patcher = patch.object(target, name, return_value=value)
            self.question = patcher.start()
            self.addCleanup(patcher.stop)

    def open(self, **quantities):
        self.market = FakeMarket(**quantities)
        self.store = AccountStore(self.path)
        self.store.replace_listings(self.market.get_existing_sell_listing_map())
        runner = main.App.__new__(main.App)
        runner.api, runner.account_store = self.market, self.store
        callbacks = {name: Mock(return_value={}) for name in inspect.signature(qt_ui.Dashboard).parameters
                     if name.startswith("on_")}
        self.delete_one = Mock(side_effect=runner._delete_wfm_listing)
        callbacks.update(
            on_refresh=runner._refresh_account_store_from_wfm,
            on_update_prices=runner._bulk_update_listing_prices,
            on_delete_listing=self.delete_one,
            on_delete_listings=runner._delete_wfm_listings,
            on_price_preview=lambda urls, _strategy: {
                url: {"lowest": 8, "price": 9, "most_common": 9, "highest": 12} for url in urls},
        )
        self.window = qt_ui.Dashboard(self.store, **callbacks)
        self.addCleanup(self.window.deleteLater)
        self.window._notify = Mock()
        return self.window

    def wait(self):
        end = time.monotonic() + 10
        while self.window._background_busy and time.monotonic() < end:
            _app.processEvents()
            time.sleep(0.01)
        self.assertFalse(self.window._background_busy)
        _app.processEvents()

    def cell(self, slug, column):
        return self.window.table.cellWidget(self.window._row_of(slug), column)

    def name(self, slug):
        return self.window.table.item(self.window._row_of(slug), 1)

    def type_into(self, editor, text):
        editor.edit.selectAll()
        QTest.keyClicks(editor.edit, text)

    def refresh(self):
        self.window._refresh()
        self.wait()

    def notices(self):
        return " ".join(str(call.args[0]) for call in self.window._notify.call_args_list)


class UnsentEditTests(TradingPostCase):
    def test_typed_quantity_ticks_the_row_and_is_marked_unsent(self):
        self.open(**{BARREL: 2, RECEIVER: 1})
        self.type_into(self.cell(BARREL, 3), "5")
        self.assertTrue(self.cell(BARREL, 0).isChecked())
        self.assertFalse(self.cell(RECEIVER, 0).isChecked())
        self.assertTrue(self.name(BARREL).font().italic())
        self.assertIn("quantity 2 \u2192 5", self.name(BARREL).toolTip())
        self.assertIn("1 unsent", self.window.selection_feedback.text())
        self.assertEqual(self.market.updates, [])

    def test_edits_survive_refresh_and_are_not_sent(self):
        self.open(**{BARREL: 2})
        self.cell(BARREL, 3).plus.click()
        self.type_into(self.cell(BARREL, 7), "33")
        self.cell(BARREL, 8).setCurrentText("hidden")
        self.cell(BARREL, 8).activated.emit(1)
        self.refresh()
        self.assertEqual(self.cell(BARREL, 3).value(), 3)
        self.assertEqual(self.cell(BARREL, 7).value(), 33)   # the preset does not replace a typed price
        self.assertFalse(self.cell(BARREL, 8).currentData())
        self.assertTrue(self.cell(BARREL, 0).isChecked())
        self.assertTrue(self.name(BARREL).font().italic())
        self.assertEqual(self.market.updates, [])

    def test_update_selected_sends_the_edit_and_clears_the_mark(self):
        self.open(**{BARREL: 2})
        self.type_into(self.cell(BARREL, 3), "5")
        self.window._update_selected()
        self.wait()
        self.assertEqual(self.market.quantity(BARREL), 5)
        self.assertEqual(self.window._unsent, {})
        self.assertFalse(self.name(BARREL).font().italic())
        self.assertNotIn("unsent", self.window.selection_feedback.text())

    def test_failed_update_keeps_the_edit(self):
        self.open(**{BARREL: 2})
        self.type_into(self.cell(BARREL, 3), "5")
        with patch.object(config, "ENABLE_LIVE_LISTING", False):
            self.window._update_selected()
            self.wait()
        self.assertEqual(self.cell(BARREL, 3).value(), 5)
        self.assertTrue(self.name(BARREL).font().italic())

    def test_edit_is_dropped_with_a_warning_when_the_listing_changed(self):
        self.open(**{BARREL: 5})
        self.type_into(self.cell(BARREL, 3), "8")
        self.market.update_order_price("order_" + BARREL, 10, quantity=4)   # one sold meanwhile
        self.refresh()
        self.assertEqual(self.cell(BARREL, 3).value(), 4)
        self.assertEqual(self.window._unsent, {})
        self.assertIn("unsent edit was dropped", self.notices())

    def test_stepping_back_to_the_listed_quantity_clears_the_mark(self):
        self.open(**{BARREL: 2})
        self.cell(BARREL, 3).plus.click()
        self.cell(BARREL, 3).minus.click()
        self.assertEqual(self.window._unsent, {})
        self.assertFalse(self.name(BARREL).font().italic())


class RemoveFromListingTests(TradingPostCase):
    def delete(self, slug, count, sold, button=None):
        """Press Delete and answer the real "how many" dialog."""
        def answer():
            dialog = _app.activeModalWidget()
            editor = dialog.table.cellWidget(0, 2)
            editor.selectAll()
            QTest.keyClicks(editor, str(count))
            label = button or ("Yes, add to Sales" if sold else "No, not sold")
            next(b for b in dialog.findChildren(QPushButton) if b.text() == label).click()

        QTimer.singleShot(0, answer)
        self.window._delete_one(slug)
        self.wait()

    def owned(self, slug):
        item = self.store.items.get(slug)
        return item.quantity if item else 0

    def test_partial_sold_lowers_the_listing_without_deleting(self):
        self.open(**{BARREL: 3})
        self.delete(BARREL, 1, sold=True)
        self.assertEqual(self.market.quantity(BARREL), 2)
        self.assertEqual(self.market.deletes, [])
        self.delete_one.assert_not_called()   # nothing to delete, so no delete call at all
        self.assertEqual(self.owned(BARREL), 2)
        self.assertEqual([(s["url_name"], s["count"]) for s in self.store.sales], [(BARREL, 1)])

    def test_partial_not_sold_lowers_the_listing_and_item_list(self):
        self.open(**{BARREL: 3})
        self.delete(BARREL, 1, sold=False)
        self.assertEqual(self.market.quantity(BARREL), 2)
        self.assertEqual(self.market.deletes, [])
        self.assertEqual(self.owned(BARREL), 2)
        self.assertEqual(self.store.sales, [])

    def test_partial_not_sold_can_keep_the_item_list(self):
        self.open(**{BARREL: 3})
        self.question.side_effect = [QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No]
        self.delete(BARREL, 2, sold=False)
        self.assertEqual(self.market.quantity(BARREL), 1)
        self.assertEqual(self.owned(BARREL), 3)

    def test_removing_all_deletes_the_listing(self):
        for sold in (True, False):
            with self.subTest(sold=sold):
                self.path.unlink(missing_ok=True)
                self.open(**{BARREL: 2})
                self.delete(BARREL, 2, sold=sold)
                self.assertEqual(self.market.deletes, [BARREL])
                self.assertNotIn(BARREL, self.store.listings)
                self.assertNotIn(BARREL, self.store.items)
                self.assertEqual(len(self.store.sales), 1 if sold else 0)

    def test_removing_all_listed_keeps_the_unlisted_copies(self):
        self.open(**{BARREL: 2})
        self.store.set_item(BARREL, BARREL, "Lex Prime Barrel", 5)
        self.delete(BARREL, 2, sold=False)
        self.assertEqual(self.owned(BARREL), 3)

    def test_cancel_and_closing_the_dialog_remove_nothing(self):
        self.open(**{BARREL: 3})
        self.delete(BARREL, 1, sold=False, button="Cancel")
        QTimer.singleShot(0, lambda: _app.activeModalWidget().close())
        self.window._delete_one(BARREL)
        self.wait()
        self.assertEqual((self.market.quantity(BARREL), self.market.deletes, self.market.updates), (3, [], []))
        self.assertEqual(self.owned(BARREL), 3)

    def test_part_needed_by_a_listed_set_stays_on_the_item_list(self):
        self.open(**{BARREL: 1, SET: 1})
        catalog = self.window.owned_inventory.catalog
        status = SimpleNamespace(parts=[SimpleNamespace(slug=BARREL, needed=1)])
        with patch.object(catalog, "status_for", side_effect=lambda slug, owned: status if slug == SET else None):
            self.delete(BARREL, 1, sold=False)
        self.assertEqual(self.market.deletes, [BARREL])
        self.assertEqual(self.owned(BARREL), 1)

    def test_delete_selected_lowers_each_listing_by_its_count(self):
        self.open(**{BARREL: 3, RECEIVER: 2})
        self.cell(BARREL, 0).setChecked(True)
        self.cell(RECEIVER, 0).setChecked(True)
        with patch.object(qt_ui, "_ask_removed", return_value=([], {BARREL: 1, RECEIVER: 2})):
            self.window._delete_selected()
            self.wait()
        self.assertEqual(self.market.quantity(BARREL), 2)
        self.assertEqual(self.market.deletes, [RECEIVER])
        self.assertEqual((self.owned(BARREL), self.owned(RECEIVER)), (2, 0))


if __name__ == "__main__":
    unittest.main()
