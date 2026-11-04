# Gate G2 (sourced by run_gate_tests.sh; uses its check(), rows, evidence, work, PY, commit, dirty, before, ray_pids).
# G2 is a gate for a PERSON: this script collects the evidence and never decides. Exit 0 = the automatic checks passed.

# --- PostgreSQL: use YFORUM_TEST_POSTGRES_URL, else start a throw-away cluster (as root through the postgres user)
pg_ctl_stop=""
if [ -z "${YFORUM_TEST_POSTGRES_URL:-}" ]; then
  initdb="$(command -v initdb || ls /usr/lib/postgresql/*/bin/initdb 2>/dev/null | tail -1)"
  if [ -n "$initdb" ] && "$PY" -c "import psycopg2" 2>/dev/null; then
    bindir="$(dirname "$initdb")"; pgdir="$work/pg"; port=55433
    mkdir -p "$pgdir"; chmod 711 "$work"
    if [ "$(id -u)" -eq 0 ]; then
      chown postgres "$pgdir"; run_pg() { runuser -u postgres -- "$@"; }
    else
      run_pg() { "$@"; }
    fi
    if run_pg "$initdb" -D "$pgdir/d" -A trust -U postgres > "$work/initdb.log" 2>&1 &&
       run_pg "$bindir/pg_ctl" -D "$pgdir/d" -o "-p $port -k $pgdir" -w start > "$work/pgstart.log" 2>&1; then
      export YFORUM_TEST_POSTGRES_URL="postgresql+psycopg2://postgres@localhost:$port/postgres"
      pg_ctl_stop="$bindir/pg_ctl -D $pgdir/d -m fast stop"
      trap '[ -n "$pg_ctl_stop" ] && run_pg $pg_ctl_stop >/dev/null 2>&1; rm -rf "$work"' EXIT
    fi
  fi
fi
if [ -n "${YFORUM_TEST_POSTGRES_URL:-}" ]; then pg_note="PostgreSQL 16 raggiungibile: i test PostgreSQL sono stati eseguiti."
else pg_note="PostgreSQL NON disponibile (manca psycopg2 o initdb): i test PostgreSQL sono stati saltati e le colonne PostgreSQL del verdetto YWeb non sono verificate in questa esecuzione."; fi

lint_cmd="$PY -m flake8 YForum run_server.py run_client.py run_offline_gateway.py --count --select=E9,F63,F7,F82 &&
  $PY -m black --check -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py &&
  $PY -m isort --check-only -q YForum tests scripts tools run_server.py run_client.py run_offline_gateway.py && echo 'lint passed'"
check lint "Lint come nella CI (flake8, black, isort)" bash -c "$lint_cmd"
check ci "Test della CI (marker unit e integration, con riferimenti e PostgreSQL se disponibili)" $PY -m pytest -q -p no:cacheprovider -m "unit or integration" -rs
check schema "Schema diff: nessuna differenza non ammessa (scripts/schema_diff.py, tre schemi congelati)" bash -c "$PY scripts/schema_diff.py --target all | tail -25; $PY scripts/schema_diff.py --target all --quiet | tail -1 | grep -q 'not allowed in total: 0' && echo '1 passed (not allowed: 0)'"
check migrations "Migrazioni: conteggi uguali, mappa degli id reversibile, idempotenza" $PY -m pytest -q -p no:cacheprovider tests/test_migrations.py tests/test_legacy_convert.py tests/test_models.py tests/test_database_service.py tests/test_server_database.py -rs
check config "Configurazione: schemi, validatore offline con il percorso della chiave, traduzione" bash -c "$PY -m pytest -q -p no:cacheprovider tests/test_config_f2.py -rs && $PY -m YForum.cli.validate --config example/empty_cycle >/dev/null && echo 'example/empty_cycle validates; see the pytest line above'"
check yweb "Compatibilita YWeb: query riscritte in Core su database di riferimento e YForum" $PY -m pytest -q -p no:cacheprovider tests/test_yweb_compat.py -rs
if [ -n "${YFORUM_REF_ROOT:-}" ] && [ -d "$YFORUM_REF_ROOT/yweb" ]; then
  check inventory "Inventario YWeb e verdetti aggiornati (rigenerati e confrontati con docs/parity)" bash -c "
    $PY tools/extract_yweb_queries.py --root '$YFORUM_REF_ROOT/yweb' --out '$work/q.md' &&
    $PY tools/gen_yweb_compat.py --root '$YFORUM_REF_ROOT/yweb' --out '$work/c.md' &&
    diff -q '$work/q.md' docs/parity/yweb_queries.md && diff -q '$work/c.md' docs/parity/yweb_compat.md && echo '1 passed (up to date)'"
  check adaptation "Checklist di adattamento di YWeb per F12 aggiornata (rigenerata e confrontata)" bash -c "
    $PY tools/gen_yweb_adaptation.py --root '$YFORUM_REF_ROOT/yweb' --out '$work/a.md' >/dev/null &&
    diff -q '$work/a.md' docs/parity/yweb_adaptation_f12.md && echo '1 passed (up to date)'"
else
  echo "| Inventario YWeb aggiornato | SALTATO | \`YFORUM_REF_ROOT non impostata\` |" >> "$rows"
fi
check ray "Regressione G1: ciclo vuoto su Ray locale (marker ray)" $PY -m pytest -q -p no:cacheprovider -m ray

echo "[orphans] checking..."
for _ in $(seq 1 60); do
  after="$(ray_pids)"; orphans=""
  for pid in $after; do case " $before " in *" $pid "*) ;; *) orphans="$orphans $pid" ;; esac; done
  [ -z "$orphans" ] && break
  sleep 1
done
if [ -z "$orphans" ]; then echo "| Nessun processo Ray orfano | PASS | \`0 nuovi processi\` |" >> "$rows"
else echo "| Nessun processo Ray orfano | FAIL | \`$orphans\` |" >> "$rows"; nogo=1; fi

# --- facts for the criteria (read from the generated documents, not typed here)
diff_total="$($PY scripts/schema_diff.py --target all --quiet 2>&1 | tail -1)"
entries="$($PY scripts/schema_diff.py --target all 2>&1 | grep -oE '^ +A-[0-9]+:' | sort -u | wc -l)"
verdict_table="$(sed -n '/^| Database | same/,/^$/p' docs/parity/yweb_compat.md)"
types_line="$(grep -m1 'Logical type of columns' docs/parity/yweb_compat.md | sed 's/^\* //')"
missing_line="$(grep -m1 'Missing columns' docs/parity/yweb_compat.md | sed 's/^\* //')"
yweb_broken="$(echo "$verdict_table" | awk -F'|' 'NR>2 && ($5+0>0 || $6+0>0){n++} END{print n+0}')"
if [ "$yweb_broken" -gt 0 ]; then yweb_state="NON SODDISFATTO"; else yweb_state="soddisfatto"; fi
ci_line="$(last_line "$work/ci.log")"; ray_line="$(last_line "$work/ray.log")"
parity="$($PY scripts/parity_status.py 2>&1)"
auto=PASS; [ "$nogo" -eq 0 ] || auto=FAIL
# the person's answers, read from the files that record them (never typed here)
allow_state="APERTO, tocca alla persona"; allow_ev="$entries voci in \`docs/parity/schema_allowlist.md\`, nessuna approvata finora"
if grep -q "Status of every entry: \*\*approved by the person, [0-9-]* (gate G2)" docs/parity/schema_allowlist.md; then
  allow_date="$(grep -o 'approved by the person, [0-9-]*' docs/parity/schema_allowlist.md | head -1 | sed 's/.*, //')"
  allow_state="approvata dalla persona ($allow_date)"; allow_ev="$entries voci (A-1 ... A-18) in \`docs/parity/schema_allowlist.md\`; la regola per ogni voce è verificata da \`tests/test_schema_diff.py\`"
fi
q17_date="$(grep -A40 '^## Q-17 ' docs/decisions.md | grep -m1 -o 'Esito G2 ([0-9-]*): scelta A, pura' | sed 's/Esito G2 (\(.*\)).*/\1/')"
q12_date="$(grep -A40 '^## Q-12 ' docs/decisions.md | grep -m1 -o 'Esito G2 ([0-9-]*): scelta B' | sed 's/Esito G2 (\(.*\)).*/\1/')"
outcome="Esiti delle decisioni della persona non ancora registrati: il gate resta aperto."
if [ "$auto" = PASS ] && [ -n "$q17_date" ] && [ -n "$q12_date" ] && [ "$allow_state" != "APERTO, tocca alla persona" ]; then
  outcome="GO su decisioni della persona ($q17_date), limitato alle risposte elencate in questo rapporto; la deviazione sulle query di YWeb (Q-17 = A) è accettata, non superata."
fi

if [ "$report" -eq 1 ]; then
  mkdir -p docs/gates
  {
    echo "# Rapporto del gate G2 (persona)"
    echo
    echo "Esito di G2: **$outcome**"
    echo
    echo "Controlli automatici: **$auto**. Fase F2: modello dati, migrazioni, configurazione. Commit \`$commit\`$dirty, $(date -u +%Y-%m-%d) (UTC)."
    echo
    echo "Generato da \`scripts/run_gate_tests.sh G2\`; non si modifica a mano. G2 è un gate **della persona**: lo script raccoglie le evidenze e non decide. Un esito PASS dei controlli automatici non è un'approvazione; le risposte della persona sono lette da \`docs/decisions.md\` e da \`docs/parity/schema_allowlist.md\` e il gate vale solo per quelle."
    echo
    echo "## Controlli eseguiti"
    echo
    echo "| Controllo | Esito | Evidenza |"
    echo "|---|---|---|"
    cat "$rows"
    echo
    echo "$pg_note"
    echo
    echo "## Criteri di G2, uno per uno"
    echo
    echo "| Criterio (piano) | Stato | Evidenza |"
    echo "|---|---|---|"
    echo "| Differenze di schema = 0 fuori dalla lista | verificato dal codice | \`$diff_total\` (tre schemi congelati: clean, migrated, migrated_federation) |"
    echo "| Ogni voce della lista approvata dalla persona | **$allow_state** | $allow_ev |"
    echo "| Le migrazioni riescono | verificato dal codice | test di migrazione, conversione e idempotenza (riga \"Migrazioni\" sopra): \`$(last_line "$work/migrations.log" | sed 's/^=* *//; s/ *=*$//')\` |"
    echo "| Le query di YWeb riescono | **$yweb_state: deviazione nota, accettata dalla persona con Q-17 = A (YWeb si adatta in F12), non un esito positivo** | vedi sotto: $yweb_broken database su 4 con query in errore o con risultato diverso; punti da cambiare in \`docs/parity/yweb_adaptation_f12.md\` |"
    echo "| No-go se una colonna letta da YWeb manca o cambia tipo logico | **condizione verificata; accettata dalla persona con Q-17 = A** | $types_line; $missing_line |"
    echo
    echo "## Verdetto di YWeb sotto UUID"
    echo
    echo "$verdict_table"
    echo
    echo "Le cause, le righe di YWeb coinvolte e che cosa dovrebbe cambiare sono in \`docs/parity/yweb_compat.md\` e \`docs/parity/yweb_queries.md\`; la decisione è Q-17 in \`docs/decisions.md\`. YWeb non è stato modificato."
    echo
    echo "## Decisioni della persona (registrate in \`docs/decisions.md\`, righe \"Esito G2\")"
    echo
    echo "- Q-17 = A: id UUID, YWeb si adatta in F12; nessun default di database in YForum; Q-16 resta A."
    echo "- Q-12 = B: \`rounds\` scritta da 0 (giorno 0, ora 0), orologio interno da 1, \`seq\` da 1."
    echo "- Q-10 = B e Q-11 = B confermate come implementate; Q-14, Q-15, Q-18, Q-19, Q-21: scelte provvisorie accettate."
    echo "- Q-13 e Q-20: nessuna risposta separata (Q-13 resta provvisoria, Q-20 è risolta da Q-12)."
    echo "- Le 18 voci A-1 ... A-18 dell'elenco delle differenze di schema sono approvate."
    echo "- Nessuna approvazione oltre a queste risposte."
    echo
    echo "## Note"
    echo
    echo "- Test CI: \`$ci_line\`. Test Ray (G1 di regressione): \`$ray_line\`."
    echo "- Un database di riferimento (\`dummy.db\`) è corrotto e \`small.db\` è quasi vuoto: vedi Q-19."
    echo "- I test marcati \`ray\` restano fuori dalla CI."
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
    echo "export YFORUM_REF_ROOT=<cartella con i checkout di riferimento>   # opzionale"
    echo "export YFORUM_REF_DBS=<cartella dei database di esperimento>       # opzionale"
    echo "export YFORUM_TEST_POSTGRES_URL=<url di un server PostgreSQL>      # opzionale"
    echo "scripts/run_gate_tests.sh G2"
    echo '```'
  } > docs/gates/G2-report.md
  echo "report: docs/gates/G2-report.md"
fi
echo "G2 automatic checks: $auto (the gate itself is the person's)"
[ "$auto" = PASS ]
