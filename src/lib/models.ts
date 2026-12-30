// Quality levels offered in the UI, and the model each AI provider uses for them.
//
// Providers retire models regularly. If you see "Model ... is not available", check
//   https://docs.together.ai/docs/deprecations and https://console.groq.com/docs/deprecations
// and update the ids below. The cleanup engine has its own: CLEANUP_TOGETHER_MODEL and CLEANUP_GROQ_MODEL.
export const MODELS = [
  { id: "best", label: "Best quality", hint: "Most thorough", together: "zai-org/GLM-5.3", groq: "openai/gpt-oss-120b" },
  { id: "fast", label: "Fast", hint: "Quicker answers", together: "zai-org/GLM-5.3-Flash", groq: "openai/gpt-oss-20b" },
] as const;

export type Provider = "together" | "groq";

export const DEFAULT_MODEL: string = MODELS[0].id;

export function isModel(v: unknown): v is string {
  return typeof v === "string" && MODELS.some((m) => m.id === v);
}

/** The provider's own model id for a quality level. */
export function providerModel(id: string, provider: Provider): string {
  return (MODELS.find((m) => m.id === id) ?? MODELS[0])[provider];
}

/** Also names the models of documents saved before the quality levels existed. */
export function modelLabel(id: string): string {
  const known = MODELS.find((m) => m.id === id)?.label;
  return known ?? ({ "openai/gpt-oss-120b": "GPT-OSS 120B", "openai/gpt-oss-20b": "GPT-OSS 20B" }[id] ?? id);
}
