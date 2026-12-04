"""Transparent rule-based risk model (0-100).

Every rule cites its data source, so a memo can show exactly why a token
scored what it did. No black boxes: the score is the sum of named rules.

Verdicts:  0-29  PASS (low risk)   |  30-59 CAUTION  |  60+ AVOID (high risk)
"""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class RiskFinding:
    rule: str
    points: int
    detail: str
    source: str


@dataclass
class RiskReport:
    score: int
    verdict: str
    findings: list[RiskFinding] = field(default_factory=list)
    sources_used: list[str] = field(default_factory=list)
    sources_missing: list[str] = field(default_factory=list)

    def add(self, rule: str, points: int, detail: str, source: str):
        self.findings.append(RiskFinding(rule, points, detail, source))
        self.score += points


def verdict_for(score: int) -> str:
    if score >= 60:
        return "AVOID"
    if score >= 30:
        return "CAUTION"
    return "PASS"


def score_token(evidence: dict) -> RiskReport:
    """Score a token from gathered evidence.

    evidence keys (all optional; missing data simply scores nothing and is
    listed under sources_missing):
      mint_authority: str|None, freeze_authority: str|None (RPC / Token Info)
      top10_share_pct: float|None (largest accounts / Token Info)
      liquidity_usd: float|None, fdv_usd: float|None (pool/token data)
      pool_age_minutes: float|None
      price_change_24h_pct: float|None
      gt_score: float|None, gt_flags: list[str] (Token Info, key-gated)
      holder_count: int|None
    """
    rep = RiskReport(score=0, verdict="PASS")

    # --- authorities (the two classic rug vectors) ----------------------
    # Three states: live (bad), revoked (good), unverified (unknown — the
    # honest treatment is a small penalty, not a free pass).
    if evidence.get("mint_authority") is not None:
        rep.add("mint_authority_live",
                30,
                f"Mint authority is still live ({evidence['mint_authority'][:8]}…): "
                "supply can be inflated at any time.",
                evidence.get("mint_source", "solana_rpc:getAccountInfo"))
        rep.sources_used.append("mint_authority")
    elif "mint_authority" in evidence:
        rep.sources_used.append("mint_authority")
    else:
        rep.add("mint_authority_unverified", 10,
                "Mint authority could not be verified (RPC / Token Info "
                "unavailable) — cannot confirm supply is fixed.",
                "unverified")
        rep.sources_missing.append("mint_authority")

    if evidence.get("freeze_authority") is not None:
        rep.add("freeze_authority_live",
                20,
                f"Freeze authority is still live ({evidence['freeze_authority'][:8]}…): "
                "holder accounts can be frozen.",
                evidence.get("mint_source", "solana_rpc:getAccountInfo"))
        rep.sources_used.append("freeze_authority")
    elif "freeze_authority" in evidence:
        rep.sources_used.append("freeze_authority")
    else:
        rep.add("freeze_authority_unverified", 5,
                "Freeze authority could not be verified (RPC / Token Info "
                "unavailable).",
                "unverified")
        rep.sources_missing.append("freeze_authority")

    # --- holder concentration -------------------------------------------
    top10 = evidence.get("top10_share_pct")
    if top10 is not None:
        rep.sources_used.append("holder_concentration")
        if top10 > 50:
            rep.add("top10_holders_gt_50pct", 20,
                    f"Top 10 holders own {top10:.1f}% of supply.",
                    evidence.get("holders_source", "solana_rpc:getTokenLargestAccounts"))
        elif top10 > 30:
            rep.add("top10_holders_gt_30pct", 10,
                    f"Top 10 holders own {top10:.1f}% of supply.",
                    evidence.get("holders_source", "solana_rpc:getTokenLargestAccounts"))
    else:
        rep.add("holders_unverified", 5,
                "Holder concentration could not be verified (largest-accounts "
                "/ Token Info unavailable).",
                "unverified")
        rep.sources_missing.append("holder_concentration")

    # --- liquidity ------------------------------------------------------
    liq = evidence.get("liquidity_usd")
    if liq is not None:
        rep.sources_used.append("liquidity")
        if liq < 1_000:
            rep.add("liquidity_under_1k", 25, f"Liquidity only ${liq:,.0f}.",
                    evidence.get("liquidity_source", "coingecko:onchain"))
        elif liq < 10_000:
            rep.add("liquidity_under_10k", 15, f"Liquidity only ${liq:,.0f}.",
                    evidence.get("liquidity_source", "coingecko:onchain"))
        elif liq < 50_000:
            rep.add("liquidity_under_50k", 5, f"Liquidity ${liq:,.0f}.",
                    evidence.get("liquidity_source", "coingecko:onchain"))
    else:
        rep.sources_missing.append("liquidity")

    # --- pool age -------------------------------------------------------
    age = evidence.get("pool_age_minutes")
    if age is not None:
        rep.sources_used.append("pool_age")
        if age < 60:
            rep.add("pool_younger_than_1h", 5,
                    f"Pool created {age:.0f} minutes ago — unproven.",
                    evidence.get("age_source", "coingecko:onchain:new_pools"))
    else:
        rep.sources_missing.append("pool_age")

    # --- valuation vs liquidity -----------------------------------------
    fdv = evidence.get("fdv_usd")
    if fdv is not None and liq is not None:
        rep.sources_used.append("fdv_vs_liquidity")
        if fdv > 10_000_000 and liq < 50_000:
            rep.add("fdv_high_liquidity_thin", 10,
                    f"FDV ${fdv:,.0f} against only ${liq:,.0f} liquidity.",
                    evidence.get("liquidity_source", "coingecko:onchain"))
    elif fdv is None:
        rep.sources_missing.append("fdv")

    # --- price action ---------------------------------------------------
    chg = evidence.get("price_change_24h_pct")
    if chg is not None:
        rep.sources_used.append("price_change_24h")
        if chg < -80:
            rep.add("price_down_80pct_24h", 10, f"Down {chg:.1f}% in 24h.",
                    evidence.get("price_source", "coingecko:onchain"))
        elif chg > 500:
            rep.add("price_up_500pct_24h", 5, f"Up {chg:.1f}% in 24h (pump).",
                    evidence.get("price_source", "coingecko:onchain"))
    else:
        rep.sources_missing.append("price_change_24h")

    # --- GeckoTerminal score (key-gated Token Info) ---------------------
    gt = evidence.get("gt_score")
    if gt is not None:
        rep.sources_used.append("gt_score")
        if gt < 30:
            rep.add("gt_score_low", 10, f"GeckoTerminal score {gt:.0f}/100.",
                    "coingecko:onchain:token_info")
    for flag in evidence.get("gt_flags", []) or []:
        rep.add("gt_flag", 5, f"GeckoTerminal flag: {flag}.",
                "coingecko:onchain:token_info")

    rep.score = min(rep.score, 100)
    rep.verdict = verdict_for(rep.score)
    rep.sources_used = sorted(set(rep.sources_used))
    rep.sources_missing = sorted(set(rep.sources_missing))
    return rep
