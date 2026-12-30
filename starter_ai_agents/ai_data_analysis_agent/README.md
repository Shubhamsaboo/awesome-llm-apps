# 📊 AI Data Analysis Agent

### 🎓 FREE Step-by-Step Tutorial 
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-an-ai-data-analysis-agent) and learn how to build this from scratch with detailed code walkthroughs, explanations, and best practices.**

An AI data analysis Agent built using the Agno Agent framework and OpenAI's GPT-6 Luna by default. This agent helps users analyze their data - csv, excel files through natural language queries, powered by OpenAI's language models and DuckDB for efficient data processing - making data analysis accessible to users regardless of their SQL expertise.

## Features

- 📤 **File Upload Support**: 
  - Upload CSV and Excel files with column names in the first row. Year labels such as `2024` and `2025` stay column names in previews, charts and queries.
  - Automatic data type detection and schema inference
  - Support for multiple file formats

- 💬 **Natural Language Queries**: 
  - Convert natural language questions into SQL queries
  - Get instant answers about your data
  - No SQL knowledge required

- 🔍 **Advanced Analysis**:
  - Perform complex data aggregations
  - Filter and sort data
  - Generate statistical summaries
  - Create data visualizations

- 🎯 **Interactive UI**:
  - User-friendly Streamlit interface
  - Real-time query processing
  - Clear result presentation

## How to Run

1. **Setup Environment**
   ```bash
   # Clone the repository
   git clone https://github.com/Shubhamsaboo/awesome-llm-apps.git
   cd awesome-llm-apps/starter_ai_agents/ai_data_analysis_agent

   # Install dependencies
   pip install -r requirements.txt
   ```

2. **Configure API Keys**
   - Get OpenAI API key from [OpenAI Platform](https://platform.openai.com)
   - Optionally set `OPENAI_MODEL` to override the default `gpt-6-luna` model

3. **Run the Application**
   ```bash
   streamlit run ai_data_analyst.py
   ```

## Usage

1. Launch the application using the command above
2. Provide your OpenAI API key in the sidebar of Streamlit
3. Upload your CSV or Excel file through the Streamlit interface
4. Ask questions about your data in natural language
5. View the results and generated visualizations

## Dates in your data

The agent looks for date columns by name. It recognizes names such as `order_date`, `OrderDate`, `Order Date`, `orderdate`, `created_at`, `UpdatedOn`, `last_update` and `timestamp`. If any text values parse as dates, cells with placeholders such as `Pending` are left empty. If none parse, the original values are kept.

Columns such as `candidate`, `candidate_name`, `date_count`, `update_id`, `updated_by` and `is_updated` keep their values even though their names contain the letters “date”.

## Plot your data

Open **Plot the uploaded data** after uploading a CSV or XLSX file. Choose a numeric column and plot it by row, date or group. Ask for Python in the answer to download the snippets in order for review. The download never runs generated code.
