"use client";

import { useSearchParams } from "next/navigation";
import { useCleanup } from "../cleanup-context";
import ProjectView from "./ProjectView";
import QuickResultView from "./QuickResultView";
import StartView from "./StartView";

/** /cleanup: start page or pasted-code result. /cleanup?p=<id>: an uploaded project. */
export default function CleanupView() {
  const id = useSearchParams().get("p");
  const { result } = useCleanup();
  if (id) return <ProjectView key={id} id={id} />;
  return result ? <QuickResultView result={result} /> : <StartView />;
}
