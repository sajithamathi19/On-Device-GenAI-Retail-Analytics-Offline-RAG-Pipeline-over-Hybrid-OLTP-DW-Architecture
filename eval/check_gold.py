import os, re, sys
from sqlalchemy import create_engine, text
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__))); from eval_set import CASES
import os
eng = create_engine(os.environ.get("EVAL_DB_URL", "mysql+mysqlconnector://root@127.0.0.1:3307/awesome_inc_dw"))
bad = 0
with eng.connect() as c:
    for i, (q, sql) in enumerate(CASES, 1):
        rows = c.execute(text(sql)).fetchall()
        note = ""
        m = re.search(r"ORDER BY (.+?) (ASC|DESC) LIMIT (\d+)$", sql)
        if m:  # tie check: fetch k+1 and compare boundary
            k = int(m.group(3)); expr = m.group(1)
            base = sql[:m.start()]
            # recompute ordering values for k+1 rows
            alias = expr if re.match(r"^\w+$", expr) and ' ' not in expr else None
            probe = re.sub(r"^SELECT (.+?) FROM", lambda mm: f"SELECT {mm.group(1)}, {expr if not alias else alias} AS __o FROM", base, count=1) if not alias else base.replace("SELECT ", "SELECT ", 1)
            q2 = (base + f" ORDER BY {expr} {m.group(2)} LIMIT {k+1}")
            if not alias: q2 = re.sub(r"^SELECT ", f"SELECT {expr} AS __o, ", q2, count=1)
            r2 = c.execute(text(q2)).fetchall()
            ov = [r[0] for r in r2] if not alias else [r[-1] for r in r2]
            if len(ov) > k and ov[k-1] == ov[k]: note = "TIE!"; bad += 1
        if not rows: note += " EMPTY"
        print(f"{i:3} rows={len(rows):4} {note:6} {q[:70]}")
print(f"\n{len(CASES)} cases, {bad} ties")
