import type { Product } from "@gnango/api-client";
import { Film, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Button, Card, CardTitle, ErrorBanner } from "@/components/ui";
import { useSetProductVideo } from "@/lib/queries";
import { useShop } from "@/shop";

// same limits as catalog-service (application/video.py); the server checks again
export const MAX_VIDEO_SECONDS = 15;
export const MAX_VIDEO_MB = 40;
const TOLERANCE = 0.25;
const ACCEPT = ["video/mp4", "video/quicktime"];

/** Why `file` cannot be a product video, from what the browser knows (null: it may be sent). */
export function videoProblem(
  file: { type: string; size: number },
  seconds: number | null,
): "wrongType" | "tooBig" | "unreadable" | "tooLong" | null {
  if (!ACCEPT.includes(file.type)) return "wrongType";
  if (file.size > MAX_VIDEO_MB * 1024 * 1024) return "tooBig";
  if (seconds === null || !Number.isFinite(seconds)) return "unreadable";
  if (seconds > MAX_VIDEO_SECONDS + TOLERANCE) return "tooLong";
  return null;
}

/** Length of a video file in seconds, read from its metadata (null if the browser cannot read it). */
export function duration(file: File): Promise<number | null> {
  return new Promise((resolve) => {
    const url = URL.createObjectURL(file);
    const el = document.createElement("video");
    const done = (n: number | null) => {
      URL.revokeObjectURL(url);
      resolve(n);
    };
    el.preload = "metadata";
    el.onloadedmetadata = () => done(el.duration);
    el.onerror = () => done(null);
    el.src = url;
  });
}

/** The product's clip (one per product, 15 seconds at most): shown on its storefront page. */
export function ProductVideo({ product }: { product: Product }) {
  const { t } = useTranslation();
  const toast = useToast();
  const shop = useShop();
  const input = useRef<HTMLInputElement>(null);
  const set = useSetProductVideo(product);
  const [refused, setRefused] = useState<string | null>(null);
  const canEdit = shop.can("catalog.write");

  const pick = async (list: FileList | null) => {
    const file = list?.[0];
    if (input.current) input.current.value = "";
    if (!file) return;
    const seconds = await duration(file);
    const problem = videoProblem(file, seconds);
    if (problem) {
      return setRefused(
        t(`video.${problem}`, {
          seconds: Math.round(seconds ?? 0),
          max: MAX_VIDEO_SECONDS,
          mb: MAX_VIDEO_MB,
        }),
      );
    }
    setRefused(null);
    set.mutate(file, { onSuccess: () => toast(t("video.added")) });
  };

  return (
    <Card>
      <CardTitle>{t("video.title")}</CardTitle>
      {product.video ? (
        <video
          src={product.video}
          controls
          playsInline
          preload="metadata"
          className="mb-3 aspect-video w-full max-w-md rounded-xl bg-black"
        />
      ) : (
        <p className="mb-3 flex items-center gap-2 text-sm text-muted">
          <Film className="size-4" aria-hidden /> {t("video.empty")}
        </p>
      )}
      {canEdit && (
        <div className="flex flex-wrap gap-2">
          <input
            ref={input}
            type="file"
            accept="video/mp4,video/quicktime"
            className="hidden"
            onChange={(e) => void pick(e.target.files)}
          />
          <Button
            variant="secondary"
            disabled={set.isPending}
            onClick={() => input.current?.click()}
          >
            <Film className="size-4" aria-hidden />
            {product.video ? t("video.replace") : t("video.add")}
          </Button>
          {product.video && (
            <Button
              variant="ghost"
              disabled={set.isPending}
              onClick={() =>
                set.mutate(null, { onSuccess: () => toast(t("video.removed")) })
              }
            >
              <Trash2 className="size-4" aria-hidden /> {t("video.remove")}
            </Button>
          )}
        </div>
      )}
      <p className="mt-3 text-xs text-muted">
        {t("video.hint", { seconds: MAX_VIDEO_SECONDS, mb: MAX_VIDEO_MB })}
      </p>
      {refused && (
        <p role="alert" className="mt-2 text-sm text-danger">
          {refused}
        </p>
      )}
      <ErrorBanner error={set.error} />
    </Card>
  );
}
