import psycopg

from ai_service.romanize import romanize
from ai_service.transcription import TranscriptSegment

INSERT_SEGMENT_SQL = """
INSERT INTO transcript_segments
       (lecture_id, asr_model, segment_index, start_seconds, end_seconds, text, romanized_text)
VALUES (%s, %s, %s, %s, %s, %s, %s)
"""


def delete_segments(connection: psycopg.Connection, lecture_id: int, asr_model: str) -> None:
    connection.execute(
        "DELETE FROM transcript_segments WHERE lecture_id = %s AND asr_model = %s",
        [lecture_id, asr_model],
    )


def insert_segments(
    connection: psycopg.Connection,
    lecture_id: int,
    asr_model: str,
    segments: tuple[TranscriptSegment, ...] | list[TranscriptSegment],
    first_index: int,
) -> int:
    rows = [
        (
            lecture_id,
            asr_model,
            first_index + offset,
            segment.start_seconds,
            segment.end_seconds,
            segment.text,
            romanize(segment.text),
        )
        for offset, segment in enumerate(segments)
    ]
    with connection.cursor() as cursor:
        cursor.executemany(INSERT_SEGMENT_SQL, rows)
    return first_index + len(rows)
