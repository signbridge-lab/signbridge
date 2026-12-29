"""이어 붙인 키포인트를 `motion:<trace_id>` 키로 저장한다.

프레임별 키포인트는 Kafka 한도(1MB)를 넘을 수 있어 Redis에 두고 메시지에는 키만 싣는다
(지침서 4.7). 값은 JSON 문자열 하나다.
"""

from __future__ import annotations

import json
from typing import Protocol

KEY_PREFIX = "motion:"
DEFAULT_TTL_SECONDS = 24 * 60 * 60


def key_for(trace_id: str) -> str:
    return f"{KEY_PREFIX}{trace_id}"


def encode(document: dict) -> str:
    """NaN·Infinity는 JSON이 아니므로 섞여 있으면 오류를 낸다."""
    return json.dumps(
        document, ensure_ascii=False, allow_nan=False, separators=(",", ":")
    )


class KeyStore(Protocol):
    def put(self, trace_id: str, document: dict) -> tuple[str, int]:
        """저장하고 (키, 저장한 바이트 수)를 돌려준다."""
        ...


class MemoryKeyStore:
    """Redis 없이 돌려 볼 때와 테스트에서 쓴다."""

    def __init__(self):
        self.values: dict[str, str] = {}

    def put(self, trace_id: str, document: dict) -> tuple[str, int]:
        key, value = key_for(trace_id), encode(document)
        self.values[key] = value
        return key, len(value.encode("utf-8"))


class RedisKeyStore:
    """client는 redis.Redis처럼 `set(key, value, ex=초)`가 있으면 된다."""

    def __init__(self, client, ttl_seconds: int = DEFAULT_TTL_SECONDS):
        self.client = client
        self.ttl_seconds = ttl_seconds

    @classmethod
    def from_url(
        cls, url: str, ttl_seconds: int = DEFAULT_TTL_SECONDS
    ) -> RedisKeyStore:
        import redis  # 테스트와 build_pack에서는 필요 없다

        return cls(redis.Redis.from_url(url), ttl_seconds)

    def put(self, trace_id: str, document: dict) -> tuple[str, int]:
        key, value = key_for(trace_id), encode(document).encode("utf-8")
        self.client.set(key, value, ex=self.ttl_seconds)
        return key, len(value)
