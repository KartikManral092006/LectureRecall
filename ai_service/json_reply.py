import json
import re
from typing import Any

CODE_FENCE_PATTERN = re.compile(r"^```(?:json)?\s*(.*?)\s*```$", re.DOTALL)


class ReplyFormatError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


def without_code_fence(text: str) -> str:
    stripped = text.strip()
    match = CODE_FENCE_PATTERN.match(stripped)
    return match.group(1) if match else stripped


def read_json_object(text: str) -> dict[str, Any]:
    try:
        document = json.loads(without_code_fence(text))
    except json.JSONDecodeError as error:
        raise ReplyFormatError([f"The reply is not valid JSON: {error.msg}."]) from error
    if not isinstance(document, dict):
        raise ReplyFormatError(["The reply must be one JSON object."])
    return document


def is_whole_number(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)
