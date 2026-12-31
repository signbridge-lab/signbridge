# pipeline/ — 파이프라인

- 담당: 신경호
- 하는 일: Kafka 토픽·프로듀서/컨슈머 공통 코드, dead.letter·metrics 처리
- 지침: [백엔드·통합 가이드](../docs/guides/03-backend-integration.md)
- 규칙: 토픽 이름은 지침서 그대로 쓴다.

## 한 번에 실행하기

저장소 루트의 `.env`에 로컬 Compose용 `POSTGRES_PASSWORD`를 설정하고 실행한다.
Windows, 맥, 리눅스에서 명령이 같다.

```bash
docker compose up --build -d --wait
docker compose logs kafka-init
```

1. Kafka가 준비되면 `kafka-init`이 토픽 6개를 만들고 파티션 수를 확인한 뒤 종료한다.
2. `kafka-init`이 성공해야 정규화 워커(`normalization-worker`)가 시작된다.
3. 로그에 `Verified all six SignBridge Kafka topics.`가 표시되면 성공이다.

대상 토픽은 `input.raw`, `text.clean`, `sign.gloss`, `sign.motion`, `metrics`, `dead.letter`다.
로컬 기준으로 `text.clean`은 파티션 3개, 나머지는 1개이며 복제 수는 모두 1이다.
다시 실행해도 기존 토픽과 메시지는 유지된다. 이미 있는 토픽의 파티션 수가 다르면
`kafka-init`이 실패하고 워커는 시작되지 않는다. 토픽 구성은 `init-kafka-topics.sh`에서만 관리한다.

## 서버 정규화 연결 확인

실행 중인 워커에 샘플 한 건을 넣고 결과를 확인한다.

```bash
docker compose run --rm --no-deps normalization-worker python -m pipeline.kafka_normalization_check --bootstrap-server kafka:29092 --via-worker
```

워커 없이 정규화 함수만 확인할 때는 워커를 멈추고 `--via-worker`를 뺀다.

```bash
docker compose stop normalization-worker
docker compose run --rm --no-deps normalization-worker python -m pipeline.kafka_normalization_check --bootstrap-server kafka:29092
docker compose start normalization-worker
```

이 스크립트는 공유 자막 예시에 매번 새 `trace_id`를 부여하고 `input.raw`에 발행한다.
Kafka에서 해당 메시지를 읽어 입력 스키마를 검사하고, 서버의 기존 정규화 함수를
호출한다. 결과를 `text.clean`에 발행한 뒤 다시 읽어 출력 스키마, `trace_id`,
새 `msg_id`, 텍스트와 시간 구간을 확인한다. 성공하면 두 토픽의 파티션과 오프셋,
정규화된 텍스트, `"result": "pass"`가 출력된다.

샘플 메시지가 토픽에 기록되므로 테스트 전용 로컬 브로커에서 실행한다.

## 상시 정규화 워커

워커는 Compose로 함께 실행된다. 오류로 종료되면 자동으로 다시 시작한다.
코드를 고치며 직접 실행할 때는 Compose 워커를 멈추고 저장소 루트에서 실행한다.

```bash
docker compose stop normalization-worker
python -m pip install -r pipeline/requirements.txt
python -m pipeline.normalization_worker --bootstrap-server localhost:9092
```

- 같은 소비자 그룹으로 재시작하면 마지막으로 기록한 다음 오프셋부터 읽는다.
  기본 그룹은 `signbridge-normalization`이고 새 그룹은 처음부터 읽는다.
- 입력 JSON·스키마 오류는 재시도 없이 `dead.letter`에 보낸다. 정규화 또는 출력
  스키마 오류는 최초 실행 뒤 세 번 재시도한 후 `dead.letter`에 보낸다.
  파싱 가능한 원본의 `image_b64` 값은 제거하고, 파싱할 수 없는 원문은 이미지
  제거 여부를 보장할 수 없어 생략한다. 유효한 원본 `trace_id`가 없으면 새 값을 쓴다.
- `text.clean` 또는 `dead.letter` 발행을 Kafka가 확인한 뒤에만 입력 오프셋을 기록한다.
  발행 실패 시 워커가 오류로 종료되고, 재시작하면 중단된 입력부터 다시 읽을 수 있다.
  발행은 성공했지만 오프셋 기록 전에 중단되면 같은 입력이 재처리될 수 있다.
- 입력 한 건마다 `metrics`에 두 건을 남긴다(`stage: server`). 성공하면 `start`와 `done`,
  실패하면 `start`와 `fail`이다. `duration_ms`는 입력을 받은 때부터 `text.clean` 발행을
  Kafka가 확인할 때까지의 시간이다.
- `metrics` 발행에 실패하면 경고만 남기고 다음 입력을 처리한다. 오프셋을 기록한 뒤에
  보내므로 같은 입력을 다시 처리해도 두 번 세지 않는다. 대신 워커가 강제로 종료되면
  그때 처리하던 한 건의 기록이 빠질 수 있다.
- `metrics` 토픽이 없으면 입력마다 60초씩 기다린다. Compose에서는 `kafka-init`이 토픽을
  확인한 뒤 워커가 시작된다. 직접 실행할 때도 토픽을 먼저 만든다.

처리 시간 기록은 아래 명령으로 본다.

```bash
docker compose exec kafka /opt/kafka/bin/kafka-console-consumer.sh --bootstrap-server kafka:29092 --topic metrics --from-beginning --timeout-ms 5000
```

운영 배포와 후속 소비자의 중복 처리 기준은 별도로 검증한다.

## 정규화 결과를 LLM 목업까지 전달하기

실제 LLM 워커가 연결되기 전에 `input.raw` → 정규화 워커 → `text.clean` → LLM 목업 →
`sign.gloss` 경로를 확인한다. `docker compose up`으로 워커를 실행한 상태에서 저장소
루트에서 실행한다. 모델 API를 호출하지 않으므로 인증값과 비용이 필요 없다.

```bash
python -m pip install -r server/requirements.txt -r pipeline/requirements.txt
python -m pipeline.llm_handoff_check --bootstrap-server localhost:9092
python -m pipeline.llm_handoff_check --bootstrap-server localhost:9092 --replay
```

- 단계마다 스키마, 어휘 100개, `trace_id`, 시간 구간을 검사하고 성공하면 `"result": "pass"`를 출력한다.
- `--replay`는 같은 입력을 두 번 보낸다. `trace_id`는 같지만 단계별 `msg_id`는 매번 새로 생긴다.
  그래서 중복 메시지는 `msg_id`만으로 찾을 수 없다.
- 목업 응답과 출력 검사는 `llm/model_compare/compare.py`의 함수를 그대로 쓴다. 글로스 품질은 확인하지 않는다.
- 목업 결과가 `sign.gloss`에 기록되므로 테스트 전용 로컬 브로커에서만 실행한다.
