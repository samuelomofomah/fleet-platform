#!/usr/bin/env python3
"""Turn Trivy scan results into an ordered patch list.

A CVSS score alone says how bad a bug could be. This adds three questions an
on-call engineer needs answered: is it being exploited (CISA KEV), how likely is
exploitation soon (EPSS), and what breaks if this component is hit (catalog.json).
"""
import argparse
import json
import pathlib
import sys
import urllib.request

KEV_URL = "https://www.cisa.gov/sites/default/files/feeds/known_exploited_vulnerabilities.json"
EPSS_URL = "https://api.first.org/data/v1/epss?cve="
TIERS = {"P0": "patch today", "P1": "within 72 hours", "P2": "monthly cycle", "P3": "track"}


def fetch(url):
    request = urllib.request.Request(url, headers={"User-Agent": "fleet-platform/1.0"})
    with urllib.request.urlopen(request, timeout=30) as response:
        return json.load(response)


def load_kev(path):
    data = json.loads(pathlib.Path(path).read_text()) if path else fetch(KEV_URL)
    return {v["cveID"] for v in data["vulnerabilities"]}


def load_epss(path, cves):
    if path:
        return json.loads(pathlib.Path(path).read_text())
    scores, cves = {}, sorted(c for c in cves if c.startswith("CVE-"))
    for i in range(0, len(cves), 80):
        for row in fetch(EPSS_URL + ",".join(cves[i:i + 80]))["data"]:
            scores[row["cve"]] = float(row["epss"])
    return scores


def dependents(name, components):
    """Everything that stops working, directly or indirectly, when `name` does."""
    found, queue = set(), [name]
    while queue:
        current = queue.pop()
        for other, spec in components.items():
            if current in spec["depends_on"] and other not in found:
                found.add(other)
                queue.append(other)
    return found - {name}


def owners(image, components):
    return [n for n, s in components.items() if any(m in image for m in s["image_match"])]


def tier(severity, in_kev, epss, exposed, blast):
    if in_kev and (exposed or blast >= 2):
        return "P0"
    if in_kev or (exposed and (severity == "CRITICAL" or (severity == "HIGH" and epss >= 0.1))):
        return "P1"
    if severity in ("CRITICAL", "HIGH"):
        return "P2"
    return "P3"


def rank(reports, components, kev, epss):
    rows = []
    for report in reports:
        image = report["ArtifactName"]
        names = owners(image, components)
        exposed = any(components[n]["internet_facing"] for n in names)
        blast = set().union(*(dependents(n, components) for n in names)) - set(names) if names else set()
        findings = {}
        for result in report.get("Results") or []:
            for v in result.get("Vulnerabilities") or []:
                cve = v["VulnerabilityID"]
                level = tier(v["Severity"], cve in kev, epss.get(cve, 0.0), exposed, len(blast))
                fixed = bool(v.get("FixedVersion")) or findings.get(cve, {}).get("fixed", False)
                findings[cve] = {"tier": level, "fixed": fixed, "kev": cve in kev,
                                 "epss": epss.get(cve, 0.0)}
        for level in TIERS:
            hits = {c: f for c, f in findings.items() if f["tier"] == level}
            if hits:
                top = sorted(hits, key=lambda c: (not hits[c]["kev"], -hits[c]["epss"], c))[:3]
                rows.append({"tier": level, "image": image, "component": "+".join(names) or "unmapped",
                             "exposed": exposed, "blast": sorted(blast), "count": len(hits),
                             "fixable": sum(f["fixed"] for f in hits.values()), "top": top})
    rows.sort(key=lambda r: (r["tier"], not r["exposed"], -len(r["blast"]), -r["count"], r["image"]))
    return rows


def render(rows):
    lines = ["| Tier | Component | Image | Internet-facing | Breaks if hit | CVEs | Fix available | Look at first |",
             "|---|---|---|---|---|---|---|---|"]
    for r in rows:
        lines.append(f"| {r['tier']} {TIERS[r['tier']]} | {r['component']} | {r['image']} | "
                     f"{'yes' if r['exposed'] else 'no'} | {', '.join(r['blast']) or 'nothing else'} | "
                     f"{r['count']} | {r['fixable']} | {', '.join(r['top'])} |")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("reports", nargs="+", help="Trivy JSON files")
    parser.add_argument("--catalog", default="catalog.json")
    parser.add_argument("--kev", help="offline copy of the CISA KEV JSON")
    parser.add_argument("--epss", help="offline JSON of {cve: score}")
    parser.add_argument("--gate", action="store_true", help="exit 1 when a fixable P0 exists")
    args = parser.parse_args(argv)
    components = json.loads(pathlib.Path(args.catalog).read_text())["components"]
    reports = [json.loads(pathlib.Path(p).read_text()) for p in args.reports]
    cves = {v["VulnerabilityID"] for r in reports for s in r.get("Results") or []
            for v in s.get("Vulnerabilities") or []}
    rows = rank(reports, components, load_kev(args.kev), load_epss(args.epss, cves))
    print(render(rows) if rows else "No known vulnerabilities found.")
    return 1 if args.gate and any(r["tier"] == "P0" and r["fixable"] for r in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
