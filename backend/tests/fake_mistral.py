"""Replies of a fake Mistral API, for tests that keep the SDK real and cut the network.

The `mistral` fixture replaces the HTTP transport with a mock. A test queues these
replies on it, then reads back what the SDK really sent.
"""

import json
from unittest.mock import AsyncMock

import httpx2


def completion(message: dict, finish: str) -> httpx2.Response:
    """Wrap one assistant message in a chat completion.

    Args:
        message: Assistant message, with content or tool calls.
        finish: Reason the model stopped, as reported by the API.

    Returns:
        A successful response that reports 100 input and 10 output tokens.
    """
    return httpx2.Response(
        200,
        json={
            "id": "test-completion",
            "model": "mistral-medium-2604",
            "object": "chat.completion",
            "created": 1,
            "usage": {"prompt_tokens": 100, "completion_tokens": 10},
            "choices": [{"index": 0, "finish_reason": finish, "message": message}],
        },
    )


def calls(*requested: tuple[str, object]) -> httpx2.Response:
    """Build a reply in which the model asks for tools instead of answering.

    Args:
        *requested: Tool name and arguments of each call. A string is sent as is.

    Returns:
        A completion that stops on its tool calls, numbered call0, call1 and so on.
    """
    tool_calls = [
        {
            "id": f"call{index}",
            "type": "function",
            "function": {
                "name": name,
                "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments),
            },
        }
        for index, (name, arguments) in enumerate(requested)
    ]
    return completion({"role": "assistant", "content": "", "tool_calls": tool_calls}, "tool_calls")


def text(answer: str | dict, finish: str = "stop") -> httpx2.Response:
    """Build a reply in which the model answers.

    Args:
        answer: Final text, or the object of a structured output.
        finish: Reason the model stopped, as reported by the API.

    Returns:
        A completion carrying that answer.
    """
    content = json.dumps(answer) if isinstance(answer, dict) else answer
    return completion({"role": "assistant", "content": content}, finish)


def sent(mistral: AsyncMock, index: int = -1) -> dict:
    """Read the JSON body of one request built by the SDK.

    Args:
        mistral: Mock transport called by the SDK.
        index: Position of the request, the last one by default.

    Returns:
        The decoded request body.
    """
    return json.loads(mistral.call_args_list[index].args[0].content)


def tool_results(mistral: AsyncMock, index: int = -1) -> list[dict]:
    """Read what the tools returned to the model in one request.

    Args:
        mistral: Mock transport called by the SDK.
        index: Position of the request, the last one by default.

    Returns:
        The decoded content of each tool message, in order.
    """
    return [
        json.loads(m["content"]) for m in sent(mistral, index)["messages"] if m["role"] == "tool"
    ]
