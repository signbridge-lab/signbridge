$topicPartitions = [ordered]@{
    'input.raw'   = 1
    'text.clean'  = 3
    'sign.gloss'  = 1
    'sign.motion' = 1
    'metrics'     = 1
    'dead.letter' = 1
}

foreach ($entry in $topicPartitions.GetEnumerator()) {
    docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh `
        --bootstrap-server kafka:29092 `
        --create --if-not-exists `
        --topic $entry.Key `
        --partitions $entry.Value `
        --replication-factor 1

    if ($LASTEXITCODE -ne 0) {
        throw "Failed to create Kafka topic: $($entry.Key)"
    }
}

$existingTopics = docker compose exec -T kafka /opt/kafka/bin/kafka-topics.sh `
    --bootstrap-server kafka:29092 --list

if ($LASTEXITCODE -ne 0) {
    throw 'Failed to list Kafka topics'
}

$missingTopics = @($topicPartitions.Keys | Where-Object { $_ -notin $existingTopics })
if ($missingTopics.Count -gt 0) {
    throw "Missing Kafka topics: $($missingTopics -join ', ')"
}

Write-Host 'Verified all six SignBridge Kafka topics.'