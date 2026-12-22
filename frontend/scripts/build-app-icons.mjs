#!/usr/bin/env node
/**
 * Draws the home-screen icons from public/dirco-logo.svg (MCT57SQ).
 *
 * Android puts a white disc behind any icon that is transparent or not marked
 * maskable, so every PNG here is opaque edge to edge. The maskable one keeps the
 * whole wheel inside the central 80% circle, the part no launcher shape cuts off.
 *
 * Run after changing the logo: node scripts/build-app-icons.mjs   (needs rsvg-convert)
 */
import { execFileSync } from "node:child_process";
import { readFileSync, mkdirSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const pub = join(dirname(fileURLToPath(import.meta.url)), "..", "public");
const BG = "#020205";
const ART_RADIUS = 182; // orbit ring, dots and their glow, in the logo's 400-unit box

const logo = readFileSync(join(pub, "dirco-logo.svg"), "utf8");
const inner = logo
  .replace(/^[\s\S]*?<svg[^>]*>/, "")
  .replace(/<\/svg>\s*$/, "")
  .replace(/<circle cx="200" cy="200" r="195"[^>]*\/>/g, "") // the disc: the square is the background now
  .replace(/<text(?=[^>]*font-size="7\.5")[\s\S]*?<\/text>/g, ""); // rim labels: unreadable at icon size

function draw(file, size, fill) {
  // `fill` = share of the half-width the art may use.
  const s = (200 * fill) / ART_RADIUS;
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400">
<rect width="400" height="400" fill="${BG}"/>
<g transform="translate(200 200) scale(${s}) translate(-200 -200)">${inner}</g></svg>`;
  execFileSync("rsvg-convert", ["-w", size, "-h", size, "-b", BG, "-o", join(pub, "icons", file)].map(String), { input: svg });
  console.log(`icons/${file} ${size}px`);
}

mkdirSync(join(pub, "icons"), { recursive: true });
draw("dircomedia-192.png", 192, 0.94);
draw("dircomedia-512.png", 512, 0.94);
draw("dircomedia-maskable-512.png", 512, 0.8);
draw("apple-touch-icon.png", 180, 0.9);
