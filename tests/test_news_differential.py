"""News, shared links, images and image posts against the reference server: the same requests, the same posts and rows (F10).

The reference (YServerReddit through ``tools/ref_oracle_worker.py``) and YForum (the services over the converted database)
receive the same sequence of requests: news with and without an image, the same link again, the share-link dedupe, empty
text, scaffold text, topics (known and new), hashtags and mentions, lookups of articles, shares, image posts (new, reused,
with the community of the image as topic), their lookups and comments on images. The reference needs the two columns of
``websites`` that its clean schema lacks (allowlist A-6, DV-15): they are added to its copy of the database. Answers are
compared with the generated ids replaced by order of appearance (a 5xx matches any 5xx); the rows written are compared by
content with the queries of ``QUERIES`` (posts, websites, articles, images, image posts, article topics, post topics,
hashtags, mentions, sentiment).

Known differences, all declared: ``/get_article_by_title`` of an existing title (the reference answers 500; YForum the id,
checked on its own), the article id of ``/comment_image`` when it names no article and its sentiment row with topic -1
(DV-16: not written, so the join on interests leaves it out of the comparison).
"""

import json
import os
import random
import sqlite3

import pytest
from sqlalchemy import text

from tests.support.differential import ReferenceBackend, YForumBackend, reference_root
from tests.support.synth_forum import generate
from YForum.YServer.annotation import textual_data
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.integration

ROUTES = {
    "/news": ("news_service", "comment_news"),
    "/get_article": ("news_service", "get_article"),
    "/get_article_by_title": ("news_service", "article_by_title"),
    "/share": ("news_service", "share"),
    "/image_post": ("image_service", "create_image_post"),
    "/get_image_post": ("image_service", "get_image_post"),
    "/comment_image": ("image_service", "comment_image"),
}
ID_KEYS = ("article_id", "post_id", "image_post_id", "id")
USER_KEYS = ("user_id",)
ROUND_KEYS = ("tid", "fetched_on")


def build_requests(dataset, rnd):
    people = [u for u in dataset.rows("user_mgmt") if not u["is_page"]][:8]
    users = [u["id"] for u in people]
    names = [u["username"] for u in people]
    base = [r["iid"] for r in dataset.rows("interests")]
    topics = [row["interest"] for row in dataset.rows("interests")][:3]
    out = []

    def add(path, body, tag, method="POST"):
        out.append({"method": method, "path": path, "json": body, "tag": tag})

    def news(n, user, link, tweet, **extra):
        body = {
            "user_id": user,
            "tweet": tweet,
            "emotions": [],
            "hashtags": [],
            "mentions": [],
            "tid": 30 + n,
            "title": f"Title of {link}",
            "summary": f"Summary of {link}",
            "link": f"https://example.org/{link}",
            "publisher": "Example Daily",
            "rss": extra.pop("rss", "https://feeds.example.org/a.xml"),
            "leaning": "left",
            "country": "IT",
            "language": "en",
            "category": "politics",
            "fetched_on": 30,
        }
        body.update(extra)
        return body

    add(
        "/news",
        news(
            1,
            users[0],
            "budget",
            "NZ council approves the budget",
            image_url="https://img.example.org/budget.png",
            topics=[topics[0], "brandnew"],
            hashtags=["#Energy", "#ab", "Budget"],
            mentions=[f"@{names[1]}", "@nobody"],
        ),
        "first article with image, topics, hashtags, mentions",
    )
    add(
        "/news",
        news(2, users[1], "budget", "NZ second take on the budget", topics=[topics[0]]),
        "same link, other user, existing image and topic",
    )
    add(
        "/news",
        news(
            2,
            users[1],
            "budget",
            "NZ second take on the budget",
            is_share_link=True,
            topics=[topics[0]],
        ),
        "share link duplicate in the same round",
    )
    add(
        "/news",
        news(3, users[1], "budget", "NZ second take on the budget", is_share_link=True),
        "share link in another round",
    )
    add(
        "/news",
        news(
            3,
            users[2],
            "reform",
            "NZ reform splits parliament",
            rss="https://feeds.example.org/b.xml",
        ),
        "new website, no topics key",
    )
    add("/news", news(4, users[2], "saved", ""), "empty text saves the article only")
    add("/news", news(4, users[2], "saved2", '""'), "only quotes saves the article only")
    add(
        "/news",
        news(5, users[3], "saved", "NZ now commenting a saved article", topics=[]),
        "comment on a saved article, empty topics",
    )
    add(
        "/news",
        news(
            5,
            users[3],
            "other",
            "NZ another one with the same picture",
            image_url="https://img.example.org/budget.png",
            topics=[base and topics[1]],
        ),
        "image url already known for another article",
    )
    add(
        "/news",
        news(6, users[3], "x", "I am the handler of memory context"),
        "scaffold",
    )
    add("/news", news(6, 99999, "y", "NZ ghost user"), "unknown user")
    add("/news", {"tweet": "x", "user_id": users[0]}, "missing keys")
    add("/get_article", {"post_id": {"$post": 1}}, "article of a news post")
    add("/get_article", {"post_id": {"$post": 2}}, "article of another news post", method="GET")
    add("/get_article", {"post_id": 1}, "article of a post without article")
    add("/get_article", {"post_id": 9999999}, "article of an unknown post")
    add("/get_article", {}, "article without post id")
    add(
        "/get_article_by_title",
        {"title": "Title of budget"},
        "existing title (reference 500, DV-15)",
    )
    add("/get_article_by_title", {"title": "Title of nowhere"}, "unknown title")
    add("/get_article_by_title", {}, "title missing")
    add(
        "/share",
        {
            "user_id": users[4],
            "post_id": {"$post": 1},
            "text": '"NZ shared"',
            "emotions": [],
            "hashtags": ["#Shared", "x"],
            "mentions": [f"@{names[0]}"],
            "tid": 40,
        },
        "share a news post",
    )
    add(
        "/share",
        {
            "user_id": users[4],
            "post_id": {"$post": 1},
            "text": "NZ shared again",
            "emotions": [],
            "hashtags": [],
            "mentions": [],
            "tid": 41,
        },
        "share again",
    )
    add(
        "/share",
        {
            "user_id": users[5],
            "post_id": {"$post": 2},
            "text": "NZ shared a second",
            "emotions": [],
            "hashtags": [],
            "mentions": [],
            "tid": 41,
        },
        "share another",
    )
    add(
        "/share",
        {
            "user_id": users[5],
            "post_id": 9999999,
            "text": "NZ x",
            "emotions": [],
            "hashtags": [],
            "mentions": [],
            "tid": 41,
        },
        "share unknown",
    )

    def image_post(user, url, tweet, **extra):
        body = {
            "user_id": user,
            "tweet": tweet,
            "image_url": url,
            "image_description": extra.pop("description", "a grey cat on a sofa"),
            "emotions": [],
            "hashtags": [],
            "mentions": [],
            "tid": 42,
        }
        body.update(extra)
        return body

    add(
        "/image_post",
        image_post(
            users[0],
            "https://img.example.org/cat.jpg",
            "NZ look at this cat",
            hashtags=["#cats", "ab"],
            mentions=[f"@{names[2]}"],
            topics=[topics[2]],
        ),
        "image post with topics, hashtags, mentions",
    )
    add(
        "/image_post",
        image_post(
            users[1],
            "https://img.example.org/cat.jpg",
            "NZ the same cat again",
            description="another",
        ),
        "image post reuses the url and keeps its description",
    )
    add(
        "/image_post",
        image_post(users[1], "https://img.example.org/park.jpg", "NZ a park", description=""),
        "image post without description",
    )
    add(
        "/image_post",
        image_post(
            users[2],
            "https://img.example.org/park.jpg",
            "NZ the park once more",
            description="a park with trees",
        ),
        "image post fills an empty description",
    )
    add(
        "/image_post",
        image_post(users[2], "https://img.example.org/community.jpg", "NZ from the community"),
        "topic falls back to the community of the image",
    )
    add(
        "/image_post", image_post(users[2], "https://img.example.org/c.jpg", "ab"), "text too short"
    )
    add(
        "/image_post",
        image_post(users[2], "https://img.example.org/c.jpg", '"  "'),
        "text only quotes",
    )
    add(
        "/image_post",
        image_post(99999, "https://img.example.org/c.jpg", "NZ ghost"),
        "unknown user",
    )
    add("/image_post", {"user_id": users[0], "tweet": "NZ no url", "tid": 42}, "missing image_url")
    add("/get_image_post", {"post_id": {"$post": 5}}, "image post lookup")
    add("/get_image_post", {"post_id": 1}, "lookup on a plain post")
    add("/get_image_post", {"post_id": 9999999}, "lookup of an unknown post")
    add("/get_image_post", {}, "lookup without post id", method="GET")

    def comment(user, url, text_, article=None, **extra):
        body = {
            "user_id": user,
            "text": text_,
            "emotions": [],
            "hashtags": ["#pic", "x"],
            "tid": 43,
            "image_url": url,
            "image_description": "a mountain view",
        }
        if article is not None:
            body["article_id"] = article
        body.update(extra)
        return body

    add(
        "/comment_image",
        comment(users[0], "https://img.example.org/view.jpg", "NZ lovely view", article="x"),
        "comment on a new image",
    )
    add(
        "/comment_image",
        comment(users[1], "https://img.example.org/view.jpg", '"NZ same view"'),
        "comment on a known image",
    )
    add(
        "/comment_image",
        comment(
            users[1],
            "https://img.example.org/budget.png",
            "NZ the picture of the budget",
            article={"$article": 1},
        ),
        "comment on the image of an article",
    )
    add(
        "/comment_image",
        comment(
            users[2],
            "https://img.example.org/new2.jpg",
            "NZ new image of an article",
            article={"$article": 2},
        ),
        "new image tied to an article",
    )
    add(
        "/comment_image",
        comment(users[2], "https://img.example.org/v.jpg", "I am the handler"),
        "scaffold",
    )
    add("/comment_image", comment(users[2], "https://img.example.org/v.jpg", ""), "empty text")
    add("/comment_image", {"user_id": users[0], "text": "NZ x"}, "missing fields")
    return out


def resolve_reference(requests, post_base, article_base):
    out = []
    for request in requests:
        body = json.loads(json.dumps(request["json"]))
        for key, value in list(body.items()):
            if isinstance(value, dict) and "$post" in value:
                body[key] = post_base + value["$post"]
            if isinstance(value, dict) and "$article" in value:
                body[key] = article_base + value["$article"]
        out.append({**request, "json": body})
    return out


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    pytest.importorskip("nltk", reason="nltk is not installed (requirements-reference.txt)")
    lexicon = textual_data._ensure_vader_lexicon()
    if not textual_data.vader_available():
        pytest.skip("nltk or its VADER lexicon is not available")
    root = reference_root()
    if not (root / "y_server").exists():
        pytest.skip("the reference server is not checked out")
    work = tmp_path_factory.mktemp("news")
    os.environ["YF_ORACLE_APP_CONFIG"] = json.dumps(
        {"sentiment_annotation": True, "share_enabled": True}
    )
    if lexicon:
        os.environ["NLTK_DATA"] = lexicon
    dataset = generate(60, seed=11, n_rounds=48)
    reference = ReferenceBackend(dataset, work)
    (work / "y").mkdir()
    yforum = YForumBackend(dataset, reference.database, work / "y")
    config = ServiceConfig(
        sentiment_annotation=True,
        extra={"share_enabled": True, "news_reference_title_500": True},
    )
    yforum.services = build_services(yforum.engine, config)
    # the two columns of websites that the clean schema of the reference lacks (allowlist A-6)
    con = sqlite3.connect(str(reference.database))
    con.execute("ALTER TABLE websites ADD COLUMN fetch_images_from_url BOOLEAN DEFAULT 0")
    con.execute("ALTER TABLE websites ADD COLUMN fetch_images_timeout INTEGER DEFAULT 10")
    # an image of a community, for the fallback of the topic
    con.execute(
        "INSERT INTO image_posts (url, subreddit, description, used) VALUES (?, ?, ?, 0)",
        ("https://img.example.org/community.jpg", "photography", "a field"),
    )
    post_base = con.execute("SELECT max(id) FROM post").fetchone()[0] or 0
    article_base = con.execute("SELECT max(id) FROM articles").fetchone()[0] or 0
    con.commit()
    con.close()
    yforum.services.news_repo.create_image_post(
        dict(
            url="https://img.example.org/community.jpg",
            subreddit="photography",
            description="a field",
            used=False,
        )
    )
    requests = build_requests(dataset, random.Random(4))
    answers = reference.run(resolve_reference(requests, post_base, article_base))
    yield dataset, reference, yforum, requests, answers
    yforum.close()
    os.environ.pop("YF_ORACLE_APP_CONFIG", None)
    if lexicon:
        os.environ.pop("NLTK_DATA", None)


def new_ids(yforum, table):
    """Ids of the rows the requests created, in the order they were written."""
    order = "seq" if table in ("post", "articles", "images") else "rowid"
    with yforum.engine.connect() as conn:
        rows = [r[0] for r in conn.execute(text(f"SELECT id FROM {table} ORDER BY {order}"))]
    return rows


def to_yforum(yforum, dataset, request):
    body = json.loads(json.dumps(request["json"]))
    base_posts = {yforum.mapper("post", p["id"]) for p in dataset.rows("post")}
    posts = [i for i in new_ids(yforum, "post") if i not in base_posts]
    base_articles = {yforum.mapper("articles", a["id"]) for a in dataset.rows("articles")}
    articles = [i for i in new_ids(yforum, "articles") if i not in base_articles]
    for key, value in list(body.items()):
        if isinstance(value, dict) and "$post" in value:
            body[key] = posts[value["$post"] - 1] if len(posts) >= value["$post"] else "missing"
        elif isinstance(value, dict) and "$article" in value:
            body[key] = (
                articles[value["$article"] - 1] if len(articles) >= value["$article"] else "missing"
            )
        elif key in USER_KEYS and isinstance(value, int):
            body[key] = yforum.mapper("user_mgmt", value)
        elif key in ROUND_KEYS and isinstance(value, int):
            body[key] = yforum.mapper("rounds", value)
        elif key == "post_id" and isinstance(value, int):
            body[key] = yforum.mapper("post", value)
        elif key == "article_id" and isinstance(value, int):
            body[key] = yforum.mapper("articles", value)
    return body


def call_yforum(yforum, dataset, request):
    service, method = ROUTES[request["path"]]
    try:
        body = to_yforum(yforum, dataset, request)
        return 200, getattr(getattr(yforum.services, service), method)(body)
    except InvalidRequest as exc:
        return exc.status, exc.body
    except Exception:
        return 500, None


class Labels:
    """Generated ids as labels by order of appearance, per kind of key."""

    def __init__(self):
        self.labels = {}

    def walk(self, node, key=None):
        if isinstance(node, dict):
            return {k: self.walk(v, k) for k, v in node.items()}
        if isinstance(node, list):
            return [self.walk(v, key) for v in node]
        if key in ID_KEYS and node is not None and not isinstance(node, (bool, float)):
            return self.labels.setdefault((key, node), f"{key}#{len(self.labels)}")
        return node


def comparable(status, body):
    return "5xx" if status >= 500 else (status, body)


@pytest.fixture(scope="module")
def replayed(world):
    dataset, reference, yforum, requests, answers = world
    labels_ref, labels_yf = Labels(), Labels()
    pairs = []
    for request, answer in zip(requests, answers):
        status, body = call_yforum(yforum, dataset, request)
        pairs.append(
            (
                request,
                comparable(answer["status"], labels_ref.walk(answer["body"])),
                comparable(status, labels_yf.walk(body)),
                body,
            )
        )
    return pairs


# the rows written, by content (ids are not comparable: UUIDs against integers)
QUERIES = {
    "posts": (
        "select p.tweet, u.username, {round}, case when p.comment_to in ('-1', -1) then 1 else 0 end, "
        "case when p.thread_id = p.id then 1 else 0 end, a.title, i.url, ip.url, o.tweet "
        "from post p join user_mgmt u on u.id = p.user_id join rounds r on r.id = p.round "
        "left join articles a on a.id = p.news_id left join images i on i.id = p.image_id "
        "left join image_posts ip on ip.id = p.image_post_id left join post o on o.id = p.shared_from "
        "where p.tweet like 'NZ%' or p.tweet like '%shared%'"
    ),
    "websites": "select name, rss, leaning, category, language, country from websites where rss like 'https://feeds.example.org/%'",
    "articles": (
        "select a.title, a.summary, a.link, w.rss from articles a join websites w on w.id = a.website_id "
        "where a.link like 'https://example.org/%' and a.link not like 'https://example.org/a/%' and a.link != 'https://example.org/y'"
    ),
    "images": (
        "select i.url, i.description, a.title from images i left join articles a on a.id = i.article_id "
        "where i.url like '%view%' or i.url like '%budget%' or i.url like '%new2%'"
    ),
    "image_posts": "select url, description, subreddit, used from image_posts",
    "article_topics": (
        "select a.title, i.interest from article_topics t join articles a on a.id = t.article_id "
        "join interests i on i.iid = t.topic_id"
    ),
    "post_topics": (
        "select p.tweet, i.interest from post_topics t join post p on p.id = t.post_id "
        "join interests i on i.iid = t.topic_id where p.tweet like 'NZ%'"
    ),
    "hashtags": (
        "select p.tweet, lower(h.hashtag) from post_hashtags x join post p on p.id = x.post_id "
        "join hashtags h on h.id = x.hashtag_id where p.tweet like 'NZ%'"
    ),
    "mentions": (
        "select p.tweet, u.username, {mention_round} from mentions m join post p on p.id = m.post_id "
        "join user_mgmt u on u.id = m.user_id join rounds r on r.id = m.round where p.tweet like 'NZ%'"
    ),
    "sentiment": (
        "select p.tweet, i.interest, round(s.pos,6), round(s.neg,6), round(s.neu,6), round(s.compound,6), "
        "coalesce(s.sentiment_parent,''), s.is_post from post_sentiment s join post p on p.id = s.post_id "
        "join interests i on i.iid = s.topic_id where p.tweet like 'NZ%'"
    ),
}


def rows(con, sql, side):
    sql = sql.replace("{round}", "r.seq" if side == "yforum" else "p.round").replace(
        "{mention_round}", "r.seq" if side == "yforum" else "m.round"
    )
    if side == "reference":
        sql = sql.replace("join rounds r on r.id = p.round ", "").replace(
            "join rounds r on r.id = m.round ", ""
        )
    return sorted(tuple(r) for r in con.execute(sql).fetchall())


def test_every_answer_matches_the_reference(replayed):
    differences = [
        f"{request['tag']}: reference {ref} vs YForum {got}"
        for request, ref, got, _ in replayed
        if ref != got
    ]
    assert not differences, "\n".join(differences)


def test_the_requests_exercise_the_routes(replayed):
    paths = {request["path"] for request, *_ in replayed}
    assert paths == set(ROUTES)
    posts = [r for r in replayed if r[0]["path"] in ("/news", "/image_post") and r[1] != "5xx"]
    assert len(posts) >= 12


@pytest.mark.parametrize("name", sorted(QUERIES))
def test_the_rows_written_are_the_same(world, replayed, name):
    dataset, reference, yforum, *_ = world
    ref_con = sqlite3.connect(str(reference.database))
    yf_con = sqlite3.connect(str(yforum.engine.url.database))
    try:
        expected = rows(ref_con, QUERIES[name], "reference")
        got = rows(yf_con, QUERIES[name], "yforum")
    finally:
        ref_con.close()
        yf_con.close()
    assert expected, f"the reference wrote no {name} rows"
    assert got == expected


def test_a_post_of_a_news_article_has_its_article_and_the_dedupe_keeps_one(world, replayed):
    """The same user, round and article with ``is_share_link`` answers the post that exists, without a second post (the
    share link of another round is a new post)."""
    dataset, reference, yforum, *_ = world
    answer = {r[0]["tag"]: r[3] for r in replayed}
    first = answer["same link, other user, existing image and topic"]
    again = answer["share link duplicate in the same round"]
    assert again["message"] == "duplicate_suppressed"
    assert again["post_id"] == first["post_id"]
    with yforum.engine.connect() as conn:
        count = conn.execute(
            text("SELECT count(*) FROM post WHERE tweet = 'NZ second take on the budget'")
        ).scalar()
    assert (
        count == 2
    )  # the round of the first call and the round of the share link of another round


def test_get_article_by_title_of_an_existing_title_answers_the_article(world):
    """The reference reads a column that does not exist (500); YForum answers the id (DV-15), unless the flag restores it."""
    dataset, reference, yforum, *_ = world
    service = yforum.services.news_service
    title = "Title of budget"
    with pytest.raises(InvalidRequest) as flagged:
        service.article_by_title({"title": title})
    assert flagged.value.status == 500
    service.config.extra["news_reference_title_500"] = False
    try:
        answer = service.article_by_title({"title": title})
    finally:
        service.config.extra["news_reference_title_500"] = True
    assert set(answer) == {"article_id"}
