"""Testy výpočtu čistého zisku — nejcitlivější místo aplikace."""
from datetime import datetime, timezone

import pytest

from arbitrage_bot.models import Sale
from arbitrage_bot.profit import (compute_net_profit, is_profitable,
                                  median_sale_price)


def test_net_profit_basic():
    # Koupím za 100, prodám za 130, sell fee 5 %, slippage 2,5 %, buy fee 0.
    b = compute_net_profit(
        buy_price=100, sell_price=130,
        buy_fee_pct=0.0, sell_fee_pct=0.05, slippage_reserve_pct=0.025,
    )
    # net = 130 - 100 - 0 - 6.5 - 2.5 = 21.0 → 21 %
    assert b.sell_fee == pytest.approx(6.5)
    assert b.slippage_reserve == pytest.approx(2.5)
    assert b.net_abs == pytest.approx(21.0)
    assert b.net_pct == pytest.approx(0.21)


def test_net_profit_includes_buy_fee():
    b = compute_net_profit(
        buy_price=50, sell_price=60,
        buy_fee_pct=0.02, sell_fee_pct=0.06, slippage_reserve_pct=0.03,
    )
    # buy_fee = 1.0, sell_fee = 3.6, slippage = 1.5
    # net = 60 - 50 - 1.0 - 3.6 - 1.5 = 3.9
    assert b.net_abs == pytest.approx(3.9)
    assert b.net_pct == pytest.approx(3.9 / 50)


def test_threshold_gate():
    b = compute_net_profit(
        buy_price=100, sell_price=112,
        buy_fee_pct=0.0, sell_fee_pct=0.06, slippage_reserve_pct=0.025,
    )
    # net = 112 - 100 - 6.72 - 2.5 = 2.78 → 2,78 %  (pod prahem 10 %)
    assert not is_profitable(b, 0.10)
    assert is_profitable(b, 0.02)


def test_high_fee_market_needs_bigger_spread():
    # Steam-like 15 % fee: i 20% hrubý rozdíl nestačí na 10 % čistý.
    b = compute_net_profit(
        buy_price=100, sell_price=120,
        buy_fee_pct=0.0, sell_fee_pct=0.15, slippage_reserve_pct=0.025,
    )
    # net = 120 - 100 - 18 - 2.5 = -0.5 → ztráta
    assert b.net_pct < 0
    assert not is_profitable(b, 0.10)


def test_zero_buy_price_raises():
    with pytest.raises(ValueError):
        compute_net_profit(buy_price=0, sell_price=10,
                           buy_fee_pct=0, sell_fee_pct=0, slippage_reserve_pct=0)


def _sale(p):
    return Sale(market="x", market_hash_name="i", price=p, currency="EUR",
               sold_at=datetime.now(timezone.utc))


def test_median_is_robust_to_outlier():
    # Jeden extrémní pattern-prodej nesmí nafouknout medián.
    sales = [_sale(10), _sale(11), _sale(9), _sale(1000)]
    assert median_sale_price(sales) == pytest.approx(10.5)


def test_median_none_when_empty():
    assert median_sale_price([]) is None
