"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { fetchModel } from "@/lib/api";

const PAGES = [
  ["/", "Live camera"],
  ["/video", "Video file"],
  ["/history", "History"],
  ["/about", "About"],
] as const;

export function AppHeader({ title }: { title: string }) {
  const path = usePathname();
  const model = useQuery({ queryKey: ["model"], queryFn: fetchModel, refetchInterval: 15_000 });
  return (
    <header className="flex flex-wrap items-center justify-between gap-x-6 gap-y-1 py-2">
      <h1 className="text-lg font-semibold tracking-tight">{title}</h1>
      <nav aria-label="Main" className="flex gap-1">
        {PAGES.map(([href, label]) => (
          <Link
            key={href}
            href={href}
            aria-current={path === href ? "page" : undefined}
            className="inline-flex h-11 items-center rounded-md px-3 text-sm font-medium text-muted-foreground underline-offset-8 hover:text-foreground aria-[current=page]:text-foreground aria-[current=page]:underline"
          >
            {label}
          </Link>
        ))}
      </nav>
      <p className="text-sm text-muted-foreground" data-testid="model-status">
        {model.data
          ? `${model.data.name} on ${model.data.device.startsWith("cuda") ? "GPU" : "CPU"}, ${
              model.data.evaluation
                ? `accuracy measured only on ${model.data.evaluation.dataset}`
                : "accuracy not yet evaluated"
            }`
          : model.isError
            ? "Analysis server unavailable"
            : "Checking analysis server"}
      </p>
    </header>
  );
}
