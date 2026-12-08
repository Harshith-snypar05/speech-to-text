"use client";
import { Smartphone } from "lucide-react";
import { useParams } from "next/navigation";
import { useCallback, useEffect, useRef, useState } from "react";
import { Logo, ThemeToggle } from "@/components/brand";
import { Card, Copyright, Notice, Spinner } from "@/components/ui";
import { api, ApiError } from "@/lib/api";
import { config } from "@/lib/config";
import { LiveTranscriptParser } from "@/lib/transcript-parser";
import type { SharedView } from "@/lib/types";
import { cn } from "@/lib/utils";

// A single ordered item in the transcript so a reported gap in speech (an "unclear" event) can be
// interleaved at its correct chronological position alongside finals, without a second parallel array.
type TranscriptItem = { kind: "final"; text: string } | { kind: "unclear" };

// How far (px) a scroll has to move before it counts as a direction change -- avoids
// the header flickering open/closed on sub-pixel scroll jitter.
const SCROLL_HIDE_THRESHOLD = 6;

function resolveViewerWsUrl(): string {
  if (config.wsUrl) return config.wsUrl;
  if (typeof window === "undefined") return "";
  const scheme = window.location.protocol === "https:" ? "wss" : "ws";
  return `${scheme}://${window.location.host}`;
}

/** Public, read-only transcript. No sign-in; viewers connect to the relay for live transcription. */
export default function SharedPage() {
  const { token } = useParams<{ token: string }>();
  const [v, setV] = useState<SharedView | null>(null);
  const [items, setItems] = useState<TranscriptItem[]>([]);
  const [partial, setPartial] = useState("");
  const [isLive, setIsLive] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  const scroller = useRef<HTMLDivElement>(null);
  const wsRef = useRef<WebSocket | null>(null);
  const isLiveRef = useRef(false);
  isLiveRef.current = isLive;

  // Instagram-Explore-style header: slides away on scroll down, back on scroll up (or at the top).
  const [headerHidden, setHeaderHidden] = useState(false);
  const lastScrollTop = useRef(0);
  const onScroll = useCallback(() => {
    const top = scroller.current?.scrollTop ?? 0;
    const delta = top - lastScrollTop.current;
    if (top <= SCROLL_HIDE_THRESHOLD) setHeaderHidden(false);
    else if (delta > SCROLL_HIDE_THRESHOLD) setHeaderHidden(true);
    else if (delta < -SCROLL_HIDE_THRESHOLD) setHeaderHidden(false);
    lastScrollTop.current = top;
  }, []);

  // Auto-scroll the inner transcript box whenever finals or partial change
  useEffect(() => {
    scroller.current?.scrollTo({ top: 1e9, behavior: "smooth" });
  }, [items, partial]);

  // Load session metadata from the API
  useEffect(() => {
    let stop = false;
    let pollTimer: ReturnType<typeof setTimeout>;

    async function loadMeta() {
      try {
        const r = await api.shared(token);
        if (stop) return;
        setV(r);
        setIsLive(r.live);
        setErr(null);

        // If no WebSocket connected yet, seed finals from API
        if (!wsRef.current) {
          setItems((r.transcript || []).map((text) => ({ kind: "final", text })));
        }

        // If session is still live, poll periodically as a backup
        if (r.live) {
          pollTimer = setTimeout(loadMeta, 5000);
        }
      } catch (e) {
        if (stop) return;
        if (e instanceof ApiError && e.status === 404) {
          setErr("This link is not available. The owner may have stopped sharing it.");
          return;
        }
        setErr("Connection problem. Retrying…");
        pollTimer = setTimeout(loadMeta, 4000);
      }
    }

    void loadMeta();
    return () => {
      stop = true;
      clearTimeout(pollTimer);
    };
  }, [token]);

  // Connect to the WebSocket relay for real-time live transcription
  useEffect(() => {
    const sessionId = v?.session_id;
    if (!sessionId || !isLive) return;

    let cancelled = false;
    let retryTimer: ReturnType<typeof setTimeout>;
    const parser = new LiveTranscriptParser();

    function connectWs() {
      if (cancelled || !sessionId) return;
      try {
        const wsBase = resolveViewerWsUrl();
        if (!wsBase) return;
        const u = new URL(wsBase, window.location.href);
        u.searchParams.set("role", "viewer");
        u.searchParams.set("session", sessionId);

        const ws = new WebSocket(u.toString());
        wsRef.current = ws;

        ws.onopen = () => {
          if (cancelled) {
            ws.close();
            return;
          }
          // The relay replays all historical events (finals + unclear gaps) upon connection, including on a
          // reconnect to the same session; reset here, right before that replay can arrive, to prevent duplicates.
          parser.reset();
          setItems([]);
          setPartial("");
        };

        ws.onmessage = (ev) => {
          if (typeof ev.data !== "string") return;
          parser.parse(ev.data, {
            onFinal: (t) => {
              setPartial("");
              setItems((prev) => [...prev, { kind: "final", text: t }]);
            },
            onPartial: (t) => {
              setPartial(t);
            },
            onRefine: (o, r) => {
              setItems((prev) => {
                const i = prev.map((it) => it.kind === "final" && it.text === o).lastIndexOf(true);
                return i < 0 ? prev : prev.map((it, k) => (k === i ? { kind: "final", text: r } : it));
              });
            },
            onUnclear: () => {
              setItems((prev) => [...prev, { kind: "unclear" }]);
            },
            onEnded: () => {
              setIsLive(false);
              setPartial("");
            },
          });
        };

        ws.onclose = () => {
          wsRef.current = null;
          // Reconnect if session is still reported as live
          if (!cancelled && isLiveRef.current) {
            retryTimer = setTimeout(connectWs, 2000);
          }
        };

        ws.onerror = () => {
          try {
            ws.close();
          } catch {
            /* ignore */
          }
        };
      } catch {
        if (!cancelled && isLiveRef.current) {
          retryTimer = setTimeout(connectWs, 3000);
        }
      }
    }

    connectWs();

    return () => {
      cancelled = true;
      clearTimeout(retryTimer);
      if (wsRef.current) {
        try {
          wsRef.current.close(1000);
        } catch {
          /* ignore */
        }
        wsRef.current = null;
      }
    };
  }, [v?.session_id, isLive]);

  const statusBadge = v && (isLive ? (
    <span className="flex items-center gap-1.5 text-xs font-medium text-success">
      <span className="size-1.5 animate-pulse rounded-full bg-current" /> Live
    </span>
  ) : (
    <span className="text-xs font-medium text-ink-3">Ended</span>
  ));

  return (
    <div className="flex h-dvh max-h-dvh w-full flex-col overflow-hidden px-4 py-3 sm:py-4">
      {!v && (
        <header className="flex-shrink-0 mb-3 flex items-center justify-between">
          <Logo className="h-7 w-auto sm:h-8" />
          <ThemeToggle />
        </header>
      )}

      {err && (
        <div className="flex-shrink-0 mb-3">
          <Notice tone={v ? "warning" : "error"} title={err} />
        </div>
      )}

      {!v && !err && (
        <div className="flex flex-1 items-center justify-center">
          <Spinner />
        </div>
      )}

      {v && (
        <main className="relative flex flex-1 min-h-0 flex-col gap-3">
          {/* Instagram-Explore-style floating header: overlays the transcript and slides away on
              scroll down, back on scroll up, instead of taking up permanent space above it. No
              background fill -- a solid/gradient fill here reads as a separate boxed layer
              sitting on top of the page instead of being part of it. */}
          <header
            className={cn(
              "absolute inset-x-0 top-0 z-20 flex items-center justify-between px-1 pb-4 pt-1 transition-transform duration-300 ease-out sm:px-2",
              headerHidden && "-translate-y-full",
            )}
          >
            <Logo className="h-7 w-auto sm:h-8" />
            <div className="flex items-center gap-2">
              {statusBadge}
              <ThemeToggle />
            </div>
          </header>

          {/* No title, no boxed card -- the transcript is the page, dynamically filling whatever
              screen size it's viewed on. */}
          <div
            ref={scroller}
            onScroll={onScroll}
            className="no-scrollbar flex-1 min-h-0 overflow-y-auto px-1 pt-12 sm:px-2 sm:pt-14"
            aria-live="polite"
          >
            {items.length === 0 && !partial ? (
              <p className="text-sm text-ink-3">
                {isLive ? "Waiting for speech… text appears here as the speaker talks." : "Nothing was transcribed in this session."}
              </p>
            ) : (
              <>
                {items.map((it, i) =>
                  it.kind === "final" ? (
                    <p key={i} className="mb-3 text-lg leading-relaxed text-ink sm:text-xl">
                      {it.text}
                    </p>
                  ) : (
                    <p key={i} className="mb-3 text-lg italic leading-relaxed text-ink-3 sm:text-xl">
                      Audio unclear — part of the speech wasn&apos;t transcribed.
                    </p>
                  ),
                )}
                {partial && (
                  <p className="italic text-lg leading-relaxed text-ink-3 sm:text-xl" data-testid="partial">
                    {partial}
                  </p>
                )}
              </>
            )}
          </div>

          <Card className="flex-shrink-0 flex flex-wrap items-center justify-between gap-2 bg-lavender/50 px-3.5 py-2 sm:px-4 sm:py-2.5">
            <div className="flex items-center gap-2.5 text-xs sm:text-sm">
              <Smartphone className="size-4 sm:size-5 text-primary flex-shrink-0" />
              <span>Read this on your phone with the ScriptLiv app.</span>
            </div>
            <div className="flex gap-2 text-xs sm:text-sm font-medium">
              <a href={v.app_links.deep_link} className="rounded-full border border-primary px-3 py-1 text-primary">
                Open in app
              </a>
              {v.app_links.android_store && (
                <a href={v.app_links.android_store} className="rounded-full border border-line px-3 py-1">
                  Google Play
                </a>
              )}
              {v.app_links.ios_store && (
                <a href={v.app_links.ios_store} className="rounded-full border border-line px-3 py-1">
                  App Store
                </a>
              )}
            </div>
          </Card>
        </main>
      )}

      <Copyright className="flex-shrink-0 mt-2 text-center text-xs" />
    </div>
  );
}
