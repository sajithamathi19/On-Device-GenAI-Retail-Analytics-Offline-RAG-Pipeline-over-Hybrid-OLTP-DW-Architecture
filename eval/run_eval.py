"""Execution-accuracy eval for the project's Mistral text-to-SQL path.

Usage: python3 run_eval.py <variant> [--split dev|test|all|sealed] [--limit N] [--tag NAME]
Results are appended to results/<variant>.jsonl after every question (crash-safe, resumable).

Scoring (execution accuracy, Spider/BIRD-style, documented so it can be defended):
  - generated SQL is executed on awesome_inc_dw; error/timeout/non-SELECT = wrong
  - correct iff row count equals gold AND every gold column can be mapped to a distinct
    predicted column so that the projected rows equal the gold rows as a multiset
    (extra columns, column names and row order are ignored)
  - numbers equal within max(0.01, 1e-6*|x|); a percentage column matching a gold
    fraction x100 is accepted
"""
import json, os, random, re, sys, time, itertools, datetime, decimal, importlib.util
import requests
from sqlalchemy import create_engine, text

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from eval_set import CASES
import variants

ENG = create_engine(os.environ.get("EVAL_DB_URL",
    "mysql+mysqlconnector://root@127.0.0.1:3307/awesome_inc_dw"))

# fixed dev/test split: prompt changes are tuned on dev only; test is held out for the final number
_ids = list(range(len(CASES)))
random.Random(2026).shuffle(_ids)
DEV = set(_ids[:40])
TEST = set(_ids[40:])


def norm(v):
    if isinstance(v, decimal.Decimal): return float(v)
    if isinstance(v, (datetime.date, datetime.datetime)): return v.isoformat()[:10]
    if isinstance(v, bool): return int(v)
    if isinstance(v, bytes): return v.decode(errors="replace")
    return v


def veq(a, b, scale=1):
    if a is None or b is None: return a is None and b is None
    if isinstance(a, (int, float)) and isinstance(b, (int, float)):
        b = b * scale
        return abs(a - b) <= max(0.01, 1e-6 * abs(b))
    if scale != 1: return False
    return str(a).strip().lower() == str(b).strip().lower()


def multiset_eq(xs, ys, eq):
    used = [False] * len(ys)
    for x in xs:
        for j, y in enumerate(ys):
            if not used[j] and eq(x, y): used[j] = True; break
        else: return False
    return True


def results_match(gold, pred):
    if len(gold) != len(pred): return False
    if not gold: return True
    gk, pk = len(gold[0]), len(pred[0])
    if pk < gk: return False
    gcols = [[r[j] for r in gold] for j in range(gk)]
    pcols = [[r[c] for r in pred] for c in range(pk)]
    cands = []
    for j in range(gk):
        cj = [(c, s) for c in range(pk) for s in (1, 100)
              if multiset_eq(pcols[c], gcols[j], lambda a, b, s=s: veq(a, b, s))]
        if not cj: return False
        cands.append(cj)
    for combo in itertools.islice(itertools.product(*cands), 500):
        if len({c for c, _ in combo}) < gk: continue
        proj = [tuple(r[c] for c, _ in combo) for r in pred]
        scales = [s for _, s in combo]
        if multiset_eq(proj, gold, lambda p, g: all(veq(p[i], g[i], scales[i]) for i in range(gk))):
            return True
    return False


SEALED = os.path.join(HERE, "sealed", "testset_sealed_v2.json")


def ordered_match(gold, pred):
    """For questions that ask for an order: rows must match position by position (on some column mapping)."""
    return len(gold) == len(pred) and all(results_match([g], [p]) for g, p in zip(gold, pred))


def run_sql(sql):
    s = sql.strip().rstrip(";").strip()
    if not re.match(r"(?is)^\s*(select|with)\b", s) or ";" in s:
        raise ValueError("not a single SELECT")
    with ENG.connect() as c:
        c.execute(text("SET SESSION max_execution_time = 30000"))
        c.execute(text("SET SESSION TRANSACTION READ ONLY"))
        return [tuple(norm(v) for v in r) for r in c.execute(text(s)).fetchall()]


def mem_free_pct():
    import subprocess
    out = subprocess.run(["memory_pressure"], capture_output=True, text=True).stdout
    m = re.search(r"free percentage: (\d+)%", out)
    return int(m.group(1)) if m else 100


def wait_for_memory(min_pct=6):
    while (p := mem_free_pct()) < min_pct:
        print(f"  !! memory free {p}% < {min_pct}% - pausing 30s (close apps to continue)", flush=True)
        time.sleep(30)


def main():
    variant = sys.argv[1]
    split = "all"; limit = None
    if "--split" in sys.argv: split = sys.argv[sys.argv.index("--split") + 1]
    if "--limit" in sys.argv: limit = int(sys.argv[sys.argv.index("--limit") + 1])
    tag = sys.argv[sys.argv.index("--tag") + 1] if "--tag" in sys.argv else variant
    cases = CASES
    ordered = {}
    if split == "sealed":
        sealed = json.load(open(SEALED))
        cases = [(it["question"], it["gold_sql"]) for it in sealed]
        ordered = {i: bool(it.get("ordered")) for i, it in enumerate(sealed)}
        ids = list(range(len(cases)))
    else:
        ids = sorted({"dev": DEV, "test": TEST, "all": set(_ids)}[split])
    if limit: ids = ids[:limit]
    gen = variants.VARIANTS[variant]

    os.makedirs(os.path.join(HERE, "results"), exist_ok=True)
    out = os.path.join(HERE, "results", f"{tag}.jsonl")
    done = set()
    if os.path.exists(out):
        done = {json.loads(l)["id"] for l in open(out)}
    gold_cache = {}
    for n, i in enumerate(ids, 1):
        if i in done: continue
        wait_for_memory()
        q, gsql = cases[i]
        gold = gold_cache.get(i) or run_sql(gsql)
        t0 = time.time(); rec = {"id": i, "split": "sealed" if split == "sealed" else ("dev" if i in DEV else "test"), "question": q}
        try:
            sql, attempts = gen(q, run_sql)
            rec.update(sql=sql, attempts=attempts)
            pred = run_sql(sql)
            rec["correct"] = results_match(gold, pred) and (not ordered.get(i) or ordered_match(gold, pred))
            rec["pred_rows"] = len(pred); rec["gold_rows"] = len(gold)
        except Exception as e:
            rec.update(correct=False, error=f"{type(e).__name__}: {str(e).splitlines()[0][:300]}")
        rec["secs"] = round(time.time() - t0, 1)
        with open(out, "a") as f: f.write(json.dumps(rec) + "\n")
        print(f"[{n}/{len(ids)}] {'PASS' if rec['correct'] else 'FAIL'} {rec['secs']:5}s  {q[:70]}"
              + (f"  ({rec.get('error', '')[:80]})" if not rec['correct'] and 'error' in rec else ""), flush=True)
    summarize(out, split)


def summarize(path, split="all"):
    recs = [json.loads(l) for l in open(path)]
    for name in ("dev", "test", "sealed", "all"):
        rs = [r for r in recs if name == "all" or r["split"] == name]
        if rs:
            k = sum(r["correct"] for r in rs)
            print(f"{os.path.basename(path)} {name:4}: {k}/{len(rs)} = {100 * k / len(rs):.1f}%")


if __name__ == "__main__":
    main()
