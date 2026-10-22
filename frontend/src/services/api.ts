
import type { ClarificationReply, QueryRequest, QueryResponse } from "../types/api";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";


export async function queryAssistant(
  question: string,
  conversationId?: string,
  clarificationReply?: ClarificationReply,
): Promise<QueryResponse> {
  const payload: QueryRequest = {
    question: question.trim(),
    ...(clarificationReply ?? {}),

    // Reutilizamos el identificador cuando existe.
    // Si no existe, el backend generará uno nuevo.
    ...(conversationId
      ? { conversation_id: conversationId }
      : {}),
  };

  if (!payload.question) {
    throw new Error("Debes escribir una pregunta.");
  }

  const response = await fetch(`${API_BASE_URL}/api/query`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    const error = await response.json().catch(() => null);
    throw Object.assign(new Error(
      typeof error?.detail === "string"
        ? error.detail
        : `No se pudo consultar el asistente (HTTP ${response.status}).`,
    ), { status: response.status });
  }

  return (await response.json()) as QueryResponse;
}


// Resumen devuelto por la sincronización incremental de Confluence.
export interface ConfluenceSyncResponse {
  space: {
    id: string;
    key: string;
    name: string;
  };
  summary: {
    new: number;
    updated: number;
    deleted: number;
    unchanged: number;
    succeeded: number;
    failed: number;
  };
}

// Ejecuta la sincronización incremental de Confluence.
export async function syncConfluence(): Promise<ConfluenceSyncResponse> {
  const response = await fetch(`${API_BASE_URL}/api/confluence/sync`, {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
  });

  if (!response.ok) {
    throw new Error(
      `No se pudo sincronizar Confluence (HTTP ${response.status}).`
    );
  }

  return (await response.json()) as ConfluenceSyncResponse;
}


/**
 * Opción de una columna status de Monday.
 * Los valores provienen dinámicamente del backend.
 */
export interface MondayConfirmationOption {
  id: string;
  name: string;
  suggested: boolean;
}

/**
 * Información que React necesita para mostrar
 * una solicitud de confirmación pendiente.
 */
export interface MondayPendingConfirmation {
  request_id: string;
  status: "confirmation_required";
  project: string;
  projects: string[];
  original_question: string;
  conditions: Array<{
    step_id: string;
    project: string;
    board_id: string;
    requested_term: string;
    column: {
      id: string;
      name: string;
      type: string;
    };
    options: MondayConfirmationOption[];
  }>;
  expires_at: string;
}
/**
 * Resultado devuelto cuando el usuario confirma
 * o corrige los estados seleccionados.
 */
export interface MondayColumnSelection {
  step_id: string;
  column_id: string;
  label_ids: string[];
}

export interface MondayConfirmedColumnSelection
  extends MondayColumnSelection {
  status: string;
  column_name: string;
  label_names: string[];
  requested_term: string;
}

export interface MondayConfirmationResult {
  status: "confirmed";
  request_id: string;
  project: string;
  original_question: string;
  confirmed_selection: {
    status: "confirmed";
    selections: MondayConfirmedColumnSelection[];
    persist_as_business_rule: false;
  };
  query_plan: Record<string, unknown>;
}

/**
 * Obtiene una solicitud de confirmación.
 *
 * El backend devuelve las opciones de Monday,
 * pero mantiene el plan interno en PostgreSQL.
 */
export async function getMondayPendingConfirmation(
  requestId: string,
  conversationId: string,
): Promise<MondayPendingConfirmation> {
  const params = new URLSearchParams({
    conversation_id: conversationId,
  });

  const response = await fetch(
    `${API_BASE_URL}/api/monday/pending/${encodeURIComponent(requestId)}?${params.toString()}`,
  );

  if (!response.ok) {
    throw new Error(
      `No se pudo recuperar la confirmación (HTTP ${response.status}).`,
    );
  }

  return (await response.json()) as MondayPendingConfirmation;
}

/**
 * Envía los estados seleccionados explícitamente
 * por el usuario.
 *
 * No modifica reglas empresariales permanentes.
 * Todavía no ejecuta la consulta original.
 */
export async function confirmMondayPendingQuery(
  requestId: string,
  conversationId: string,
  selections: MondayColumnSelection[],
): Promise<MondayConfirmationResult> {
  if (
    selections.length === 0 ||
    selections.some((selection) => selection.label_ids.length === 0)
  ) {
    throw new Error(
      "Debes seleccionar al menos un valor en cada columna.",
    );
  }

  const response = await fetch(
    `${API_BASE_URL}/api/monday/pending/${encodeURIComponent(requestId)}/confirm`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        conversation_id: conversationId,
        selections,
      }),
    },
  );

  if (!response.ok) {
    throw new Error(
      `No se pudo confirmar la selección (HTTP ${response.status}).`,
    );
  }

  return (await response.json()) as MondayConfirmationResult;
}


/**
 * Resultado de una consulta Monday ejecutada
 * después de confirmar sus filtros ambiguos.
 */
export interface MondayExecutionResult extends QueryResponse {
  project: string;
  projects: string[];
  original_question: string;

  count: number | null;
  items: Array<{
    id: string;
    name: string;
    [key: string]: unknown;
  }>;
  filters: Array<{
    column_id: string;
    label_ids: string[];
  }>;

  monday_results: Array<{
    step_id: string;
    project: string;
    board_id: string;
    status: string;
    count: number | null;
    items: Array<{
      id: string;
      name: string;
      [key: string]: unknown;
    }>;
    filters: Array<{
      column_id: string;
      label_ids: string[];
    }>;
  }>;
}

/**
 * Ejecuta una consulta previamente confirmada.
 *
 * El backend recupera el plan almacenado en PostgreSQL
 * y aplica todos los filtros, incluidos los resueltos
 * automáticamente y los confirmados por el usuario.
 */
export async function executeMondayPendingQuery(
  requestId: string,
  conversationId: string,
): Promise<MondayExecutionResult> {
  const response = await fetch(
    `${API_BASE_URL}/api/monday/pending/${encodeURIComponent(requestId)}/execute`,
    {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
      },
      body: JSON.stringify({
        conversation_id: conversationId,
      }),
    },
  );

  if (!response.ok) {
    throw new Error(
      `No se pudo ejecutar la consulta confirmada (HTTP ${response.status}).`,
    );
  }

  return (await response.json()) as MondayExecutionResult;
}
