import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";

// Gate 1, g1-signout: supabase-js keeps the session until its server has
// answered /logout, and for good when it can't be reached. "Sign out" and then
// another page, or no network, left the user signed in without a word. The
// real supabase-js runs here; only its network is fake.
const net = vi.hoisted(() => ({ client: undefined as unknown, project: 0 }));
vi.mock("@/integrations/supabase/client", () => ({
  get supabase() {
    return net.client;
  },
}));

import { createClient } from "@supabase/supabase-js";
import { AuthProvider, useAuth } from "@/lib/auth";

const key = () => `sb-auth${net.project}-auth-token`;
const user = { id: "7fc54d06-7179-4000-8000-000000000001", email: "ana@example.test" };
const calls: Array<{ url: string; authorization: string | null }> = [];

function network(logout: () => Promise<Response>) {
  const fetch = async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, authorization: new Headers(init?.headers).get("authorization") });
    if (url.includes("/auth/v1/logout")) return logout();
    return new Response("[]", { headers: { "content-type": "application/json" } });
  };
  // A project of its own for each test: an unanswered call holds its project's lock.
  net.project += 1;
  net.client = createClient(`http://auth${net.project}.test`, "anon", {
    auth: { storage: window.localStorage, persistSession: true, autoRefreshToken: false },
    global: { fetch },
  });
}

function Page() {
  const { user, signOut } = useAuth();
  return (
    <>
      <output>{user?.email ?? "nobody"}</output>
      <button onClick={() => void signOut()}>Sign out</button>
    </>
  );
}

async function signedIn() {
  const expires_at = Math.floor(Date.now() / 1000) + 3600;
  window.localStorage.setItem(
    key(),
    JSON.stringify({
      access_token: "ana-access",
      refresh_token: "ana-refresh",
      token_type: "bearer",
      expires_in: 3600,
      expires_at,
      user,
    }),
  );
  render(<Page />, { wrapper: AuthProvider });
  expect(await screen.findByText(user.email)).toBeTruthy();
}

beforeEach(() => {
  calls.length = 0;
  window.localStorage.clear();
});
afterEach(cleanup);

describe("signing out", () => {
  it.each([
    ["the server has not answered yet", () => new Promise<Response>(() => {})],
    ["the server can't be reached", () => Promise.reject(new TypeError("Failed to fetch"))],
    ["the server fails", async () => new Response("{}", { status: 500 })],
  ])("ends the session in this browser at once, when %s", async (_when, logout) => {
    network(logout);
    await signedIn();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    // Before anything is awaited: the user may close the tab right now.
    expect(window.localStorage.getItem(key())).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("nobody");
    await new Promise((r) => setTimeout(r, 50));
    expect(window.localStorage.getItem(key())).toBeNull();
    expect(screen.getByRole("status").textContent).toBe("nobody");
  });

  it("still revokes the session on the server, with the user's own token", async () => {
    network(async () => new Response(null, { status: 204 }));
    await signedIn();
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("/logout"))).toBe(true));
    const logouts = calls.filter((c) => c.url.includes("/logout"));
    expect(logouts).toEqual([
      {
        url: `http://auth${net.project}.test/auth/v1/logout?scope=global`,
        authorization: "Bearer ana-access",
      },
    ]);
  });
});
