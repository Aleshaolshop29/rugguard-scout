# RugGuard Scout — PLAN

## Concept (decided 4 Dec 2026, analysis-first)
**Autonomous Solana new-token due-diligence agent.** It watches pools minted
seconds ago, runs a transparent risk pipeline on each token, and publishes a
ranked brief — every number traceable to its source. Plus a `check` mode that
writes a full due-diligence memo for any Solana mint address.

Why this wins (vs the track's own example ideas):
- It fuses TWO of the track's listed ideas (token due-diligence + new-pool
  scout) into one autonomous agent — not a reskin of the "24/7 market agent"
  Builder Kit recipe (reskins are explicitly NOT considered for prizes).
- Real user: Solana traders who get rugged daily. Real problem: a new pool
  appears every few seconds; nobody can diligence them by hand.
- Judging lens ("acts reliably on its own, answers grounded in data"): the
  scout runs unattended on a schedule and every score cites its source.
- Solana integration is real and two-sided: CoinGecko onchain data AND
  direct Solana JSON-RPC reads (mint/freeze authority, holder concentration)
  that independently cross-check CoinGecko's data.

## Judging criteria (verified live, track page 4 Dec 2026)
- Usefulness / CoinGecko data at work / Execution (judge runs from README) /
  Solana integration / Design + 3-min demo. Cash only for 1st-3rd
  ($3000/$2000/$1250 USDC). Submit before 15 Dec 23:59 UTC.

## Architecture (Python 3, stdlib + `requests` only)
- `rug_guard/coingecko.py` — CoinGecko client. Base URL from
  `COINGECKO_BASE_URL` (default Pro `https://pro-api.coingecko.com/api/v3`),
  key from `COINGECKO_API_KEY` env only. No key → falls back to the public
  API (`https://api.coingecko.com/api/v3`) and skips key-gated endpoints with
  a clear note. Endpoints: `onchain/networks/solana/new_pools`,
  `onchain/networks/solana/tokens/{addr}/info` (key-gated: GT scores, holder
  distribution, mint/freeze authority),
  `onchain/networks/solana/tokens/{addr}/pools` (key-gated),
  `onchain/simple/networks/solana/token_price/{addr}`,
  `onchain/pools/megafilter` (key-gated), `simple/price`.
- `rug_guard/solana_rpc.py` — raw Solana JSON-RPC (default
  `https://api.mainnet-beta.solana.com`, override `SOLANA_RPC_URL`).
  Parses the Mint account by hand (mint authority, freeze authority, supply,
  decimals) and reads largest token accounts for holder concentration.
  No API key needed. Verified live 4 Dec 2026 (getHealth ok).
- `rug_guard/scoring.py` — transparent rule-based risk model (0-100).
  Every rule cites its data source. Verdicts: 0-29 PASS, 30-59 CAUTION,
  60+ AVOID.
- `rug_guard/scout.py` — pipeline: new pools → per-token diligence → score
  → ranked brief (Markdown + JSON) in `reports/`.
- `rug_guard/memo.py` — renders the due-diligence memo (Markdown + JSON)
  with a source table (every figure → endpoint/RPC call).
- `rug_guard/__main__.py` — CLI: `scout`, `check <mint>`, `watch`.
- `tests/` — unittest; live tests use the public API, key-gated paths use
  fixtures in `data/fixtures/`.

## Risk model (v1)
- Mint authority still live: +30 (RPC mint parse / Token Info)
- Freeze authority still live: +20
- Top-10 holders > 50% of supply: +20; > 30%: +10
- Liquidity (reserve USD): < $1k +25; < $10k +15; < $50k +5
- Pool age < 1h: +5
- FDV > $10M while liquidity < $50k: +10
- 24h price change < -80%: +10; > +500%: +5
- GT score (if available): high risk flags add up to +10

## Known constraints (verified 4 Dec 2026)
- VM Sentinel policy blocks outbound requests to pro-api.coingecko.com that
  carry the `x-cg-pro-api-key` header (403 policy_denied). Do NOT evade it
  (no query-param key, no alternate header). Consequence: the Pro key path
  cannot be live-tested from this VM; it is tested via the public API
  (same code, base-URL swap) + fixtures. Judges run outside this VM, so
  their key works. Reported to parent in the final handoff.
- Public API: `new_pools`, `simple/price`, `coins/*` work without a key;
  `tokens/{addr}/info` and `tokens/{addr}/pools` need a key (401).
- Solana RPC works from this VM (no key needed).
- Video generation is NOT available (403, lasting). Demo video is built
  with PIL/ffmpeg slideshow + captions (+ TTS voiceover if installable).

## Timeline
- 4 Dec: research + build core (scout/check/watch) + tests.
- 5-6 Dec: polish, README, screenshots, demo video.
- 7-11 Dec: iterate (more tokens, edge cases), dry-run judge flow in a
  clean checkout.
- 12-13 Dec: submit on Superteam (browser step — parent).
- 15 Dec 23:59 UTC: hard deadline.
