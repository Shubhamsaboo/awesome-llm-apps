"""Shared extraction, analysis, and Streamlit UI for the AI Real Estate Agent Team."""

from __future__ import annotations

import json
import os
import re
import time
from typing import Any, Callable, List, Optional

from agno.agent import Agent
from agno.run.base import RunStatus
from firecrawl import FirecrawlApp
from pydantic import BaseModel, Field
import streamlit as st

WEBSITES = ("Zillow", "Realtor.com", "Trulia", "Homes.com")


class PropertyDetails(BaseModel):
    address: str = Field(description="Full property address")
    price: Optional[str] = Field(default=None, description="Property price")
    bedrooms: Optional[str] = Field(default=None, description="Number of bedrooms")
    bathrooms: Optional[str] = Field(default=None, description="Number of bathrooms")
    square_feet: Optional[str] = Field(default=None, description="Square footage")
    property_type: Optional[str] = Field(default=None, description="Type of property")
    description: Optional[str] = Field(default=None, description="Property description")
    features: Optional[List[str]] = Field(default=None, description="Property features")
    agent_contact: Optional[str] = Field(default=None, description="Agent contact info")
    listing_url: Optional[str] = Field(default=None, description="Original listing URL")


class PropertyListing(BaseModel):
    properties: List[PropertyDetails] = Field(description="List of properties found")
    total_count: int = Field(description="Total number of properties found")
    source_website: str = Field(description="Website where properties were found")


def _prop_value(prop: Any, key: str, default: str = "Not specified") -> str:
    value = prop.get(key) if isinstance(prop, dict) else getattr(prop, key, None)
    return str(value) if value not in (None, "") else default


def _build_search_urls(city: str, state: str, selected_websites: list[str]) -> list[str]:
    city_slug = city.strip().replace(" ", "-").lower()
    city_trulia = city.strip().replace(" ", "_")
    state_upper = state.strip().upper()
    state_lower = state.strip().lower()
    zillow_loc = f"{city_slug}-{state_upper}" if state_upper else city_slug
    realtor_loc = f"{city_slug}_{state_upper}" if state_upper else city_slug
    trulia_path = f"{state_upper}/{city_trulia}/" if state_upper else f"for_sale/{city_trulia}/"
    homes_loc = f"{city_slug}-{state_lower}" if state_lower else city_slug
    urls = {
        "Zillow": f"https://www.zillow.com/homes/for_sale/{zillow_loc}/",
        "Realtor.com": f"https://www.realtor.com/realestateandhomes-search/{realtor_loc}/pg-1",
        "Trulia": f"https://www.trulia.com/{trulia_path}",
        "Homes.com": f"https://www.homes.com/homes-for-sale/{homes_loc}/",
    }
    return [urls[site] for site in selected_websites if site in urls]


def _extract_properties(
    firecrawl: FirecrawlApp,
    city: str,
    state: str,
    user_criteria: dict[str, Any],
    selected_websites: list[str],
) -> list[dict[str, Any]]:
    urls = _build_search_urls(city, state, selected_websites)
    if not urls:
        raise ValueError("Select at least one website to search.")

    prompt = (
        "Extract every visible property listing matching these criteria:\n"
        f"- Budget: {user_criteria.get('budget_range', 'Any')}\n"
        f"- Property Type: {user_criteria.get('property_type', 'Any')}\n"
        f"- Bedrooms: {user_criteria.get('bedrooms', 'Any')}\n"
        f"- Bathrooms: {user_criteria.get('bathrooms', 'Any')}\n"
        f"- Min Square Feet: {user_criteria.get('min_sqft', 'Any')}\n"
        f"- Special Features: {user_criteria.get('special_features', 'Any')}\n\n"
        "For each listing include address, price, bedrooms, bathrooms, square_feet, "
        "property_type, description, agent_contact, and listing_url when available."
    )
    raw = firecrawl.extract(urls, prompt=prompt, schema=PropertyListing.model_json_schema())
    if hasattr(raw, "success") and raw.success:
        data = getattr(raw, "data", None) or {}
    elif isinstance(raw, dict) and raw.get("success"):
        data = raw.get("data") or {}
    else:
        raise RuntimeError("Firecrawl did not return property listings.")

    properties = data.get("properties") or []
    if not properties:
        raise RuntimeError(
            "No properties were extracted. Try broadening your criteria or choosing another site."
        )
    return properties


def _run_agent(agent: Agent, prompt: str, step_name: str) -> str:
    result = agent.run(prompt)
    status = getattr(result, "status", None)
    text = result.content if isinstance(getattr(result, "content", None), str) else ""
    if status is not None and status != RunStatus.completed:
        raise RuntimeError(f"{step_name} failed: {text.strip() or status}")
    if not text.strip():
        raise RuntimeError(f"{step_name} returned an empty response.")
    return text.strip()


def run_property_analysis(
    *,
    llm: Any,
    firecrawl_api_key: str,
    city: str,
    state: str,
    user_criteria: dict[str, Any],
    selected_websites: list[str],
    on_progress: Callable[[float, str], None],
    firecrawl_factory: Callable[..., FirecrawlApp] = FirecrawlApp,
) -> dict[str, Any]:
    """Extract listings with Firecrawl, then run Market Analysis and Valuation agents."""
    on_progress(0.2, "Searching listings with Firecrawl...")
    firecrawl = firecrawl_factory(api_key=firecrawl_api_key)
    properties = _extract_properties(firecrawl, city, state, user_criteria, selected_websites)

    summary_rows = [
        {
            "number": idx,
            "address": _prop_value(prop, "address", "Address not available"),
            "price": _prop_value(prop, "price", "Price not available"),
            "property_type": _prop_value(prop, "property_type", "Unknown"),
            "bedrooms": _prop_value(prop, "bedrooms"),
            "bathrooms": _prop_value(prop, "bathrooms"),
            "square_feet": _prop_value(prop, "square_feet"),
        }
        for idx, prop in enumerate(properties, 1)
    ]

    on_progress(0.5, f"Found {len(properties)} listings. Running market analysis...")
    market_agent = Agent(
        name="Market Analysis Agent",
        model=llm,
        markdown=True,
        instructions=[
            "Provide concise bullet-point insights on market condition, key neighborhoods, "
            "and investment outlook. Keep each section under 100 words.",
        ],
    )
    location_label = f"{city}, {state}" if state else city
    market_prompt = (
        f"Provide concise market analysis for {len(properties)} properties in {location_label}.\n"
        f"User budget: {user_criteria.get('budget_range', 'Any')}.\n"
        f"Extracted listings:\n{json.dumps(summary_rows, indent=2)}\n\n"
        "Cover market condition, key neighborhoods, and investment outlook."
    )
    market_analysis = _run_agent(market_agent, market_prompt, "Market analysis")

    on_progress(0.8, "Evaluating individual properties...")
    valuation_agent = Agent(
        name="Property Valuation Agent",
        model=llm,
        markdown=True,
        instructions=[
            "For each property, output a brief assessment starting with '**Property N: <address>**' "
            "with bullet points for Value, Investment Potential, and Recommendation (under 50 words each).",
        ],
    )
    valuation_prompt = (
        f"User budget: {user_criteria.get('budget_range', 'Any')}\n\n"
        f"Properties:\n{json.dumps(summary_rows, indent=2)}"
    )
    valuations = _run_agent(valuation_agent, valuation_prompt, "Property valuation")

    on_progress(1.0, "Analysis complete.")
    return {
        "properties": properties,
        "market_analysis": market_analysis,
        "property_valuations": valuations,
        "total_properties": len(properties),
    }


PRICE_RE = re.compile(
    r"\$?\s*([0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?)"
    r"\s*(thousand|million|billion|[kmb])?\b",
    re.IGNORECASE,
)
PRICE_MULTIPLIERS = {
    "k": 1_000,
    "thousand": 1_000,
    "m": 1_000_000,
    "million": 1_000_000,
    "b": 1_000_000_000,
    "billion": 1_000_000_000,
}


def _parse_price(raw: str) -> Optional[int]:
    match = PRICE_RE.search(raw or "")
    if not match:
        return None
    amount = float(match.group(1).replace(",", ""))
    suffix = (match.group(2) or "").lower()
    return round(amount * PRICE_MULTIPLIERS.get(suffix, 1))


def _average_price(properties: list[Any]) -> str:
    numbers = []
    for prop in properties:
        parsed = _parse_price(_prop_value(prop, "price", ""))
        if parsed and parsed > 0:
            numbers.append(parsed)
    return f"${round(sum(numbers) / len(numbers)):,}" if numbers else "N/A"


def _render_results(result: dict[str, Any]) -> None:
    properties = result["properties"]
    col1, col2 = st.columns(2)
    col1.metric("Properties Found", result["total_properties"])
    col2.metric("Average Price", _average_price(properties))

    tab_props, tab_market, tab_val = st.tabs(["🏠 Properties", "📊 Market Analysis", "💰 Valuations"])

    with tab_props:
        for idx, prop in enumerate(properties, 1):
            address = _prop_value(prop, "address", "Address not available")
            price = _prop_value(prop, "price", "Price not available")
            url = _prop_value(prop, "listing_url", "")
            left, right = st.columns([3, 1])
            left.subheader(f"#{idx} {address}")
            right.metric("Price", price)
            st.write(
                f"**Type:** {_prop_value(prop, 'property_type')} | "
                f"**Beds/Baths:** {_prop_value(prop, 'bedrooms')}/{_prop_value(prop, 'bathrooms')} | "
                f"**Area:** {_prop_value(prop, 'square_feet')}"
            )
            description = _prop_value(prop, "description", "")
            if description:
                st.write(description)
            if url.startswith(("http://", "https://")):
                st.link_button("View Listing", url)
            st.divider()

    with tab_market:
        st.markdown(result["market_analysis"])

    with tab_val:
        st.markdown(result["property_valuations"])


def render_app(
    *,
    title: str,
    caption: str,
    require_google_key: bool,
    build_llm: Callable[[str], Any],
    model_label: str,
) -> None:
    """Render the Streamlit interface for either the cloud (Gemini) or local (Ollama) app."""
    st.set_page_config(page_title=title, page_icon="🏠", layout="wide")
    st.title(title)
    st.caption(caption)

    with st.sidebar:
        st.header("Configuration")
        st.caption(f"Model: `{model_label}`")
        google_key = ""
        if require_google_key:
            google_key = st.text_input(
                "Google AI API Key",
                value=os.getenv("GOOGLE_API_KEY", ""),
                type="password",
                help="Get a key from Google AI Studio.",
            ).strip()
        firecrawl_key = st.text_input(
            "Firecrawl API Key",
            value=os.getenv("FIRECRAWL_API_KEY", ""),
            type="password",
            help="Get a key from https://firecrawl.dev.",
        ).strip()

        st.subheader("Search Sources")
        selected_websites = [
            site for site in WEBSITES if st.checkbox(site, value=site in ("Zillow", "Realtor.com"))
        ]

    with st.form("property_preferences"):
        col1, col2 = st.columns(2)
        with col1:
            city = st.text_input("City", placeholder="e.g., Austin")
            state = st.text_input("State / Province (optional)", placeholder="e.g., TX")
        with col2:
            min_price = st.number_input("Minimum Price ($)", min_value=0, value=500_000, step=50_000)
            max_price = st.number_input("Maximum Price ($)", min_value=0, value=1_500_000, step=50_000)

        col1, col2, col3, col4 = st.columns(4)
        property_type = col1.selectbox("Property Type", ["Any", "House", "Condo", "Townhouse", "Apartment"])
        bedrooms = col2.selectbox("Bedrooms", ["Any", "1", "2", "3", "4", "5+"])
        bathrooms = col3.selectbox("Bathrooms", ["Any", "1", "1.5", "2", "2.5", "3", "4+"])
        min_sqft = col4.number_input("Min Sq Ft", min_value=0, value=1000, step=100)

        special_features = st.text_area(
            "Special Features",
            placeholder="e.g., Yard, walkable neighborhood, parking",
        )
        submitted = st.form_submit_button("Start Property Analysis", type="primary")

    if not submitted:
        return

    missing = []
    if require_google_key and not google_key:
        missing.append("Google AI API Key")
    if not firecrawl_key:
        missing.append("Firecrawl API Key")
    if not city.strip():
        missing.append("City")
    if not selected_websites:
        missing.append("at least one website")
    if missing:
        st.error(f"Please provide: {', '.join(missing)}.")
        return

    criteria = {
        "budget_range": f"${min_price:,} - ${max_price:,}",
        "property_type": property_type,
        "bedrooms": bedrooms,
        "bathrooms": bathrooms,
        "min_sqft": min_sqft,
        "special_features": special_features.strip() or "None specified",
    }

    progress = st.progress(0.0)
    status = st.empty()

    def on_progress(pct: float, message: str) -> None:
        progress.progress(pct)
        status.text(message)

    try:
        started = time.time()
        result = run_property_analysis(
            llm=build_llm(google_key),
            firecrawl_api_key=firecrawl_key,
            city=city.strip(),
            state=state.strip(),
            user_criteria=criteria,
            selected_websites=selected_websites,
            on_progress=on_progress,
        )
        st.success(f"Analysis completed in {time.time() - started:.1f}s")
        _render_results(result)
    except Exception as exc:
        st.error(f"Analysis failed: {exc}")
