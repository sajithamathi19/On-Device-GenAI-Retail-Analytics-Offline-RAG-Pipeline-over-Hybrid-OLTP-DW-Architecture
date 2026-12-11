"""SQL generators under test. Each takes (question, run_sql) and returns (sql, attempts).

baseline : the original app code path (pre-v3), reproduced verbatim -- uses the ORIGINAL prompt, kept in
           original_prompt.py since src/system_prompt.py now holds the v3 prompt
v1..v3   : the improvement iterations with mistral, tuned on the dev split only
v3_qwen  : the v3 pipeline unchanged, with qwen2.5-coder:7b (selected on dev, then run once on test + sealed)
app      : calls the shipped src/function_tools.py helpers directly (equals v3_qwen)
"""
import importlib.util, os, re
import requests

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))  # repo root
_spec = importlib.util.spec_from_file_location("system_prompt", os.path.join(os.path.dirname(os.path.abspath(__file__)), "original_prompt.py"))
system_prompt = importlib.util.module_from_spec(_spec); _spec.loader.exec_module(system_prompt)

OLLAMA = os.environ.get("OLLAMA_URL", "http://localhost:11434")
MODEL = "mistral"


def extract_sql(raw):
    """Same extraction order as src/function_tools.py generate_sql_with_vanna."""
    raw = raw.strip()
    blocks = re.findall(r'```(?:sql)?\n(.*?)\n```', raw, re.DOTALL)
    if blocks: return blocks[0].strip()
    if raw.startswith("```"):
        parts = raw.split("```")
        if len(parts) >= 2:
            s = parts[1].strip()
            return s[4:].strip() if s.startswith("sql\n") else s
    m = re.search(r'(SELECT\s+.*?;)', raw, re.DOTALL | re.IGNORECASE)
    if m: return m.group(1).strip()
    raise ValueError("Could not extract SQL from LLM response")


def baseline(question, run_sql):
    """Faithful copy of the app's Mistral fallback (no conversation history).
    Note: the app passes temperature at the top level, which Ollama ignores; kept as-is here."""
    prompt = f"""{system_prompt.get_sql_generation_prompt()}

QUESTION TO ANSWER: {question}"""
    prompt += "\nRemember: Generate ONLY ONE valid SELECT query. No explanations, no markdown, no multiple queries."
    r = requests.post(f"{OLLAMA}/api/generate",
                      json={"model": MODEL, "prompt": prompt, "stream": False, "temperature": 0.3}, timeout=180)
    r.raise_for_status()
    return extract_sql(r.json().get("response", "")), 1


VARIANTS = {"baseline": baseline}


# ============================================================================
# v1: corrected prompt facts + deterministic decoding + retrieved few-shot examples + error-feedback retry
# ============================================================================
_spec2 = importlib.util.spec_from_file_location("td", os.path.join(PROJECT, "src", "vanna_training_data.py"))
_td = importlib.util.module_from_spec(_spec2); _spec2.loader.exec_module(_td)
TRAINING = [dict(d) for d in next(v for v in vars(_td).values() if isinstance(v, list) and v and isinstance(v[0], dict))]
# Fix the two training pairs that grouped by day-of-month when asked for day-of-week.
for d in TRAINING:
    if d["question"] == "Which day of the week has the most sales?":
        d["sql"] = ("SELECT DAYNAME(dd.full_date) AS day_of_week, SUM(fs.sales) AS total_sales FROM fa25_ssc_fact_sales fs "
                    "JOIN fa25_ssc_dim_date dd ON fs.date_key = dd.date_key GROUP BY day_of_week ORDER BY total_sales DESC")
    if d["question"] == "Sales performance by day of week across regions":
        d["sql"] = ("SELECT DAYNAME(dd.full_date) AS day_of_week, dc.region, SUM(fs.sales) AS total_sales FROM fa25_ssc_fact_sales fs "
                    "JOIN fa25_ssc_dim_customer dc ON fs.customer_key = dc.customer_key JOIN fa25_ssc_dim_date dd ON fs.date_key = dd.date_key "
                    "GROUP BY day_of_week, dc.region")

V1_PROMPT = """You are an expert MySQL analyst. Write ONE MySQL SELECT query that answers the question. Output only the SQL, ending with a semicolon.

=== SCHEMA (star schema, database awesome_inc_dw) ===
fa25_ssc_fact_sales fs   -- one row per sale line item
  sales_key PK, customer_key, product_key, date_key, return_key (nullable),
  sales DECIMAL (revenue), quantity INT (units), discount DECIMAL (fraction, e.g. 0.2), profit DECIMAL (can be negative), shipping_cost DECIMAL
fa25_ssc_dim_customer dc
  customer_key PK, customer_id, customer_name, country, state, city, postal_code, region
fa25_ssc_dim_product dp
  product_key PK, product_id, product_name, category_name, subcategory_name
fa25_ssc_dim_date dd
  date_key PK, full_date DATE, year, month (1-12), day (day of MONTH 1-31)
fa25_ssc_fact_return fr  -- one row per return
  return_fact_key PK, return_key, order_key (-> fs.sales_key), customer_key, date_key, return_status, return_region
fa25_ssc_dim_return dr
  return_key PK, return_id, return_status, return_region

Joins:
  fs.customer_key = dc.customer_key | fs.product_key = dp.product_key | fs.date_key = dd.date_key
  fr.date_key = dd.date_key | fr.customer_key = dc.customer_key | fr.order_key = fs.sales_key

=== FACTS ABOUT THE DATA ===
- Sales cover 2012-2016 (mostly 2012-2015) plus a few 2025 rows. Do NOT filter by date unless the question asks.
- categories: Technology, Furniture, Office Supplies.
- dc.region values: {regions}
- dc.country holds full names such as 'United States', 'France', 'Australia'.
- return_status values: 'Yes', 'Pending'. Return counts come from fa25_ssc_fact_return (one row = one return).
- customer_key is per order line, NOT per person: identify a customer by dc.customer_name.

=== RULES ===
1. Use only the tables the question needs. Lists of categories/regions/subcategories can query the dimension table directly. Return questions query fa25_ssc_fact_return.
2. Select the grouping column(s) and the requested measure. Use clear aliases.
3. "top N"/"bottom N" -> ORDER BY ... LIMIT N. "which X has the highest/lowest ..." -> ORDER BY ... LIMIT 1. Otherwise no LIMIT.
4. Filter on aggregates with HAVING. Filters on regions/categories/countries use the exact values listed above.
5. Profit margin = SUM(profit) / SUM(sales). Day of week = DAYNAME(dd.full_date) (never dd.day).
6. Group by the exact dimension the question names (e.g. "per year" -> dd.year; "year and month" -> dd.year, dd.month).

=== SIMILAR VERIFIED EXAMPLES ===
{examples}
QUESTION: {question}
SQL:"""

_REGIONS = ("Canada, Caribbean, Central Africa, Central America, Central Asia, Central US, Eastern Africa, Eastern Asia, "
            "Eastern Europe, Eastern US, North Africa, Northern Europe, Oceania, South America, Southeastern Asia, Southern Africa, "
            "Southern Asia, Southern Europe, Southern US, Western Africa, Western Asia, Western Europe, Western US")
_STOP = set("the a an of in for by to and is are what what's whats show me give our we have has how many much which per each all "
            "with from on do does did was were please i it this that be".split())


def _toks(s):
    return {w for w in re.findall(r"[a-z]+", s.lower()) if w not in _STOP}


def retrieve(question, k=4):
    qt = _toks(question)
    scored = sorted(TRAINING, key=lambda d: -len(qt & _toks(d["question"])) / (len(qt | _toks(d["question"])) or 1))
    return scored[:k]


def _ollama(prompt, model=None):
    r = requests.post(f"{OLLAMA}/api/generate", json={
        "model": model or MODEL, "prompt": prompt, "stream": False,
        "options": {"temperature": 0, "num_ctx": 4096, "num_predict": 400, "seed": 7}}, timeout=180)
    r.raise_for_status()
    return r.json().get("response", "")


def _extract_v1(raw):
    try:
        return extract_sql(raw)
    except ValueError:
        m = re.search(r"(?is)\b(select|with)\b.*", raw)
        if m: return m.group(0).strip()
        raise


def v1(question, run_sql, retries=2):
    ex = "\n".join(f"Q: {d['question']}\nSQL: {d['sql'].strip().rstrip(';')};\n" for d in retrieve(question))
    prompt = V1_PROMPT.format(regions=_REGIONS, examples=ex, question=question)
    sql = _extract_v1(_ollama(prompt))
    for attempt in range(1, retries + 1):
        try:
            run_sql(sql)
            return sql, attempt
        except Exception as e:
            err = str(e).splitlines()[0][:300]
            fix = (prompt + f" {sql}\n\nThat query failed with this MySQL error:\n{err}\n"
                   "Write a corrected query. Output only the SQL.\nSQL:")
            sql = _extract_v1(_ollama(fix))
    return sql, retries + 1


VARIANTS["v1"] = v1


# ============================================================================
# v2: v1 + rules from dev-set error analysis + schema-aware retry message
# ============================================================================
_SUBCATS = ("Technology: Accessories, Copiers, Machines, Phones | Furniture: Bookcases, Chairs, Furnishings, Tables | "
            "Office Supplies: Appliances, Art, Binders, Envelopes, Fasteners, Labels, Paper, Storage, Supplies")
_TABLES = "fa25_ssc_fact_sales, fa25_ssc_fact_return, fa25_ssc_dim_customer, fa25_ssc_dim_product, fa25_ssc_dim_date, fa25_ssc_dim_return"

V2_PROMPT = V1_PROMPT.replace(
    "- customer_key is per order line",
    "- dp.subcategory_name values by category: " + _SUBCATS + "\n"
    "  A word like 'Phones' or 'Chairs' is a subcategory: filter dp.subcategory_name, not product_name.\n"
    "- A sale is discounted when fs.discount > 0; unprofitable / lost money means fs.profit < 0.\n"
    "- customer_key is per order line"
).replace(
    "6. Group by the exact dimension",
    "6. A question asking for ONE total (\"how many ...\", \"how much ...\", \"total ... in X\") returns one row: NO GROUP BY.\n"
    "   \"How many <groups> have/with <condition>\" counts groups: SELECT COUNT(*) FROM (SELECT ... GROUP BY ... HAVING ...) t;\n"
    "7. Thresholds on totals (e.g. total sales above N) go ONLY in HAVING, never also in WHERE.\n"
    "8. When the question names specific values (years, categories, regions), filter WHERE to exactly those values.\n"
    "9. Every query needs a FROM clause; use only these tables: " + _TABLES + ". There is no category table.\n"
    "10. Group by the exact dimension"
)


def v2(question, run_sql, retries=2):
    ex = "\n".join(f"Q: {d['question']}\nSQL: {d['sql'].strip().rstrip(';')};\n" for d in retrieve(question))
    prompt = V2_PROMPT.format(regions=_REGIONS, examples=ex, question=question)
    sql = _extract_v1(_ollama(prompt))
    for attempt in range(1, retries + 1):
        try:
            run_sql(sql)
            return sql, attempt
        except Exception as e:
            err = str(e).splitlines()[0][:300]
            fix = (prompt + f" {sql}\n\nThat query failed with this MySQL error:\n{err}\n"
                   f"Only these tables exist: {_TABLES}. Use only the columns listed in the schema above, "
                   "and include a FROM clause. Write a corrected query for the same question. Output only the SQL.\nSQL:")
            sql = _extract_v1(_ollama(fix))
    return sql, retries + 1


VARIANTS["v2"] = v2


# ============================================================================
# v3: v2 + three general SQL rules from the second dev error analysis
# ============================================================================
V3_PROMPT = V2_PROMPT.replace(
    "10. Group by the exact dimension",
    "10. \"List the X\" / \"what are the X\" -> SELECT DISTINCT so each value appears once.\n"
    "11. Write MySQL 8 only: no FILTER (WHERE ...), no ILIKE, no :: casts, no FULL OUTER JOIN. "
    "To show values per year/category, GROUP BY that column.\n"
    "12. Conditions on a group's average/count/sum (\"average discount greater than\", \"more than N sales\") use "
    "HAVING AVG(...)/COUNT(*)/SUM(...) > N; never filter the raw column in WHERE for them.\n"
    "13. Group by the exact dimension"
)


def v3(question, run_sql, retries=2):
    ex = "\n".join(f"Q: {d['question']}\nSQL: {d['sql'].strip().rstrip(';')};\n" for d in retrieve(question))
    prompt = V3_PROMPT.format(regions=_REGIONS, examples=ex, question=question)
    sql = _extract_v1(_ollama(prompt))
    for attempt in range(1, retries + 1):
        try:
            run_sql(sql)
            return sql, attempt
        except Exception as e:
            err = str(e).splitlines()[0][:300]
            fix = (prompt + f" {sql}\n\nThat query failed with this MySQL error:\n{err}\n"
                   f"Only these tables exist: {_TABLES}. Use only the columns listed in the schema above, MySQL 8 syntax only, "
                   "and include a FROM clause. Write a corrected query for the same question. Output only the SQL.\nSQL:")
            sql = _extract_v1(_ollama(fix))
    return sql, retries + 1


VARIANTS["v3"] = v3


# ============================================================================
# v3 pipeline with a different local model (prompt/retrieval/repair unchanged)
# ============================================================================
def make_model_variant(prompt_tmpl, model):
    def gen(question, run_sql, retries=2):
        ex = "\n".join(f"Q: {d['question']}\nSQL: {d['sql'].strip().rstrip(';')};\n" for d in retrieve(question))
        prompt = prompt_tmpl.format(regions=_REGIONS, examples=ex, question=question)
        sql = _extract_v1(_ollama(prompt, model))
        for attempt in range(1, retries + 1):
            try:
                run_sql(sql)
                return sql, attempt
            except Exception as e:
                err = str(e).splitlines()[0][:300]
                fix = (prompt + f" {sql}\n\nThat query failed with this MySQL error:\n{err}\n"
                       f"Only these tables exist: {_TABLES}. Use only the columns listed in the schema above, MySQL 8 syntax only, "
                       "and include a FROM clause. Write a corrected query for the same question. Output only the SQL.\nSQL:")
                sql = _extract_v1(_ollama(fix, model))
        return sql, retries + 1
    return gen


VARIANTS["v3_qwen"] = make_model_variant(V3_PROMPT, "qwen2.5-coder:7b")


def app(question, run_sql):
    """The shipped code: src/function_tools.py generation + repair loop."""
    import sys
    sys.path.insert(0, os.path.join(PROJECT, "src"))
    import function_tools as ft
    cfg = {"LLM": {"OLLAMA_URL": OLLAMA, "SQL_MODEL": os.environ.get("SQL_MODEL", "qwen2.5-coder:7b")}}
    sql = ft.extract_sql_from_response(ft.call_ollama(ft.build_sql_prompt(question), cfg))
    for attempt in range(1, ft.SQL_REPAIR_RETRIES + 1):
        try:
            run_sql(sql)
            return sql, attempt
        except Exception as e:
            sql = ft.repair_sql(question, sql, str(e), cfg)
    return sql, ft.SQL_REPAIR_RETRIES + 1


VARIANTS["app"] = app
