import re
from collections.abc import Sequence
from dataclasses import dataclass

from ai_service.romanize import romanize
from ai_service.transcription import TranscriptSegment

CHUNK_CONFIG_NAME_PATTERN = re.compile(r"(?P<target>\d+(\.\d+)?)s_overlap(?P<overlap>\d+(\.\d+)?)s")


@dataclass(frozen=True)
class ChunkConfig:
    target_seconds: float
    overlap_seconds: float

    @property
    def name(self) -> str:
        return f"{self.target_seconds:g}s_overlap{self.overlap_seconds:g}s"


DEFAULT_CHUNK_CONFIG = ChunkConfig(target_seconds=45.0, overlap_seconds=5.0)


@dataclass(frozen=True)
class Chunk:
    chunk_index: int
    start_seconds: float
    end_seconds: float
    text: str
    romanized_text: str


def check_config(config: ChunkConfig) -> None:
    if config.target_seconds <= 0:
        raise ValueError("target_seconds must be more than 0")
    if not 0 <= config.overlap_seconds < config.target_seconds:
        raise ValueError("overlap_seconds must be at least 0 and less than target_seconds")


def parse_chunk_config(name: str) -> ChunkConfig:
    match = CHUNK_CONFIG_NAME_PATTERN.fullmatch(name)
    if match is None:
        raise ValueError(f"{name!r} is not a chunk configuration name like 45s_overlap5s")
    config = ChunkConfig(float(match["target"]), float(match["overlap"]))
    check_config(config)
    if config.name != name:
        raise ValueError(f"Write the chunk configuration {name!r} as {config.name}")
    return config


def parse_chunk_configs(names: str) -> list[ChunkConfig]:
    configs = [parse_chunk_config(name.strip()) for name in names.split(",") if name.strip()]
    if not configs:
        raise ValueError("Give at least one chunk configuration, for example 45s_overlap5s")
    return configs


def usable_segments(segments: Sequence[TranscriptSegment]) -> list[TranscriptSegment]:
    return [
        segment
        for segment in segments
        if segment.text.strip() and segment.end_seconds > segment.start_seconds
    ]


def last_index_that_fits(
    segments: list[TranscriptSegment], first_index: int, target_seconds: float
) -> int:
    chunk_start = segments[first_index].start_seconds
    last_index = first_index
    while (
        last_index + 1 < len(segments)
        and segments[last_index + 1].end_seconds - chunk_start <= target_seconds
    ):
        last_index += 1
    return last_index


def overlap_start_index(
    segments: list[TranscriptSegment], first_index: int, last_index: int, overlap_seconds: float
) -> int:
    overlap_begins_at = segments[last_index].end_seconds - overlap_seconds
    for index in range(first_index + 1, last_index + 1):
        if segments[index].start_seconds >= overlap_begins_at:
            return index
    return last_index + 1


def next_first_index(
    segments: list[TranscriptSegment], first_index: int, last_index: int, config: ChunkConfig
) -> int:
    candidate = overlap_start_index(segments, first_index, last_index, config.overlap_seconds)
    adds_new_segments = (
        last_index_that_fits(segments, candidate, config.target_seconds) > last_index
    )
    return candidate if adds_new_segments else last_index + 1


def make_chunk(segments: list[TranscriptSegment], chunk_index: int) -> Chunk:
    text = " ".join(segment.text.strip() for segment in segments)
    return Chunk(
        chunk_index=chunk_index,
        start_seconds=segments[0].start_seconds,
        end_seconds=max(segment.end_seconds for segment in segments),
        text=text,
        romanized_text=romanize(text),
    )


def chunk_segments(segments: Sequence[TranscriptSegment], config: ChunkConfig) -> list[Chunk]:
    check_config(config)
    usable = usable_segments(segments)
    chunks: list[Chunk] = []
    first_index = 0
    while first_index < len(usable):
        last_index = last_index_that_fits(usable, first_index, config.target_seconds)
        chunks.append(make_chunk(usable[first_index : last_index + 1], len(chunks)))
        if last_index == len(usable) - 1:
            break
        first_index = next_first_index(usable, first_index, last_index, config)
    return chunks
