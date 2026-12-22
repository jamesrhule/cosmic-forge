/**
 * Auth context for the workbench.
 *
 * Wraps Lovable Cloud (Supabase) auth. Public catalog browsing works
 * without a session — `user` is simply null. Once signed in, `roles`
 * is fetched from `public.user_roles` and exposed via `hasRole()`.
 *
 * Per Lovable Cloud rules: we install `onAuthStateChange` BEFORE the
 * initial `getSession()` call so the listener never misses the
 * hydration event.
 */

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import type { Session, User } from "@supabase/supabase-js";
import { supabase } from "@/integrations/supabase/client";
import { endSession } from "@/integrations/supabase/endSession";
import { lovable } from "@/integrations/lovable";
import { clearProfileCache, getProfile, type Profile } from "@/lib/profiles";
import { enforceRateLimit, LIMITS } from "@/lib/rateLimit";
import { callerKey, onSession } from "@/lib/tenantSession";
import { useAuth as useApiAuth } from "@/store/auth";
import { useChat } from "@/store/ui";

export type AppRole = "viewer" | "researcher" | "admin";

interface AuthContextValue {
  user: User | null;
  session: Session | null;
  roles: AppRole[];
  profile: Profile | null;
  loading: boolean;
  /** Signed in, but `roles` has not been read yet: too early to say "no". */
  rolesLoading: boolean;
  /** The roles could not be read, so `roles` is empty without meaning "none". */
  rolesError: Error | null;
  /** Read the roles again after `rolesError`. */
  retryRoles: () => Promise<void>;
  hasRole: (role: AppRole) => boolean;
  signInWithPassword: (email: string, password: string) => Promise<{ error: Error | null }>;
  signUp: (email: string, password: string) => Promise<{ error: Error | null }>;
  signInWithGoogle: (redirectPath?: string) => Promise<{ error: Error | null }>;
  signOut: () => Promise<void>;
  /** First admin: the caller is signed in with this email and the operator named it (docs/audit.md). */
  claimAdmin: (email: string) => Promise<boolean>;
  /** Send a password-recovery email; redirects to /reset-password. */
  requestPasswordReset: (email: string) => Promise<{ error: Error | null }>;
  /** Update the signed-in user's password (used in /reset-password flow). */
  updatePassword: (newPassword: string) => Promise<{ error: Error | null }>;
  /** Refresh the cached profile after an update. */
  refreshProfile: () => Promise<void>;
}

/** What is known of one user's roles. */
interface Access {
  userId: string;
  roles: AppRole[];
  error: Error | null;
}

async function readRoles(userId: string): Promise<Access> {
  try {
    const { data, error } = await supabase.from("user_roles").select("role").eq("user_id", userId);
    if (error) return { userId, roles: [], error: new Error(error.message) };
    return { userId, roles: (data ?? []).map((r) => r.role as AppRole), error: null };
  } catch (err) {
    return { userId, roles: [], error: err instanceof Error ? err : new Error(String(err)) };
  }
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(null);
  const [access, setAccess] = useState<Access | null>(null);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [loading, setLoading] = useState(true);
  /** The session as of now, for what runs outside a render. */
  const current = useRef<Session | null>(null);

  const fetchRoles = useCallback(async (userId: string) => {
    const read = await readRoles(userId);
    if (current.current?.user.id !== userId) return; // signed out, or someone else by now
    // A failed look says nothing new: what is known of this user stands.
    setAccess((known) => (read.error && known?.userId === userId && !known.error ? known : read));
  }, []);

  const fetchProfile = useCallback(async (userId: string) => {
    const p = await getProfile(userId);
    setProfile(p);
  }, []);

  // Everything that is kept per caller follows the session, at once: on
  // sign-out the user may close the tab right after the click.
  const follow = useCallback((next: Session | null) => {
    current.current = next;
    setSession(next);
    onSession(next);
    useChat.getState().belongTo(callerKey(next));
  }, []);

  const showSignedOut = useCallback(() => {
    follow(null);
    setAccess(null);
    setProfile(null);
    clearProfileCache();
  }, [follow]);

  // A pasted API key is a caller too: setting, changing or dropping one ends
  // the conversation that was held without it.
  useEffect(
    () =>
      useApiAuth.subscribe((now, was) => {
        if (now.token === was.token) return;
        const chat = useChat.getState();
        chat.newConversation();
        chat.clearContext();
        chat.belongTo(callerKey(current.current));
      }),
    [],
  );

  useEffect(() => {
    let mounted = true;

    // 1. Subscribe FIRST so we never miss a state change.
    const { data: sub } = supabase.auth.onAuthStateChange((_event, next) => {
      if (!mounted) return;
      if (!next?.user) return showSignedOut();
      follow(next);
      // Defer reads out of the auth callback to avoid re-entrant
      // supabase calls.
      setTimeout(() => {
        void fetchRoles(next.user.id);
        void fetchProfile(next.user.id);
      }, 0);
    });

    // 2. Then resolve the existing session.
    supabase.auth.getSession().then(({ data }) => {
      if (!mounted) return;
      follow(data.session);
      if (data.session?.user) {
        void fetchRoles(data.session.user.id);
        void fetchProfile(data.session.user.id);
      }
      setLoading(false);
    });

    return () => {
      mounted = false;
      sub.subscription.unsubscribe();
    };
  }, [fetchRoles, fetchProfile, follow, showSignedOut]);

  const userId = session?.user.id;
  const known = userId !== undefined && access?.userId === userId ? access : null;

  const value = useMemo<AuthContextValue>(
    () => ({
      user: session?.user ?? null,
      session,
      roles: known?.roles ?? [],
      profile,
      loading,
      rolesLoading: loading || (userId !== undefined && known === null),
      rolesError: known?.error ?? null,
      retryRoles: async () => {
        if (userId === undefined) return;
        setAccess(null);
        await fetchRoles(userId);
      },
      hasRole: (role) => known?.roles.includes(role) ?? false,
      signInWithPassword: async (email, password) => {
        const { error } = await supabase.auth.signInWithPassword({ email, password });
        return { error: error ? new Error(error.message) : null };
      },
      signUp: async (email, password) => {
        const { error } = await supabase.auth.signUp({
          email,
          password,
          options: {
            emailRedirectTo:
              typeof window !== "undefined" ? `${window.location.origin}/auth/callback` : undefined,
          },
        });
        return { error: error ? new Error(error.message) : null };
      },
      signInWithGoogle: async (redirectPath = "/") => {
        if (typeof window === "undefined") {
          return { error: new Error("OAuth requires a browser") };
        }
        const redirect_uri = `${window.location.origin}/auth/callback?redirect=${encodeURIComponent(
          redirectPath,
        )}`;
        const result = await lovable.auth.signInWithOAuth("google", { redirect_uri });
        if (result.error) {
          return {
            error: result.error instanceof Error ? result.error : new Error(String(result.error)),
          };
        }
        return { error: null };
      },
      signOut: async () => {
        const token = session?.access_token;
        // An API key set beside the session would outlive it, for the next user too.
        useApiAuth.getState().signOut();
        showSignedOut();
        await endSession(token);
      },
      claimAdmin: async (email) => {
        // Hard rate-limit: 3 attempts/hour per identity, plus the
        // bootstrap-only check on the server side.
        const allowed = await enforceRateLimit(LIMITS.claimAdmin);
        if (!allowed) return false;
        const { data, error } = await supabase.rpc("claim_admin", { _email: email });
        if (error) return false;
        if (data === true && session?.user) {
          await fetchRoles(session.user.id);
          return true;
        }
        return false;
      },
      requestPasswordReset: async (email) => {
        if (typeof window === "undefined") {
          return { error: new Error("Reset requires a browser") };
        }
        const allowed = await enforceRateLimit(LIMITS.passwordReset);
        if (!allowed) {
          return {
            error: new Error("Too many reset requests. Please wait a few minutes and try again."),
          };
        }
        const { error } = await supabase.auth.resetPasswordForEmail(email, {
          redirectTo: `${window.location.origin}/reset-password`,
        });
        return { error: error ? new Error(error.message) : null };
      },
      updatePassword: async (newPassword) => {
        const { error } = await supabase.auth.updateUser({ password: newPassword });
        return { error: error ? new Error(error.message) : null };
      },
      refreshProfile: async () => {
        if (!session?.user) return;
        clearProfileCache();
        await fetchProfile(session.user.id);
      },
    }),
    [session, userId, known, profile, loading, fetchRoles, fetchProfile, showSignedOut],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    // SSR-safe fallback: behave as signed-out, no-op writers.
    return {
      user: null,
      session: null,
      roles: [],
      profile: null,
      loading: false,
      rolesLoading: false,
      rolesError: null,
      retryRoles: async () => {},
      hasRole: () => false,
      signInWithPassword: async () => ({ error: new Error("AuthProvider missing") }),
      signUp: async () => ({ error: new Error("AuthProvider missing") }),
      signInWithGoogle: async () => ({ error: new Error("AuthProvider missing") }),
      signOut: async () => {},
      claimAdmin: async () => false,
      requestPasswordReset: async () => ({ error: new Error("AuthProvider missing") }),
      updatePassword: async () => ({ error: new Error("AuthProvider missing") }),
      refreshProfile: async () => {},
    };
  }
  return ctx;
}
