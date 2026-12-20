import { ImageOff } from "lucide-react";

import { cn } from "@/lib/utils";

/** The product's miniature on a cart or order line (a neutral square when it has no photo). */
export function LineThumb({
  src,
  className,
}: {
  src?: string | null;
  className?: string;
}) {
  return src ? (
    <img
      src={src}
      alt=""
      loading="lazy"
      className={cn(
        "size-12 shrink-0 rounded-md border border-line bg-white object-cover",
        className,
      )}
    />
  ) : (
    <span
      aria-hidden
      className={cn(
        "grid size-12 shrink-0 place-items-center rounded-md border border-line bg-canvas text-muted",
        className,
      )}
    >
      <ImageOff className="size-4" />
    </span>
  );
}
