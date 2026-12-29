import { afterEach, expect, it, vi } from "vitest";
import { endSession } from "@/lib/api";

afterEach(() => vi.unstubAllGlobals());

it("ends the session with a request that outlives the page", () => {
  const fetch = vi.fn().mockRejectedValue(new TypeError("offline")); // must not surface
  vi.stubGlobal("fetch", fetch);
  endSession({ id: "abc", token: "secret" });
  expect(fetch).toHaveBeenCalledWith(
    expect.stringMatching(/\/sessions\/abc\/end$/), // the token stays out of the address
    expect.objectContaining({
      method: "POST",
      keepalive: true,
      headers: { Authorization: "Bearer secret" },
    }),
  );
});
