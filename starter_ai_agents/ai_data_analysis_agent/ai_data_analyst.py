
from code_blocks import match_code_blocks
import os
import re
import hashlib
import tempfile
import csv
import streamlit as st
import pandas as pd
from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.duckdb import DuckDbTools
from agno.tools.pandas import PandasTools


def is_identifier_column(column):
    name = str(column).strip().lower()
    tokens = re.split(r"[\s_-]+", name)

    return any(
        token in {"id", "identifier", "zip", "postcode"}
        for token in tokens
    )


# Function to preprocess and save the uploaded file
def preprocess_and_save(file):
    try:
        # Read the uploaded file into a DataFrame
        if file.name.endswith('.csv'):
            headers = pd.read_csv(file, encoding='utf-8', nrows=0)
            file.seek(0)

            identifier_types = {
                col: "string"
                for col in headers.columns
                if is_identifier_column(col)
            }

            df = pd.read_csv(
                file,
                encoding='utf-8',
                na_values=['NA', 'N/A', 'missing'],
                dtype=identifier_types
            )

        elif file.name.endswith('.xlsx'):
            headers = pd.read_excel(file, nrows=0)
            file.seek(0)

            identifier_types = {
                col: "string"
                for col in headers.columns
                if is_identifier_column(col)
            }

            df = pd.read_excel(
                file,
                na_values=['NA', 'N/A', 'missing'],
                dtype=identifier_types
            )

            # Excel can store year headers as numbers.
            # Streamlit charts need column names as text.
            df.columns = df.columns.map(str)
        else:
            st.error("Unsupported file format. Please upload a CSV or Excel file.")
            return None, None, None

        # Parse dates and numeric columns
        for col in df.columns:
            if is_identifier_column(col):
                continue

            if 'date' in col.lower():
                df[col] = pd.to_datetime(df[col], errors='coerce')
            elif df[col].dtype == 'object':
                try:
                    df[col] = pd.to_numeric(df[col])
                except (ValueError, TypeError):
                    # Keep as is if conversion fails
                    pass

        # Create a temporary file to save the preprocessed data
        with tempfile.NamedTemporaryFile(delete=False, suffix=".csv") as temp_file:
            temp_path = temp_file.name
            # Save the DataFrame with quotes around string fields
            df.to_csv(temp_path, index=False, quoting=csv.QUOTE_ALL)

        return temp_path, df.columns.tolist(), df

    except Exception as e:
        st.error(f"Error processing file: {e}")
        return None, None, None


# Streamlit app
st.title("📊 Data Analyst Agent")

# Sidebar for API keys
with st.sidebar:
    st.header("API Keys")
    openai_key = st.text_input("Enter your OpenAI API key:", type="password")
    if openai_key:
        st.session_state.openai_key = openai_key
        st.success("API key saved!")
    else:
        st.warning("Please enter your OpenAI API key to proceed.")

# File upload widget
uploaded_file = st.file_uploader("Upload a CSV or Excel file", type=["csv", "xlsx"])

if uploaded_file is None:
    previous = st.session_state.pop("prepared_upload", None)
    if previous and os.path.isfile(previous[1][0]):
        os.unlink(previous[1][0])

if uploaded_file is not None and "openai_key" in st.session_state:
    # Preprocess and save the uploaded file
    digest = (os.path.splitext(uploaded_file.name)[1].lower(), hashlib.sha256(uploaded_file.getvalue()).digest())
    previous = st.session_state.get("prepared_upload")

    if previous and previous[0] == digest and os.path.isfile(previous[1][0]):
        temp_path, columns, df = previous[1]
        # Reset the working copy before loading a new in-memory database.
        df.to_csv(temp_path, index=False, quoting=csv.QUOTE_ALL)
    else:
        if previous:
            st.session_state.pop("prepared_upload")
            if os.path.isfile(previous[1][0]):
                os.unlink(previous[1][0])

        uploaded_file.seek(0)
        temp_path, columns, df = preprocess_and_save(uploaded_file)

        if temp_path:
            st.session_state["prepared_upload"] = (digest, (temp_path, columns, df))

    if temp_path and columns and df is not None:
        # Display the uploaded data as a table
        st.write("Uploaded Data:")
        st.dataframe(df)

        # Display the columns of the uploaded data
        st.write("Uploaded columns:", columns)

        with st.expander("Plot the uploaded data"):
            numeric = df.select_dtypes(include="number").columns.tolist()

            if numeric and not df.empty:
                y = st.selectbox("Value", numeric)

                x = st.selectbox(
                    "Group or date",
                    [None] + [c for c in columns if c != y],
                    format_func=lambda c: "Row number" if c is None else str(c)
                )

                chart = st.radio("Chart", ["Line", "Bar"], horizontal=True)
                draw = st.line_chart if chart == "Line" else st.bar_chart
                draw(df, x=x, y=y)

            else:
                st.info("Choose a file with at least one numeric column to plot.")

        # Initialize DuckDbTools
        duckdb_tools = DuckDbTools()

        # Preserve identifier columns as text in DuckDB
        identifier_types = {
            col: "VARCHAR"
            for col in columns
            if is_identifier_column(col)
        }

        # Load the CSV while preserving identifier types
        duckdb_tools.connection.read_csv(
            temp_path,
            header=True,
            dtype=identifier_types or None
        ).create("uploaded_data")

        # Initialize the Agent with DuckDB and Pandas tools
        openai_model = (os.getenv("OPENAI_MODEL") or "").strip() or "gpt-6-luna"

        data_analyst_agent = Agent(
            model=OpenAIResponses(
                id=openai_model,
                api_key=st.session_state.openai_key
            ),
            tools=[duckdb_tools, PandasTools()],
            system_message="You are an expert data analyst. Use the 'uploaded_data' table to answer user queries. Generate SQL queries using DuckDB tools to solve the user's query. Provide clear and concise answers with the results.",
            markdown=True,
        )

        # Main query input widget
        user_query = st.text_area("Ask a query about the data:")

        # Add info message about terminal output
        st.info("💡 Check your terminal for a clearer output of the agent's response")

        if st.button("Submit Query"):
            if user_query.strip() == "":
                st.warning("Please enter a query.")
            else:
                try:
                    # Show loading spinner while processing
                    with st.spinner('Processing your query...'):
                        # Get the response from the agent
                        response = data_analyst_agent.run(user_query)

                        # Extract the content from the response object
                        if hasattr(response, 'content'):
                            response_content = response.content
                        else:
                            response_content = str(response)

                    # Display the response in Streamlit
                    st.markdown(response_content)

                    snippets = match_code_blocks(response_content)

                    if snippets:
                        st.download_button(
                            "Download Python for review",
                            snippets,
                            "analysis.py"
                        )

                except Exception as e:
                    st.error(f"Error generating response from the agent: {e}")
                    st.error("Please try rephrasing your query or check if the data format is correct.")
