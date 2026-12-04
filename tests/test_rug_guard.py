"""Tests for RugGuard Scout.

Live tests hit the PUBLIC CoinGecko API + Solana RPC (both reachable without
a key). Key-gated paths are tested with fixtures. Run: python -m unittest
discover -s tests -v
"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from rug_guard.scoring import score_token, verdict_for  # noqa: E402
from rug_guard.solana_rpc import base58_encode  # noqa: E402
from rug_guard.memo import render_memo, render_brief  # noqa: E402
from rug_guard.scout import _mint_from_relationships, _parse_created_at  # noqa: E402
from rug_guard.coingecko import CoinGeckoClient  # noqa: E402
from rug_guard.solana_rpc import SolanaRpc  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(__file__), "..", "data", "fixtures")


class TestScoring(unittest.TestCase):
    def test_clean_token_passes(self):
        rep = score_token({
            "mint_authority": None, "freeze_authority": None,
            "top10_share_pct": 12.0, "liquidity_usd": 250_000,
            "pool_age_minutes": 500, "fdv_usd": 1_000_000,
            "price_change_24h_pct": 3.0,
        })
        self.assertEqual(rep.verdict, "PASS")
        self.assertEqual(rep.score, 0)

    def test_live_mint_authority_is_30(self):
        rep = score_token({"mint_authority": "ABC123", "freeze_authority": None,
                           "top10_share_pct": 10.0, "liquidity_usd": 100_000})
        self.assertEqual(rep.score, 30)
        self.assertEqual(rep.verdict, "CAUTION")
        self.assertTrue(any(f.rule == "mint_authority_live" for f in rep.findings))

    def test_rug_profile_avoids(self):
        rep = score_token({
            "mint_authority": "ABC", "freeze_authority": "DEF",
            "top10_share_pct": 82.0, "liquidity_usd": 500,
            "pool_age_minutes": 12, "fdv_usd": 50_000_000,
            "price_change_24h_pct": -90.0,
        })
        self.assertEqual(rep.verdict, "AVOID")
        self.assertGreaterEqual(rep.score, 60)

    def test_verdict_boundaries(self):
        self.assertEqual(verdict_for(0), "PASS")
        self.assertEqual(verdict_for(29), "PASS")
        self.assertEqual(verdict_for(30), "CAUTION")
        self.assertEqual(verdict_for(59), "CAUTION")
        self.assertEqual(verdict_for(60), "AVOID")
        self.assertEqual(verdict_for(100), "AVOID")

    def test_missing_data_scores_uncertainty_not_zero(self):
        # Missing authority/holder data is itself a risk: small penalty,
        # still PASS, but the memo must say what could not be verified.
        rep = score_token({})
        self.assertEqual(rep.score, 20)  # 10 mint + 5 freeze + 5 holders
        self.assertEqual(rep.verdict, "PASS")
        self.assertIn("mint_authority", rep.sources_missing)
        self.assertIn("holder_concentration", rep.sources_missing)


class TestBase58(unittest.TestCase):
    def test_known_vector(self):
        # 32 zero bytes -> 32 '1's
        self.assertEqual(base58_encode(bytes(32)), "1" * 32)
        # Canonical base58 vectors (verified by independent round-trip):
        # b"Hello World" -> "JxF12TrwUP45BMd", b"Hello world" -> "JxF12TrwXzT5jvT"
        self.assertEqual(base58_encode(b"Hello World"), "JxF12TrwUP45BMd")
        self.assertEqual(base58_encode(b"Hello world"), "JxF12TrwXzT5jvT")
        self.assertEqual(base58_encode(b""), "")


class TestParsing(unittest.TestCase):
    def test_mint_from_relationships(self):
        pool = {"relationships": {"base_token": {"data": {"id": "solana_DET7abc"}}}}
        self.assertEqual(_mint_from_relationships(pool), "DET7abc")

    def test_parse_created_at(self):
        dt = _parse_created_at("2026-12-04T05:36:14Z")
        self.assertIsNotNone(dt)
        self.assertEqual(dt.year, 2026)

    def test_new_pools_fixture_shape(self):
        with open(os.path.join(FIXTURES, "new_pools_public.json")) as fh:
            data = json.load(fh)
        self.assertGreater(len(data["data"]), 0)
        attrs = data["data"][0]["attributes"]
        for key in ("address", "name", "pool_created_at", "fdv_usd", "reserve_in_usd"):
            self.assertIn(key, attrs)


class TestMemo(unittest.TestCase):
    def test_memo_renders_and_traces_sources(self):
        from rug_guard.scoring import RiskReport
        risk = score_token({"mint_authority": "ABC", "liquidity_usd": 500})
        md, payload = render_memo({"name": "TEST", "mint": "MINT123"}, risk,
                                  {"mint_authority": "ABC", "liquidity_usd": 500})
        self.assertIn("TEST", md)
        # 30 (live mint) + 25 (liquidity $500) + 5 (freeze unverified)
        # + 5 (holders unverified) = 65 -> AVOID
        self.assertIn("AVOID", md)
        self.assertIn("Data by CoinGecko API", md)
        self.assertEqual(payload["verdict"], "AVOID")
        self.assertEqual(payload["score"], 65)
        self.assertEqual(payload["score"], risk.score)

    def test_brief_sorts_safest_first(self):
        def _mk(name, score, verdict):
            return {"token": {"name": name, "mint": "X"}, "score": score,
                    "verdict": verdict,
                    "figures": {"liquidity_usd": 1000, "fdv_usd": 10000,
                                "mint_authority": None, "freeze_authority": None},
                    "findings": [], "sources_used": [], "sources_missing": [],
                    "generated_at": "2026-12-04T00:00:00+00:00",
                    "attribution": "Data by CoinGecko API"}
        md, payload = render_brief([_mk("RISKY", 80, "AVOID"), _mk("SAFE", 5, "PASS")])
        self.assertEqual(payload["results"][0]["token"]["name"], "SAFE")
        self.assertIn("1 PASS, 0 CAUTION, 1 AVOID", md)


@unittest.skipUnless(os.environ.get("RUGGUARD_LIVE_TESTS") == "1",
                     "live tests need RUGGUARD_LIVE_TESTS=1")
class TestLive(unittest.TestCase):
    """Live tests against the public API + Solana RPC (no key needed)."""

    def test_public_price(self):
        cg = CoinGeckoClient()
        self.assertFalse(cg.has_key)
        prices = cg.simple_price(["solana", "bitcoin"])
        self.assertIn("solana", prices)
        self.assertGreater(prices["solana"]["usd"], 0)

    def test_new_pools_live(self):
        cg = CoinGeckoClient()
        pools = cg.new_pools("solana", page=1)
        self.assertGreater(len(pools), 0)
        self.assertIn("attributes", pools[0])

    def test_solana_rpc_mint_parse(self):
        rpc = SolanaRpc()
        # Wrapped SOL mint: authorities must be None (revoked).
        mint = rpc.get_mint("So11111111111111111111111111111111111111112")
        self.assertIsNotNone(mint)
        self.assertIsNone(mint["mint_authority"])
        self.assertIsNone(mint["freeze_authority"])
        self.assertEqual(mint["decimals"], 9)

    def test_solana_rpc_largest_accounts_degrades_gracefully(self):
        # The public RPC persistently rate-limits getTokenLargestAccounts
        # from this VM (HTTP 429). The client must degrade gracefully:
        # return a list (possibly empty) and record the error, never raise.
        rpc = SolanaRpc()
        accts = rpc.get_largest_accounts(
            "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", limit=10)
        self.assertIsInstance(accts, list)
        # If the call succeeded, amounts must be sane.
        for a in accts:
            self.assertGreater(a["amount_raw"], 0)

    def test_top10_share_math(self):
        from rug_guard.scout import top10_share
        largest = [{"amount_raw": 400}, {"amount_raw": 300},
                   {"amount_raw": 200}, {"amount_raw": 100}]
        self.assertAlmostEqual(top10_share(largest, 2000), 50.0)
        self.assertIsNone(top10_share([], 2000))
        self.assertIsNone(top10_share(largest, 0))


if __name__ == "__main__":
    unittest.main()
