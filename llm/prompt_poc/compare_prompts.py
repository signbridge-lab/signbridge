"""글로스 지시문(프롬프트) 비교 PoC (SB-17, WBS 2.3.1).

같은 문장을 지시문 여러 개로 글로스로 바꿔 비교한다.
  A_basic   : 어휘 제한만
  B_rules   : A + 글로스 문법 규칙과 예시 2개 (12/10 모델 비교 때 쓴 지시문)
  C_lyrics  : B + 가사 풀어쓰기, 받아쓰기 오류 바로잡기, 감탄사·앞 줄 문맥 규칙
  C_neg     : C + NOT 위치 규칙 (부정하는 단어 바로 앞)과 NO/NOT 나누기
  C_order   : C_neg + 말하는 사람과 부르는 말을 앞에 두는 규칙 ← 기본 지시문

- 출력 검사(스키마·어휘)와 요금 계산은 llm/model_compare/compare.py 것을 그대로 쓴다.
- 키는 저장소 루트 .env 의 LLM_API_KEY 에서 읽는다(값을 출력하지 않는다).
- 같은 (모델, effort, 지시문, 문장)은 .cache/ 에 저장해 다시 돈을 쓰지 않는다.

사용:
  python -m llm.prompt_poc.compare_prompts --mock                      # 돈 안 드는 가짜 응답
  python -m llm.prompt_poc.compare_prompts --set main --prompts A_basic,B_rules,C_lyrics
  python -m llm.prompt_poc.compare_prompts --set negation --prompts C_neg
  python -m llm.prompt_poc.compare_prompts --set dialogue --prompts C_neg,C_order
"""
import argparse
import csv
import hashlib
import json
import sys
import time
from pathlib import Path

from llm.model_compare.compare import (
    OUTPUT_SCHEMA,
    check_output,
    cost_usd,
    load_env_key,
    mock_response,
)

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
MODEL, EFFORT = "claude-opus-5-5", "medium"

BASE = """You translate English sentences from children's stories and songs into ASL gloss.
- Use ONLY words from the allowed vocabulary for signs of type "word". Write glosses in UPPERCASE.
- Names and words with no allowed sign: type "fingerspell", gloss = the English word in UPPERCASE letters.
- sentence_type: "statement", "yn_question", "wh_question" or "negation"."""

RULES = """
- If a word is not in the vocabulary but a close allowed word keeps the same meaning, use that word instead.
- Drop articles (a, an, the) and forms of "be".
- Put time words (YESTERDAY, TODAY, MORNING, NIGHT) first.
- Put question words (WHERE, WHAT, HOW) at the end of the sentence.
- Mark negation with NOT.
- Keep emotion words (HAPPY, SAD, ANGRY, SCARED).

Examples:
English: The cat is sad today.
Gloss: TODAY CAT SAD  (statement)
English: Who is your friend?
Gloss: YOUR FRIEND WHO  (wh_question)"""

LYRICS = """
Song lyrics and speech-recognition input:
- Lyrics come from automatic speech recognition and may contain mis-heard words that sound alike (for example "slaying" for "sleighing"). If a word makes no sense in context, use the similar-sounding word that fits.
- First rewrite repetition, old-fashioned words and figurative language as a short, plain meaning a child understands, then gloss that meaning. Do not repeat a phrase just because the song repeats it.
- A line may join the end of one sentence and the start of the next; gloss each meaning, do not mix them.
- "Why," "Oh," or "Well," at the start of a line can be an exclamation, not a question. Use the previous line (given for context only) to decide whether the line asks or answers. Translate only the current line."""

NEGATION = """
Negation word order:
- Put NOT immediately before the word it negates: the verb; if there is no verb, the adjective; if there is neither, the noun. Keep the other words in English order.
- Find the word the English "not" belongs to. "did not want to eat" negates WANT: NOT WANT EAT, never WANT NOT EAT.
- Treat never, nothing and don't/doesn't/didn't as NOT.
- "no" before a noun (no money, no school) is also NOT, and the same placement applies: before the verb when there is one, otherwise before the noun. Never write NO for it.
- Use NO only for "no" as an answer ("No.", "No, ..."). An answer that is only NO has sentence_type statement.
- A question that is also negative keeps its question sentence_type (yn_question or wh_question).

Examples:
English: The boy did not want to eat.
Gloss: BOY NOT WANT EAT  (negation)
English: The dog is not happy.
Gloss: DOG NOT HAPPY  (negation)
English: The woman has no book.
Gloss: WOMAN NOT HAVE BOOK  (negation)
English: No toys!
Gloss: NOT TOY  (negation)
English: No.
Gloss: NO  (statement)"""

ORDER = """

Dialogue word order:
- Put the speaker and SAY before the quoted words, even when the English puts them after the quote.
- Put the person being called (my son, my friend) before the rest of the words said to them.

Examples:
English: "I am happy," says the man.
Gloss: MAN SAY I HAPPY  (statement)
English: "I want to eat, my friend," says the cat.
Gloss: CAT SAY MY FRIEND I WANT EAT  (statement)"""

PROMPTS = {"A_basic": BASE, "B_rules": BASE + RULES, "C_lyrics": BASE + RULES + LYRICS,
           "C_neg": BASE + RULES + LYRICS + NEGATION,
           "C_order": BASE + RULES + LYRICS + NEGATION + ORDER}
SETS = {"main": HERE / "sentences.json", "negation": HERE / "negation.json",
        "dialogue": HERE / "dialogue.json"}


def user_prompt(s, vocab):
    ctx = f"Previous line (context only, do not translate): {s['context']}\n" if s.get("context") else ""
    return f"Allowed vocabulary: {', '.join(vocab)}\n\n{ctx}English: {s['text']}"


def word_after_not(gloss):
    """글로스 문자열에서 NOT 바로 뒤 글로스를 돌려준다. NOT이 없거나 맨 끝이면 None."""
    toks = [t.replace("(fs)", "") for t in gloss.split()]
    for i, t in enumerate(toks[:-1]):
        if t == "NOT":
            return toks[i + 1]
    return None


def load_vocab():
    lines = (REPO / "llm/vocab/vocab_100.csv").read_text(encoding="utf-8-sig").splitlines()[1:]
    return [line.split(",")[0].strip() for line in lines if line.strip()]


def call(client, system, up):
    import anthropic
    t = time.perf_counter()
    try:
        r = client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=system,
            messages=[{"role": "user", "content": up}],
            output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": OUTPUT_SCHEMA}},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default",
        )
    except anthropic.AuthenticationError:
        sys.exit("인증 실패: .env 의 LLM_API_KEY 를 확인하세요.")
    except anthropic.RateLimitError:
        sys.exit("요청 한도에 걸렸어요. 잠시 뒤 다시 실행하세요(받은 결과는 캐시에 남아요).")
    except anthropic.APIStatusError as e:
        sys.exit(f"API 오류 {e.status_code}: {e.message}")
    except anthropic.APIConnectionError:
        sys.exit("네트워크 오류예요.")
    return {"text": next((b.text for b in r.content if b.type == "text"), ""), "stop_reason": r.stop_reason,
            "input_tokens": r.usage.input_tokens, "output_tokens": r.usage.output_tokens,
            "latency_s": round(time.perf_counter() - t, 2), "model": r.model}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--set", choices=list(SETS), default="main")
    ap.add_argument("--prompts", default="A_basic,B_rules,C_lyrics,C_neg,C_order")
    ap.add_argument("--mock", action="store_true")
    args = ap.parse_args()
    names = args.prompts.split(",")
    sents = json.loads(SETS[args.set].read_text(encoding="utf-8"))["sentences"]
    vocab = load_vocab()
    client = None
    if not args.mock:
        import anthropic
        client = anthropic.Anthropic(api_key=load_env_key())
    rows = []
    for pname in names:
        system = PROMPTS[pname]
        for s in sents:
            up = user_prompt(s, vocab)
            key = hashlib.sha256(f"{MODEL}\n{EFFORT}\n{system}\n{up}".encode()).hexdigest()[:24]
            path = HERE / ".cache" / f"{key}.json"
            cached = path.exists()
            if args.mock:
                resp = {**mock_response(s["text"], vocab), "model": "mock"}
            elif cached:
                resp = json.loads(path.read_text(encoding="utf-8"))
            else:
                resp = call(client, system, up)
                path.parent.mkdir(exist_ok=True)
                path.write_text(json.dumps(resp, ensure_ascii=False, indent=1), encoding="utf-8")
            chk = check_output(resp["text"], vocab) if resp["stop_reason"] != "refusal" else {
                "schema_ok": False, "gloss": "", "sentence_type": "", "oov": "", "error": "거절"}
            row = {"prompt": pname, "id": s["id"], "text": s["text"], **chk,
                   "type_ok": chk["sentence_type"] == s["expect_type"], "watch": s["watch"],
                   "in": resp["input_tokens"], "out": resp["output_tokens"],
                   "cost": 0 if (cached or args.mock) else round(cost_usd(MODEL, resp["input_tokens"], resp["output_tokens"]), 5),
                   "sec": resp["latency_s"]}
            if "expect_not_before" in s:
                row["not_ok"] = word_after_not(chk["gloss"] or "") == s["expect_not_before"]
            if "expect_gloss" in s:
                row["expect_gloss"] = s["expect_gloss"]
                row["order_ok"] = chk["gloss"] == s["expect_gloss"]
            rows.append(row)
            print(f"[{pname}] {s['id']}: {chk['gloss'] or chk.get('error')} ({chk['sentence_type']})", flush=True)
    out_dir = HERE / "results"
    out_dir.mkdir(exist_ok=True)
    out = out_dir / f"{args.set}-{'mock' if args.mock else EFFORT}-{time.strftime('%Y%m%d-%H%M%S')}.csv"
    fields = list(dict.fromkeys(k for r in rows for k in r))
    with out.open("w", newline="", encoding="utf-8-sig") as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)
    print("\n=== 지시문별 요약 ===")
    for p in names:
        m = [r for r in rows if r["prompt"] == p]
        extra = f", NOT 위치 맞음 {sum(r['not_ok'] for r in m)}/{len(m)}" if "not_ok" in m[0] else ""
        if "order_ok" in m[0]:
            extra += f", 기대 글로스와 같음 {sum(r['order_ok'] for r in m)}/{len(m)}"
        print(f"{p}: 스키마 {sum(r['schema_ok'] for r in m)}/{len(m)}, 문장 종류 맞음 {sum(r['type_ok'] for r in m)}/{len(m)}"
              f"{extra}, 이번 비용 ${sum(r['cost'] for r in m):.4f}")
    print("결과 파일:", out.relative_to(REPO))


if __name__ == "__main__":
    main()
