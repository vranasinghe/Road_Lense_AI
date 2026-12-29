import type { Metadata } from "next";
import { About } from "@/components/about";

export const metadata: Metadata = {
  title: "About RoadLens",
  description: "What RoadLens does, how to film a road, its measured limits and your privacy.",
};

export default function Page() {
  return <About />;
}
