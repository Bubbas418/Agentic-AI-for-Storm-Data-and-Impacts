from pathlib import Path
import duckdb

"""
    


"""

DATA_DIR = Path(r"C:\Users\mike\storm-data")
FILE_PATTERN = (
	"StormEvents_details-ftp_v1.0_d[0-9][0-9][0-9][0-9]"
	"_c[0-9][0-9][0-9][0-9][0-9][0-9][0-9][0-9].csv.gz"
)


def main():
	files = sorted((DATA_DIR / "raw").glob(FILE_PATTERN))
	if len(files) != 29:
		raise ValueError(f"Expected 29 storm detail files, found {len(files)}")

	database_path = DATA_DIR / "storm.duckdb"
	with duckdb.connect(str(database_path)) as con:
		con.execute(
			"""
			CREATE OR REPLACE TABLE storm_raw AS
			SELECT * FROM read_csv(
				?, header = true, union_by_name = true, sample_size = -1, strict_mode = false
			)
			""",
			[[file.as_posix() for file in files]],
		)
		row_count = con.sql("SELECT count(*) FROM storm_raw").fetchall()[0][0]
		print(f"Database: {database_path}")
		print(f"Matched files: {len(files)}; storm_raw rows: {row_count:,}")
		con.sql("SELECT * FROM storm_raw LIMIT 5").show()
		con.sql("DESCRIBE storm_raw").show()
		con.sql("SELECT YEAR, count(*) FROM storm_raw GROUP BY YEAR ORDER BY YEAR").show(max_rows=60)  
    
if __name__ == "__main__":
	main()

