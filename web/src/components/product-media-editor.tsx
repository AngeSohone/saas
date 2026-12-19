import { Film, ImageOff, ImagePlus, Star, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { MAX_PHOTOS, moveTo } from "@/components/product-photos";
import { duration, MAX_VIDEO_MB, MAX_VIDEO_SECONDS, videoProblem } from "@/components/product-video";
import { Badge, Button, Card, CardTitle, ErrorBanner } from "@/components/ui";
import { useUploadPhotos, useUploadVideo } from "@/lib/queries";

const MAX_BYTES = 10 * 1024 * 1024;
const ACCEPT = ["image/jpeg", "image/png", "image/webp"];

/** Photos and clip of the product, on the product form: files are uploaded as soon as they are picked, the form
 * keeps their URLs and sends them with the product. The first photo is the main one. */
export function ProductMediaEditor({
  photos,
  onPhotos,
  video,
  onVideo,
}: {
  photos: string[];
  onPhotos: (next: string[]) => void;
  video: string | null;
  onVideo: (next: string | null) => void;
}) {
  const { t } = useTranslation();
  const photoInput = useRef<HTMLInputElement>(null);
  const videoInput = useRef<HTMLInputElement>(null);
  const uploadPhotos = useUploadPhotos();
  const uploadVideo = useUploadVideo();
  const [refused, setRefused] = useState<string | null>(null);
  const room = MAX_PHOTOS - photos.length;

  const pickPhotos = (list: FileList | null) => {
    const files = Array.from(list ?? []);
    if (photoInput.current) photoInput.current.value = "";
    if (!files.length) return;
    const bad = files.find((f) => !ACCEPT.includes(f.type) || f.size > MAX_BYTES);
    if (bad) return setRefused(t("photos.refused", { name: bad.name }));
    if (files.length > room) return setRefused(t("photos.tooMany", { count: MAX_PHOTOS }));
    setRefused(null);
    uploadPhotos.mutate(files, { onSuccess: (urls) => onPhotos([...photos, ...urls]) });
  };

  const pickVideo = async (list: FileList | null) => {
    const file = list?.[0];
    if (videoInput.current) videoInput.current.value = "";
    if (!file) return;
    const seconds = await duration(file);
    const problem = videoProblem(file, seconds);
    if (problem) {
      return setRefused(
        t(`video.${problem}`, { seconds: Math.round(seconds ?? 0), max: MAX_VIDEO_SECONDS, mb: MAX_VIDEO_MB }),
      );
    }
    setRefused(null);
    uploadVideo.mutate(file, { onSuccess: (url) => onVideo(url) });
  };

  return (
    <Card className="mt-6">
      <CardTitle>
        {t("photos.title")} · {t("video.title")}
      </CardTitle>

      <div className="mb-2 flex items-center justify-between gap-3">
        <span className="text-sm font-medium">
          {t("photos.title")}{" "}
          <span className="font-normal text-muted tabular-nums">
            {photos.length}/{MAX_PHOTOS}
          </span>
        </span>
        {room > 0 && (
          <>
            <input
              ref={photoInput}
              type="file"
              accept={ACCEPT.join(",")}
              multiple
              className="sr-only"
              aria-label={t("photos.add")}
              onChange={(e) => pickPhotos(e.target.files)}
            />
            <Button
              type="button"
              variant="secondary"
              size="sm"
              loading={uploadPhotos.isPending}
              onClick={() => photoInput.current?.click()}
            >
              <ImagePlus className="size-4" aria-hidden />
              {t("photos.add")}
            </Button>
          </>
        )}
      </div>
      {photos.length === 0 ? (
        <div className="flex items-center gap-3 text-sm text-muted">
          <ImageOff className="size-5 shrink-0" aria-hidden />
          {t("photos.empty")}
        </div>
      ) : (
        <ul className="grid grid-cols-2 gap-3 sm:grid-cols-4">
          {photos.map((url, i) => (
            <li key={url} className="relative overflow-hidden rounded-lg border border-line">
              <img src={url} alt="" className="aspect-square w-full object-cover" />
              {i === 0 && (
                <span className="absolute left-1.5 top-1.5">
                  <Badge tone="brand">{t("photos.main")}</Badge>
                </span>
              )}
              <div className="absolute bottom-1.5 right-1.5 flex gap-1">
                {i > 0 && (
                  <Button
                    type="button"
                    size="sm"
                    variant="secondary"
                    aria-label={t("photos.makeMain")}
                    onClick={() => onPhotos(moveTo(photos, i, 0))}
                  >
                    <Star className="size-4" aria-hidden />
                  </Button>
                )}
                <Button
                  type="button"
                  size="sm"
                  variant="secondary"
                  aria-label={t("common.delete")}
                  onClick={() => onPhotos(photos.filter((_, j) => j !== i))}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
              </div>
            </li>
          ))}
        </ul>
      )}

      <div className="mb-2 mt-6 flex items-center justify-between gap-3">
        <span className="text-sm font-medium">{t("video.title")}</span>
        <div className="flex gap-2">
          <input
            ref={videoInput}
            type="file"
            accept="video/mp4,video/quicktime"
            className="hidden"
            onChange={(e) => void pickVideo(e.target.files)}
          />
          <Button
            type="button"
            variant="secondary"
            size="sm"
            loading={uploadVideo.isPending}
            onClick={() => videoInput.current?.click()}
          >
            <Film className="size-4" aria-hidden />
            {video ? t("video.replace") : t("video.add")}
          </Button>
          {video && (
            <Button type="button" variant="ghost" size="sm" onClick={() => onVideo(null)}>
              <Trash2 className="size-4" aria-hidden />
              {t("video.remove")}
            </Button>
          )}
        </div>
      </div>
      {video ? (
        <video src={video} controls playsInline preload="metadata" className="aspect-video w-full max-w-md rounded-xl bg-black" />
      ) : (
        <p className="flex items-center gap-2 text-sm text-muted">
          <Film className="size-4" aria-hidden /> {t("video.empty")}
        </p>
      )}
      <p className="mt-3 text-xs text-muted">{t("video.hint", { seconds: MAX_VIDEO_SECONDS, mb: MAX_VIDEO_MB })}</p>
      {refused && (
        <p role="alert" className="mt-2 text-sm text-danger">
          {refused}
        </p>
      )}
      <ErrorBanner error={uploadPhotos.error ?? uploadVideo.error} />
    </Card>
  );
}
