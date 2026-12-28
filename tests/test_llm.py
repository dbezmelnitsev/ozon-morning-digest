"""Запрос к LLM без сети: проверяю выбор модели и повтор, если имя модели устарело."""
from unittest import mock

import digest.llm as L


class Resp:
    def __init__(self, code, data=None, text=""):
        self.status_code, self._data, self.text = code, data, text

    def json(self):
        return self._data


CFG = {"temperature": 0.2, "max_tokens": 100, "base_url": "https://api.example.com/v1", "model": "old-model"}


def test_outdated_model_is_replaced_automatically(monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "test")
    monkeypatch.delenv("LLM_MODEL", raising=False)
    monkeypatch.delenv("LLM_BASE_URL", raising=False)
    sent = []

    def post(url, headers, json, timeout):
        sent.append(json["model"])
        if json["model"] == "old-model":
            return Resp(404, text="model not found")
        return Resp(200, {"choices": [{"message": {"content": "сводка"}}], "usage": {"total_tokens": 10}})

    def get(url, headers, timeout):
        return Resp(200, {"data": [{"id": "big-pro"}, {"id": "fast-flash"}, {"id": "fast-flash-image"}]})

    with mock.patch.object(L.requests, "post", post), mock.patch.object(L.requests, "get", get):
        text, usage = L.call_llm([{"role": "user", "content": "x"}], CFG)
    assert text == "сводка"
    assert sent == ["old-model", "fast-flash"]
    assert usage["model"] == "fast-flash"


def test_missing_key_is_clear_error(monkeypatch):
    monkeypatch.delenv("LLM_API_KEY", raising=False)
    try:
        L.call_llm([], CFG)
    except L.LLMError as e:
        assert "LLM_API_KEY" in str(e)
    else:
        raise AssertionError("ожидалась ошибка")
