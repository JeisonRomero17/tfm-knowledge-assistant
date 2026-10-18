import { useState } from "react";

import {
  confirmMondayPendingQuery,
  type MondayPendingConfirmation,
  type MondayConfirmationResult,
} from "../services/api";

type Condition =
  MondayPendingConfirmation["conditions"][number];

function conditionKey(condition: Condition) {
  return JSON.stringify([
    condition.step_id,
    condition.board_id,
    condition.column.id,
  ]);
}

interface MondayConfirmationProps {
  confirmation: MondayPendingConfirmation;
  conversationId: string;
  onConfirmed: (result: MondayConfirmationResult) => void;
}

export default function MondayConfirmation({
  confirmation,
  conversationId,
  onConfirmed,
}: MondayConfirmationProps) {
  // Los IDs de opciones se mantienen separados por columna.
  const [selectedByColumn, setSelectedByColumn] = useState<
    Record<string, string[]>
  >(() =>
    Object.fromEntries(
      confirmation.conditions.map((condition) => [
        conditionKey(condition),
        condition.options
          .filter((option) => option.suggested)
          .map((option) => option.id),
      ]),
    ),
  );

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [confirmed, setConfirmed] = useState(false);

  const complete =
    confirmation.conditions.length > 0 &&
    confirmation.conditions.every(
      (condition) =>
        (selectedByColumn[conditionKey(condition)] ?? []).length > 0,
    );

  function toggleOption(columnId: string, optionId: string) {
    if (submitting || confirmed) return;

    setSelectedByColumn((previous) => {
      const selected = previous[columnId] ?? [];

      return {
        ...previous,
        [columnId]: selected.includes(optionId)
          ? selected.filter((id) => id !== optionId)
          : [...selected, optionId],
      };
    });
  }

  async function handleConfirm() {
    if (submitting || confirmed || !complete) return;

    setSubmitting(true);
    setError("");

    try {
      const selections = confirmation.conditions.map(
        (condition) => ({
          step_id: condition.step_id,
          column_id: condition.column.id,
          label_ids:
            selectedByColumn[conditionKey(condition)] ?? [],
        }),
      );

      const result = await confirmMondayPendingQuery(
        confirmation.request_id,
        conversationId,
        selections,
      );

      setConfirmed(true);
      onConfirmed(result);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "No se pudieron confirmar las selecciones.",
      );
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <section
      className="monday-confirmation"
      aria-label="Confirmación de interpretación"
    >
      <h3>Confirmar interpretación</h3>

      <p>
        Selecciona los valores para cada proyecto y condición.
        Cada selección se aplica únicamente al paso indicado.
      </p>

      {confirmation.conditions.map((condition) => (
        <div key={conditionKey(condition)}>
          <div className="monday-confirmation-column">
            <strong>{condition.project} · {condition.column.name}</strong>
            <span>
              Para interpretar: {condition.requested_term}
            </span>
          </div>

          <fieldset
            className="monday-confirmation-options"
            disabled={submitting || confirmed}
          >
            <legend>
              {condition.column.name}: selecciona uno o varios valores
            </legend>

            {condition.options.map((option) => (
              <label
                key={option.id}
                className="monday-confirmation-option"
              >
                <input
                  type="checkbox"
                  checked={(
                    selectedByColumn[conditionKey(condition)] ?? []
                  ).includes(option.id)}
                  onChange={() =>
                    toggleOption(conditionKey(condition), option.id)
                  }
                />

                <span>{option.name}</span>

                {option.suggested && <small>Sugerido</small>}
              </label>
            ))}
          </fieldset>
        </div>
      ))}

      {error && (
        <p className="monday-confirmation-error" role="alert">
          {error}
        </p>
      )}

      {confirmed ? (
        <p className="monday-confirmation-success" role="status">
          Selecciones confirmadas correctamente.
        </p>
      ) : (
        <button
          type="button"
          className="monday-confirmation-button"
          onClick={handleConfirm}
          disabled={submitting || !complete}
        >
          {submitting ? "Confirmando..." : "Confirmar selección"}
        </button>
      )}

      <p className="monday-confirmation-note">
        Selecciona al menos un valor en cada condición de cada proyecto.
        Dentro de cada paso, las tareas deben cumplir todas las columnas
        y cualquiera de las opciones seleccionadas en cada columna.
      </p>

      <p className="monday-confirmation-note">
        Estas selecciones se utilizarán únicamente para la consulta
        actual. No modificarán las reglas empresariales permanentes.
      </p>
    </section>
  );
}