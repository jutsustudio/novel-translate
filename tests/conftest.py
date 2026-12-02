from types import SimpleNamespace

import pytest


class FakeClient:
    """Answers chat() from a list of canned replies, recording each call."""

    model = "fake-model"

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = []

    def chat(self, system, user, *, temperature=0.3, max_tokens=8000):
        self.calls.append(user)
        reply = self.replies.pop(0)
        return reply(user) if callable(reply) else reply


@pytest.fixture
def opts():
    return SimpleNamespace(chunk_threshold=30, chunk_size=20, chunk_retries=3,
                           chapter_budget_s=0, context_chapters=2, concurrency=2)


def reply(lang, paras):
    return f"[[[lang:{lang}]]]\n" + "\n\n".join(paras) + "\n[[[end]]]"
