import type { Metadata } from "next";
import WorkspaceView from "@/components/WorkspaceView";

export const metadata: Metadata = { title: "Document · CodeDocs" };

export default function Page() {
  return <WorkspaceView />;
}
