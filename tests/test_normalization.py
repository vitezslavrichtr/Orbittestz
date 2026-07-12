"""Testy normalizace názvů položek napříč trhy."""
from arbitrage_bot.normalization import canonical_name, normalization_key, same_item


def test_stattrak_variants_match():
    a = "StatTrak™ AK-47 | Redline (Field-Tested)"
    b = "Stattrak AK-47 | Redline (Field-Tested)"
    assert same_item(a, b)


def test_wear_abbreviation_matches_full():
    a = "AK-47 | Redline (FT)"
    b = "AK-47 | Redline (Field-Tested)"
    assert same_item(a, b)


def test_different_wear_do_not_match():
    a = "AK-47 | Redline (Factory New)"
    b = "AK-47 | Redline (Field-Tested)"
    assert not same_item(a, b)


def test_different_skins_do_not_match():
    a = "AK-47 | Redline (Field-Tested)"
    b = "AK-47 | Asiimov (Field-Tested)"
    assert not same_item(a, b)


def test_canonical_normalizes_stattrak_symbol():
    assert canonical_name("Stattrak AWP | Asiimov (ft)").startswith("StatTrak™")


def test_whitespace_and_case_insensitive_key():
    a = "  ak-47   |   redline  (field tested) "
    b = "AK-47 | Redline (Field-Tested)"
    assert normalization_key(a) == normalization_key(b)
