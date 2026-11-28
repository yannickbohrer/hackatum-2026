"""Dev-tool long-list (ADR 0013): marks well-known dev tools, never product infrastructure."""

import pytest

from faultline import devtools


@pytest.mark.parametrize("names, tool", [
    (["docker.io/grafana/grafana:${GRAFANA_VERSION}"], "Grafana"),
    (["docker.io/prom/prometheus:x"], "Prometheus"),
    (["axllent/mailpit"], "Mailpit"),
    (["jhipster/jhipster-registry"], "JHipster Registry"),
    (["bitnamilegacy/moodle"], "Moodle"),
    (["jenkins", "./jenkins"], "Jenkins"),                       # compose service name + build path
    (["@storybook/angular"], "Storybook"),
    (["org.seleniumhq.selenium:selenium-java"], "Selenium"),
    (["docker.io/grafana/loki:3"], "Loki"),                      # longest match wins over Grafana
    (["grafana/k6"], "k6"),
    (["docker.io/jhipster/jhipster-registry:${JHIPSTER_REGISTRY_VERSION}"], "JHipster Registry"),
])
def test_positive(names, tool):
    m = devtools.match(*names)
    assert m is not None and m["tool"] == tool


@pytest.mark.parametrize("name", [
    "postgres", "docker.io/library/postgres:16", "valkey/valkey", "nginx",
    "docker.io/library/nginx:${NGINX_VERSION}", "cr.weaviate.io/semitechnologies/weaviate",
    "ollama/ollama", "org.postgresql:postgresql", "rxjs", "mysql", "redis", "ak67", "artemis-app",
    "ghcr.io/ls1intum/artemis",
])
def test_negative(name):
    assert devtools.match(name) is None


def test_deterministic_and_sorted():
    names = [t["tool"] for t in devtools.tools()]
    assert names == sorted(names)
    assert len(names) >= 80
    assert devtools.match("grafana/loki") == devtools.match("grafana/loki")
