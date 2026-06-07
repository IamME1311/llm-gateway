"""Pydantic request schemas for the OpenAI-compatible endpoint."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, ConfigDict, Field


class Message(BaseModel):
    role: str
    content: Any  # str, or OpenAI-style content parts list


class ChatCompletionRequest(BaseModel):
    # Allow extra params (top_p, presence_penalty, etc.) to pass straight to LiteLLM.
    # protected_namespaces=() silences pydantic's warning about the `model` field name.
    model_config = ConfigDict(extra="allow", protected_namespaces=())

    model: str
    messages: list[Message]
    temperature: float | None = None
    max_tokens: int | None = None
    stream: bool = False

    def to_litellm_kwargs(self) -> dict[str, Any]:
        """Full payload (including extras) as kwargs for litellm.acompletion."""
        data = self.model_dump(exclude_none=True)
        data["messages"] = [m.model_dump(exclude_none=True) for m in self.messages]
        data.pop("stream", None)  # v1 is non-streaming
        return data
