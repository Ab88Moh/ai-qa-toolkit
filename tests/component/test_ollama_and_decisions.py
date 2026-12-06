"""Component tests: Ollama client (HTTP stubbed) and remaining decision paths."""

import httpx
import pytest

from aiqa import decisions as D
from aiqa.llm.base import LLMError
from aiqa.llm.ollama import OllamaLLM
from aiqa.schemas import Requirement, Source, TestCase
from aiqa.state import RunState


class Resp:
    def __init__(self, data):
        self.data = data

    def raise_for_status(self):
        pass

    def json(self):
        return self.data


def test_ollama_json_mode_and_tokens(monkeypatch):
    sent = {}

    def post(url, json, timeout):
        sent.update(url=url, body=json)
        return Resp({"message": {"content": '{"stories": []}'}, "prompt_eval_count": 12, "eval_count": 3})

    monkeypatch.setattr(httpx, "post", post)
    llm = OllamaLLM("qwen2.5:7b", "http://ollama:11434/")
    assert llm.complete_json("extract.stories", {"section_text": "x"}) == {"stories": []}
    assert sent["url"] == "http://ollama:11434/api/chat" and sent["body"]["format"] == "json"
    assert sent["body"]["messages"][0]["role"] == "system" and llm.usage.tokens == 15


def test_ollama_unreachable(monkeypatch):
    def post(*a, **k):
        raise httpx.ConnectError("refused")

    monkeypatch.setattr(httpx, "post", post)
    with pytest.raises(LLMError, match="not reachable"):
        OllamaLLM("m").complete_json("x", {})


def state():
    r = Requirement(id="REQ-001", title="t", goal="g", acceptance_criteria=["c"], source=Source(file="f"))
    cases = [
        TestCase(
            id=f"TC-{i}",
            req_id="REQ-001",
            technique="atdd",
            title="t",
            expected_result="e",
            status=st,
            judge_score=5,
        )
        for i, st in enumerate(["proposed", "suspect"])
    ]
    return RunState(requirements=[r], cases=cases, designed_ids=["REQ-001"], approved_ids=["REQ-001"])


def test_new_round_and_edit_and_reject():
    s = state()
    D.gate2_action(s, "TC-0", "edit", {"expected_result": "better"})
    assert s.cases[0].status == "edited" and s.cases[0].expected_result == "better"
    with pytest.raises(D.DecisionError):
        D.gate2_action(s, "TC-0", "destroy")
    s.cases[0].status = "proposed"
    D.request_new_round(s, "REQ-001")
    assert s.cases[0].status == "rejected" and s.designed_ids == [] and s.gate2 is None


def test_approve_changes_with_editorial_override_and_exclude():
    s = state()
    D.approve_changes(s, editorial_overrides={"REQ-001": "only a typo"})
    assert s.change_approved and s.cases[1].status == "kept"
    D.exclude_story(s, "REQ-001", "out of scope")
    assert s.req("REQ-001").status == "excluded" and s.active_reqs() == []
    with pytest.raises(D.DecisionError):
        D.gate1_action(s, "REQ-001", "unknown")


def test_send_back_to_gate1():
    s = state()
    s.report, s.gate1_decided, s.gate2_decided = {"summary": {"text": ""}}, True, True
    D.sign_off(s, False, "requirements unclear", send_back="gate1")
    assert s.report is None and not s.gate1_decided and not s.gate2_decided
