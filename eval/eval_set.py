"""Text-to-SQL eval set for the Awesome Inc. retail warehouse (awesome_inc_dw).

Each case: natural-language question + a minimal gold SQL returning only the core answer.
Questions are paraphrased / new (not copies of vanna_training_data.py), written so each has
one unambiguous answer on this data. Known data quirks avoided on purpose:
  - customer_key is per order line (17,415 keys, 796 real names) -> customer questions use customer_name
  - US city names repeat across states -> no city-level US questions
"""

FS = "fa25_ssc_fact_sales fs"
DC = "JOIN fa25_ssc_dim_customer dc ON fs.customer_key = dc.customer_key"
DP = "JOIN fa25_ssc_dim_product dp ON fs.product_key = dp.product_key"
DD = "JOIN fa25_ssc_dim_date dd ON fs.date_key = dd.date_key"
FR = "fa25_ssc_fact_return fr"

CASES = [
    # ---- A. whole-table aggregates ----
    ("How much total revenue have we made across all time?", f"SELECT SUM(fs.sales) FROM {FS}"),
    ("What is our total profit overall?", f"SELECT SUM(fs.profit) FROM {FS}"),
    ("How many units have we sold in total?", f"SELECT SUM(fs.quantity) FROM {FS}"),
    ("How many sales line items are recorded in the warehouse?", f"SELECT COUNT(*) FROM {FS}"),
    ("What's the average profit per sale?", f"SELECT AVG(fs.profit) FROM {FS}"),
    ("What is the average shipping cost per sale?", f"SELECT AVG(fs.shipping_cost) FROM {FS}"),
    ("What is our overall profit margin, i.e. total profit divided by total sales?", f"SELECT SUM(fs.profit)/SUM(fs.sales) FROM {FS}"),
    ("How many different products have been sold at least once?", f"SELECT COUNT(DISTINCT fs.product_key) FROM {FS}"),
    ("What was the single largest sale amount?", f"SELECT MAX(fs.sales) FROM {FS}"),
    ("What is the biggest loss on a single sale (lowest profit)?", f"SELECT MIN(fs.profit) FROM {FS}"),
    ("How many sales had any discount applied?", f"SELECT COUNT(*) FROM {FS} WHERE fs.discount > 0"),
    ("How many sales lost money, meaning negative profit?", f"SELECT COUNT(*) FROM {FS} WHERE fs.profit < 0"),
    ("How many returns have been recorded in total?", f"SELECT COUNT(*) FROM {FR}"),
    ("List the product categories we sell.", "SELECT DISTINCT category_name FROM fa25_ssc_dim_product"),
    ("How many distinct product subcategories are there?", "SELECT COUNT(DISTINCT subcategory_name) FROM fa25_ssc_dim_product"),
    ("List all the customer sales regions.", "SELECT DISTINCT region FROM fa25_ssc_dim_customer"),
    ("What is the earliest date that has a sale?", f"SELECT MIN(dd.full_date) FROM {FS} {DD}"),
    ("What is the most recent date that has a sale?", f"SELECT MAX(dd.full_date) FROM {FS} {DD}"),
    ("What is the total shipping cost we have paid across all sales?", f"SELECT SUM(fs.shipping_cost) FROM {FS}"),
    ("What's the average number of units per sale?", f"SELECT AVG(fs.quantity) FROM {FS}"),

    # ---- B. single-dimension group-bys ----
    ("Give me total sales for each product category.", f"SELECT dp.category_name, SUM(fs.sales) FROM {FS} {DP} GROUP BY dp.category_name"),
    ("What is the total profit per category?", f"SELECT dp.category_name, SUM(fs.profit) FROM {FS} {DP} GROUP BY dp.category_name"),
    ("How many units were sold in each category?", f"SELECT dp.category_name, SUM(fs.quantity) FROM {FS} {DP} GROUP BY dp.category_name"),
    ("Break down total sales by product subcategory.", f"SELECT dp.subcategory_name, SUM(fs.sales) FROM {FS} {DP} GROUP BY dp.subcategory_name"),
    ("How much profit did each subcategory generate?", f"SELECT dp.subcategory_name, SUM(fs.profit) FROM {FS} {DP} GROUP BY dp.subcategory_name"),
    ("What is the average discount in each category?", f"SELECT dp.category_name, AVG(fs.discount) FROM {FS} {DP} GROUP BY dp.category_name"),
    ("Show total sales per customer region.", f"SELECT dc.region, SUM(fs.sales) FROM {FS} {DC} GROUP BY dc.region"),
    ("What is the total profit for each region?", f"SELECT dc.region, SUM(fs.profit) FROM {FS} {DC} GROUP BY dc.region"),
    ("How many sales transactions happened in each region?", f"SELECT dc.region, COUNT(*) FROM {FS} {DC} GROUP BY dc.region"),
    ("What's the average sale amount per region?", f"SELECT dc.region, AVG(fs.sales) FROM {FS} {DC} GROUP BY dc.region"),
    ("Total shipping cost per region, please.", f"SELECT dc.region, SUM(fs.shipping_cost) FROM {FS} {DC} GROUP BY dc.region"),
    ("How many units were sold in each region?", f"SELECT dc.region, SUM(fs.quantity) FROM {FS} {DC} GROUP BY dc.region"),
    ("What are total sales by customer country?", f"SELECT dc.country, SUM(fs.sales) FROM {FS} {DC} GROUP BY dc.country"),
    ("Show profit by country.", f"SELECT dc.country, SUM(fs.profit) FROM {FS} {DC} GROUP BY dc.country"),
    ("What were total sales in each year?", f"SELECT dd.year, SUM(fs.sales) FROM {FS} {DD} GROUP BY dd.year"),
    ("How much profit did we make each year?", f"SELECT dd.year, SUM(fs.profit) FROM {FS} {DD} GROUP BY dd.year"),
    ("How many sales were recorded per year?", f"SELECT dd.year, COUNT(*) FROM {FS} {DD} GROUP BY dd.year"),
    ("Total sales by calendar month number (1-12), combining all years together.", f"SELECT dd.month, SUM(fs.sales) FROM {FS} {DD} GROUP BY dd.month"),
    ("Show total sales for every year and month combination.", f"SELECT dd.year, dd.month, SUM(fs.sales) FROM {FS} {DD} GROUP BY dd.year, dd.month"),
    ("What is the profit margin (profit divided by sales) for each category?", f"SELECT dp.category_name, SUM(fs.profit)/SUM(fs.sales) FROM {FS} {DP} GROUP BY dp.category_name"),
    ("Profit margin, as profit over sales, for every region.", f"SELECT dc.region, SUM(fs.profit)/SUM(fs.sales) FROM {FS} {DC} GROUP BY dc.region"),
    ("What's the average quantity per sale for each subcategory?", f"SELECT dp.subcategory_name, AVG(fs.quantity) FROM {FS} {DP} GROUP BY dp.subcategory_name"),
    ("What is the average shipping cost per sale in each category?", f"SELECT dp.category_name, AVG(fs.shipping_cost) FROM {FS} {DP} GROUP BY dp.category_name"),
    # day-of-week: gold returns only the measure, so DAYNAME vs DAYOFWEEK labels both pass, but grouping by day-of-month (31 rows) fails
    ("Total sales for each day of the week (Monday, Tuesday, ...).", f"SELECT SUM(fs.sales) FROM {FS} {DD} GROUP BY DAYOFWEEK(dd.full_date)"),
    ("What are total sales by state for customers in the United States?", f"SELECT dc.state, SUM(fs.sales) FROM {FS} {DC} WHERE dc.country = 'United States' GROUP BY dc.state"),
    ("How many products are sold in each category? Count distinct products that have sales.", f"SELECT dp.category_name, COUNT(DISTINCT fs.product_key) FROM {FS} {DP} GROUP BY dp.category_name"),

    # ---- C. multi-dimension ----
    ("Show total sales by category and region.", f"SELECT dp.category_name, dc.region, SUM(fs.sales) FROM {FS} {DP} {DC} GROUP BY dp.category_name, dc.region"),
    ("Profit by category for each year.", f"SELECT dp.category_name, dd.year, SUM(fs.profit) FROM {FS} {DP} {DD} GROUP BY dp.category_name, dd.year"),
    ("Total sales by region and year.", f"SELECT dc.region, dd.year, SUM(fs.sales) FROM {FS} {DC} {DD} GROUP BY dc.region, dd.year"),
    ("Units sold per subcategory per year.", f"SELECT dp.subcategory_name, dd.year, SUM(fs.quantity) FROM {FS} {DP} {DD} GROUP BY dp.subcategory_name, dd.year"),

    # ---- D. top-k / argmax ----
    ("What are the top 5 products by total sales?", f"SELECT dp.product_name, SUM(fs.sales) s FROM {FS} {DP} GROUP BY dp.product_name ORDER BY s DESC LIMIT 5"),
    ("Show the 10 most profitable products.", f"SELECT dp.product_name, SUM(fs.profit) p FROM {FS} {DP} GROUP BY dp.product_name ORDER BY p DESC LIMIT 10"),
    ("Which 5 products lost the most money overall?", f"SELECT dp.product_name, SUM(fs.profit) p FROM {FS} {DP} GROUP BY dp.product_name ORDER BY p ASC LIMIT 5"),
    ("Who are the top 10 customers by total spending? Use the customer name.", f"SELECT dc.customer_name, SUM(fs.sales) s FROM {FS} {DC} GROUP BY dc.customer_name ORDER BY s DESC LIMIT 10"),
    ("Which 5 countries have the highest sales?", f"SELECT dc.country, SUM(fs.sales) s FROM {FS} {DC} GROUP BY dc.country ORDER BY s DESC LIMIT 5"),
    ("What are the top 3 regions by profit?", f"SELECT dc.region, SUM(fs.profit) p FROM {FS} {DC} GROUP BY dc.region ORDER BY p DESC LIMIT 3"),
    ("Which subcategory has the highest total profit?", f"SELECT dp.subcategory_name FROM {FS} {DP} GROUP BY dp.subcategory_name ORDER BY SUM(fs.profit) DESC LIMIT 1"),
    ("Which category has the lowest total sales?", f"SELECT dp.category_name FROM {FS} {DP} GROUP BY dp.category_name ORDER BY SUM(fs.sales) ASC LIMIT 1"),
    ("Which region has the highest average shipping cost per sale?", f"SELECT dc.region FROM {FS} {DC} GROUP BY dc.region ORDER BY AVG(fs.shipping_cost) DESC LIMIT 1"),
    ("Which year had the highest total sales?", f"SELECT dd.year FROM {FS} {DD} GROUP BY dd.year ORDER BY SUM(fs.sales) DESC LIMIT 1"),
    ("Which single month (year and month) had the highest sales?", f"SELECT dd.year, dd.month FROM {FS} {DD} GROUP BY dd.year, dd.month ORDER BY SUM(fs.sales) DESC LIMIT 1"),
    ("Top 5 products by number of units sold.", f"SELECT dp.product_name, SUM(fs.quantity) q FROM {FS} {DP} GROUP BY dp.product_name ORDER BY q DESC LIMIT 5"),
    ("What is the most profitable product in the Technology category?", f"SELECT dp.product_name FROM {FS} {DP} WHERE dp.category_name = 'Technology' GROUP BY dp.product_name ORDER BY SUM(fs.profit) DESC LIMIT 1"),
    ("Which US state has the highest sales?", f"SELECT dc.state FROM {FS} {DC} WHERE dc.country = 'United States' GROUP BY dc.state ORDER BY SUM(fs.sales) DESC LIMIT 1"),
    ("What are the 3 subcategories with the lowest profit?", f"SELECT dp.subcategory_name, SUM(fs.profit) p FROM {FS} {DP} GROUP BY dp.subcategory_name ORDER BY p ASC LIMIT 3"),
    ("Which customer (by name) has bought the most units?", f"SELECT dc.customer_name FROM {FS} {DC} GROUP BY dc.customer_name ORDER BY SUM(fs.quantity) DESC LIMIT 1"),

    # ---- E. filters ----
    ("What were total sales in 2014?", f"SELECT SUM(fs.sales) FROM {FS} {DD} WHERE dd.year = 2014"),
    ("How much profit did we make in 2015?", f"SELECT SUM(fs.profit) FROM {FS} {DD} WHERE dd.year = 2015"),
    ("How many sales were made in 2013?", f"SELECT COUNT(*) FROM {FS} {DD} WHERE dd.year = 2013"),
    ("What are total sales for the Furniture category?", f"SELECT SUM(fs.sales) FROM {FS} {DP} WHERE dp.category_name = 'Furniture'"),
    ("What is the total profit from the Western Europe region?", f"SELECT SUM(fs.profit) FROM {FS} {DC} WHERE dc.region = 'Western Europe'"),
    ("How much have customers in the United States spent in total?", f"SELECT SUM(fs.sales) FROM {FS} {DC} WHERE dc.country = 'United States'"),
    ("What were sales of Phones in 2015?", f"SELECT SUM(fs.sales) FROM {FS} {DP} {DD} WHERE dp.subcategory_name = 'Phones' AND dd.year = 2015"),
    ("Total Technology sales in Central America.", f"SELECT SUM(fs.sales) FROM {FS} {DP} {DC} WHERE dp.category_name = 'Technology' AND dc.region = 'Central America'"),
    ("How many discounted sales were there in the Furniture category?", f"SELECT COUNT(*) FROM {FS} {DP} WHERE dp.category_name = 'Furniture' AND fs.discount > 0"),
    ("What was the average sale amount in 2012?", f"SELECT AVG(fs.sales) FROM {FS} {DD} WHERE dd.year = 2012"),
    ("What were total sales in December 2014?", f"SELECT SUM(fs.sales) FROM {FS} {DD} WHERE dd.year = 2014 AND dd.month = 12"),
    ("Total sales in the first quarter (January to March) of 2015.", f"SELECT SUM(fs.sales) FROM {FS} {DD} WHERE dd.year = 2015 AND dd.month BETWEEN 1 AND 3"),
    ("How much profit came from Office Supplies in 2013?", f"SELECT SUM(fs.profit) FROM {FS} {DP} {DD} WHERE dp.category_name = 'Office Supplies' AND dd.year = 2013"),
    ("How many sales do we have from the year 2020?", f"SELECT COUNT(*) FROM {FS} {DD} WHERE dd.year = 2020"),
    ("Show sales by category for customers in France.", f"SELECT dp.category_name, SUM(fs.sales) FROM {FS} {DP} {DC} WHERE dc.country = 'France' GROUP BY dp.category_name"),
    ("Monthly sales for 2015, by month.", f"SELECT dd.month, SUM(fs.sales) FROM {FS} {DD} WHERE dd.year = 2015 GROUP BY dd.month"),
    ("Total sales by region for 2014 only.", f"SELECT dc.region, SUM(fs.sales) FROM {FS} {DC} {DD} WHERE dd.year = 2014 GROUP BY dc.region"),
    ("What was the average units per sale in the Furniture category?", f"SELECT AVG(fs.quantity) FROM {FS} {DP} WHERE dp.category_name = 'Furniture'"),
    ("How much did we spend on shipping in 2015?", f"SELECT SUM(fs.shipping_cost) FROM {FS} {DD} WHERE dd.year = 2015"),
    ("List the subcategories under the Technology category.", "SELECT DISTINCT subcategory_name FROM fa25_ssc_dim_product WHERE category_name = 'Technology'"),
    ("How many sales in Oceania were unprofitable?", f"SELECT COUNT(*) FROM {FS} {DC} WHERE dc.region = 'Oceania' AND fs.profit < 0"),

    # ---- F. HAVING / derived ----
    ("Which subcategories have negative total profit?", f"SELECT dp.subcategory_name FROM {FS} {DP} GROUP BY dp.subcategory_name HAVING SUM(fs.profit) < 0"),
    ("Which countries have total sales above 500,000?", f"SELECT dc.country FROM {FS} {DC} GROUP BY dc.country HAVING SUM(fs.sales) > 500000"),
    ("Which regions have a profit margin (profit / sales) below 10%?", f"SELECT dc.region FROM {FS} {DC} GROUP BY dc.region HAVING SUM(fs.profit)/SUM(fs.sales) < 0.10"),
    ("Compare total sales for 2014 and 2015.", f"SELECT dd.year, SUM(fs.sales) FROM {FS} {DD} WHERE dd.year IN (2014, 2015) GROUP BY dd.year"),
    ("Which products sold more than 100 units in total?", f"SELECT dp.product_name FROM {FS} {DP} GROUP BY dp.product_name HAVING SUM(fs.quantity) > 100"),
    ("What percentage of total sales does each category account for?", f"SELECT dp.category_name, SUM(fs.sales)/(SELECT SUM(sales) FROM fa25_ssc_fact_sales) FROM {FS} {DP} GROUP BY dp.category_name"),
    # gold is measure-only so any labelling of the two groups passes
    ("Compare the average profit per sale for discounted versus non-discounted sales.", f"SELECT AVG(fs.profit) FROM {FS} GROUP BY fs.discount > 0"),
    ("Which categories have an average discount greater than 0.15?", f"SELECT dp.category_name FROM {FS} {DP} GROUP BY dp.category_name HAVING AVG(fs.discount) > 0.15"),
    ("How many countries have more than 1,000 sales transactions?", f"SELECT COUNT(*) FROM (SELECT dc.country FROM {FS} {DC} GROUP BY dc.country HAVING COUNT(*) > 1000) t"),

    # ---- G. returns ----
    ("How many returns are there for each return status?", f"SELECT fr.return_status, COUNT(*) FROM {FR} GROUP BY fr.return_status"),
    ("Count the returns in each return region.", f"SELECT fr.return_region, COUNT(*) FROM {FR} GROUP BY fr.return_region"),
    ("How many returns are still pending?", f"SELECT COUNT(*) FROM {FR} WHERE fr.return_status = 'Pending'"),
    ("Which return region has the most returns?", f"SELECT fr.return_region FROM {FR} GROUP BY fr.return_region ORDER BY COUNT(*) DESC LIMIT 1"),
    ("How many returns were recorded each year?", f"SELECT dd.year, COUNT(*) FROM {FR} JOIN fa25_ssc_dim_date dd ON fr.date_key = dd.date_key GROUP BY dd.year"),
    ("How many returns have the status 'Yes'?", f"SELECT COUNT(*) FROM {FR} WHERE fr.return_status = 'Yes'"),
    ("What are the top 3 return regions by number of returns?", f"SELECT fr.return_region, COUNT(*) c FROM {FR} GROUP BY fr.return_region ORDER BY c DESC LIMIT 3"),
]
