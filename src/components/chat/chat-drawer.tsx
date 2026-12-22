import { useCallback, useEffect, useRef, useState } from "react";
import { MessageSquare, X, Send, Loader2, Trash2 } from "lucide-react";
import ReactMarkdown from "react-markdown";
import remarkGfm from "remark-gfm";
import { Sheet, SheetContent } from "@/components/ui/sheet";
import { Button } from "@/components/ui/button";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { useAuth } from "@/lib/auth";
import { useChat } from "@/store/ui";
import { sendMessage } from "@/services/assistant";
import { usesApi } from "@/lib/sdk";
import { trackError } from "@/lib/telemetry";
import { SyntheticBadge } from "@/components/qcompass/synthetic-badge";
import { notifyServiceError } from "@/lib/serviceErrors";
import { logToolCall } from "@/lib/audit";
import { decidePermission } from "@/lib/toolRegistry";
import { FEATURES } from "@/config/features";
import { cn } from "@/lib/utils";
import type { ChatMessage } from "@/types/domain";

/**
 * Stable id generator. Prefers `crypto.randomUUID` (available in modern
 * browsers and Node ≥ 19, including the Worker SSR runtime). Falls back
 * to `crypto.getRandomValues` for older Safari, and only as a last
 * resort uses `Math.random` — which is acceptable here because chat
 * message ids are non-security-sensitive client identifiers.
 */
const newId = (): string => {
  if (typeof crypto !== "undefined") {
    if (typeof crypto.randomUUID === "function") return crypto.randomUUID();
    if (typeof crypto.getRandomValues === "function") {
      const bytes = new Uint8Array(16);
      crypto.getRandomValues(bytes);
      return Array.from(bytes, (b) => b.toString(16).padStart(2, "0")).join("");
    }
  }
  return `id-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
};

const NOTHING: ChatMessage[] = [];

/**
 * Minimal assistant drawer.
 *
 * Reads the global `useChat` store so any surface can pin context (the
 * Configurator's "Ask assistant", the visualizer panels' "Pin frame to
 * assistant" context-menu, etc.) and the same drawer renders. Streams
 * fixture responses today; swap `sendMessage` for the live SSE/WebSocket
 * call once `FEATURES.liveBackend` flips.
 */
export function ChatDrawer() {
  const open = useChat((s) => s.open);
  const setOpen = useChat((s) => s.setOpen);
  const stored = useChat((s) => s.messages);
  const draft = useChat((s) => s.draft);
  const setDraft = useChat((s) => s.setDraft);
  const appendMessage = useChat((s) => s.appendMessage);
  const patchLastAssistant = useChat((s) => s.patchLastAssistant);
  const markLastAssistant = useChat((s) => s.markLastAssistant);
  const isStreaming = useChat((s) => s.isStreaming);
  const setStreaming = useChat((s) => s.setStreaming);
  const ensureConversationId = useChat((s) => s.ensureConversationId);
  const selectedModelId = useChat((s) => s.selectedModelId);
  const contextChips = useChat((s) => s.contextChips);
  const removeContext = useChat((s) => s.removeContext);
  const clearContext = useChat((s) => s.clearContext);
  const newConversation = useChat((s) => s.newConversation);

  // A conversation this browser kept is shown once its owner is known to be
  // the one who is here (`belongTo` drops anyone else's).
  const { loading } = useAuth();
  const checking = useChat((s) => s.owner !== null) && loading;
  const messages = checking ? NOTHING : stored;

  const scrollRef = useRef<HTMLDivElement>(null);
  const composerRef = useRef<HTMLTextAreaElement>(null);
  const abortRef = useRef<AbortController | null>(null);
  const [submitting, setSubmitting] = useState(false);

  // Auto-scroll to bottom on new content.
  useEffect(() => {
    if (!scrollRef.current) return;
    scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [messages, isStreaming]);

  // Focus the composer when the drawer opens.
  useEffect(() => {
    if (open) {
      const t = setTimeout(() => composerRef.current?.focus(), 50);
      return () => clearTimeout(t);
    }
  }, [open]);

  /** Stop the answer in progress, if there is one, and free the composer. */
  const stop = useCallback(() => {
    if (!abortRef.current) return;
    abortRef.current.abort();
    abortRef.current = null;
    setStreaming(false);
    setSubmitting(false);
  }, [setStreaming]);

  // Abort any in-flight stream when the drawer closes or unmounts.
  // Without this, a generator started from `sendMessage` keeps yielding
  // (and patching the assistant message) after the user closed the UI.
  useEffect(() => {
    if (!open) stop();
  }, [open, stop]);
  useEffect(() => stop, [stop]);

  const handleSend = async () => {
    const text = draft.trim();
    if (!text || submitting || checking) return;
    setSubmitting(true);
    setStreaming(true);
    const conversationId = ensureConversationId();

    const controller = new AbortController();
    abortRef.current = controller;
    // The conversation can end while it is being answered: "Clear", or its
    // owner has signed out, here or in another tab. The answer ends with it.
    const unwatch = useChat.subscribe((s) => {
      if (s.conversationId !== conversationId && abortRef.current === controller) stop();
    });

    const userMsg: ChatMessage = {
      id: newId(),
      role: "user",
      content: text,
      createdAt: new Date().toISOString(),
    };
    const assistantMsg: ChatMessage = {
      id: newId(),
      role: "assistant",
      content: "",
      createdAt: new Date().toISOString(),
      modelId: selectedModelId,
      // R7: known before the first token. An answer that is cut off keeps it.
      ...(usesApi() ? {} : { synthetic: true }),
    };
    appendMessage(userMsg);
    appendMessage(assistantMsg);
    setDraft("");

    try {
      const stream = sendMessage({
        conversationId,
        messages: [...messages, userMsg],
        modelId: selectedModelId,
        signal: controller.signal,
      });
      let answered = false;
      for await (const evt of stream) {
        if (controller.signal.aborted) break;
        if (evt.type === "token") {
          patchLastAssistant(evt.delta);
        } else if (evt.type === "tool_call") {
          // Audit every assistant tool dispatch and gate by tier.
          // Read tools auto-allow; write tools mark pending_approval (UI
          // confirmation is wired separately); destructive tools are denied
          // unless the caller is admin (resolved server-side).
          if (FEATURES.auditToolCalls) {
            const decision = decidePermission(evt.call.name);
            void logToolCall({
              toolName: evt.call.name,
              conversationId,
              args: evt.call.arguments,
              status: decision.allow
                ? decision.requiresConfirmation
                  ? "pending_approval"
                  : "ok"
                : "denied",
              resultSummary: decision.reason,
            });
          }
        } else if (evt.type === "tool_result") {
          if (FEATURES.auditToolCalls && !evt.result.ok) {
            void logToolCall({
              toolName: `result:${evt.result.id}`,
              conversationId,
              status: "error",
              resultSummary:
                typeof evt.result.output === "string"
                  ? evt.result.output
                  : JSON.stringify(evt.result.output).slice(0, 500),
            });
          }
        } else if (evt.type === "message_complete") {
          answered = true;
          if (evt.message.synthetic) markLastAssistant({ synthetic: true });
        } else if (evt.type === "error") {
          answered = true;
          trackError("chat_error", { message: evt.message, modelId: selectedModelId });
          markLastAssistant({
            error: {
              title:
                evt.code === "UNAVAILABLE"
                  ? "The assistant isn't set up on this server yet."
                  : "The assistant could not finish its answer.",
              message: evt.message,
            },
          });
          break;
        }
      }
      if (!answered && !controller.signal.aborted) {
        markLastAssistant({
          error: {
            title: "The assistant could not finish its answer.",
            message: "The connection closed before the answer was complete.",
          },
        });
      }
    } catch (err) {
      // AbortError is expected when the drawer closes — don't surface it.
      const name = err instanceof Error ? err.name : "";
      if (name === "AbortError") return;
      if (controller.signal.aborted) return;
      const { title, description } = notifyServiceError(err, "assistant", {
        extra: { modelId: selectedModelId },
      });
      markLastAssistant({ error: { title, message: description } });
    } finally {
      unwatch();
      if (abortRef.current === controller) stop();
    }
  };

  const handleKey = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      void handleSend();
    }
  };

  const sendDisabled = submitting || isStreaming || checking || draft.trim().length === 0;

  return (
    <Sheet open={open} onOpenChange={setOpen}>
      <SheetContent side="right" className="flex w-full flex-col gap-0 p-0 sm:max-w-[460px]">
        {/* Header */}
        <div className="flex items-center justify-between border-b px-4 py-3">
          <div className="flex items-center gap-2">
            <MessageSquare className="h-4 w-4 text-primary" aria-hidden="true" />
            <span className="text-sm font-semibold">Assistant</span>
            <Badge variant="outline" className="font-mono text-[10px]">
              {selectedModelId}
            </Badge>
          </div>
          <div className="flex items-center gap-1">
            <Button
              variant="ghost"
              size="sm"
              className="h-7 gap-1 px-2 text-[11px]"
              onClick={() => {
                if (
                  messages.length > 0 &&
                  !confirm("Clear this conversation? This can't be undone.")
                ) {
                  return;
                }
                newConversation();
                clearContext();
              }}
              disabled={messages.length === 0 && contextChips.length === 0}
              aria-label="Clear conversation"
              title="Clear conversation"
            >
              <Trash2 className="h-3 w-3" aria-hidden="true" />
              Clear
            </Button>
          </div>
        </div>

        {/* Context chip strip */}
        {contextChips.length > 0 && (
          <div className="flex flex-wrap gap-1.5 border-b bg-muted/30 px-4 py-2">
            {contextChips.map((chip, i) => (
              <span
                key={`${chip.kind}-${i}`}
                className="inline-flex items-center gap-1 rounded-full border bg-background px-2 py-0.5 font-mono text-[10px] text-muted-foreground"
              >
                <span className="font-medium text-foreground">{chip.kind}</span>
                <span className="max-w-[180px] truncate">{chip.label}</span>
                <button
                  type="button"
                  onClick={() => removeContext(i)}
                  aria-label={`Remove ${chip.kind} context: ${chip.label}`}
                  className="rounded-sm focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring hover:bg-muted"
                >
                  <X className="h-3 w-3" aria-hidden="true" />
                </button>
              </span>
            ))}
          </div>
        )}

        {/* Messages — aria-live so screen readers announce token deltas. */}
        <div
          ref={scrollRef}
          className="flex-1 overflow-y-auto px-4 py-3"
          role="log"
          aria-live="polite"
          aria-relevant="additions text"
          aria-label="Assistant conversation"
        >
          {checking ? (
            <p className="text-center text-xs text-muted-foreground">Checking your session…</p>
          ) : messages.length === 0 ? (
            <EmptyState />
          ) : (
            <div className="space-y-4">
              {messages.map((m) => (
                <MessageBubble key={m.id} message={m} streaming={isStreaming} />
              ))}
            </div>
          )}
        </div>

        {/* Composer */}
        <div className="border-t bg-background p-3">
          <div className="flex items-end gap-2">
            <Textarea
              ref={composerRef}
              value={draft}
              onChange={(e) => setDraft(e.target.value)}
              onKeyDown={handleKey}
              placeholder="Ask about a run, request a comparison, suggest parameters…"
              rows={2}
              className="min-h-[44px] resize-none text-sm"
              disabled={submitting || isStreaming}
              aria-label="Message the assistant"
            />
            <Button
              type="button"
              size="icon"
              onClick={() => void handleSend()}
              disabled={sendDisabled}
              aria-disabled={sendDisabled}
              aria-label={isStreaming ? "Sending…" : "Send message"}
            >
              {submitting || isStreaming ? (
                <Loader2 className="h-4 w-4 animate-spin" aria-hidden="true" />
              ) : (
                <Send className="h-4 w-4" aria-hidden="true" />
              )}
            </Button>
          </div>
          <p className="mt-1.5 text-[10px] text-muted-foreground">
            Enter to send · Shift+Enter for newline ·{" "}
            {usesApi() ? "Live backend" : "Fixture mode (no live backend)"}
          </p>
        </div>
      </SheetContent>
    </Sheet>
  );
}

function EmptyState() {
  return (
    <div className="flex h-full flex-col items-center justify-center text-center text-xs text-muted-foreground">
      <MessageSquare className="mb-3 h-8 w-8 opacity-30" aria-hidden="true" />
      <p>No conversation yet.</p>
      <p className="mt-1 max-w-[280px]">
        Try "Compare these runs", "Summarise the audit", or "Suggest parameters for a stronger SGWB
        peak."
      </p>
    </div>
  );
}

function MessageBubble({ message, streaming }: { message: ChatMessage; streaming: boolean }) {
  const isUser = message.role === "user";
  const isEmpty = message.content.length === 0;
  return (
    <div className={cn("flex flex-col", isUser ? "items-end" : "items-start")}>
      <div
        className={cn(
          "max-w-[90%] rounded-md px-3 py-2 text-sm",
          isUser ? "bg-primary text-primary-foreground" : "bg-muted text-foreground",
        )}
      >
        {isEmpty && streaming ? (
          <span className="inline-flex items-center gap-1.5 text-xs text-muted-foreground">
            <Loader2 className="h-3 w-3 animate-spin" aria-hidden="true" />
            thinking…
          </span>
        ) : (
          <div className="prose prose-sm dark:prose-invert max-w-none [&>p]:my-1 [&>pre]:my-2">
            <ReactMarkdown remarkPlugins={[remarkGfm]}>{message.content}</ReactMarkdown>
          </div>
        )}
        {message.error && (
          <div role="alert" data-testid="chat-error" className="text-xs">
            <p className="font-medium text-destructive">{message.error.title}</p>
            <p className="mt-0.5 break-words text-muted-foreground">{message.error.message}</p>
          </div>
        )}
      </div>
      {message.synthetic && <SyntheticBadge className="mt-1" />}
      <span className="mt-0.5 px-1 font-mono text-[10px] text-muted-foreground">
        {message.role}
        {message.modelId ? ` · ${message.modelId}` : ""}
      </span>
    </div>
  );
}
