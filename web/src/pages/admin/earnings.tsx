import { formatMoney } from "@gnango/api-client";
import { Download } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  Button,
  Card,
  CardTitle,
  ErrorBanner,
  Field,
  Input,
  PageHeader,
  Spinner,
} from "@/components/ui";
import { locale } from "@/i18n";
import { useAdminEarnings, useDownloadEarnings } from "@/lib/queries";

/** Admin: what Gnango received from the shops, per country and currency, VAT split: the tax filing figures. */
export function AdminEarningsPage() {
  const { t } = useTranslation();
  const year = new Date().getFullYear();
  const [start, setStart] = useState(`${year}-01-01`);
  const [end, setEnd] = useState(new Date().toISOString().slice(0, 10));
  const [country, setCountry] = useState("");
  const range = { start, end, country: country.trim().toUpperCase() };
  const report = useAdminEarnings(range);
  const download = useDownloadEarnings();
  const money = (amount: number, currency: "XOF" | "EUR" | "USD") =>
    formatMoney({ amount, currency }, locale());

  return (
    <>
      <PageHeader
        title={t("admin.earnings.title")}
        subtitle={t("admin.earnings.subtitle")}
        actions={
          <Button
            variant="secondary"
            loading={download.isPending}
            onClick={() => download.mutate(range)}
          >
            <Download className="size-4" aria-hidden />
            {t("admin.earnings.csv")}
          </Button>
        }
      />
      <Card className="mb-6 flex flex-wrap items-end gap-4">
        <Field label={t("admin.earnings.from")}>
          {(p) => (
            <Input {...p} type="date" value={start} onChange={(e) => setStart(e.target.value)} />
          )}
        </Field>
        <Field label={t("admin.earnings.to")}>
          {(p) => (
            <Input {...p} type="date" value={end} onChange={(e) => setEnd(e.target.value)} />
          )}
        </Field>
        <Field label={t("admin.earnings.country")}>
          {(p) => (
            <Input
              {...p}
              maxLength={2}
              placeholder="FR"
              value={country}
              onChange={(e) => setCountry(e.target.value)}
            />
          )}
        </Field>
      </Card>
      <ErrorBanner error={report.error ?? download.error} />
      {report.isLoading ? (
        <Spinner />
      ) : (
        report.data && (
          <>
            <Card className="mb-6 overflow-x-auto">
              <CardTitle>{t("admin.earnings.perCountry")}</CardTitle>
              {report.data.totals.length === 0 ? (
                <p className="text-sm text-muted">{t("admin.earnings.none")}</p>
              ) : (
                <table className="w-full text-sm">
                  <thead className="text-left text-muted">
                    <tr>
                      <th className="py-2">{t("admin.earnings.country")}</th>
                      <th>{t("admin.earnings.payments")}</th>
                      <th className="text-right">{t("admin.earnings.net")}</th>
                      <th className="text-right">{t("admin.earnings.vat")}</th>
                      <th className="text-right">{t("admin.earnings.gross")}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {report.data.totals.map((r) => (
                      <tr key={`${r.country}-${r.currency}`}>
                        <td className="py-2 font-medium">
                          {r.country} · {r.currency}
                          <span className="ml-2 text-xs text-muted">
                            {t("admin.earnings.rate", { rate: r.vat_rate })}
                          </span>
                        </td>
                        <td>{r.payments}</td>
                        <td className="text-right">{money(r.net, r.currency)}</td>
                        <td className="text-right">{money(r.vat, r.currency)}</td>
                        <td className="text-right font-semibold">{money(r.gross, r.currency)}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              )}
            </Card>
            <Card className="overflow-x-auto">
              <CardTitle>{t("admin.earnings.lines")}</CardTitle>
              <table className="w-full text-sm">
                <thead className="text-left text-muted">
                  <tr>
                    <th className="py-2">{t("admin.earnings.date")}</th>
                    <th>{t("admin.earnings.shop")}</th>
                    <th>{t("admin.earnings.country")}</th>
                    <th>{t("admin.earnings.reference")}</th>
                    <th className="text-right">{t("admin.earnings.gross")}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-line">
                  {report.data.lines.map((l) => (
                    <tr key={`${l.shop_id}-${l.paid_at}`}>
                      <td className="py-2">{new Date(l.paid_at).toLocaleDateString(locale())}</td>
                      <td>{l.shop_name}</td>
                      <td>{l.country}</td>
                      <td>{l.reference ?? l.method}</td>
                      <td className="text-right">{money(l.gross, l.currency)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          </>
        )
      )}
    </>
  );
}
