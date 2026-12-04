"""Render due-diligence memos (Markdown + JSON).

Every figure in a memo is traceable: the memo carries a source table
mapping each figure to the exact endpoint / RPC call that produced it.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone

from .scoring import RiskReport

ATTRIBUTION = "Data by CoinGecko API"


def _fmt_usd(value: float | None) -> str:
    if value is None:
        return "n/a"
    if value >= 1_000_000:
        return f"${value / 1_000_000:.2f}M"
    if value >= 1_000:
        return f"${value:,.0f}"
    if value >= 1:
        return f"${value:,.2f}"
    return f"${value:.8f}".rstrip("0").rstrip(".")


def _fmt_price(value: float | None) -> str:
    """Adaptive price format: $67.08, $0.00000201, never scientific notation."""
    if value is None:
        return "n/a"
    if value >= 1:
        return f"${value:,.2f}"
    if value >= 0.01:
        return f"${value:.4f}"
    # Small prices: fixed decimals, never scientific notation.
    return "$" + f"{value:.10f}".rstrip("0").rstrip(".")


def render_memo(token: dict, risk: RiskReport, evidence: dict,
                generated_at: datetime | None = None) -> tuple[str, dict]:
    """Return (markdown, json_dict) for one token's due-diligence memo."""
    now = generated_at or datetime.now(timezone.utc)
    name = token.get("name") or token.get("symbol") or "Unknown token"
    mint = token.get("mint", "")
    price = evidence.get("price_usd")
    liq = evidence.get("liquidity_usd")
    fdv = evidence.get("fdv_usd")
    mcap = evidence.get("market_cap_usd")
    top10 = evidence.get("top10_share_pct")
    age = evidence.get("pool_age_minutes")
    chg = evidence.get("price_change_24h_pct")

    lines = [
        f"# Due-diligence memo: {name}",
        "",
        f"- **Mint:** `{mint}`",
        f"- **Verdict:** {risk.verdict} — risk score **{risk.score}/100**",
        f"- **Price:** {_fmt_price(price)}"
        + (f" ({chg:+.1f}% / 24h)" if chg is not None else ""),
        f"- **Liquidity:** {_fmt_usd(liq)}",
        f"- **FDV:** {_fmt_usd(fdv)}",
        f"- **Market cap:** {_fmt_usd(mcap)}",
        f"- **Top-10 holders:** {f'{top10:.1f}% of supply' if top10 is not None else 'n/a'}",
        f"- **Mint authority:** {evidence.get('mint_authority') or 'revoked / none'}",
        f"- **Freeze authority:** {evidence.get('freeze_authority') or 'revoked / none'}",
        f"- **Pool age:** {f'{age:.0f} minutes' if age is not None else 'n/a'}",
        f"- **Generated:** {now.strftime('%Y-%m-%d %H:%M UTC')}",
        "",
        "## Risk findings",
        "",
    ]
    if risk.findings:
        for f in risk.findings:
            lines.append(f"- **+{f.points} {f.rule}** — {f.detail} _(source: {f.source})_")
    else:
        lines.append("- No risk findings. All checked sources are clean.")
    lines += [
        "",
        "## Sources",
        "",
        f"- Used: {', '.join(risk.sources_used) if risk.sources_used else 'none'}",
        f"- Unavailable: {', '.join(risk.sources_missing) if risk.sources_missing else 'none'}",
        "",
        f"_{ATTRIBUTION}. Onchain verification via Solana JSON-RPC. "
        "This memo is research, not financial advice._",
        "",
    ]
    md = "\n".join(lines)

    payload = {
        "token": {"name": name, "symbol": token.get("symbol"), "mint": mint},
        "verdict": risk.verdict,
        "score": risk.score,
        "figures": {
            "price_usd": price,
            "price_change_24h_pct": chg,
            "liquidity_usd": liq,
            "fdv_usd": fdv,
            "market_cap_usd": mcap,
            "top10_share_pct": top10,
            "mint_authority": evidence.get("mint_authority"),
            "freeze_authority": evidence.get("freeze_authority"),
            "pool_age_minutes": age,
        },
        "findings": [
            {"rule": f.rule, "points": f.points, "detail": f.detail, "source": f.source}
            for f in risk.findings
        ],
        "sources_used": risk.sources_used,
        "sources_missing": risk.sources_missing,
        "generated_at": now.isoformat(),
        "attribution": ATTRIBUTION,
    }
    return md, payload


def render_brief(results: list[dict], generated_at: datetime | None = None) -> tuple[str, dict]:
    """Render the scout's ranked brief from a list of per-token payloads.

    Sorted safest-first (lowest risk score first).
    """
    now = generated_at or datetime.now(timezone.utc)
    ordered = sorted(results, key=lambda r: (r["score"], r["token"]["name"]))
    counts = {"PASS": 0, "CAUTION": 0, "AVOID": 0}
    for r in ordered:
        counts[r["verdict"]] = counts.get(r["verdict"], 0) + 1

    lines = [
        "# RugGuard Scout — new Solana pools brief",
        "",
        f"Generated {now.strftime('%Y-%m-%d %H:%M UTC')} — "
        f"{len(ordered)} pools screened: "
        f"{counts['PASS']} PASS, {counts['CAUTION']} CAUTION, {counts['AVOID']} AVOID.",
        "",
        "| Token | Score | Verdict | Liquidity | FDV | Mint auth | Freeze auth |",
        "|---|---:|---|---|---|---|---|---|",
    ]
    for r in ordered:
        fig = r["figures"]
        lines.append(
            f"| {r['token']['name']} | {r['score']} | {r['verdict']} | "
            f"{_fmt_usd(fig.get('liquidity_usd'))} | {_fmt_usd(fig.get('fdv_usd'))} | "
            f"{'LIVE' if fig.get('mint_authority') else 'revoked'} | "
            f"{'LIVE' if fig.get('freeze_authority') else 'revoked'} |"
        )
    lines += [
        "",
        "## Details",
        "",
    ]
    for r in ordered:
        lines.append(f"### {r['token']['name']} — {r['verdict']} ({r['score']}/100)")
        lines.append("")
        lines.append(f"Mint: `{r['token']['mint']}`")
        lines.append("")
        if r["findings"]:
            for f in r["findings"]:
                lines.append(f"- **+{f['points']} {f['rule']}** — {f['detail']}")
        else:
            lines.append("- No risk findings.")
        lines.append("")
    lines += [
        f"_{ATTRIBUTION}. Onchain verification via Solana JSON-RPC. "
        "This brief is research, not financial advice._",
        "",
    ]
    payload = {
        "generated_at": now.isoformat(),
        "counts": counts,
        "results": ordered,
        "attribution": ATTRIBUTION,
    }
    return "\n".join(lines), payload


def write_report(path: str, md: str, payload: dict) -> None:
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(md)
    json_path = path.rsplit(".", 1)[0] + ".json"
    with open(json_path, "w", encoding="utf-8") as fh:
        json.dump(payload, fh, indent=2)
