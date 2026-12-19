import shutil

import duckdb

DATABASE_PATH = r"C:\Users\gragg\Projects\enhanced_garmin_golf_analytics\DB\golf.duckdb"
BACKUP_PATH = DATABASE_PATH + ".bak"

TABLES = ["rounds_stage", "rounds_gold"]
NULLABLE_COLUMNS = ["course_id", "end_time"]
NEW_COLUMNS = ["strokes", "score_to_par", "front_strokes", "back_strokes"]

# Close the dashboard and any other connections before running
shutil.copy2(DATABASE_PATH, BACKUP_PATH)

con = duckdb.connect(DATABASE_PATH)

for table in TABLES:
    for column in NULLABLE_COLUMNS:
        con.execute(f"ALTER TABLE {table} ALTER COLUMN {column} DROP NOT NULL")

    for column in NEW_COLUMNS:
        con.execute(f"ALTER TABLE {table} ADD COLUMN IF NOT EXISTS {column} INTEGER")

# Confirm the result
for table in TABLES:
    print(f"\n{table}")
    for row in con.execute(f"DESCRIBE {table}").fetchall():
        print(f"  {row[0]:<16} {row[1]:<10} nullable={row[2]}")

con.close()
print(f"\nMigration complete. Backup saved to {BACKUP_PATH}")