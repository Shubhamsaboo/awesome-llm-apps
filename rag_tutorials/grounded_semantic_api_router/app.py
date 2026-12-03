"""Streamlit UI for the Grounded Semantic API Router."""

from __future__ import annotations

import os

import streamlit as st
from dotenv import load_dotenv

from catalog import DEFAULT_API_CATALOG, RouteDecision
from extractor import build_llm_extractor, extract_parameters
from router import SemanticApiRouter, build_embedding_backend

load_dotenv()

st.set_page_config(
    page_title="Grounded Semantic API Router",
    page_icon="🧭",
    layout="wide",
)

SAMPLE_QUERIES = {
    "Refund with reason & amount": "Refund $25 on order 8820 because it arrived broken",
    "Invite teammate (all required fields)": "Invite sara@acme.dev to the workspace as an editor",
    "Missing required field (safe refusal)": "Reset password for the user who called earlier",
    "Date-range invoice query": "Fetch paid invoices from 2026-10-01 to 2026-10-31",
    "Out-of-domain query (abstain)": "What is the weather in Tokyo tomorrow?",
}


@st.cache_resource(show_spinner=False)
def get_router(mode: str) -> SemanticApiRouter:
    """Build and cache the router for the selected embedding backend."""
    return SemanticApiRouter(DEFAULT_API_CATALOG, embedder=build_embedding_backend(mode))


def evaluate_query(query: str, mode: str) -> RouteDecision:
    """Route `query` and run grounded schema parameter extraction."""
    router = get_router(mode)
    template, candidates, abstained = router.route(query)
    if abstained or template is None:
        return RouteDecision(query=query, candidates=candidates, abstained=True)

    llm_fn = build_llm_extractor(mode)
    extraction = extract_parameters(query, template, llm_extractor=llm_fn)
    return RouteDecision(
        query=query,
        selected_template=template,
        candidates=candidates,
        abstained=False,
        extraction=extraction,
    )


def render_decision(decision: RouteDecision) -> None:
    """Render Stage 1 routing scores, Stage 2 provenance, and missing/rejected checks."""
    col1, col2 = st.columns([1, 1.3])

    with col1:
        st.subheader("Stage 1 · Max-Pool Routing")
        if decision.abstained or decision.selected_template is None:
            st.warning("Abstained: no endpoint template crossed the confidence threshold.")
        else:
            st.success(
                f"**{decision.selected_template.method} `{decision.selected_template.path}`** "
                f"(`{decision.selected_template.name}`)"
            )
        for cand in decision.candidates:
            st.markdown(f"- `{cand.template_name}` — **{cand.score:.3f}** *(matched: \"{cand.matched_example}\")*")

    with col2:
        st.subheader("Stage 2 · Grounded Extraction")
        ext = decision.extraction
        if ext is None:
            st.info("No extraction run because Stage 1 abstained.")
            return

        if ext.ready_to_execute and decision.selected_template is not None:
            payload = {k: v.value for k, v in ext.parameters.items()}
            st.json(
                {
                    "method": decision.selected_template.method,
                    "path": decision.selected_template.path,
                    "payload": payload,
                }
            )
        else:
            st.error(
                f"Blocked execution: missing required field(s): `{', '.join(ext.missing_fields)}`"
            )

        if ext.parameters:
            st.markdown("**Extracted field provenance**")
            for name, entry in ext.parameters.items():
                st.markdown(f"- `{name}` = `{entry.value!r}` *(source: `{entry.source}`)*")

        if ext.rejected_ungrounded:
            st.warning(
                "Grounding gate rejected unverified LLM proposals: "
                + ", ".join(f"`{k}={v!r}`" for k, v in ext.rejected_ungrounded.items())
            )


with st.sidebar:
    st.header("Runtime Mode")
    mode_label = st.radio(
        "Embeddings & Extraction",
        ("offline", "ollama", "openai"),
        format_func=lambda m: {
            "offline": "Offline (Local hashing + Rules)",
            "ollama": "Ollama (Local LLM + Embeddings)",
            "openai": "OpenAI (Hosted API)",
        }[m],
    )
    if mode_label == "openai" and not os.getenv("OPENAI_API_KEY"):
        st.warning("Set `OPENAI_API_KEY` in `.env` before running OpenAI mode.")

    st.divider()
    st.subheader("Indexed Endpoints")
    for tpl in DEFAULT_API_CATALOG:
        st.caption(f"`{tpl.method}` `{tpl.path}` — {tpl.name}")

st.title("🧭 Grounded Semantic API Router")
st.caption(
    "Two-stage plain-English to REST endpoint routing: max-pool similarity recall, "
    "deterministic rules first, optional LLM fill, and a strict literal grounding gate."
)

preset = st.selectbox("Try a sample request", list(SAMPLE_QUERIES.keys()))
query_text = st.text_area("Natural-language request", value=SAMPLE_QUERIES[preset], height=85)

if st.button("Route & Extract", type="primary"):
    try:
        result = evaluate_query(query_text, mode_label)
        render_decision(result)
    except Exception as exc:
        st.error(f"Error: {exc}")
