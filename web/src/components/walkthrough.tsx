import { useNavigate, useRouterState } from "@tanstack/react-router";
import {
  ChevronLeft,
  ChevronRight,
  Pause,
  Play,
  RotateCcw,
  X,
} from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button } from "@/components/ui";
import { SCENES, useWalkthrough, walkthrough } from "@/lib/walkthrough";
import { useShop } from "@/shop";

const PAD = 8;
const TICK_MS = 100;

/** The first copy of the element that is actually on screen (the bell exists twice: phone header and side menu). */
function findTarget(name: string): HTMLElement | null {
  for (const el of document.querySelectorAll<HTMLElement>(
    `[data-tour="${name}"]`,
  )) {
    const r = el.getBoundingClientRect();
    // a phone's closed menu is laid out but slid off screen: not a target
    const visible = r.right > 0 && r.left < window.innerWidth;
    if (r.width > 0 && r.height > 0 && visible) return el;
  }
  return null;
}

/**
 * An interactive "video" played on the real screens: each scene opens the page, lights up the part that matters
 * and says what to do. The screens stay usable underneath; pause, step, or jump to any chapter.
 */
export function WalkthroughPlayer() {
  const { open, index, playing } = useWalkthrough();
  const { t } = useTranslation();
  const shop = useShop();
  const navigate = useNavigate();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const scenes = useMemo(
    () => SCENES.filter((s) => !s.permission || shop.can(s.permission)),
    [shop],
  );
  const scene = scenes[Math.min(index, scenes.length - 1)];
  const [elapsed, setElapsed] = useState(0);
  const [rect, setRect] = useState<DOMRect | null>(null);
  const cardRef = useRef<HTMLDivElement>(null);

  // a new scene: open its page and restart its clock
  useEffect(() => {
    walkthrough.focus(open && scene ? scene.target : null);
    setElapsed(0);
    setRect(null);
    if (open && scene && pathname !== scene.to) void navigate({ to: scene.to });
    // the page is opened once per scene, not each time the person navigates elsewhere
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, scene?.id]);

  // follow the lit-up element while the page loads, scrolls or resizes
  useEffect(() => {
    if (!open || !scene || pathname !== scene.to) return;
    let frame = 0;
    let scrolled = false;
    const measure = () => {
      const el = findTarget(scene.target);
      if (el && !scrolled) {
        scrolled = true;
        el.scrollIntoView({ block: "center", behavior: "smooth" });
      }
      setRect(el ? el.getBoundingClientRect() : null);
    };
    const loop = () => {
      measure();
      frame = window.setTimeout(loop, 250);
    };
    loop();
    window.addEventListener("resize", measure);
    window.addEventListener("scroll", measure, true);
    return () => {
      clearTimeout(frame);
      window.removeEventListener("resize", measure);
      window.removeEventListener("scroll", measure, true);
    };
  }, [open, scene, pathname]);

  // the clock: runs only while playing and once the page is shown
  useEffect(() => {
    if (!open || !playing || !scene || pathname !== scene.to) return;
    const id = window.setInterval(() => {
      setElapsed((e) => e + TICK_MS / 1000);
    }, TICK_MS);
    return () => clearInterval(id);
  }, [open, playing, scene, pathname]);

  const last = index >= scenes.length - 1;
  useEffect(() => {
    if (!open || !scene || elapsed < scene.seconds) return;
    if (last) walkthrough.play(false);
    else walkthrough.go(index + 1);
  }, [elapsed, open, scene, last, index]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") walkthrough.close();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [open]);

  if (!open || !scene) return null;
  const finished = last && !playing && elapsed >= scene.seconds;
  // keep the caption off the lit-up element: it goes to the other half of the screen
  const onLowerHalf =
    !!rect && rect.top + rect.height / 2 > window.innerHeight / 2;
  const hole = rect && {
    top: rect.top - PAD,
    left: rect.left - PAD,
    width: rect.width + PAD * 2,
    height: rect.height + PAD * 2,
  };

  return (
    <div className="no-print pointer-events-none fixed inset-0 z-[60]">
      {hole ? (
        <div
          aria-hidden
          className="absolute rounded-xl ring-2 ring-brand transition-all duration-300"
          style={{ ...hole, boxShadow: "0 0 0 9999px rgb(0 0 0 / 0.45)" }}
        />
      ) : (
        <div aria-hidden className="absolute inset-0 bg-black/40" />
      )}
      <div
        ref={cardRef}
        role="region"
        aria-label={t("walkthrough.title")}
        className={`pointer-events-auto absolute inset-x-3 mx-auto w-full max-w-xl rounded-xl border border-line bg-surface p-4 shadow-xl ${onLowerHalf ? "top-3 sm:top-6" : "bottom-3 sm:bottom-6"}`}
      >
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <p className="text-xs font-medium uppercase tracking-wide text-muted">
              {t("walkthrough.chapter", {
                n: index + 1,
                total: scenes.length,
              })}
            </p>
            <h2 className="font-semibold">
              {t(`walkthrough.scenes.${scene.id}.title`)}
            </h2>
          </div>
          <button
            type="button"
            onClick={walkthrough.close}
            aria-label={t("walkthrough.close")}
            title={t("walkthrough.close")}
            className="rounded-md p-1 text-muted hover:bg-brand-soft"
          >
            <X className="size-4" aria-hidden />
          </button>
        </div>
        <p className="mt-1 text-sm text-muted" aria-live="polite">
          {t(`walkthrough.scenes.${scene.id}.text`)}
        </p>
        <ol className="mt-3 flex gap-1" aria-label={t("walkthrough.chapters")}>
          {scenes.map((s, i) => (
            <li key={s.id} className="flex-1">
              <button
                type="button"
                onClick={() => walkthrough.go(i)}
                aria-label={t(`walkthrough.scenes.${s.id}.title`)}
                aria-current={i === index}
                title={t(`walkthrough.scenes.${s.id}.title`)}
                className="block h-2 w-full overflow-hidden rounded-full bg-line"
              >
                <span
                  className="block h-full bg-brand transition-[width] duration-100"
                  style={{
                    width: `${i < index ? 100 : i === index ? Math.min(100, (elapsed / s.seconds) * 100) : 0}%`,
                  }}
                />
              </button>
            </li>
          ))}
        </ol>
        <div className="mt-3 flex items-center justify-between gap-2">
          <div className="flex items-center gap-1">
            <Button
              size="sm"
              variant="secondary"
              onClick={() => walkthrough.go(Math.max(0, index - 1))}
              disabled={index === 0}
              aria-label={t("walkthrough.prev")}
            >
              <ChevronLeft className="size-4" aria-hidden />
            </Button>
            {finished ? (
              <Button size="sm" onClick={walkthrough.start}>
                <RotateCcw className="size-4" aria-hidden />
                {t("walkthrough.replay")}
              </Button>
            ) : (
              <Button
                size="sm"
                onClick={() => walkthrough.play(!playing)}
                aria-label={t(
                  playing ? "walkthrough.pause" : "walkthrough.play",
                )}
              >
                {playing ? (
                  <Pause className="size-4" aria-hidden />
                ) : (
                  <Play className="size-4" aria-hidden />
                )}
                {t(playing ? "walkthrough.pause" : "walkthrough.play")}
              </Button>
            )}
            <Button
              size="sm"
              variant="secondary"
              onClick={() =>
                walkthrough.go(Math.min(scenes.length - 1, index + 1))
              }
              disabled={last}
              aria-label={t("walkthrough.next")}
            >
              <ChevronRight className="size-4" aria-hidden />
            </Button>
          </div>
          <Button size="sm" variant="secondary" onClick={walkthrough.close}>
            {t(finished ? "walkthrough.done" : "walkthrough.skip")}
          </Button>
        </div>
      </div>
    </div>
  );
}
