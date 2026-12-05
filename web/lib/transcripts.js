export async function listTranscriptSegments(database, lectureId, asrModel) {
  const result = await database.query(
    `SELECT segment_index, start_seconds, end_seconds, text
       FROM transcript_segments
      WHERE lecture_id = $1 AND asr_model = $2
      ORDER BY segment_index`,
    [lectureId, asrModel],
  );
  return result.rows.map((row) => ({
    index: row.segment_index,
    startSeconds: row.start_seconds,
    endSeconds: row.end_seconds,
    text: row.text,
  }));
}
