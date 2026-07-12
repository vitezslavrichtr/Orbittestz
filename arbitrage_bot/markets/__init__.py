"""Tržní adaptéry. Engine pracuje jen s `MarketAdapter` rozhraním."""
from .base import MarketAdapter, OrderResult
from .registry import build_adapters

__all__ = ["MarketAdapter", "OrderResult", "build_adapters"]
