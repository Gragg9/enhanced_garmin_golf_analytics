import duckdb
import math
import pandas as pd

DB_PATH = r"C:\Users\gragg\Projects\enhanced_garmin_golf_analytics\DB\golf.duckdb"

con = duckdb.connect(DB_PATH)


round_gold = con.execute(
 """
SELECT *
FROM holes_gold
;
        """
    ).fetchdf()

print(round_gold.to_string())
