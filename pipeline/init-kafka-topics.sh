#!/bin/sh
# Kafka 토픽 6개를 만들고 파티션 수를 확인한다. Compose의 kafka-init 서비스가 한 번 실행한다.
set -eu

bootstrap_server="${KAFKA_BOOTSTRAP_SERVERS:-kafka:29092}"
kafka_topics=/opt/kafka/bin/kafka-topics.sh
expected="input.raw:1 text.clean:3 sign.gloss:1 sign.motion:1 metrics:1 dead.letter:1"

for entry in $expected; do
    "$kafka_topics" --bootstrap-server "$bootstrap_server" --create --if-not-exists \
        --topic "${entry%:*}" --partitions "${entry#*:}" --replication-factor 1
done

described="$("$kafka_topics" --bootstrap-server "$bootstrap_server" --describe)"
for entry in $expected; do
    topic="${entry%:*}"
    partitions="${entry#*:}"
    actual="$(printf '%s\n' "$described" |
        awk -v topic="$topic" '$1 == "Topic:" && $2 == topic && /PartitionCount:/ {
            for (i = 1; i <= NF; i++) if ($i == "PartitionCount:") print $(i + 1) }')"
    if [ "$actual" != "$partitions" ]; then
        echo "Kafka topic $topic: expected $partitions partitions, found ${actual:-none}" >&2
        exit 1
    fi
done
echo 'Verified all six SignBridge Kafka topics.'
