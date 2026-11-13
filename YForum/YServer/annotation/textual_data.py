# Provenance: copied from YServerReddit y_server/content_analysis/textual_data.py (commit efc237a).
# Changes: the toxicity row is not built from the Flask model but returned as a dict of column values (toxicity_values) and written by a repository callback; the VADER analyzer is created once per process and finds its lexicon in the nltk data or, when nltk has none and no network is available, in the lexicon file shipped by the vaderSentiment package (the same file); a text of the reference is unchanged otherwise
"""Annotation functions of the server: VADER sentiment and toxicity (Detoxify or the Perspective API).

The functions are the ones of the reference (``content_analysis/textual_data.py``) and give the same output; the
reference-side behavior is kept, in particular the fallback of ``toxicity``: any failure (the model package missing, no
network for the API) is printed and the text simply has no toxicity row, the request does not fail.
"""

from __future__ import annotations

import os
import threading
import zipfile
from pathlib import Path
from typing import Any, Callable, Dict, Optional

_DETOXIFY_SCORER = None
_DETOXIFY_LOCK = threading.Lock()
_ANALYZER = None
_ANALYZER_LOCK = threading.Lock()

TOXICITY_COLUMNS = (
    "toxicity",
    "severe_toxicity",
    "identity_attack",
    "insult",
    "profanity",
    "threat",
    "sexually_explicit",
    "flirtation",
)


def _configure_model_cache_env():
    root = Path(os.environ.get("YSOCIAL_MODEL_CACHE_DIR", "~/.cache/ysocial_models")).expanduser()
    hf_home = root / "huggingface"
    transformers_cache = hf_home / "transformers"
    hub_cache = hf_home / "hub"
    torch_home = root / "torch"

    for path in (root, hf_home, transformers_cache, hub_cache, torch_home):
        path.mkdir(parents=True, exist_ok=True)

    os.environ.setdefault("YSOCIAL_MODEL_CACHE_DIR", str(root))
    os.environ.setdefault("HF_HOME", str(hf_home))
    os.environ.setdefault("TRANSFORMERS_CACHE", str(transformers_cache))
    os.environ.setdefault("HUGGINGFACE_HUB_CACHE", str(hub_cache))
    os.environ.setdefault("TORCH_HOME", str(torch_home))


def _to_scalar(value):
    if isinstance(value, (list, tuple)):
        if not value:
            return 0.0
        value = value[0]
    try:
        return float(value)
    except Exception:
        return 0.0


def toxicity_values(scores) -> Dict[str, float]:
    """The columns of a ``post_toxicity`` row from a Detoxify or Perspective score dict (``_persist_toxicity_scores``)."""
    return dict(
        toxicity=_to_scalar(scores.get("toxicity", scores.get("TOXICITY", 0.0))),
        severe_toxicity=_to_scalar(
            scores.get("severe_toxicity", scores.get("SEVERE_TOXICITY", 0.0))
        ),
        identity_attack=_to_scalar(
            scores.get("identity_attack", scores.get("IDENTITY_ATTACK", 0.0))
        ),
        insult=_to_scalar(scores.get("insult", scores.get("INSULT", 0.0))),
        profanity=_to_scalar(scores.get("obscene", scores.get("PROFANITY", 0.0))),
        threat=_to_scalar(scores.get("threat", scores.get("THREAT", 0.0))),
        sexually_explicit=_to_scalar(
            scores.get("sexual_explicit", scores.get("SEXUALLY_EXPLICIT", 0.0))
        ),
        flirtation=_to_scalar(scores.get("FLIRTATION", 0.0)),
    )


def _get_detoxify_scorer():
    global _DETOXIFY_SCORER
    if _DETOXIFY_SCORER is not None:
        return _DETOXIFY_SCORER
    with _DETOXIFY_LOCK:
        if _DETOXIFY_SCORER is None:
            _configure_model_cache_env()
            from detoxify import Detoxify

            _DETOXIFY_SCORER = Detoxify("original")
    return _DETOXIFY_SCORER


def _detoxify_scores(text):
    scorer = _get_detoxify_scorer()
    raw_scores = scorer.predict(str(text or ""))
    return {
        "toxicity": raw_scores.get("toxicity", 0.0),
        "severe_toxicity": raw_scores.get("severe_toxicity", raw_scores.get("toxicity", 0.0)),
        "identity_attack": raw_scores.get("identity_attack", 0.0),
        "insult": raw_scores.get("insult", 0.0),
        "obscene": raw_scores.get("obscene", 0.0),
        "threat": raw_scores.get("threat", 0.0),
        "sexual_explicit": raw_scores.get("sexual_explicit", 0.0),
        "FLIRTATION": 0.0,
    }


def _perspective_scores(text, api_key):
    from perspective import PerspectiveAPI

    p = PerspectiveAPI(api_key)
    return p.score(
        str(text or ""),
        tests=[
            "TOXICITY",
            "SEVERE_TOXICITY",
            "IDENTITY_ATTACK",
            "INSULT",
            "PROFANITY",
            "THREAT",
            "SEXUALLY_EXPLICIT",
            "FLIRTATION",
        ],
    )


def _ensure_vader_lexicon() -> Optional[str]:
    """Put the VADER lexicon where nltk looks for it when nltk has none (the nltk download needs the network).

    ``vaderSentiment`` ships the very same ``vader_lexicon.txt``; it is repackaged as the zip nltk expects. Returns
    the folder to use as ``NLTK_DATA`` (for another process), or ``None`` when nltk has the lexicon itself.
    """
    import nltk

    try:
        nltk.data.find("sentiment/vader_lexicon.zip")
        return None
    except LookupError:
        pass
    import vaderSentiment

    root = Path(os.environ.get("YSOCIAL_MODEL_CACHE_DIR", "~/.cache/ysocial_models")).expanduser()
    target = root / "nltk_data" / "sentiment" / "vader_lexicon.zip"
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        lexicon = Path(vaderSentiment.__file__).parent / "vader_lexicon.txt"
        with zipfile.ZipFile(target, "w") as archive:
            archive.write(lexicon, "vader_lexicon/vader_lexicon.txt")
    if str(target.parents[1]) not in nltk.data.path:
        nltk.data.path.insert(0, str(target.parents[1]))
    return str(target.parents[1])


def _analyzer():
    global _ANALYZER
    if _ANALYZER is None:
        with _ANALYZER_LOCK:
            if _ANALYZER is None:
                from nltk.sentiment import SentimentIntensityAnalyzer

                try:
                    _ANALYZER = SentimentIntensityAnalyzer()
                except LookupError:
                    _ensure_vader_lexicon()
                    _ANALYZER = SentimentIntensityAnalyzer()
    return _ANALYZER


def vader_sentiment(text):
    sentiment = _analyzer().polarity_scores(text)
    return sentiment


def vader_available() -> bool:
    try:
        _analyzer()
        return True
    except Exception:
        return False


def should_annotate_toxicity(config):
    return bool((config or {}).get("toxicity_annotation", False))


def should_annotate_sentiment(config):
    return bool((config or {}).get("sentiment_annotation", False))


def should_annotate_emotions(config):
    return bool((config or {}).get("emotion_annotation", False))


def toxicity_scores(text, api_key=None) -> Optional[Dict[str, float]]:
    """The column values of the toxicity row of ``text``; ``None`` when the model or the API is not available."""
    try:
        scores = _perspective_scores(text, api_key) if api_key else _detoxify_scores(text)
        return toxicity_values(scores)
    except Exception as e:
        print(e)
        return None


def toxicity(
    text: str,
    api_key: Optional[str],
    post_id: Any,
    add_row: Callable[[Dict[str, Any]], Any],
    enabled: bool = True,
) -> None:
    """Score ``text`` and hand the row to ``add_row`` (reference ``toxicity``; the database is the callback)."""
    try:
        if not enabled:
            return
        values = toxicity_scores(text, api_key)
        if values is None:
            return
        add_row({"post_id": post_id, **values})
    except Exception as e:
        print(e)
        return
