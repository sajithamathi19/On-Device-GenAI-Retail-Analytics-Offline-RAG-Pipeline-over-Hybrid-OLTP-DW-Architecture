# Text-to-SQL evaluation

Execution-accuracy evaluation of the local LLM (Ollama) SQL generation path in
`src/function_tools.py`, against the `awesome_inc_dw` star schema.

## Results

| Questions (none used for tuning) | Original code (Mistral 7B) | v3 + Mistral 7B | **v3 + Qwen2.5-Coder 7B (shipped)** |
|---|---|---|---|
| Held-out test, 63 | 39.7% (25/63) | 81.0% (51/63) | **96.8% (61/63)** |
| Sealed set, 20 (`sealed/`, sha256-locked) | - | - | **90.0% (18/20)** |
| **All unseen, 83** | - | - | **95.2% (79/83)** |

Dev split (40 questions, used for tuning): original 47.5% -> v1 80.0% -> v2 90.0% -> v3 92.5% (Mistral)
-> **100% (40/40) with Qwen2.5-Coder** and the same v3 pipeline.

**How the numbers were protected**
- All prompt, retrieval and repair changes were made against the dev split only. v3 was locked before
  the test split was run.
- The model swap was decided on the dev score alone. Nothing was changed after the switch.
- The 63-question test split was run once with Mistral v3 and once with Qwen v3. The prompt, retrieval
  and scorer were identical in both runs; only the model differed.
- The sealed set (20 questions, written separately, each gold query agreeing with an independent
  cross-check query) had never been run before. It was run once, and the questions that asked for an
  order were scored on row order as well.
- One sealed miss (v2_12) comes from the rebuilt warehouse having two inconsistent ways to link sales to
  returns (`fs.return_key` vs `fr.order_key`). It was **not** rescored.
- `eval/variants.py` `app` calls the shipped `src/function_tools.py`. Its Ollama requests were verified
  byte-identical to the measured `v3_qwen` requests for all 123 questions, including the repair path.

## What changed (baseline -> v3)

1. **Prompt facts corrected.** The original prompt said the warehouse held "December 2025 only" and
   regions "Central/East/South/West". The data spans 2012-2016 (+ a few 2025 rows) with 23 global regions.
   38 of the 59 baseline failures were caused by Mistral adding a 2025 filter.
2. **Decoding fixed.** `temperature` was sent at the top level of the Ollama request, which Ollama ignores
   (so the model ran at its default ~0.8). It is now under `options` and set to 0 with a fixed seed.
3. **Retrieved few-shot examples (RAG).** The 4 most similar verified Q->SQL pairs from
   `vanna_training_data.py` are added to every prompt. Two of those pairs were wrong (grouped by day of
   month for "day of week") and were fixed.
4. **Error-feedback repair loop.** If MySQL rejects the query, the exact error is fed back and the model
   retries (up to 2 repairs). Used on 6 of 103 questions.
5. **Model: qwen2.5-coder:7b** (local, ~4.7 GB) instead of mistral 7B for SQL generation: 81.0% -> 96.8% held-out.
6. **General SQL rules from dev error analysis**: single totals have no GROUP BY; thresholds on totals go
   in HAVING; "list X" uses DISTINCT; MySQL-8 syntax only; subcategory values listed so "Phones" is a
   subcategory, not a product-name match.

## Method

- **Eval set** (`eval_set.py`): 103 natural-language questions, each with a minimal hand-written gold
  query. Questions are new or paraphrased (not copies of the training pairs) and cover aggregates,
  group-bys, multi-dimension, top-k, filters, HAVING and returns. Every gold query runs, and top-k gold
  answers were checked for ties (`check_gold.py`).
- **Split**: fixed seeded shuffle (seed 2026) -> 40 dev / 63 test.
- **Metric: execution accuracy** (Spider/BIRD style). The generated SQL is executed; it is correct iff the
  row count equals gold and every gold column maps to a distinct predicted column with equal values as a
  multiset. Extra columns, column names and row order are ignored; numbers match within
  max(0.01, 1e-6*|x|); a percentage matching a gold fraction x100 is accepted. SQL errors, timeouts and
  non-SELECT statements count as wrong.
- **Scope**: this measures the **LLM path** (every question is sent to Mistral). In the app, questions whose
  keywords exactly match a training pair skip the LLM and use the stored SQL.
- **Data**: the warehouse is rebuilt from the saved ETL output
  (`etl_test/phase_output_transform_*.pkl`, 51,291 sales rows) by `load_dw.py`, using the schema the prompt
  describes.

## Remaining failure modes (Qwen, unseen questions)

Filtering rows (`profit < 0`) instead of ranking by total profit; ranking by margin instead of profit;
counting groups without wrapping in a subquery; the return-link ambiguity above.

## Reproduce

```bash
# 1. a throwaway MySQL 8 on port 3307 (any MySQL 8 works; set EVAL_DB_SERVER_URL / EVAL_DB_URL otherwise)
mysqld --no-defaults --initialize-insecure --datadir=/tmp/eval-mysql
mysqld --no-defaults --datadir=/tmp/eval-mysql --port=3307 --socket=/tmp/eval-mysql.sock &

# 2. load the warehouse
python3 eval/load_dw.py etl_test/phase_output_transform_20251206_214839.pkl
python3 eval/check_gold.py

# 3. run (needs `ollama pull qwen2.5-coder:7b`; baseline/v1-v3 need `ollama pull mistral`)
#    results append to eval/results/<tag>.jsonl and resume after a crash
python3 eval/run_eval.py app --split test --tag app_test       # the shipped code
python3 eval/run_eval.py app --split sealed --tag app_sealed   # sealed set
python3 eval/run_eval.py baseline --split test --tag base      # original code path
```

On an 8 GB machine, close other heavy apps first: each 7B model needs about 4.5-5 GB. The runner pauses if free
memory drops below 6%.
