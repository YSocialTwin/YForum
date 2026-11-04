# Provenienza del codice copiato

Ogni file copiato da un altro repository YSocial compare in questa tabella con repository e percorso di
origine, commit congelato, sha256 del file di origine e le modifiche fatte (decisione D-3: copia con
provenienza, nessuna dipendenza a runtime).

Regole (vedi `tests/test_provenance.py`):

- Un file **identico** all'origine (colonna *Copia identica* = sì) non ha intestazione e il suo sha256 deve restare
  quello indicato. Se deve divergere si apre prima una voce in `docs/decisions.md`.
- Un file **adattato** inizia con `# Provenance:` e `# Changes:` ed elenca le modifiche nella colonna *Modifiche*.
- Se il checkout di riferimento è presente (cartella accanto a YForum, oppure `YFORUM_REF_ROOT`), il test confronta
  anche lo sha256 di origine con il file vero; altrimenti quel caso è saltato con il motivo.
- I commit sono quelli congelati in F0 e indicati dalla persona: YSimulator `2fc1721`, YDating `7279981`.
  I checkout di riferimento usati per copiare non contengono la cartella `.git`, quindi il commit non è
  verificabile da lì; il fatto verificabile è lo sha256 (vedi `docs/decisions.md`, Q-6).

| File | Origine | Percorso origine | Commit | sha256 origine | Copia identica | Modifiche |
| --- | --- | --- | --- | --- | --- | --- |
| `YForum/prompt_store.py` | YSimulator | `YSimulator/prompt_store.py` | `2fc1721` | `9ed426ea936fbd060ee6acd2b20b281f9a3d84b35be5936bc8b6fcfe5120f03f` | sì | nessuna |
| `YForum/protocol_tokens.py` | YSimulator | `YSimulator/protocol_tokens.py` | `2fc1721` | `5fe9dee98d79d6e18c549e9c1547ec78cf72d5053c41974213d5246c41007725` | sì | nessuna |
| `YForum/common_utils.py` | YSimulator | `YSimulator/common_utils.py` | `2fc1721` | `8dc4122f47035eaef3d39e75cb9ff17420ea452c87fa8b93b37f5b13797aeac0` | no | nome YForum nel docstring; nessun cambiamento funzionale |
| `YForum/ray_utils.py` | YDating | `YDating/ray_utils.py` | `7279981` | `fbe540fac1003512d68a515809715615ed878c73e201098755a67d481e1cfda0` | sì | nessuna |
| `YForum/YServer/coordination/__init__.py` | YSimulator | `YSimulator/YServer/coordination/__init__.py` | `2fc1721` | `1fe37448166bcd285fb51371439b7898818a03e0869e3fb1fa7c52ccf9e13b5d` | no | percorso di import e nome nel docstring YSimulator -> YForum; nessun cambiamento funzionale |
| `YForum/YServer/coordination/archetype_manager.py` | YSimulator | `YSimulator/YServer/coordination/archetype_manager.py` | `2fc1721` | `1524288c98d04be05c290364dd7f8a7d1b9c9739e296e8d94ab328d8eb472bc8` | no | percorso di import YSimulator -> YForum; nessun cambiamento funzionale |
| `YForum/YServer/coordination/barrier_handler.py` | YSimulator | `YSimulator/YServer/coordination/barrier_handler.py` | `2fc1721` | `c3e18f85e08af407b67a2c7b273378f3e9798acc693e3bc16ba73ae782feccd2` | no | percorso di import YSimulator -> YForum; nessun cambiamento funzionale |
| `YForum/YServer/coordination/client_manager.py` | YSimulator | `YSimulator/YServer/coordination/client_manager.py` | `2fc1721` | `72099bd5244e56150fa19373c6c8d1bc3fc6d7c1f5fe87cd539c21d6c5c1ed8a` | no | percorso di import YSimulator -> YForum; nessun cambiamento funzionale |
| `YForum/YServer/coordination/round_manager.py` | YSimulator | `YSimulator/YServer/coordination/round_manager.py` | `2fc1721` | `a6950b93251b38756cf50ed61b0d02f636c295df3d22fe12eabd1ad0ff29932b` | no | percorso di import YSimulator -> YForum; nessun cambiamento funzionale |

File di YForum che non sono copie: `YForum/prompts_internal.json` (pacchetto dei prompt, vuoto in F1: le chiavi
del forum arrivano in F6).
