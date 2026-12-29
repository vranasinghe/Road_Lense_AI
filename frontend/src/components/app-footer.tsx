"use client";

import { useQuery } from "@tanstack/react-query";
import { fetchAbout } from "@/lib/api";

const SOURCE = process.env.NEXT_PUBLIC_SOURCE_URL!;
const COMMIT = process.env.NEXT_PUBLIC_COMMIT!;

const link = "underline underline-offset-4 hover:text-foreground";
const at = (source: string, commit: string) => `${source.replace(/\/$/, "")}/tree/${commit}`;

/**
 * AGPL-3.0 section 13: everyone who uses RoadLens over a network is offered the source of exactly
 * what is running. The website and the server are built separately, so they could differ.
 */
export function AppFooter() {
  const about = useQuery({ queryKey: ["about"], queryFn: fetchAbout, staleTime: Infinity });
  const server = about.data;
  return (
    <footer className="mx-auto flex w-full max-w-[90rem] flex-wrap gap-x-6 gap-y-2 border-t px-4 py-5 text-sm text-muted-foreground sm:px-6">
      <p>
        RoadLens AI is free software under the{" "}
        <a className={link} href="/LICENSE.txt">
          GNU AGPL 3.0
        </a>
        .
      </p>
      <p>
        {COMMIT ? (
          <a className={link} href={at(SOURCE, COMMIT)} data-testid="source">
            Source code of this version ({COMMIT.slice(0, 7)})
          </a>
        ) : (
          <a className={link} href={SOURCE} data-testid="source">
            Source code
          </a>
        )}
        {!COMMIT && ", development build"}
      </p>
      {server?.commit && server.source_url && server.commit !== COMMIT && (
        <p>
          <a
            className={link}
            href={at(server.source_url, server.commit)}
            data-testid="server-source"
          >
            Source code of the server ({server.commit.slice(0, 7)})
          </a>
        </p>
      )}
      <p>
        <a className={link} href="/third-party.txt">
          Licences of other software
        </a>
      </p>
    </footer>
  );
}
