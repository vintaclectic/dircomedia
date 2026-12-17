import { redirect } from "next/navigation";

/** The library now shows every broadcast, so the separate archive is gone. */
export default function ArchivePage() {
  redirect("/content");
}
