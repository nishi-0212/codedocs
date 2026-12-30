import { Suspense } from "react";
import type { Metadata } from "next";
import LoginView from "@/components/LoginView";

export const metadata: Metadata = { title: "Log in · CodeDocs" };

export default function Page() {
  return (
    <Suspense>
      <LoginView />
    </Suspense>
  );
}
