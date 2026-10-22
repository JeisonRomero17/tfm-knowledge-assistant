
export type QueryStatus =
  | "success"
  | "missing_capability"
  | "failed"
  | "confirmation_required"
  | "clarification_required";

export interface ClarificationReply {
  clarification_id: string;
  clarification_option_id?: string;
}

export interface ClarificationPayload {
  id: string;
  message: string;
  stage: "choose" | "specify_filters";
  options: { id: string; label: string }[];
  accepts_free_text: boolean;
}

export interface QueryRequest {
  question: string;
  clarification_id?: string;
  clarification_option_id?: string;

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
  clarification?: ClarificationPayload | null;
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
