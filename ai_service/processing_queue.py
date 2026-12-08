import urllib.request
from collections.abc import Callable
from functools import partial

from ai_service.job_context import leave_processing_queue_alone

QUEUE_REQUEST_TIMEOUT_SECONDS = 30.0


def clear_processing_queue(
    messages_url: str, open_url: Callable[..., object] = urllib.request.urlopen
) -> None:
    request = urllib.request.Request(messages_url, method="DELETE")
    response = open_url(request, timeout=QUEUE_REQUEST_TIMEOUT_SECONDS)
    response.close()


def processing_queue_clearer(messages_url: str | None) -> Callable[[], None]:
    if messages_url is None:
        return leave_processing_queue_alone
    return partial(clear_processing_queue, messages_url)
