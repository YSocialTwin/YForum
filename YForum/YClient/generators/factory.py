"""Factory of the action generators: a registry from the action name to its generator class."""

from typing import Dict, List, Type

from YForum.YClient.generators.base import ActionContext, BaseGenerator


class ActionGeneratorFactory:
    """``get_generator("comment")`` returns a generator bound to the context of the slot."""

    def __init__(self, context: ActionContext, llm: bool = False):
        self.context = context
        self._registry: Dict[str, Type[BaseGenerator]] = {}
        from YForum.YClient.generators.rule_based import DEFAULT_GENERATORS

        for name, cls in DEFAULT_GENERATORS.items():
            self.register_generator(name, cls)
        if llm:
            from YForum.YClient.generators.llm import LLM_GENERATORS

            for name, cls in LLM_GENERATORS.items():
                self.register_generator(name, cls)

    def register_generator(self, action: str, generator_class: Type[BaseGenerator]) -> None:
        self._registry[action.lower()] = generator_class

    def get_generator(self, action: str) -> BaseGenerator:
        if action is None:
            raise ValueError("action cannot be None")
        key = action.lower()
        if key not in self._registry:
            raise ValueError(f"unknown action {action!r}; registered: {sorted(self._registry)}")
        return self._registry[key](self.context)

    def has_generator(self, action: str) -> bool:
        return action.lower() in self._registry

    def list_actions(self) -> List[str]:
        return sorted(self._registry)
