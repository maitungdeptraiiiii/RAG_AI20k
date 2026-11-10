from types import SimpleNamespace

import pytest
from openai import OpenAIError

from src.core.config import Settings
from src.core.errors import LLMError
from src.domain.ports import LLMClient
from src.generation.llm.openai_compat import BASE_URLS, OpenAICompatibleLLM, make_llm


class FakeClient:
    """Giả `OpenAI` client: trả một choice với `content` cho trước, ghi lại tham số gọi."""

    def __init__(
        self,
        content: str | None = "Trả lời [1]",
        error: Exception | None = None,
        finish_reason: str = "stop",
        tool_calls: list | None = None,
    ):
        self.content = content
        self.tool_calls = tool_calls
        self.finish_reason = finish_reason
        self.error = error
        self.calls: list[dict] = []
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        message = SimpleNamespace(content=self.content, tool_calls=self.tool_calls)
        return SimpleNamespace(
            choices=[SimpleNamespace(message=message, finish_reason=self.finish_reason)],
            model="provider/served-model",
            usage=SimpleNamespace(prompt_tokens=12, completion_tokens=3),
        )


def _llm(client: FakeClient) -> OpenAICompatibleLLM:
    return OpenAICompatibleLLM(
        api_key="test", model="test/model", base_url="https://example.test/v1", client=client
    )


def _settings(**kwargs) -> Settings:
    values = {"llm_provider": "openrouter", "llm_model": "test/model", "llm_api_key": "k"}
    return Settings(_env_file=None, **{**values, **kwargs})


def test_implements_llm_protocol():
    assert isinstance(_llm(FakeClient()), LLMClient)


def test_complete_returns_text_model_and_usage():
    client = FakeClient()
    resp = _llm(client).complete("prompt", temperature=0.2, max_tokens=50)
    assert resp.text == "Trả lời [1]"
    assert resp.model == "provider/served-model"
    assert (resp.input_tokens, resp.output_tokens) == (12, 3)
    call = client.calls[0]
    assert call["messages"] == [{"role": "user", "content": "prompt"}]
    assert (call["model"], call["temperature"], call["max_tokens"]) == ("test/model", 0.2, 50)


def test_sdk_error_becomes_llm_error():
    with pytest.raises(LLMError, match="test/model"):
        _llm(FakeClient(error=OpenAIError("boom"))).complete("prompt")


def test_empty_content_is_llm_error():
    with pytest.raises(LLMError, match="rỗng"):
        _llm(FakeClient(content=None)).complete("prompt")


@pytest.mark.parametrize(
    ("finish_reason", "message"), [("length", "max_tokens=1024"), ("content_filter", "filter")]
)
def test_truncated_or_filtered_output_is_llm_error(finish_reason, message):
    with pytest.raises(LLMError, match=message):
        _llm(FakeClient(finish_reason=finish_reason)).complete("prompt")


@pytest.mark.parametrize("provider", sorted(BASE_URLS))
def test_make_llm_uses_provider_base_url(provider):
    llm = make_llm(_settings(llm_provider=provider))
    assert str(llm._client.base_url).rstrip("/") == BASE_URLS[provider].rstrip("/")
    assert llm.model == "test/model"


@pytest.mark.parametrize(
    ("override", "message"),
    [
        ({"llm_provider": ""}, "LLM_PROVIDER"),
        ({"llm_provider": "anthropic"}, "LLM_PROVIDER"),
        ({"llm_model": ""}, "LLM_MODEL"),
        ({"llm_api_key": None}, "LLM_API_KEY"),
        ({"llm_api_key": ""}, "LLM_API_KEY"),
    ],
)
def test_make_llm_requires_config(override, message):
    with pytest.raises(LLMError, match=message):
        make_llm(_settings(**override))


def test_describe_image_sends_png_and_returns_text():
    client = FakeClient(content='{"description_vi": "Hình"}')
    result = _llm(client).describe_image("mô tả", b"png", {"type": "object"})
    assert result == '{"description_vi": "Hình"}'
    call = client.calls[0]
    text, image = call["messages"][0]["content"]
    assert text == {"type": "text", "text": "mô tả"}
    assert image["image_url"]["url"] == "data:image/png;base64,cG5n"
    assert call["response_format"]["json_schema"]["strict"] is True


def test_describe_image_wraps_api_error():
    with pytest.raises(LLMError, match="gọi VLM thất bại"):
        _llm(FakeClient(error=OpenAIError("boom"))).describe_image("p", b"x", {})


def test_chat_returns_tool_calls_without_text():
    call = SimpleNamespace(
        id="c1", function=SimpleNamespace(name="search_docs", arguments='{"query": "lốp"}')
    )
    client = FakeClient(content=None, finish_reason="tool_calls", tool_calls=[call])
    turn = _llm(client).chat([{"role": "user", "content": "q"}], tools=[{"type": "function"}])
    assert turn.text is None
    assert [(c.id, c.name, c.arguments) for c in turn.tool_calls] == [
        ("c1", "search_docs", '{"query": "lốp"}')
    ]
    assert (turn.input_tokens, turn.output_tokens) == (12, 3)
    assert client.calls[0]["tool_choice"] == "auto"
    assert client.calls[0]["temperature"] == 0.0


def test_chat_final_text_and_truncation_error():
    client = FakeClient(content="Trả lời [1]")
    turn = _llm(client).chat([], tools=[], tool_choice="none")
    assert (turn.text, turn.tool_calls) == ("Trả lời [1]", [])
    assert client.calls[0]["tool_choice"] == "none"
    with pytest.raises(LLMError, match="max_tokens"):
        _llm(FakeClient(finish_reason="length")).chat([], tools=[])


def test_tool_only_turn_accepts_empty_text_and_keeps_call_id():
    client = FakeClient()
    options = []
    client.with_options = lambda **kwargs: options.append(kwargs) or client

    def create(**kwargs):
        client.calls.append(kwargs)
        return SimpleNamespace(
            choices=[
                SimpleNamespace(
                    finish_reason="tool_calls",
                    message=SimpleNamespace(
                        content=None,
                        tool_calls=[
                            SimpleNamespace(
                                id="call-1",
                                function=SimpleNamespace(
                                    name="list_vehicles",
                                    arguments='{"group":"SUV"}',
                                ),
                            )
                        ],
                    ),
                )
            ],
            model="served",
            usage=None,
        )

    client.chat.completions.create = create
    result = _llm(client).complete_with_tools([], [{"type": "function"}], timeout=2)
    assert result.text is None and result.tool_calls[0].id == "call-1"
    assert options == [{"timeout": 2, "max_retries": 0}]
    assert client.calls[0]["tool_choice"] == "auto"
