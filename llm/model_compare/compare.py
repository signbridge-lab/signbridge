"""LLM 모델 비교 (12/11~12/14 PoC): 같은 10문장을 모델별로 ASL 글로스로 바꿔 결과를 표로 남긴다.

사용 예 (저장소 루트에서):
    python -m llm.model_compare.compare --mock                       # API 호출 없이 동작 확인
    python -m llm.model_compare.compare --models claude-opus-5-5 claude-sonnet-5-5

- API 키는 저장소 루트 .env 의 LLM_API_KEY 에서 읽는다 (코드·로그에 값을 쓰지 않는다).
- 같은 (모델, effort, 프롬프트, 문장) 조합은 .cache/ 에 저장해 다시 호출하지 않는다 (예산 $100).
- 출력 형식은 shared/schemas/topics/sign.gloss.schema.json 의 payload 중 signs·sentence_type 과 같다.
  start_ms·end_ms 는 입력 모듈이 붙이는 값이라 여기서는 다루지 않는다.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import os
import re
import sys
import time
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

HERE = Path(__file__).resolve().parent
REPO_ROOT = HERE.parent.parent
CACHE_DIR = HERE / ".cache"
RESULTS_DIR = HERE / "results"

# 1M 토큰당 달러 (입력, 출력). 2026-11 기준 공식 가격표. 사고(thinking) 토큰은 출력으로 청구된다.
PRICES = {
    "claude-opus-5-5": (4.00, 20.00),
    "claude-sonnet-5-5": (2.00, 10.00),
    "claude-haiku-5-5": (0.10, 0.50),
}

SENTENCE_TYPES = ["statement", "yn_question", "wh_question", "negation"]
GLOSS_RE = re.compile(r"^[A-Z][A-Z0-9-]*$")

# 구조화 출력용 JSON 스키마 (sign.gloss payload 의 signs·sentence_type 부분)
OUTPUT_SCHEMA = {
    "type": "object",
    "properties": {
        "signs": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "gloss": {"type": "string"},
                    "type": {"type": "string", "enum": ["word", "fingerspell"]},
                },
                "required": ["gloss", "type"],
                "additionalProperties": False,
            },
        },
        "sentence_type": {"type": "string", "enum": SENTENCE_TYPES},
    },
    "required": ["signs", "sentence_type"],
    "additionalProperties": False,
}

SYSTEM_PROMPT = """You translate simple English sentences from children's stories and songs into ASL gloss.

Rules:
- Use ONLY words from the allowed vocabulary for signs of type "word". Write glosses in UPPERCASE.
- Names and words with no allowed sign: type "fingerspell", gloss = the English word in UPPERCASE letters.
- If a word is not in the vocabulary but a close allowed word keeps the same meaning, use that word instead.
- Drop articles (a, an, the) and forms of "be".
- Put time words (YESTERDAY, TODAY, TOMORROW) first.
- Put question words (WHERE, WHAT, WHO) at the end of the sentence.
- Mark negation with NOT.
- Song lyrics: first rewrite repetition and figurative language as a short plain meaning, then gloss that meaning.
- Keep emotion words (HAPPY, SAD, ANGRY, SCARED).
- sentence_type: "statement", "yn_question" (yes/no question), "wh_question" (question-word question) or "negation".

Examples:
English: The cat is sad today.
Gloss: TODAY CAT SAD  (statement)
English: Who is your friend?
Gloss: YOUR FRIEND WHO  (wh_question)"""


def load_env_key() -> str | None:
    """저장소 루트 .env 에서 LLM_API_KEY 를 읽는다. 환경 변수가 있으면 그것을 쓴다."""
    if os.environ.get("LLM_API_KEY"):
        return os.environ["LLM_API_KEY"]
    env_path = REPO_ROOT / ".env"
    if not env_path.exists():
        return None
    for line in env_path.read_text(encoding="utf-8").splitlines():
        if line.startswith("LLM_API_KEY="):
            value = line.split("=", 1)[1].strip().strip('"').strip("'")
            return value or None
    return None


def load_inputs() -> tuple[list[dict], list[str]]:
    sentences = json.loads((HERE / "sentences.json").read_text(encoding="utf-8"))["sentences"]
    vocab = json.loads((HERE / "vocab_draft.json").read_text(encoding="utf-8"))["words"]
    return sentences, vocab


def build_user_prompt(text: str, vocab: list[str]) -> str:
    return f"Allowed vocabulary: {', '.join(vocab)}\n\nEnglish: {text}"


def cache_path(model: str, effort: str, user_prompt: str) -> Path:
    key = hashlib.sha256(f"{model}\n{effort}\n{SYSTEM_PROMPT}\n{user_prompt}".encode()).hexdigest()[:24]
    return CACHE_DIR / model / f"{key}.json"


def mock_response(text: str, vocab: list[str]) -> dict:
    """API 없이 파이프라인을 확인하기 위한 가짜 응답. 품질 비교에는 쓰지 않는다."""
    vocab_set = set(vocab)
    signs = []
    for raw in re.findall(r"[A-Za-z]+", text):
        word = raw.upper()
        if word in {"A", "AN", "THE", "IS", "ARE", "WAS", "WERE"}:
            continue
        signs.append({"gloss": word, "type": "word" if word in vocab_set else "fingerspell"})
    if text.strip().endswith("?"):
        stype = "wh_question" if any(s["gloss"] in {"WHERE", "WHAT", "WHO"} for s in signs) else "yn_question"
    elif any(s["gloss"] == "NOT" for s in signs):
        stype = "negation"
    else:
        stype = "statement"
    return {
        "text": json.dumps({"signs": signs, "sentence_type": stype}),
        "stop_reason": "end_turn",
        "input_tokens": 0,
        "output_tokens": 0,
        "latency_s": 0.0,
    }


def call_model(client, model: str, effort: str, user_prompt: str) -> dict:
    import anthropic

    start = time.perf_counter()
    try:
        response = client.messages.create(
            model=model,
            max_tokens=16000,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": user_prompt}],
            output_config={"effort": effort, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
        )
    except anthropic.NotFoundError:
        sys.exit(f"모델 이름을 찾을 수 없어요: {model}")
    except anthropic.AuthenticationError:
        sys.exit("인증에 실패했어요. .env 의 LLM_API_KEY(Console 에서 만든 sk-ant-api 키)나 `ant auth login` 을 확인하세요.")
    except anthropic.PermissionDeniedError:
        sys.exit("이 키로는 해당 모델을 쓸 권한이 없어요.")
    except anthropic.RateLimitError:
        sys.exit("요청 한도에 걸렸어요. 잠시 뒤 다시 실행하세요 (이미 받은 결과는 캐시에 남아 있어요).")
    except anthropic.APIConnectionError:
        sys.exit("네트워크 오류예요. 인터넷 연결을 확인하세요.")
    latency = time.perf_counter() - start

    text = next((b.text for b in response.content if b.type == "text"), "")
    return {
        "text": text,
        "stop_reason": response.stop_reason,
        "input_tokens": response.usage.input_tokens,
        "output_tokens": response.usage.output_tokens,
        "latency_s": round(latency, 2),
        "request_id": response._request_id,
    }


class Sign(BaseModel):
    """sign.gloss payload 의 signs[] 한 항목. 정해진 필드 밖의 값은 받지 않는다."""

    model_config = ConfigDict(extra="forbid", strict=True)

    gloss: str = Field(pattern=GLOSS_RE.pattern)
    type: Literal["word", "fingerspell"]


class GlossOutput(BaseModel):
    """모델 출력 검사용 (OUTPUT_SCHEMA 와 같은 규칙 + gloss 패턴 + signs 1개 이상)."""

    model_config = ConfigDict(extra="forbid", strict=True)

    signs: list[Sign] = Field(min_length=1)
    sentence_type: Literal["statement", "yn_question", "wh_question", "negation"]


def check_output(raw_text: str, vocab: list[str]) -> dict:
    """출력 스키마 검사(pydantic) + 어휘 검사.

    schema_ok 는 signs(각 항목의 gloss 형식·type 값, 빠진 필드·남는 필드 없음)와
    sentence_type 이 출력 스키마를 모두 통과했을 때만 True 다.
    """
    empty = {"schema_ok": False, "gloss": "", "sentence_type": "", "oov": ""}
    try:
        data = json.loads(raw_text)
    except json.JSONDecodeError:
        return {**empty, "error": "JSON 아님"}

    try:
        out = GlossOutput.model_validate(data)
    except ValidationError as e:
        problems = [f"{'.'.join(str(p) for p in err['loc'])}: {err['msg']}" for err in e.errors()]
        # 표에 보이도록 읽을 수 있는 만큼만 글로스를 남긴다
        signs = data.get("signs") if isinstance(data, dict) else None
        gloss_str = " ".join(
            str(s.get("gloss", "")) for s in signs if isinstance(s, dict)
        ) if isinstance(signs, list) else ""
        return {**empty, "gloss": gloss_str, "error": "; ".join(problems)}

    vocab_set = set(vocab)
    oov = [s.gloss for s in out.signs if s.type == "word" and s.gloss not in vocab_set]
    gloss_str = " ".join(s.gloss + ("(fs)" if s.type == "fingerspell" else "") for s in out.signs)
    return {
        "schema_ok": True,
        "gloss": gloss_str,
        "sentence_type": out.sentence_type,
        "oov": " ".join(oov),
        "error": "",
    }


def cost_usd(model: str, input_tokens: int, output_tokens: int) -> float:
    price_in, price_out = PRICES.get(model, (0.0, 0.0))
    return (input_tokens * price_in + output_tokens * price_out) / 1_000_000


def main() -> None:
    parser = argparse.ArgumentParser(description="LLM 모델별 글로스 변환 비교")
    parser.add_argument("--models", nargs="+", default=["claude-opus-5-5"], help="비교할 모델 이름들")
    parser.add_argument("--effort", default="medium", choices=["low", "medium", "high", "xhigh", "max"])
    parser.add_argument("--mock", action="store_true", help="API 호출 없이 가짜 응답으로 실행")
    parser.add_argument("--limit", type=int, default=None, help="앞에서 N문장만 실행 (시험용)")
    args = parser.parse_args()

    sentences, vocab = load_inputs()
    if args.limit:
        sentences = sentences[: args.limit]

    client = None
    if not args.mock:
        import anthropic

        key = load_env_key()
        # LLM_API_KEY 가 비어 있으면 SDK 기본 방식(ANTHROPIC_API_KEY 또는 `ant auth login` 프로필)을 쓴다
        client = anthropic.Anthropic(api_key=key) if key else anthropic.Anthropic()

    rows = []
    for model in args.models:
        for s in sentences:
            user_prompt = build_user_prompt(s["text"], vocab)
            cached = False
            if args.mock:
                resp = mock_response(s["text"], vocab)
            else:
                path = cache_path(model, args.effort, user_prompt)
                if path.exists():
                    resp = json.loads(path.read_text(encoding="utf-8"))
                    cached = True
                else:
                    resp = call_model(client, model, args.effort, user_prompt)
                    path.parent.mkdir(parents=True, exist_ok=True)
                    path.write_text(json.dumps(resp, ensure_ascii=False, indent=1), encoding="utf-8")
            checked = check_output(resp["text"], vocab) if resp["stop_reason"] != "refusal" else {
                "schema_ok": False, "gloss": "", "sentence_type": "", "oov": "", "error": "거절(refusal)"
            }
            rows.append({
                "model": "mock" if args.mock else model,
                "effort": args.effort,
                "id": s["id"],
                "kind": s["kind"],
                "text": s["text"],
                **checked,
                "stop_reason": resp["stop_reason"],
                "input_tokens": resp["input_tokens"],
                "output_tokens": resp["output_tokens"],
                "cost_usd": round(cost_usd(model, resp["input_tokens"], resp["output_tokens"]), 5),
                "latency_s": resp["latency_s"],
                "cached": cached,
            })
            print(f"[{rows[-1]['model']}] {s['id']}: {checked['gloss'] or checked['error']}")

    RESULTS_DIR.mkdir(exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    out = RESULTS_DIR / f"compare-{'mock' if args.mock else args.effort}-{stamp}.csv"
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)

    print("\n=== 모델별 요약 ===")
    for model in dict.fromkeys(r["model"] for r in rows):
        mine = [r for r in rows if r["model"] == model]
        new_calls = [r for r in mine if not r["cached"]]
        print(
            f"{model}: 스키마 통과 {sum(r['schema_ok'] for r in mine)}/{len(mine)}, "
            f"어휘 밖 단어 {sum(bool(r['oov']) for r in mine)}문장, "
            f"이번 실행 비용 ${sum(r['cost_usd'] for r in new_calls):.4f}, "
            f"평균 응답 {sum(r['latency_s'] for r in mine) / len(mine):.1f}초"
        )
    print(f"\n결과 파일: {out.relative_to(REPO_ROOT)}")


if __name__ == "__main__":
    main()
