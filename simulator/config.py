"""Environment-driven configuration for the synthetic MQTT sensor simulator."""

from __future__ import annotations

import os
from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SimulatorConfig:
    broker_host: str
    broker_port: int
    ca_cert_path: str
    client_cert_path: str
    client_key_path: str
    topic_prefix: str
    wave: str
    seed: int

    @classmethod
    def from_env(cls, *, wave_override: str | None = None) -> SimulatorConfig:
        wave = (wave_override or os.environ.get("IOT_SIM_WAVE", "all")).strip().lower()
        if wave not in {"all", "wave1", "wave2"}:
            raise ValueError(f"Unsupported wave {wave!r}; expected 'all', 'wave1', or 'wave2'")
        return cls(
            broker_host=os.environ.get("IOT_BROKER_HOST", ""),
            broker_port=int(os.environ.get("IOT_BROKER_PORT", "8883")),
            ca_cert_path=os.environ.get("IOT_CA_CERT_PATH", "./certs/AmazonRootCA1.pem"),
            client_cert_path=os.environ.get("IOT_CLIENT_CERT_PATH", "./certs/fleet-cert.pem"),
            client_key_path=os.environ.get("IOT_CLIENT_KEY_PATH", "./certs/fleet-private.key"),
            topic_prefix=os.environ.get("IOT_TOPIC_PREFIX", "factory/telemetry").strip("/"),
            wave=wave,
            seed=int(os.environ.get("IOT_SIM_SEED", "20261201")),
        )

    def sensor_indices(self) -> range:
        if self.wave == "wave1":
            return range(1, 51)
        if self.wave == "wave2":
            return range(51, 101)
        return range(1, 101)
