import type { Shop } from "@gnango/api-client";
import { CheckCircle2, Landmark } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import {
  Button,
  Card,
  CardTitle,
  ErrorBanner,
  Field,
  Input,
} from "@/components/ui";
import { fieldError } from "@/lib/errors";
import { useDisconnectPayPal, useStartPayPalConnect, useUpdateShop } from "@/lib/queries";

/**
 * Settings (owners): PayPal and bank account to be paid directly. The customer gets a payment link / QR code
 * (PayPal.me link, SEPA transfer code) and the owner confirms once the money arrived.
 */
export function DirectPaymentsCard({ shop }: { shop: Shop }) {
  const { t } = useTranslation();
  const toast = useToast();
  const update = useUpdateShop();
  const connect = useStartPayPalConnect();
  const disconnect = useDisconnectPayPal();
  const eur = shop.currency === "EUR" || shop.currency === "USD";
  const [paypal, setPaypal] = useState(shop.paypal ?? "");
  const [holder, setHolder] = useState(shop.bank?.holder ?? "");
  const [account, setAccount] = useState(shop.bank?.account ?? "");
  const [bic, setBic] = useState(shop.bank?.bic ?? "");
  const [bankName, setBankName] = useState(shop.bank?.name ?? "");
  const hasBank = holder.trim() !== "" || account.trim() !== "";

  async function submit(e: FormEvent) {
    e.preventDefault();
    await update.mutateAsync({
      version: shop.version,
      body: {
        paypal: paypal.trim() || undefined,
        clear_paypal: !paypal.trim(),
        bank: hasBank
          ? {
              holder: holder.trim(),
              account: account.trim(),
              bic: bic.trim() || null,
              name: bankName.trim() || null,
            }
          : undefined,
        clear_bank: !hasBank,
        clear_free_delivery: false,
        clear_express: false,
        clear_logo: false,
      },
    });
    toast(t("settings.saved"));
  }

  return (
    <Card className="mb-6 max-w-xl">
      <CardTitle>
        <span className="flex items-center gap-2">
          <Landmark className="size-5 text-brand-text" aria-hidden />
          {t("directPayments.title")}
        </span>
      </CardTitle>
      <p className="mb-4 text-sm text-muted">{t("directPayments.hint")}</p>
      <form
        className="flex flex-col gap-4"
        onSubmit={(e) => void submit(e).catch(() => undefined)}
      >
        <ErrorBanner error={update.error ?? connect.error ?? disconnect.error} />
        {eur && (
          <div className="flex flex-col gap-2 rounded-lg border border-line p-3">
            <p className="font-medium">{t("directPayments.paypalConnect.title")}</p>
            {shop.paypal_connected ? (
              <>
                <p className="flex items-center gap-2 text-sm text-brand-text">
                  <CheckCircle2 className="size-4" aria-hidden />
                  {t("directPayments.paypalConnect.connected")}
                </p>
                <Button
                  type="button"
                  variant="secondary"
                  loading={disconnect.isPending}
                  onClick={() => disconnect.mutate()}
                >
                  {t("directPayments.paypalConnect.disconnect")}
                </Button>
              </>
            ) : (
              <>
                <p className="text-sm text-muted">{t("directPayments.paypalConnect.hint")}</p>
                <Button type="button" loading={connect.isPending} onClick={() => connect.mutate()}>
                  {t("directPayments.paypalConnect.connect")}
                </Button>
              </>
            )}
          </div>
        )}
        <Field
          label={t("directPayments.paypal")}
          hint={t("directPayments.paypalHint")}
          error={fieldError(update.error, "paypal")}
        >
          {(p) => (
            <Input
              {...p}
              maxLength={200}
              value={paypal}
              placeholder="https://paypal.me/maboutique"
              onChange={(e) => setPaypal(e.target.value)}
            />
          )}
        </Field>
        <Field
          label={t("directPayments.holder")}
          error={fieldError(update.error, "bank.holder")}
        >
          {(p) => (
            <Input
              {...p}
              maxLength={120}
              value={holder}
              onChange={(e) => setHolder(e.target.value)}
            />
          )}
        </Field>
        <Field
          label={t("directPayments.account")}
          hint={t("directPayments.accountHint")}
          error={fieldError(update.error, "bank.account")}
        >
          {(p) => (
            <Input
              {...p}
              maxLength={50}
              value={account}
              onChange={(e) => setAccount(e.target.value)}
            />
          )}
        </Field>
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("directPayments.bic")}>
            {(p) => (
              <Input
                {...p}
                maxLength={11}
                value={bic}
                onChange={(e) => setBic(e.target.value)}
              />
            )}
          </Field>
          <Field label={t("directPayments.bankName")}>
            {(p) => (
              <Input
                {...p}
                maxLength={120}
                value={bankName}
                onChange={(e) => setBankName(e.target.value)}
              />
            )}
          </Field>
        </div>
        <p className="text-xs text-muted">{t("directPayments.clearHint")}</p>
        <div>
          <Button type="submit" loading={update.isPending}>
            {t("settings.save")}
          </Button>
        </div>
      </form>
    </Card>
  );
}
