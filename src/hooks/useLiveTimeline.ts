import { useEffect, useRef, useState } from "react";
import { useServiceIdentity } from "@/hooks/use-service-data";
import { LiveTimeline } from "@/lib/visualizer/liveTimeline";
import { trackError } from "@/lib/telemetry";
import { ensureBaked } from "@/services/visualizer";
import { openVisualizationSocket } from "@/services/visualizerStream";
import { useVisualizerStore } from "@/store/visualizer";
import type { BakedVisualizationTimeline } from "@/types/visualizer";

/**
 * The page redraws at most this often, however fast frames come, and leaves this many
 * times the last redraw's duration to everything else: on a machine without a GPU one
 * redraw takes a few hundred milliseconds, and messages wait while it runs.
 */
const REDRAW_MS = 200;
const REST = 5;
/** A stream that broke is opened again after 1 s, 2 s, 4 s, … up to this. */
const RETRY_MAX_MS = 10_000;

export interface LiveView {
  timeline: BakedVisualizationTimeline | null;
  status: "connecting" | "streaming" | "complete" | "error";
  framesReceived: number;
  /** Frames this page never got, because it or its connection was too slow. */
  framesDropped: number;
  /** The place of the newest frame with modes. */
  newest: number | null;
}

const START: LiveView = {
  timeline: null,
  status: "connecting",
  framesReceived: 0,
  framesDropped: 0,
  newest: null,
};

/**
 * Follow a run while it is computed; `null` while `watching` is false. While `following`
 * the transport is kept at the newest frame that has modes. `onEnd` is
 * called when the run's stream says that it is over: its timeline is baked by then, or
 * there is a reason why not. A stream that breaks before that is opened again.
 */
export function useLiveTimeline(
  runId: string,
  watching: boolean,
  following: boolean,
  onEnd: () => void,
): LiveView | null {
  const [view, setView] = useState<LiveView>(START);
  const [broken, setBroken] = useState(0);
  const { ready, key } = useServiceIdentity();
  const open = watching && ready;
  const follows = useRef(following);
  follows.current = following;
  /** When the redraw under way was asked for, and how long the last one took. */
  const asked = useRef<number | null>(null);
  const cost = useRef(0);
  useEffect(() => {
    if (asked.current === null) return;
    cost.current = performance.now() - asked.current;
    asked.current = null;
  }, [view]);

  useEffect(() => {
    if (!open) return;
    const live = new LiveTimeline(runId);
    const socket = openVisualizationSocket("cosmology", runId);
    let changed = false;
    let timer: ReturnType<typeof setTimeout> | null = null;
    let stopped = false;
    let retry: ReturnType<typeof setTimeout> | null = null;

    const redraw = (status: LiveView["status"]) => {
      timer = null;
      if (stopped) return;
      const timeline = changed ? live.timeline() : null;
      changed = false;
      asked.current = performance.now();
      // With the new timeline, not after it: one render of the panels instead of two.
      if (follows.current && live.newest !== null) useVisualizerStore.getState().seek(live.newest);
      setView((prev) => ({
        timeline: timeline ? ensureBaked(timeline) : prev.timeline,
        status,
        framesReceived: live.received,
        framesDropped: socket.dropped(),
        newest: live.newest,
      }));
    };

    void (async () => {
      let status: LiveView["status"] = "error";
      try {
        for await (const message of socket.messages) {
          if (message.type === "end") status = "complete";
          changed = live.apply(message) || changed;
          if (changed)
            timer ??= setTimeout(
              () => redraw("streaming"),
              Math.max(REDRAW_MS, REST * cost.current),
            );
        }
      } catch (err) {
        trackError("service_error", {
          scope: "viz_stream",
          runId,
          message: err instanceof Error ? err.message : String(err),
        });
      }
      if (timer) clearTimeout(timer);
      redraw(status);
      if (stopped) return;
      if (status === "complete") onEnd();
      else
        retry = setTimeout(
          () => setBroken((n) => n + 1),
          Math.min(RETRY_MAX_MS, 1000 * 2 ** Math.min(broken, 4)),
        );
    })();
    return () => {
      stopped = true;
      if (timer) clearTimeout(timer);
      if (retry) clearTimeout(retry);
      socket.close();
    };
    // `onEnd` is stable in its caller.
  }, [open, runId, key, broken, onEnd]);
  // Another run starts from nothing; a stream opened again keeps what is shown.
  useEffect(() => {
    setView(START);
    setBroken(0);
  }, [runId, key]);

  return watching ? view : null;
}
