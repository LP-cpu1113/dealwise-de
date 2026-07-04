"""Claude API wrapper — explanation only.

IMPORTANT: The LLM never calculates anything. All numbers come from
core/buying_power.py, core/object_check.py, core/deal_analysis.py. This
module's only job is to turn already-computed results into one plain-language
explanation block per page.
"""

from __future__ import annotations

import anthropic

from config.settings import ANTHROPIC_API_KEY, CLAUDE_MODEL
from core.models import BuyingPowerResult, DealAnalysisResult, ObjectCheckResult

_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY)

_SYSTEM_PROMPT = (
    "You explain German real estate investment numbers to a non-expert buyer. "
    "You are given figures that have already been computed by deterministic "
    "code — never calculate, estimate, or invent any number yourself; only "
    "describe and interpret the numbers you're given. Write exactly one short "
    "paragraph (3-5 sentences) in plain, friendly English. No headers, no "
    "bullet points, no markdown formatting."
)


def explain_buying_power(result: BuyingPowerResult) -> str:
    """One paragraph summarizing the user's buying power in plain language."""
    prompt = (
        "Here is the user's Step 1 buying power result:\n"
        f"- Bank likely limit (loan amount only, before adding equity): "
        f"{result.bank_likely_limit:,.0f} EUR\n"
        f"- Max safe property price: {result.max_safe_price:,.0f} EUR\n"
        f"- Recommended search range: {result.recommended_search_min:,.0f} - "
        f"{result.recommended_search_max:,.0f} EUR\n"
        f"- Maximum affordable monthly mortgage payment (after all real expenses): "
        f"{result.max_affordable_monthly_payment:,.0f} EUR\n"
        f"- Total monthly expenses counted: {result.total_monthly_expenses:,.0f} EUR\n"
        f"- Remaining loan balance when the {result.fixed_rate_term_years}-year fixed-rate term ends "
        f"(what would need refinancing): {result.remaining_balance_at_refinancing:,.0f} EUR\n\n"
        "Explain what this means for how much property they can realistically shop for, and "
        "briefly mention that the remaining balance will need refinancing at whatever rate is "
        "available then."
    )
    return _call_claude(prompt)


def explain_object_check(result: ObjectCheckResult) -> str:
    """One paragraph summarizing whether the listing fits the user's budget."""
    listing = result.listing
    costs = result.purchase_costs
    prompt = (
        "Here is the user's Step 2 object check result:\n"
        f"- Listing price: {listing.purchase_price:,.0f} EUR\n"
        f"- Location: {listing.location or 'unknown'}\n"
        f"- Grunderwerbsteuer (property transfer tax): {costs.grunderwerbsteuer:,.0f} EUR\n"
        f"- Notary costs: {costs.notary_costs:,.0f} EUR\n"
        f"- Makler (agent) costs: {costs.makler_costs:,.0f} EUR\n"
        f"- Total purchase costs on top of the price: {costs.total_purchase_costs:,.0f} EUR\n"
        f"- Verdict against their buying power: {result.verdict}\n\n"
        "Explain what this verdict means for the user in plain language."
    )
    return _call_claude(prompt)


def explain_deal_analysis(result: DealAnalysisResult) -> str:
    """One paragraph summarizing the investment score and key deal metrics."""
    score = result.investment_score
    prompt = (
        "Here is the user's Step 3 deal analysis result:\n"
        f"- Investment score: {score.total_score:.0f}/100 "
        f"(Cash Flow {score.cash_flow_score:.0f}, Financing {score.financing_score:.0f}, "
        f"Tax Efficiency {score.tax_efficiency_score:.0f}, Risk {score.risk_score:.0f}, "
        f"Deal Quality {score.deal_quality_score:.0f})\n"
        f"- Bankability (likely bank financing tier): {result.bankability_ltv_tier}%\n"
        f"- Monthly cash flow: {result.monthly_cash_flow:,.0f} EUR\n"
        f"- Year-1 tax estimate (negative = tax loss/shield): "
        f"{result.tax_estimate_year1:,.0f} EUR\n"
        f"- Equity after 10 years: {result.equity_after_10_years:,.0f} EUR\n"
        f"- Break-even rent (rent needed to cover all costs): "
        f"{result.break_even_rent:,.0f} EUR\n"
        f"- Refinancing risk: {result.refinancing_risk}\n\n"
        "Explain what this overall deal looks like for the user."
    )
    return _call_claude(prompt)


def _call_claude(prompt: str) -> str:
    """Shared low-level call. Explanation prompts must instruct Claude to
    describe the given numbers only — never to compute or estimate new ones."""
    response = _client.messages.create(
        model=CLAUDE_MODEL,
        max_tokens=500,
        system=_SYSTEM_PROMPT,
        messages=[{"role": "user", "content": prompt}],
    )
    return next(block.text for block in response.content if block.type == "text")
