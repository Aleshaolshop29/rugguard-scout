"""Scout pipeline: new Solana pools -> evidence -> risk score -> brief.

Data sources, in priority order:
  1. CoinGecko onchain (new_pools: price, liquidity, FDV, age, 24h change)
  2. Solana JSON-RPC (mint/freeze authority, supply, top-holder share)
  3. CoinGecko Token Info (key-gated: GT score, holder distribution)

Every figure is recorded with its source. Missing sources are reported,
never invented.
"""

from __future__ import annotations

import time
from datetime import datetime, timezone

from .coingecko import CoinGeckoClient
from .memo import render_brief, render_memo, write_report
from .scoring import score_token
from .solana_rpc import SolanaRpc


def _f(value, default=None):
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_created_at(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


def _mint_from_relationships(pool: dict) -> str | None:
    rel = (pool.get("relationships") or {}).get("base_token", {}).get("data", {})
    token_id = rel.get("id", "")
    if token_id.startswith("solana_"):
        return token_id[len("solana_"):]
    return token_id or None


def top10_share(largest: list[dict], supply_raw: int) -> float | None:
    """Share of total supply held by the given largest accounts (percent)."""
    if not largest or not supply_raw or supply_raw <= 0:
        return None
    return sum(a["amount_raw"] for a in largest) / supply_raw * 100


def gather_evidence(cg: CoinGeckoClient, rpc: SolanaRpc, mint: str,
                    pool_attrs: dict | None = None) -> tuple[dict, dict]:
    """Collect every fact we can about one mint. Returns (token, evidence)."""
    token: dict = {"mint": mint, "name": None, "symbol": None}
    evidence: dict = {}
    attrs = pool_attrs or {}

    # --- pool / market figures (CoinGecko onchain) ----------------------
    if attrs:
        name = attrs.get("name") or ""
        token["name"] = name.split(" / ")[0].strip() or None
        evidence["price_usd"] = _f(attrs.get("base_token_price_usd"))
        evidence["liquidity_usd"] = _f(attrs.get("reserve_in_usd"))
        evidence["fdv_usd"] = _f(attrs.get("fdv_usd"))
        evidence["market_cap_usd"] = _f(attrs.get("market_cap_usd"))
        evidence["liquidity_source"] = "coingecko:onchain:new_pools"
        evidence["price_source"] = "coingecko:onchain:new_pools"
        pct = attrs.get("price_change_percentage") or {}
        evidence["price_change_24h_pct"] = _f(pct.get("h24"))
        created = _parse_created_at(attrs.get("pool_created_at"))
        if created:
            age_min = (datetime.now(timezone.utc) - created).total_seconds() / 60
            evidence["pool_age_minutes"] = max(age_min, 0)
            evidence["age_source"] = "coingecko:onchain:new_pools"

    # --- identify the token + market data (check mode, no pool attrs) ---
    if token.get("name") is None or evidence.get("price_usd") is None:
        coin = cg.coin_by_contract("solana", mint)
        if coin:
            token["name"] = token.get("name") or coin.get("name")
            token["symbol"] = coin.get("symbol")
            market = coin.get("market_data") or {}
            price = (market.get("current_price") or {}).get("usd")
            if price is not None:
                evidence["price_usd"] = _f(price)
                evidence["price_source"] = "coingecko:coins/contract"
            chg = market.get("price_change_percentage_24h")
            if chg is not None:
                evidence["price_change_24h_pct"] = _f(chg)
            mcap = (market.get("market_cap") or {}).get("usd")
            if mcap is not None:
                evidence["market_cap_usd"] = _f(mcap)
            fdv = market.get("fully_diluted_valuation", {}).get("usd")
            if fdv is not None:
                evidence["fdv_usd"] = _f(fdv)
        if evidence.get("liquidity_usd") is None:
            top_pool = cg.geckoterminal_top_pool("solana", mint)
            if top_pool:
                evidence["liquidity_usd"] = _f(top_pool.get("reserve_in_usd"))
                evidence["liquidity_source"] = "geckoterminal:token_pools"
                evidence.setdefault("fdv_usd", _f(top_pool.get("fdv_usd")))

    # --- onchain price fallback (key-gated simple token price) ----------
    if evidence.get("price_usd") is None:
        price_data = cg.token_price("solana", mint)
        if price_data:
            prices = price_data.get("token_prices") or {}
            entry = prices.get(mint) or prices.get(mint.lower()) or {}
            evidence["price_usd"] = _f(entry.get("price"))
            evidence["price_change_24h_pct"] = _f(entry.get("price_24h_change"))
            evidence["price_source"] = "coingecko:onchain:token_price"

    # --- Token Info (key-gated): GT score, holders, authorities --------
    info = cg.token_info("solana", mint)
    if info:
        token["name"] = token.get("name") or info.get("name")
        token["symbol"] = info.get("symbol")
        evidence.setdefault("liquidity_usd", _f(info.get("total_reserve_in_usd")))
        evidence.setdefault("fdv_usd", _f(info.get("fdv_usd")))
        evidence.setdefault("market_cap_usd", _f(info.get("market_cap_usd")))
        evidence.setdefault("price_usd", _f(info.get("price_usd")))
        gt = _f(info.get("gt_score"))
        if gt is not None:
            evidence["gt_score"] = gt
        flags = info.get("gt_flags") or info.get("risk_flags") or []
        if flags:
            evidence["gt_flags"] = [str(x) for x in flags]
        holders = info.get("holders") or {}
        if isinstance(holders, dict):
            top10 = holders.get("top_10_holder_percentage") or holders.get("top10_percentage")
            if top10 is not None:
                evidence["top10_share_pct"] = _f(top10)
                evidence["holders_source"] = "coingecko:onchain:token_info"

    # --- Solana RPC: mint authorities + supply + largest accounts ------
    mint_info = rpc.get_mint(mint)
    if mint_info:
        evidence["mint_authority"] = mint_info.get("mint_authority")
        evidence["freeze_authority"] = mint_info.get("freeze_authority")
        evidence["mint_source"] = "solana_rpc:getAccountInfo"
        supply_raw = mint_info.get("supply_raw") or 0
        if supply_raw <= 0:
            # Cross-check: getTokenSupply is a dedicated method and has
            # agreed with the mint parse whenever both were available.
            supply_info = rpc.get_supply(mint)
            if supply_info:
                supply_raw = supply_info.get("supply_raw") or 0
        if supply_raw > 0 and evidence.get("top10_share_pct") is None:
            largest = rpc.get_largest_accounts(mint, limit=10)
            share = top10_share(largest, supply_raw)
            if share is not None:
                evidence["top10_share_pct"] = share
                evidence["holders_source"] = "solana_rpc:getTokenLargestAccounts"
    return token, evidence


def diligence(cg: CoinGeckoClient, rpc: SolanaRpc, mint: str,
              pool_attrs: dict | None = None) -> dict:
    """Full due-diligence pass on one mint. Returns the memo payload."""
    token, evidence = gather_evidence(cg, rpc, mint, pool_attrs)
    risk = score_token(evidence)
    _md, payload = render_memo(token, risk, evidence)
    payload["evidence"] = {k: v for k, v in evidence.items()
                           if k not in ("mint_source", "holders_source",
                                        "liquidity_source", "price_source",
                                        "age_source")}
    return payload


def run_scout(cg: CoinGeckoClient, rpc: SolanaRpc, limit: int = 20,
              min_liquidity_usd: float = 0.0, pages: int = 1) -> list[dict]:
    """Scan the newest Solana pools and diligence each one."""
    pools: list[dict] = []
    for page in range(1, pages + 1):
        pools.extend(cg.new_pools("solana", page=page))
        if len(pools) >= limit:
            break
    results = []
    seen: set[str] = set()
    for pool in pools:
        mint = _mint_from_relationships(pool)
        if not mint or mint in seen:
            continue
        seen.add(mint)
        attrs = pool.get("attributes", {})
        liq = _f(attrs.get("reserve_in_usd"), 0.0) or 0.0
        if liq < min_liquidity_usd:
            continue
        try:
            results.append(diligence(cg, rpc, mint, attrs))
            # Gentle pacing: the public Solana RPC rate-limits per method.
            time.sleep(0.35)
        except Exception as exc:  # one bad token must not kill the brief
            results.append({
                "token": {"name": (attrs.get("name") or "").split(" / ")[0], "mint": mint},
                "verdict": "CAUTION", "score": 30,
                "figures": {}, "findings": [
                    {"rule": "diligence_error", "points": 30,
                     "detail": f"Could not complete diligence: {exc}",
                     "source": "rug_guard:scout"}],
                "sources_used": [], "sources_missing": ["all"],
                "generated_at": datetime.now(timezone.utc).isoformat(),
                "attribution": "Data by CoinGecko API",
            })
        if len(results) >= limit:
            break
    return results


def write_brief(results: list[dict], out_dir: str = "reports") -> str:
    """Write the ranked brief (Markdown + JSON). Returns the .md path."""
    import os
    os.makedirs(out_dir, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    path = os.path.join(out_dir, f"brief-{stamp}.md")
    md, payload = render_brief(results)
    write_report(path, md, payload)
    return path
