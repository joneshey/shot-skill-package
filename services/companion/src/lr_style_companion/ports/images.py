from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PreparedReferenceImage:
    preview_bytes: bytes
    width: int
    height: int
    mime: str


class ReferenceImageProcessor(Protocol):
    def prepare(self, image_bytes: bytes) -> PreparedReferenceImage: ...
