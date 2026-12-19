import type { Shop } from "@gnango/api-client";
import { ImagePlus, Store, Trash2 } from "lucide-react";
import { useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Button, Card, CardTitle, ErrorBanner } from "@/components/ui";
import { useSetShopLogo } from "@/lib/queries";

const ACCEPT = ["image/jpeg", "image/png", "image/webp"];
const MAX_BYTES = 10 * 1024 * 1024;

/** The shop's logo: shown on its public catalogue, its payment pages and the preview of the shared links. */
export function ShopLogoCard({ shop }: { shop: Shop }) {
  const { t } = useTranslation();
  const toast = useToast();
  const input = useRef<HTMLInputElement>(null);
  const set = useSetShopLogo(shop);
  const [refused, setRefused] = useState<string | null>(null);

  const pick = (list: FileList | null) => {
    const file = list?.[0];
    if (input.current) input.current.value = "";
    if (!file) return;
    if (!ACCEPT.includes(file.type) || file.size > MAX_BYTES)
      return setRefused(t("shopLogo.refused"));
    setRefused(null);
    set.mutate(file, { onSuccess: () => toast(t("shopLogo.saved")) });
  };

  return (
    <Card className="mb-6 max-w-xl">
      <CardTitle>{t("shopLogo.title")}</CardTitle>
      <div className="flex items-center gap-4">
        {shop.logo ? (
          <img
            src={shop.logo}
            alt={t("shopLogo.alt", { name: shop.name })}
            className="size-20 rounded-xl border border-line bg-white object-contain"
          />
        ) : (
          <div className="grid size-20 place-items-center rounded-xl bg-canvas text-muted">
            <Store className="size-8" aria-hidden />
          </div>
        )}
        <div className="flex flex-col gap-2">
          <input
            ref={input}
            type="file"
            accept={ACCEPT.join(",")}
            className="hidden"
            onChange={(e) => pick(e.target.files)}
          />
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              loading={set.isPending}
              onClick={() => input.current?.click()}
            >
              <ImagePlus className="size-4" aria-hidden />
              {shop.logo ? t("shopLogo.replace") : t("shopLogo.add")}
            </Button>
            {shop.logo && (
              <Button
                variant="ghost"
                disabled={set.isPending}
                onClick={() =>
                  set.mutate(null, {
                    onSuccess: () => toast(t("shopLogo.removed")),
                  })
                }
              >
                <Trash2 className="size-4" aria-hidden />
                {t("shopLogo.remove")}
              </Button>
            )}
          </div>
          <p className="text-xs text-muted">{t("shopLogo.hint")}</p>
        </div>
      </div>
      {refused && (
        <p role="alert" className="mt-2 text-sm text-danger">
          {refused}
        </p>
      )}
      <ErrorBanner error={set.error} />
    </Card>
  );
}
