from pathlib import Path
from typing import Any, Dict, List, Optional, Protocol

from app.config import settings


class ColPaliBackend(Protocol):
    def index_page_images(self, version_id: str, image_paths: List[Path], metadata: Dict[str, Any]) -> int: ...
    def query(self, query: str, departments: Optional[List[str]] = None, top_k: int = 5) -> List[Dict[str, Any]]: ...
    def delete_version(self, version_id: str) -> None: ...


class ColPaliIndex:
    """Optional, pluggable ColPali visual/drawing page retrieval adapter (P2).

    Guarded by `settings.enable_colpali` (default False) so P0 runs with zero
    heavy VLM dependencies.
    """

    def __init__(
        self,
        enabled: Optional[bool] = None,
        backend: Optional[ColPaliBackend] = None,
    ):
        self.enabled = settings.enable_colpali if enabled is None else enabled
        self.backend = backend

    def is_ready(self) -> bool:
        return bool(self.enabled and self.backend is not None)

    def index_page_images(
        self,
        version_id: str,
        image_paths: List[Path],
        metadata: Dict[str, Any],
    ) -> int:
        if not self.is_ready():
            return 0
        return self.backend.index_page_images(version_id, image_paths, metadata)

    def query(
        self,
        query: str,
        departments: Optional[List[str]] = None,
        top_k: int = 5,
    ) -> List[Dict[str, Any]]:
        if not self.is_ready():
            return []
        return self.backend.query(query, departments=departments, top_k=top_k)

    def delete_version(self, version_id: str) -> None:
        if not self.is_ready():
            return
        self.backend.delete_version(version_id)
