"""RugGuard Scout CLI.

Usage:
  python -m rug_guard scout [--limit N] [--min-liquidity USD] [--out DIR]
  python -m rug_guard check <solana-mint-address> [--out DIR]
  python -m rug_guard watch --config watchlist.json [--interval SECONDS]

Environment:
  COINGECKO_API_KEY   Analyst key (from .env). Never printed or committed.
  COINGECKO_BASE_URL  default https://pro-api.coingecko.com/api/v3
  SOLANA_RPC_URL      default https://api.mainnet-beta.solana.com

Without a CoinGecko key the agent falls back to the public API and skips
key-gated endpoints (Token Info, megafilter); the memo says so explicitly.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from datetime import datetime, timezone

from .coingecko import CoinGeckoClient
from .memo import render_memo, write_report
from .scoring import score_token
from .scout import diligence, run_scout, write_brief
from .solana_rpc import SolanaRpc


def load_dotenv(path: str = ".env") -> None:
    """Minimal .env loader (stdlib only): KEY=VALUE lines, no overrides."""
    try:
        with open(path, encoding="utf-8") as fh:
            for line in fh:
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                key, _, value = line.partition("=")
                key, value = key.strip(), value.strip().strip("\"'")
                if key and key not in os.environ:
                    os.environ[key] = value
    except FileNotFoundError:
        pass


def _clients():
    load_dotenv()
    cg = CoinGeckoClient()
    rpc = SolanaRpc()
    return cg, rpc


def _note_key_status(cg: CoinGeckoClient):
    if cg.has_key:
        print(f"CoinGecko: Analyst key loaded (base: {cg.base_url}).", file=sys.stderr)
    else:
        print("CoinGecko: no API key — using public API; "
              "Token Info / megafilter will be skipped.", file=sys.stderr)


def cmd_scout(args) -> int:
    cg, rpc = _clients()
    _note_key_status(cg)
    print(f"Scanning the {args.limit} newest Solana pools…", file=sys.stderr)
    results = run_scout(cg, rpc, limit=args.limit,
                        min_liquidity_usd=args.min_liquidity, pages=args.pages)
    path = write_brief(results, out_dir=args.out)
    counts = {"PASS": 0, "CAUTION": 0, "AVOID": 0}
    for r in results:
        counts[r["verdict"]] += 1
    print(f"Screened {len(results)} pools: "
          f"{counts['PASS']} PASS, {counts['CAUTION']} CAUTION, "
          f"{counts['AVOID']} AVOID.", file=sys.stderr)
    print(f"Brief written to {path}", file=sys.stderr)
    with open(path, encoding="utf-8") as fh:
        sys.stdout.write(fh.read())
    return 0


def cmd_check(args) -> int:
    cg, rpc = _clients()
    _note_key_status(cg)
    payload = diligence(cg, rpc, args.mint)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    os.makedirs(args.out, exist_ok=True)
    short = args.mint[:8]
    path = os.path.join(args.out, f"memo-{short}-{stamp}.md")
    # Re-render markdown from the payload for the file on disk.
    from .memo import render_memo as _rm
    from .scoring import RiskReport, RiskFinding
    risk = RiskReport(score=payload["score"], verdict=payload["verdict"],
                      findings=[RiskFinding(**f) for f in payload["findings"]],
                      sources_used=payload["sources_used"],
                      sources_missing=payload["sources_missing"])
    md, _ = _rm(payload["token"], risk, payload["evidence"])
    write_report(path, md, payload)
    print(f"Memo written to {path}", file=sys.stderr)
    sys.stdout.write(md)
    return 0


def cmd_watch(args) -> int:
    cg, rpc = _clients()
    _note_key_status(cg)
    with open(args.config, encoding="utf-8") as fh:
        config = json.load(fh)
    watchlist: list[dict] = config.get("tokens", [])
    if not watchlist:
        print("Watchlist is empty.", file=sys.stderr)
        return 1
    print(f"Watching {len(watchlist)} token(s), every {args.interval}s. "
          "Ctrl-C to stop.", file=sys.stderr)
    seen: dict[str, int] = {}
    try:
        while True:
            for item in watchlist:
                mint = item["mint"]
                name = item.get("name", mint[:8])
                payload = diligence(cg, rpc, mint)
                prev = seen.get(mint)
                if prev is None or payload["score"] != prev:
                    arrow = "" if prev is None else (
                        "▲ risk up" if payload["score"] > prev else "▼ risk down")
                    print(f"[{datetime.now(timezone.utc):%H:%M:%S}] {name}: "
                          f"{payload['verdict']} {payload['score']}/100 {arrow}",
                          flush=True)
                    for f in payload["findings"]:
                        print(f"    +{f['points']} {f['rule']}: {f['detail']}", flush=True)
                    seen[mint] = payload["score"]
            time.sleep(args.interval)
    except KeyboardInterrupt:
        print("\nWatch stopped.", file=sys.stderr)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="rug-guard",
        description="Autonomous Solana new-token due-diligence agent. "
                    "Data by CoinGecko API.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_scout = sub.add_parser("scout", help="scan newest Solana pools, write a brief")
    p_scout.add_argument("--limit", type=int, default=20)
    p_scout.add_argument("--min-liquidity", type=float, default=0.0)
    p_scout.add_argument("--pages", type=int, default=1)
    p_scout.add_argument("--out", default="reports")
    p_scout.set_defaults(func=cmd_scout)

    p_check = sub.add_parser("check", help="due-diligence memo for one mint")
    p_check.add_argument("mint")
    p_check.add_argument("--out", default="reports")
    p_check.set_defaults(func=cmd_check)

    p_watch = sub.add_parser("watch", help="watch tokens, alert on risk change")
    p_watch.add_argument("--config", default="watchlist.json")
    p_watch.add_argument("--interval", type=int, default=300)
    p_watch.set_defaults(func=cmd_watch)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
