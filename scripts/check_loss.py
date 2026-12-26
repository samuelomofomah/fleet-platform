#!/usr/bin/env python3
"""Compare what the gateway accepted with what Kafka stored. Any gap is data loss."""
import collections
import pathlib
import subprocess
import sys


def compare(accepted, stored):
    counts = collections.Counter(stored)
    return {"accepted": len(accepted), "stored": len(counts),
            "missing": sorted(set(accepted) - set(counts)),
            "duplicates": sum(counts.values()) - len(counts)}


def main(run_id):
    accepted = pathlib.Path(f"reports/{run_id}.accepted").read_text().split()
    if not accepted:
        sys.exit("nothing was accepted in that run, so there is nothing to check")
    dump = subprocess.run(["kubectl", "-n", "fleet", "exec", "deploy/fleet-state", "--",
                           "python", "-m", "fleet.dump", run_id],
                          check=True, capture_output=True, text=True).stdout.split()
    result = compare(accepted, dump)
    print(f"accepted by the gateway: {result['accepted']}")
    print(f"stored in Kafka:         {result['stored']}")
    print(f"duplicates in Kafka:     {result['duplicates']}  (the consumer drops these)")
    print(f"accepted but missing:    {len(result['missing'])}")
    if result["missing"]:
        print("first missing:", ", ".join(result["missing"][:5]))
        return 1
    print("No accepted reading was lost.")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
