"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { Clapperboard, ImageIcon } from "lucide-react";

const APPS = [
  { href: "/", label: "Video Studio", short: "Video", icon: Clapperboard, match: (p: string) => !p.startsWith("/photo-editor") },
  { href: "/photo-editor/", label: "Photo Studio", short: "Photo", icon: ImageIcon, match: (p: string) => p.startsWith("/photo-editor") },
];

interface BrandBarProps {
  /** Backend engine health: true = online, false = offline, null = still checking */
  online?: boolean | null;
}

/**
 * Shared product brand + app switcher shown at the left of every studio header,
 * so users can always see where they are and jump between Video and Photo studios.
 */
export default function BrandBar({ online = null }: BrandBarProps) {
  const pathname = usePathname() || "/";

  return (
    <div className="flex min-w-0 items-center gap-3">
      <Link href="/" className="flex shrink-0 items-center gap-2.5" aria-label="TikTok Studio Pro home">
        <span className="relative flex h-8 w-8 items-center justify-center rounded-lg bg-gradient-to-br from-amber-300 to-orange-500 text-[13px] font-black text-zinc-950 shadow-sm shadow-amber-500/30">
          TK
          <span
            title={online === null ? "Checking engine..." : online ? "Engine online" : "Engine offline"}
            className={`absolute -bottom-0.5 -right-0.5 h-2.5 w-2.5 rounded-full ring-2 ring-zinc-950 ${
              online === null ? "bg-zinc-500" : online ? "bg-emerald-400" : "bg-rose-500"
            }`}
          />
        </span>
        <span className="hidden flex-col leading-tight sm:flex">
          <span className="text-sm font-bold tracking-tight text-white">TikTok Studio Pro</span>
          <span className="text-[10px] font-medium text-zinc-500">Sinhala Video &amp; Photo Editor</span>
        </span>
      </Link>

      <nav aria-label="Switch studio" className="ui-toolbar shrink-0">
        {APPS.map((app) => {
          const active = app.match(pathname);
          const Icon = app.icon;
          return (
            <Link
              key={app.href}
              href={app.href}
              aria-current={active ? "page" : undefined}
              className={`inline-flex h-7 items-center gap-1.5 rounded-lg px-2.5 text-xs font-semibold transition-colors ${
                active ? "bg-zinc-800 text-white shadow-sm" : "text-zinc-400 hover:text-zinc-100"
              }`}
            >
              <Icon className={`h-3.5 w-3.5 ${active ? "text-amber-400" : ""}`} />
              <span className="hidden md:inline">{app.label}</span>
              <span className="md:hidden">{app.short}</span>
            </Link>
          );
        })}
      </nav>
    </div>
  );
}
