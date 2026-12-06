import pytest

from ai_service.chunking import (
    DEFAULT_CHUNK_CONFIG,
    ChunkConfig,
    chunk_segments,
    parse_chunk_config,
    parse_chunk_configs,
)
from ai_service.transcription import TranscriptSegment


def test_parse_chunk_config_reads_the_name_that_a_config_writes() -> None:
    assert parse_chunk_config("45s_overlap5s") == DEFAULT_CHUNK_CONFIG
    assert parse_chunk_config("22.5s_overlap0s") == ChunkConfig(22.5, 0.0)


@pytest.mark.parametrize("name", ["45s", "45s_overlap5", "45 s_overlap5s", "s_overlap5s", ""])
def test_parse_chunk_config_refuses_a_name_in_another_format(name: str) -> None:
    with pytest.raises(ValueError, match="like 45s_overlap5s"):
        parse_chunk_config(name)


def test_parse_chunk_config_refuses_a_second_spelling_of_the_same_config() -> None:
    with pytest.raises(ValueError, match="as 45s_overlap5s"):
        parse_chunk_config("45.0s_overlap5s")


def test_parse_chunk_config_refuses_an_overlap_as_long_as_the_target() -> None:
    with pytest.raises(ValueError, match="overlap_seconds"):
        parse_chunk_config("30s_overlap30s")


def test_parse_chunk_configs_reads_a_comma_separated_list() -> None:
    configs = parse_chunk_configs("30s_overlap5s, 60s_overlap5s,")

    assert [config.name for config in configs] == ["30s_overlap5s", "60s_overlap5s"]


def test_parse_chunk_configs_refuses_an_empty_list() -> None:
    with pytest.raises(ValueError, match="at least one"):
        parse_chunk_configs(" , ")


def evenly_spaced_segments(count: int, seconds_each: float = 10.0) -> list[TranscriptSegment]:
    return [
        TranscriptSegment(index * seconds_each, (index + 1) * seconds_each, f"s{index}")
        for index in range(count)
    ]


def chunk_texts(segments: list[TranscriptSegment], config: ChunkConfig) -> list[str]:
    return [chunk.text for chunk in chunk_segments(segments, config)]


def test_chunk_segments_returns_no_chunks_when_there_are_no_segments() -> None:
    assert chunk_segments([], DEFAULT_CHUNK_CONFIG) == []


def test_chunk_segments_keeps_a_short_lecture_in_one_chunk() -> None:
    chunks = chunk_segments(evenly_spaced_segments(3), DEFAULT_CHUNK_CONFIG)

    assert len(chunks) == 1
    assert chunks[0].text == "s0 s1 s2"
    assert (chunks[0].start_seconds, chunks[0].end_seconds) == (0.0, 30.0)
    assert chunks[0].chunk_index == 0


def test_chunk_segments_never_makes_a_chunk_longer_than_the_target() -> None:
    chunks = chunk_segments(evenly_spaced_segments(30, seconds_each=7.0), DEFAULT_CHUNK_CONFIG)

    assert len(chunks) > 1
    for chunk in chunks:
        assert chunk.end_seconds - chunk.start_seconds <= 45.0


def test_chunk_segments_never_splits_a_segment_and_covers_every_segment() -> None:
    segments = evenly_spaced_segments(30, seconds_each=7.0)

    chunks = chunk_segments(segments, DEFAULT_CHUNK_CONFIG)

    words_in_chunks = [word for chunk in chunks for word in chunk.text.split()]
    assert set(words_in_chunks) == {segment.text for segment in segments}
    assert [chunk.chunk_index for chunk in chunks] == list(range(len(chunks)))


def test_chunk_segments_keeps_a_segment_longer_than_the_target_as_its_own_chunk() -> None:
    segments = [
        TranscriptSegment(0.0, 10.0, "before"),
        TranscriptSegment(10.0, 70.0, "long"),
        TranscriptSegment(70.0, 80.0, "after"),
    ]

    chunks = chunk_segments(segments, DEFAULT_CHUNK_CONFIG)

    assert [chunk.text for chunk in chunks] == ["before", "long", "after"]
    assert (chunks[1].start_seconds, chunks[1].end_seconds) == (10.0, 70.0)


def test_chunk_segments_repeats_the_segments_in_the_last_overlap_seconds_in_the_next_chunk() -> (
    None
):
    segments = [
        TranscriptSegment(0.0, 10.0, "s0"),
        TranscriptSegment(10.0, 20.0, "s1"),
        TranscriptSegment(20.0, 30.0, "s2"),
        TranscriptSegment(30.0, 41.0, "s3"),
        TranscriptSegment(41.0, 45.0, "s4"),
        TranscriptSegment(45.0, 55.0, "s5"),
        TranscriptSegment(55.0, 65.0, "s6"),
        TranscriptSegment(65.0, 75.0, "s7"),
        TranscriptSegment(75.0, 85.0, "s8"),
        TranscriptSegment(85.0, 95.0, "s9"),
    ]

    chunks = chunk_segments(segments, DEFAULT_CHUNK_CONFIG)

    assert [chunk.text for chunk in chunks] == ["s0 s1 s2 s3 s4", "s4 s5 s6 s7 s8", "s9"]
    assert [(chunk.start_seconds, chunk.end_seconds) for chunk in chunks] == [
        (0.0, 45.0),
        (41.0, 85.0),
        (85.0, 95.0),
    ]


def test_chunk_segments_after_a_long_pause_does_not_make_a_chunk_of_only_repeated_segments() -> (
    None
):
    segments = [
        TranscriptSegment(0.0, 38.0, "s0"),
        TranscriptSegment(40.0, 44.0, "s1"),
        TranscriptSegment(100.0, 110.0, "s2"),
    ]

    assert chunk_texts(segments, DEFAULT_CHUNK_CONFIG) == ["s0 s1", "s2"]


def test_chunk_segments_without_overlap_puts_each_segment_in_exactly_one_chunk() -> None:
    segments = evenly_spaced_segments(20)

    texts = chunk_texts(segments, ChunkConfig(target_seconds=45.0, overlap_seconds=0.0))

    words = [word for text in texts for word in text.split()]
    assert words == [segment.text for segment in segments]


def test_chunk_segments_leaves_out_blank_and_zero_length_segments() -> None:
    segments = [
        TranscriptSegment(0.0, 5.0, "kept"),
        TranscriptSegment(5.0, 8.0, "   "),
        TranscriptSegment(8.0, 8.0, "no duration"),
        TranscriptSegment(9.0, 12.0, " also kept "),
    ]

    assert chunk_texts(segments, DEFAULT_CHUNK_CONFIG) == ["kept also kept"]


def test_chunk_segments_stores_romanized_text_for_keyword_search() -> None:
    segments = [TranscriptSegment(0.0, 5.0, "Semaphore एक counter है।")]

    chunk = chunk_segments(segments, DEFAULT_CHUNK_CONFIG)[0]

    assert chunk.text == "Semaphore एक counter है।"
    assert chunk.romanized_text == "Semaphore ek counter hai."


def test_chunk_config_name_describes_the_target_and_the_overlap() -> None:
    assert DEFAULT_CHUNK_CONFIG.name == "45s_overlap5s"
    assert ChunkConfig(target_seconds=22.5, overlap_seconds=0.0).name == "22.5s_overlap0s"


@pytest.mark.parametrize(
    ("target_seconds", "overlap_seconds"),
    [(0.0, 0.0), (45.0, 45.0), (45.0, -1.0)],
)
def test_chunk_segments_refuses_a_config_that_cannot_make_progress(
    target_seconds: float, overlap_seconds: float
) -> None:
    config = ChunkConfig(target_seconds=target_seconds, overlap_seconds=overlap_seconds)

    with pytest.raises(ValueError, match="seconds"):
        chunk_segments(evenly_spaced_segments(3), config)
