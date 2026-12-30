from code_blocks import match_code_blocks
from column_kinds import column_kind, read_dates
import os
import hashlib
import tempfile
import csv
import streamlit as st
import pandas as pd
from agno.agent import Agent
from agno.models.openai import OpenAIResponses
from agno.tools.duckdb import DuckDbTools
from agno.tools.pandas import PandasTools

def compact_dates(values):
    """Read whole numbers such as 20241231 as dates. Any other column is returned as it is."""
    present = values.dropna()
    if present.empty or not pd.api.types.is_numeric_dtype(present):
        return values
    if not (present.between(10_000_000, 99_999_999).all() and (present % 1 == 0).all()):
        return values
    dates = pd.to_datetime(values, format='%Y%m%d', errors='coerce')
    return dates if dates.notna().any() else values


# Function to preprocess and save the uploaded file
def preprocess_and_save(file):
    try:
        # Read the uploaded file into a DataFrame
        if file.name.endswith('.csv'):
            df = pd.read_csv(file, encoding='utf-8', na_values=['NA', 'N/A', 'missing'])
        elif file.name.endswith('.xlsx'):
            df = pd.read_excel(file, na_values=['NA', 'N/A', 'missing'])
            # Excel can store year headers as numbers. Streamlit charts need column names as text.
            df.columns = df.columns.map(str)
        else:
            st.error("Unsupported file format. Please upload a CSV or Excel file.")
            return None, None, None
        
        # Numeric YYYYMMDD values in a date column are dates, not nanoseconds since 1970.
        for col in df.columns:
            if column_kind(col) == 'date':
                df[col] = compact_dates(df[col])

        # Parse dates and numeric columns
        for col in df.columns:
            if column_kind(col) == 'date':
                df[col] = read_dates(df[col])
            elif df[col].dtype == 'object':
                try:
                    df[col] = pd.to_numeric(df[col])
                except (ValueError, TypeError):
                    # Keep as is if conversion fails
                    pass

        # Recover leading zeros and keep text IDs from being inferred as dates or booleans in DuckDB.
        identifiers = [position for position, col in enumerate(df.columns) if column_kind(col) == 'identifier']
        if identifiers:
            file.seek(0)
            read = pd.read_csv if file.name.endswith('.csv') else pd.read_excel
            text = read(file, usecols=identifiers, dtype='string', na_values=['NA', 'N/A', 'missing'])
            for position, name in zip(identifiers, text.columns):
                col = df.columns[position]
                if df[col].dtype.kind not in 'iuf' or text[name].str.match(r'[+-]?0\d').any():
                    df[col] = text[name]
        
        # Create a temporary file to save the preprocessed data
        with tempfile.NamedTemporaryFile(delete=False, suffix=".csv") as temp_file:
            temp_path = temp_file.name
            # Save the DataFrame to the temporary CSV file with quotes around string fields
            df.to_csv(temp_path, index=False, quoting=csv.QUOTE_ALL)
        
        return temp_path, df.columns.tolist(), df  # Return the DataFrame as well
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
        st.dataframe(df)  # Use st.dataframe for an interactive table
        
        # Display the columns of the uploaded data
        st.write("Uploaded columns:", columns)
        
        with st.expander("Plot the uploaded data"):
            numeric = df.select_dtypes(include="number").columns.tolist()
            if numeric and not df.empty:
                y = st.selectbox("Value", numeric)
                x = st.selectbox("Group or date", [None] + [c for c in columns if c != y],
                                 format_func=lambda c: "Row number" if c is None else str(c))
                chart = st.radio("Chart", ["Line", "Bar"], horizontal=True)
                draw = st.line_chart if chart == "Line" else st.bar_chart
                draw(df, x=x, y=y)
            else:
                st.info("Choose a file with at least one numeric column to plot.")

        # Initialize DuckDbTools
        duckdb_tools = DuckDbTools()
        
        # The exported CSV always has a header, even when its labels look like data.
        table = duckdb_tools.connection.read_csv(temp_path, header=True)
        # DuckDB may read "00123" as the number 123. It trims and renames some headers, so the types
        # go by its own names.
        text = {name: 'VARCHAR' for name, col in zip(table.columns, columns) if df[col].dtype == 'string'}
        if text:
            table = duckdb_tools.connection.read_csv(temp_path, header=True, dtype=text)
        table.create("uploaded_data")
        
        # Initialize the Agent with DuckDB and Pandas tools
        openai_model = (os.getenv("OPENAI_MODEL") or "").strip() or "gpt-6-luna"
        data_analyst_agent = Agent(
            model=OpenAIResponses(id=openai_model, api_key=st.session_state.openai_key),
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
                        st.download_button("Download Python for review", snippets, "analysis.py")
                
                    
                except Exception as e:
                    st.error(f"Error generating response from the agent: {e}")
                    st.error("Please try rephrasing your query or check if the data format is correct.")
