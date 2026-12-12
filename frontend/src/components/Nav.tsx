"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { SignOutButton } from "./AuthGate";

const links = [
  { href: "/", label: "Feature Registry" },
  { href: "/models", label: "Models & Serving" },
  { href: "/monitoring", label: "Verification & Monitoring" },
];

export function Nav() {
  const path = usePathname();
  return (
    <header className="border-b border-zinc-200 bg-white dark:border-zinc-800 dark:bg-zinc-900">
      <div className="mx-auto flex max-w-6xl items-center gap-6 px-6 py-3">
        <Link href="/" className="text-lg font-semibold tracking-tight">
          Veri<span className="text-indigo-600">Stack</span>
        </Link>
        <nav className="flex flex-1 gap-1">
          {links.map((l) => {
            const active = l.href === "/" ? path === "/" || path.startsWith("/feature-sets") : path.startsWith(l.href);
            return (
              <Link
                key={l.href}
                href={l.href}
                className={`rounded-md px-3 py-1.5 text-sm ${active ? "bg-zinc-100 font-medium dark:bg-zinc-800" : "text-zinc-600 hover:text-zinc-900 dark:text-zinc-400 dark:hover:text-zinc-100"}`}
              >
                {l.label}
              </Link>
            );
          })}
        </nav>
        <SignOutButton />
      </div>
    </header>
  );
}
