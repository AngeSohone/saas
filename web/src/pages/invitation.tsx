import { unwrap } from "@gnango/api-client";
import { useMutation, useQueryClient } from "@tanstack/react-query";
import { useNavigate } from "@tanstack/react-router";
import { useTranslation } from "react-i18next";

import { api } from "@/api";
import { useToast } from "@/components/toast";
import { Button, Card, ErrorBanner } from "@/components/ui";
import { useShop } from "@/shop";

export function InvitationPage({ token }: { token: string }) {
  const { t } = useTranslation();
  const navigate = useNavigate();
  const toast = useToast();
  const queryClient = useQueryClient();
  const shop = useShop();
  const accept = useMutation({
    mutationFn: () => unwrap(api.account.POST("/api/v1/invitations/{token}/accept", { params: { path: { token } } })),
    onSuccess: async (membership) => {
      await queryClient.invalidateQueries({ queryKey: ["me"] });
      shop.select(membership.shop_id);
      toast(t("invitation.accepted"));
      await navigate({ to: "/" });
    },
  });

  return (
    <div className="mx-auto mt-16 max-w-md">
      <Card>
        <h1 className="mb-2 text-xl font-semibold">{t("invitation.title")}</h1>
        <p className="mb-4 text-sm text-muted">{t("invitation.signInFirst")}</p>
        {shop.me?.email && <p className="mb-4 text-sm font-medium">{shop.me.email}</p>}
        <ErrorBanner error={accept.error} />
        <Button className="w-full" loading={accept.isPending} onClick={() => accept.mutate()}>
          {t("invitation.accept")}
        </Button>
      </Card>
    </div>
  );
}
