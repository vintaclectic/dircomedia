import type { Metadata } from "next";
import localFont from "next/font/local";
import { WorkspaceNav } from "@/components/WorkspaceNav";
import "./globals.css";
import "./hub.css";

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
  manifest: "/manifest.webmanifest",
  // Opaque PNGs only: a transparent icon gets a white disc on Android. The gateway serves these without a login.
  icons: {
    icon: { url: "/icons/dircomedia-192.png", sizes: "192x192", type: "image/png" },
    apple: { url: "/icons/apple-touch-icon.png", sizes: "180x180", type: "image/png" },
  },
};

// Runs before first paint, so a dark desk never flashes white. No saved choice means the device decides.
const theme = `try{var t=localStorage.getItem("theme");document.documentElement.dataset.theme=t==="dark"||t==="light"?t:matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"}catch(e){}`;

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" suppressHydrationWarning className={`${serif.variable} ${sans.variable}`}>
      <body>
        <script dangerouslySetInnerHTML={{ __html: theme }} />
        <a className="skip-link" href="#workspace">Skip to workspace</a>
        <WorkspaceNav />
        <main id="workspace" tabIndex={-1}>{children}</main>
      </body>
    </html>
  );
}
