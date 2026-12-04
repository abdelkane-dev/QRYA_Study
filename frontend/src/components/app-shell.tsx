"use client";

import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useState } from "react";
import { BookOpen, CircleHelp, GraduationCap, House, LineChart, LogOut, UserRound } from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { api, auth } from "@/lib/api";
import { useApi } from "@/lib/use-api";
import { cn } from "@/lib/utils";
import { Logo, LogoMark } from "@/components/logo";
import { EngineSwitcher } from "@/components/engine-switcher";

interface NavItem {
  href: string;
  label: string;
  short: string;
  icon: LucideIcon;
}

/** 5 entrées, en langage simple. Créer une révision, les corrections et les téléchargements vivent dans « Réviser ». */
const NAV: NavItem[] = [
  { href: "/dashboard", label: "Accueil", short: "Accueil", icon: House },
  { href: "/courses", label: "Mes cours", short: "Cours", icon: BookOpen },
  { href: "/history", label: "Réviser", short: "Réviser", icon: GraduationCap },
  { href: "/progress", label: "Progression", short: "Progrès", icon: LineChart },
  { href: "/profile", label: "Profil", short: "Profil", icon: UserRound },
];

/** Pages rattachées à une entrée : l'assistant, les fiches et les quiz s'affichent sous « Réviser ». */
const SECTION_ALIASES: Record<string, string[]> = {
  "/history": ["/generate", "/generations", "/attempts", "/pack"],
};

function isActive(pathname: string, href: string) {
  const match = (h: string) => pathname === h || pathname.startsWith(`${h}/`);
  return match(href) || (SECTION_ALIASES[href] ?? []).some(match);
}

export function AppShell({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  const router = useRouter();
  const { data: me } = useApi("me", api.me);
  const [loggingOut, setLoggingOut] = useState(false);

  async function logout() {
    setLoggingOut(true);
    try {
      await auth.logout();
    } catch {
      // La session locale est de toute façon fermée par la route /api/auth/logout.
    } finally {
      router.replace("/login");
      router.refresh();
    }
  }

  const displayName = me?.full_name || me?.email || "";
  const helpActive = isActive(pathname, "/help");

  return (
    <div className="min-h-dvh lg:grid lg:grid-cols-[15.5rem_1fr]">
      <a
        href="#contenu"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[70] focus:rounded-md focus:bg-card focus:px-4 focus:py-2 focus:font-semibold focus:text-ink"
      >
        Aller au contenu
      </a>

      {/* Barre latérale (desktop) */}
      <aside className="sticky top-0 hidden h-dvh flex-col bg-ink px-4 py-6 text-white lg:flex">
        <Link href="/dashboard" className="rounded-md px-2" aria-label="QRYA Study Studio, accueil">
          <Logo tone="light" />
        </Link>
        <nav aria-label="Navigation principale" className="mt-10 flex flex-col gap-1">
          {NAV.map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <Link
                key={item.href}
                href={item.href}
                aria-current={active ? "page" : undefined}
                className={cn(
                  "relative flex items-center gap-3 rounded-md px-3 py-2.5 text-[0.95rem] font-semibold transition-colors",
                  active ? "bg-white/10 text-white" : "text-[#b9c6df] hover:bg-white/5 hover:text-white",
                )}
              >
                <span
                  aria-hidden="true"
                  className={cn(
                    "absolute bottom-2 left-0 top-2 w-[3px] rounded-full bg-[#6f93ff] transition-opacity",
                    active ? "opacity-100" : "opacity-0",
                  )}
                />
                <item.icon className="size-[1.15rem]" aria-hidden="true" />
                {item.label}
              </Link>
            );
          })}
        </nav>

        <div className="mt-auto space-y-1 border-t border-white/10 pt-4">
          <Link
            href="/help"
            aria-current={helpActive ? "page" : undefined}
            className={cn(
              "flex items-center gap-3 rounded-md px-3 py-2.5 text-sm font-semibold transition-colors",
              helpActive ? "bg-white/10 text-white" : "text-[#b9c6df] hover:bg-white/5 hover:text-white",
            )}
          >
            <CircleHelp className="size-4" aria-hidden="true" />
            Aide
          </Link>
          <button
            type="button"
            onClick={logout}
            disabled={loggingOut}
            className="flex w-full items-center gap-3 rounded-md px-3 py-2.5 text-sm font-semibold text-[#b9c6df] hover:bg-white/5 hover:text-white disabled:opacity-60"
          >
            <LogOut className="size-4" aria-hidden="true" />
            {loggingOut ? "Déconnexion…" : "Se déconnecter"}
          </button>
          {displayName ? <p className="truncate px-3 pt-1 text-xs text-[#9fb0cf]">{displayName}</p> : null}
        </div>
      </aside>

      {/* Barre supérieure (mobile / tablette) */}
      <header className="sticky top-0 z-40 flex h-14 items-center justify-between border-b border-line bg-card/95 px-4 backdrop-blur lg:hidden">
        <Link href="/dashboard" aria-label="QRYA Study Studio, accueil" className="flex items-center gap-2">
          <LogoMark className="size-7" />
          <span className="hidden font-display text-base font-extrabold text-ink sm:inline">QRYA</span>
        </Link>
        <div className="flex items-center gap-1">
          <EngineSwitcher compact />
          <Link
            href="/help"
            className="grid size-10 place-items-center rounded-md text-ink hover:bg-secondary"
            aria-label="Aide"
            aria-current={helpActive ? "page" : undefined}
          >
            <CircleHelp className="size-5" aria-hidden="true" />
          </Link>
        </div>
      </header>

      <div className="min-w-0">
        {/* Barre du haut (desktop) : « Générer avec » toujours visible, en un clic */}
        <div className="sticky top-0 z-30 hidden h-14 items-center justify-end border-b border-line bg-paper/95 px-10 backdrop-blur lg:flex">
          <EngineSwitcher />
        </div>
        <main id="contenu" tabIndex={-1} className="min-w-0 px-4 pb-28 pt-6 focus:outline-none sm:px-6 lg:px-10 lg:pb-16 lg:pt-8">
          <div className="mx-auto w-full max-w-6xl">{children}</div>
        </main>
      </div>

      {/* Onglets (mobile / tablette) */}
      <nav
        aria-label="Navigation principale (mobile)"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-line bg-card pb-[env(safe-area-inset-bottom)] lg:hidden"
      >
        <ul className="mx-auto grid max-w-lg grid-cols-5">
          {NAV.map((item) => {
            const active = isActive(pathname, item.href);
            return (
              <li key={item.href}>
                <Link
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className={cn(
                    "flex h-16 flex-col items-center justify-center gap-1 text-[0.7rem] font-semibold",
                    active ? "text-signal" : "text-muted-foreground",
                  )}
                >
                  <item.icon className="size-5" aria-hidden="true" />
                  {item.short}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
    </div>
  );
}
