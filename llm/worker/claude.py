"""Claude로 영어 문장을 글로스로 바꾼다.

지시문과 출력 모양은 시험을 마친 것을 그대로 가져다 쓴다
(llm/prompt_poc의 C_order, llm/model_compare의 OUTPUT_SCHEMA).
"""

from __future__ import annotations

import logging
import time

from anthropic import (
    Anthropic,
    APIConnectionError,
    InternalServerError,
    RateLimitError,
    Timeout,
)

from llm.model_compare.compare import OUTPUT_SCHEMA, load_env_key
from llm.prompt_poc.compare_prompts import (
    EFFORT,
    MODEL,
    PROMPTS,
    load_vocab,
    user_prompt,
)
from llm.worker.service import Rejected, TemporaryError

PROMPT = "C_order"
CONNECT_SECONDS = 5
logger = logging.getLogger(__name__)


def retry_note(rejected: list[Rejected]) -> str:
    """돌려보낸 답과 이유를 알려 주는 글. 처음 부를 때는 비어 있어 시험한 지시문과 똑같다."""
    if not rejected:
        return ""
    tries = "\n".join(f"- Answer: {r.answer}\n  Problem: {r.reason}" for r in rejected)
    return (
        f"\n\nYour earlier answers for this line were rejected:\n{tries}\n"
        "Translate the line again. Fix these problems and keep following every rule."
    )


class ClaudeTranslator:
    def __init__(self, client: Anthropic):
        self.client = client
        self.vocab = load_vocab()

    def __call__(self, text: str, rejected: list[Rejected], seconds: float) -> str:
        try:
            return self._ask(text, rejected, seconds)
        except (APIConnectionError, RateLimitError, InternalServerError) as error:
            # 연결 끊김과 시간 초과, 429, 500번대(바쁨 529 포함)
            raise TemporaryError(f"{type(error).__name__}: {error}") from error

    def _ask(self, text: str, rejected: list[Rejected], seconds: float) -> str:
        started = time.monotonic()
        prompt = user_prompt({"text": text}, self.vocab) + retry_note(rejected)
        response = self.client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=PROMPTS[PROMPT],
            messages=[{"role": "user", "content": prompt}],
            output_config={
                "effort": EFFORT,
                "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
            },
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            timeout=Timeout(seconds, connect=min(CONNECT_SECONDS, seconds)),
        )
        logger.info(
            "Claude 응답: %s, 입력 %d토큰, 출력 %d토큰, %.1f초",
            response.model,
            response.usage.input_tokens,
            response.usage.output_tokens,
            time.monotonic() - started,
        )
        if response.stop_reason != "end_turn":  # refusal(거절), max_tokens(중간에 끊김)
            raise ValueError(f"Claude가 답을 끝내지 못함 ({response.stop_reason})")
        return "".join(block.text for block in response.content if block.type == "text")


def claude_from_env() -> ClaudeTranslator:
    """키는 LLM_API_KEY(환경 변수 또는 저장소 루트 .env)에서 읽는다."""
    key = load_env_key()
    if not key:
        raise RuntimeError("LLM_API_KEY가 비어 있다. 저장소 루트 .env에 넣어야 한다")
    # 다시 시도는 service.py가 시간을 재면서 한다. SDK가 따로 하면 서버가 기다리는 60초를 넘길 수 있다
    return ClaudeTranslator(Anthropic(api_key=key, max_retries=0))
