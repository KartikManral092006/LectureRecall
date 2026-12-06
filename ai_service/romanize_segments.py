import argparse
import os
import sys

import psycopg

from ai_service.romanize import romanize
from ai_service.settings import read_required_setting

BATCH_SIZE = 500

SELECT_UNROMANIZED_SQL = """
SELECT id, text FROM transcript_segments
 WHERE id > %s AND romanized_text IS NULL
 ORDER BY id
 LIMIT %s
"""

SELECT_ALL_SQL = """
SELECT id, text FROM transcript_segments
 WHERE id > %s
 ORDER BY id
 LIMIT %s
"""

UPDATE_ROMANIZED_SQL = "UPDATE transcript_segments SET romanized_text = %s WHERE id = %s"


def romanize_saved_segments(
    connection: psycopg.Connection, recompute_all: bool, batch_size: int = BATCH_SIZE
) -> int:
    select_sql = SELECT_ALL_SQL if recompute_all else SELECT_UNROMANIZED_SQL
    last_id = 0
    updated = 0
    while True:
        rows = connection.execute(select_sql, [last_id, batch_size]).fetchall()
        if not rows:
            return updated
        updates = [(romanize(text), segment_id) for segment_id, text in rows]
        with connection.transaction(), connection.cursor() as cursor:
            cursor.executemany(UPDATE_ROMANIZED_SQL, updates)
        updated += len(rows)
        last_id = rows[-1][0]


def main(arguments: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m ai_service.romanize_segments",
        description="Fill transcript_segments.romanized_text for segments saved without it.",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        help="recompute every segment, for example after the romanization rules changed",
    )
    options = parser.parse_args(arguments)
    database_url = read_required_setting(os.environ, "DATABASE_URL")
    with psycopg.connect(database_url, autocommit=True) as connection:
        updated = romanize_saved_segments(connection, recompute_all=options.all)
    print(f"Romanized {updated} transcript segments.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
