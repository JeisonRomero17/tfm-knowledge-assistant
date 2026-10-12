
import { useState } from "react";

import {
  confirmMondayPendingQuery,
  type MondayPendingConfirmation,
  type MondayConfirmationResult,
} from "../services/api";

interface MondayConfirmationProps {
  confirmation: MondayPendingConfirmation;
  conversationId: string;

  // Informa al componente padre cuando el backend
  // confirma correctamente la selección.
  onConfirmed: (result: MondayConfirmationResult) => void;
}

export default function MondayConfirmation({
  confirmation,
  conversationId,
  onConfirmed,
}: MondayConfirmationProps) {
  // Inicialmente seleccionamos las opciones
  // sugeridas por el asistente.
  const [selectedIds, setSelectedIds] = useState<string[]>(
    () =>
      confirmation.options
        .filter((option) => option.suggested)
        .map((option) => option.id),
  );

  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");
  const [confirmed, setConfirmed] = useState(false);

  // Permite aceptar o quitar cualquier estado.
  // No depende del nombre de la columna.
  function toggleOption(optionId: string) {
    if (submitting || confirmed) return;

    setSelectedIds((previous) =>
      previous.includes(optionId)
        ? previous.filter((id) => id !== optionId)
        : [...previous, optionId],
    );
  }

  async function handleConfirm() {
    if (submitting || confirmed || selectedIds.length === 0) {
      return;
    }

    setSubmitting(true);
    setError("");

    try {
      // Únicamente enviamos los IDs seleccionados.
      // El plan original permanece en PostgreSQL.
      const result = await confirmMondayPendingQuery(
        confirmation.request_id,
        conversationId,
        selectedIds,
      );

      setConfirmed(true);
      onConfirmed(result);
    } catch (err) {
      setError(
        err instanceof Error
          ? err.message
          : "No se pudo confirmar la selección.",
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
        Para interpretar <strong>{confirmation.requested_term}</strong>
        {" "}en el proyecto{" "}
        <strong>{confirmation.project}</strong>,
        selecciona los valores que deseas considerar.
      </p>

      <div className="monday-confirmation-column">
        <strong>{confirmation.column.name}</strong>
        <span>Valores disponibles en Monday</span>
      </div>

      <fieldset
        className="monday-confirmation-options"
        disabled={submitting || confirmed}
      >
        <legend>Selecciona uno o varios valores</legend>

        {confirmation.options.map((option) => (
          <label
            key={option.id}
            className="monday-confirmation-option"
          >
            <input
              type="checkbox"
              checked={selectedIds.includes(option.id)}
              onChange={() => toggleOption(option.id)}
            />

            <span>{option.name}</span>

            {option.suggested && (
              <small>Sugerido</small>
            )}
          </label>
        ))}
      </fieldset>

      {error && (
        <p className="monday-confirmation-error" role="alert">
          {error}
        </p>
      )}

      {confirmed ? (
        <p className="monday-confirmation-success" role="status">
          Selección confirmada correctamente.
        </p>
      ) : (
        <button
          type="button"
          className="monday-confirmation-button"
          onClick={handleConfirm}
          disabled={submitting || selectedIds.length === 0}
        >
          {submitting
            ? "Confirmando..."
            : "Confirmar selección"}
        </button>
      )}

      <p className="monday-confirmation-note">
        Esta selección se utilizará únicamente para la
        consulta actual. No modificará las reglas
        empresariales permanentes.
      </p>
    </section>
  );
}
