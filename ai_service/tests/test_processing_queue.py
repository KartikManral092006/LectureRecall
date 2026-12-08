import urllib.request

from ai_service.job_context import leave_processing_queue_alone
from ai_service.processing_queue import clear_processing_queue, processing_queue_clearer

MESSAGES_URL = "https://account.queue.core.windows.net/lecture-processing/messages?sv=1&sig=abc"


class FakeResponse:
    def __init__(self) -> None:
        self.closed = False

    def close(self) -> None:
        self.closed = True


class RecordingOpener:
    def __init__(self) -> None:
        self.requests: list[tuple[urllib.request.Request, float]] = []
        self.response = FakeResponse()

    def __call__(self, request: urllib.request.Request, timeout: float) -> FakeResponse:
        self.requests.append((request, timeout))
        return self.response


def test_clear_processing_queue_sends_one_delete_to_the_messages_address() -> None:
    opener = RecordingOpener()

    clear_processing_queue(MESSAGES_URL, open_url=opener)

    request, timeout = opener.requests[0]
    assert len(opener.requests) == 1
    assert request.get_method() == "DELETE"
    assert request.full_url == MESSAGES_URL
    assert timeout == 30.0
    assert opener.response.closed


def test_processing_queue_clearer_leaves_the_queue_alone_when_no_address_is_set() -> None:
    assert processing_queue_clearer(None) is leave_processing_queue_alone


def test_processing_queue_clearer_clears_the_given_address_when_one_is_set() -> None:
    clearer = processing_queue_clearer(MESSAGES_URL)

    assert clearer.func is clear_processing_queue
    assert clearer.args == (MESSAGES_URL,)
