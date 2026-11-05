# Provenance: copied from YClientReddit y_client/classes/page_agent.py (commit 7339e56).
# Changes: only the methods listed in tools/extract_llm_agent.py (PAGE_METHODS), verbatim, inside a mixin named PageAgent so that private names mangle as in the reference; the imports are YForum's (the model classes are the direct ones, F6; the server calls go through the shim); formatted with isort and black;
# written by tools/extract_llm_agent.py, do not edit by hand.
"""News page methods of the reference (source sha256 cde777f7183530e5446c347f9db5c59cde7b79545e283e4db3f1283ebd8f32fd). See tools/extract_llm_agent.py."""

import copy
import json
import re

import numpy as np

from YForum import prompt_store
from YForum.hashtag_text import HASHTAG_PATTERN
from YForum.YClient import content_store
from YForum.YClient.llm.direct import AssistantAgent
from YForum.YClient.llm_agent.http_shim import post
from YForum.YClient.news_feeds.feed_reader import NewsFeed


def log_execution_time(func):
    return func


class PageAgent:
    """Name kept so that private names (``__effify``) mangle as in the reference (``_PageAgent__effify``)."""

    def __get_fresh_llm_config(self):
        """
        Get a fresh LLM config with a new random seed.

        AutoGen caches LLM responses based on the seed value. Using the same
        seed with identical prompts returns cached responses, causing duplicate
        content. This method creates a new config with a unique seed for each call.

        Returns:
            dict: A copy of llm_config with a new random seed
        """
        fresh_config = copy.deepcopy(self.llm_config)
        fresh_config["seed"] = np.random.randint(0, 100000)
        return fresh_config

    @log_execution_time
    def select_action(self, tid, actions, max_length_thread_reading=10):
        """
        Select and perform the page's action for the current time slot.

        For PageAgent, the only action is posting news. This method retrieves
        a news article from the page's RSS feed and posts it to the network.

        Args:
            tid (int): Time slot identifier for the current simulation time
            actions (list): List of possible actions (unused for pages, always posts news)
            max_length_thread_reading (int, optional): Maximum thread length (unused for pages).
                                                       Defaults to 5.

        Returns:
            None
        """

        # a page can only post news
        news, website = self.select_news()
        if not isinstance(news, str):
            # Check for duplicate - skip if already posted this article
            article_link = getattr(news, "link", None)
            if article_link and article_link in self._posted_links:
                return  # Skip duplicate

            self.news(tid=tid, article=news, website=website)

            # Record the posted article link
            if article_link:
                self._posted_links.add(article_link)
        return

    def select_news(self):
        """
        Select a random news article from the page's RSS feed.

        This method queries the database for the website associated with this page,
        fetches its RSS feed, and selects a random article to post.

        Returns:
            tuple: A tuple containing:
                - article (Article or str): The selected article object, or empty string if none found
                - website (Website or str): The website object, or empty string if none found
        """

        # Select websites with the same name of the page
        website = content_store.get_website(name=self.name)

        if website is None:
            return "", ""

        # Select a random article
        # Pass image extraction settings from website configuration
        fetch_images_from_url = getattr(website, "fetch_images_from_url", False) or False
        fetch_images_timeout = getattr(website, "fetch_images_timeout", 10) or 10
        website_feed = NewsFeed(
            website.name,
            website.rss,
            fetch_images_from_url=fetch_images_from_url,
            fetch_images_timeout=fetch_images_timeout,
        )
        website_feed.read_feed()
        article = website_feed.get_random_news()
        return article, website

    def comment(self, post_id: int, tid, max_length_threads=None):
        """
        Comment on a post (disabled for page agents).

        PageAgents cannot comment on posts. This method is a no-op override
        of the parent Agent's comment method.

        Args:
            post_id (int): ID of the post to comment on (unused)
            tid (int): Time slot identifier (unused)
            max_length_threads (int, optional): Maximum thread length (unused)

        Returns:
            None
        """
        return

    def reply(self, tid: int, max_length_thread_reading: int = 10):
        """
        Reply to a comment (disabled for page agents).

        PageAgents cannot reply to comments. This method is a no-op override
        of the parent Agent's reply method.

        Args:
            tid (int): Time slot identifier (unused)
            max_length_thread_reading (int, optional): Maximum thread length (unused).
                                                       Defaults to 5.

        Returns:
            None
        """
        return

    @log_execution_time
    def news(self, tid, article, website):
        """
        Post a news article to the social network.

        This method uses LLM agents to generate a post based on a news article,
        extract topics and hashtags, and publish it to the network with full
        metadata including source information and categorization.

        The process involves:
        1. Creating a roleplay agent to generate post text from the article
        2. Using a handler agent to extract topics from the content
        3. Parsing hashtags and mentions from the generated text
        4. Posting the news with complete metadata to the server

        Args:
            tid (int): Time slot identifier for when the post is created
            article (Article): Article object containing title, summary, link, etc.
            website (Website): Website object with metadata (name, rss, leaning, country, etc.)

        Returns:
            Response: HTTP response object from the POST request to the news endpoint
        """
        # Use fresh config with new seed to avoid AutoGen caching identical responses
        fresh_config = self.__get_fresh_llm_config()

        u1 = AssistantAgent(
            name=f"{self.name}",
            llm_config=fresh_config,
            system_message=self.__effify(
                self.prompts["page_roleplay"], website=website, article=article
            ),
            max_consecutive_auto_reply=1,
        )

        u2 = AssistantAgent(
            name=f"Handler",
            llm_config=fresh_config,
            system_message=self.__effify(self.prompts["handler_instructions_topics"]),
            max_consecutive_auto_reply=1,
        )

        handler_prompt = self.__effify(
            self.prompts["handler_news"], website=website, article=article
        )
        u2.initiate_chat(
            u1,
            message=handler_prompt,
            silent=True,
            max_round=1,
        )

        topic_eval = ""
        for msg in reversed(self._extract_chat_messages(u2, u1)):
            if not isinstance(msg, dict):
                continue
            content = msg.get("content")
            if not isinstance(content, str) or not content.strip():
                continue
            if "#T:" in content or "#t:" in content:
                topic_eval = content
                break

        topics = re.findall(r"[#Tt]: \w+ \w+", topic_eval)
        topics = [x.split(": ")[1] for x in topics if "Topic" not in x]

        post_text = self._extract_generated_chat_content(
            u2, u1, prompt_hint=handler_prompt, skip_emotion_like=True
        )
        post_text = self._Agent__clean_text(post_text)
        post_text = post_text.replace(f"@{self.name}", "")

        # Strip reproduced article content from LLM output
        post_text = self.__strip_reproduced_content(post_text, article.summary)

        hashtags = self.__extract_components(post_text, c_type="hashtags")
        mentions = self.__extract_components(post_text, c_type="mentions")

        st = json.dumps(
            {
                "user_id": self.user_id,
                "tweet": post_text.replace('"', ""),
                "emotions": [],
                "hashtags": hashtags,
                "mentions": mentions,
                "tid": tid,
                "title": article.title,
                "summary": article.summary,
                "link": article.link,
                "publisher": website.name,
                "rss": website.rss,
                "leaning": website.leaning,
                "country": website.country,
                "language": website.language,
                "category": website.category,
                "fetched_on": website.last_fetched,
                "topics": topics,
            }
        )

        u1.reset()
        u2.reset()

        headers = {"Content-Type": "application/x-www-form-urlencoded"}

        api_url = f"{self.base_url}/news"
        res = post(f"{api_url}", headers=headers, data=st)
        return res

    def __effify(self, non_f_str: str, **kwargs):
        """
        Convert a non-f-string to an f-string and evaluate it.

        This utility method allows dynamic string formatting by converting
        a regular string into an f-string and evaluating it with provided kwargs.
        It automatically adds 'self' to the kwargs for convenience.

        Args:
            non_f_str (str): String to convert and evaluate (should contain {var} placeholders)
            **kwargs: Variables to make available during f-string evaluation

        Returns:
            str: The evaluated f-string with placeholders replaced by values
        """
        kwargs["self"] = self
        rendered = prompt_store.render(non_f_str, **kwargs)
        if isinstance(rendered, str):
            rendered = prompt_store.prompt(
                "fake_page_agent__effify__1",
                v1=rendered.rstrip(),
            )
        return rendered

    def __extract_components(self, text, c_type="hashtags"):
        """
        Extract hashtags or mentions from text using regex patterns.

        Args:
            text (str): Text to extract components from
            c_type (str, optional): Type of component to extract.
                                   Options: "hashtags" (extracts #word) or "mentions" (extracts @word).
                                   Defaults to "hashtags".

        Returns:
            list: List of extracted components (e.g., ['#python', '#ai'] or ['@user1', '@user2']).
                 Returns empty list if c_type is not recognized.
        """
        # Define the regex pattern
        if c_type == "hashtags":
            pattern = re.compile(HASHTAG_PATTERN)
        elif c_type == "mentions":
            pattern = re.compile(r"@\w+")
        else:
            return []
        # Find all matches in the input text
        hashtags = pattern.findall(text)
        return hashtags

    def __strip_reproduced_content(self, post_text: str, article_summary: str) -> str:
        """
        Strip reproduced article content from LLM-generated post text.

        Uses Jaccard similarity to detect when the LLM has copied the article
        summary into its response, and removes the duplicated content.

        Args:
            post_text: The LLM-generated post text
            article_summary: The original article summary

        Returns:
            str: Post text with reproduced content removed
        """
        if not post_text or not article_summary:
            return post_text

        # Calculate Jaccard similarity
        def get_words(text):
            return set(re.findall(r"\b\w+\b", text.lower()))

        post_words = get_words(post_text)
        summary_words = get_words(article_summary)

        if not post_words or not summary_words:
            return post_text

        intersection = len(post_words & summary_words)
        union = len(post_words | summary_words)
        similarity = intersection / union if union > 0 else 0

        # If similarity is high, strip the reproduced content
        if similarity >= 0.6:
            # Split into sentences and filter out those too similar to article
            sentences = re.split(r"(?<=[.!?])\s+", post_text)
            filtered_sentences = []

            for sentence in sentences:
                sentence_words = get_words(sentence)
                if sentence_words:
                    # Check overlap ratio with article
                    overlap_ratio = len(sentence_words & summary_words) / len(sentence_words)
                    sentence_similarity = (
                        len(sentence_words & summary_words) / len(sentence_words | summary_words)
                        if (sentence_words | summary_words)
                        else 0
                    )

                    # Keep sentences that are sufficiently different
                    if sentence_similarity < 0.36 and overlap_ratio < 0.7:
                        filtered_sentences.append(sentence)

            if filtered_sentences:
                return " ".join(filtered_sentences)
            else:
                return ""

        return post_text
