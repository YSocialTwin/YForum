"""The news page of the forum (F10): an account that only posts the articles of its feed.

``PageClientAgent`` is the language-model agent with the methods of the reference ``PageAgent`` (``page_methods.py``,
copied verbatim): ``select_action`` posts one article of the feed of the page (never twice the same link), ``news``
writes the post with the ``page_roleplay`` prompt and extracts the topics, and a page neither comments nor replies. The
forum client of the reference does not run pages (all its accounts are regular users); a page runs here when the
experiment asks for it (``news.pages``) and the population file has an agent with ``is_page`` 1 named as its website.
"""

from YForum.YClient.llm_agent.agent import LLMClientAgent
from YForum.YClient.llm_agent.page_methods import PageAgent as PageMethods


class PageClientAgent(PageMethods, LLMClientAgent):
    """A news page: the page methods first, then the model agent (its prompts, link and configuration)."""

    def __init__(self, *args, **kwargs):
        feed_url = kwargs.pop("feed_url", None)
        LLMClientAgent.__init__(self, *args, **kwargs)
        self.feed_url = feed_url
        # links already posted by this page (the reference keeps them to avoid posting an article twice)
        self._posted_links = set()
