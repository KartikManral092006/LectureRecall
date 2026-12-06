import psycopg

from ai_service.chunking import Chunk
from ai_service.embeddings import Vector, vector_literal
from ai_service.transcription import TranscriptSegment

INSERT_CHUNK_SQL = """
INSERT INTO chunks
       (lecture_id, chunk_config, chunk_index, start_seconds, end_seconds, text, romanized_text)
VALUES (%s, %s, %s, %s, %s, %s, %s)
RETURNING id
"""

INSERT_EMBEDDING_SQL = """
INSERT INTO chunk_embeddings (chunk_id, embedding_model, embedding)
VALUES (%s, %s, %s::vector)
"""


def load_segments(
    connection: psycopg.Connection, lecture_id: int, asr_model: str
) -> list[TranscriptSegment]:
    rows = connection.execute(
        """SELECT start_seconds, end_seconds, text FROM transcript_segments
            WHERE lecture_id = %s AND asr_model = %s
            ORDER BY segment_index""",
        [lecture_id, asr_model],
    ).fetchall()
    return [TranscriptSegment(start, end, text) for start, end, text in rows]


def insert_chunk(
    connection: psycopg.Connection, lecture_id: int, chunk_config: str, chunk: Chunk
) -> int:
    return connection.execute(
        INSERT_CHUNK_SQL,
        [
            lecture_id,
            chunk_config,
            chunk.chunk_index,
            chunk.start_seconds,
            chunk.end_seconds,
            chunk.text,
            chunk.romanized_text,
        ],
    ).fetchone()[0]


def replace_chunks(
    connection: psycopg.Connection,
    lecture_id: int,
    chunk_config: str,
    chunks: list[Chunk],
    vectors: list[Vector],
    embedding_model: str,
) -> None:
    connection.execute(
        "DELETE FROM chunks WHERE lecture_id = %s AND chunk_config = %s",
        [lecture_id, chunk_config],
    )
    for chunk, vector in zip(chunks, vectors, strict=True):
        chunk_id = insert_chunk(connection, lecture_id, chunk_config, chunk)
        connection.execute(
            INSERT_EMBEDDING_SQL, [chunk_id, embedding_model, vector_literal(vector)]
        )


def bump_course_index_version(connection: psycopg.Connection, lecture_id: int) -> None:
    connection.execute(
        """UPDATE courses SET index_version = index_version + 1
            WHERE id = (SELECT course_id FROM lectures WHERE id = %s)""",
        [lecture_id],
    )
