# DealWise

AI-powered German real estate investment analyzer, built with Streamlit and deployed on Railway.

DealWise answers one question: **"Should I buy this investment property?"**
The user only provides three inputs — a property URL, net income, and available capital. Everything else (financing limits, purchase costs, cash flow, tax, score) is calculated automatically.

## Product flow (Phase 1)

1. **Buying Power** — income, existing loans, savings, and mortgage preferences → max safe price, aggressive limit, bank likely limit, recommended search range.
2. **Object Check** — paste a listing URL → scraped listing data compared against your buying power, plus purchase cost estimate (Grunderwerbsteuer, notary, Makler).
3. **Deal Analysis** — Investment Score (0-100, fully transparent breakdown), bankability, monthly cash flow, year-1 tax estimate, 10-year equity projection, break-even rent, refinancing risk.

Every number is computed by deterministic Python in `core/`. The Claude API (`llm/`) is only ever used to explain results already computed — it never calculates anything.

## Project structure

```
dealwise-de/
├── DealWise.py                # Landing page, global Streamlit config
├── pages/                     # One file per step (Streamlit multipage app)
│   ├── 1_Buying_Power.py
│   ├── 2_Object_Check.py
│   └── 3_Deal_Analysis.py
├── core/                      # All calculation logic (pure Python, no I/O)
│   ├── models.py              # Shared pydantic models between steps
│   ├── buying_power.py        # Step 1 bank/affordability logic
│   ├── object_check.py        # Step 2 comparison + purchase costs
│   └── deal_analysis.py       # Step 3 score, cash flow, tax, equity, risk
├── scraping/                  # Listing extraction
│   ├── playwright_scraper.py  # Kleinanzeigen.de scraper (only auto-scraped source, see below)
│   ├── apify_fallback.py      # Not wired in yet — placeholder for Immowelt/ImmoScout24 later
│   └── parser.py              # Shared field normalization
├── llm/
│   └── explainer.py           # Claude API — explanation only, never calculation
├── ui/
│   └── components.py          # Shared Streamlit widgets (score gauge, cards, badges)
├── utils/
│   ├── formatting.py          # Currency / number / unit formatting
│   └── session_state.py       # Typed helpers over st.session_state
├── config/
│   └── settings.py            # Env vars + bank/tax/scoring constants
├── phase2/                    # Placeholders only — no logic yet
│   ├── portfolio_dashboard/
│   ├── tax_module/
│   ├── mortgage_rates/
│   └── bank_comparison/
├── tests/
├── .streamlit/config.toml     # Theme + server config
├── railway.toml               # Railway build/deploy config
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
# fill in ANTHROPIC_API_KEY (required) and APIFY_API_TOKEN (optional fallback)

streamlit run DealWise.py
```

## Scraping sources

Confirmed by direct testing (not assumption): Immowelt.de and ImmoScout24.de
both block automated access to listing detail pages — Immowelt with a
DataDome CAPTCHA, ImmoScout24 with AWS WAF Bot Control — even with a real
headless browser and stealth tweaks (hidden `navigator.webdriver`, custom
fingerprint). Kleinanzeigen.de has no such protection and exposes all the
fields DealWise needs (price, Wohnfläche, Zimmer, Baujahr, Hausgeld, energy
class in the description text).

So for now:
- **Kleinanzeigen.de** listings are scraped automatically via Playwright.
- **Immowelt / ImmoScout24** (and anything else) fall back straight to the manual entry form — never a blank screen.

`scraping/apify_fallback.py` is a placeholder for later, in case paying for
an unblocking service for Immowelt/ImmoScout24 becomes worthwhile once the
rest of the app is fully functional.

## Environment variables

| Variable | Required | Purpose |
|---|---|---|
| `ANTHROPIC_API_KEY` | Yes | Claude API — result explanations |
| `APIFY_API_TOKEN` | No | Reserved for a future Immowelt/ImmoScout24 fallback (not currently used) |
| `CLAUDE_MODEL` | No | Overrides the default Claude model (default: `claude-opus-4-8`) |

## Deployment (Railway)

`railway.toml` builds with Nixpacks and runs:

```
playwright install chromium --with-deps && streamlit run DealWise.py --server.port $PORT --server.address 0.0.0.0
```

Set `ANTHROPIC_API_KEY` (and optionally `APIFY_API_TOKEN`) as Railway environment variables before deploying.

## Status

Phase 1 is functionally complete end-to-end: `scraping/` (Kleinanzeigen.de), `core/` (buying power, object check, deal analysis) and `llm/explainer.py` (Claude explanations) are all implemented and tested through the full 3-step flow in a real browser. If the Claude API call fails for any reason (bad key, rate limit, network), the affected page shows a graceful "AI explanation unavailable" caption instead of crashing — the calculated numbers above it are unaffected either way. Phase 2 folders (`phase2/`) remain empty placeholders for portfolio dashboard, tax module, mortgage rate history, and bank rate comparison — no logic planned until Phase 1 has real-world usage.
