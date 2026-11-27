"""The forum platform on the Ray runtime ("HPC", this repository): what YSocial needs to run, show and manage an HPC
forum experiment.

The provider is declared in ``meta/registry.json`` (``platform`` section) and loaded by YSocial at startup. It talks to
the core through ``y_web.sdk`` only; the forum-specific modules (``forum/``, ``routes/``) are part of this repository and
work without any other forum repository installed.
"""

from __future__ import annotations

import importlib
from pathlib import Path
import json
import os
from typing import Any, Mapping, Optional, Tuple

from flask import flash, request
from y_web.sdk import (
    COMMON_FRONTEND_CAPABILITIES,
    HPC,
    N_,
    CreationRules,
    FederationTraits,
    FrontendSetting,
    PlatformConfigError,
    PlatformProvider,
    ServerConfigRequest,
)
from y_web.sdk import gettext as _
from y_web.sdk import services, web


class Forum(PlatformProvider):
    key = "forum"
    #: texts of the plugin catalogue / repository metadata that the core translation catalogue carries
    catalog_texts = (
        N_("Ray runtime for Reddit-style forum experiments: threads, comments, votes, follows and interchangeable content recommenders on HPC clusters."),
    )
    label = N_("Forum")
    icon = "message-square"
    order = 20
    frontend_annotations_hint = N_(
        "Choose which metadata chips are displayed below each post and comment."
    )
    frontend_labels = {
        "interaction_like": (N_("Upvote"), N_("Up-arrow vote on posts and comments")),
        "interaction_dislike": (
            N_("Downvote"),
            N_("Down-arrow vote on posts and comments"),
        ),
        "interaction_comment": (
            N_("Comment / reply"),
            N_("Reply to threads and to other comments"),
        ),
    }
    menu_label = N_("Forum (i.e., Reddit)")
    client_form_fields = frozenset({"share_link"})

    default_persona_vibe = (
        "casual fun subreddit; stay on-topic; short replies; "
        "avoid unrelated politics/history unless the thread explicitly calls for it"
    )

    def prompt_pack_roots(self) -> tuple:
        """Folders with the platform's own prompts (``PLATFORM_API`` 1.6)."""
        folder = getattr(self, "package_dir", None)
        return (Path(folder) / "prompts",) if folder else ()

    def tutorial_scripts(self) -> tuple:
        """Guided-tour steps of the admin pages of this platform (``PLATFORM_API`` 1.6)."""
        return ("js/tutorials.js",)

    def profile_picture_in(self, user, exp_id):
        return self.library("avatars").resolve_forum_profile_pic(user, exp_id)

    # the pages the participants share: what the forum shows differently (``profile.py``)
    reads_server_config = True
    accepts_account_id_login = True

    def _profile(self):
        return importlib.import_module(f"{__package__}.profile")

    def profile_picture(self, user):
        return self.library("avatars").profile_pic_of(user)

    def discussion_community(self, article, topics):
        return self.library("service.queries")._primary_community_payload(
            article, topics
        )

    def render_profile(self, exp, context):
        return self._profile().render_profile(self, exp, context)

    def render_edit_profile(self, exp, context):
        return self._profile().render_edit_profile(self, exp, context)

    def page_context(self, exp, ui):
        return self._profile().page_context(ui)

    @property
    def recsys_catalog(self):
        """The recommenders this platform adds to the catalogue (``catalog.py``)."""
        return importlib.import_module(f"{__package__}.catalog").RECSYS_CATALOG

    # what the admin "frontend settings" page offers for this platform (the box is in templates/slots/)
    frontend_settings = (
        FrontendSetting(
            "default_forum_feed_type",
            "new",
            choices=(
                {"name": "new", "label": N_("New")},
                {"name": "hot", "label": N_("Hot")},
                {"name": "top", "label": N_("Top")},
                {"name": "most_commented", "label": N_("Most commented")},
            ),
        ),
    )

    @property
    def human_recsys(self):
        """The recommender systems of the people who use the frontend (``recsys/``)."""
        return importlib.import_module(f"{__package__}.recsys").RECSYS

    server_label = "YForum"
    hpc_launch = {
        "runtime_repo": "YForum",
        "supports_gunicorn": False,
        "frozen_server_runs_script": True,
        "client_config_only": True,
        "normalizes_client_config": True,
        # the experiment folder is --config and the per-client JSON is --client-config (as YDating)
        "client_config_file_arg": True,
        "prompts_filename": "prompts.json",
        "orchestrator_actor": "Orchestrator",
        # YForum clients are plain processes registered through the orchestrator, not named Ray actors,
        # so the client lookup on stop finds nothing and falls back to the process kill
        "client_actor_prefix": "",
        # the offline validator is python -m YForum.cli.validate (y_web/src/forum/validation.py)
        "validates_config": True,
        # YForum has its own client schema (stress/reward, network, duration come from the translation of the
        # client form) and ships its prompt packs: no YSimulator-style sync and no prompts file in the folder
        "syncs_client_config": False,
        "requires_prompts_file": False,
        "supports_federation": True,
    }
    feeds_read_at_client_start = True
    embedding_in_details = True
    avatar_settings_page = True
    plugin_agents = True
    stress_reward_page = True
    stress_reward_in_form = True
    legacy_shared_client_log = True
    recsys_includes_standard = True

    def agent_resource_cards(self) -> list:
        from sqlalchemy import func, select
        from y_web.sdk.models import ImageFeedResource, db

        count = db.session.scalar(
            select(func.count()).select_from(ImageFeedResource)
        )
        return [
            {
                "title": _("Forum Image Feeds"),
                "subtitle": _("Built-in resource"),
                "icon": "mdi-image-multiple-outline",
                "tone": "is-info",
                "description": _(
                    "Register reusable subreddit-based image feeds for forum experiments, including interest tags used during image ingestion."
                ),
                "highlights": [
                    _("%(count)s reusable image feeds available", count=count),
                    _("Subreddit validation is done before assignment"),
                    _("The same subreddit definition can be reused safely"),
                ],
                "cta_label": _("Manage Image Resources"),
                "cta_href": "/admin/forum_image_resources",
                "secondary_label": _(
                    "Maintain the canonical image-feed catalog here and assign only the feeds needed by each forum simulation."
                ),
                "meta": {},
                "deployment_tags": [self.key],
                "is_plugin": False,
                "image_feed_count": count,
            }
        ]

    federation_traits = FederationTraits(
        mdi_icon="mdi-forum-outline",
        local_kind="post",
        author_sql="SELECT p.id, u.username, p.user_id FROM post p LEFT JOIN user_mgmt u ON u.id = p.user_id WHERE p.id IN ({q})",
        content_path="/{exp}/rthread/{id}",
        profile_path="/{exp}/profile/{account}/recent/1",
        account_sql="SELECT id, username FROM user_mgmt WHERE id = ?",
        text_limit=2000,
        title_line=True,
        decision_triggers=("publish", "interaction"),
        simulators=(),
    )
    simulator_types = (HPC,)
    library_package = f"{__package__}.forum"
    # the hooks below are the HPC runtime's
    hpc_only_hooks = True
    configures_memory = True

    def entry_url(self, exp_id: int, user_id: int) -> Optional[str]:
        return f"/{exp_id}/rfeed/{user_id}/feed/rf/1"

    has_interview = True

    def interview_redirect(self, exp_id: int) -> str:
        pages = importlib.import_module(f"{__package__}.routes.social_forum")
        return f"/{exp_id}/rfeed/all/feed/rf/1?feed_type={pages._forum_default_feed_type(exp_id)}"

    def render_interview(self, exp_id: int, context: dict) -> Any:
        from flask import render_template

        pages = importlib.import_module(f"{__package__}.routes.social_forum")
        return render_template(
            "@forum/forum/interview.html",
            profile_pic=pages._forum_current_profile_pic(
                exp_id, pages._forum_logged_user()
            ),
            forum_memory_enabled=True,
            **context,
        )

    def client_mode(self, simulator_type: str) -> str:
        return "hpc"

    def clients_page(self, simulator_type: str) -> str:
        return "clientsr.clients_forum_hpc"

    def client_details_page(self, simulator_type: str) -> str:
        return "clientsr.client_details_hpc"

    generic_hpc_client_creation = False
    client_file_has_simulation_days = False
    prompt_pack = ("prompts_forum.json", "prompts.json")
    details_template = "@forum/admin/experiment_details_forum.html"
    inherits_client_llm_defaults = True
    frontend_capabilities = COMMON_FRONTEND_CAPABILITIES | {
        "interaction_dislike",  # downvote
        "notifications_menu",
        "annotations_enabled",
        "annotation_emotions",
        "annotation_topics",
        "default_forum_feed_type",
    }
    frontend_exclusive_settings = frozenset(
        {"default_forum_feed_type"}
    )  # feed ordering
    details_context_keys = ("forum_feed_health", "forum_avatar_settings")

    def details_context(self, experiment: Any) -> dict:
        context = {"forum_feed_health": None, "forum_avatar_settings": None}
        try:
            exp_folder = services.experiment_folder(experiment)
            context["forum_feed_health"] = web.read_feed_health(experiment, exp_folder)
            context["forum_avatar_settings"] = self.library(
                "avatars"
            ).read_avatar_settings(exp_folder)
        except Exception:
            context["forum_avatar_settings"] = self.library(
                "avatars"
            ).read_avatar_settings(None)
        return context

    def experiment_prompt_pack(self, simulator_type: str) -> Tuple[str, str]:
        return self.prompt_pack

    def prompts_page(self, simulator_type: str) -> str:
        return "experiments.prompts_hpc"

    def creation_rules(self, simulator_type: str) -> CreationRules:
        return CreationRules(
            # the forum runtime has no use for the YSimulator cache in this version
            forced={"redis_enabled": False},
            remote_error=_("Remote forum HPC experiments are not supported."),
            database="own",
            sqlite_only_note="Forum HPC experiments use SQLite even if the platform uses PostgreSQL",
        )

    def resolve_simulator(self, simulator_type: str, available: Mapping[str, bool]):
        if not available.get("forum_hpc"):
            return HPC, _(
                "Forum HPC experiments are unavailable because YForum is not present."
            )
        return HPC, None

    def hpc_server_config(self, request: ServerConfigRequest) -> dict:
        config = self.library("experiment_config")
        try:
            return config.generate_forum_server_config(
                exp_name=request.exp_name,
                db_uri=request.db_uri,
                data_path=request.data_path,
                is_remote=request.is_remote,
                seed=request.seed,
                topics=request.topics,
                toxicity_annotation=request.toxicity_annotation,
                sentiment_annotation=request.sentiment_annotation,
                emotion_annotation=request.emotion_annotation,
                opinion_dynamics_enabled=request.opinion_dynamics_enabled,
                perspective_api=request.perspective_api,
            )
        except config.ForumConfigError as exc:
            raise PlatformConfigError(
                _("Invalid forum settings: %(why)s", why=str(exc))
            ) from exc

    def attach_routes(self):
        importlib.import_module(f"{__package__}.routes")

    def apply_experiment_switches(self, config, original, **switches) -> bool:
        # YForum's schemas are strict: write the keys it reads next to the mirrors the experiment page reads
        self.library("experiment_config").apply_experiment_switches(
            config,
            **{k: v for k, v in switches.items() if k != "stress_reward_config"},
        )
        return False

    def apply_client_switches(self, client_config, **switches) -> bool:
        self.library("experiment_config").apply_switches_to_client(
            client_config, **switches
        )
        return True

    def persist_hpc_opinion_dynamics(self, context: dict) -> bool:
        """Persist the opinion dynamics in YForum's own shape (``simulation.opinion_dynamics``).

        YForum's strict client schema has no top-level ``opinion_dynamics`` and no opinion groups: the initial
        opinions travel in the population file, the model and its parameters here.
        """
        update_rule = request.form.get("update_rule", "bounded_confidence")
        if update_rule not in ("bounded_confidence", "llm_evaluation"):
            update_rule = "bounded_confidence"
        if update_rule == "bounded_confidence":
            parameters = {
                "epsilon": float(request.form.get("bc_epsilon", "0.25")),
                "mu": float(request.form.get("bc_mu", "0.5")),
                "theta": float(request.form.get("bc_theta", "0.0")),
                "cold_start": request.form.get("bc_cold_start", "neutral"),
            }
        else:
            parameters = {"cold_start": request.form.get("llm_cold_start", "neutral")}
        path = context["client_config_file"]
        if not os.path.exists(path):
            flash(
                _(
                    "Client configuration file not found: %(client_config_file)s",
                    client_config_file=path,
                ),
                "warning",
            )
            return True
        try:
            with open(path, "r", encoding="utf-8") as handle:
                client_config = json.load(handle)
            simulation = client_config.setdefault("simulation", {})
            simulation["opinion_dynamics"] = {
                "enabled": True,
                "model_name": update_rule,
                "parameters": parameters,
            }
            client_config.pop("opinion_dynamics", None)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(client_config, handle, indent=4)
            flash(_("Opinion dynamics configuration saved successfully."), "success")
        except (OSError, ValueError) as e:
            flash(
                _("Error updating client configuration: %(error)s", error=str(e)),
                "warning",
            )
        return True

    def after_opinion_distribution_saved(self, context: dict) -> None:
        """A client on YForum resumes from its roster file: drop it when the client never ran.

        The initial opinions are read from the population file only when the client registers its agents; once it
        has progress the roster stays (a resume keeps its agents) and the user is told the new values need a fresh
        start.
        """
        roster = self.library("roster")

        client = context["client"]
        outcome = roster.reset_unstarted_roster(
            context["client_config_file"],
            client.name,
            services.client_execution(client),
        )
        if outcome == roster.REMOVED:
            flash(
                _(
                    "The saved agents of this client were discarded: the new opinions apply at its first start."
                ),
                "info",
            )
        elif outcome == roster.KEPT_STARTED:
            flash(
                _(
                    "This client has already run: the new initial opinions apply only to a fresh start (new client or reset of the experiment)."
                ),
                "warning",
            )

    def normalize_hpc_client_config(
        self, exp_folder, client_name, population_name, client_path
    ) -> bool:
        # the file is the one the form wrote: it is only checked, and a mismatch stops the start
        from .forum.client_config import _normalize_forum_client_config

        _normalize_forum_client_config(
            exp_folder, client_name, population_name, client_path
        )
        return True

    slug_username_fallback = "forum_user"
    experiment_free_paths = ("/rfeed", "/rnotifications")
    @property
    def threads(self):
        return self.library("threads")

    def feed_home_url(self, exp_id: int) -> Optional[str]:
        return f"/{exp_id}/rfeed/all/feed/rf/1?feed_type=new"

    def validate_hpc_folder(self, exp_folder: str, runtime_dir: str) -> None:
        self.library("validation").validate_forum_folder(exp_folder, runtime_dir)

    def validate_hpc_client(
        self, exp_folder: str, runtime_dir: str, client_config: str
    ) -> bool:
        self.library("validation").validate_forum_folder(
            exp_folder, runtime_dir, client_config=client_config
        )
        return True

    def extra_runtime_availability(self):
        return {"forum_hpc": self.library("validation").forum_hpc_installed()}

    def prepare_hpc_client_start(self, client_config: str, client: Any) -> None:
        # YForum resumes from the roster it saved: a client that never ran must read its population (and the
        # initial opinions in it) again, not an old roster left by an aborted start
        roster = self.library("roster")
        try:
            execution = services.client_execution(client)
            if (
                roster.reset_unstarted_roster(client_config, client.name, execution)
                == roster.REMOVED
            ):
                print(f"Removed the stale roster of forum client {client.name}")
        except Exception as exc:
            print(
                f"Warning: could not check the roster of forum client {client.name}: {exc}"
            )

    def sync_hpc_run_length(self, client_config: str, client: Any) -> None:
        # the YForum client counts num_days from the day it registers, like the dating one: a restarted or
        # extended client gets what is left of Client.days, not the whole total again
        services.set_client_run_length(client_config, client, unlimited_value=0)
