import { cleanup, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("next/navigation", () => ({ usePathname: () => "/about" }));

const OURS = "a".repeat(40);
const OTHER = "b".repeat(40);
const SOURCE = "https://example.org/roadlens";

const about = {
  version: "1.0.0",
  commit: OURS,
  source_url: SOURCE,
  host_notice: null as string | null,
  max_live_sessions: 2,
  live_time_limit_s: 600,
};
const model = {
  name: "YOLO26n",
  version: "yolo26n-v8.4.0",
  device: "cpu",
  classes: ["car", "bus"],
  evaluation: null,
};

function serve(answers: Record<string, unknown>) {
  vi.stubGlobal("fetch", async (url: string) => {
    const path = Object.keys(answers).find((end) => url.endsWith(end));
    if (!path) throw new TypeError("offline");
    return new Response(JSON.stringify(answers[path]));
  });
}

async function show(name: "about" | "app-footer", commit = OURS) {
  vi.stubEnv("NEXT_PUBLIC_SOURCE_URL", SOURCE);
  vi.stubEnv("NEXT_PUBLIC_COMMIT", commit);
  vi.resetModules();
  const parts = (await import(`@/components/${name}.tsx`)) as Record<string, () => ReactNode>;
  const Part = Object.values(parts)[0];
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <Part />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  cleanup();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

describe("privacy", () => {
  it("names the host only as the server does", async () => {
    serve({ "/about": { ...about, host_notice: "Stands in Example City." } });
    await show("about");
    expect((await screen.findByTestId("host-notice")).textContent).toBe("Stands in Example City.");
    cleanup();
    serve({ "/about": about });
    await show("about");
    expect(screen.queryByTestId("host-notice")).toBeNull();
    screen.getByText(/may keep records of their own/);
  });
});

describe("source link", () => {
  it("leads to the exact commit, even without the server", async () => {
    serve({});
    await show("app-footer");
    expect(screen.getByTestId("source").getAttribute("href")).toBe(`${SOURCE}/tree/${OURS}`);
  });
  it("adds the server's source only when it differs", async () => {
    serve({ "/about": about });
    await show("app-footer");
    await new Promise((resolve) => setTimeout(resolve, 50)); // long enough for the answer to show
    expect(screen.queryByTestId("server-source")).toBeNull();
    cleanup();
    serve({ "/about": { ...about, commit: OTHER } });
    await show("app-footer");
    const link = await screen.findByTestId("server-source");
    expect(link.getAttribute("href")).toBe(`${SOURCE}/tree/${OTHER}`);
  });
  it("does not pretend to know the version of a development build", async () => {
    serve({});
    await show("app-footer", "");
    expect(screen.getByTestId("source").getAttribute("href")).toBe(SOURCE);
    expect(screen.getByText(/development build/)).toBeTruthy();
  });
});

describe("about page", () => {
  it("names the classes of the running model, and what it does not know", async () => {
    serve({ "/about": about, "/model": model });
    await show("about");
    expect((await screen.findByTestId("classes")).textContent).toBe("car, bus");
    expect(screen.getByText(/three-wheelers or vans/)).toBeTruthy();
    expect((await screen.findByTestId("capacity")).textContent).toBe(
      "At most 2 live sessions run at a time on this server. Each ends after 10 minutes.",
    );
  });
  it("claims no classes while the server is silent", async () => {
    serve({});
    await show("about");
    expect(screen.queryByTestId("classes")).toBeNull();
    expect(screen.getByText(/has not answered yet/)).toBeTruthy();
  });
});

describe("addresses", () => {
  it("uses the website's own address when none was built in", async () => {
    vi.stubEnv("NEXT_PUBLIC_API_URL", "");
    vi.resetModules();
    const { streamUrl } = await import("@/lib/api");
    expect(streamUrl("x")).toBe(`${window.location.origin.replace("http", "ws")}/api/v1/ws/live/x`);
  });
});
