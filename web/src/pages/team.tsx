import type { Role } from "@gnango/api-client";
import { Copy, UserPlus } from "lucide-react";
import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { useToast } from "@/components/toast";
import { Pagination, usePaged } from "@/components/pagination";
import { Badge, Button, Card, Dialog, EmptyState, ErrorBanner, Field, Input, PageHeader, Select, Spinner, Table, Td, Th } from "@/components/ui";
import { locale } from "@/i18n";
import { useChangeMember, useInvitations, useInvite, useMembers, useRevokeInvitation } from "@/lib/queries";
import { formatDate } from "@/lib/utils";
import { useShop } from "@/shop";

const ROLES: Role[] = ["owner", "vendor"];
const INVITATION_TONE: Record<string, "neutral" | "brand" | "warning" | "danger"> = {
  pending: "warning", accepted: "brand", revoked: "danger", expired: "neutral",
};

export function TeamPage() {
  const { t } = useTranslation();
  const shop = useShop();
  const toast = useToast();
  const members = useMembers();
  const invitations = useInvitations();
  const memberPages = usePaged(members.data);
  const invitationPages = usePaged(invitations.data);
  const change = useChangeMember();
  const revoke = useRevokeInvitation();
  const [inviting, setInviting] = useState(false);
  const [link, setLink] = useState<string | null>(null);

  const copy = async (url: string) => {
    await navigator.clipboard.writeText(url);
    toast(t("team.copied"));
  };

  return (
    <>
      <PageHeader
        title={t("team.title")}
        actions={
          <Button onClick={() => setInviting(true)}>
            <UserPlus className="size-4" aria-hidden />
            {t("team.invite")}
          </Button>
        }
      />
      <ErrorBanner error={members.error ?? change.error ?? revoke.error} onRetry={() => void members.refetch()} />
      {link && (
        <Card className="mb-6 border-brand">
          <p className="mb-2 text-sm font-medium">{t("team.invited")}</p>
          <div className="flex gap-2">
            <Input readOnly aria-label={t("team.invitationLink")} value={link} onFocus={(e) => e.target.select()} />
            <Button variant="secondary" onClick={() => void copy(link)}>
              <Copy className="size-4" aria-hidden />
              {t("team.copy")}
            </Button>
          </div>
        </Card>
      )}
      <h2 className="mb-3 text-lg font-semibold">{t("team.members")}</h2>
      {members.isLoading ? (
        <Spinner />
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("team.email")}</Th>
              <Th>{t("team.role")}</Th>
              <Th>{t("common.status")}</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {memberPages.items.map((m) => {
              const self = m.user_id === shop.me?.userId;
              return (
                <tr key={m.user_id}>
                  <Td>
                    {m.email}
                    {self && <span className="ml-2 text-sm text-muted">({t("team.you")})</span>}
                  </Td>
                  <Td>
                    <Select
                      aria-label={t("team.role")}
                      className="w-44"
                      disabled={self || change.isPending}
                      value={m.role}
                      onChange={(e) => change.mutate({ userId: m.user_id, role: e.target.value as "owner" | "vendor" })}
                    >
                      {ROLES.map((r) => (
                        <option key={r} value={r}>
                          {t(`team.roles.${r}`)}
                        </option>
                      ))}
                    </Select>
                  </Td>
                  <Td>
                    <Badge tone={m.active ? "brand" : "neutral"}>{m.active ? t("common.active") : t("common.inactive")}</Badge>
                  </Td>
                  <Td className="text-right">
                    {!self && (
                      <Button size="sm" variant="ghost" onClick={() => change.mutate({ userId: m.user_id, active: !m.active })}>
                        {m.active ? t("team.deactivate") : t("team.reactivate")}
                      </Button>
                    )}
                  </Td>
                </tr>
              );
            })}
          </tbody>
        </Table>
      )}
      <Pagination {...memberPages.pagination} />

      <h2 className="mt-8 mb-3 text-lg font-semibold">{t("team.invitations")}</h2>
      {invitations.isLoading ? (
        <Spinner />
      ) : !invitations.data?.length ? (
        <EmptyState>{t("common.none")}</EmptyState>
      ) : (
        <Table>
          <thead>
            <tr>
              <Th>{t("team.email")}</Th>
              <Th>{t("team.role")}</Th>
              <Th>{t("common.status")}</Th>
              <Th className="hidden md:table-cell">{t("common.date")}</Th>
              <Th />
            </tr>
          </thead>
          <tbody>
            {invitationPages.items.map((i) => (
              <tr key={i.id}>
                <Td>{i.email}</Td>
                <Td>{t(`team.roles.${i.role}`)}</Td>
                <Td>
                  <Badge tone={INVITATION_TONE[i.status] ?? "neutral"}>
                    {t(`team.invitationStatus.${i.status as "pending"}`, { defaultValue: i.status })}
                  </Badge>
                </Td>
                <Td className="hidden md:table-cell">{formatDate(i.expires_at, locale())}</Td>
                <Td className="text-right">
                  {i.status === "pending" && (
                    <span className="flex justify-end gap-1">
                      {i.accept_url && (
                        <Button size="sm" variant="ghost" aria-label={t("team.copy")} onClick={() => void copy(i.accept_url!)}>
                          <Copy className="size-4" aria-hidden />
                        </Button>
                      )}
                      <Button size="sm" variant="ghost" onClick={() => revoke.mutate(i.id)}>
                        {t("team.revoke")}
                      </Button>
                    </span>
                  )}
                </Td>
              </tr>
            ))}
          </tbody>
        </Table>
      )}
      <Pagination {...invitationPages.pagination} />
      {inviting && (
        <InviteDialog
          onClose={() => setInviting(false)}
          onInvited={(url) => {
            setInviting(false);
            setLink(url);
          }}
        />
      )}
    </>
  );
}

function InviteDialog({ onClose, onInvited }: { onClose: () => void; onInvited: (url: string | null) => void }) {
  const { t } = useTranslation();
  const invite = useInvite();
  const [email, setEmail] = useState("");
  const [role, setRole] = useState<"owner" | "vendor">("vendor");

  async function submit(e: FormEvent) {
    e.preventDefault();
    const created = await invite.mutateAsync({ email: email.trim(), role });
    onInvited(created.accept_url ?? null);
  }

  return (
    <Dialog open onClose={onClose} title={t("team.inviteTitle")}>
      <form className="flex flex-col gap-4" onSubmit={(e) => void submit(e).catch(() => undefined)}>
        <ErrorBanner error={invite.error} />
        <Field label={t("team.email")}>
          {(p) => <Input {...p} type="email" required autoFocus value={email} onChange={(e) => setEmail(e.target.value)} />}
        </Field>
        <Field label={t("team.role")}>
          {(p) => (
            <Select {...p} value={role} onChange={(e) => setRole(e.target.value as "owner" | "vendor")}>
              {ROLES.map((r) => (
                <option key={r} value={r}>
                  {t(`team.roles.${r}`)}
                </option>
              ))}
            </Select>
          )}
        </Field>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="secondary" onClick={onClose}>
            {t("common.cancel")}
          </Button>
          <Button type="submit" loading={invite.isPending}>
            {t("team.invite")}
          </Button>
        </div>
      </form>
    </Dialog>
  );
}
