import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";

// db1-claim-admin: the first admin is someone the operator named
// (docs/audit.md), and that person still claims the role on /login. Signed-in
// users are sent on from /login; `?again=1`, the link the runbook gives, shows
// them the form. The database decides who was named
// (backend/tests/test_db_w2_residuals.py); here it answers through the mock.
const ADA = { id: "7fc54d06-7179-4000-8000-000000000001", email: "ada@example.test" };
const db = vi.hoisted(() => ({
  named: [] as string[],
  roles: [] as string[],
  rpc: vi.fn(),
}));
vi.mock("@/integrations/supabase/client", () => {
  const rows = (table: string) =>
    table === "user_roles" ? db.roles.map((role) => ({ role })) : null;
  return {
    supabase: {
      from: (table: string) => ({
        select: () => ({
          eq: () =>
            Object.assign(Promise.resolve({ data: rows(table), error: null }), {
              maybeSingle: async () => ({ data: null, error: null }),
            }),
        }),
      }),
      rpc: db.rpc,
      auth: {
        getSession: async () => ({ data: { session: { access_token: "jwt", user: ADA } } }),
        onAuthStateChange: () => ({ data: { subscription: { unsubscribe: () => {} } } }),
      },
    },
  };
});
const router = vi.hoisted(() => ({ search: {}, navigate: vi.fn() }));
vi.mock("@tanstack/react-router", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@tanstack/react-router")>()),
  Link: ({ children }: { children?: ReactNode }) => <a>{children}</a>,
  useNavigate: () => router.navigate,
  createFileRoute: () => (options: Record<string, unknown>) => ({
    options,
    useSearch: () => router.search,
  }),
}));

import { AuthProvider, useAuth } from "@/lib/auth";
import { Route } from "@/routes/login";

const { component: Login, validateSearch } = (
  Route as unknown as {
    options: { component: () => ReactNode; validateSearch: (s: unknown) => object };
  }
).options;
const Who = () => {
  const { user, hasRole } = useAuth();
  return (
    <output>{`${user?.email ?? "nobody"} ${hasRole("admin") ? "is admin" : "is no admin"}`}</output>
  );
};

/** What the runbook tells the named person to do, once signed in. */
async function claimAs(email: string) {
  router.search = validateSearch({ again: 1 });
  render(
    <>
      <Login />
      <Who />
    </>,
    { wrapper: AuthProvider },
  );
  await screen.findByText(`${ADA.email} is no admin`);
  fireEvent.click(screen.getByText("First-user admin claim"));
  fireEvent.change(screen.getByPlaceholderText("you@example.com"), { target: { value: email } });
  fireEvent.click(screen.getByRole("button", { name: "Claim" }));
  await waitFor(() => expect(db.rpc).toHaveBeenCalledWith("claim_admin", { _email: email }));
}

beforeEach(() => {
  db.named = [];
  db.roles = ["viewer"];
  db.rpc.mockReset();
  db.rpc.mockImplementation(async (name: string, args: { _email?: string }) => {
    if (name !== "claim_admin") return { data: true, error: null };
    const granted = args._email === ADA.email && db.named.includes(ADA.email);
    if (granted) db.roles = ["viewer", "admin"];
    return { data: granted, error: null };
  });
  router.navigate.mockReset();
});
afterEach(cleanup);

describe("claiming the first admin role on /login", () => {
  it("gives the person the operator named the admin role, at once", async () => {
    db.named = [ADA.email];
    await claimAs(ADA.email);
    await screen.findByText(`${ADA.email} is admin`);
    expect(router.navigate).not.toHaveBeenCalled();
  });

  it("gives a signed-in user nobody named nothing", async () => {
    await claimAs(ADA.email);
    await waitFor(() => expect(db.rpc.mock.settledResults).toHaveLength(db.rpc.mock.calls.length));
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(screen.getByText(`${ADA.email} is no admin`)).toBeTruthy();
  });
});
