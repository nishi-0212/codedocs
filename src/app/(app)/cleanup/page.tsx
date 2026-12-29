import { Suspense } from "react";
import type { Metadata } from "next";
import CleanupView from "@/components/cleanup/CleanupView";

export const metadata: Metadata = { title: "Clean up · CodeDocs" };

export default function Page() {
  return (
    <Suspense>
      <CleanupView />
    </Suspense>
  );
}
