#!/bin/bash
# S0, S1, S2 one after another (docs/se/05-performance-test-plan.md §3.3), two quiet minutes between them so the card
# goes idle (§6). Runs in a container on the public service's network; see README.md. A scenario that a stop
# condition ended (exit 3) ends the chain.
set -u
mkdir -p /perf/out
for s in s0 s1 s2; do
  python /perf/loadtest.py run --scenario "$s" --pool /perf/pool.json --out "/perf/out/load_$s.jsonl" || exit $?
  if [ "$s" != s2 ]; then sleep 120; fi
done
echo "S0、S1、S2 全部做完"
