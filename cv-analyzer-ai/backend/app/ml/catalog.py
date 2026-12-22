"""Loads the reference role catalog (`data/role_catalog.json`) used as the ML corpus."""

import hashlib
import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

DEFAULT_CATALOG_PATH = Path(__file__).parent / "data" / "role_catalog.json"


@dataclass(frozen=True)
class RoleProfile:
    id: str
    title: str
    family: str
    description: str
    skills: tuple[str, ...]
    certifications: tuple[str, ...]

    def document(self) -> str:
        """The text the ML models see for this role."""
        return f"{self.title}. {self.description} Skills: {', '.join(self.skills)}."


@dataclass(frozen=True)
class RoleCatalog:
    version: int
    roles: tuple[RoleProfile, ...]
    sha256: str

    @property
    def families(self) -> list[str]:
        return sorted({role.family for role in self.roles})

    def documents(self) -> list[str]:
        return [role.document() for role in self.roles]


def parse_catalog(raw: bytes) -> RoleCatalog:
    data = json.loads(raw)
    roles = tuple(
        RoleProfile(
            id=item["id"],
            title=item["title"],
            family=item["family"],
            description=item["description"],
            skills=tuple(item.get("skills", [])),
            certifications=tuple(item.get("certifications", [])),
        )
        for item in data["roles"]
    )
    ids = [role.id for role in roles]
    if len(ids) != len(set(ids)):
        raise ValueError("Role catalog contains duplicate role ids.")
    return RoleCatalog(version=int(data.get("version", 1)), roles=roles, sha256=hashlib.sha256(raw).hexdigest())


@lru_cache
def load_role_catalog(path: Path = DEFAULT_CATALOG_PATH) -> RoleCatalog:
    return parse_catalog(path.read_bytes())
