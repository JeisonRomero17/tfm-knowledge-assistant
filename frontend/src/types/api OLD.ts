
export type QueryStatus =
  | "success"
  | "missing_capability"
  | "failed"
  | "confirmation_required";

export interface QueryRequest {
  question: string;

  // Identifica la conversación actual.
  // Es opcional para permitir que el backend genere un UUID.
  conversation_id?: string;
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

  // Identificador devuelto por el backend.
  conversation_id?: string | null;

  // Solo se utiliza cuando la consulta
  // requiere confirmación del usuario.
  request_id?: string | null;

  // Proyecto relacionado con la confirmación.
  project?: string | null;
}
