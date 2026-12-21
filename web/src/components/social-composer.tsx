import type { SocialPost } from "@gnango/api-client";
import { Clock, ImagePlus, Link2, Send, Trash2, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ProductPicker } from "@/components/product-picker";
import { ShareElsewhere } from "@/components/social-networks";
import { useToast } from "@/components/toast";
import { Button, Card, ErrorBanner, Field, Input, Textarea } from "@/components/ui";
import { useSavePost } from "@/lib/queries";
import { cn } from "@/lib/utils";

const TEXT_MAX = 2200;
const IMAGES_MAX = 10;
type Network = "facebook" | "instagram";

/** `datetime-local` value (local time) of a moment, rounded up to the next quarter hour. */
function defaultSlot(): string {
  const d = new Date(Date.now() + 60 * 60 * 1000);
  d.setMinutes(Math.ceil(d.getMinutes() / 15) * 15, 0, 0);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/**
 * Write once, see it as it will appear, publish now or later. The preview is a generic mock-up of a feed
 * post (each network lays its own out): what is written, the photos in order, the link.
 */
export function SocialComposer({
  connected,
  editing,
  onDone,
}: {
  connected: string[];
  editing?: SocialPost;
  onDone: () => void;
}) {
  const { t } = useTranslation();
  const toast = useToast();
  const save = useSavePost();
  const [text, setText] = useState(editing?.text ?? "");
  const [images, setImages] = useState<string[]>(editing?.images ?? []);
  const [networks, setNetworks] = useState<Network[]>(
    (editing?.networks as Network[]) ?? (connected as Network[]),
  );
  const [link, setLink] = useState(editing?.link ?? "");
  const [url, setUrl] = useState("");
  const [when, setWhen] = useState<"now" | "later">(
    editing?.status === "scheduled" ? "later" : "now",
  );
  const [slot, setSlot] = useState(
    editing?.scheduled_at
      ? defaultSlotFrom(editing.scheduled_at)
      : defaultSlot(),
  );

  const instagramNeedsPhoto = networks.includes("instagram") && !images.length;
  const problem =
    !networks.length
      ? t("social.space.pickNetwork")
      : !text.trim() && !images.length
        ? t("social.space.writeSomething")
        : instagramNeedsPhoto
          ? t("social.space.instagramPhoto")
          : text.length > TEXT_MAX
            ? t("social.space.tooLong")
            : null;
  const slotTime = new Date(slot).getTime();
  const slotInvalid = when === "later" && !(slotTime > Date.now());

  const toggle = (n: Network) =>
    setNetworks((cur) =>
      cur.includes(n) ? cur.filter((x) => x !== n) : [...cur, n],
    );

  const submit = (mode: "now" | "later" | "draft") =>
    save.mutate(
      {
        id: editing?.id,
        body: {
          text,
          images,
          networks,
          link: link.trim() || null,
          scheduled_at:
            mode === "later" ? new Date(slot).toISOString() : null,
          publish_now: mode === "now",
        },
      },
      {
        onSuccess: (post) => {
          const failed = post.results.filter((r) => r.error);
          toast(
            t(
              failed.length
                ? "social.space.sentWithErrors"
                : `social.space.saved.${post.status}`,
            ),
            failed.length ? "info" : "success",
          );
          if (!failed.length) onDone();
        },
      },
    );

  const addUrl = () => {
    const u = url.trim();
    if (u && images.length < IMAGES_MAX && !images.includes(u))
      setImages([...images, u]);
    setUrl("");
  };

  return (
    <div className="grid gap-6 lg:grid-cols-[minmax(0,1fr)_20rem]">
      <Card className="flex flex-col gap-5">
        <h2 className="text-lg font-semibold">
          {t(editing ? "social.space.edit" : "social.space.new")}
        </h2>
        <ErrorBanner error={save.error} />

        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">
            {t("social.space.where")}
          </legend>
          <div className="flex flex-wrap gap-2">
            {(["facebook", "instagram"] as const).map((n) => {
              const available = connected.includes(n);
              const on = networks.includes(n);
              return (
                <button
                  key={n}
                  type="button"
                  role="checkbox"
                  aria-checked={on}
                  disabled={!available}
                  onClick={() => toggle(n)}
                  className={cn(
                    "rounded-full border px-4 py-2 text-sm font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 disabled:cursor-not-allowed disabled:opacity-50",
                    on
                      ? "border-brand bg-brand-soft text-brand-dark"
                      : "border-line bg-surface text-muted hover:text-ink",
                  )}
                >
                  {t(`social.space.network.${n}`)}
                  {!available && ` · ${t("social.space.notConnected")}`}
                </button>
              );
            })}
          </div>
        </fieldset>

        <Field
          label={t("social.space.text")}
          error={
            text.length > TEXT_MAX ? t("social.space.tooLong") : undefined
          }
          hint={t("social.space.textHint")}
        >
          {(p) => (
            <div className="flex flex-col gap-1">
              <Textarea
                {...p}
                rows={6}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder={t("social.space.textPlaceholder")}
              />
              <span
                className={cn(
                  "self-end text-xs",
                  text.length > TEXT_MAX ? "text-danger" : "text-muted",
                )}
              >
                {text.length} / {TEXT_MAX}
              </span>
            </div>
          )}
        </Field>

        <div className="flex flex-col gap-2">
          <span className="text-sm font-medium">
            {t("social.space.photos")}{" "}
            <span className="font-normal text-muted">
              ({images.length}/{IMAGES_MAX})
            </span>
          </span>
          {images.length > 0 && (
            <ul className="flex flex-wrap gap-2">
              {images.map((src, i) => (
                <li key={src} className="relative">
                  <img
                    src={src}
                    alt={t("social.space.photoN", { n: i + 1 })}
                    className="size-20 rounded-md border border-line object-cover"
                  />
                  <button
                    type="button"
                    aria-label={t("social.space.removePhoto", { n: i + 1 })}
                    onClick={() => setImages(images.filter((x) => x !== src))}
                    className="absolute -right-2 -top-2 grid size-6 place-items-center rounded-full bg-ink text-white shadow focus-visible:outline-2"
                  >
                    <X className="size-3.5" aria-hidden />
                  </button>
                </li>
              ))}
            </ul>
          )}
          <p className="text-xs text-muted">{t("social.space.fromCatalogue")}</p>
          <ProductPicker
            exclude={new Set()}
            onPick={({ product }) => {
              const fresh = product.images.filter((i) => !images.includes(i));
              setImages([...images, ...fresh].slice(0, IMAGES_MAX));
              if (!text.trim()) setText(product.name);
            }}
          />
          <div className="flex gap-2">
            <Input
              type="url"
              inputMode="url"
              aria-label={t("social.space.photoUrl")}
              placeholder="https://…"
              value={url}
              onChange={(e) => setUrl(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  addUrl();
                }
              }}
            />
            <Button type="button" variant="secondary" onClick={addUrl}>
              <ImagePlus className="size-4" aria-hidden />
              {t("social.space.addPhoto")}
            </Button>
          </div>
        </div>

        <Field
          label={t("social.space.link")}
          optional
          hint={t("social.space.linkHint")}
        >
          {(p) => (
            <div className="relative">
              <Link2
                className="pointer-events-none absolute left-3 top-3.5 size-4 text-muted"
                aria-hidden
              />
              <Input
                {...p}
                type="url"
                className="pl-9"
                placeholder="https://…"
                value={link}
                onChange={(e) => setLink(e.target.value)}
              />
            </div>
          )}
        </Field>

        <ShareElsewhere text={text} link={link} />

        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">
            {t("social.space.when")}
          </legend>
          <div className="flex flex-wrap items-center gap-4 text-sm">
            {(["now", "later"] as const).map((w) => (
              <label key={w} className="flex items-center gap-2">
                <input
                  type="radio"
                  name="when"
                  checked={when === w}
                  onChange={() => setWhen(w)}
                />
                {t(`social.space.when_${w}`)}
              </label>
            ))}
            {when === "later" && (
              <Input
                type="datetime-local"
                aria-label={t("social.space.slot")}
                className="w-auto"
                value={slot}
                min={defaultSlotFrom(new Date().toISOString())}
                onChange={(e) => setSlot(e.target.value)}
                aria-invalid={slotInvalid}
              />
            )}
          </div>
          {slotInvalid && (
            <p className="text-sm text-danger">{t("social.space.slotPast")}</p>
          )}
        </fieldset>

        {problem && <p className="text-sm text-muted">{problem}</p>}
        <div className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
          <Button
            disabled={!!problem || slotInvalid}
            loading={save.isPending}
            onClick={() => submit(when)}
          >
            {when === "now" ? (
              <Send className="size-4" aria-hidden />
            ) : (
              <Clock className="size-4" aria-hidden />
            )}
            {t(when === "now" ? "social.space.publish" : "social.space.schedule")}
          </Button>
          <Button
            variant="secondary"
            disabled={(!text.trim() && !images.length) || !networks.length}
            loading={save.isPending}
            onClick={() => submit("draft")}
          >
            {t("social.space.saveDraft")}
          </Button>
          <Button variant="ghost" onClick={onDone}>
            <Trash2 className="size-4" aria-hidden />
            {t("common.cancel")}
          </Button>
        </div>
      </Card>

      <PostPreview
        text={text}
        images={images}
        link={link}
        networks={networks}
      />
    </div>
  );
}

function defaultSlotFrom(iso: string): string {
  const d = new Date(iso);
  const pad = (n: number) => String(n).padStart(2, "0");
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}T${pad(d.getHours())}:${pad(d.getMinutes())}`;
}

/** A generic feed post: the owner sees what they wrote, in order, before anything goes out. */
export function PostPreview({
  text,
  images,
  link,
  networks,
}: {
  text: string;
  images: string[];
  link: string;
  networks: string[];
}) {
  const { t } = useTranslation();
  return (
    <aside aria-label={t("social.space.preview")} className="lg:sticky lg:top-4 lg:self-start">
      <p className="mb-2 text-sm font-medium text-muted">
        {t("social.space.preview")}
        {networks.length > 0 &&
          ` · ${networks.map((n) => t(`social.space.network.${n}`)).join(" + ")}`}
      </p>
      <div className="overflow-hidden rounded-lg border border-line bg-surface shadow-sm">
        {images[0] ? (
          <div className="relative">
            <img
              src={images[0]}
              alt=""
              className="aspect-square w-full object-cover"
            />
            {images.length > 1 && (
              <span className="absolute right-2 top-2 rounded-full bg-ink/70 px-2 py-0.5 text-xs text-white">
                1/{images.length}
              </span>
            )}
          </div>
        ) : (
          <div className="grid aspect-video place-items-center bg-canvas text-sm text-muted">
            {t("social.space.noPhoto")}
          </div>
        )}
        <div className="flex flex-col gap-2 p-3 text-sm">
          <p className="whitespace-pre-line break-words">
            {text.trim() || (
              <span className="text-muted">{t("social.space.textPlaceholder")}</span>
            )}
          </p>
          {link.trim() && (
            <p className="break-all text-brand-text underline">{link.trim()}</p>
          )}
        </div>
      </div>
    </aside>
  );
}
