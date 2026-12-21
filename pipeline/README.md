# pipeline/ — 파이프라인

- 담당: 신경호
- 하는 일: Kafka 토픽·프로듀서/컨슈머 공통 코드, dead.letter·metrics 처리
- 지침: [백엔드·통합 가이드](../docs/guides/03-backend-integration.md)
- 규칙: 토픽 이름은 지침서 그대로 쓴다.

## 로컬 Kafka 토픽 초기화

저장소 루트에서 Docker Desktop을 켜고, 로컬 Compose용 `POSTGRES_PASSWORD`를 설정한다.

1. `docker compose up -d --wait kafka`로 Kafka를 시작한다.
2. PowerShell에서 `.\pipeline\init-kafka-topics.ps1`을 실행한다. 스크립트 파일 실행이 제한된 환경에서는 본문을 PowerShell 창에 붙여 넣어 실행한다.
3. `Verified all six SignBridge Kafka topics.`가 표시되면 성공이다.

대상 토픽은 `input.raw`, `text.clean`, `sign.gloss`, `sign.motion`, `metrics`, `dead.letter`다.
로컬 기준으로 `text.clean`은 파티션 3개, 나머지는 1개이며 복제 수는 모두 1이다.
다시 실행해도 기존 토픽은 유지된다.

## 서버 정규화 연결 확인

토픽 초기화 뒤, 테스트 전용 Kafka를 사용해 저장소 루트에서 실행한다.

```powershell
python -m pip install -r pipeline/requirements.txt
python -m pipeline.kafka_normalization_check --bootstrap-server localhost:9092
```

이 스크립트는 공유 자막 예시에 매번 새 `trace_id`를 부여하고 `input.raw`에 발행한다.
Kafka에서 해당 메시지를 읽어 입력 스키마를 검사하고, 서버의 기존 정규화 함수를
호출한다. 결과를 `text.clean`에 발행한 뒤 다시 읽어 출력 스키마, `trace_id`,
새 `msg_id`, 텍스트와 시간 구간을 확인한다. 성공하면 두 토픽의 파티션과 오프셋,
정규화된 텍스트, `"result": "pass"`가 출력된다.

샘플 메시지가 토픽에 기록되므로 테스트 전용 로컬 브로커에서 실행한다.
위 명령은 상시 워커가 실행되지 않은 환경에서 한 건을 직접 연결해 검증한다.

## 상시 정규화 워커

로컬 토픽을 초기화한 뒤 저장소 루트에서 워커를 별도 프로세스로 실행한다.

```powershell
python -m pip install -r pipeline/requirements.txt
python -m pipeline.normalization_worker --bootstrap-server localhost:9092
```

다른 터미널에서 샘플을 넣고 워커가 발행한 결과를 확인한다.

```powershell
python -m pipeline.kafka_normalization_check --bootstrap-server localhost:9092 --via-worker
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

운영 배포와 후속 소비자의 중복 처리 기준은 별도로 검증한다.
