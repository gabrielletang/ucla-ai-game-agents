"""Offline checks of the optional trained-Refiner boundary, without model downloads."""

import json

import httpx
import pytest

from altruagent import TERMINATE_MESSAGING, GameState, SendMessage
from agent.werewolf import refiner as mod
from agent.werewolf import player as player_mod
from agent.werewolf.player import WerewolfPlayer


@pytest.fixture(autouse=True)
def isolated_env(monkeypatch):
    monkeypatch.setenv("STACKELBERG_REFINER_MODE", "off")


@pytest.fixture
def upstream_template(tmp_path, monkeypatch):
    path = tmp_path / "werewolf_prompts.py"
    # Loading the upstream template must not execute any Python from the file.
    path.write_text(
        'raise RuntimeError("must not be executed")\n'
        'refine_prompt = "{game_rules} {player_name} {player_role} " \\\n'
        '"{game_state} {dialog_history} {base_utterance}"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(mod, "UPSTREAM_PROMPTS", path)
    mod.upstream_refine_prompt.cache_clear()
    yield path
    mod.upstream_refine_prompt.cache_clear()


@pytest.mark.parametrize("raw,expected", [
    ("Analysis: PRIVATE PLAN\nResponse: Ask P4 to explain the vote.", "Ask P4 to explain the vote."),
    ("```\nAnalysis: PRIVATE PLAN\nResponse: Vote P4.\n```", "Vote P4."),
    ("<think>PRIVATE PLAN</think>\nResponse: Explain your vote.", "Explain your vote."),
    ("<analysis>PRIVATE PLAN</analysis><response>Check the vote history.</response>", "Check the vote history."),
    ("Analysis: PRIVATE PLAN\n<response>Vote P4.</response>\nAnalysis: MORE PRIVATE", "Vote P4."),
])
def test_only_explicit_public_response_is_emitted(raw, expected):
    assert mod.extract_public_response(raw) == expected


@pytest.mark.parametrize("raw", [
    "PRIVATE PLAN without response",
    "Analysis: the wolf should say Response: Vote P4.",
    "Response: Public.\nAnalysis: PRIVATE PLAN",
    "Response: Vote P4.\n**Analysis:** PRIVATE PLAN",
    "Response: Vote P4.\n**Analysis**: PRIVATE PLAN",
    "Response: Vote P4.\n### Reasoning\nPRIVATE PLAN",
    "Response: Vote P4.\n> __Thinking__: PRIVATE PLAN",
    "Response: Vote P4.\n- **Thoughts:** PRIVATE PLAN",
    "Response: Vote P4.\n## Private reasoning\nPRIVATE PLAN",
    "<response>Vote P4.\n### Reasoning\nPRIVATE PLAN</response>",
    "Response: First.\nResponse: Second.",
    "<think>PRIVATE PLAN\nResponse: leak",
    "<response>Public but unfinished",
    "<response>First.</response><response>Second.</response>",
    "Response: <thinking>PRIVATE</thinking>",
    "Response:",
    None,
])
def test_ambiguous_or_unmarked_output_is_rejected(raw):
    with pytest.raises(ValueError):
        mod.extract_public_response(raw)


def refine_call(refiner, **overrides):
    return refiner.refine("Original public draft.", player_name="Player0",
                          public_state={"day": 1}, public_messages=[],
                          max_words=45, max_chars=300, **overrides)


def test_endpoint_uses_trained_model_config_and_extracts_only_content(upstream_template):
    requests = []

    def respond(request):
        requests.append(request)
        return httpx.Response(200, json={"choices": [{"message": {
            "content": "Analysis: PRIVATE\nResponse: " + "public " * 80,
            "reasoning_content": "DO NOT SEND THIS",
        }}]})

    refiner = mod.StackelbergRefiner(
        mod.RefinerConfig("http://localhost:8123/v1", "werewolf-trained-lora", "endpoint-key"),
        transport=httpx.MockTransport(respond), log=lambda _: None,
    )
    output = refine_call(refiner)
    assert len(output.split()) <= 45 and len(output) <= 300
    assert "PRIVATE" not in output and "DO NOT SEND" not in output
    request = requests[0]
    body = json.loads(request.content)
    assert str(request.url) == "http://localhost:8123/v1/chat/completions"
    assert body["model"] == "werewolf-trained-lora"
    assert request.headers["Authorization"] == "Bearer endpoint-key"
    assert "Original public draft." in body["messages"][1]["content"]
    assert "undisclosed" in body["messages"][1]["content"]


@pytest.mark.parametrize("failure", ["timeout", "http_error", "invalid_output", "empty_choices", "markdown_analysis"])
def test_endpoint_failure_retains_original_draft_without_logging_secrets(upstream_template, failure):
    logs = []

    def respond(request):
        if failure == "timeout":
            raise httpx.ReadTimeout("SECRET TOKEN / PRIVATE ANALYSIS", request=request)
        if failure == "http_error":
            return httpx.Response(500, text="SECRET TOKEN")
        if failure == "markdown_analysis":
            return httpx.Response(200, json={"choices": [{"message": {
                "content": "Response: Vote P4.\n**Analysis:** PRIVATE ANALYSIS",
            }}]})
        return httpx.Response(200, json={"choices": [] if failure == "empty_choices" else [
            {"message": {"content": "PRIVATE ANALYSIS only"}}]})

    refiner = mod.StackelbergRefiner(mod.RefinerConfig("http://localhost/v1", "trained-lora"),
                                    transport=httpx.MockTransport(respond), log=logs.append)
    assert refine_call(refiner) == "Original public draft."
    assert logs and not any("SECRET" in line or "PRIVATE" in line for line in logs)


def test_no_request_when_discussion_clock_is_nearly_expired(upstream_template):
    refiner = mod.StackelbergRefiner(
        mod.RefinerConfig("http://localhost/v1", "trained-lora"),
        transport=httpx.MockTransport(lambda _: pytest.fail("must not call endpoint")),
    )
    assert refine_call(refiner, time_left=1.5) == "Original public draft."


def test_missing_submodule_retains_draft(tmp_path, monkeypatch):
    monkeypatch.setattr(mod, "UPSTREAM_PROMPTS", tmp_path / "missing.py")
    mod.upstream_refine_prompt.cache_clear()
    refiner = mod.StackelbergRefiner(
        mod.RefinerConfig("http://localhost/v1", "trained-lora"),
        transport=httpx.MockTransport(lambda _: pytest.fail("must not call endpoint")), log=lambda _: None,
    )
    assert refine_call(refiner) == "Original public draft."


def test_default_off_and_no_reuse_of_main_openai_key(monkeypatch):
    assert mod.refiner_from_env() is None
    monkeypatch.setenv("STACKELBERG_REFINER_MODE", "endpoint")
    monkeypatch.setenv("STACKELBERG_REFINER_BASE_URL", "http://localhost:8123/v1")
    monkeypatch.setenv("STACKELBERG_REFINER_MODEL", "trained-lora")
    monkeypatch.setenv("OPENAI_API_KEY", "must-not-be-reused")
    monkeypatch.delenv("STACKELBERG_REFINER_API_KEY", raising=False)
    assert mod.refiner_from_env().config.api_key == ""
    monkeypatch.setenv("STACKELBERG_REFINER_TIMEOUT_SECONDS", "nan")
    assert mod.refiner_from_env(log=lambda _: None) is None


class FakeBrain:
    def ask(self, **kwargs):
        if kwargs["payload"].get("mode") == "private_to_ally":
            answer = {"decision": "send", "message": "Kill P4. Push P5.", "recipient": 1, "kill_target": 4}
        else:
            answer = {"decision": "send", "message": "Original public draft.", "recipient": None, "kill_target": None}
        return kwargs["build"](answer), answer


def message_state(role="VILLAGER", messages=(), seconds_left=60):
    return GameState.from_mcp_state({
        "session_id": "w", "status": "in_progress", "phase": "messaging", "is_terminal": False,
        "state_version": 1, "is_current_actor": False, "your_position": 0,
        "observation": f"Your role: {role}\nYour fellow wolves: Player1\nDay 1, alive 7/7",
        "players": [{"position": i, "name": f"Player{i}"} for i in range(7)],
        "game_state": {"day": 1, "phase": "day_discussion", "alive": [f"Player{i}" for i in range(7)]},
        "messaging_seconds_left": seconds_left,
        "new_messages": [{"index": i, "sender": sender, "recipients": recipients,
                          "content": content, "type": "chat", "sent_at": "", "move_index": 0}
                         for i, (sender, recipients, content) in enumerate(messages)],
    })


def test_player_never_refines_private_chat_and_filters_private_context():
    calls = []

    class FakeRefiner:
        def refine(self, draft, **kwargs):
            calls.append((draft, kwargs))
            return "A clearer public draft."

    player = WerewolfPlayer(FakeBrain(), log=lambda _: None, refiner=FakeRefiner())
    state = message_state("WEREWOLF", [(1, [0], "SECRET WOLF PLAN"), (2, [], "Public statement.")])
    private = player.choose_message(state, None)
    assert private.recipients == [1] and private.content == "Kill P4. Push P5."
    assert not calls
    public = player.choose_message(state, None)
    assert isinstance(public, SendMessage) and public.recipients == []
    assert public.content == "A clearer public draft."
    assert len(calls) == 1
    serialized = json.dumps(calls[0][1])
    assert "SECRET WOLF PLAN" not in serialized and "WEREWOLF" not in serialized
    assert calls[0][1]["public_messages"] == [{"from": 2, "text": "Public statement."}]


def test_player_refiner_exception_cannot_erase_public_message_or_change_recipient():
    class BrokenRefiner:
        def refine(self, *args, **kwargs):
            raise RuntimeError("private internal output")

    logs = []
    player = WerewolfPlayer(FakeBrain(), log=logs.append, refiner=BrokenRefiner())
    message = player.choose_message(message_state(), None)
    assert message.content == "Original public draft." and message.recipients == []
    assert not any("private internal output" in line for line in logs)


class FakeClock:
    def __init__(self):
        self.now = 0.0

    def __call__(self):
        return self.now


def test_private_failure_public_draft_and_refiner_share_one_deadline(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(player_mod.time, "monotonic", clock)
    budgets = []
    refinement_times = []

    class TimedBrain(FakeBrain):
        def ask(self, **kwargs):
            budgets.append(kwargs["budget"])
            if kwargs["payload"]["mode"] == "private_to_ally":
                clock.now += 3
                return None, None
            clock.now += 2
            return super().ask(**kwargs)

    class TimedRefiner:
        def refine(self, draft, **kwargs):
            refinement_times.append(kwargs["time_left"])
            return draft

    player = WerewolfPlayer(TimedBrain(), log=lambda _: None, refiner=TimedRefiner())
    message = player.choose_message(message_state("WEREWOLF", seconds_left=10), None)
    assert isinstance(message, SendMessage) and not message.recipients
    # Ten real seconds minus two reserved for submission. The failed private
    # draft consumes three; neither the second LLM nor Refiner resets the clock.
    assert budgets == [8.0, 5.0]
    assert refinement_times == [3.0]


@pytest.mark.parametrize("seconds_left,spent", [(10, 8), (None, 25)])
def test_exhausted_private_attempt_cannot_start_a_fresh_public_budget(monkeypatch, seconds_left, spent):
    clock = FakeClock()
    monkeypatch.setattr(player_mod.time, "monotonic", clock)
    calls = []

    class ExhaustedBrain:
        def ask(self, **kwargs):
            calls.append(kwargs["budget"])
            clock.now += spent
            return None, None

    player = WerewolfPlayer(ExhaustedBrain(), log=lambda _: None)
    assert player.choose_message(message_state("WEREWOLF", seconds_left=seconds_left), None) is TERMINATE_MESSAGING
    assert calls == [float(spent)]


@pytest.mark.parametrize("seconds_left", [0, 2, 4, -1, float("nan"), float("inf")])
def test_no_model_request_when_server_discussion_budget_is_exhausted(seconds_left):
    class MustNotCallBrain:
        def ask(self, **kwargs):
            pytest.fail("insufficient discussion time for a model request")

    player = WerewolfPlayer(MustNotCallBrain(), log=lambda _: None)
    assert player.choose_message(message_state(seconds_left=seconds_left), None) is TERMINATE_MESSAGING


def test_late_base_result_does_not_start_refinement(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(player_mod.time, "monotonic", clock)

    class LateBrain(FakeBrain):
        def ask(self, **kwargs):
            clock.now += 9
            return super().ask(**kwargs)

    class MustNotRefine:
        def refine(self, *args, **kwargs):
            pytest.fail("base request already exhausted the shared deadline")

    player = WerewolfPlayer(LateBrain(), log=lambda _: None, refiner=MustNotRefine())
    assert player.choose_message(message_state(seconds_left=10), None) is TERMINATE_MESSAGING


def test_refiner_overrun_cannot_submit_an_expired_message(monkeypatch):
    clock = FakeClock()
    monkeypatch.setattr(player_mod.time, "monotonic", clock)

    class LateRefiner:
        def refine(self, draft, **kwargs):
            clock.now += kwargs["time_left"] + 1
            return draft

    player = WerewolfPlayer(FakeBrain(), log=lambda _: None, refiner=LateRefiner())
    assert player.choose_message(message_state(seconds_left=10), None) is TERMINATE_MESSAGING
    assert player.sent_today == 0
