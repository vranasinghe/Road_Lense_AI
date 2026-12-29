"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { AppHeader } from "@/components/app-header";
import { fetchAbout, fetchModel } from "@/lib/api";

const link = "underline underline-offset-4";

export function About() {
  const about = useQuery({ queryKey: ["about"], queryFn: fetchAbout, staleTime: Infinity });
  const model = useQuery({ queryKey: ["model"], queryFn: fetchModel });
  const minutes = about.data?.live_time_limit_s ? about.data.live_time_limit_s / 60 : null;
  const classes = [...new Set(model.data?.classes ?? [])].map((name) => name.replace("_", "-"));
  return (
    <div className="mx-auto flex w-full max-w-[90rem] flex-1 flex-col px-4 pb-10 sm:px-6">
      <AppHeader title="About RoadLens" />
      <main className="mt-4 grid max-w-[42rem] gap-8 leading-relaxed">
        <Part title="What it does">
          <p>
            RoadLens finds vehicles in a live camera picture or a road video, follows each one, and
            counts those that cross a line you draw, by type and direction. It is a student
            portfolio project, not a traffic measuring instrument.
          </p>
        </Part>

        <Part title="Try it">
          <ul className="grid list-disc gap-2 pl-5">
            <li>
              <Link className={link} href="/video">
                Video file
              </Link>
              : press <strong>Use the sample video</strong>, draw a line across the road, then press{" "}
              <strong>Analyse</strong>. It takes no camera.
            </li>
            <li>
              <Link className={link} href="/">
                Live camera
              </Link>
              : press <strong>Start camera</strong> and allow it. The page must stay visible.
            </li>
          </ul>
        </Part>

        <Part title="How to film a road">
          <ul className="grid list-disc gap-2 pl-5">
            <li>Fix the camera in place. A moving camera makes counts wrong.</li>
            <li>Look down on the road from the side, so that vehicles do not hide each other.</li>
            <li>Vehicles should cross the line in full view, not at the edge or far away.</li>
            <li>Film in daylight. Night and rain have not been tested.</li>
            <li>Stand in a safe place, off the road, and follow local rules on filming.</li>
          </ul>
        </Part>

        <Part title="What it recognises">
          {model.data ? (
            <p>
              This server runs {model.data.name} ({model.data.version}), which knows these types:{" "}
              <strong data-testid="classes">{classes.join(", ")}</strong>.
            </p>
          ) : (
            <p>The analysis server has not answered yet, so its vehicle types are not known.</p>
          )}
          {model.data && !classes.includes("three-wheeler") && (
            <p>
              It does <strong>not</strong> know three-wheelers or vans. They are missed, or counted
              as another type. Two trained models that know them exist, but they have not passed the
              project&apos;s own approval rules and do not run here.
            </p>
          )}
        </Part>

        <Part title="How far to trust it">
          <ul className="grid list-disc gap-2 pl-5">
            <li>Nothing has been tested on Sri Lankan roads.</li>
            <li>
              On 819 pictures from traffic cameras in Bengaluru, India, the standard model found 36%
              of the vehicles of its types. Fewer found means fewer counted.
            </li>
            <li>Counts were compared with only five short clips, all from Europe.</li>
            <li>Congestion levels and speeds are untested estimates.</li>
          </ul>
        </Part>

        <Part title="Your privacy">
          <ul className="grid list-disc gap-2 pl-5">
            <li>
              Camera pictures are sent to the server, analysed in memory and forgotten. None is
              saved.
            </li>
            <li>An uploaded video is deleted as soon as its analysis ends.</li>
            <li>
              If history is on, only counts and the time and type of each crossing are saved, and
              they are deleted after 30 days. The History page can delete them at once.
            </li>
            <li>
              Backups keep them for up to 14 days more. They hold no pictures, and what you delete
              stays deleted if one is restored.
            </li>
            <li>
              RoadLens uses your network address only to share its few places fairly. It keeps it in
              memory, not in its logs.{" "}
              {about.data?.host_notice ? (
                <span data-testid="host-notice">{about.data.host_notice}</span>
              ) : (
                "Whoever runs this server may keep records of their own."
              )}
            </li>
            <li>There are no accounts, advertising or tracking. Faces and plates are not read.</li>
          </ul>
        </Part>

        <Part title="Limits">
          <ul className="grid list-disc gap-2 pl-5">
            {about.data && (
              <li data-testid="capacity">
                {about.data.max_live_sessions === 1
                  ? "One live session runs at a time on this server."
                  : `At most ${about.data.max_live_sessions} live sessions run at a time on this server.`}{" "}
                {minutes && `Each ends after ${Math.round(minutes)} minutes.`}
              </li>
            )}
            <li>Videos may last 5 minutes and have 100 MB and 1920x1080 pixels.</li>
            <li>
              Use a current version of Chrome, Edge, Firefox or Safari. It has not been tested on
              real phones.
            </li>
          </ul>
        </Part>

        <Part title="Credits">
          <p>
            Sample video:{" "}
            <a
              className={link}
              href="https://commons.wikimedia.org/wiki/File:Berlin_Bundesautobahn_100_2026-03-25_mov01.webm"
            >
              Berlin Bundesautobahn 100
            </a>{" "}
            by LarsMueller, CC0, made smaller and without sound. Detector: YOLO26n by Ultralytics,
            AGPL-3.0.
          </p>
        </Part>
      </main>
    </div>
  );
}

function Part({ title, children }: { title: string; children: ReactNode }) {
  return (
    <section className="grid gap-2">
      <h2 className="text-base font-semibold">{title}</h2>
      {children}
    </section>
  );
}
