import type { Metadata } from "next";
import { VideoAnalysis } from "@/components/video/video-analysis";

export const metadata: Metadata = {
  title: "RoadLens video analysis",
  description: "Count vehicles in a road video of up to 5 minutes.",
};

export default function Page() {
  return <VideoAnalysis />;
}
