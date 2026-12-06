from collections.abc import Mapping
from dataclasses import dataclass

from ai_service.settings import LLMSettings, SettingsError, read_llm_settings, read_required_setting
from eval.retrieval.run import EvaluationSettings, read_evaluation_settings

NO_LLM_KEY_MESSAGE = (
    "LLM_API_KEY is not set. The answer evaluation calls the LLM, which sends lecture excerpts "
    "to the provider, so set it only if docs/permissions.md allows that."
)


@dataclass(frozen=True)
class AnswerEvaluationSettings:
    retrieval: EvaluationSettings
    llm: LLMSettings


def read_required_llm_settings(environment: Mapping[str, str]) -> LLMSettings:
    llm = read_llm_settings(environment)
    if llm is None:
        raise SettingsError(NO_LLM_KEY_MESSAGE)
    return llm


def read_answer_evaluation_settings(environment: Mapping[str, str]) -> AnswerEvaluationSettings:
    return AnswerEvaluationSettings(
        retrieval=read_evaluation_settings(environment),
        llm=read_required_llm_settings(environment),
    )


def read_judge_model(environment: Mapping[str, str]) -> str:
    return read_required_setting(environment, "JUDGE_MODEL")
