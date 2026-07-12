# DealWise

AI-powered German real estate investment analyzer, built with Streamlit and deployed on Railway.

DealWise answers one question: **"Should I buy this investment property?"** —
from a specific listing you paste in, or by browsing what's currently on the
market within your budget. Every number (financing limits, purchase costs,
cash flow, tax, rent estimate, Investment Score) is computed by deterministic
Python; the Claude API only ever explains results already computed, never
calculates anything itself.

## Product flow

1. **Buying Power** — income, existing loans, savings, other owned
   properties, and mortgage preferences → max safe price, bank likely limit,
   recommended search range.
2. **Object Check** — paste a listing URL (Kleinanzeigen.de, immobilien.de,
   or Quoka.de are scraped automatically; other sites via manual entry) →
   compared against your buying power, plus purchase cost estimate
   (Grunderwerbsteuer, notary, Grundbuch, Makler).
3. **Deal Analysis** — Investment Score (0-100, fully transparent
   breakdown), bankability/LTV tier, monthly cash flow, year-1 tax estimate,
   10-year equity projection, break-even rent, refinancing risk.
4. **Rent History & Forecast** — this listing's estimated rent (hedonic
   regression trained on real comps) plus a historical Mietspiegel trend.
5. **Tax Impact** — multi-year Anlage V projection using the real §32a EStG
   progressive tax formula.
6. **Deal Comparison** — every property analyzed and saved, side by side,
   persisted in SQLite (survives a restart, unlike the rest of the app's
   session-only state).
7. **Deal Suggestions** — live search across immobilien.de and Quoka.de for
   listings within budget, each run through the same Object Check/Deal
   Analysis pipeline and ranked by Investment Score.
8. **Interest Rate Forecast** — real per-term mortgage rates today, projected
   30 years forward via mean-reversion, grounded in Bundesbank rate history
   back to 1967.
9. **Bank Rates** — real, current rate examples published by individual
   banks (PAngV), refreshed monthly.

## Project structure

```
dealwise-de/
├── DealWise.py                  # Entry point: st.navigation() setup, landing page
├── pages/                       # One file per step (Streamlit multipage app)
│   ├── 1_Buying_Power.py
│   ├── 2_Object_Check.py
│   ├── 3_Deal_Analysis.py
│   ├── 4_Rent_History_and_Forecast.py
│   ├── 5_Tax_Impact.py
│   ├── 6_Deal_Comparison.py
│   ├── 7_Deal_Suggestions.py
│   ├── 8_Interest_Rate_Forecast.py
│   └── 9_Bank_Rates.py
├── core/                        # Core calculation logic (pure Python, no I/O)
│   ├── models.py                # Shared pydantic models between steps
│   ├── buying_power.py          # Step 1 bank/affordability logic
│   ├── object_check.py          # Step 2 comparison + purchase costs
│   ├── deal_analysis.py         # Step 3 score, cash flow, tax, equity, risk
│   ├── rate_calibration.py      # Static rate table calibrated against live bank quotes
│   ├── plz_bundesland.py        # Postal code -> Bundesland lookup
│   └── db.py                    # SQLite connection (portfolio persistence)
├── scraping/                    # Listing extraction
│   ├── playwright_scraper.py    # Kleinanzeigen.de scraper
│   ├── sale_listings.py         # immobilien.de + Quoka.de live search (Deal Suggestions)
│   ├── rent_comps.py            # Rent estimation pipeline (real comps -> model -> fallback)
│   ├── apify_fallback.py        # Not wired in — placeholder for a paid unblocking service
│   └── parser.py                # Shared field normalization
├── phase2/                      # Fully implemented, despite the name
│   ├── rent_model/              # Hedonic rent regression (Random Forest + XGBoost), trained on real comps
│   ├── rent_history/            # Berlin Mietspiegel historical trend (2003-2026, sourced)
│   ├── rate_forecast/           # Holt's trend / mean-reversion forecasting utilities
│   ├── mortgage_rates/          # Bundesbank MFI-Zinsstatistik fetcher (2003+) + pre-2003 series
│   ├── bank_comparison/         # Live bank rate scraper
│   ├── tax_module/              # Multi-year Anlage V / §32a EStG projection
│   └── portfolio_dashboard/     # SQLite-backed Deal Comparison storage
├── llm/
│   └── explainer.py             # Claude API — explanation only, never calculation
├── ui/
│   └── components.py            # Shared Streamlit widgets (score gauge, cards, badges)
├── utils/
│   ├── formatting.py            # Currency / number / unit formatting
│   ├── session_state.py         # Typed helpers over st.session_state
│   └── persistence.py           # Form-state persistence to disk (survives a server restart)
├── config/
│   └── settings.py              # Env vars + bank/tax/scoring/rent constants
├── research/                    # Sourcing notes for real-world constants (rates, costs, ranges)
├── tests/
├── .streamlit/config.toml       # Theme + server config
├── railway.toml                 # Railway build/deploy config
├── requirements.txt
└── .env.example
```

## Setup

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
playwright install chromium --with-deps

cp .env.example .env
# fill in ANTHROPIC_API_KEY (required) and APIFY_API_TOKEN (optional, unused fallback)

streamlit run DealWise.py
```

If you hit `OSError: [Errno 28] inotify watch limit reached` locally, run with
`streamlit run DealWise.py --server.fileWatcherType poll` instead — a
container/VM environment limit, not a project issue.

## Scraping sources

Confirmed by direct testing (not assumption): Immowelt.de and ImmoScout24.de
both block automated access to listing detail pages — Immowelt with a
DataDome CAPTCHA, ImmoScout24 with AWS WAF Bot Control — even with a real
headless browser and stealth tweaks. Kleinanzeigen.de, immobilien.de, and
Quoka.de have no such protection.

So:
- **Kleinanzeigen.de, immobilien.de, Quoka.de** listings are scraped
  automatically via Playwright (Object Check and Deal Suggestions).
- **Immowelt / ImmoScout24 / Immonet / Markt.de** (and anything else) fall
  back to manual entry — never a blank screen.

`scraping/apify_fallback.py` is a placeholder for later, in case paying for
an unblocking service for the AGB-blocked sources becomes worthwhile.

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | Claude API — result explanations |
| `APIFY_API_TOKEN` | No | Reserved for a future scraping fallback (not currently used) |
| `CLAUDE_MODEL` | No | Overrides the default Claude model (default: `claude-opus-4-8`) |
| `DEALWISE_DB_PATH` | No | SQLite path for portfolio storage (default: `data/dealwise.db`) |

## Deployment (Railway)

`railway.toml` builds with Nixpacks and runs:

```
playwright install --with-deps chromium && streamlit run DealWise.py --server.port $PORT --server.address 0.0.0.0
```

Set `ANTHROPIC_API_KEY` as a Railway environment variable before deploying.
Railway's filesystem is ephemeral across deploys/restarts unless a Volume is
mounted at the SQLite DB path — without one, the Deal Comparison portfolio
resets on every redeploy.

## Status

All 9 pages are implemented and tested (`pytest tests/`, currently 128
passing). If the Claude API call fails for any reason (bad key, rate limit,
network), the affected page shows a graceful "AI explanation unavailable"
caption instead of crashing — the calculated numbers above it are unaffected
either way.
