"""A trade of arcanes must take the right rank out of the stock and the market listing."""
import os
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from arcane_catalog import ArcaneCatalog, ArcaneInfo, ArcaneStock
from trade_scanner import TradedItem


def _listing(order_id, quantity, rank):
    return SimpleNamespace(order_id=order_id, quantity=quantity, rank=rank, platinum=20, visible=True, item_id="id1")


class ArcaneTradeTests(unittest.TestCase):
    def _run(self, tmp, listings, stock_rows):
        from main import App
        catalog = ArcaneCatalog(Path(tmp) / "cat.json")
        catalog.arcanes = {"primary_deadhead": ArcaneInfo("primary_deadhead", "Primary Deadhead", "id1", 5)}
        stock = ArcaneStock(Path(tmp) / "stock.json")
        for rank, quantity in stock_rows:
            stock.set_quantity("primary_deadhead", rank, quantity)
        existing = {}
        for listing in listings:
            existing["primary_deadhead"] = listing
            existing[f"primary_deadhead@{listing.rank}"] = listing
        api = Mock()
        api.get_existing_sell_listing_map.return_value = existing
        api.get_item_id.return_value = "id1"
        api.delete_order.return_value = True
        page = SimpleNamespace(catalog=catalog, stock=stock, reload=Mock())
        ui = Mock()
        ui.dashboard = SimpleNamespace(arcanes_page=page)
        ui.invoke = lambda fn, **kwargs: fn()
        app = SimpleNamespace(
            api=api, ui=ui, account_store=Mock(), _combine_parts_into_sets=lambda counts, _map: counts,
            _take_sold_set_parts=lambda *a: None, _traded_arcane_rank=App._traded_arcane_rank,
        )
        app.account_store.display_name = lambda slug: slug
        import config
        old = (config.ENABLE_LIVE_LISTING, config.LISTING_REQUEST_DELAY_MIN_SECONDS, config.LISTING_REQUEST_DELAY_MAX_SECONDS)
        config.ENABLE_LIVE_LISTING, config.LISTING_REQUEST_DELAY_MIN_SECONDS, config.LISTING_REQUEST_DELAY_MAX_SECONDS = True, 0, 0
        try:
            item = TradedItem("Primary Deadhead", "primary_deadhead", 0, 100, "primary deadhead")
            App._decrement_listings_after_trade(app, [item])
        finally:
            config.ENABLE_LIVE_LISTING, config.LISTING_REQUEST_DELAY_MIN_SECONDS, config.LISTING_REQUEST_DELAY_MAX_SECONDS = old
        return app, stock

    def test_the_listed_rank_loses_one_copy_in_stock_and_on_the_market(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, stock = self._run(tmp, [_listing("o5", 2, 5)], [(0, 1), (5, 2)])
            quantities = {(r.slug, r.rank): r.quantity for r in stock.sorted_rows()}
            self.assertEqual(quantities, {("primary_deadhead", 0): 1, ("primary_deadhead", 5): 1})
            app.api.update_order_price.assert_called_once()
            self.assertEqual(app.api.update_order_price.call_args.kwargs["quantity"], 1)

    def test_a_last_copy_deletes_the_listing(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, stock = self._run(tmp, [_listing("o5", 1, 5)], [(5, 1)])
            app.api.delete_order.assert_called_once_with("o5")
            self.assertEqual(stock.sorted_rows(), [])

    def test_an_unclear_rank_changes_nothing(self):
        with tempfile.TemporaryDirectory() as tmp:
            app, stock = self._run(tmp, [], [(0, 1), (5, 1)])
            self.assertEqual(len(stock.sorted_rows()), 2)
            app.api.delete_order.assert_not_called()
            app.api.update_order_price.assert_not_called()

    def test_the_only_owned_rank_is_used_when_nothing_is_listed(self):
        with tempfile.TemporaryDirectory() as tmp:
            _app, stock = self._run(tmp, [], [(5, 2)])
            self.assertEqual([(r.rank, r.quantity) for r in stock.sorted_rows()], [(5, 1)])


if __name__ == "__main__":
    unittest.main()
