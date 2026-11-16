"""The population of a client: loaders for the two file formats, the network file and the generator of new agents.

* **YWeb format** (what the YSocial admin writes for the reference client): ``{"agents": [{name, email, password, type,
  leaning, interests, oe, co, ex, ag, ne, rec_sys, frec_sys, language, owner, education_level, round_actions, gender,
  nationality, toxicity, joined_on, is_page, daily_activity_level, profession, activity_profile, ...}]}``.
* **Standalone format** (the ``agent_population.json`` of YSimulator): ``{"agents": [{id, username, ...}],
  "generation_config": {...}}``. ``id`` is ignored (the server assigns UUIDs), ``username`` is the name; a
  ``generation_config`` with ``num_additional_agents`` adds generated agents.
* **Network file**: ``network.csv`` with one ``follower,followed`` pair of user names per line; pairs with an unknown
  name are skipped.

``generate_profile`` is the generator of the reference client (``generate_user``): forum-style user names, Faker for
the rest, the choices drawn with the random source the caller gives, so a run is reproducible.
"""

import csv
import json
import random
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

from YForum.YClient.classes.ray_models import AgentProfile

MAX_USERNAME_LEN = 15
_FORUM_ALLOWED = re.compile(r"[^a-z0-9_]+")
_ADJECTIVES = ("sleepy", "cursed", "chaotic", "spicy", "dusty", "awkward", "unhinged")
_NOUNS = ("potato", "badger", "toaster", "gremlin", "ferret", "waffle", "goblin")
_TOPICS = ("linux", "ai", "gaming", "books", "coffee", "cycling", "metal", "cooking")
_ROLES = ("lurker", "mod", "enjoyer", "skeptic", "nerd", "fan")
_VERBS = ("scroll", "meme", "rant", "debate", "doom")
_PREFIXES = ("actual", "real", "justa", "defnot", "probnot")
LOCALES_FILE = Path(__file__).resolve().parent / "data" / "nationality_locale.json"

_faker_cache: Dict[str, Any] = {}


def is_rule_based(config: Dict[str, Any]) -> bool:
    """Rule-based agents: ``agents.llm_agents`` is ``[null]`` (the reference test)."""
    llm_agents = config.get("agents", {}).get("llm_agents")
    return isinstance(llm_agents, list) and len(llm_agents) == 1 and llm_agents[0] is None


def configured_models(config: Dict[str, Any]) -> List[str]:
    """The language models of ``agents.llm_agents`` (empty for rule-based agents)."""
    models = (config.get("agents", {}) or {}).get("llm_agents") or []
    return [str(m) for m in models if m]


def assign_models(profiles: Iterable[AgentProfile], config: Dict[str, Any]) -> None:
    """Give each agent a model of ``agents.llm_agents`` when its ``user_type`` is not one of them.

    A population does not carry a model: its agents have a placeholder (``agent`` in the YSocial populations) and the
    client chooses the model, as the standard clients do. Agents that already name a configured model keep it; the
    others get one by a seeded draw per agent name (the same agent gets the same model in every run).
    """
    models = configured_models(config)
    if not models:
        return
    seed = config.get("seed", 0)
    for profile in profiles:
        if profile.user_type not in models:
            profile.user_type = random.Random(f"{seed}|{profile.name}|llm_model").choice(models)


def _sanitize_forum_username(raw: str) -> str:
    if not raw:
        return ""
    cleaned = raw.strip().lower().replace(" ", "").replace("-", "_")
    cleaned = _FORUM_ALLOWED.sub("", cleaned)
    cleaned = re.sub(r"_+", "_", cleaned).strip("_")
    return cleaned[:MAX_USERNAME_LEN]


def _ensure_unique_name(base: str, used: Set[str], min_len: int = 1) -> str:
    base = (base or "user")[:MAX_USERNAME_LEN]
    if len(base) < min_len:
        base = "user"
    if base not in used and len(base) >= min_len:
        return base
    counter = 1
    while True:
        suffix = str(counter)
        candidate = f"{base[: max(0, MAX_USERNAME_LEN - len(suffix))]}{suffix}"
        if len(candidate) >= min_len and candidate not in used:
            return candidate
        counter += 1


def _username_candidate(rng: random.Random) -> str:
    word = rng.choice(_NOUNS + _TOPICS)
    role = rng.choice(_ROLES)
    templates = (
        f"{rng.choice(_ADJECTIVES)}_{rng.choice(_NOUNS)}{rng.randint(10, 99)}",
        f"{rng.choice(_NOUNS)}{rng.choice(_NOUNS)}{rng.randint(10, 99)}",
        f"{rng.choice(_TOPICS)}_{role}",
        f"{rng.choice(_VERBS)}ing_{rng.choice(_TOPICS)}",
        f"{rng.choice(_PREFIXES)}{word}_{rng.randint(9, 26)}",
        f"u_{word}{rng.randint(10, 99)}",
        f"{word}_alt{rng.randint(1, 999)}",
        f"not_{word}_{role}",
    )
    return rng.choice(templates)


def generate_username(fake, used: Set[str], rng: random.Random) -> str:
    """A forum-style user name not in ``used`` (which gets it)."""
    for _ in range(200):
        candidate = _sanitize_forum_username(_username_candidate(rng))
        if len(candidate) >= 3 and candidate not in used:
            used.add(candidate)
            return candidate
    for _ in range(60):
        candidate = _sanitize_forum_username(fake.user_name())
        if len(candidate) >= 3 and candidate not in used:
            used.add(candidate)
            return candidate
    candidate = _ensure_unique_name("user", used, min_len=3)
    used.add(candidate)
    return candidate


def _faker(locale: str):
    import faker

    if locale not in _faker_cache:
        try:
            _faker_cache[locale] = faker.Faker(locale)
        except Exception:  # an unknown locale falls back to the default one
            _faker_cache[locale] = faker.Faker("en_US")
    return _faker_cache[locale]


def generate_profile(
    config: Dict[str, Any],
    rng: random.Random,
    owner: str = "admin",
    used_names: Optional[Set[str]] = None,
) -> AgentProfile:
    """A new agent, as ``generate_user`` of the reference client makes it (not yet registered)."""
    agents = config["agents"]
    locales = json.loads(LOCALES_FILE.read_text(encoding="utf-8"))
    nationalities = agents.get("nationalities") or ["American"]
    nationality = rng.choice(nationalities)
    gender = rng.choice(["male", "female"])
    fake = _faker(locales.get(nationality, "en_US"))
    fake.seed_instance(rng.getrandbits(32))
    used = used_names if used_names is not None else set()
    name = generate_username(fake, used, rng)
    email = f"{name}@{fake.free_email_domain()}"
    n_min, n_max = agents["n_interests"]["min"], agents["n_interests"]["max"]
    topics = sorted(set(agents.get("interests") or []))
    # no topics configured: the agent starts with none (there is no built-in list to draw from)
    interests = (
        fake.random_elements(
            elements=topics, length=fake.random_int(min=n_min, max=n_max)
        )
        if topics
        else []
    )
    big_five = {
        t: fake.random_element(elements=agents["big_five"][t])
        for t in ("oe", "co", "ex", "ag", "ne")
    }
    ag_type = fake.random_element(elements=agents["llm_agents"])
    try:
        round_actions = fake.random_int(
            min=agents["round_actions"]["min"], max=agents["round_actions"]["max"]
        )
    except Exception:
        round_actions = 3
    return AgentProfile(
        name=name,
        email=email,
        password=fake.password(),
        user_type=str(ag_type or ""),
        leaning=fake.random_element(elements=agents["political_leanings"]),
        age=fake.random_int(min=agents["age"]["min"], max=agents["age"]["max"]),
        language=fake.random_element(elements=agents["languages"]),
        owner=owner,
        education_level=fake.random_element(elements=agents["education_levels"]),
        round_actions=round_actions,
        gender=gender,
        nationality=nationality,
        toxicity=fake.random_element(elements=agents["toxicity_levels"]),
        is_page=0,
        interests=list(interests),
        **big_five,
    )


def sample_extra_interests(config: Dict[str, Any], rng: random.Random) -> List[str]:
    """The interests ``assign_agent_interests`` of the reference gives a new agent on top of its own."""
    topics = config.get("agents", {}).get("interests") or []
    if not topics:
        return []
    n_cfg = config.get("agents", {}).get("n_interests", {})
    high = min(n_cfg.get("max", 3), len(topics))
    low = min(n_cfg.get("min", 1), high)
    return rng.sample(topics, rng.randint(low, high))


# ---------------------------------------------------------------------------------------------- file formats


def _interest_names(value: Any) -> List[str]:
    """Names from ``["a", "b"]`` or ``[["a", "b"], [counts]]`` (the two shapes the formats use)."""
    if not value:
        return []
    if isinstance(value, (list, tuple)) and value and isinstance(value[0], (list, tuple)):
        return [str(v) for v in value[0]]
    if isinstance(value, (list, tuple)):
        return [str(v) for v in value]
    return []


def _opinion_map(value: Any) -> Optional[Dict[str, float]]:
    """The initial opinions of an agent (``{topic: value}`` in [0, 1]) as YWeb's opinion page writes them, or None."""
    if not isinstance(value, dict) or not value:
        return None
    out: Dict[str, float] = {}
    for topic, raw in value.items():
        try:
            out[str(topic)] = max(0.0, min(1.0, float(raw)))
        except (TypeError, ValueError):
            continue
    return out or None


def _stubborn_list(value: Any) -> List[str]:
    """The topics whose opinion never changes: a list of names or a ``{topic: bool}`` map."""
    if isinstance(value, dict):
        return [str(t) for t, flag in value.items() if flag]
    if isinstance(value, (list, tuple, set)):
        return [str(t) for t in value]
    return []


def _profile_from_yweb(a: Dict[str, Any], owner: str) -> AgentProfile:
    return AgentProfile(
        name=a["name"],
        email=a["email"],
        password=a.get("password", ""),
        user_type=str(a.get("type") or ""),
        leaning=a.get("leaning", ""),
        age=int(a.get("age", 0) or 0),
        oe=a.get("oe", ""),
        co=a.get("co", ""),
        ex=a.get("ex", ""),
        ag=a.get("ag", ""),
        ne=a.get("ne", ""),
        language=a.get("language", "en"),
        owner=a.get("owner", owner),
        education_level=a.get("education_level", ""),
        round_actions=int(a.get("round_actions", 3) or 3),
        gender=a.get("gender", ""),
        nationality=a.get("nationality", ""),
        toxicity=a.get("toxicity", "no"),
        is_page=int(a.get("is_page", 0) or 0),
        daily_activity_level=int(a.get("daily_activity_level", 1) or 1),
        profession=a.get("profession", ""),
        activity_profile=a.get("activity_profile", "Always On"),
        interests=_interest_names(a.get("interests")),
        opinions=_opinion_map(a.get("opinions")),
        stubborn_topics=_stubborn_list(a.get("stubborn_topics")),
        rec_sys=a.get("rec_sys"),
        frec_sys=a.get("frec_sys"),
    )


def _profile_from_standalone(a: Dict[str, Any], owner: str) -> AgentProfile:
    return AgentProfile(
        name=a["username"],
        email=a.get("email") or f"{a['username']}@simulation.local",
        password=a.get("password", "simulation_agent"),
        user_type=str(a.get("user_type") or ""),
        leaning=a.get("leaning", "neutral"),
        age=int(a.get("age", 0) or 0),
        oe=a.get("oe") or "",
        co=a.get("co") or "",
        ex=a.get("ex") or "",
        ag=a.get("ag") or "",
        ne=a.get("ne") or "",
        language=a.get("language", "en"),
        owner=a.get("owner", owner),
        education_level=a.get("education_level") or "",
        round_actions=int(a.get("round_actions", 3) or 3),
        gender=a.get("gender") or "",
        nationality=a.get("nationality") or "",
        toxicity=a.get("toxicity", "no"),
        is_page=int(a.get("is_page", 0) or 0),
        daily_activity_level=int(a.get("daily_activity_level", 1) or 1),
        profession=a.get("profession", ""),
        activity_profile=a.get("activity_profile", "Always On"),
        interests=_interest_names(a.get("interests")),
        opinions=_opinion_map(a.get("opinions")),
        stubborn_topics=_stubborn_list(a.get("stubborn_topics")),
        rec_sys=a.get("recsys_type") if a.get("recsys_type") not in (None, "random") else None,
        frec_sys=a.get("frecsys_type") if a.get("frecsys_type") not in (None, "default") else None,
    )


def detect_format(data: Any) -> str:
    """``"yweb"`` or ``"standalone"``: the standalone file names its users ``username`` and may have a ``generation_config``."""
    agents = data.get("agents", []) if isinstance(data, dict) else data
    if isinstance(data, dict) and "generation_config" in data:
        return "standalone"
    if (
        agents
        and isinstance(agents[0], dict)
        and "username" in agents[0]
        and "name" not in agents[0]
    ):
        return "standalone"
    return "yweb"


def load_population(
    path: Path, fmt: str = "auto", owner: str = "admin", include_pages: bool = False
) -> Tuple[List[AgentProfile], Dict[str, Any]]:
    """The agents of a population file and its ``generation_config`` (empty when it has none).

    Pages (``is_page`` 1) are skipped unless ``include_pages`` (``news.pages``): in the forum the regular agents share
    links (as the reference client does), and a page only posts the news of its feed (F10).
    """
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    fmt = detect_format(data) if fmt == "auto" else fmt
    entries = data.get("agents", []) if isinstance(data, dict) else list(data)
    build = _profile_from_standalone if fmt == "standalone" else _profile_from_yweb
    profiles = [
        build(a, owner) for a in entries if include_pages or int(a.get("is_page", 0) or 0) != 1
    ]
    generation = data.get("generation_config", {}) if isinstance(data, dict) else {}
    return profiles, generation


def generate_from_config(
    generation: Dict[str, Any],
    config: Dict[str, Any],
    rng: random.Random,
    used: Set[str],
    owner: str,
) -> List[AgentProfile]:
    """The extra agents a ``generation_config`` asks for (``num_additional_agents``), with the reference generator."""
    count = int(generation.get("num_additional_agents", 0) or 0)
    return [generate_profile(config, rng, owner, used) for _ in range(max(count, 0))]


def load_network(path: Path, names: Iterable[str]) -> List[Tuple[str, str]]:
    """The ``(follower, followed)`` pairs of ``network.csv`` whose two names are in ``names``."""
    known = set(names)
    edges: List[Tuple[str, str]] = []
    with open(path, "r", newline="", encoding="utf-8") as handle:
        for row in csv.reader(handle):
            if len(row) < 2:
                continue
            follower, followed = row[0].strip(), row[1].strip()
            if not follower or not followed or follower == followed:
                continue
            if follower in known and followed in known:
                edges.append((follower, followed))
    return edges
