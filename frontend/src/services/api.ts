
import type { QueryRequest, QueryResponse } from "../types/api";

const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL ?? "http://localhost:8000";

export async function queryAssistant(
  question: string,
): Promise<QueryResponse> {
  const payload: QueryRequest = {
    question: question.trim(),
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
    throw new Error(
      `No se pudo consultar el asistente (HTTP ${response.status}).`,
    );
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