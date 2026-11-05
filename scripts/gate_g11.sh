# Gate G11 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G11 is the PERSON'S gate (federation and human participants; the gateway is a security surface). The script evaluates the
# automatic criteria and says "in attesa della persona" when they pass; it never says "superato": that is the person's word.
# Automatic criteria: the ported federation tests pass (12 files: server, client, gateway; they need the optional SDK
# ysocial_federation and are SKIPPED without it, which the report says), the five /federation/* routes answer as the
# reference (differential), a person and an agent that do the same action get the same effect on the database, the
# offline gateway applies the same rules as the online one, the security matrix finds no field that a person can set and an
# agent cannot (No-go otherwise), and a World Simulation of two platforms (YForum + YSimulator, 100 agents, 3 days, stub)
# concludes with cross-posts in both directions. The person's part: to have reviewed the gateway (docs/gates/G11-security-review.md).
# "non superato" when an automatic check fails. Rollback: federation and human participation are off by configuration.
# YF_G11_STATE=<folder> makes the steps resumable.
state="${YF_G11_STATE:-}"; [ -z "$state" ] || mkdir -p "$state"
runs="${YF_G11_RUNS:-${state:+$state/runs}}"; runs="${runs:-$work/runs}"; mkdir -p "$runs"
refroot="${YFORUM_REF_ROOT:-$(cd "$repo/.." && pwd)}"
world_timeout="${YF_G11_WORLD_TIMEOUT:-170}"
rcheck() {
  local name="$1"
  # only PASS rows are resumed: a failed step runs again (YF_GATE_KEEP_FAILED=1 keeps it, for debugging)
  if [ -n "$state" ] && [ -f "$state/$name.fail" ] && [ "${YF_GATE_KEEP_FAILED:-0}" != 1 ]; then
    rm -f "$state/$name.row" "$state/$name.log" "$state/$name.fail" "$state/$name.ev"
  fi
  # a passed row is resumed only for the same commit (a row of an older commit is stale and runs again)
  if [ -n "$state" ] && [ -f "$state/$name.row" ] && [ "$(cat "$state/$name.commit" 2>/dev/null)" != "$commit$dirty" ]; then
    rm -f "$state/$name.row" "$state/$name.log" "$state/$name.fail" "$state/$name.ev"
  fi
  if [ -n "$state" ] && [ -f "$state/$name.row" ]; then
    cat "$state/$name.row" >> "$rows"; cp "$state/$name.log" "$work/$name.log" 2>/dev/null || true
    if [ -f "$state/$name.fail" ]; then nogo=1; cat "$state/$name.ev" >> "$evidence"; fi
    echo "[$name] resumed from $state"; return 0
  fi
  local rows_before evidence_before; rows_before="$(wc -l < "$rows")"; evidence_before="$(wc -c < "$evidence")"
  check "$@"
  if [ -n "$state" ]; then
    echo "$commit$dirty" > "$state/$name.commit"
    tail -n +"$((rows_before + 1))" "$rows" > "$state/$name.row"; cp "$work/$name.log" "$state/$name.log" 2>/dev/null || true
    if tail -1 "$state/$name.row" | grep -q '| FAIL |'; then
      : > "$state/$name.fail"; tail -c +"$((evidence_before + 1))" "$evidence" > "$state/$name.ev"
    fi
  fi
}

# the optional SDK (installed, or in YFORUM_REF_ROOT/YFederation) and the second platform of the World Simulation
sdk_present=no
if YFORUM_REF_ROOT="$refroot" "$PY" -c "from tests.support import federation_sdk; raise SystemExit(0 if federation_sdk.available() else 1)" >/dev/null 2>&1; then sdk_present=yes; fi
sim_present=no; [ -f "$refroot/YSimulator/run_server.py" ] && sim_present=yes
if [ "$sdk_present" = yes ]; then
  echo "| SDK ysocial_federation (opzionale) | PASS | \`presente\` |" >> "$rows"
else
  echo "| SDK ysocial_federation (opzionale) | SALTATO | \`non installato e non in \$YFORUM_REF_ROOT/YFederation: i test di federazione si saltano\` |" >> "$rows"
fi

if "$PY" -m black --version >/dev/null 2>&1 && "$PY" -m isort --version >/dev/null 2>&1 && "$PY" -m flake8 --version >/dev/null 2>&1; then
  rcheck lint "Lint come nella CI (flake8, black, isort)" bash -c "
    $PY -m flake8 YForum run_server.py run_client.py run_offline_gateway.py run_gateway.py --count --select=E9,F63,F7,F82 &&
    $PY -m black --check -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py run_gateway.py &&
    $PY -m isort --check-only -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py run_gateway.py && echo 'lint passed'"
else
  echo "| Lint come nella CI (flake8, black, isort) | SALTATO | \`strumenti di lint non installati in questo ambiente\` |" >> "$rows"
fi
rcheck ported "Test di federazione portati (12 file: server, client, gateway; si saltano senza SDK)" bash -c "$PY -m pytest -q -p no:cacheprovider -rs tests/test_federation_bus.py tests/test_federation_clock.py tests/test_federation_bindings.py tests/test_federation_crosspost_content.py tests/test_federation_agent_crosspost.py tests/test_federation_gateway.py tests/test_client_federation.py tests/test_client_federation_agent_crosspost.py tests/test_client_federation_crosspost_content.py tests/test_client_federation_decision.py tests/test_client_federation_same_platform.py tests/test_client_web_federation.py"
rcheck differential "Differenziale contro il server del riferimento: le cinque rotte /federation/* (risposte e stato)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_federation_differential.py
rcheck acceptance "Accettazione di docs/human-gateway.md: ciò che il documento promette è ciò che il gateway fa (HTTP e modalità offline)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_human_gateway_acceptance.py
rcheck parity_ha "Un umano e un agente eseguono la stessa azione e ottengono lo stesso effetto sul database" $PY -m pytest -q -p no:cacheprovider -rs tests/test_human_agent_parity.py
rcheck security "Matrice di sicurezza del gateway: nessun campo riservato agli agenti può essere impostato da un umano (gateway e server, con hypothesis)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_human_gateway_security.py
rcheck hashes "G6 ancora vero: hash dei prompt resi uguali a quelli del riferimento (tests/golden/prompt_hashes.json)" $PY -m pytest -q -p no:cacheprovider tests/test_prompt_equivalence.py tests/test_prompt_render_equivalence.py -rs
rcheck golden "Replay delle tracce d'oro delle rotte delle fasi precedenti (federazione spenta: nessun cambiamento, INV-01)" $PY -m pytest -q -p no:cacheprovider -rs tests/test_golden_replay.py
if [ "$sdk_present" = yes ] && [ "$sim_present" = yes ]; then
  rcheck world "World Simulation di due piattaforme (YForum + YSimulator, 100 agenti, 3 giorni, stub): conclude, cross-post nelle due direzioni, nessuna violazione INV-02/04/05" bash -c "
    rm -rf '$runs/world'
    YFORUM_REF_ROOT='$refroot' $PY scripts/federation_world_run.py run --out '$runs/world' --agents 100 --days 3 --timeout '$world_timeout' > '$runs/world.out' 2>&1; rc=\$?
    if [ \$rc -eq 0 ]; then
      $PY - <<'PYEOF'
import json, sys
r = json.load(open('$runs/world/world_report.json'))
c = r['coordinator']['crossposts_carried']
print('world run passed: forum->hpc %d, hpc->forum %d cross-posts carried; materialised forum %d, hpc %d' % (
    c.get('forum->hpc', 0), c.get('hpc->forum', 0),
    sum(r['members']['forum']['materialised'].values()), sum(r['members']['hpc']['materialised'].values())))
sys.exit(0 if r['checks']['ok'] else 1)
PYEOF
    else
      tail -5 '$runs/world.out'; echo 'world run failed'; exit \$rc
    fi"
else
  echo "| World Simulation di due piattaforme (YForum + YSimulator, 100 agenti, 3 giorni) | SALTATO | \`serve l'SDK (sdk: $sdk_present) e il checkout di YSimulator in \$YFORUM_REF_ROOT (presente: $sim_present)\` |" >> "$rows"
fi
rcheck ci_a "Test della CI, parte A (marker unit e integration)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[a-c]*.py)"
rcheck ci_b "Test della CI, parte B" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[d-q]*.py | grep -v test_recsys_differential)"
rcheck ci_b2 "Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '100_users or redis'"
rcheck ci_c "Test della CI, parte C" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[r-z]*.py | grep -v test_recsys_differential)"
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza (l'SDK resta opzionale)" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs
rcheck parity "parity_status: nessuna rotta di una fase chiusa e rossa" bash -c "$PY scripts/parity_status.py > '$work/parity_table.txt'; rc=\$?; echo \"\$(grep -c ' verde ' '$work/parity_table.txt') routes verde, \$(grep -c 'non ancora' '$work/parity_table.txt') non ancora\"; exit \$rc"
rcheck ray "Test su Ray (marker ray, un cluster alla volta): G1-G11" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

f11_open_ids="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person\|in attesa della persona' | grep '(F11)' | grep -oE '^\| DV-[0-9]+' | sed 's/| //' | tr '\n' ' ')"
g7_state="$(grep -m1 -oE 'Esito di G7: \*\*[a-z ]+\*\*' docs/gates/G7-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
g8_state="$(grep -m1 -oE 'Esito di G8: \*\*[a-z ]+\*\*' docs/gates/G8-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
g9_state="$(grep -m1 -oE 'Esito di G9: \*\*[a-z ]+\*\*' docs/gates/G9-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
g10_state="$(grep -m1 -oE 'Esito di G10: \*\*[a-z ]+\*\*' docs/gates/G10-report.md 2>/dev/null | sed 's/.*\*\*\(.*\)\*\*/\1/')"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
if [ "$auto" != PASS ]; then outcome="non superato"; else outcome="in attesa della persona"; fi
crit() { grep "$1" "$rows" | grep -q '| PASS |' && echo soddisfatto || echo "NON eseguito o non soddisfatto"; }
sdkcrit() { [ "$sdk_present" = yes ] && crit "$1" || echo "NON eseguito (senza SDK i test si saltano)"; }

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G11 (della persona)"
    echo
    echo "Esito di G11: **$outcome**. Controlli automatici: **$auto**. Fase F11: federazione e partecipanti umani. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G11\`; non si modifica a mano. G11 è il gate della persona: lo script valuta i criteri automatici e non dice mai \"superato\", che è la parola della persona dopo aver rivisto il gateway (superficie di sicurezza, \`docs/gates/G11-security-review.md\`). Se un umano può impostare un campo riservato agli agenti, o un controllo automatico fallisce, l'esito è \"non superato\"."
    echo
    echo "F11 è stata avviata su istruzione della persona (2026-11-05) con G7, G8, G9 e G10 ancora aperti (G7: **${g7_state:-sconosciuto}**, G8: **${g8_state:-sconosciuto}**, G9: **${g9_state:-sconosciuto}**, G10: **${g10_state:-sconosciuto}**): G11 non cambia il loro stato."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "## Criteri di G11, uno per uno"
    echo
    echo "| Criterio | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| I test portati passano (12 file di federazione) | $(sdkcrit 'Test di federazione portati') | \`tests/test_federation_*.py\`, \`tests/test_client_federation*.py\`, \`tests/test_client_web_federation.py\` |"
    echo "| Le cinque rotte /federation/* rispondono come il riferimento | $(sdkcrit 'Differenziale contro') | \`tests/test_federation_differential.py\`, \`docs/parity/golden-exclusions.md\` |"
    echo "| Un umano e un agente ottengono lo stesso effetto sul database | $(crit 'Un umano e un agente') | \`tests/test_human_agent_parity.py\` |"
    echo "| A server fermo il gateway offline applica le stesse regole | $(crit 'Accettazione di docs') | \`tests/test_human_gateway_acceptance.py\`, \`run_offline_gateway.py\` |"
    echo "| Nessun umano può impostare un campo riservato agli agenti (No-go altrimenti) | $(crit 'Matrice di sicurezza') | \`tests/test_human_gateway_security.py\`, \`docs/gates/G11-security-review.md\` |"
    echo "| La corsa in World Simulation conclude (forum + YSimulator, 100 agenti, 3 giorni, cross-post nelle due direzioni) | $(crit 'World Simulation di due') | \`scripts/federation_world_run.py\`; cartella delle esecuzioni (\`YF_G11_RUNS\`, di norma \`\$YF_G11_STATE/runs\`) |"
    echo "| G6 ancora vero: hash dei prompt uguali a quelli del riferimento | $(crit 'G6 ancora vero') | \`tests/test_prompt_equivalence.py\` |"
    echo "| Federazione spenta: nessun cambiamento (INV-01) | $(crit 'Replay delle tracce') | \`tests/test_golden_replay.py\`, \`tests/test_independence.py\` |"
    echo "| La persona ha rivisto il gateway (superficie di sicurezza) | **in attesa della persona** | \`docs/gates/G11-security-review.md\`: azioni, campi ammessi e riservati, limiti, identità, matrice di prova, domande aperte |"
    echo "| Nessuna deviazione di F11 in attesa | $([ -z "$f11_open_ids" ] && echo "nessuna in attesa" || echo "**in attesa della persona**") | ${f11_open_ids:-nessuna}: \`docs/parity/deviations.md\` |"
    echo
    echo "## Che cosa è stato eseguito e che cosa no"
    echo
    echo "- SDK \`ysocial_federation\`: **$sdk_present**; checkout di YSimulator: **$sim_present**. Senza l'SDK il runtime funziona e i test di federazione si saltano (come nel riferimento): il gate lo segnala e i criteri che ne dipendono restano \"NON eseguito\"."
    echo "- La corsa di World Simulation usa agenti a regole (nessun modello, nessuna rete), lo SDK nel suo commit congelato e YSimulator al commit congelato; dura circa 25 secondi, quindi non ha segmenti e una corsa interrotta non si riprende (\`scripts/federation_world_run.py\`)."
    echo "- Non è eseguito: un pilota con modello linguistico reale in federazione, né con YDating come seconda piattaforma."
    echo
    echo "## Note"
    echo
    echo "- Federazione e partecipazione umana sono dietro configurazione (\`server.federation.enabled\`, \`server.human.enabled\`), spente di default: spente, YForum è un forum singolo (nessuna chiamata, nessun sorteggio)."
    echo "- Il gateway umano ha due trasporti (HTTP su loopback con token; offline con il server fermo) e un solo insieme di regole: i campi ammessi per azione, 4.000 caratteri, 20 azioni per richiesta, token bucket; il server li verifica di nuovo."
    echo
    echo "## Avanzamento per fase e per rotta (\`scripts/parity_status.py\`)"
    echo
    echo '```'
    "$PY" scripts/parity_status.py 2>&1
    echo '```'
    if [ -s "$evidence" ]; then echo; echo "## Dettaglio dei fallimenti"; echo; sed "s#$repo#<repo>#g; s#$HOME#~#g; s#$work#<work>#g" "$evidence"; fi
    echo
    echo "## Come rieseguirlo"
    echo
    echo '```bash'
    echo "git pull"
    echo "export YFORUM_REF_ROOT=<cartella con YServerReddit, YClientReddit, YSimulator e YFederation>"
    echo "pip install redis   # richiesto da YSimulator per la corsa di World Simulation"
    echo "scripts/run_gate_tests.sh G11"
    echo '```'
  } > docs/gates/G11-report.md
  echo "report: docs/gates/G11-report.md"
fi
echo "G11: $outcome"
[ "$auto" = PASS ]
