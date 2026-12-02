"""Gemini provider: provider choice and JSON handling, with a fake client
(no network, no API key needed)."""
import json

import pytest

from ai import assistant
from ai.llm import AIProviderError, GeminiProvider
from ai import service


class FakeModels:
    def __init__(self, reply):
        self.reply = reply
        self.calls = []

    def generate_content(self, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if isinstance(self.reply, Exception):
            raise self.reply
        return type("Resp", (), {"text": self.reply})()


class FakeClient:
    def __init__(self, reply):
        self.models = FakeModels(reply)


def provider(reply):
    return GeminiProvider("key", "gemini-2.5-flash", client=FakeClient(reply))


# --- provider choice --------------------------------------------------------
def test_no_key_means_rules(monkeypatch):
    monkeypatch.setattr(service, "_settings", lambda: ({}, 0.5))
    assert service.get_llm_provider() is None


def test_key_without_sdk_falls_back_to_rules(monkeypatch):
    def broken(*args, **kwargs):
        raise AIProviderError("The 'google-genai' package is not installed.")
    monkeypatch.setattr(service, "_settings", lambda: ({"GEMINI_API_KEY": "g"}, 0.5))
    monkeypatch.setattr(service, "GeminiProvider", broken)
    assert service.get_llm_provider() is None


def test_key_gives_gemini_with_default_model(monkeypatch):
    made = {}
    monkeypatch.setattr(service, "_settings", lambda: ({"GEMINI_API_KEY": "g"}, 0.5))
    monkeypatch.setattr(service, "GeminiProvider", lambda key, model: made.update(key=key, model=model) or "p")
    assert service.get_llm_provider() == "p"
    assert made == {"key": "g", "model": "gemini-2.5-flash"}


# --- JSON handling ----------------------------------------------------------
def test_classify_parses_json():
    p = provider('{"type": "other", "confidence": 0.3}')
    assert p.classify("some text") == {"type": "other", "confidence": 0.3}
    call = p.client.models.calls[0]
    assert call["model"] == "gemini-2.5-flash"
    assert call["config"]["response_mime_type"] == "application/json"


def test_markdown_fences_are_stripped():
    p = provider('```json\n{"bullets": ["a", "b"]}\n```')
    assert p.summarize("text") == ["a", "b"]


@pytest.mark.parametrize("reply", ["not json", "", RuntimeError("429 RESOURCE_EXHAUSTED")])
def test_bad_answers_raise_provider_error(reply):
    with pytest.raises(AIProviderError):
        provider(reply).classify("text")


# --- US7 end to end with the fake Gemini -------------------------------------
ENTRIES = [{
    "code": "FAQ-ACAD-LEAVE", "question": "How do I take academic leave?",
    "answer": "Write an application to the Dean's Office and attach a medical certificate.",
    "category": "academic", "keywords": ["academic leave"],
    "documents": ["Application", "Medical certificate"], "steps": ["Write the application"],
}]


def test_assistant_uses_gemini_answer(monkeypatch):
    reply = json.dumps({"in_scope": True, "sources": ["FAQ-ACAD-LEAVE"],
                        "answer": "Подайте заявление в деканат и приложите медицинскую справку."})
    monkeypatch.setattr(assistant.service, "get_llm_provider", lambda: provider(reply))
    res = assistant.answer("Как взять академический отпуск?", ENTRIES)
    assert res["method"] == "llm" and res["sources"] == ["FAQ-ACAD-LEAVE"]
    assert "деканат" in res["answer"]


def test_assistant_falls_back_to_rules_when_gemini_invents_a_source(monkeypatch):
    reply = json.dumps({"in_scope": True, "sources": ["FAQ-MADE-UP"], "answer": "Go to room 404."})
    monkeypatch.setattr(assistant.service, "get_llm_provider", lambda: provider(reply))
    res = assistant.answer("How do I take academic leave?", ENTRIES)
    assert res["method"] == "rules" and res["sources"] == ["FAQ-ACAD-LEAVE"]
