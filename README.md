# On-Device GenAI Retail Analytics

**Ask a retail data warehouse questions in plain English, fully offline.** A hybrid OLTP → data-warehouse
platform with a local-LLM text-to-SQL layer. No data leaves the machine.

| Text-to-SQL execution accuracy (questions never used for tuning) | Original | Current |
|---|---|---|
| **Held-out test set, 63 questions** | 39.7% | **96.8%** |
| Sealed test set, 20 questions | - | 90.0% |
| **All unseen questions, 83** | - | **95.2%** |

Measured with the reproducible harness in [`eval/`](eval/README.md). The per-question SQL and results are committed.

---

## The problem

- **Analytics is locked behind SQL.** Store managers and executives need answers, but each question has to go through a data engineer.
- **Transactional and analytical data drift apart.** Sales land in PostgreSQL; reporting runs on MySQL.
- **Cloud LLMs are a data-leakage risk.** Retail data includes customer PII.

## The solution

1. **CDC-based ETL.** Change-data-capture triggers move only changed rows from the PostgreSQL OLTP into a MySQL star schema. Seven validation procedures run before each load.
2. **Local text-to-SQL.** A question first goes through exact keyword matching against 46 verified question → SQL pairs. If nothing matches, a local LLM (Ollama) writes the SQL. The query is checked to be read-only, executed, repaired automatically if MySQL rejects it, and then visualized.
3. **Privacy by design.** Everything runs on-device, with role-based access control and PII masking on query results.

## Architecture

```
PostgreSQL OLTP (8 normalized tables, monthly partitions, CDC triggers)
        │  CDC extract → transform to star schema → 7 validation checks → idempotent load
        ▼
MySQL data warehouse (star schema: fact_sales, fact_return + customer / product / date / return dims)
        ▲
        │  read-only SQL
AI query layer
  1. keyword match on 46 verified Q→SQL pairs          → stored SQL
  2. otherwise: retrieve 4 most similar verified pairs  → few-shot prompt (RAG)
  3. local LLM (Qwen2.5-Coder 7B via Ollama) writes SQL, deterministic decoding
  4. SELECT-only check → execute → on MySQL error, feed the error back and repair (≤ 2×)
  5. PII masking by role → LLM summary + Plotly chart
        ▼
Streamlit UI (role-based dashboards, chat analytics, data entry, ETL console)
```

## How the accuracy went from 40% to 97%

An execution-accuracy benchmark came first: 103 questions, each with a hand-checked answer query. The query the
model writes is executed and its results are compared with the reference, as in Spider/BIRD. The questions are
split into a dev set (40) used for tuning and a held-out test set (63). A separate sealed set (20) was run only
once.

| Step | What changed | Why it mattered |
|---|---|---|
| Baseline | Original prompt + Mistral 7B | 39.7% held-out |
| Ground the prompt in the real data | The prompt said "December 2025 only" and listed 4 US regions; the data covers 2012-2016 with 23 global regions | 38 of 59 baseline failures were invented date filters |
| Fix decoding | `temperature` was outside Ollama's `options`, so it was silently ignored | Gives deterministic, reproducible SQL |
| Retrieval-augmented few-shot | The 4 most similar verified Q→SQL pairs go into each prompt; two wrong day-of-week pairs were fixed | The model copies correct join and aggregation patterns |
| Self-repair loop | A MySQL error goes back to the model for a corrected query | Fixes made-up columns and syntax slips |
| Rules from dev error analysis | Single totals use no GROUP BY; thresholds go in HAVING; "list" uses DISTINCT; MySQL-8 syntax only | v3 + Mistral reaches 81.0% held-out |
| Model selection | Same pipeline with **Qwen2.5-Coder 7B**, chosen on dev results only | **96.8% held-out** |

All tuning was done on the dev set. The test and sealed sets were each run once per configuration, and nothing was
rescored after the results were seen. The details, the scoring rules and the remaining failure modes are in
[`eval/README.md`](eval/README.md).

## Project layout

| Path | Purpose |
|---|---|
| `src/main.py` | Streamlit app: role-based dashboards, chat analytics, data entry, ETL console |
| `src/function_tools.py` | Query pipeline: keyword matching, few-shot retrieval, LLM SQL generation, repair loop, charts |
| `src/system_prompt.py` | Data-grounded SQL generation prompt and analysis prompt |
| `src/vanna_training_data.py` | 46 verified question → SQL pairs |
| `src/etl_pipeline.py` | CDC extraction, OLTP → star-schema transform, validation, load |
| `src/auth.py`, `src/pii_masking.py` | Bcrypt auth, RBAC, security questions, role-based PII masking |
| `src/partition_manager.py` | Monthly partition lifecycle for the OLTP tables |
| `src/sql_loader.py` | CSV bulk ingestion with duplicate detection |
| `sql/postgresql/` | OLTP DDL, CDC triggers, indexes, 144 monthly partitions, 7 validation procedures |
| `sql/mysql/`, `sql/core/` | Data-warehouse star schema, user/auth tables, original DDL and dumps |
| `eval/` | Text-to-SQL benchmark: questions, answer key, scorer, warehouse loader, results |
| `datasets/` | Awesome Inc. Superstore data: 51,290 order lines, 1,079 returns |

## Tech stack and why

| Layer | Choice | Why this one |
|---|---|---|
| Transactional database (OLTP) | **PostgreSQL 16** | Normalized tables for day-to-day writes. Native range partitioning gives 144 monthly partitions, and triggers record every change for CDC. |
| Data warehouse | **MySQL 8 (star schema)** | Fact and dimension tables give the LLM simple joins and fast aggregates, isolated from the write workload. |
| ETL | **Python + Pandas (CDC)** | Moves only changed rows. Seven validation procedures run before each idempotent load, so a failed run can be repeated safely. |
| LLM runtime | **Ollama** | Runs models locally behind a simple API, so customer PII never leaves the machine. No API cost, works offline. |
| SQL model | **Qwen2.5-Coder 7B** | A code-specialised 7B model. Chosen over Mistral 7B on dev-set results only; it took held-out accuracy from 81.0% to 96.8%. |
| Retrieval (RAG) | **Word-overlap retrieval over 46 verified Q→SQL pairs** | With a small, curated example set, simple overlap finds the right patterns without the memory cost of an embedding model and vector DB on an 8 GB laptop. |
| Reliability | **Deterministic decoding + self-repair loop** | `temperature 0` gives reproducible SQL. MySQL errors are fed back to the model for up to 2 corrections. |
| Security | **bcrypt + RBAC + PII masking** | Salted password hashes, role-based access, and masking of customer fields in query results by role. |
| UI and charts | **Streamlit + Plotly** | Interactive dashboards and chat in pure Python, with charts generated from query results. |
| Config | **YAML** | One file for database credentials and model choice, kept out of git (`env.yaml.example` is the template). |
| Evaluation | **Execution-accuracy harness** (`eval/`) | Same approach as Spider/BIRD: run the generated SQL and compare results, with dev / test / sealed splits. |

`requirements.txt` also lists Vanna, ChromaDB and google-generativeai. Earlier versions imported them, but the
current query path does not use them.

## Setup

**Prerequisites:** Python 3.9+, PostgreSQL 16+, MySQL 8+, [Ollama](https://ollama.com) with `ollama pull qwen2.5-coder:7b`

```bash
git clone https://github.com/sajithamathi19/On-Device-GenAI-Retail-Analytics-Offline-RAG-Pipeline-over-Hybrid-OLTP-DW-Architecture
cd On-Device-GenAI-Retail-Analytics-Offline-RAG-Pipeline-over-Hybrid-OLTP-DW-Architecture
python -m venv venv && source venv/bin/activate
pip install -r requirements.txt

cp env.yaml.example env.yaml          # add your PostgreSQL / MySQL credentials

psql -U postgres -f sql/postgresql/create_user_tables_postgresql.sql
mysql -u root -p < sql/mysql/create_user_tables_mysql.sql

cd src && streamlit run main.py       # http://localhost:8501
```

On an 8 GB machine, keep one model loaded: use the same model for SQL and analysis (the default in
`env.yaml.example`).

**Reproduce the accuracy numbers:** see [`eval/README.md`](eval/README.md#reproduce).

## Try asking

```
Show me sales by product category
Which 5 countries have the highest sales?
What is the profit margin for each category?
How many returns are still pending?
Compare total sales for 2014 and 2015
```

## Screenshots

### AI-powered analytics chat
<div align="center"><img src="imgs/image%20(17).png" alt="AI analytics interface" width="800"></div>

### ETL and CDC synchronization
<div align="center"><img src="imgs/image%20(14).png" alt="ETL management" width="800"></div>

### Database partitioning
<div align="center"><img src="imgs/image%20(15).png" alt="Database partitioning" width="800"></div>

### Role-based access control
<div align="center"><img src="imgs/image%20(10).png" alt="RBAC security" width="800"></div>

### Bulk data ingestion
<div align="center"><img src="imgs/image%20(8).png" alt="Bulk data ingestion" width="800"></div>

## Contributors
- Sarang Kadakia
- Sajitha Mathi
