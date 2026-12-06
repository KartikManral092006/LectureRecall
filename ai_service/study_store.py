import psycopg

from ai_service.notes_prompt import NoteDraft
from ai_service.quiz_prompt import QuizDraft
from ai_service.search import ChunkDetails

LECTURE_CHUNKS_SQL = """
SELECT chunks.id, chunks.lecture_id, lectures.number, lectures.title,
       chunks.start_seconds, chunks.end_seconds, chunks.text
  FROM chunks
  JOIN lectures ON lectures.id = chunks.lecture_id
 WHERE chunks.lecture_id = %s AND chunks.chunk_config = %s
 ORDER BY chunks.chunk_index
"""


def load_lecture_chunks(
    connection: psycopg.Connection, lecture_id: int, chunk_config: str
) -> list[ChunkDetails]:
    rows = connection.execute(LECTURE_CHUNKS_SQL, [lecture_id, chunk_config]).fetchall()
    return [ChunkDetails(*row) for row in rows]


def load_chunks_for_generation(
    connection: psycopg.Connection, lecture_id: int, chunk_config: str
) -> list[ChunkDetails]:
    chunks = load_lecture_chunks(connection, lecture_id, chunk_config)
    if not chunks:
        raise ValueError(
            f"Lecture {lecture_id} has no {chunk_config} chunks yet. It must be searchable "
            "before notes or a quiz can be generated."
        )
    return chunks


def delete_note_drafts(connection: psycopg.Connection, lecture_id: int) -> None:
    connection.execute(
        "DELETE FROM note_items WHERE lecture_id = %s AND status = 'draft'", [lecture_id]
    )


def next_note_position(connection: psycopg.Connection, lecture_id: int) -> int:
    return connection.execute(
        "SELECT coalesce(max(position) + 1, 0) FROM note_items WHERE lecture_id = %s",
        [lecture_id],
    ).fetchone()[0]


def insert_note_drafts(
    connection: psycopg.Connection, lecture_id: int, drafts: list[NoteDraft]
) -> None:
    position = next_note_position(connection, lecture_id)
    for offset, draft in enumerate(drafts):
        connection.execute(
            """INSERT INTO note_items (lecture_id, position, heading, point, chunk_id,
                                       start_seconds)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            [
                lecture_id,
                position + offset,
                draft.heading,
                draft.point,
                draft.chunk.chunk_id,
                draft.chunk.start_seconds,
            ],
        )


def delete_quiz_drafts(connection: psycopg.Connection, lecture_id: int) -> None:
    connection.execute(
        "DELETE FROM quiz_questions WHERE lecture_id = %s AND status = 'draft'", [lecture_id]
    )


def next_quiz_position(connection: psycopg.Connection, lecture_id: int) -> int:
    return connection.execute(
        "SELECT coalesce(max(position) + 1, 0) FROM quiz_questions WHERE lecture_id = %s",
        [lecture_id],
    ).fetchone()[0]


def insert_quiz_drafts(
    connection: psycopg.Connection, lecture_id: int, drafts: list[QuizDraft]
) -> None:
    position = next_quiz_position(connection, lecture_id)
    for offset, draft in enumerate(drafts):
        connection.execute(
            """INSERT INTO quiz_questions (lecture_id, position, question, options,
                                           correct_option, explanation, chunk_id, start_seconds)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
            [
                lecture_id,
                position + offset,
                draft.question,
                list(draft.options),
                draft.correct_option,
                draft.explanation,
                draft.chunk.chunk_id,
                draft.chunk.start_seconds,
            ],
        )
