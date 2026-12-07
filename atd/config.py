import os
import yaml
from . import CONFIG


def _load(name):
    with open(CONFIG / name, encoding="utf-8") as f:
        return yaml.safe_load(f)


def load_all():
    journals = _load("journals.yaml")
    keywords = _load("keywords.yaml")
    settings = _load("settings.yaml")
    settings["collect"]["mailto"] = os.getenv("OPENALEX_MAILTO") or settings["collect"].get("mailto", "")
    return journals, keywords, settings
