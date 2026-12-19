import { Award, Bot, CalendarCheck, Check, ChevronDown, ChevronLeft, ChevronRight, MousePointerClick, Cloud, Code2, Database, Layers, Network as NetworkIcon, Sparkles, FileCode2, Globe, Mail, MapPin, Workflow } from "lucide-react";
import { type ReactNode, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { config } from "@/config";
import { LANGUAGES } from "@/i18n";
import { cn } from "@/lib/utils";

const LINKEDIN = "https://www.linkedin.com/in/angesohone";
const SERVICES = [
  { key: "agents", icon: Bot },
  { key: "scraping", icon: FileCode2 },
  { key: "pipelines", icon: Workflow },
  { key: "web", icon: Globe },
] as const;
const FACTS = ["years", "crawlers", "spiders"] as const;
const CERTS = ["cca", "fastapi", "terraform", "pytest", "ml"] as const;
const SKILLS = {
  languages: ["Python", "SQL", "C# / .NET", "TypeScript", "IronPython"],
  frameworks: ["FastAPI", "Google ADK", "Scrapy", "Selenium", "Playwright", "Pytest", "React"],
  data: ["Airflow", "PostgreSQL", "SQLAlchemy", "SQLModel", "Redis", "Elasticsearch"],
  cloud: ["AWS", "Azure DevOps", "Docker", "Kubernetes", "GitHub Actions", "OpenTelemetry", "SonarQube"],
  architecture: ["REST", "Microservices", "Pydantic", "MCP", "SignalR", "Open Banking (PSD2)"],
  ai: ["Claude", "Claude Code", "Multi-agents", "Agents LLM", "RAG", "Intent detection"],
} as const;
const JOBS = [
  { key: "lexis", org: "LexisNexis", stack: "Python · Google ADK · MCP · .NET · SignalR · React · Azure DevOps" },
  { key: "rexel", org: "Rexel", stack: "FastAPI · FastMCP · Redis · Docker · Azure · GitHub Actions" },
  { key: "aday", org: "Aday", stack: "Scrapy · Airflow · FastAPI · Elasticsearch · PostgreSQL · Kubernetes · Helm" },
] as const;
const VALUES = ["reliable", "cost", "autonomy", "prod"] as const;
const BUILT = 4;
const HERO_TECH = ["Google ADK", "MCP", "Airflow", "Scrapy", "FastAPI", "Claude Code"];
const NAV = ["skills", "expertise", "value", "experience"] as const;
const SKILL_ICONS = { languages: Code2, frameworks: Layers, data: Database, cloud: Cloud, architecture: NetworkIcon, ai: Sparkles } as const;
const CORE = new Set(["Python", "FastAPI", "Google ADK", "Scrapy", "Airflow", "MCP", "Claude Code", "PostgreSQL", "Docker", "AWS", "Azure DevOps", "Kubernetes", "RAG", "Multi-agents"]);
/** The hero's dark background (ink with a green and an ochre glow), reused by the selected timeline step. */
const HERO_BG =
  "radial-gradient(60% 80% at 85% 0%, rgb(116 198 157 / 0.28), transparent 60%), radial-gradient(40% 60% at 0% 100%, rgb(233 162 59 / 0.16), transparent 60%)";
const VISIBLE = 2;

type Job = (typeof JOBS)[number];

function JobDetail({ job }: { job: Job }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const { key, org, stack } = job;
  const items = Array.from({ length: BUILT }, (_, i) => t(`portfolio.journey.${key}.built.${i}`));
  const shown = open ? items : items.slice(0, VISIBLE);
  const panel = `built-${key}`;
  const highlights = t(`portfolio.journey.${key}.highlights`, { returnObjects: true }) as string[];
  return (
    <>
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <div>
          <h3 className="text-lg font-medium leading-snug text-ink">{t(`portfolio.journey.${key}.role`)}</h3>
          <p className="text-sm font-medium text-brand-text">{org}</p>
        </div>
        <span className="rounded-full bg-brand-soft px-3 py-0.5 text-xs font-medium text-brand-text">
          {t(`portfolio.journey.${key}.period`)}
        </span>
      </div>
      <p className="mt-3 text-sm leading-relaxed text-muted">{t(`portfolio.journey.${key}.text`)}</p>
      <ul className="mt-3 flex flex-wrap gap-2">
        {highlights.map((h) => (
          <li key={h} className="rounded-full bg-warning-soft px-2.5 py-0.5 text-xs font-medium text-warning">
            {h}
          </li>
        ))}
      </ul>
      <p className="mt-4 text-xs font-medium uppercase tracking-wider text-muted">{t("portfolio.builtTitle")}</p>
      <ul id={panel} className="mt-2 space-y-2 text-sm text-ink">
        {shown.map((x) => (
          <li key={x} className="flex gap-2">
            <Check className="mt-0.5 size-4 shrink-0 text-brand-text" aria-hidden />
            <span>{x}</span>
          </li>
        ))}
      </ul>
      {items.length > VISIBLE && (
        <button
          type="button"
          aria-expanded={open}
          aria-controls={panel}
          onClick={() => setOpen((v) => !v)}
          className="mt-3 inline-flex items-center gap-1 rounded-full px-2 py-1 text-sm font-medium text-brand-text hover:bg-brand-soft"
        >
          <ChevronDown className={cn("size-4 transition-transform", open && "rotate-180")} aria-hidden />
          {open ? t("portfolio.showLess") : t("portfolio.showMore", { count: items.length - VISIBLE })}
        </button>
      )}
      <ul className="mt-4 flex flex-wrap gap-1.5 border-t border-line pt-3">
        {stack.split(" · ").map((x) => (
          <li key={x} className="rounded-md bg-brand-soft px-2 py-0.5 text-xs text-ink">
            {x}
          </li>
        ))}
      </ul>
    </>
  );
}

/** Horizontal timeline, oldest to newest: pick a step, its detail shows below (tabs: arrow keys move the selection). */
function ExperienceTimeline() {
  const { t } = useTranslation();
  const steps = [...JOBS].reverse();
  const last = steps.length - 1;
  const [active, setActive] = useState(last);
  const refs = useRef<(HTMLButtonElement | null)[]>([]);
  const move = (to: number, focus = true) => {
    const next = (to + steps.length) % steps.length;
    setActive(next);
    if (focus) refs.current[next]?.focus();
  };
  const job = steps[active] ?? steps[0]!;
  const prev = steps[active - 1];
  const next = steps[active + 1];
  const colStep = "((100% - 1.5rem) / 3 + 0.75rem)";
  return (
    <div>
      <p className="mb-6 flex items-center gap-2 text-sm text-muted">
        <MousePointerClick className="size-4 text-brand-text" aria-hidden />
        {t("portfolio.timelineHint")}
      </p>
      <div role="tablist" aria-label={t("portfolio.timelineLabel")} className="relative grid grid-cols-3 gap-3">
        <span
          className="absolute top-[11px] h-0.5 bg-line"
          style={{ left: "calc((100% - 1.5rem) / 6)", right: "calc((100% - 1.5rem) / 6)" }}
          aria-hidden
        />
        <span
          className="absolute top-[11px] h-0.5 bg-brand transition-all duration-300"
          style={{ left: "calc((100% - 1.5rem) / 6)", width: `calc(${active} * ${colStep})` }}
          aria-hidden
        />
        {steps.map((j, i) => {
          const selected = i === active;
          return (
            <button
              key={j.key}
              ref={(el) => {
                refs.current[i] = el;
              }}
              type="button"
              role="tab"
              id={`tab-${j.key}`}
              aria-selected={selected}
              aria-controls="exp-panel"
              tabIndex={selected ? 0 : -1}
              onClick={() => setActive(i)}
              onKeyDown={(e) => {
                if (e.key === "ArrowRight") move(i + 1);
                else if (e.key === "ArrowLeft") move(i - 1);
                else if (e.key === "Home") move(0);
                else if (e.key === "End") move(last);
                else return;
                e.preventDefault();
              }}
              className="group flex cursor-pointer flex-col items-stretch gap-3 rounded-xl focus-visible:outline-2"
            >
              <span
                className={cn(
                  "relative z-10 mx-auto size-6 rounded-full border-4 border-canvas transition-all",
                  selected ? "scale-125 bg-accent ring-4 ring-accent/30" : "bg-brand group-hover:bg-brand-dark",
                  selected && i === last && "motion-safe:animate-pulse",
                )}
                aria-hidden
              />
              <span
                style={selected ? { backgroundImage: HERO_BG } : undefined}
                className={cn(
                  "flex flex-1 flex-col items-center gap-1 rounded-xl border px-2 py-3 text-center transition-all",
                  selected
                    ? "border-ink bg-ink text-white shadow-lg"
                    : "border-line bg-surface/60 group-hover:-translate-y-0.5 group-hover:border-brand group-hover:bg-surface group-hover:shadow-md",
                )}
              >
                <span className={cn("text-sm font-medium", selected ? "text-white" : "text-ink")}>{j.org}</span>
                <span className={cn("text-xs", selected ? "text-white/75" : "text-muted")}>{t(`portfolio.journey.${j.key}.period`)}</span>
                {selected ? (
                  <span className="mt-0.5 h-0.5 w-6 rounded-full bg-accent" aria-hidden />
                ) : (
                  <span className="mt-0.5 inline-flex items-center gap-0.5 text-xs font-medium text-brand-text">
                    {t("portfolio.seeDetail")}
                    <ChevronRight className="size-3.5 transition-transform group-hover:translate-x-0.5" aria-hidden />
                  </span>
                )}
              </span>
            </button>
          );
        })}
      </div>
      <div
        role="tabpanel"
        id="exp-panel"
        aria-labelledby={`tab-${job.key}`}
        className="relative mt-5 rounded-2xl border border-brand-text/30 bg-surface p-5 shadow-md md:p-6"
      >
        <span
          className="absolute -top-2 size-4 -translate-x-1/2 rotate-45 border-l border-t border-brand-text/30 bg-surface transition-all duration-300"
          style={{ left: `calc(${active} * ${colStep} + (100% - 1.5rem) / 6)` }}
          aria-hidden
        />
        <div key={job.key} className="gn-fade">
          <JobDetail job={job} />
        </div>
        {(prev || next) && (
          <div className="mt-5 flex items-center justify-between border-t border-line pt-3 text-sm">
            {prev ? (
              <button
                type="button"
                onClick={() => move(active - 1, false)}
                className="inline-flex items-center gap-1 rounded-full px-3 py-1.5 font-medium text-brand-text hover:bg-brand-soft"
              >
                <ChevronLeft className="size-4" aria-hidden />
                <span>
                  <span className="sr-only">{t("portfolio.prevRole")}: </span>
                  {prev.org}
                </span>
              </button>
            ) : (
              <span />
            )}
            {next && (
              <button
                type="button"
                onClick={() => move(active + 1, false)}
                className="inline-flex items-center gap-1 rounded-full bg-brand-soft px-3 py-1.5 font-medium text-brand-text hover:bg-brand/30"
              >
                <span>
                  {t("portfolio.nextRole")} · {next.org}
                </span>
                <ChevronRight className="size-4" aria-hidden />
              </button>
            )}
          </div>
        )}
      </div>
    </div>
  );
}

const DEGREES = ["ifi", "edhec", "licence", "bts"] as const;

const PRIMARY =
  "inline-flex h-11 items-center justify-center gap-2 rounded-full bg-brand px-6 text-sm font-medium tracking-wide text-ink shadow-md transition-all hover:bg-brand-dark active:scale-[0.98]";
const GHOST =
  "inline-flex h-11 items-center justify-center gap-2 rounded-full border border-white/30 px-6 text-sm font-medium tracking-wide text-white transition-all hover:bg-white/10 active:scale-[0.98]";

function useMailto() {
  const { t } = useTranslation();
  return `mailto:${config.portfolioEmail}?subject=${encodeURIComponent(t("portfolio.mailSubject"))}`;
}

function Contact({ label, soon, ghost }: { label: string; soon: string; ghost?: boolean }) {
  const href = useMailto();
  if (!config.portfolioEmail) return <p className="text-sm text-muted">{soon}</p>;
  return (
    <a href={href} className={ghost ? GHOST : PRIMARY}>
      <Mail className="size-4" aria-hidden />
      {label}
    </a>
  );
}

function Section({ id, title, children }: { id?: string; title: string; children: ReactNode }) {
  return (
    <section id={id} className="scroll-mt-20 pt-16">
      <div className="mb-6 flex items-center gap-3">
        <span className="h-6 w-1 rounded-full bg-brand" aria-hidden />
        <h2 className="font-display text-2xl text-ink">{title}</h2>
      </div>
      {children}
    </section>
  );
}

/** A faint network of nodes and links: the "AI" motif of the hero, drawn once, no image to load. */
function Network() {
  const nodes: [number, number][] = [
    [60, 80], [180, 40], [300, 110], [420, 60], [540, 130], [660, 50], [780, 100],
    [120, 200], [250, 240], [380, 190], [510, 250], [640, 210], [760, 260],
  ];
  const links: [number, number][] = [
    [0, 1], [1, 2], [2, 3], [3, 4], [4, 5], [5, 6], [0, 7], [1, 8], [2, 9], [3, 9], [4, 10], [5, 11], [6, 12],
    [7, 8], [8, 9], [9, 10], [10, 11], [11, 12], [2, 8], [4, 11],
  ];
  const at = (i: number): [number, number] => nodes[i] ?? [0, 0];
  return (
    <svg
      viewBox="0 0 840 300"
      className="pointer-events-none absolute inset-y-0 right-0 hidden h-full w-3/5 opacity-40 md:block"
      aria-hidden
    >
      {links.map(([a, b]) => {
        const [x1, y1] = at(a);
        const [x2, y2] = at(b);
        return (
          <line key={`${a}-${b}`} x1={x1} y1={y1} x2={x2} y2={y2} stroke="#74c69d" strokeOpacity="0.35" strokeWidth="1" />
        );
      })}
      {nodes.map(([x, y], i) => (
        <circle key={i} cx={x} cy={y} r={i % 4 === 0 ? 5 : 3} fill={i % 4 === 0 ? "#e9a23b" : "#74c69d"} />
      ))}
    </svg>
  );
}

/** Public portfolio of the platform's author: same tokens, fonts and components as the app. */
export function PortfolioPage() {
  const { t, i18n } = useTranslation();
  const mailto = useMailto();
  return (
    <div className="min-h-dvh bg-canvas">
      <header className="sticky top-0 z-20 border-b border-line bg-surface/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-5xl items-center justify-between gap-4 px-4">
          <a href="/" className="flex items-center gap-2 text-sm font-medium text-ink">
            <img src="/logo.png" alt="" className="h-7 w-auto" />
            <span className="hidden sm:inline">{config.portfolioName}</span>
          </a>
          <nav className="hidden gap-1 md:flex" aria-label="Portfolio">
            {NAV.map((k) => (
              <a key={k} href={`#${k}`} className="rounded-full px-3 py-1.5 text-sm text-muted hover:bg-brand-soft hover:text-ink">
                {t(`portfolio.nav.${k}`)}
              </a>
            ))}
          </nav>
          <div className="flex items-center gap-3">
            <div className="flex gap-1" role="group" aria-label={t("nav.language")}>
              {LANGUAGES.map((lng) => (
                <button
                  key={lng}
                  type="button"
                  aria-pressed={i18n.language === lng}
                  onClick={() => void i18n.changeLanguage(lng)}
                  className={cn(
                    "rounded px-2 py-1 text-xs uppercase",
                    i18n.language === lng ? "bg-brand-soft font-medium text-ink" : "text-muted hover:text-ink",
                  )}
                >
                  {lng}
                </button>
              ))}
            </div>
            {config.portfolioEmail && (
              <a href={mailto} className="hidden h-9 items-center rounded-full bg-brand px-4 text-sm font-medium text-ink shadow-md hover:bg-brand-dark sm:inline-flex">
                {t("portfolio.contact")}
              </a>
            )}
          </div>
        </div>
      </header>

      <div
        className="relative overflow-hidden bg-ink"
        style={{ backgroundImage: HERO_BG }}
      >
        <Network />
        <div className="relative mx-auto max-w-5xl px-4 pb-28 pt-14 md:pb-32 md:pt-20">
          <div className="flex flex-wrap gap-2">
          <span className="inline-flex items-center gap-2 rounded-full border border-white/20 bg-white/5 px-3 py-1 text-xs text-white">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-brand opacity-75" />
              <span className="relative inline-flex size-2 rounded-full bg-brand" />
            </span>
            {t("portfolio.availability")}
          </span>
          <span className="inline-flex items-center gap-2 rounded-full border border-accent/50 bg-accent/10 px-3 py-1 text-xs font-medium text-accent">
            <Award className="size-3.5" aria-hidden />
            {t("portfolio.certs.cca.name")} · Anthropic
          </span>
          </div>
          <p className="mt-6 text-xs tracking-wide text-brand">
            {config.portfolioName} · {t("portfolio.role")}
          </p>
          <h1 className="font-display mt-3 max-w-3xl text-2xl leading-tight text-white md:text-4xl">
            {t("portfolio.title")}
          </h1>
          <p className="mt-6 max-w-2xl text-base leading-relaxed text-white/75 md:text-lg">{t("portfolio.intro")}</p>
          <ul className="mt-6 flex flex-wrap gap-2">
            {HERO_TECH.map((x) => (
              <li key={x} className="rounded-full border border-brand/40 bg-brand/10 px-3 py-1 text-xs text-brand">
                {x}
              </li>
            ))}
          </ul>
          <div className="mt-8 flex flex-wrap items-center gap-3">
            <Contact label={t("portfolio.contact")} soon={t("portfolio.contactSoon")} />
            {config.portfolioCalendly && (
              <a href={config.portfolioCalendly} target="_blank" rel="noreferrer" className={GHOST}>
                <CalendarCheck className="size-4" aria-hidden />
                {t("portfolio.bookTitle")}
              </a>
            )}
            <a className="px-2 text-sm text-white/80 underline-offset-4 hover:text-white hover:underline" href={LINKEDIN} target="_blank" rel="noreferrer">
              {t("portfolio.linkedin")}
            </a>
          </div>
          <p className="mt-6 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-white/60">
            <span className="flex items-center gap-1.5">
              <MapPin className="size-4" aria-hidden />
              {t("portfolio.where")}
            </span>
            {config.portfolioEmail && <span>{config.portfolioEmail}</span>}
          </p>
        </div>
      </div>

      <main className="mx-auto max-w-5xl px-4 pb-20">
        <dl className="relative z-10 -mt-14 grid divide-y divide-line rounded-2xl bg-surface p-2 shadow-lg md:grid-cols-3 md:divide-x md:divide-y-0">
          {FACTS.map((k) => (
            <div key={k} className="px-6 py-4">
              <dt className="font-display bg-gradient-to-r from-brand-text to-brand bg-clip-text text-4xl text-transparent">
                {t(`portfolio.facts.${k}.value`)}
              </dt>
              <dd className="mt-1 text-sm text-muted">{t(`portfolio.facts.${k}.label`)}</dd>
            </div>
          ))}
        </dl>

        <Section id="skills" title={t("portfolio.stackTitle")}>
          <p className="-mt-3 mb-4 flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted">
            {t("portfolio.stackIntro")}
            <span className="inline-flex items-center gap-1.5 text-xs">
              <span className="size-2.5 rounded-full bg-brand-text" aria-hidden />
              {t("portfolio.stackCore")}
            </span>
          </p>
          <dl className="divide-y divide-line border-y border-line">
            {(Object.keys(SKILLS) as (keyof typeof SKILLS)[]).map((g) => {
              const Icon = SKILL_ICONS[g];
              return (
                <div key={g} className="grid gap-2 py-4 md:grid-cols-[200px_1fr] md:gap-6">
                  <dt className="flex items-center gap-2.5 text-sm font-medium text-ink">
                    <Icon className="size-[18px] text-brand-text" aria-hidden />
                    {t(`portfolio.skillGroups.${g}`)}
                  </dt>
                  <dd>
                    <ul className="flex flex-wrap gap-x-2 gap-y-1.5">
                      {SKILLS[g].map((x) => (
                        <li
                          key={x}
                          className={cn(
                            "rounded-full px-3 py-0.5 text-sm",
                            CORE.has(x) ? "bg-brand-text font-medium text-white" : "text-muted",
                          )}
                        >
                          {x}
                        </li>
                      ))}
                    </ul>
                  </dd>
                </div>
              );
            })}
          </dl>
        </Section>

        <Section id="expertise" title={t("portfolio.servicesTitle")}>
          <ul className="grid gap-4 md:grid-cols-2">
            {SERVICES.map(({ key, icon: Icon }, i) => (
              <li
                key={key}
                className="group relative overflow-hidden rounded-2xl bg-surface p-6 shadow-md transition-shadow hover:shadow-lg"
              >
                <span className="absolute inset-x-0 top-0 h-1 bg-gradient-to-r from-brand to-accent opacity-0 transition-opacity group-hover:opacity-100" aria-hidden />
                <div className="flex items-center justify-between">
                  <span className="grid size-11 place-items-center rounded-xl bg-brand-soft text-brand-text">
                    <Icon className="size-5" aria-hidden />
                  </span>
                  <span className="font-display text-3xl text-line" aria-hidden>
                    0{i + 1}
                  </span>
                </div>
                <h3 className="mt-4 text-lg font-medium text-ink">{t(`portfolio.services.${key}.title`)}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted">{t(`portfolio.services.${key}.text`)}</p>
              </li>
            ))}
          </ul>
        </Section>

        <Section id="value" title={t("portfolio.valueTitle")}>
          <ul className="grid gap-x-12 gap-y-6 md:grid-cols-2">
            {VALUES.map((k) => (
              <li key={k} className="flex gap-3 border-l-2 border-brand pl-4">
                <div>
                  <h3 className="font-medium text-ink">{t(`portfolio.value.${k}.title`)}</h3>
                  <p className="mt-1 text-sm leading-relaxed text-muted">{t(`portfolio.value.${k}.text`)}</p>
                </div>
              </li>
            ))}
          </ul>
        </Section>

        <Section id="experience" title={t("portfolio.journeyTitle")}>
          <ExperienceTimeline />
        </Section>

        <Section title={t("portfolio.certTitle")}>
          <ul className="divide-y divide-line border-y border-line">
            {CERTS.map((k, i) => (
              <li key={k} className="flex items-start gap-3 py-3">
                <Award className={cn("mt-0.5 size-5 shrink-0", i === 0 ? "text-accent" : "text-brand-text")} aria-hidden />
                <div className="md:flex md:flex-1 md:items-baseline md:justify-between md:gap-6">
                  <h3 className={cn("text-sm text-ink", i === 0 ? "font-semibold" : "font-medium")}>
                    {t(`portfolio.certs.${k}.name`)}
                  </h3>
                  <p className="text-xs text-muted">{t(`portfolio.certs.${k}.text`)}</p>
                </div>
              </li>
            ))}
          </ul>
        </Section>

        <Section title={t("portfolio.educationTitle")}>
          <ul className="space-y-2 text-sm text-ink">
            {DEGREES.map((k) => (
              <li key={k} className="flex gap-2">
                <span className="mt-2 size-1.5 shrink-0 rounded-full bg-brand" aria-hidden />
                {t(`portfolio.education.${k}`)}
              </li>
            ))}
          </ul>
          <p className="mt-4 text-sm text-muted">{t("portfolio.languages")}</p>
        </Section>

        <section
          id="contact"
          className="relative mt-16 overflow-hidden rounded-3xl bg-ink px-6 py-12 text-center text-white md:px-12"
          style={{ backgroundImage: "radial-gradient(50% 90% at 50% 0%, rgb(116 198 157 / 0.3), transparent 65%)" }}
        >
          <h2 className="font-display text-3xl">{t("portfolio.ctaTitle")}</h2>
          <p className="mx-auto mt-3 max-w-lg text-white/75">{t("portfolio.ctaText")}</p>
          {config.portfolioCalendly && (
            <p className="mx-auto mt-2 max-w-lg text-sm text-white/60">{t("portfolio.bookText")}</p>
          )}
          <div className="mt-7 flex flex-wrap items-center justify-center gap-3">
            <Contact label={t("portfolio.contact")} soon={t("portfolio.contactSoon")} />
            {config.portfolioCalendly && (
              <a href={config.portfolioCalendly} target="_blank" rel="noreferrer" className={GHOST}>
                <CalendarCheck className="size-4" aria-hidden />
                {t("portfolio.bookButton")}
              </a>
            )}
          </div>
        </section>
      </main>
    </div>
  );
}
