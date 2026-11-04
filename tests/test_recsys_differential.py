"""Differential test of the content recommender (F4): every mode against the real reference, dataset by dataset.

The same synthetic forum (``tests/support/synth_forum.py``) is served by the reference server (YServerReddit, in a
subprocess) and, converted with UUIDs that carry no order, by YForum; for every sampled user, mode and parameter variant
the two ordered lists must be equal. ``default`` draws at random in both stacks, so it is compared by membership and size
(the candidate set is the reference's answer to the same request without a limit).

Datasets: 100 users (every user) and 1,000 users (a fixed-seed sample plus the edge users) are integration tests; the
10,000-user dataset is marked ``differential`` and runs only with ``-m differential`` (``YF_DIFF_MODES=rchrono,top``
restricts the modes that one run asks the reference, to keep a run short). Needs the reference checkout (YFORUM_REF_ROOT).
"""

import os
import shutil
from typing import Dict, List

import pytest

from tests.support import differential as d
from tests.support.synth_forum import generate, golden_dataset, sample_users
from YForum.YServer.recommendation.content_recommender import ContentRecommender

MODES = ContentRecommender.mode_names()
BATCH = [m for m in os.environ.get("YF_DIFF_MODES", "").split(",") if m] or MODES

if not (d.reference_root() / "y_server").is_dir():  # pragma: no cover - depends on the checkout
    pytest.skip(
        "the reference YServerReddit is not checked out (set YFORUM_REF_ROOT)",
        allow_module_level=True,
    )


class World:
    """A dataset served by both stacks; the modes asked together share one run of the reference."""

    def __init__(self, n_users: int, folder, sample: int, seed: int = 7, dataset=None):
        self.dataset = dataset or generate(n_users, seed=seed)
        self.users = sample_users(self.dataset, sample)
        self.folder = folder
        self.reference = d.ReferenceBackend(self.dataset, folder)
        self.yforum = d.YForumBackend(self.dataset, self.reference.database, folder)
        self.cache = {}

    def close(self):
        self.yforum.close()
        shutil.rmtree(self.folder, ignore_errors=True)

    def prefetch(self, modes) -> None:
        """Ask both stacks every request of ``modes`` (one reference process for all of them)."""
        modes = [m for m in modes if m not in self.cache]
        batches = []
        for mode in modes:
            requests = d.read_requests(self.dataset, self.users, modes=(mode,))
            unbounded = []
            if (
                mode == "default"
            ):  # the candidate set of a random mode: the same request without a limit
                unbounded = [dict(r, json=dict(r["json"], limit=10**9)) for r in requests]
            batches.append((mode, requests, unbounded))
        plain = [
            x for _, requests, unbounded in batches for x in d.strip_tags(requests + unbounded)
        ]
        reference, yforum = self.reference.run(plain), self.yforum.run(plain)
        start = 0
        for mode, requests, unbounded in batches:
            stop = start + len(requests) + len(unbounded)
            self.cache[mode] = (requests, unbounded, reference[start:stop], yforum[start:stop])
            start = stop

    def compare_mode(self, mode: str, report: d.Report) -> None:
        self.prefetch(BATCH if mode in BATCH else [mode])
        requests, unbounded, reference, yforum = self.cache[mode]
        n = len(requests)
        if mode == "default":
            d.compare_unbounded(unbounded, reference[n:], yforum[n:], report)
            universe = {i: (r["body"] or []) for i, r in enumerate(reference[n:])}
            d.compare_random_reads(requests, reference[:n], yforum[:n], universe, report)
        else:
            d.compare_requests(requests, reference, yforum, report)

    # ------------------------------------------------------------------ /search and /read_mentions

    def tagging_users(self, extra: int = 4) -> List[int]:
        """The sample plus the users with the most distinct hashtags (more than ``/search`` keeps)."""
        owner = {p["id"]: p["user_id"] for p in self.dataset.rows("post")}
        tags: Dict[int, set] = {}
        for row in self.dataset.rows("post_hashtags"):
            tags.setdefault(owner[row["post_id"]], set()).add(row["hashtag_id"])
        heaviest = sorted(tags, key=lambda u: (-len(tags[u]), u))[:extra]
        return list(dict.fromkeys(list(self.users) + heaviest))

    def mentioned_users(self, extra: int = 40) -> List[int]:
        holders = sorted({m["user_id"] for m in self.dataset.rows("mentions") if not m["answered"]})
        return list(dict.fromkeys(list(self.users) + holders[:extra]))

    def compare_search(self, report: d.Report) -> None:
        requests = d.search_requests(self.dataset, self.tagging_users())
        plain = d.strip_tags(requests)
        reference, yforum = self.reference.run(plain), self.yforum.run(plain)
        d.compare_search(
            requests, reference, yforum, self.reference.database, report, backend=self.yforum
        )

    def compare_mentions(self, report: d.Report) -> None:
        users = self.mentioned_users()
        database = self.reference.database
        for name, window in (
            ("short", 10),
            ("wide", None),
        ):  # the short window drains first, then the rest
            requests = d.mention_phase(self.dataset, users, database, window, name)
            plain = d.strip_tags(requests)
            reference, yforum = self.reference.run(plain), self.yforum.run(plain)
            d.compare_mentions(requests, reference, yforum, report)
        edges = d.mention_edge_requests(users)
        plain = d.strip_tags(edges)
        d.compare_requests(edges, self.reference.run(plain), self.yforum.run(plain), report)

    # ------------------------------------------------------------------ /follow_suggestions

    def follow_users(self) -> List[int]:
        return self.users

    def compare_follow(self, report: d.Report) -> None:
        users = self.follow_users()
        leaning = {u["id"]: u["leaning"] for u in self.dataset.rows("user_mgmt")}
        requests = d.follow_requests(users) + d.follow_edge_requests(users)
        plain = d.strip_tags(requests)
        reference, yforum = self.reference.run(plain), self.yforum.run(plain)
        d.compare_follow(requests, reference, yforum, report, leaning, list(leaning))


def run_follow(world: World):
    report = d.Report()
    world.compare_follow(report)
    d.record(report, "follow_suggestions", world.dataset)
    assert report.total > 0
    assert report.different == 0, report.table() + "\n" + "\n".join(report.samples)
    return report


def run_mode(world: World, mode: str):
    report = d.Report()
    world.compare_mode(mode, report)
    d.record(report, f"read:{mode}", world.dataset)
    assert report.total > 0
    assert report.different == 0, report.table() + "\n" + "\n".join(report.samples)
    return report


def run_search(world: World):
    report = d.Report()
    world.compare_search(report)
    d.record(report, "search", world.dataset)
    assert report.total > 0
    assert report.different == 0, report.table() + "\n" + "\n".join(report.samples)
    return report


def run_mentions(world: World):
    report = d.Report()
    world.compare_mentions(report)
    d.record(report, "read_mentions", world.dataset)
    assert report.total > 0
    assert report.different == 0, report.table() + "\n" + "\n".join(report.samples)
    return report


@pytest.fixture(scope="module")
def world_100(tmp_path_factory):
    world = World(100, tmp_path_factory.mktemp("rec100"), sample=100)
    yield world
    world.close()


@pytest.fixture(scope="module")
def world_real(tmp_path_factory):
    """The reduced real dataset: what a real run of the reference wrote (``golden_dataset``)."""
    dataset = golden_dataset()
    world = World(
        dataset.n_users, tmp_path_factory.mktemp("real"), sample=dataset.n_users, dataset=dataset
    )
    yield world
    world.close()


@pytest.fixture(scope="module")
def world_1000(tmp_path_factory):
    world = World(1000, tmp_path_factory.mktemp("rec1000"), sample=40)
    yield world
    world.close()


@pytest.fixture(scope="module")
def world_10000(tmp_path_factory):
    world = World(10000, tmp_path_factory.mktemp("rec10000"), sample=30)
    yield world
    world.close()


@pytest.mark.integration
@pytest.mark.parametrize("mode", MODES)
def test_mode_matches_the_reference_on_100_users(world_100, mode):
    """Every user of the 100-user forum, every variant (wide, short window, tuned hot, articles)."""
    run_mode(world_100, mode)


@pytest.mark.integration
@pytest.mark.parametrize("mode", MODES)
def test_mode_matches_the_reference_on_1000_users(world_1000, mode):
    """A fixed-seed sample of the 1,000-user forum plus the edge users (no followers, no posts, no interests, a page)."""
    run_mode(world_1000, mode)


@pytest.mark.differential
@pytest.mark.parametrize("mode", MODES)
def test_mode_matches_the_reference_on_10000_users(world_10000, mode):
    """A fixed-seed sample of the 10,000-user forum plus the edge users."""
    run_mode(world_10000, mode)


@pytest.mark.integration
def test_search_matches_the_reference_on_100_users(world_100):
    run_search(world_100)


@pytest.mark.integration
def test_search_matches_the_reference_on_1000_users(world_1000):
    run_search(world_1000)


@pytest.mark.differential
def test_search_matches_the_reference_on_10000_users(world_10000):
    run_search(world_10000)


@pytest.mark.integration
def test_read_mentions_matches_the_reference_on_100_users(world_100):
    run_mentions(world_100)


@pytest.mark.integration
def test_read_mentions_matches_the_reference_on_1000_users(world_1000):
    run_mentions(world_1000)


@pytest.mark.differential
def test_read_mentions_matches_the_reference_on_10000_users(world_10000):
    run_mentions(world_10000)


@pytest.mark.integration
def test_follow_suggestions_match_the_reference_on_100_users(world_100):
    run_follow(world_100)


@pytest.mark.integration
def test_follow_suggestions_match_the_reference_on_1000_users(world_1000):
    run_follow(world_1000)


@pytest.mark.differential
def test_follow_suggestions_match_the_reference_on_10000_users(world_10000):
    run_follow(world_10000)


@pytest.mark.integration
def test_the_redis_variant_gives_the_same_lists_as_the_sql_one_on_100_users(world_100):
    """The read-through cache (in-memory client; a real Redis too when YF_REDIS_URL answers) cold and warm, every
    deterministic mode: the lists equal the SQL ones, hence the reference's."""
    from tests.test_recsys_cache import MemoryClient
    from YForum.YServer.service_factory import ServiceConfig, build_services

    clients = [MemoryClient()]
    url = os.environ.get("YF_REDIS_URL")
    real = d_redis(url) if url else None
    if real is not None:
        real.flushdb()
        clients.append(real)
    modes = [m for m in MODES if m != "default"]
    requests = d.read_requests(world_100.dataset, world_100.users[:30], modes=modes)
    plain = d.strip_tags(requests)
    expected = world_100.yforum.run(plain)
    for client in clients:
        services = build_services(
            world_100.yforum.engine, ServiceConfig(extra={"recsys_cache": client})
        )
        backend = world_100.yforum
        saved, backend.services = backend.services, services
        try:
            for _ in range(2):  # cold, then warm
                got = backend.run(plain)
                assert [g["body"] for g in got] == [e["body"] for e in expected]
        finally:
            backend.services = saved
        assert services.recsys_repo.hits > 0


def d_redis(url):
    from YForum.YServer.repositories.redis_recsys import make_redis_client

    return make_redis_client(url)


@pytest.mark.integration
@pytest.mark.parametrize("mode", MODES)
def test_mode_matches_the_reference_on_the_reduced_real_dataset(world_real, mode):
    """Every user of the data a real reference run left, every variant."""
    run_mode(world_real, mode)


@pytest.mark.integration
def test_search_mentions_and_follow_match_the_reference_on_the_reduced_real_dataset(world_real):
    run_search(world_real)
    run_mentions(world_real)
    run_follow(world_real)
