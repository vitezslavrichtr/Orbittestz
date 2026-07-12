"""Testy pattern blacklist filtru (filtr č. 1)."""
from arbitrage_bot.filters import PatternFilter


def make_filter(**kw):
    defaults = dict(
        name_keywords=["Case Hardened", "Fade", "Doppler", "Printstream"],
        phase_markers=["Phase 2"],
        reject_below=0.001,
        reject_above=0.90,
        whitelist_keywords=[],
    )
    defaults.update(kw)
    return PatternFilter(**defaults)


def test_blacklists_case_hardened():
    f = make_filter()
    assert f.is_blacklisted("AK-47 | Case Hardened (Field-Tested)")


def test_blacklists_fade_and_doppler():
    f = make_filter()
    assert f.is_blacklisted("Glock-18 | Fade (Factory New)")
    assert f.is_blacklisted("Karambit | Doppler (Factory New)")


def test_case_insensitive():
    f = make_filter()
    assert f.is_blacklisted("ak-47 | case hardened (ft)")


def test_allows_normal_liquid_skin():
    f = make_filter()
    assert not f.is_blacklisted("AK-47 | Redline (Field-Tested)")


def test_phase_marker_blacklisted():
    f = make_filter()
    assert f.is_blacklisted("★ Bayonet | Doppler (Factory New) Phase 2")


def test_extreme_float_rejected():
    f = make_filter()
    assert f.is_blacklisted("AK-47 | Redline (Factory New)", float_value=0.0005)
    assert f.is_blacklisted("AK-47 | Redline (Battle-Scarred)", float_value=0.95)
    assert not f.is_blacklisted("AK-47 | Redline (Field-Tested)", float_value=0.25)


def test_whitelist_overrides():
    f = make_filter(whitelist_keywords=["Fade"])
    # I když název obsahuje Fade, whitelist ho pustí.
    assert not f.is_blacklisted("Nova | Fade (Factory New)")


def test_reason_message():
    f = make_filter()
    r = f.reason("AWP | Fade (Factory New)")
    assert "fade" in r.lower()
