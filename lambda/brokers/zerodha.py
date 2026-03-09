"""
brokers/zerodha.py
====================
Zerodha Kite Connect — Personal API (Free, since March 2025).

This file implements all Zerodha-specific calls.
The router.py imports this via BROKER_MAP — never import directly.

PLAN REFERENCES (Strategy Plan v2):
  Sheet 2 Phase 2: register app at developers.kite.trade, set redirect URL
  Sheet 2 Phase 3: kite.holdings(), kite.positions(), kite.margins()
  Sheet 2 Phase 4: kite.place_order() LIMIT/MARKET, kite.cancel_order()
  Sheet 4 Code Examples: handle_order() code exactly as shown

"""