"""Product photos: uploaded once, then referenced by URL in Product.images (one PATCH, If-Match)."""

from __future__ import annotations

from dataclasses import dataclass, field

from gnango_kernel.clock import Clock, SystemClock
from gnango_kernel.errors import DomainError
from gnango_kernel.ids import new_id
from gnango_kernel.permissions import Actor, Permission

from catalog.application.limits import ensure_storage_room
from catalog.application.ports import MediaStore, PhotoNormalizer, UowFactory

MAX_UPLOAD_BYTES = 10 * 1024 * 1024


class ImageTooLarge(DomainError):
    code = "IMAGE_TOO_LARGE"


@dataclass(frozen=True)
class UploadProductPhoto:
    store: MediaStore
    normalize: PhotoNormalizer
    uow: UowFactory | None = None  # None: no plan limit (tests of the photo itself)
    clock: Clock = field(default_factory=SystemClock)

    def __call__(self, actor: Actor, data: bytes) -> str:
        actor.require(Permission.CATALOG_WRITE)
        if len(data) > MAX_UPLOAD_BYTES:
            raise ImageTooLarge(f"photo larger than {MAX_UPLOAD_BYTES // (1024 * 1024)} MB")
        jpeg = self.normalize(data)
        if self.uow is not None:
            ensure_storage_room(self.uow, self.store, actor.shop_id, len(jpeg), self.clock.now())
        return self.store.put(f"products/{actor.shop_id}/{new_id()}.jpg", jpeg, "image/jpeg")
