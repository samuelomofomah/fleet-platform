"""Print the event IDs stored in Kafka for one load-test run. Used by check_loss.py."""
import json
import sys

from fleet.common import TOPIC, kafka_config


def main(run_id):
    from confluent_kafka import OFFSET_BEGINNING, Consumer, TopicPartition
    consumer = Consumer(kafka_config(**{
        "group.id": "fleet-state-dump", "enable.auto.commit": False}))
    metadata = consumer.list_topics(TOPIC, timeout=15)
    ends = {}
    for partition in metadata.topics[TOPIC].partitions:
        low, high = consumer.get_watermark_offsets(TopicPartition(TOPIC, partition), timeout=15)
        if high > low:
            ends[partition] = high
    consumer.assign([TopicPartition(TOPIC, p, OFFSET_BEGINNING) for p in ends])
    idle = 0
    while ends:
        message = consumer.poll(1.0)
        if message is None or message.error():
            idle += 1
            if idle > 30:
                sys.exit("timed out before reading the whole topic")
            continue
        idle = 0
        partition = message.partition()
        if partition not in ends:
            continue
        event_id = json.loads(message.value()).get("event_id", "")
        if event_id.startswith(run_id + "-"):
            print(event_id)
        if message.offset() >= ends[partition] - 1:
            del ends[partition]
    consumer.close()


if __name__ == "__main__":
    main(sys.argv[1])
