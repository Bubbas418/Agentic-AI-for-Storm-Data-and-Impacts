"""
gather.py: load the raw NOAA NCEI Storm Events data into DuckDB (pipeline step 1).

1. Find the 29 yearly "details" files (1996 to 2024) in C:/Users/mike/storm-data/raw.
2. Stop with an error if any of the 29 files are missing.
3. Open (or create) the database C:/Users/mike/storm-data/storm.duckdb and load all
   29 files into one table, storm_raw. The table is rebuilt from scratch on every run.
4. Print checkpoints: total rows, a 5-row preview, column types, and rows per year.

Note: strict_mode = false is needed because the 1997 file has a malformed row
(unescaped quotes in "S OF "7 MILE" BRIDGE", EVENT_ID 5589290).
"""
from pathlib import Path
import duckdb

# Where the raw files live, and the filename pattern for the 29 yearly files
DATA_DIR = Path(r"C:\Users\mike\storm-data")
FILE_PATTERN = (
	"StormEvents_details-ftp_v1.0_d[0-9][0-9][0-9][0-9]"
	"_c[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9].csv.gz"
)


def main():
	# Find the files; stop early if any are missing
	files = sorted((DATA_DIR / "raw").glob(FILE_PATTERN))
	if len(files) != 29:
		raise ValueError(f"Expected 29 storm detail files, found {len(files)}")
	# Open/create the database; con is the connection we send SQL through
	database_path = DATA_DIR / "storm.duckdb"
	with duckdb.connect(str(database_path)) as con:
		# load all 29 files into one table
		con.execute(
			"""
			CREATE OR REPLACE TABLE storm_raw AS
			SELECT * FROM read_csv(
				?, header = true, union_by_name = true, sample_size = -1, strict_mode = false
			)
			""",
			[[file.as_posix() for file in files]],
		)
		# checkpoint printouts
		row_count = con.sql("SELECT count(*) FROM storm_raw").fetchall()[0][0]
		print(f"Database: {database_path}")
		print(f"Matched files: {len(files)}; storm_raw rows: {row_count:,}")
		con.sql("SELECT * FROM storm_raw LIMIT 5").show()
		con.sql("DESCRIBE storm_raw").show()
		con.sql("SELECT YEAR, count(*) FROM storm_raw GROUP BY YEAR ORDER BY YEAR").show(max_rows=60)


if __name__ == "__main__":
	main()
