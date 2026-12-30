export type PromptSummary = {
  slug: string; name: string; description: string; revision: number; mcp_enabled: boolean;
  created_at: number; updated_at: number;
};
export type Prompt = PromptSummary & {template: string; default_variables: Record<string, unknown>};
export type PromptRevision = Pick<Prompt, "slug" | "name" | "description" | "revision" | "template" | "default_variables"> & {created_at: number};

export function parseVariables(value: string): Record<string, unknown> {
  const result: unknown = JSON.parse(value.trim() || "{}");
  if (result === null || typeof result !== "object" || Array.isArray(result)) {
    throw new Error("Variables must be a JSON object.");
  }
  return result as Record<string, unknown>;
}
