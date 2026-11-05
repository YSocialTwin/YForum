#!/usr/bin/env bash
# Runs the checks of a phase gate and writes docs/gates/<gate>-report.md.
#
#   scripts/run_gate_tests.sh G1|G2|G3|G4|G5|G6|G7|G8|G9|G10|G11 [--no-report]
#
# Gates defined so far:
#   G1  (automatic) empty cycle with 1 and 3 clients on a local Ray cluster, the checks the CI runs (lint, tests
#       marked unit or integration), provenance and independence tests, offline validation of the example,
#       no orphan Ray process afterwards. Go when every check passes; no-go on a forbidden import or an orphan.
#       Writes docs/gates/G1-report.md.
#   G2  (person) data model: lint, the CI tests with the reference and PostgreSQL when available, schema diff, migration
#       tests, configuration, YWeb compatibility, ray regression. Collects the evidence and never decides: exit 0 means
#       the automatic checks passed, not that G2 is approved. Writes docs/gates/G2-report.md.
#   G3  (person) server services and action processors: CI tests, golden replay of every F3 route, ported tests, property
#       and concurrent-writer tests, parity_status, provenance, ray. Never decides: the outcome line is "in attesa della
#       persona" and exit 0 means only that the automatic checks passed. Writes docs/gates/G3-report.md.
#   G4  (automatic) recommenders: CI tests (differential on 100 and 1,000 users and on the reduced real dataset), golden replay of
#       the F4 routes, recommender tests, the 10,000-user differential (or the file YF_G4_DIFF_REPORT), the /read timing
#       against the reference (D-7), tie-break documentation, provenance, ray. "superato" only when every criterion is met
#       and no deviation of F4 is open, else "non superato" with the reasons; exit 0 only for "superato". Writes
#       docs/gates/G4-report.md.
#   G5  (automatic) client and rule-based agents: CI tests, ported tests, 1,000 agents x 7 days at 1 (in segments, with restart),
#       2 and 4 clients, fixed-seed reproducibility, a follow run, the mini-campaign against the reference at 20 seeds per
#       stack (reference runs included), throughput and scaling (D-7), Ray tests. "superato" only when every criterion is met
#       and no deviation of F5 is open. Resumable with YF_G5_STATE=<folder>. Writes docs/gates/G5-report.md.
#   G6  (person) LLM layer and language-model agents: prompt hash equivalence, ported tests, the 100 x 3 pilot on both stacks,
#       the blind-reading material (20 + 20 threads, docs/pilot.md). Never says "superato": the outcome is "in attesa della
#       persona" when the automatic criteria pass. Resumable with YF_G6_STATE=<folder>. Writes docs/gates/G6-report.md.
#   G8  (automatic) interests, opinion dynamics, stress/reward, churn, voting: formulas by hash and by values, routes, trajectories,
#       ported tests, pilot. Writes docs/gates/G8-report.md (YF_G8_STATE=<folder> to resume).
#   G9  (automatic) agent memory and decision log: ported tests, the /memory/* routes against the reference, the scripted memory
#       scenario (recall of Italian >= 80% of English needs Ollama + embeddinggemma: YF_G9_LLM_URL), pilot with memory on.
#       Writes docs/gates/G9-report.md (YF_G9_STATE=<folder> to resume).
#   G10 (automatic) news (RSS) and images: ported tests, the feed reader on recorded feeds (no network) against the reference
#       reader, the seven news/image routes against the reference server and golden replay, dedupe of links in a round.
#       Writes docs/gates/G10-report.md (YF_G10_STATE=<folder> to resume).
#   G11 (the person's gate) federation and human participants: the ported federation tests (they need the optional SDK
#       ysocial_federation and are SKIPPED without it), the /federation/* routes against the reference, the human gateway
#       (acceptance, human and agent give the same effect, security matrix), a World Simulation of two platforms (YForum +
#       YSimulator, 100 agents, 3 days, stub). Says "in attesa della persona" when the automatic criteria pass, never "superato".
#       Writes docs/gates/G11-report.md (YF_G11_STATE=<folder> to resume).
#   G7  (automatic) annotations: ported tests, differential of /get_sentiment and of the annotation rows, annotation_parity on a
#       fixed corpus of EN/IT texts, the stub pilot with the constraints of the annotation tables compared with the reference.
#       "superato" only if annotation_parity was EXECUTED with detoxify and torch installed and reports 0 differences; with
#       them missing the toxicity part is SKIPPED and the outcome is "aperto" (the report says what to run). Resumable with
#       YF_G7_STATE=<folder>. Writes docs/gates/G7-report.md.
#   (PostgreSQL: YFORUM_TEST_POSTGRES_URL, else a throw-away cluster is started and stopped; YFORUM_REF_DBS: folder of
#   reference experiment databases.)
#
# Environment: PYTHON (default python3); YFORUM_REF_ROOT (folder with the YSimulator/ and YDating/ checkouts: when it
# is set the provenance tests also compare the origin hashes with the real files, otherwise those cases are skipped).
# Resumable gates (G4-G11, YF_G<n>_STATE=<folder>) resume only the steps that passed; failed steps run again unless
# YF_GATE_KEEP_FAILED=1, and only for the same commit.
# Preflight (scripts/gate_preflight.py) runs first: Python >= 3.10 and the modules of requirements-dev.txt and
# requirements-reference.txt; exit 3 with one message when the environment is not ready (nothing runs, no report is written).
# Exit code: 0 go, 1 no-go, 2 usage error, 3 environment not ready. Needs no input while it runs.
set -uo pipefail

repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$repo"
PY="${PYTHON:-python3}"
export RAY_AUTH_MODE="${RAY_AUTH_MODE:-disabled}"

usage() { sed -n 2,49p "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'; }

gate="" report=1
for arg in "$@"; do
  case "$arg" in
    -h|--help) usage; exit 0 ;;
    --no-report) report=0 ;;
    G*) gate="$arg" ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done
[ -n "$gate" ] || { usage >&2; exit 2; }
case "$gate" in G1|G2|G3|G4|G5|G6|G7|G8|G9|G10|G11) ;; *) echo "gate $gate is not defined yet (defined: G1, G2, G3, G4, G5, G6, G7, G8, G9, G10, G11)" >&2; exit 2 ;; esac

# preflight: the interpreter, the modules, the endpoint of a real model: one clear message and exit before anything runs
# (no report is written, so a committed report is never overwritten by an environment failure)
"$PY" "$repo/scripts/gate_preflight.py" "$gate" || exit 3

work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT
rows="$work/rows.md"       # the table of criteria
evidence="$work/evidence.md"
: > "$rows"; : > "$evidence"
nogo=0

last_line() { grep -E "passed|failed|error" "$1" | tail -1; }

# check <name> <criterion> <logfile> <command...>: runs the command, records PASS or FAIL with its last summary line
check() {
  local name="$1" criterion="$2" log="$work/$1.log"; shift 2
  echo "[$name] running..."
  if "$@" > "$log" 2>&1; then status=PASS; else status=FAIL; nogo=1; fi
  local summary; summary="$(last_line "$log")"; summary="${summary:-$(tail -1 "$log")}"
  summary="$(echo "$summary" | sed 's/^=* *//; s/ *=*$//')"
  echo "| $criterion | $status | \`$summary\` |" >> "$rows"
  echo "[$name] $status: $summary"
  if [ "$status" = FAIL ]; then
    {
      echo "### $name"
      # the failing tests by name and the assertion lines, so a failure is diagnosable from the report alone
      local failing; failing="$(grep -E '^(FAILED|ERROR) ' "$log" | cut -c1-400 | head -30)"
      if [ -n "$failing" ]; then echo "Failing tests:"; echo '```'; echo "$failing"; echo '```'; fi
      local asserts; asserts="$(grep -E '^E  +' "$log" | cut -c1-300 | head -30)"
      if [ -n "$asserts" ]; then echo "Assertion lines:"; echo '```'; echo "$asserts"; echo '```'; fi
      echo "Last lines of the output:"; echo '```'; tail -40 "$log"; echo '```'
    } >> "$evidence"
  fi
}

ray_pids() { "$PY" -c "from tests.ray_helpers import ray_processes; print(' '.join(str(p) for p in sorted(ray_processes())))"; }

commit="$(git rev-parse --short HEAD 2>/dev/null || echo unknown)"
dirty=""; [ -n "$(git status --porcelain --untracked-files=no -- . ':!docs/gates' 2>/dev/null)" ] && dirty=" (working tree with uncommitted changes)"
before="$(ray_pids)"

if [ "$gate" = "G2" ]; then . "$repo/scripts/gate_g2.sh"; exit $?; fi
if [ "$gate" = "G3" ]; then . "$repo/scripts/gate_g3.sh"; exit $?; fi
if [ "$gate" = "G4" ]; then . "$repo/scripts/gate_g4.sh"; exit $?; fi
if [ "$gate" = "G5" ]; then . "$repo/scripts/gate_g5.sh"; exit $?; fi
if [ "$gate" = "G6" ]; then . "$repo/scripts/gate_g6.sh"; exit $?; fi
if [ "$gate" = "G7" ]; then . "$repo/scripts/gate_g7.sh"; exit $?; fi
if [ "$gate" = "G8" ]; then . "$repo/scripts/gate_g8.sh"; exit $?; fi
if [ "$gate" = "G9" ]; then . "$repo/scripts/gate_g9.sh"; exit $?; fi
if [ "$gate" = "G10" ]; then . "$repo/scripts/gate_g10.sh"; exit $?; fi
if [ "$gate" = "G11" ]; then . "$repo/scripts/gate_g11.sh"; exit $?; fi

check lint "Lint as in the CI (flake8, black, isort)" bash -c "
  $PY -m flake8 YForum run_server.py run_client.py run_offline_gateway.py --count --select=E9,F63,F7,F82 &&
  $PY -m black --check -q YForum tests scripts run_server.py run_client.py run_offline_gateway.py &&
  $PY -m isort --check-only -q YForum tests scripts run_server.py run_client.py run_offline_gateway.py && echo 'lint passed'"
check ci "Tests the CI runs (markers unit and integration, no cluster)" $PY -m pytest -q -p no:cacheprovider -m "unit or integration"
check provenance "Provenance tests (hashes of the copied files, table)" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py -rs
check independence "Independence test: no run-time import of YSimulator, y_web, y_server, y_client" $PY -m pytest -q -p no:cacheprovider tests/test_independence.py
check validate "Offline validation of example/empty_cycle" bash -c "$PY -m YForum.cli.validate --config example/empty_cycle && echo '1 passed (valid)'"
check ray "Empty cycle on local Ray with 1 and 3 clients, resume, run_local.sh (marker ray)" $PY -m pytest -p no:cacheprovider -m ray -v

# orphan check: any Ray process that was not there before the gate and is still there after the tests (the ray tests
# also check this per run; this one covers the whole gate)
echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then
  echo "| No orphan Ray process after the gate | PASS | \`0 new Ray processes\` |" >> "$rows"; echo "[orphans] PASS"
else
  echo "| No orphan Ray process after the gate | FAIL | \`new Ray processes still running: $orphans\` |" >> "$rows"; nogo=1; echo "[orphans] FAIL:$orphans"
fi

ref_note="the origin hashes were compared with the reference checkouts"
if grep -q "is not checked out" "$work/provenance.log"; then
  ref_note="the reference checkouts were not available: only the hashes recorded in docs/provenance.md were checked (set YFORUM_REF_ROOT to compare with the real files)"
fi
ray_detail="$(grep -E "PASSED|FAILED|ERROR" "$work/ray.log" | sed 's/ *\[ *[0-9]*%\]//' | sed 's/^/- `/; s/$/`/')"
parity="$($PY scripts/parity_status.py 2>&1)"

verdict=GO; [ "$nogo" -eq 0 ] || verdict="NO-GO"
if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G1 (automatico)"
    echo
    echo "Esito: **$verdict**. Fase F1: scheletro del repository e ciclo vuoto. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G1\`; non si modifica a mano."
    echo
    echo "## Criteri del piano"
    echo
    echo "| Criterio | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "Go se: la run vuota passa a 1 e a 3 client, la CI è verde, i test di provenienza e di non-dipendenza passano."
    echo "No-go se: compare un import runtime vietato o un processo Ray orfano."
    echo
    echo "## Run vuota con Ray"
    echo
    echo "$ray_detail"
    echo
    echo "## Note"
    echo
    echo "- Provenienza: $ref_note."
    echo "- La CI di GitHub esegue gli stessi comandi di lint e di test (\`.github/workflows/ci.yml\`); qui sono eseguiti in locale, non su GitHub."
    echo "- I test marcati \`ray\` restano fuori dalla CI, come da convenzione."
    echo
    echo "## Avanzamento per fase (\`scripts/parity_status.py\`)"
    echo
    echo '```'
    echo "$parity"
    echo '```'
    if [ -s "$evidence" ]; then echo; echo "## Dettaglio dei fallimenti"; echo; cat "$evidence"; fi
    echo
    echo "## Come rieseguirlo"
    echo
    echo '```bash'
    echo "pip install -r requirements-dev.txt"
    echo "scripts/run_gate_tests.sh G1"
    echo '```'
  } > "docs/gates/G1-report.md"
  echo "report: docs/gates/G1-report.md"
fi
echo "G1: $verdict"
[ "$verdict" = GO ]
