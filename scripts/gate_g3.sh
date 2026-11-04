# Gate G3 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G3 is a gate for a PERSON: this script collects the evidence and never decides. Exit 0 = the automatic checks passed.
# The report never says approvato or go: it says "in attesa della persona".

if "$PY" -m black --version >/dev/null 2>&1 && "$PY" -m isort --version >/dev/null 2>&1 && "$PY" -m flake8 --version >/dev/null 2>&1; then
  check lint "Lint come nella CI (flake8, black, isort)" bash -c "
    $PY -m flake8 YForum run_server.py run_client.py run_offline_gateway.py --count --select=E9,F63,F7,F82 &&
    $PY -m black --check -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py &&
    $PY -m isort --check-only -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py && echo 'lint passed'"
else
  echo "| Lint come nella CI (flake8, black, isort) | SALTATO | \`strumenti di lint non installati in questo ambiente\` |" >> "$rows"
fi
check ci "Test della CI (marker unit e integration)" $PY -m pytest -q -p no:cacheprovider -m "unit or integration" -rs
check golden "Replay delle tracce d'oro di tutte le rotte di F3 (id mappati, corpo esatto, database finale)" bash -c "
  $PY -m pytest -q -p no:cacheprovider tests/test_golden_replay.py tests/test_route_client.py &&
  $PY scripts/golden_replay_summary.py > '$work/golden_summary.txt' && tail -3 '$work/golden_summary.txt'"
check ported "Test portati dal riferimento (report, moderazione, messaggi di sistema, contratti dei contenuti)" $PY -m pytest -q -p no:cacheprovider tests/test_report.py tests/test_system_messages.py tests/test_forum_content_contracts.py tests/test_user_service.py tests/test_post_service.py tests/test_reaction.py tests/test_follow.py tests/test_action_router.py
check properties "Test di proprieta e scrittori concorrenti (Hypothesis derandomizzato, thread in parallelo)" $PY -m pytest -q -p no:cacheprovider tests/test_thread_properties.py tests/test_concurrent_writers.py
check parity "parity_status: nessuna rotta di una fase chiusa e rossa" bash -c "$PY scripts/parity_status.py > '$work/parity_table.txt'; rc=\$?; echo \"\$(grep -c ' verde ' '$work/parity_table.txt') routes verde, \$(grep -c 'non ancora' '$work/parity_table.txt') non ancora\"; grep -m1 'Routes covered' '$work/parity_table.txt'; exit \$rc"
check provenance "Provenienza e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs
check ray "Scrittori su due attori Ray e regressione G1/G2 (marker ray)" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

ci_line="$(last_line "$work/ci.log")"; ray_line="$(last_line "$work/ray.log")"
parity="$($PY scripts/parity_status.py 2>&1)"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
f3_routes="$($PY scripts/parity_status.py --json | $PY -c "import json,sys; d=json.load(sys.stdin); r=[x for x in d['routes'] if x['phase']=='F3']; print(len(r), sum(1 for x in r if x['tests']))")"
later_bad="$($PY scripts/parity_status.py --json | $PY -c "import json,sys; d=json.load(sys.stdin); st={p['phase']:p['status'] for p in d['phases']}; print(sum(1 for x in d['routes'] if st[x['phase']]=='da fare' and x['status']!='non ancora'))")"
golden="$($PY scripts/golden_replay_summary.py --json 2>/dev/null | $PY -c "
import json,sys
d=json.load(sys.stdin); g=d['groups'].values()
print(sum(x['replayed'] for x in g), sum(x['pass'] for x in g), sum(x['deviating'] for x in g), sum(x['unexplained'] for x in g))")"
set -- $golden; replayed="${1:-?}"; gpass="${2:-?}"; gdev="${3:-?}"; gunx="${4:-?}"
deviations="$(grep -c '^| DV-' docs/parity/deviations.md)"
dv_open="$(grep '^| DV-' docs/parity/deviations.md | grep -c 'awaiting person')"
outcome="in attesa della persona"

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G3 (persona)"
    echo
    echo "Esito di G3: **$outcome**."
    echo
    echo "Controlli automatici: **$auto**. Fase F3: servizi server e processori di azione (nucleo). Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G3\`; non si modifica a mano. G3 è un gate **della persona**: lo script raccoglie le evidenze e non decide. Un esito PASS dei controlli automatici non è un'approvazione."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "## Criteri di G3, uno per uno"
    echo
    echo "| Criterio | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| Tutte le rotte di F3 passano il replay delle tracce d'oro | verificato dal codice | $replayed passi riprodotti, $gpass uguali al riferimento, $gdev con deviazione dichiarata, $gunx non spiegati (\`scripts/golden_replay_summary.py\`, \`tests/test_golden_replay.py\`) |"
    echo "| Tutte le rotte di F3 hanno test portati o scritti | verificato dal codice | (rotte di F3, con almeno un test): $f3_routes, tabella per rotta in fondo; mappa in \`docs/parity/route_tests.csv\` |"
    echo "| I test portati dal riferimento passano | verificato dal codice | riga \"Test portati\" sopra |"
    echo "| Le deviazioni sono elencate e riviste | **APERTO, tocca alla persona** | $deviations voci in \`docs/parity/deviations.md\`, $dv_open in attesa della persona |"
    echo "| \`parity_status\` mostra \"non ancora\" solo per le fasi successive | verificato dal codice | rotte di fasi \"da fare\" non marcate \"non ancora\": $later_bad |"
    echo "| Proprietà e scrittori concorrenti | verificato dal codice | riga \"Test di proprieta\" sopra |"
    echo "| Decisioni aperte | **APERTO, tocca alla persona** | Q-22 (ultimo arco per \`seq\`, provvisoria A) e Q-23 (follow invertito e \`username\` di \`/followers\`, raccomandazione A) in \`docs/decisions.md\` |"
    echo "| Approvazione di G3 | **in attesa della persona** | nessuna approvazione registrata; F4 non è iniziata |"
    echo
    echo "## Note"
    echo
    echo "- Test CI: \`$ci_line\`. Test Ray: \`$ray_line\`."
    echo "- Se la riga di lint è SALTATO, black, isort e flake8 non erano installati dove il gate è stato eseguito."
    echo "- I test marcati \`ray\` restano fuori dalla CI."
    echo
    echo "## Avanzamento per fase e per rotta (\`scripts/parity_status.py\`)"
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
    echo "export YFORUM_REF_ROOT=<cartella con i checkout di riferimento>   # opzionale"
    echo "scripts/run_gate_tests.sh G3"
    echo '```'
  } > docs/gates/G3-report.md
  echo "report: docs/gates/G3-report.md"
fi
echo "G3 automatic checks: $auto (the gate itself is the person's)"
[ "$auto" = PASS ]
