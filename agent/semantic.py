"""Load the semantic layer and render it as text for the model."""
from functools import lru_cache
from pathlib import Path

import yaml

PATH = Path(__file__).with_name("semantic_layer.yaml")


@lru_cache
def load() -> dict:
    return yaml.safe_load(PATH.read_text())


def as_prompt_text() -> str:
    return PATH.read_text()


def allowed_tables() -> set[str]:
    return set(load()["tables"])
