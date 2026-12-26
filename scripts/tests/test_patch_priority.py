import json
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).parents[1]))
import patch_priority as pp  # noqa: E402

COMPONENTS = json.loads((pathlib.Path(__file__).parents[2] / "catalog.json").read_text())["components"]


def report(image, *vulns):
    return {"ArtifactName": image, "Results": [{"Vulnerabilities": [
        {"VulnerabilityID": c, "Severity": s, "FixedVersion": f} for c, s, f in vulns]}]}


def test_blast_radius_is_transitive():
    assert pp.dependents("kafka", COMPONENTS) == {"ingest", "fleet-state", "gateway", "customers"}
    assert pp.dependents("grafana", COMPONENTS) == set()


def test_exploited_high_in_kafka_beats_unexploited_critical_in_grafana():
    rows = pp.rank([report("grafana/grafana:1", ("CVE-1", "CRITICAL", "2")),
                    report("quay.io/strimzi/kafka:1", ("CVE-2", "HIGH", "2"))],
                   COMPONENTS, kev={"CVE-2"}, epss={})
    assert [(r["tier"], r["component"]) for r in rows] == [("P0", "kafka"), ("P2", "grafana")]


def test_tiers():
    assert pp.tier("HIGH", False, 0.2, True, 0) == "P1"
    assert pp.tier("HIGH", False, 0.01, True, 0) == "P2"
    assert pp.tier("MEDIUM", True, 0, False, 0) == "P1"
    assert pp.tier("LOW", False, 0.9, True, 9) == "P3"


def test_same_cve_in_two_packages_counts_once():
    rows = pp.rank([report("fleet-services:1", ("CVE-3", "HIGH", ""), ("CVE-3", "HIGH", "1.1"))],
                   COMPONENTS, set(), {})
    assert (rows[0]["count"], rows[0]["fixable"]) == (1, 1)


def test_gate(tmp_path):
    files = {"r": report("fleet-services:1", ("CVE-9", "HIGH", "2")),
             "k": {"vulnerabilities": [{"cveID": "CVE-9"}]}, "e": {}}
    for name, data in files.items():
        (tmp_path / name).write_text(json.dumps(data))
    catalog = str(pathlib.Path(__file__).parents[2] / "catalog.json")
    base = [str(tmp_path / "r"), "--catalog", catalog, "--epss", str(tmp_path / "e")]
    assert pp.main(base + ["--kev", str(tmp_path / "k"), "--gate"]) == 1
    (tmp_path / "k").write_text('{"vulnerabilities": []}')
    assert pp.main(base + ["--kev", str(tmp_path / "k"), "--gate"]) == 0
