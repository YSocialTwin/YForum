#!/usr/bin/env bash
# Prints, in one go, what is needed to understand a failing provenance/independence check (or any gate) on a machine:
# the repository state, the reference checkouts against the frozen commits, the environment that could change the
# result, and the two test files run with the names of the failing tests. Read-only; nothing is modified.
#   scripts/diagnose_env.sh            (PYTHON=<python> to choose the interpreter; YFORUM_REF_ROOT as for the gates)
repo="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-python3}"
cd "$repo" || exit 2
refroot="${YFORUM_REF_ROOT:-$(cd "$repo/.." && pwd)}"
section() { printf '\n== %s ==\n' "$1"; }

section "YForum repository"
echo "path: $repo"
echo "HEAD: $(git rev-parse --short HEAD 2>&1)  branch: $(git rev-parse --abbrev-ref HEAD 2>&1)"
echo "git status --short (tracked and untracked, including ignored-by-nothing files):"
git status --short | head -60
echo "untracked python files that the provenance/independence tests also scan:"
git ls-files --others --exclude-standard -- '*.py' | head -30

section "Reference checkouts (root: $refroot)"
for r in YServerReddit YClientReddit YSimulator YDating; do
  if [ -d "$refroot/$r" ]; then
    echo "$r: HEAD $(git -C "$refroot/$r" rev-parse --short HEAD 2>&1)  tracked files changed: $(git -C "$refroot/$r" status --short --untracked-files=no 2>&1 | wc -l | tr -d ' ')"
    git -C "$refroot/$r" status --short --untracked-files=no 2>&1 | head -5
  else
    echo "$r: not present at $refroot/$r"
  fi
done
echo "frozen commits (tests/parity/frozen_references.json):"
"$PY" scripts/frozen_refs.py --root "$refroot"
echo "(exit code $?: 0 = every present checkout is the frozen one and clean)"

section "Interpreter and environment"
"$PY" -c "import sys; print(sys.version.split()[0], sys.executable)"
for v in YFORUM_REF_ROOT YFORUM_REF_DBS PYTHONPATH PYTHON YF_ALLOW_REF_MISMATCH YF_G7_STATE YF_G8_STATE; do echo "$v=${!v-<unset>}"; done
"$PY" - <<'PYEOF'
import importlib, importlib.util
for name in ("ray", "nltk", "vaderSentiment", "detoxify", "torch", "flask", "y_client", "y_server", "y_web", "yclient_memory", "y_memory_subsystem"):
    spec = importlib.util.find_spec(name)
    print(f"{name}: {'importable from ' + str(spec.origin) if spec else 'not importable'}")
PYEOF
echo "line endings of two copied files (CRLF would change their hash):"
for f in YForum/prompt_store.py YForum/hashtag_text.py; do printf '%s: %s CR bytes\n' "$f" "$(tr -cd '\r' < "$f" | wc -c | tr -d ' ')"; done
git config --get core.autocrlf >/dev/null && echo "core.autocrlf=$(git config --get core.autocrlf)" || echo "core.autocrlf unset"

section "Provenance and independence tests (failing tests by name)"
"$PY" -m pytest -q -p no:cacheprovider -rfEs tests/test_provenance.py tests/test_independence.py 2>&1 | grep -E "^(FAILED|ERROR|SKIPPED)|^E  |passed|failed" | cut -c1-300 | head -60

section "Independence, run time (forbidden packages after importing every YForum module)"
"$PY" - <<'PYEOF'
import importlib, pkgutil, sys
import YForum
failed = []
for m in pkgutil.walk_packages(YForum.__path__, "YForum."):
    try:
        importlib.import_module(m.name)
    except Exception as exc:  # reported, not fatal here
        failed.append(f"{m.name}: {type(exc).__name__}: {exc}"[:200])
bad = sorted({n.split(".")[0] for n in sys.modules} & {"YSimulator","YServerReddit","YClientReddit","YDating","YPhotoSharing","y_web","y_server","y_client","YSocial","y_memory_subsystem","yclient_memory"})
print("forbidden modules loaded:", bad or "none")
print("modules that could not be imported:", failed or "none")
PYEOF
echo
echo "Send the whole output above."
