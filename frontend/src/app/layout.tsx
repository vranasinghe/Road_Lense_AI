import type { Metadata } from "next";
import { Geist } from "next/font/google";
import { AppFooter } from "@/components/app-footer";
import { Providers } from "@/components/providers";
import "./globals.css";

const geist = Geist({ variable: "--font-geist-sans", subsets: ["latin"] });

export const metadata: Metadata = {
  title: "RoadLens live monitor",
  description: "Detect and track vehicles from a phone or laptop camera.",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="en" className={`${geist.variable} h-full antialiased`}>
      <body className="flex min-h-full flex-col">
        <Providers>
          {children}
          <AppFooter />
        </Providers>
      </body>
    </html>
  );
}
