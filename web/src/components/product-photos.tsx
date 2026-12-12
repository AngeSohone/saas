import type { Product } from "@gnango/api-client";
import { GripVertical, ImageOff, ImagePlus, Star, Trash2 } from "lucide-react";
import { type DragEvent, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Badge, Button, Card, CardTitle, ErrorBanner } from "@/components/ui";
import { useAddProductPhotos, useUpdateProduct } from "@/lib/queries";
import { cn } from "@/lib/utils";
import { useShop } from "@/shop";

export const MAX_PHOTOS = 4; // same limit as catalog-service (MAX_IMAGES)
const MAX_BYTES = 10 * 1024 * 1024;
const ACCEPT = ["image/jpeg", "image/png", "image/webp"];

/** `list` with the item at `from` moved to `to` (the others keep their order). */
export function moveTo<T>(list: readonly T[], from: number, to: number): T[] {
  const out = [...list];
  const [item] = out.splice(from, 1);
  if (item === undefined) return [...list];
  out.splice(Math.max(0, Math.min(to, out.length)), 0, item);
  return out;
}

/** Product photos: the first one is the main photo (catalogue, social posts, payment page). Drag a photo to
 * reorder (first place = main photo); the star does the same from the keyboard or a touch screen. */
export function ProductPhotos({ product }: { product: Product }) {
  const { t } = useTranslation();
  const toast = useToast();
  const shop = useShop();
  const input = useRef<HTMLInputElement>(null);
  const add = useAddProductPhotos(product);
  const update = useUpdateProduct(product);
  const [refused, setRefused] = useState<string | null>(null);
  const canEdit = shop.can("catalog.write");
  const room = MAX_PHOTOS - product.images.length;
  const busy = add.isPending || update.isPending;
  // drag and drop: the grid shows the order being built; it is saved on drop
  const [drag, setDrag] = useState<{ from: number; to: number } | null>(null);
  const [saving, setSaving] = useState<string[] | null>(null); // shown until the server answers
  const base = saving ?? product.images;
  const images = drag ? moveTo(base, drag.from, drag.to) : base;
  const draggable = canEdit && !busy && base.length > 1;

  const pick = (list: FileList | null) => {
    const files = Array.from(list ?? []);
    if (input.current) input.current.value = "";
    if (!files.length) return;
    const bad = files.find(
      (f) => !ACCEPT.includes(f.type) || f.size > MAX_BYTES,
    );
    if (bad) return setRefused(t("photos.refused", { name: bad.name }));
    if (files.length > room)
      return setRefused(t("photos.tooMany", { count: MAX_PHOTOS }));
    setRefused(null);
    add.mutate(files, {
      onSuccess: () => toast(t("photos.added", { count: files.length })),
    });
  };
  const setImages = (next: string[], message: string) => {
    setSaving(next);
    update.mutate(
      { images: next },
      {
        onSuccess: () => toast(message),
        onSettled: () => setSaving(null),
      },
    );
  };
  const onDragStart = (e: DragEvent, i: number) => {
    e.dataTransfer.effectAllowed = "move";
    e.dataTransfer.setData("text/plain", base[i]!);
    setDrag({ from: i, to: i });
  };
  const onDragOver = (e: DragEvent, i: number) => {
    if (!drag) return; // a file or text from elsewhere
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    if (drag.to !== i) setDrag({ ...drag, to: i });
  };
  const onDrop = (e: DragEvent) => {
    if (!drag) return;
    e.preventDefault();
    const { from, to } = drag;
    setDrag(null);
    if (from === to) return;
    setImages(
      moveTo(base, from, to),
      t(to === 0 || from === 0 ? "photos.mainSet" : "photos.reordered"),
    );
  };

  return (
    <Card>
      <CardTitle
        action={
          canEdit &&
          room > 0 && (
            <>
              <input
                ref={input}
                type="file"
                accept={ACCEPT.join(",")}
                multiple
                className="sr-only"
                aria-label={t("photos.add")}
                onChange={(e) => pick(e.target.files)}
              />
              <Button
                variant="secondary"
                loading={add.isPending}
                disabled={busy}
                onClick={() => input.current?.click()}
              >
                <ImagePlus className="size-4" aria-hidden />
                {t("photos.add")}
              </Button>
            </>
          )
        }
      >
        {t("photos.title")}{" "}
        <span className="text-sm font-normal text-muted tabular-nums">
          {base.length}/{MAX_PHOTOS}
        </span>
      </CardTitle>
      {refused && (
        <p role="alert" className="mb-3 text-sm text-danger">
          {refused}
        </p>
      )}
      <ErrorBanner error={add.error ?? update.error} />
      {product.images.length === 0 && (
        <div className="mb-3 flex items-center gap-3 text-sm text-muted">
          <ImageOff className="size-5 shrink-0" aria-hidden />
          {t("photos.empty")}
        </div>
      )}
      <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {images.map((url, i) => (
          <li
            key={url}
            draggable={draggable}
            onDragStart={(e) => onDragStart(e, i)}
            onDragOver={(e) => onDragOver(e, i)}
            onDrop={onDrop}
            onDragEnd={() => setDrag(null)}
            className={cn(
              "overflow-hidden rounded-md border border-line bg-canvas transition-shadow",
              draggable && "cursor-grab active:cursor-grabbing",
              drag && drag.to === i && "opacity-60 ring-2 ring-brand",
              saving && "opacity-80",
            )}
          >
            <div className="relative aspect-square">
              <img
                src={url}
                alt={t("photos.alt", { name: product.name, n: i + 1 })}
                className="size-full object-cover"
                loading="lazy"
              />
              {i === 0 && (
                <span className="absolute left-2 top-2">
                  <Badge tone="brand">{t("photos.main")}</Badge>
                </span>
              )}
              {draggable && (
                <span
                  className="absolute right-2 top-2 rounded bg-black/40 p-0.5 text-white"
                  title={t("photos.dragHint")}
                  aria-hidden
                >
                  <GripVertical className="size-4" />
                </span>
              )}
            </div>
            {canEdit && (
              <div className="flex justify-end gap-1 p-1">
                {i > 0 && (
                  <Button
                    variant="ghost"
                    size="sm"
                    disabled={busy}
                    aria-label={t("photos.makeMain")}
                    title={t("photos.makeMain")}
                    onClick={() =>
                      setImages(moveTo(base, i, 0), t("photos.mainSet"))
                    }
                  >
                    <Star className="size-4" aria-hidden />
                  </Button>
                )}
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={busy}
                  aria-label={t("photos.remove")}
                  title={t("photos.remove")}
                  onClick={() =>
                    setImages(
                      base.filter((u) => u !== url),
                      t("photos.removed"),
                    )
                  }
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              </div>
            )}
          </li>
        ))}
        {Array.from({ length: room }, (_, i) => (
          <li key={`slot-${i}`} className="aspect-square">
            {canEdit ? (
              <button
                type="button"
                disabled={busy}
                onClick={() => input.current?.click()}
                className="flex size-full flex-col items-center justify-center gap-1 rounded-md border border-dashed border-line text-sm text-muted transition-colors hover:border-brand hover:text-brand-dark disabled:opacity-50"
              >
                <ImagePlus className="size-6" aria-hidden />
                {i === 0 && product.images.length === 0
                  ? t("photos.main")
                  : t("photos.addOne")}
              </button>
            ) : (
              <div
                className="size-full rounded-md border border-dashed border-line"
                aria-hidden
              />
            )}
          </li>
        ))}
      </ul>
      <p className="mt-3 text-xs text-muted">
        {base.length > 1 && canEdit && <>{t("photos.dragHint")} </>}
        {t("photos.hint", { count: MAX_PHOTOS })}
      </p>
    </Card>
  );
}
