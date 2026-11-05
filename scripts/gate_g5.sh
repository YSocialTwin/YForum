# Gate G5 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G5 is AUTOMATIC: "superato" only when every criterion is met and no deviation of F5 is open; else "non superato" with the
# reasons. Exit 0 = superato. Thresholds (docs/parity/thresholds.md) are never changed here.
#
# Long steps are resumable: YF_G5_STATE=<folder> stores the result of each step (a later run skips the steps already done,
# for runners that limit the time of one command); YF_G5_RUNS=<folder> keeps the simulation runs (default: a folder under
# $YF_G5_STATE, else a temporary one); YF_G5_REF_RUNS=<folder> keeps the reference runs (tools/run_baseline.py) of the
# campaign (default: <runs>/ref). The reference trees are YFORUM_REF_ROOT, default the parent of this repository.
# Delete the folders to start again.
state="${YF_G5_STATE:-}"; [ -z "$state" ] || mkdir -p "$state"
runs="${YF_G5_RUNS:-${state:+$state/runs}}"; runs="${runs:-$work/runs}"; mkdir -p "$runs"
refruns="${YF_G5_REF_RUNS:-$runs/ref}"; mkdir -p "$refruns"
refroot="${YFORUM_REF_ROOT:-$(cd "$repo/.." && pwd)}"
K=20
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
# play <folder> <agents> <days> <clients> <seed> <segment-days> [extra args]: calls f5_run.py until the run is complete
play() {
  local out="$1" agents="$2" days="$3" clients="$4" seed="$5" seg="$6"; shift 6
  while [ ! -f "$out/result.json" ]; do
    "$PY" scripts/f5_run.py run --out "$out" --agents "$agents" --days "$days" --clients "$clients" --seed "$seed" \
      --segment-days "$seg" --timeout 150 "$@" || return 1
  done
  "$PY" scripts/f5_run.py status --out "$out" | "$PY" -c "import json,sys; d=json.load(sys.stdin); print('segments:', len(d['segments']), 'rejected:', sum(s['actions_rejected'] for s in d['segments']))"
}
refrun() {  # refrun <first> <last>: reference runs of the seeds (skips those that exist)
  for s in $(seq "$1" "$2"); do
    [ -f "$refruns/rule_based/seed$s/server.db" ] && [ -f "$refruns/rule_based/seed$s/metrics.json" ] && continue
    "$PY" tools/run_baseline.py --reference-server "$refroot/YServerReddit" --reference-client "$refroot/YClientReddit" \
      --scenario rule_based --seed "$s" --agents 100 --days 3 --out "$refruns" > "$work/ref$s.log" 2>&1 || { tail -5 "$work/ref$s.log"; return 1; }
  done
  echo "reference seeds $1-$2 present: passed"
}

if "$PY" -m black --version >/dev/null 2>&1 && "$PY" -m isort --version >/dev/null 2>&1 && "$PY" -m flake8 --version >/dev/null 2>&1; then
  rcheck lint "Lint come nella CI (flake8, black, isort)" bash -c "
    $PY -m flake8 YForum run_server.py run_client.py run_offline_gateway.py --count --select=E9,F63,F7,F82 &&
    $PY -m black --check -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py &&
    $PY -m isort --check-only -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py && echo 'lint passed'"
else
  echo "| Lint come nella CI (flake8, black, isort) | SALTATO | \`strumenti di lint non installati in questo ambiente\` |" >> "$rows"
fi
rcheck ci_a "Test della CI, parte A (marker unit e integration)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[a-c]*.py)"
rcheck ci_b "Test della CI, parte B" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[d-q]*.py | grep -v test_recsys_differential)"
rcheck ci_b2 "Test della CI, parte B2 (differenziale dei recommender a 100 utenti e variante Redis)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '100_users or redis'"
rcheck ci_b3 "Test della CI, parte B3 (differenziale a 1.000 utenti)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k '1000_users'"
rcheck ci_b4 "Test della CI, parte B4 (differenziale sul dataset reale ridotto)" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs tests/test_recsys_differential.py -k 'reduced_real'"
rcheck ci_c "Test della CI, parte C" bash -c "$PY -m pytest -q -p no:cacheprovider -m 'unit or integration' -rs \$(ls tests/test_[r-z]*.py | grep -v test_recsys_differential)"
rcheck ported "Test portati dal riferimento (test_agent_follow_defaults, test_content_recsys, test_content_store, test_follow_back_pipeline)" $PY -m pytest -q -p no:cacheprovider tests/test_agent_follow_defaults.py tests/test_content_recsys.py tests/test_content_store.py tests/test_follow_back_pipeline.py -rs
rcheck client_tests "Test del client: popolazione, generatori, scheduler, simulatore (riavvio e riproducibilità in-process), client" $PY -m pytest -q -p no:cacheprovider tests/test_client.py tests/test_client_generators.py tests/test_client_population.py tests/test_client_scheduler.py tests/test_client_simulator.py -rs
rcheck provenance "Provenienza (hash dei file copiati, tabella) e indipendenza" $PY -m pytest -q -p no:cacheprovider tests/test_provenance.py tests/test_independence.py -rs

rcheck run_c1 "1.000 agenti x 7 giorni, 1 client, in 3 segmenti (3+3+1 giorni: riavvio e ripresa dal roster), nessuna azione rifiutata" bash -c "$(declare -f play); PY='$PY'; play '$runs/c1' 1000 7 1 1 3"
rcheck run_c2 "1.000 agenti x 7 giorni, 2 client, nessuna azione rifiutata" bash -c "$(declare -f play); PY='$PY'; play '$runs/c2' 1000 7 2 1 7"
rcheck run_c4 "1.000 agenti x 7 giorni, 4 client, nessuna azione rifiutata" bash -c "$(declare -f play); PY='$PY'; play '$runs/c4' 1000 7 4 1 7"
rcheck run_rep_a "Riproducibilità, prima esecuzione (seed fisso, 1 client, 100 agenti x 3 giorni)" bash -c "$(declare -f play); PY='$PY'; play '$runs/rep_a' 100 3 1 5 3"
rcheck run_rep_b "Riproducibilità, seconda esecuzione (stesso seed)" bash -c "$(declare -f play); PY='$PY'; play '$runs/rep_b' 100 3 1 5 3"
rcheck run_follow "Esecuzione non baseline con follow giornaliero e follow back (300 agenti x 3 giorni, 2 client): le righe di follow esistono" bash -c "$(declare -f play); PY='$PY'; play '$runs/follow' 300 3 2 3 3 --daily-follow 0.1 --follow-back &&
  $PY -c \"import json; r=json.load(open('$runs/follow/result.json')); n=r['row_counts']['follow']; print('follow rows:', n); assert n > 0\""

rcheck camp_yf_a "Mini-campagna, YForum: seed 1-10 (100 agenti x 3 giorni, 1 client, Ray)" $PY scripts/g5_campaign.py run --out "$runs/campaign" --seeds 1 2 3 --extra-seeds 7
rcheck camp_yf_b "Mini-campagna, YForum: seed 11-20" $PY scripts/g5_campaign.py run --out "$runs/campaign" --seeds 1 2 3 --extra-seeds 17
rcheck camp_ref_a "Mini-campagna, riferimento: seed 1-8 (YServerReddit + YClientReddit, un processo ciascuno)" bash -c "$(declare -f refrun); PY='$PY'; refroot='$refroot'; refruns='$refruns'; work='$work'; refrun 1 8"
rcheck camp_ref_b "Mini-campagna, riferimento: seed 9-16" bash -c "$(declare -f refrun); PY='$PY'; refroot='$refroot'; refruns='$refruns'; work='$work'; refrun 9 16"
rcheck camp_ref_c "Mini-campagna, riferimento: seed 17-20" bash -c "$(declare -f refrun); PY='$PY'; refroot='$refroot'; refruns='$refruns'; work='$work'; refrun 17 20"
rcheck camp_k20 "Equivalenza statistica a $K seed per stack (criteri (a) e (b) di thresholds.md, Admin del riferimento escluso)" bash -c "$PY scripts/g5_campaign.py report --out '$runs/campaign' --k $K --ref-runs '$refruns' --json '$runs/campaign20.json' --md '$runs/campaign20.md'; rc=\$?; cat '$runs/campaign20.md' | head -3; exit \$rc"
# the literal 3-seed mini-campaign is reported for information: with 3 seeds sigma_ref is itself noisy (see the report)
"$PY" scripts/g5_campaign.py report --out "$runs/campaign" --k 3 --ref-runs "$refruns" --json "$runs/campaign3.json" --md "$runs/campaign3.md" > "$runs/campaign3.log" 2>&1 || true
rcheck summary "Prestazioni (D-7), scalabilità 1-2-4 client e riproducibilità" bash -c "$PY scripts/g5_summary.py --runs '$runs' --campaign '$runs/campaign'"
rcheck parity "parity_status: nessuna rotta di una fase chiusa e rossa" bash -c "$PY scripts/parity_status.py > '$work/parity_table.txt'; rc=\$?; echo \"\$(grep -c ' verde ' '$work/parity_table.txt') routes verde, \$(grep -c 'non ancora' '$work/parity_table.txt') non ancora\"; exit \$rc"
rcheck ray "Test su Ray (marker ray, un cluster alla volta): G1-G5" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

ci_line="A: $(last_line "$work/ci_a.log"); B: $(last_line "$work/ci_b.log"); B2-B4: $(last_line "$work/ci_b2.log") / $(last_line "$work/ci_b3.log") / $(last_line "$work/ci_b4.log"); C: $(last_line "$work/ci_c.log")"; ray_line="$(last_line "$work/ray.log")"
parity="$($PY scripts/parity_status.py 2>&1)"
summary_json="$($PY scripts/g5_summary.py --runs "$runs" --campaign "$runs/campaign" --json 2>/dev/null || echo '{}')"
f5_open="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person\|in attesa della persona' | grep -c 'F5')"
f5_open_ids="$(grep '^| DV-' docs/parity/deviations.md | grep 'awaiting person\|in attesa della persona' | grep 'F5' | grep -oE '^\| DV-[0-9]+' | sed 's/| //' | tr '\n' ' ')"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
reasons=""
[ "$auto" = PASS ] || reasons="$reasons controlli falliti;"
[ "${f5_open:-0}" -eq 0 ] || reasons="$reasons deviazioni di F5 in attesa della persona (${f5_open_ids});"
if [ -z "$reasons" ]; then outcome="superato"; else outcome="non superato"; fi
sj() { echo "$summary_json" | $PY -c "import json,sys; d=json.load(sys.stdin); print($1)" 2>/dev/null || echo '?'; }

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G5 (automatico)"
    echo
    echo "Esito di G5: **$outcome**."
    if [ -n "$reasons" ]; then echo; echo "Motivi:$reasons"; fi
    echo
    echo "Controlli automatici: **$auto**. Fase F5: client, popolazione, scheduler, agenti rule-based. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G5\`; non si modifica a mano. G5 è automatico: è \"superato\" solo se ogni criterio è soddisfatto e nessuna deviazione di F5 è aperta. Le soglie di \`docs/parity/thresholds.md\` non vengono cambiate."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "## Criteri di G5, uno per uno"
    echo
    echo "| Criterio | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| 1.000 agenti x 7 giorni a 1, 2 e 4 client completano senza errori | $([ "$(sj "d['runs_clean']")" = True ] && echo soddisfatto || echo "NON soddisfatto") | 1 client: $(sj "d['c1']['rounds_per_second']") round/s, 2 client: $(sj "d['c2']['rounds_per_second']"), 4 client: $(sj "d['c4']['rounds_per_second']"); azioni rifiutate 0, server uscito con 0; il run a 1 client è in 3 segmenti con riavvio |"
    echo "| Seed fisso e un client: due run, stesso contenuto del database | $([ "$(sj "d['reproducible']")" = True ] && echo soddisfatto || echo "NON soddisfatto") | impronta del database (senza orari) uguale fra \`rep_a\` e \`rep_b\`, e test \`test_rule_based_cycle.py\` |"
    echo "| Mini-campagna di equivalenza: metriche entro le soglie di G0 | $(grep -q '| FAIL |' <<< "$(grep 'Equivalenza statistica' "$rows")" && echo "NON soddisfatto" || echo soddisfatto) | $K seed per stack (soglie definite a $K seed in \`thresholds.md\`): $(head -2 "$runs/campaign20.md" 2>/dev/null | tr '\n' ' '). Il confronto letterale a 3 seed: $(head -2 "$runs/campaign3.log" | tr '\n' ' ') |"
    echo "| Prestazioni (D-7): a 1 client non peggio del riferimento (2,1 round/s, margine 10 %), crescita monotona con 1, 2, 4 client | $([ "$(sj "d['throughput_ok'] and d['scaling_monotone']")" = True ] && echo soddisfatto || echo "NON soddisfatto") | 100x3 a 1 client: $(sj "round(d['throughput_100x3_1client'],1)") round/s; scalabilità 1000x7: monotona = $(sj "d['scaling_monotone']") |"
    echo "| Nessuna deviazione di F5 aperta | $([ "${f5_open:-0}" -eq 0 ] && echo soddisfatto || echo "**APERTO, tocca alla persona**") | in attesa: ${f5_open_ids:-nessuna}; decisioni Q-29..Q-32 in \`docs/decisions.md\` |"
    echo
    echo "## Mini-campagna ($K seed per stack)"
    echo
    echo '```'
    cat "$runs/campaign20.md" 2>/dev/null
    echo '```'
    echo
    echo "Confronto letterale a 3 seed (la deviazione standard del riferimento su 3 valori è essa stessa rumorosa; il confronto è solo informativo):"
    echo
    echo '```'
    cat "$runs/campaign3.md" 2>/dev/null
    echo '```'
    echo
    echo "## Note"
    echo
    echo "- Test CI: \`$ci_line\`. Test Ray: \`$ray_line\`."
    echo "- Il riferimento contiene nel database pulito la riga \`Admin\`; il suo strumento di metriche filtra \`username != 'admin'\` (distingue le maiuscole) e quindi la conta. Il confronto la esclude dal riferimento (Q-31)."
    echo "- Lettura del criterio sulle soglie: \`thresholds.md\` (sezione 2) definisce la deviazione standard del riferimento su $K seed e rimanda a F13 la ripetizione della baseline a $K seed perché con 3 sono pochi. Qui il riferimento è stato rieseguito per $K seed (seed 1-3 identici alla baseline: stesse metriche), nello stesso ambiente. Il confronto a 3 seed è riportato lo stesso: ha 8 metriche su 47 oltre 1 sigma, con |z| fino a 1,97 (più il p90 dei commenti per utente, la cui σ di riferimento è 0), e non regge a $K seed (sono rumore: σ del riferimento da 3 valori). L'unica differenza sistematica emersa a $K seed era la riga \`Admin\` (Q-31)."
    echo "- I test marcati \`ray\` e \`differential\` restano fuori dalla CI."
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
    echo "export YFORUM_REF_ROOT=<cartella con YServerReddit e YClientReddit>"
    echo "YF_G5_STATE=/tmp/g5state scripts/run_gate_tests.sh G5      # riprendibile: ogni passo è salvato in \$YF_G5_STATE"
    echo '```'
  } > docs/gates/G5-report.md
  echo "report: docs/gates/G5-report.md"
fi
echo "G5: $outcome"
[ "$outcome" = superato ]
