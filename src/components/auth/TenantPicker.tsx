/**
 * QCompass — Tenant picker.
 *
 * Shows whose tenant the workbench acts in and lets a member of several
 * switch. The selection itself is made by `src/lib/tenantSession.ts`, with or
 * without this component.
 *
 * @example <TenantPicker />
 */
import { useEffect } from "react";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import { useAuth as useSession } from "@/lib/auth";
import { NO_TENANT_HELP, signInHref, toUserError } from "@/lib/serviceErrors";
import { selectTenant } from "@/lib/tenantSession";
import { loadTenants } from "@/services/qcompass/auth";
import { useAuth } from "@/store/auth";

export function TenantPicker() {
  const { loading } = useSession();
  const { tenantId, tenants, tenantStatus: status, tenantError } = useAuth();

  useEffect(() => {
    if (!loading && status === "idle") void loadTenants();
  }, [loading, status]);

  if (status === "idle" || status === "loading") {
    return <span className="text-muted-foreground">Loading tenants…</span>;
  }
  if (status === "signed-out") {
    return (
      <a href={signInHref()} className="font-medium text-primary hover:underline">
        Sign in to choose a tenant
      </a>
    );
  }
  if (status === "error") {
    const { title, description } = toUserError(tenantError, "tenants");
    return (
      <span role="alert" className="text-destructive" title={description}>
        {title}.{" "}
        <button type="button" className="underline" onClick={() => void loadTenants()}>
          Retry
        </button>
      </span>
    );
  }
  if (tenants.length === 0) {
    return (
      <span role="alert" data-testid="no-tenant" className="text-destructive">
        {NO_TENANT_HELP}
      </span>
    );
  }
  return (
    <Select value={tenantId ?? ""} onValueChange={selectTenant}>
      <SelectTrigger className="h-7 w-48 text-xs" aria-label="Tenant">
        <SelectValue placeholder="Select tenant" />
      </SelectTrigger>
      <SelectContent>
        {tenants.map((t) => (
          <SelectItem key={t.id} value={t.id} className="text-xs">
            {t.label} · <span className="text-muted-foreground">{t.role}</span>
          </SelectItem>
        ))}
      </SelectContent>
    </Select>
  );
}
