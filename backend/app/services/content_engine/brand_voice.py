import yaml
import os
from functools import lru_cache
from pathlib import Path

from app.config import settings


class BrandVoice:
    def __init__(self, data: dict):
        self.name: str = data["name"]
        self.tone: str = data["tone"]
        self.personality: str = data["personality"]
        self.audience: str = data["audience"]
        self.content_pillars: list[str] = data.get("content_pillars", [])
        self.hashtags: list[str] = data.get("hashtags", [])
        self.avoid: list[str] = data.get("avoid", [])
        self.platform_notes: dict = data.get("platform_notes", {})
        self.facts: list[str] = data.get("facts", [])          # the only claims generated copy may make
        self.communities: list[str] = data.get("communities", [])
        self.system_prompt: str = data.get("system_prompt", "")

    def get_platform_instructions(self, platform: str) -> str:
        return self.platform_notes.get(platform, "")


@lru_cache(maxsize=32)
def load_brand_voice(project_slug: str) -> BrandVoice:
    config_dir = Path(settings.brand_configs_dir)
    if not config_dir.is_dir():      # the Docker default, on a machine without Docker
        config_dir = Path(__file__).resolve().parents[3] / "brand_configs"
    config_file = config_dir / f"{project_slug.replace('-', '_')}.yaml"

    if not config_file.exists():
        config_file = config_dir / "dirco.yaml"

    with open(config_file) as f:
        data = yaml.safe_load(f)

    return BrandVoice(data)
