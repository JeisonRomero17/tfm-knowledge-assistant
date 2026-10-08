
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
