"""Testy likviditního filtru (filtr č. 2)."""
from arbitrage_bot.filters import LiquidityFilter
from arbitrage_bot.models import LiquidityStats


def stats(sales_24h, listings, rate):
    return LiquidityStats(
        market_hash_name="i", active_listings=listings,
        sales_24h=sales_24h, sales_window=sales_24h * 7, sell_through_rate=rate,
    )


def make_filter():
    return LiquidityFilter(min_sales_24h=5, min_active_listings=20, min_sell_through_rate=0.15)


def test_passes_liquid_item():
    f = make_filter()
    assert f.passes(stats(10, 50, 0.3))


def test_fails_low_sales():
    f = make_filter()
    assert not f.passes(stats(2, 50, 0.3))


def test_fails_few_listings():
    f = make_filter()
    assert not f.passes(stats(10, 5, 0.3))


def test_fails_low_sell_through():
    f = make_filter()
    assert not f.passes(stats(10, 50, 0.05))


def test_reason_lists_all_problems():
    f = make_filter()
    r = f.reason(stats(1, 3, 0.01))
    assert "prodej" in r and "nabíd" in r and "sell-through" in r


def test_score_monotonic():
    f = make_filter()
    low = f.score(stats(2, 10, 0.1))
    high = f.score(stats(40, 150, 0.6))
    assert high > low
