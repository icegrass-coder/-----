"""离线测试用的脚本化模型：按顺序吐出预置的 AIMessage，不联网。"""

from __future__ import annotations

from typing import Any, Sequence

from langchain_core.callbacks import CallbackManagerForLLMRun
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, BaseMessage
from langchain_core.outputs import ChatGeneration, ChatResult


class ScriptedChatModel(BaseChatModel):
    script: list[AIMessage]
    cursor: int = 0

    @property
    def _llm_type(self) -> str:
        return "scripted"

    def bind_tools(self, tools: Sequence[Any], **kwargs: Any) -> ScriptedChatModel:
        return self

    def _generate(
        self,
        messages: list[BaseMessage],
        stop: list[str] | None = None,
        run_manager: CallbackManagerForLLMRun | None = None,
        **kwargs: Any,
    ) -> ChatResult:
        if not self.script:
            raise ValueError("script is empty")
        index = min(self.cursor, len(self.script) - 1)
        self.cursor += 1
        message = self.script[index].model_copy(deep=True)
        message.id = f"scripted-{self.cursor}"
        return ChatResult(generations=[ChatGeneration(message=message)])
