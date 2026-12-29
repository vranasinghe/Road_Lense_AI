import type { Metadata } from "next";
import { HistoryView } from "@/components/history/history-view";

export const metadata: Metadata = {
  title: "RoadLens history",
  description: "Traffic counts from earlier monitoring sessions.",
};

export default function Page() {
  return <HistoryView />;
}
