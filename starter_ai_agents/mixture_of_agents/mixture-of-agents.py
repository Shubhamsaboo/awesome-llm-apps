import streamlit as st
import asyncio
import os
from together import AsyncTogether, Together

DEFAULT_REFERENCES = (
    "Qwen/Qwen3.5-9B",
    "deepseek-ai/DeepSeek-V4.1-Flash",
    "MiniMaxAI/MiniMax-M3.1-Flash",
    "zai-org/GLM-5.3-Flash",
)
configured_models = os.getenv("TOGETHER_REFERENCE_MODELS", "").split(",")
reference_models = list(dict.fromkeys(
    model.strip() for model in configured_models if model.strip()
)) or DEFAULT_REFERENCES
aggregator_model = os.getenv("TOGETHER_AGGREGATOR_MODEL", "").strip() or "deepseek-ai/DeepSeek-V4.1-Flash"

# Set up the Streamlit app
st.title("Mixture-of-Agents LLM App")

mode = st.sidebar.radio("Answer mode", ["Panel", "Route one model", "Critique and revise"])
if mode == "Critique and revise":
    from critique import render_critique

    render_critique()
    st.stop()

if mode == "Route one model":
    from routing import render_chat

    render_chat(reference_models[0])
    st.stop()

# Get API key from the user
together_api_key = st.text_input("Enter your Together API Key:", type="password")

if together_api_key:
    client = Together(api_key=together_api_key)
    async_client = AsyncTogether(api_key=together_api_key)

    # Define the aggregator system prompt
    aggregator_system_prompt = """You have been provided with a set of responses from various open-source models to the latest user query. Your task is to synthesize these responses into a single, high-quality response. It is crucial to critically evaluate the information provided in these responses, recognizing that some of it may be biased or incorrect. Your response should not simply replicate the given answers but should offer a refined, accurate, and comprehensive reply to the instruction. Ensure your response is well-structured, coherent, and adheres to the highest standards of accuracy and reliability. Responses from models:"""

    # Get user input
    user_prompt = st.text_input("Enter your question:")

    async def run_llm(model):
        """Run a single LLM call with a reference model."""
        response = await async_client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": user_prompt}],
            temperature=0.7,
            max_tokens=2048,
        )
        if not response.choices or not response.choices[0].message.content:
            raise ValueError("The model returned no answer.")
        return model, response.choices[0].message.content

    async def main():
        outcomes = await asyncio.gather(
            *[run_llm(model) for model in reference_models], return_exceptions=True
        )
        results = []
        for model, outcome in zip(reference_models, outcomes):
            if isinstance(outcome, asyncio.CancelledError):
                raise outcome
            elif isinstance(outcome, Exception):
                st.warning(f"Could not get a response from {model}: {outcome}")
            else:
                results.append(outcome)

        if not results:
            st.error("No reference model returned an answer. Please try again.")
            return

        # Display individual model responses
        st.subheader("Individual Model Responses:")
        for model, response in results:
            with st.expander(f"Response from {model}"):
                st.write(response)

        # Aggregate responses
        st.subheader("Aggregated Response:")
        reference_answers = "\n\n".join(
            f"{model}:\n{answer}" for model, answer in results
        )
        finalStream = client.chat.completions.create(
            model=aggregator_model,
            messages=[
                {"role": "system", "content": aggregator_system_prompt},
                {
                    "role": "user",
                    "content": f"Original question:\n{user_prompt}\n\nReference answers:\n{reference_answers}",
                },
            ],
            stream=True,
        )

        # Display aggregated response
        response_container = st.empty()
        full_response = ""
        for chunk in finalStream:
            if not chunk.choices:
                continue
            content = chunk.choices[0].delta.content or ""
            full_response += content
            response_container.markdown(full_response + "▌")
        response_container.markdown(full_response)

    if st.button("Get Answer"):
        if user_prompt:
            asyncio.run(main())
        else:
            st.warning("Please enter a question.")

else:
    st.warning("Please enter your Together API key to use the app.")

# Add some information about the app
st.sidebar.title("About this app")
st.sidebar.write(
    "This app demonstrates a Mixture-of-Agents approach using multiple Language Models (LLMs) "
    "to answer a single question."
)

st.sidebar.subheader("Reference models")
for model in reference_models:
    st.sidebar.write(model)
st.sidebar.subheader("Aggregator")
st.sidebar.write(aggregator_model)
st.sidebar.caption("Together charges for each model request.")
