import type { Metadata } from "next";
import localFont from "next/font/local";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import "./globals.css";

const serif = localFont({
  src: [
    { path: "./fonts/instrument-serif-latin.woff2", weight: "400", style: "normal" },
    { path: "./fonts/instrument-serif-italic-latin.woff2", weight: "400", style: "italic" },
  ],
  variable: "--face-display",
  display: "swap",
});
const sans = localFont({
  src: "./fonts/inter-latin.woff2", weight: "100 900", variable: "--face-sans", display: "swap",
});

export const metadata: Metadata = {
  title: { default: "DirCo Media · Campaign desk", template: "%s · DirCo Media" },
  description: "Campaign review, production and publishing for DirCo Media.",
  icons: { icon: "/dirco-logo.svg", shortcut: "/dirco-logo.svg", apple: "/dirco-logo.svg" },
};

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${serif.variable} ${sans.variable}`}>
      <body>
        <a className="skip-link" href="#workspace">Skip to workspace</a>
        <WorkspaceNav />
        <main id="workspace" tabIndex={-1}>{children}</main>
      </body>
    </html>
  );
}
