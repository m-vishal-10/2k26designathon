import { NavLink, Outlet, useLocation, useNavigate } from "react-router-dom";
import { motion } from "framer-motion";
import {
  Activity,
  BarChart3,
  Cpu,
  LayoutDashboard,
  ListChecks,
  LogOut,
  Network,
  Plus,
  ShieldCheck,
} from "lucide-react";
import { useAuth } from "@/hooks/useAuth";
import { Badge, Button } from "@/components/ui";
import { cn, titleCase } from "@/lib/utils";

const NAV = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/verify", label: "New verification", icon: Plus },
  { to: "/review", label: "Reviewer queue", icon: ListChecks },
  { to: "/graph", label: "Fraud network", icon: Network },
  { to: "/analytics", label: "Model performance", icon: BarChart3 },
  { to: "/system", label: "Agents & capabilities", icon: Cpu },
];

export function Logo({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <div className="relative grid size-8 place-items-center rounded-lg bg-gradient-to-br from-emerald-400/90 to-blue-500/90 shadow-[0_0_24px_-4px_rgba(59,130,246,0.7)]">
        <ShieldCheck className="size-4.5 text-bg" strokeWidth={2.4} />
      </div>
      <div className="leading-tight">
        <div className="text-[15px] font-bold tracking-[0.14em]">SENTINEL</div>
        <div className="text-[10.5px] text-fg-subtle">Identity defense platform</div>
      </div>
    </div>
  );
}

export function AppLayout() {
  const { reviewer, logout } = useAuth();
  const navigate = useNavigate();
  const loc = useLocation();
  return (
    <div className="flex min-h-full">
      <aside className="sticky top-0 hidden h-screen w-[248px] shrink-0 flex-col border-r border-line bg-surface/60 px-3 py-5 backdrop-blur md:flex">
        <Logo className="px-2" />
        <nav className="mt-8 flex flex-col gap-0.5" aria-label="Main">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink
              key={to}
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  "group relative flex items-center gap-3 rounded-lg px-3 py-2 text-[13.5px] font-medium transition-colors",
                  isActive ? "bg-surface-3 text-fg" : "text-fg-muted hover:bg-surface-2 hover:text-fg",
                )
              }
            >
              {({ isActive }) => (
                <>
                  {isActive && (
                    <motion.span layoutId="nav-pill" className="absolute inset-y-1.5 left-0 w-[3px] rounded-r bg-info" />
                  )}
                  <Icon className={cn("size-4", isActive ? "text-info" : "text-fg-subtle group-hover:text-fg-muted")} />
                  {label}
                </>
              )}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto space-y-3">
          <div className="rounded-lg border border-line bg-surface-2/70 p-3 text-[11.5px] leading-relaxed text-fg-muted">
            <div className="mb-1 flex items-center gap-1.5 font-medium text-fg">
              <Activity className="size-3.5 text-warn" /> Demonstration build
            </div>
            Synthetic identities and device data. Not connected to any government ID system.
          </div>
          {reviewer && (
            <div className="flex items-center gap-2.5 rounded-lg px-2 py-1.5">
              <div className="grid size-8 place-items-center rounded-full bg-surface-3 text-[12px] font-semibold">
                {reviewer.display_name.split(" ").map((p) => p[0]).join("").slice(0, 2)}
              </div>
              <div className="min-w-0 flex-1 leading-tight">
                <div className="truncate text-[13px] font-medium">{reviewer.display_name}</div>
                <div className="text-[11px] text-fg-subtle">{titleCase(reviewer.role)}</div>
              </div>
              <Button variant="ghost" size="icon" aria-label="Sign out" onClick={() => { logout(); navigate("/login"); }}>
                <LogOut />
              </Button>
            </div>
          )}
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="sticky top-0 z-30 flex h-14 items-center justify-between gap-3 border-b border-line bg-bg/80 px-4 backdrop-blur md:px-8">
          <Logo className="md:hidden" />
          <div className="hidden items-center gap-2 text-[12.5px] text-fg-muted md:flex">
            <span className="relative flex size-2">
              <span className="absolute inline-flex size-full animate-ping rounded-full bg-ok opacity-60" />
              <span className="relative inline-flex size-2 rounded-full bg-ok" />
            </span>
            Orchestrator online · 6 agents
          </div>
          <div className="flex items-center gap-2">
            <Badge tone="warn" className="hidden sm:inline-flex">Synthetic data</Badge>
            {loc.pathname !== "/verify" && (
              <Button variant="primary" size="sm" onClick={() => navigate("/verify")}>
                <Plus /> New verification
              </Button>
            )}
          </div>
        </header>
        <nav className="flex gap-1 overflow-x-auto border-b border-line px-3 py-2 md:hidden" aria-label="Mobile">
          {NAV.map(({ to, label, end }) => (
            <NavLink key={to} to={to} end={end} className={({ isActive }) => cn("whitespace-nowrap rounded-md px-3 py-1.5 text-[12.5px]", isActive ? "bg-surface-3 text-fg" : "text-fg-muted")}>
              {label}
            </NavLink>
          ))}
        </nav>
        <main className="mx-auto w-full max-w-[1440px] flex-1 px-4 py-6 md:px-8 md:py-8">
          <motion.div key={loc.pathname} initial={{ opacity: 0, y: 6 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.25 }}>
            <Outlet />
          </motion.div>
        </main>
      </div>
    </div>
  );
}

export function PageHeader({
  title,
  subtitle,
  actions,
  eyebrow,
}: {
  title: React.ReactNode;
  subtitle?: React.ReactNode;
  actions?: React.ReactNode;
  eyebrow?: React.ReactNode;
}) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0">
        {eyebrow && <div className="label-xs mb-1.5">{eyebrow}</div>}
        <h1 className="text-[22px] font-semibold tracking-tight md:text-[26px]">{title}</h1>
        {subtitle && <p className="mt-1 max-w-3xl text-[13.5px] text-fg-muted">{subtitle}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}
