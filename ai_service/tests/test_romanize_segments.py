import psycopg

from ai_service.romanize_segments import romanize_saved_segments
from ai_service.tests.fakes import create_course, create_lecture
from ai_service.transcript_store import insert_segments
from ai_service.transcription import TranscriptSegment


def romanized_texts(connection: psycopg.Connection, lecture_id: int) -> list[str | None]:
    rows = connection.execute(
        """SELECT romanized_text FROM transcript_segments
            WHERE lecture_id = %s ORDER BY segment_index""",
        [lecture_id],
    ).fetchall()
    return [row[0] for row in rows]


def insert_raw_segment(
    connection: psycopg.Connection, lecture_id: int, index: int, text: str
) -> None:
    connection.execute(
        """INSERT INTO transcript_segments
               (lecture_id, asr_model, segment_index, start_seconds, end_seconds, text)
           VALUES (%s, 'fake-small', %s, %s, %s, %s)""",
        [lecture_id, index, index * 10.0, index * 10.0 + 5.0, text],
    )


def test_insert_segments_saves_the_romanized_text_with_each_segment(
    connection: psycopg.Connection,
) -> None:
    lecture_id = create_lecture(connection, create_course(connection))
    segments = [TranscriptSegment(0.0, 4.0, "सेमाफोर एक काउंटर है।")]

    insert_segments(connection, lecture_id, "fake-small", segments, 0)

    assert romanized_texts(connection, lecture_id) == ["semaphor ek kauntar hai."]


def test_romanize_saved_segments_fills_only_missing_romanized_text(
    connection: psycopg.Connection,
) -> None:
    lecture_id = create_lecture(connection, create_course(connection))
    insert_raw_segment(connection, lecture_id, 0, "ठीक है")
    insert_raw_segment(connection, lecture_id, 1, "Deadlock again")
    connection.execute(
        "UPDATE transcript_segments SET romanized_text = 'kept' WHERE segment_index = 1"
    )

    updated = romanize_saved_segments(connection, recompute_all=False, batch_size=1)

    assert updated == 1
    assert romanized_texts(connection, lecture_id) == ["thik hai", "kept"]


def test_romanize_saved_segments_recomputes_every_segment_when_asked(
    connection: psycopg.Connection,
) -> None:
    lecture_id = create_lecture(connection, create_course(connection))
    for index in range(3):
        insert_raw_segment(connection, lecture_id, index, "मैं")
    connection.execute("UPDATE transcript_segments SET romanized_text = 'old rules'")

    updated = romanize_saved_segments(connection, recompute_all=True, batch_size=2)

    assert updated == 3
    assert romanized_texts(connection, lecture_id) == ["main", "main", "main"]
