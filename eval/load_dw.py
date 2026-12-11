"""Load the saved ETL transform snapshot into a private MySQL, matching the schema in system_prompt.py."""
import pickle, sys
import pandas as pd
from sqlalchemy import create_engine, text

import os
PKL = sys.argv[1]
BASE = os.environ.get("EVAL_DB_SERVER_URL", "mysql+mysqlconnector://root@127.0.0.1:3307")
d = pickle.load(open(PKL, 'rb'))
root = create_engine(f"{BASE}/")
with root.begin() as c:
    c.execute(text("DROP DATABASE IF EXISTS awesome_inc_dw"))
    c.execute(text("CREATE DATABASE awesome_inc_dw"))
eng = create_engine(f"{BASE}/awesome_inc_dw")

dd = d['dim_date'].copy(); dd['full_date'] = pd.to_datetime(dd['date']).dt.date; dd['day'] = pd.to_datetime(dd['date']).dt.day
dim_date = dd[['date_key', 'full_date', 'year', 'month', 'day']]
dim_customer = d['dim_customer'][['customer_key', 'customer_id', 'customer_name', 'country', 'state', 'city', 'postal_code', 'region']]
dim_product = d['dim_product'][['product_key', 'product_id', 'product_name', 'category_name', 'subcategory_name']]
dr = d['dim_return']
dim_return = dr[['return_key', 'return_id', 'return_status', 'return_region']]

fs = d['fact_sales'].reset_index(drop=True).copy()
fs['sales_key'] = fs.index + 1
fs = fs.merge(dr[['order_id', 'return_key']].drop_duplicates('order_id'), on='order_id', how='left')
fact_sales = fs[['sales_key', 'customer_key', 'product_key', 'date_key', 'return_key', 'sales', 'quantity', 'discount', 'profit', 'shipping_cost']]

fr = d['fact_return'].reset_index(drop=True).copy()
fr['return_fact_key'] = fr.index + 1
first_line = fs.groupby('order_id')['sales_key'].min().rename('order_key')
fr = fr.merge(first_line, left_on='order_id', right_index=True, how='left')
fact_return = fr[['return_fact_key', 'return_key', 'order_key', 'customer_key', 'date_key', 'return_status', 'return_region']]

tables = {'fa25_ssc_dim_date': (dim_date, 'date_key'), 'fa25_ssc_dim_customer': (dim_customer, 'customer_key'),
          'fa25_ssc_dim_product': (dim_product, 'product_key'), 'fa25_ssc_dim_return': (dim_return, 'return_key'),
          'fa25_ssc_fact_sales': (fact_sales, 'sales_key'), 'fa25_ssc_fact_return': (fact_return, 'return_fact_key')}
for name, (df, pk) in tables.items():
    df.to_sql(name, eng, index=False, chunksize=5000, method='multi')
    with eng.begin() as c:
        c.execute(text(f"ALTER TABLE {name} ADD PRIMARY KEY ({pk})"))
    print(f"{name}: {len(df)} rows")
with eng.begin() as c:
    for t, col in [('fa25_ssc_fact_sales', 'customer_key'), ('fa25_ssc_fact_sales', 'product_key'), ('fa25_ssc_fact_sales', 'date_key'),
                   ('fa25_ssc_fact_sales', 'return_key'), ('fa25_ssc_fact_return', 'order_key')]:
        c.execute(text(f"CREATE INDEX ix_{t[9:]}_{col} ON {t} ({col})"))
print("done")
