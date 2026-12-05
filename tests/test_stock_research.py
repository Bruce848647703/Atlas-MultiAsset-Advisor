from invest_agent.equity import research


def test_stock_universe_loads():
    stocks = research.load_stocks()
    assert len(stocks) >= 40
    assert all(s.market == "CN" for s in stocks)
    assert len({s.sector for s in stocks}) >= 8


def test_synthetic_panel_is_deterministic():
    stocks = research.load_stocks()[:8]
    a = research.stock_panel(stocks, "synthetic", n_months=48)
    b = research.stock_panel(stocks, "synthetic", n_months=48)
    assert a[0].equals(b[0])
    assert a[1].equals(b[1])
    assert a[2] == "synthetic"
    assert len(a[0]) == 48


def test_screen_c4_respects_sector_limit():
    out = research.screen_stocks("C4", provider_name="synthetic", top_n=12,
                                 min_adv=0, sector_limit=2)
    assert out["available"] is True
    assert out["direct_stock_allowed"] is True
    assert 5 <= out["n_candidates"] <= 12
    assert all(v <= 2 for v in out["sector_counts"].values())
    assert out["candidates"][0]["score"] >= out["candidates"][-1]["score"]
    json_roundtrip = __import__("json").dumps(out)
    assert "candidates" in json_roundtrip


def test_screen_is_deterministic():
    a = research.screen_stocks("C4", top_n=8, min_adv=0)
    b = research.screen_stocks("C4", top_n=8, min_adv=0)
    assert a["candidates"] == b["candidates"]


def test_low_tier_has_no_direct_stock_candidates():
    out = research.screen_stocks("C1", top_n=8, min_adv=0)
    assert out["direct_stock_allowed"] is False
    assert out.get("available") is False or out.get("n_candidates", 0) == 0


def test_liquidity_filter_excludes_everything():
    out = research.screen_stocks("C4", top_n=8, min_adv=10**15)
    assert out["available"] is False
    assert any(e["reason"] == "low_liquidity" for e in out["excluded"])


def test_screen_as_of_truncates_price_history():
    from datetime import date

    asof = date(date.today().year - 2, 12, 31)
    cut = research.screen_stocks("C4", provider_name="synthetic", top_n=10,
                                 min_adv=0, as_of=asof)
    full = research.screen_stocks("C4", provider_name="synthetic", top_n=10,
                                  min_adv=0)
    assert cut["available"] is True
    assert cut["as_of"] == f"{asof.year}-12"
    assert (cut["candidates"][0]["history_months"] <
            full["candidates"][0]["history_months"])
