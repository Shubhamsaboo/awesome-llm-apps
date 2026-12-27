"""Optional RouteLLM chat next to the Together panel."""

import os

import streamlit as st


def render_chat(reference_model):
    if not (os.getenv("OPENAI_API_KEY") and os.getenv("TOGETHERAI_API_KEY")):
        st.info("Set OPENAI_API_KEY and TOGETHERAI_API_KEY in your environment to use RouteLLM.")
        return
    try:
        from routellm.controller import Controller
    except ImportError:
        st.info("Install requirements-router.txt to use RouteLLM.")
        return

    messages = st.session_state.setdefault("messages", [])
    for message in messages:
        with st.chat_message(message["role"]):
            st.markdown(message["content"])
            if "model" in message:
                st.caption(f"Model used: {message['model']}")

    prompt = st.chat_input("What is your message?")
    if not prompt:
        return
    user = {"role": "user", "content": prompt}
    with st.chat_message("user"):
        st.markdown(prompt)
    with st.chat_message("assistant"):
        try:
            controller = Controller(
                routers=["mf"],
                strong_model=os.getenv("ROUTER_STRONG_MODEL", "").strip() or "gpt-6-luna",
                weak_model=f"together_ai/{reference_model}",
            )
            response = controller.chat.completions.create(
                model="router-mf-0.11593",
                messages=[{"role": m["role"], "content": m["content"]} for m in [*messages, user]],
            )
            text = response.choices[0].message.content
            if not text:
                raise ValueError("Empty answer")
        except Exception:
            st.error("Routing failed. Check your model access and credentials and try again.")
            return
        messages.extend([user, {"role": "assistant", "content": text, "model": response.model}])
        st.markdown(text)
        st.caption(f"Model used: {response.model}")
