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
python -m pip install -r shared/schemas/requirements.txt kafka-python==2.3.2
python -m pipeline.kafka_normalization_check --bootstrap-server localhost:9092
```

이 스크립트는 공유 자막 예시에 매번 새 `trace_id`를 부여하고 `input.raw`에 발행한다.
Kafka에서 해당 메시지를 읽어 입력 스키마를 검사하고, 서버의 기존 정규화 함수를
호출한다. 결과를 `text.clean`에 발행한 뒤 다시 읽어 출력 스키마, `trace_id`,
새 `msg_id`, 텍스트와 시간 구간을 확인한다. 성공하면 두 토픽의 파티션과 오프셋,
정규화된 텍스트, `"result": "pass"`가 출력된다.

샘플 메시지가 토픽에 기록되므로 팀 공용 브로커 대신 테스트 전용 로컬 브로커에서
실행한다. 상시 워커, 재시도, 실패 메시지 발행과 운영 배포는 후속 작업이다.
