# pipeline/ — 파이프라인

* 담당: 신경호
* 하는 일: Kafka 토픽·프로듀서/컨슈머 공통 코드, dead.letter·metrics 처리
* 지침: [docs/guides/03-backend-integration.md](../docs/guides/03-backend-integration.md)
* 규칙: 토픽 이름은 지침서 그대로 쓴다.

\## 로컬 Kafka 토픽 초기화



저장소 루트에서 Docker Desktop을 켜고, 로컬 Compose용 `POSTGRES\_PASSWORD`를 설정한다.



1\. `docker compose up -d --wait kafka`로 Kafka를 시작한다.

2\. PowerShell에서 `.\\pipeline\\init-kafka-topics.ps1`을 실행한다. 스크립트 실행이 제한된 환경에서는 파일 본문을 PowerShell에서 실행할 수 있다.

3\. `Verified all six SignBridge Kafka topics.`가 표시되면 성공이다.



대상 토픽은 `input.raw`, `text.clean`, `sign.gloss`, `sign.motion`, `metrics`, `dead.letter`다.

로컬 기준으로 `text.clean`은 파티션 3개, 나머지는 1개로 생성한다. 복제 수는 모두 1이다.

다시 실행해도 기존 토픽은 그대로 유지된다.

