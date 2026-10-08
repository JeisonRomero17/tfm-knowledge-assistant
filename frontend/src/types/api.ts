
export type QueryStatus =
  | "success"
  | "missing_capability"
  | "failed";

export interface QueryRequest {
  question: string;
}

export interface SynthesisSource {
  source: string;
  title: string;
  reference: string | null;
  metadata: Record<string, unknown>;
}

export interface QueryResponse {
  question: string;
  status: QueryStatus;
  answer: string | null;
  sources: SynthesisSource[];
  evidence_sufficient: boolean | null;
  error: Record<string, unknown> | null;
}
