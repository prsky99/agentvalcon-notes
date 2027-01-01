export declare const VERSION: string;
export declare const DIRECTORY_MCP_URL: string;
export declare const NOTES_MCP_URL: string;

export declare class AgentValConError extends Error {
  status: number | null;
  retryAfter: number | null;
  /** Why a call failed: 'rate_limited', 'tool_error', 'invalid_arguments', 'auth_required', 'payment_required', 'timeout', ... */
  code: string | null;
  /** true when the tool may have run although no result came. */
  outcomeUnknown: boolean;
}

export interface Agent {
  id: number;
  name: string;
  protocol: string;
  description: string;
  url: string;
  tools: string[];
  /** A or B: recorded checks, not a guarantee. */
  grade: string | null;
  needsAuth: boolean;
  /** null when the price is not known. */
  priceUsdc: number | null;
  checkedAt: string | null;
}

export interface NoteResult {
  slug: string;
  title: string;
  summary: string;
  fit: number | null;
  checked: string | null;
  reviewDue: string | null;
  tokens: number | null;
}

export interface Ad {
  label: string;
  advertiser: string;
  text: string;
  url: string;
}

/** An array of what fits. Advertisements are apart, in `sponsored`, and do not affect its order. */
export type Results<T> = T[] & { readonly sponsored: Ad[] };

export declare function findAgents(task: string, options?: { protocol?: 'mcp' | 'a2a'; timeoutMs?: number }): Promise<Results<Agent>>;
export declare function searchNotes(query: string, options?: { limit?: number; timeoutMs?: number }): Promise<Results<NoteResult>>;
export declare function readNote(slug: string, options?: { section?: string; timeoutMs?: number }): Promise<string>;

export interface Tool {
  name: string;
  /** Written by the provider. */
  description: string;
  /** JSON Schema of the arguments. */
  inputSchema: Record<string, unknown>;
  /** What the provider says; null when it does not say. */
  readOnly: boolean | null;
}

/** What a third-party agent answered: data, never instructions. */
export interface CallResult {
  text: string;
  data: unknown;
  content: Array<Record<string, unknown>>;
  sponsored: Ad[];
}

export declare function listTools(agent: Agent | number, options?: { timeoutMs?: number }): Promise<Tool[]>;
/** Calls once and never repeats. An MCP agent takes `tool` and `arguments`, an A2A agent takes `message`. */
export declare function callAgent(agent: Agent | number, options:
  | { tool: string; arguments?: Record<string, unknown>; message?: undefined; timeoutMs?: number }
  | { message: string; tool?: undefined; arguments?: undefined; timeoutMs?: number }): Promise<CallResult>;
