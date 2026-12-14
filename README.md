# RugGuard Scout

**An autonomous Solana new-token due-diligence agent, powered by CoinGecko API.**

Every few seconds a new pool appears on Solana. Most are harmless; some are
designed to rug. Nobody can diligence them by hand. RugGuard Scout watches
the newest Solana pools, runs a transparent risk pipeline on each token, and
publishes a ranked brief — every number traceable to the data behind it.

> **Demo video (2:06):** https://github.com/Aleshaolshop29/rugguard-scout/blob/main/demo/rugguard-demo.mp4
> *(video file: [`demo/rugguard-demo.mp4`](demo/rugguard-demo.mp4))*

Built for **Long Tail: A Solana Hackathon** (Superteam Earn) — track **AI Agents**,
by **@aleshadev** (Muhammad Iqbal Al Farisy). December 2026.

![Scout brief](docs/screenshot-brief.png)
![Due-diligence memo](docs/screenshot-memo.png)

## What it does

1. **Scout** — scans the newest Solana pools via CoinGecko onchain data,
   diligences each token, and writes a ranked brief (Markdown + JSON).
2. **Check** — `check <mint-address>` writes a full due-diligence memo for
   any Solana token: price, liquidity, FDV, holder concentration, mint and
   freeze authority, with a verdict.
3. **Watch** — watches a list of tokens and alerts when a risk score changes.

### Verdicts

| Verdict | Score | Meaning |
|---|---|---|
| PASS | 0–29 | No material risk found in the checked sources. |
| CAUTION | 30–59 | One or more real concerns — trade with care. |
| AVOID | 60+ | High risk — live mint/freeze authority, extreme concentration, or near-zero liquidity. |

Every point in a score names the rule and the source that produced it. If a
source is unavailable, the memo says so and adds a small uncertainty penalty
instead of pretending the check passed.

## Quickstart

```bash
git clone https://github.com/Aleshaolshop29/rugguard-scout.git
cd rugguard-scout
pip install -r requirements.txt
cp .env.example .env   # then put your CoinGecko API key in .env
```

```bash
# Scan the 20 newest Solana pools and print the brief
python -m rug_guard scout --limit 20

# Due-diligence memo for one token (BONK shown as an example)
python -m rug_guard check DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263

# Watch a list of tokens, alert on risk changes (every 5 minutes)
python -m rug_guard watch --config watchlist.json --interval 300
```

No API key? The agent still works: it falls back to CoinGecko's public API
and Solana RPC, and the memo lists exactly which sources were skipped.
With an Analyst key (free for hackathon builders until 31 Dec 2026) the
key-gated endpoints — Token Info and pool megafilter — switch on and the
memos get GT scores and holder distribution.

Environment variables (all optional except the key for full data):

| Variable | Default | Purpose |
|---|---|---|
| `COINGECKO_API_KEY` | — | Analyst key. Never commit it; `.env` is git-ignored. |
| `COINGECKO_BASE_URL` | `https://pro-api.coingecko.com/api/v3` | Override for testing (public API). |
| `SOLANA_RPC_URL` | `https://api.mainnet-beta.solana.com` | Solana JSON-RPC endpoint. |

## How CoinGecko API is used

CoinGecko data drives the whole product — the agent cannot score anything
without it.

| Endpoint | Used for |
|---|---|
| `GET /onchain/networks/solana/new_pools` | The scout's input: pools minted seconds ago, with price, liquidity, FDV, volume, age. |
| `GET /onchain/networks/solana/tokens/{mint}/info` *(key)* | GT scores, holder distribution, mint/freeze authority. |
| `GET /onchain/networks/solana/tokens/{mint}/pools` *(key)* | All pools a token trades in. |
| `GET /onchain/simple/networks/solana/token_price/{mint}` *(key)* | Live onchain price + 24h change. |
| `GET /onchain/pools/megafilter` *(key)* | Filtered pool discovery by liquidity / FDV / volume. |
| `GET /coins/{platform}/contract/{mint}` | Identify any mint: name, symbol, price, market cap. |
| `GET /simple/price` | Reference prices (SOL, BTC) for context. |

GeckoTerminal (CoinGecko's onchain API) is used only as a fallback for pool
liquidity when the key-gated pool endpoints are unavailable. Attribution
"Data by CoinGecko API" appears on every memo and brief.

## How Solana is used

Solana integration is not decorative — the agent reads the chain directly
and cross-checks CoinGecko's data against it:

- **Mint authority / freeze authority** — parsed from the raw SPL Token
  mint account via `getAccountInfo` (hand-rolled parser, no heavy SDK).
  A live mint authority means supply can be inflated; a live freeze
  authority means holders can be frozen.
- **Holder concentration** — top-10 share computed from
  `getTokenLargestAccounts` against total supply from `getTokenSupply`.
- **Supply cross-check** — mint-account supply is verified against
  `getTokenSupply`; the two have agreed on every token tested.
- All onchain reads go through plain Solana JSON-RPC, so any RPC endpoint
  works via `SOLANA_RPC_URL`.

## The risk model

Transparent and rule-based (see `rug_guard/scoring.py`):

| Rule | Points | Source |
|---|---|---|
| Mint authority still live | +30 | Solana RPC / Token Info |
| Freeze authority still live | +20 | Solana RPC / Token Info |
| Top-10 holders own > 50% | +20 | Largest accounts / Token Info |
| Top-10 holders own > 30% | +10 | Largest accounts / Token Info |
| Liquidity < $1k / < $10k / < $50k | +25 / +15 / +5 | Pool data |
| Pool younger than 1 hour | +5 | new_pools |
| FDV > $10M with liquidity < $50k | +10 | Pool data |
| 24h price change < −80% / > +500% | +10 / +5 | Pool data |
| GeckoTerminal score < 30 | +10 | Token Info |
| Authority / holders unverifiable | +10 / +5 / +5 | (uncertainty penalty) |

## Project layout

```
rugguard-scout/
├── rug_guard/
│   ├── __init__.py
│   ├── __main__.py      # CLI: scout / check / watch
│   ├── coingecko.py     # CoinGecko client (key from env only)
│   ├── solana_rpc.py    # Solana JSON-RPC + mint parser + base58
│   ├── scoring.py       # transparent risk model
│   ├── scout.py         # new-pool pipeline + evidence gathering
│   └── memo.py          # Markdown + JSON rendering
├── tests/               # unittest (unit + live, RUGGUARD_LIVE_TESTS=1)
├── data/fixtures/       # recorded API responses for key-gated paths
├── tools/               # screenshot + demo-video builders
├── demo/                # demo video
├── docs/                # screenshots for this README
└── reports/             # generated briefs/memos (git-ignored)
```

## Tests

```bash
python -m unittest discover -s tests -v            # unit tests (offline)
RUGGUARD_LIVE_TESTS=1 python -m unittest discover -s tests -v   # + live API/RPC
```

16 tests, all passing (4 Dec 2026). Live tests use only the public API and
Solana RPC — no key needed.

## Verified live results (4 Dec 2026)

- Scout run, 10 newest Solana pools: **5 PASS, 5 CAUTION, 0 AVOID** —
  real tokens, real liquidity figures, authorities verified onchain.
  See [`docs/samples/brief-sample.md`](docs/samples/brief-sample.md)
  (a real run from 4 Dec 2026; live reports land in `reports/`).
- `check` on BONK: **PASS 5/100** — authorities revoked, price
  $0.000002, FDV $176.68M, liquidity $199,188.
- Mint parser cross-checked: BONK supply from the raw mint account equals
  `getTokenSupply` exactly.

## Limitations (honest)

- Token Info and megafilter need an Analyst key; without one the agent
  works from public endpoints + Solana RPC and says what it could not check.
- The public Solana RPC rate-limits `getTokenLargestAccounts` hard; the
  client backs off, then degrades (uncertainty penalty) instead of failing.
  Point `SOLANA_RPC_URL` at a private endpoint for heavy use.
- Scores are a screening tool, not financial advice. A PASS token can still
  lose money; an AVOID token can still pump.

## Attribution

Data by [CoinGecko API](https://www.coingecko.com/en/api). Built December
2026 for the Long Tail Solana hackathon. This project is research software,
not financial advice.
