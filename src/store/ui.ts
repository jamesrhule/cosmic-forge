import { create } from "zustand";
import { createJSONStorage, persist } from "zustand/middleware";
import { DATA_SOURCE } from "@/config/features";
import type { ChatMessage, ModelDescriptor, RunConfig, RunResult } from "@/types/domain";

/* ─────────────────────────── Theme ─────────────────────────── */

type Theme = "light" | "dark";

interface ThemeState {
  theme: Theme;
  setTheme: (t: Theme) => void;
  toggle: () => void;
}

/**
 * Initial theme. On first load (no persisted value) we honour the OS-level
 * `prefers-color-scheme` so users with a dark-mode system preference don't
 * get a flash of the light theme.
 */
function defaultTheme(): Theme {
  if (typeof window === "undefined") return "light";
  if (typeof window.matchMedia !== "function") return "light";
  return window.matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

export const useTheme = create<ThemeState>()(
  persist(
    (set, get) => ({
      theme: defaultTheme(),
      setTheme: (theme) => {
        set({ theme });
        applyTheme(theme);
      },
      toggle: () => {
        const next: Theme = get().theme === "light" ? "dark" : "light";
        set({ theme: next });
        applyTheme(next);
      },
    }),
    { name: "ucgle-theme" },
  ),
);

function applyTheme(theme: Theme) {
  if (typeof document === "undefined") return;
  const root = document.documentElement;
  root.classList.toggle("dark", theme === "dark");
}

/* ─────────────────────────── Chat drawer ─────────────────────────── */

export type AssistantContextChip =
  | { kind: "config"; label: string; config: RunConfig }
  | { kind: "run"; label: string; runId: string }
  | { kind: "runs"; label: string; runIds: string[] }
  | { kind: "benchmark"; label: string; benchmarkId: string }
  | { kind: "selection"; label: string; selection: string }
  | {
      kind: "visualizer_frame";
      label: string;
      runId: string;
      frameIndex: number;
      tau: number;
    }
  | {
      kind: "visualizer_comparison";
      label: string;
      runIdA: string;
      runIdB: string;
      frameIndex: number;
    };

/**
 * One conversation, and whose it is. It belongs to the caller who had it (a
 * signed-in user, a pasted API key, or a visitor who is signed out) and ends
 * when that caller goes: `belongTo`, which `AuthProvider` calls with every
 * session it learns of. Nothing of it is left for whoever uses the browser
 * next, on the screen, in storage or in what is sent to the model.
 */
interface ChatState {
  /** `callerKey` of its caller (`@/lib/tenantSession`); null until one is known. */
  owner: string | null;
  /** This is who calls now. Another caller's conversation ends. */
  belongTo: (owner: string) => void;
  open: boolean;
  width: number;
  unread: number;
  contextChips: AssistantContextChip[];
  /** Empty until first use; call `ensureConversationId()` before sending. */
  conversationId: string;
  ensureConversationId: () => string;
  messages: ChatMessage[];
  selectedModelId: string;
  draft: string;
  isStreaming: boolean;
  /* model manager */
  modelManagerOpen: boolean;
  setOpen: (open: boolean) => void;
  toggle: () => void;
  setWidth: (w: number) => void;
  addContext: (chip: AssistantContextChip) => void;
  removeContext: (index: number) => void;
  clearContext: () => void;
  newConversation: () => void;
  appendMessage: (m: ChatMessage) => void;
  patchLastAssistant: (delta: string) => void;
  /** Mark the answer in progress as failed, or as a scripted demo. */
  markLastAssistant: (mark: Pick<ChatMessage, "error" | "synthetic">) => void;
  setSelectedModel: (id: string) => void;
  setDraft: (s: string) => void;
  setStreaming: (b: boolean) => void;
  bumpUnread: () => void;
  clearUnread: () => void;
  openModelManager: () => void;
  closeModelManager: () => void;
}

const newId = () =>
  typeof crypto !== "undefined" && "randomUUID" in crypto
    ? crypto.randomUUID()
    : Math.random().toString(36).slice(2);

/**
 * With the compute API, a hosted model: the local ones need a runtime that no
 * deployed image has. A fixture build answers from transcripts whatever it is.
 */
export const DEFAULT_MODEL_ID =
  DATA_SOURCE === "api" ? "claude-sonnet-4-6" : "llama-3.1-8b-instruct-q4";

/** A conversation nobody has started. Its id is made by `ensureConversationId`. */
const NO_CONVERSATION = {
  conversationId: "",
  messages: [],
  draft: "",
  contextChips: [],
  unread: 0,
  isStreaming: false,
} satisfies Partial<ChatState>;

/** `messages` with the last assistant message replaced by `change(it)`. */
function changeLastAssistant(
  messages: ChatMessage[],
  change: (m: ChatMessage) => ChatMessage,
): ChatMessage[] {
  const at = messages.map((m) => m.role).lastIndexOf("assistant");
  return messages.map((m, i) => (i === at ? change(m) : m));
}

/** SSR-safe storage stub used when `window.localStorage` is unavailable. */
const noopStorage: Storage = {
  length: 0,
  clear: () => {},
  getItem: () => null,
  key: () => null,
  removeItem: () => {},
  setItem: () => {},
};

export const useChat = create<ChatState>()(
  persist(
    (set, get) => ({
      owner: null,
      open: false,
      width: 450,
      // No conversation id: Cloudflare Workers forbid random values at module
      // scope, and this store is created when the module loads during SSR.
      ...NO_CONVERSATION,
      selectedModelId: DEFAULT_MODEL_ID,
      modelManagerOpen: false,

      belongTo: (owner) => {
        const was = get().owner;
        if (was === owner) return;
        // With no owner yet, what is there was typed on this page just now.
        set(was === null ? { owner } : { owner, ...NO_CONVERSATION });
      },
      setOpen: (open) => {
        set({ open });
        if (open) set({ unread: 0 });
      },
      toggle: () => {
        const open = !get().open;
        set({ open, unread: open ? 0 : get().unread });
      },
      setWidth: (w) => set({ width: Math.min(720, Math.max(360, w)) }),
      addContext: (chip) =>
        set((s) => ({
          contextChips: [...s.contextChips.filter((c) => c.kind !== chip.kind), chip],
        })),
      removeContext: (index) =>
        set((s) => ({ contextChips: s.contextChips.filter((_, i) => i !== index) })),
      clearContext: () => set({ contextChips: [] }),
      ensureConversationId: () => {
        const current = get().conversationId;
        if (current) return current;
        const id = newId();
        set({ conversationId: id });
        return id;
      },
      newConversation: () =>
        set({
          conversationId: newId(),
          messages: [],
          draft: "",
          isStreaming: false,
        }),
      appendMessage: (m) => set((s) => ({ messages: [...s.messages, m] })),
      patchLastAssistant: (delta) =>
        set((s) => ({
          messages: changeLastAssistant(s.messages, (m) => ({ ...m, content: m.content + delta })),
        })),
      markLastAssistant: (mark) =>
        set((s) => ({ messages: changeLastAssistant(s.messages, (m) => ({ ...m, ...mark })) })),
      setSelectedModel: (id) => set({ selectedModelId: id }),
      setDraft: (s) => set({ draft: s }),
      setStreaming: (b) => set({ isStreaming: b }),
      bumpUnread: () => set((s) => ({ unread: s.open ? 0 : s.unread + 1 })),
      clearUnread: () => set({ unread: 0 }),
      openModelManager: () => set({ modelManagerOpen: true }),
      closeModelManager: () => set({ modelManagerOpen: false }),
    }),
    {
      name: "ucgle-chat",
      // Skip persistence on the SSR pass — `localStorage` is undefined in
      // the Worker runtime and the store would otherwise write stub values.
      storage: createJSONStorage(() =>
        typeof window === "undefined" ? noopStorage : window.localStorage,
      ),
      // Persist only the long-lived conversation state, with its owner. Flags
      // (`open`, `isStreaming`, `unread`, drafts, context chips, model
      // manager) reset on reload — they don't make sense after a refresh.
      // Nothing is stored before the owner is known: it could not be told later.
      partialize: (s) => ({
        owner: s.owner,
        conversationId: s.owner === null ? "" : s.conversationId,
        messages: s.owner === null ? [] : s.messages,
        selectedModelId: s.selectedModelId,
      }),
      // v3: a stored conversation says whose it is, and each scripted answer in
      // it says that it is one. In v1 and v2 neither could be told afterwards,
      // so those conversations are dropped, not guessed at. (v2: v1 stored the
      // llama id every build then started with; there has been no way to choose
      // a model, so nothing a user picked is lost.)
      version: 3,
      migrate: () => ({
        owner: null,
        conversationId: "",
        messages: [],
        selectedModelId: DEFAULT_MODEL_ID,
      }),
    },
  ),
);

/* ─────────────────────────── Run selection (Control view) ─────────────────────────── */

interface RunSelectionState {
  selectedIds: string[];
  toggle: (id: string) => void;
  set: (ids: string[]) => void;
  clear: () => void;
}

export const useRunSelection = create<RunSelectionState>()((set, get) => ({
  selectedIds: [],
  toggle: (id) => {
    const cur = get().selectedIds;
    set({
      selectedIds: cur.includes(id) ? cur.filter((x) => x !== id) : [...cur, id],
    });
  },
  set: (ids) => set({ selectedIds: ids }),
  clear: () => set({ selectedIds: [] }),
}));

/* ─────────────────────────── Loaded runs counter (footer) ─────────────────────────── */

interface MetaState {
  loadedRunCount: number;
  setLoadedRunCount: (n: number) => void;
  buildSha: string;
  installedDefaultModel: ModelDescriptor | null;
  setInstalledDefault: (m: ModelDescriptor | null) => void;
}

export const useMeta = create<MetaState>()((set) => ({
  loadedRunCount: 0,
  setLoadedRunCount: (n) => set({ loadedRunCount: n }),
  buildSha: "static-shell-2025.04",
  installedDefaultModel: null,
  setInstalledDefault: (m) => set({ installedDefaultModel: m }),
}));

/* ─────────────────────────── Command palette ─────────────────────────── */

interface CommandPaletteState {
  open: boolean;
  setOpen: (b: boolean) => void;
  toggle: () => void;
}

export const useCommandPalette = create<CommandPaletteState>()((set, get) => ({
  open: false,
  setOpen: (open) => set({ open }),
  toggle: () => set({ open: !get().open }),
}));
