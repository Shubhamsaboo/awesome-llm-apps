# 📊 AI Data Analysis Agent

### 🎓 FREE Step-by-Step Tutorial 
**👉 [Click here to follow our complete step-by-step tutorial](https://www.theunwindai.com/p/build-an-ai-data-analysis-agent) and learn how to build this from scratch with detailed code walkthroughs, explanations, and best practices.**

An AI data analysis Agent built using the Agno Agent framework and OpenAI's GPT-6 Luna by default. This agent helps users analyze their data - csv, excel files through natural language queries, powered by OpenAI's language models and DuckDB for efficient data processing - making data analysis accessible to users regardless of their SQL expertise.

## Features

- 📤 **File Upload Support**: 
  - Upload CSV and Excel files with column names in the first row. Year labels such as `2024` and `2025` stay column names in previews, charts and queries.
  - For compact dates, use eight-digit numbers throughout a date column such as `visit_date`. For example, `20241231` means December 31, 2024. If at least one date is valid, blank cells and invalid dates stay empty. If none are valid, the numbers are kept.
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

## Identifier Preservation

The preview and DuckDB keep an identifier column as text if it contains nonnumeric IDs or a value with a leading zero, such as `00123` or `-007`. Plain numeric IDs stay numeric so you can sort and compare them by value.

The agent recognizes identifier words at the end of a column name, including `id`, `identifier`, `uuid`, `guid`, `zip`, `zipcode`, `postcode`, `sku` and `ssn`. It also recognizes phrases such as `zip code`, `postal code`, `post code`, `id number` and `account number`. Spaces, underscores, hyphens and capitalization can separate words, as in `student_id`, `customerID` and `Postal Code`.

Columns that only start with one of these words, such as `id_count`, `zip_distance` and `id_issue_date`, are not identifiers.

For Excel files, identifiers must be stored as text. Leading zeros applied only through Excel cell formatting are not recovered.
