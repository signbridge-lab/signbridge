"""Claude로 영어 문장을 글로스로 바꾼다.

지시문과 출력 모양은 시험을 마친 것을 그대로 가져다 쓴다
(llm/prompt_poc의 C_order, llm/model_compare의 OUTPUT_SCHEMA).
"""

from __future__ import annotations

import logging
import time

from anthropic import Anthropic

from llm.model_compare.compare import OUTPUT_SCHEMA, load_env_key
from llm.prompt_poc.compare_prompts import (
    EFFORT,
    MODEL,
    PROMPTS,
    load_vocab,
    user_prompt,
)
from llm.worker.service import Translation

PROMPT = "C_order"
TIMEOUT_SECONDS = 50  # 서버는 60초까지 기다린다 (server/sign_pipeline.py HTTP_TIMEOUT_SECONDS)
logger = logging.getLogger(__name__)


class ClaudeTranslator:
    def __init__(self, client: Anthropic):
        self.client = client
        self.vocab = load_vocab()

    def __call__(self, text: str) -> Translation:
        started = time.monotonic()
        response = self.client.beta.messages.create(
            model=MODEL,
            max_tokens=16000,
            system=PROMPTS[PROMPT],
            messages=[{"role": "user", "content": user_prompt({"text": text}, self.vocab)}],
            output_config={
                "effort": EFFORT,
                "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA},
            },
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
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
        answer = "".join(block.text for block in response.content if block.type == "text")
        return Translation.model_validate_json(answer)


def claude_from_env() -> ClaudeTranslator:
    """키는 LLM_API_KEY(환경 변수 또는 저장소 루트 .env)에서 읽는다."""
    key = load_env_key()
    if not key:
        raise RuntimeError("LLM_API_KEY가 비어 있다. 저장소 루트 .env에 넣어야 한다")
    # SDK가 몰래 다시 시도하면 서버가 기다리는 60초를 넘길 수 있어 끈다
    return ClaudeTranslator(Anthropic(api_key=key, timeout=TIMEOUT_SECONDS, max_retries=0))
