
"""
narrative_search.py

Search the NOAA storm narratives using keyword or semantic search.

The semantic model uses sentence-transformers to find
storm events with similar meanings, even if the words differ.

The index is stored locally in C:/Users/mike/storm-data.

Build a small index:
    python tools/narrative_search.py build --limit 5000 --semantic

Resume an interrupted national build:
    python tools/narrative_search.py build --resume --semantic --limit 0 --max-new 2000

Continue in larger chunks:
    python tools/narrative_search.py build --resume --semantic --limit 0 --max-new 20000

Search:
    python tools/narrative_search.py search "cars trapped in flood water" --mode semantic

A limit of 0 means all eligible national narratives.
"""

import argparse
import json
import re
import sqlite3
from pathlib import Path

import duckdb
import numpy as np


DATA_DIR = Path.home() / "storm-data"
DB_PATH = DATA_DIR / "storm.duckdb"

INDEX_DIR = DATA_DIR / "narrative_index"
STAGE_DIR = DATA_DIR / "narrative_index_building"

MODEL_NAME = "sentence-transformers/all-MiniLM-L6-v2"

BATCH_SIZE = 128


def get_model():
    from sentence_transformers import SentenceTransformer

    return SentenceTransformer(MODEL_NAME)


def connect_sqlite(path):
    con = sqlite3.connect(str(path))
    con.row_factory = sqlite3.Row
    return con


def source_sql():
    return """
        SELECT
            event_id,
            state,
            year,
            event_type,
            event_narrative,
            episode_narrative
        FROM storm_clean
        WHERE (
            NULLIF(TRIM(COALESCE(event_narrative, '')), '')
                IS NOT NULL
            OR
            NULLIF(TRIM(COALESCE(episode_narrative, '')), '')
                IS NOT NULL
        )
    """


def make_text(event, episode):
    first = str(event).strip() if event is not None else ""
    second = str(episode).strip() if episode is not None else ""

    return (first + " " + second).strip()


def make_database(path):
    con = connect_sqlite(path)

    con.execute("""
        CREATE TABLE events (
            row_id INTEGER PRIMARY KEY,
            event_id INTEGER,
            state TEXT,
            year INTEGER,
            event_type TEXT,
            narrative TEXT
        )
    """)

    con.execute("""
        CREATE VIRTUAL TABLE events_fts
        USING fts5(
            narrative,
            content='events',
            content_rowid='row_id'
        )
    """)

    con.commit()

    return con


def check_progress(meta, vectors, model):
    """
    Check that saved SQLite rows and embeddings match
    before continuing an interrupted build.
    """

    count, smallest, largest = meta.execute("""
        SELECT
            COUNT(*),
            MIN(row_id),
            MAX(row_id)
        FROM events
    """).fetchone()

    fts_count = meta.execute("""
        SELECT COUNT(*) FROM events_fts
    """).fetchone()[0]

    print("Saved metadata rows:", count)
    print("Saved FTS rows:", fts_count)

    if count != fts_count:
        raise ValueError(
            "SQLite metadata and FTS counts do not match."
        )

    if count > 0:
        if smallest != 1 or largest != count:
            raise ValueError(
                "Saved row IDs are not continuous."
            )

    if count > len(vectors):
        raise ValueError(
            "Saved rows exceed the embedding file size."
        )

    if count == 0:
        return 0

    # Check a few embeddings against their narratives.
    sample_ids = sorted(set([
        1,
        max(1, count // 2),
        count
    ]))

    for row_id in sample_ids:
        row = meta.execute("""
            SELECT narrative
            FROM events
            WHERE row_id = ?
        """, (row_id,)).fetchone()

        if row is None:
            raise ValueError(
                f"Missing metadata for row {row_id}"
            )

        expected = model.encode(
            [row["narrative"][:2000]],
            normalize_embeddings=True,
            convert_to_numpy=True,
            show_progress_bar=False
        )[0]

        saved = np.asarray(vectors[row_id - 1])

        similarity = float(
            np.dot(expected, saved)
        )

        if not np.isfinite(similarity) or similarity < 0.97:
            raise ValueError(
                f"Embedding verification failed at row {row_id}. "
                "Do not resume until the index is checked."
            )

    print("Embedding spot checks passed.")

    return count


def build(limit=5000, semantic=False, resume=False,
          max_new=0, force=False):

    if not DB_PATH.exists():
        raise SystemExit(
            f"Missing DuckDB database: {DB_PATH}"
        )

    if resume and not semantic:
        raise SystemExit(
            "Use --semantic when resuming the embedding index."
        )

    if limit < 0 or max_new < 0:
        raise SystemExit(
            "Limits must be zero or positive."
        )

    model = get_model() if semantic else None

    with duckdb.connect(str(DB_PATH), read_only=True) as db:

        total = db.execute(
            "SELECT COUNT(*) FROM (" + source_sql() + ")"
        ).fetchall()[0][0]

        target = min(limit, total) if limit else total

        print(f"Available narratives: {total:,}")
        print(f"Target index size: {target:,}")

        if target == 0:
            raise SystemExit("No narratives found.")

        # ---------------------------------
        # Resume an existing build
        # ---------------------------------

        if resume:

            if not STAGE_DIR.exists():
                raise SystemExit(
                    "No interrupted build folder found."
                )

            meta_path = STAGE_DIR / "metadata.sqlite"
            vector_path = STAGE_DIR / "vectors.npy"

            if not meta_path.exists() or not vector_path.exists():
                raise SystemExit(
                    "Missing metadata or embedding file."
                )

            meta = connect_sqlite(meta_path)

            vectors = np.load(
                vector_path,
                mmap_mode="r+"
            )

            if len(vectors) != target:
                raise SystemExit(
                    "Embedding file size does not match target."
                )

            count = check_progress(
                meta, vectors, model
            )

            print(
                f"Verified saved embeddings: {count:,}"
            )

            # Check that saved events match source ordering.
            sample_ids = sorted(set([
                1,
                max(1, count // 2),
                count
            ])) if count else []

            for row_id in sample_ids:

                saved = meta.execute("""
                    SELECT event_id
                    FROM events
                    WHERE row_id = ?
                """, (row_id,)).fetchone()["event_id"]

                source = db.execute(
                    "SELECT event_id FROM (" +
                    source_sql() +
                    ") ORDER BY event_id LIMIT 1 OFFSET ?",
                    [row_id - 1]
                ).fetchall()[0][0]

                if saved != source:
                    raise SystemExit(
                        "Source ordering changed. "
                        "Cannot safely resume."
                    )

        # ---------------------------------
        # Start a new build
        # ---------------------------------

        else:

            if STAGE_DIR.exists():
                raise SystemExit(
                    "An unfinished build already exists. "
                    "Use --resume instead."
                )

            if INDEX_DIR.exists() and not force:
                raise SystemExit(
                    "A working index already exists. "
                    "Use --force to replace it."
                )

            STAGE_DIR.mkdir(parents=True)

            meta = make_database(
                STAGE_DIR / "metadata.sqlite"
            )

            vectors = None

            if semantic:

                dimension = model.get_embedding_dimension()

                vectors = np.lib.format.open_memmap(
                    STAGE_DIR / "vectors.npy",
                    mode="w+",
                    dtype="float32",
                    shape=(target, dimension)
                )

            count = 0

        starting_count = count

        # Decide how many new records to process.
        stop_at = target

        if max_new > 0:
            stop_at = min(
                target,
                count + max_new
            )

        remaining = stop_at - count

        # ---------------------------------
        # Process new narrative batches
        # ---------------------------------

        if remaining > 0:

            print(
                f"Indexing {remaining:,} new narratives..."
            )

            query = (
                source_sql()
                + " ORDER BY event_id LIMIT ? OFFSET ?"
            )

            cursor = db.execute(
                query,
                [remaining, count]
            )

            while count < stop_at:

                batch_size = min(
                    BATCH_SIZE,
                    stop_at - count
                )

                rows = cursor.fetchmany(batch_size)

                if not rows:
                    raise RuntimeError(
                        "Source query ended before target count."
                    )

                batch = []
                texts = []

                for event_id, state, year, event_type, \
                        event, episode in rows:

                    narrative = make_text(
                        event, episode
                    )

                    row_id = count + len(batch) + 1

                    batch.append((
                        row_id,
                        event_id,
                        state,
                        year,
                        event_type,
                        narrative
                    ))

                    texts.append(
                        narrative[:2000]
                    )

                # Create vectors before saving rows.
                if semantic:

                    encoded = model.encode(
                        texts,
                        batch_size=16,
                        normalize_embeddings=True,
                        convert_to_numpy=True,
                        show_progress_bar=False
                    )

                    vectors[
                        count:count + len(batch)
                    ] = encoded

                    # Write vectors to disk first.
                    vectors.flush()

                # Save metadata and FTS rows together.
                meta.execute("BEGIN")

                try:

                    meta.executemany("""
                        INSERT INTO events
                        VALUES (?, ?, ?, ?, ?, ?)
                    """, batch)

                    meta.executemany("""
                        INSERT INTO events_fts(
                            rowid, narrative
                        )
                        VALUES (?, ?)
                    """, [
                        (row[0], row[5])
                        for row in batch
                    ])

                    meta.commit()

                except Exception:
                    meta.rollback()
                    raise

                count += len(batch)

                if (
                    count % 12800 == 0
                    or count == stop_at
                ):
                    print(
                        f"Saved {count:,}/{target:,} narratives",
                        flush=True
                    )

        meta.close()

        if vectors is not None:
            vectors.flush()
            del vectors

        # ---------------------------------
        # Save partial progress
        # ---------------------------------

        if count < target:

            print("\nPartial build saved.")
            print(
                f"New rows this run: "
                f"{count - starting_count:,}"
            )

            print(
                "Run the same --resume command "
                "to continue."
            )

            return

        # ---------------------------------
        # Finish the index
        # ---------------------------------

        config = {
            "count": count,
            "national_narrative_count": total,
            "semantic": semantic,
            "model": MODEL_NAME if semantic else None,
            "source_db": str(DB_PATH),
            "index_is_partial": count < total
        }

        (STAGE_DIR / "config.json").write_text(
            json.dumps(config, indent=2),
            encoding="utf-8"
        )

        if INDEX_DIR.exists():

            previous = DATA_DIR / "narrative_index_previous"

            if previous.exists():
                raise SystemExit(
                    "Previous index backup already exists. "
                    "Preserve it before finalizing."
                )

            INDEX_DIR.rename(previous)

            try:
                STAGE_DIR.rename(INDEX_DIR)

            except Exception:
                previous.rename(INDEX_DIR)
                raise

        else:
            STAGE_DIR.rename(INDEX_DIR)

        print("\nINDEX COMPLETE")
        print(f"Indexed narratives: {count:,}")
        print(f"Saved index: {INDEX_DIR}")


def search_narratives(query, k=5, mode="semantic"):
    """Search the completed local narrative index."""

    if not query or not query.strip():
        return {
            "status": "error",
            "error": "Search query is empty",
            "results": []
        }

    config_path = INDEX_DIR / "config.json"

    if not config_path.exists():
        return {
            "status": "error",
            "error": "Narrative index is missing",
            "results": []
        }

    cfg = json.loads(
        config_path.read_text(encoding="utf-8")
    )

    k = max(1, min(int(k), 20))

    with connect_sqlite(
        INDEX_DIR / "metadata.sqlite"
    ) as meta:

        # ---------------------------------
        # Keyword search
        # ---------------------------------

        if mode == "keyword":

            words = re.findall(
                r"[A-Za-z0-9]+",
                query
            )

            if not words:
                return {
                    "status": "error",
                    "error": "No searchable words",
                    "results": []
                }

            phrase = " OR ".join(
                '"' + word + '"'
                for word in words
            )

            rows = meta.execute("""
                SELECT
                    e.*,
                    bm25(events_fts) AS rank
                FROM events_fts
                JOIN events e
                    ON e.row_id = events_fts.rowid
                WHERE events_fts MATCH ?
                ORDER BY rank
                LIMIT ?
            """, (phrase, k)).fetchall()

            results = []

            for row in rows:
                results.append({
                    "event_id": row["event_id"],
                    "state": row["state"],
                    "year": row["year"],
                    "event_type": row["event_type"],
                    "score": round(
                        -row["rank"], 5
                    ),
                    "narrative": row["narrative"][:1200]
                })

        # ---------------------------------
        # Semantic search
        # ---------------------------------

        elif mode == "semantic":

            if not cfg["semantic"]:
                return {
                    "status": "error",
                    "error": "Index has no embeddings",
                    "results": []
                }

            model = get_model()

            query_vector = model.encode(
                [query],
                normalize_embeddings=True,
                convert_to_numpy=True,
                show_progress_bar=False
            )[0]

            vectors = np.load(
                INDEX_DIR / "vectors.npy",
                mmap_mode="r"
            )

            matches = []

            # Search vectors in smaller blocks.
            for start in range(
                0, len(vectors), 20000
            ):

                block = np.asarray(
                    vectors[start:start + 20000]
                )

                scores = block @ query_vector

                take = min(k, len(scores))

                indices = np.argpartition(
                    scores, -take
                )[-take:]

                matches.extend(
                    (
                        start + int(i) + 1,
                        float(scores[i])
                    )
                    for i in indices
                )

            matches.sort(
                key=lambda item: -item[1]
            )

            matches = matches[:k]

            results = []

            for row_id, score in matches:

                row = meta.execute("""
                    SELECT *
                    FROM events
                    WHERE row_id = ?
                """, (row_id,)).fetchone()

                if row is None:
                    continue

                results.append({
                    "event_id": row["event_id"],
                    "state": row["state"],
                    "year": row["year"],
                    "event_type": row["event_type"],
                    "score": round(score, 5),
                    "narrative": row["narrative"][:1200]
                })

        else:
            return {
                "status": "error",
                "error": "Mode must be keyword or semantic",
                "results": []
            }

    return {
        "status": "ok",
        "query": query,
        "mode": mode,
        "count": len(results),
        "index_rows": cfg["count"],
        "total_narratives": cfg["national_narrative_count"],
        "partial_index": cfg["index_is_partial"],
        "results": results
    }


def main():

    parser = argparse.ArgumentParser()

    sub = parser.add_subparsers(
        dest="command",
        required=True
    )

    builder = sub.add_parser("build")

    builder.add_argument(
        "--limit",
        type=int,
        default=5000
    )

    builder.add_argument(
        "--semantic",
        action="store_true"
    )

    builder.add_argument(
        "--resume",
        action="store_true"
    )

    builder.add_argument(
        "--force",
        action="store_true"
    )

    builder.add_argument(
        "--max-new",
        type=int,
        default=0
    )

    searcher = sub.add_parser("search")

    searcher.add_argument("query")

    searcher.add_argument(
        "--mode",
        choices=["keyword", "semantic"],
        default="semantic"
    )

    searcher.add_argument(
        "--k",
        type=int,
        default=5
    )

    args = parser.parse_args()

    if args.command == "build":

        build(
            limit=args.limit,
            semantic=args.semantic,
            resume=args.resume,
            max_new=args.max_new,
            force=args.force
        )

    else:

        result = search_narratives(
            args.query,
            args.k,
            args.mode
        )

        print(
            json.dumps(result, indent=2)
        )


if __name__ == "__main__":
    main()
