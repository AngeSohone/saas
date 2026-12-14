import { useTranslation } from "react-i18next";

import { buildFeed, FeedItem } from "@/components/notification-feed";
import { Pagination, usePaged } from "@/components/pagination";
import { Card, EmptyState, PageHeader, Spinner } from "@/components/ui";
import { useAllNotifications } from "@/lib/sales-queries";
import { useShop } from "@/shop";

/** Every notification, ten to a page: the bell keeps only the latest ten. */
export function NotificationsPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const owner = shop.can("account.members.manage");
  const { orders, sales } = useAllNotifications(owner);
  const feed = buildFeed(
    orders.data?.items ?? [],
    sales.data?.items ?? [],
    owner,
  );
  const paged = usePaged(feed);
  return (
    <>
      <PageHeader
        title={t("notifications.pageTitle")}
        subtitle={t("notifications.pageSubtitle")}
      />
      {orders.isLoading ? (
        <Spinner />
      ) : feed.length === 0 ? (
        <EmptyState>{t("notifications.noOrders")}</EmptyState>
      ) : (
        <Card>
          <ul className="flex flex-col divide-y divide-line">
            {paged.items.map((e) => (
              <li key={e.id} className="py-3 text-sm">
                <FeedItem entry={e} owner={owner} />
              </li>
            ))}
          </ul>
          <Pagination {...paged.pagination} />
          <p className="mt-3 text-xs text-muted">
            {t("notifications.pageLimit")}
          </p>
        </Card>
      )}
    </>
  );
}
