"""F10: news, shared links, images and image posts as services: dedupe, modules, sharing off by default, fallbacks."""

import logging

import pytest
from sqlalchemy import text

from tests.support.mini_forum import MiniForum
from YForum.YServer.service_factory import ServiceConfig, build_services
from YForum.YServer.services.errors import InvalidRequest

pytestmark = pytest.mark.unit


def make(engine, **config):
    forum = MiniForum(engine)
    users = [forum.user(f"u{i}") for i in range(3)]
    rnd = forum.round()
    services = build_services(engine, ServiceConfig(**config), logging.getLogger("t"))
    return forum, users, rnd, services


def news_body(user, rnd, link="a", tweet="a comment on the article", **extra):
    body = {
        "user_id": user,
        "tweet": tweet,
        "emotions": [],
        "hashtags": [],
        "mentions": [],
        "tid": rnd,
        "title": f"Title {link}",
        "summary": f"Summary {link}",
        "link": f"https://example.org/{link}",
        "publisher": "Daily",
        "rss": "https://feeds.example.org/a.xml",
        "leaning": "left",
        "country": "IT",
        "language": "en",
        "category": "politics",
        "fetched_on": rnd,
    }
    body.update(extra)
    return body


def count(engine, sql):
    with engine.connect() as conn:
        return conn.execute(text(sql)).scalar()


def test_news_writes_site_article_image_post_and_topics(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine)
    out = services.news_service.comment_news(
        news_body(users[0], rnd, image_url="https://img/x.png", topics=["climate", "new"])
    )
    assert out["status"] == 200 and out["post_id"] and out["article_id"]
    assert count(sqlite_engine, "select count(*) from websites") == 1
    assert count(sqlite_engine, "select count(*) from images where article_id is not null") == 1
    assert count(sqlite_engine, "select count(*) from article_topics") == 2
    assert count(sqlite_engine, "select count(*) from post_topics") == 2
    assert (
        count(
            sqlite_engine,
            "select count(*) from post where news_id is not null and image_id is not null",
        )
        == 1
    )


def test_the_same_link_reuses_the_article_and_the_share_link_is_deduped_in_the_round(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine)
    svc = services.news_service
    first = svc.comment_news(news_body(users[0], rnd, is_share_link=True))
    other = svc.comment_news(news_body(users[1], rnd, tweet="someone else"))
    again = svc.comment_news(news_body(users[0], rnd, is_share_link=True))
    assert other["article_id"] == first["article_id"]
    assert again["message"] == "duplicate_suppressed" and again["post_id"] == first["post_id"]
    assert count(sqlite_engine, "select count(*) from articles") == 1
    assert count(sqlite_engine, "select count(*) from post") == 2  # no duplicate, none lost


def test_a_link_without_the_share_flag_is_a_new_post(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine)
    svc = services.news_service
    svc.comment_news(news_body(users[0], rnd))
    svc.comment_news(news_body(users[0], rnd))
    assert count(sqlite_engine, "select count(*) from post") == 2


def test_empty_text_only_saves_the_article(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine)
    out = services.news_service.comment_news(news_body(users[0], rnd, tweet=""))
    assert "post_id" not in out and out["article_id"]
    assert count(sqlite_engine, "select count(*) from post") == 0


def test_scaffold_text_and_unknown_user_are_refused_and_write_nothing(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine)
    with pytest.raises(InvalidRequest) as scaffold:
        services.news_service.comment_news(news_body(users[0], rnd, tweet="I am the handler"))
    assert scaffold.value.status == 422
    with pytest.raises(InvalidRequest) as ghost:
        services.news_service.comment_news(news_body("nope", rnd))
    assert ghost.value.status == 500
    assert count(sqlite_engine, "select count(*) from articles") == 0


def test_the_reference_flags_restore_its_500s(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine, extra={"news_reference_schema_500": True})
    with pytest.raises(InvalidRequest) as err:
        services.news_service.comment_news(news_body(users[0], rnd))
    assert err.value.status == 500


def test_article_lookups(sqlite_engine):
    forum, users, rnd, services = make(sqlite_engine)
    svc = services.news_service
    out = svc.comment_news(news_body(users[0], rnd))
    assert svc.get_article({"post_id": out["post_id"]}) == {
        "summary": "Summary a",
        "title": "Title a",
    }
    plain = forum.post(users[0], rnd)
    assert svc.get_article({"post_id": plain}) == {"status": 404}
    assert svc.article_by_title({"title": "Title a"}) == {"article_id": out["article_id"]}
    assert svc.article_by_title({"title": "nope"}) == {"status": 404}
    with pytest.raises(InvalidRequest):
        svc.get_article({"post_id": "x"})


def test_sharing_is_off_unless_the_experiment_enables_it(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine)
    body = {
        "user_id": users[1],
        "post_id": users[0],
        "text": "t",
        "emotions": [],
        "hashtags": [],
        "mentions": [],
        "tid": rnd,
    }
    with pytest.raises(InvalidRequest) as err:
        services.news_service.share(body)
    assert err.value.status == 403 and err.value.body["status"] == 403


def test_share_creates_one_post_per_user_and_answers_already_shared(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine, extra={"share_enabled": True})
    svc = services.news_service
    original = svc.comment_news(news_body(users[0], rnd, topics=["climate"]))["post_id"]
    body = {
        "user_id": users[1],
        "post_id": original,
        "text": '"sharing"',
        "emotions": [],
        "hashtags": ["#abc"],
        "mentions": [],
        "tid": rnd,
    }
    assert svc.share(body) == {"status": 200}
    again = svc.share(body)
    assert again["message"] == "Already shared"
    assert count(sqlite_engine, "select count(*) from post where shared_from != '-1'") == 1
    assert (
        count(
            sqlite_engine,
            "select count(*) from post p join post o on o.id = p.shared_from where p.news_id = o.news_id",
        )
        == 1
    )


def test_share_enabled_by_the_configuration_section():
    cfg = ServiceConfig.from_simulation({"share": {"enabled": True}})
    assert cfg.extra["share_enabled"] is True
    assert "share_enabled" not in ServiceConfig.from_simulation({}).extra


def test_modules_switch_the_routes_off(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine, modules=["voting"])
    with pytest.raises(InvalidRequest) as err:
        services.news_service.comment_news(news_body(users[0], rnd))
    assert err.value.status == 404
    with pytest.raises(InvalidRequest):
        services.image_service.create_image_post({})
    with pytest.raises(InvalidRequest):
        services.image_service.comment_image({})
    assert ServiceConfig.from_simulation({"modules": ["news"]}).modules == ["news"]
    assert ServiceConfig.from_simulation({}).modules is None


def image_body(user, rnd, url="https://img/cat.jpg", tweet="look at this cat", **extra):
    body = {
        "user_id": user,
        "tweet": tweet,
        "image_url": url,
        "image_description": "a cat",
        "tid": rnd,
    }
    body.update(extra)
    return body


def test_image_post_reuses_the_url_and_the_topic_falls_back_to_the_community(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine)
    svc = services.image_service
    services.news_repo.create_image_post(
        dict(url="https://img/cat.jpg", subreddit="cats", description="", used=False)
    )
    first = svc.create_image_post(image_body(users[0], rnd))
    second = svc.create_image_post(image_body(users[1], rnd, tweet="the same cat again"))
    assert first["image_post_id"] == second["image_post_id"]
    assert count(sqlite_engine, "select count(*) from image_posts") == 1
    assert (
        count(sqlite_engine, "select description from image_posts where description = 'a cat'")
        == "a cat"
    )
    assert (
        count(
            sqlite_engine,
            "select count(*) from post_topics t join interests i on i.iid = t.topic_id where i.interest = 'cats'",
        )
        == 2
    )
    assert svc.get_image_post({"post_id": first["post_id"]}) == {
        "status": 200,
        "image_url": "https://img/cat.jpg",
        "description": "a cat",
    }


def test_image_post_refusals_are_bodies_with_status_200(sqlite_engine):
    forum, users, rnd, services = make(sqlite_engine)
    svc = services.image_service
    assert svc.create_image_post(image_body(users[0], rnd, tweet="ab")) == {
        "status": 400,
        "error": "empty_post",
    }
    assert svc.create_image_post(image_body("nope", rnd))["status"] == 404
    assert svc.get_image_post({"post_id": forum.post(users[0], rnd)})["status"] == 404


def test_comment_image_without_a_known_article_keeps_no_article(sqlite_engine):
    _, users, rnd, services = make(sqlite_engine)
    body = {
        "user_id": users[0],
        "text": "lovely",
        "emotions": [],
        "hashtags": ["#view"],
        "tid": rnd,
        "image_url": "https://img/v.jpg",
        "image_description": "view",
        "article_id": "999",
    }
    assert services.image_service.comment_image(body) == {"status": 200}
    assert count(sqlite_engine, "select count(*) from images where article_id is null") == 1
    with pytest.raises(InvalidRequest) as err:
        services.image_service.comment_image({**body, "text": "I am the handler"})
    assert err.value.status == 422
