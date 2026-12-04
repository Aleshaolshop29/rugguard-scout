"""Direct Solana JSON-RPC reads — independent onchain verification.

No API key needed. Used to cross-check CoinGecko's token data against the
raw chain: mint authority, freeze authority, supply, and holder
concentration (largest token accounts).

Mint account layout (SPL Token program, 82 bytes):
  mint_authority   COption<Pubkey>  4 bytes flag + 32 bytes pubkey
  supply           u64 LE           8 bytes
  decimals         u8               1 byte
  is_initialized   bool             1 byte
  freeze_authority COption<Pubkey>  4 bytes flag + 32 bytes pubkey
"""

from __future__ import annotations

import base64
import os
import struct
import time

import requests

DEFAULT_RPC_URL = "https://api.mainnet-beta.solana.com"


class SolanaRpc:
    def __init__(self, url: str | None = None, session: requests.Session | None = None):
        self.url = url or os.environ.get("SOLANA_RPC_URL", DEFAULT_RPC_URL)
        self.session = session or requests.Session()
        self.last_error: str | None = None
        self.calls_made = 0
        # Circuit breaker: once a method is persistently rate-limited, stop
        # calling it for the rest of this process instead of burning time
        # on retries for every token.
        self._throttled_methods: set[str] = set()

    def call(self, method: str, params: list) -> dict | None:
        if method in self._throttled_methods:
            self.last_error = f"throttled (skipped): {method}"
            return None
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
        for attempt in range(4):
            try:
                resp = self.session.post(self.url, json=payload, timeout=25)
            except requests.RequestException as exc:
                self.last_error = f"network error: {exc}"
                return None
            self.calls_made += 1
            if resp.status_code != 200:
                self.last_error = f"HTTP {resp.status_code}"
                if resp.status_code == 429 and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                if resp.status_code == 429:
                    self._throttled_methods.add(method)
                return None
            try:
                body = resp.json()
            except ValueError:
                self.last_error = "invalid JSON"
                return None
            if "error" in body:
                # Public RPC rate-limits per method (429): back off and retry.
                if body["error"].get("code") == 429 and attempt < 3:
                    time.sleep(2 ** attempt)
                    continue
                if body["error"].get("code") == 429:
                    self._throttled_methods.add(method)
                self.last_error = str(body["error"].get("message", body["error"]))
                return None
            self.last_error = None
            return body.get("result")
        self.last_error = "rate limited (429)"
        self._throttled_methods.add(method)
        return None

    # -- mint ----------------------------------------------------------
    def get_mint(self, mint: str) -> dict | None:
        """Parse an SPL Token mint account.

        Returns dict with mint_authority (base58 or None), freeze_authority,
        supply (raw int), decimals, is_initialized. None if the account is
        not a mint (wrong size / not found).
        """
        result = self.call("getAccountInfo", [mint, {"encoding": "base64"}])
        if not result or not result.get("value"):
            self.last_error = self.last_error or "mint account not found"
            return None
        data_b64 = result["value"]["data"][0]
        raw = base64.b64decode(data_b64)
        if len(raw) < 82:
            self.last_error = f"account too small for a mint ({len(raw)} bytes)"
            return None
        mint_auth_flag = struct.unpack_from("<I", raw, 0)[0]
        mint_auth = base58_encode(raw[4:36]) if mint_auth_flag == 1 else None
        supply = struct.unpack_from("<Q", raw, 36)[0]
        decimals = raw[44]
        is_initialized = bool(raw[45])
        freeze_flag = struct.unpack_from("<I", raw, 46)[0]
        freeze_auth = base58_encode(raw[50:82]) if freeze_flag == 1 else None
        return {
            "mint_authority": mint_auth,
            "freeze_authority": freeze_auth,
            "supply_raw": supply,
            "decimals": decimals,
            "is_initialized": is_initialized,
            "source": "solana_rpc:getAccountInfo",
        }

    def get_largest_accounts(self, mint: str, limit: int = 20) -> list[dict]:
        """Largest token accounts: [{address, amount_raw, ui_amount, decimals}]."""
        result = self.call("getTokenLargestAccounts", [mint])
        if not result:
            return []
        out = []
        for item in result.get("value", [])[:limit]:
            out.append({
                "address": item.get("address"),
                "amount_raw": int(item.get("amount", 0)),
                "ui_amount": item.get("uiAmount"),
                "decimals": item.get("decimals"),
            })
        return out

    def get_supply(self, mint: str) -> dict | None:
        result = self.call("getTokenSupply", [mint])
        if not result:
            return None
        value = result.get("value", {})
        return {
            "supply_raw": int(value.get("amount", 0)),
            "decimals": value.get("decimals"),
            "ui_amount": value.get("uiAmountString"),
            "source": "solana_rpc:getTokenSupply",
        }


# -- base58 (stdlib only; avoids the solders/solana-py dependency) -----
_B58_ALPHABET = "123456789ABCDEFGHJKLMNPQRSTUVWXYZabcdefghijkmnopqrstuvwxyz"


def base58_encode(data: bytes) -> str:
    """Encode bytes to base58 (Bitcoin alphabet)."""
    num = int.from_bytes(data, "big")
    out = []
    while num > 0:
        num, rem = divmod(num, 58)
        out.append(_B58_ALPHABET[rem])
    # Preserve leading zero bytes as '1'.
    pad = 0
    for byte in data:
        if byte == 0:
            pad += 1
        else:
            break
    return _B58_ALPHABET[0] * pad + "".join(reversed(out))
