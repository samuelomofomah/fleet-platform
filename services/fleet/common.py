"""Kafka settings shared by every service. Certificates come from Strimzi secrets."""
import os

TOPIC = os.getenv("TOPIC", "telemetry")


def kafka_config(**extra):
    config = {"bootstrap.servers": os.getenv("KAFKA_BOOTSTRAP", "localhost:9092")}
    if os.getenv("KAFKA_TLS", "false") == "true":
        config.update({
            "security.protocol": "SSL",
            "ssl.ca.location": "/certs/cluster/ca.crt",
            "ssl.certificate.location": "/certs/user/user.crt",
            "ssl.key.location": "/certs/user/user.key",
        })
    config.update(extra)
    return config
