export type PromptSummary = {
  slug: string; name: string; description: string; revision: number; mcp_enabled: boolean;
  created_at: number; updated_at: number;
};
export type Prompt = PromptSummary & {template: string};
export type PromptRevision = Pick<Prompt, "slug" | "name" | "description" | "revision" | "template"> & {created_at: number};
