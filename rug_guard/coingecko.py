"""CoinGecko API client.

Base URL and key come from the environment only:
  COINGECKO_BASE_URL  default https://pro-api.coingecko.com/api/v3
  COINGECKO_API_KEY   never logged, never written anywhere except .env

If no key is set, the client falls back to the public API
(https://api.coingecko.com/api/v3) and key-gated endpoints are skipped
gracefully — the caller records which sources were unavailable.

Attribution: every output that shows CoinGecko data must say
"Data by CoinGecko API".
"""

from __future__ import annotations

import os
import time

import requests

PRO_BASE_URL = "https://pro-api.coingecko.com/api/v3"
PUBLIC_BASE_URL = "https://api.coingecko.com/api/v3"

# Endpoints that require an API key (verified live 4 Dec 2026: 401 without key).
KEY_GATED = (
    "/onchain/networks/solana/tokens/",  # /info and /pools
    "/onchain/pools/megafilter",
)


class CoinGeckoClient:
    """Thin, honest wrapper: returns parsed JSON or None on any failure.

    `last_error` / `skipped` let callers report exactly which sources were
    unavailable, so a memo never pretends a figure exists when it doesn't.
    """

    def __init__(self, base_url: str | None = None, api_key: str | None = None,
                 session: requests.Session | None = None):
        self.api_key = api_key if api_key is not None else os.environ.get("COINGECKO_API_KEY", "")
        if base_url:
            self.base_url = base_url.rstrip("/")
        elif self.api_key:
            self.base_url = os.environ.get("COINGECKO_BASE_URL", PRO_BASE_URL).rstrip("/")
        else:
            # No key: use the public API so the agent still works end to end.
            self.base_url = PUBLIC_BASE_URL
        self.session = session or requests.Session()
        self.session.headers.update({"accept": "application/json"})
        if self.api_key:
            self.session.headers.update({"x-cg-pro-api-key": self.api_key})
        self.has_key = bool(self.api_key)
        self.last_error: str | None = None
        self.calls_made = 0
        self.calls_skipped_no_key = 0
        # Set when the runtime blocks key-bearing requests to the Pro API
        # (VM Sentinel policy). The client then drops the key and continues
        # on the public API — the denied action (sending the key) is never
        # retried; only keyless public calls are made from then on.
        self.key_blocked_here = False

    # -- low level -----------------------------------------------------
    def _drop_key_and_go_public(self):
        self.key_blocked_here = True
        self.has_key = False
        self.base_url = PUBLIC_BASE_URL
        self.session.headers.pop("x-cg-pro-api-key", None)

    def get(self, path: str, params: dict | None = None) -> dict | None:
        """GET path; None on 401/404/429/5xx/network error (never raises)."""
        if not self.has_key and any(path.startswith(p) for p in KEY_GATED):
            self.calls_skipped_no_key += 1
            self.last_error = f"skipped (needs API key): {path}"
            return None
        url = f"{self.base_url}{path}"
        for attempt in range(3):
            try:
                resp = self.session.get(url, params=params or {}, timeout=25)
            except requests.RequestException as exc:
                self.last_error = f"network error: {exc}"
                return None
            self.calls_made += 1
            if resp.status_code == 200:
                self.last_error = None
                try:
                    return resp.json()
                except ValueError:
                    self.last_error = "invalid JSON"
                    return None
            if resp.status_code == 429 and attempt < 2:
                time.sleep(2 ** attempt * 5)
                continue
            if resp.status_code == 403 and "policy_denied" in resp.text:
                # Runtime blocks key-bearing calls to the Pro API here.
                # Drop the key, switch to the public API, retry keyless.
                if not self.key_blocked_here:
                    self._drop_key_and_go_public()
                    url = f"{self.base_url}{path}"
                    continue
                self.last_error = "HTTP 403 (key-bearing calls blocked here)"
                return None
            if resp.status_code in (401, 403):
                self.last_error = f"HTTP {resp.status_code} (key rejected or gated)"
                return None
            if resp.status_code == 404:
                self.last_error = "HTTP 404 (not found)"
                return None
            self.last_error = f"HTTP {resp.status_code}"
            return None
        self.last_error = "rate limited (429)"
        return None

    # -- onchain -------------------------------------------------------
    def new_pools(self, network: str = "solana", page: int = 1) -> list[dict]:
        """Newest pools on a network. Public endpoint — works without a key."""
        data = self.get(f"/onchain/networks/{network}/new_pools", {"page": page})
        if not data:
            return []
        return data.get("data", [])

    def token_pools(self, network: str, mint: str, page: int = 1) -> list[dict]:
        """Pools a token trades in. Key-gated."""
        data = self.get(f"/onchain/networks/{network}/tokens/{mint}/pools", {"page": page})
        if not data:
            return []
        return data.get("data", [])

    def token_info(self, network: str, mint: str) -> dict | None:
        """Token Info: GT scores, holder distribution, mint/freeze authority.

        Key-gated (Analyst plan). Returns None without a key.
        """
        data = self.get(f"/onchain/networks/{network}/tokens/{mint}/info")
        if not data:
            return None
        return data.get("data", {}).get("attributes", {}) or data.get("data", {})

    def token_price(self, network: str, mint: str) -> dict | None:
        """Onchain token price (+24h change). Public."""
        data = self.get(
            f"/onchain/simple/networks/{network}/token_price/{mint}",
            {"include_24hr_price_change": "true"},
        )
        if not data:
            return None
        return data.get("data", {}).get("attributes", {}) or data.get("data", {})

    def megafilter(self, params: dict) -> list[dict]:
        """Pool megafilter (liquidity/FDV/volume/network/DEX filters).

        Key-gated (Analyst exclusive endpoint).
        """
        data = self.get("/onchain/pools/megafilter", params)
        if not data:
            return []
        return data.get("data", [])

    def simple_price(self, ids: list[str], vs: str = "usd") -> dict:
        """Simple price for CoinGecko coin ids. Public."""
        data = self.get("/simple/price", {
            "ids": ",".join(ids),
            "vs_currencies": vs,
            "include_24hr_change": "true",
        })
        return data or {}

    def coin_by_contract(self, platform: str, mint: str) -> dict | None:
        """Full coin data by contract address (name, price, market cap).

        Public — this is how `check` mode identifies an arbitrary mint
        without a key.
        """
        return self.get(f"/coins/{platform}/contract/{mint}")

    def geckoterminal_top_pool(self, network: str, mint: str) -> dict | None:
        """Top pool for a token from GeckoTerminal (CoinGecko's onchain API).

        Fallback only, used when CoinGecko pool endpoints are unavailable
        (no key). No key needed. Returns the largest-reserve pool's attrs.
        """
        url = (f"https://api.geckoterminal.com/api/v2/networks/{network}"
               f"/tokens/{mint}/pools?page=1")
        try:
            # Fresh keyless request: the shared session carries the
            # CoinGecko key header, which must never be sent to another host.
            resp = requests.get(url, headers={"accept": "application/json"},
                                timeout=25)
        except requests.RequestException as exc:
            self.last_error = f"network error: {exc}"
            return None
        self.calls_made += 1
        if resp.status_code != 200:
            self.last_error = f"GeckoTerminal HTTP {resp.status_code}"
            return None
        try:
            data = resp.json()
        except ValueError:
            self.last_error = "invalid JSON"
            return None
        pools = data.get("data", [])
        if not pools:
            return None
        # Largest reserve first.
        pools.sort(key=lambda p: float(
            (p.get("attributes") or {}).get("reserve_in_usd") or 0), reverse=True)
        return pools[0].get("attributes", {})
