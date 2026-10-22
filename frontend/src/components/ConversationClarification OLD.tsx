import { useId, useState, type FormEvent } from "react";
import type { ClarificationPayload } from "../types/api";

export type ClarificationState = "pending" | "resolved" | "replaced";

interface Props {
  clarification: ClarificationPayload;
  state: ClarificationState;
  disabled: boolean;
  onChoose: (optionId: string, label: string) => void;
  onCustom: (text: string) => void;
}

export default function ConversationClarification({
  clarification, state, disabled, onChoose, onCustom,
}: Props) {
  const radioName = useId();
  const [selected, setSelected] = useState("");
  const [customText, setCustomText] = useState("");
  const inactive = disabled || state !== "pending";
  const hasOptions = clarification.stage === "choose" && clarification.options.length > 0;

  function choose(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inactive || !selected) return;
    const label = selected === "none"
      ? "Ninguna de las anteriores"
      : clarification.options.find((option) => option.id === selected)?.label;
    if (label) onChoose(selected, label);
  }

  function sendCustom(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!inactive && customText.trim()) onCustom(customText.trim());
  }

  return (
    <section className={`clarification-card clarification-${state}`} aria-label="Aclaración de la consulta">
      {state !== "pending" ? (
        <p className="clarification-state" role="status">
          {state === "resolved" ? "✓ Aclaración resuelta" : "Aclaración actualizada en el siguiente mensaje"}
        </p>
      ) : (
        <p className="clarification-hint" role="status">
          {hasOptions ? "Selecciona una opción o escribe tu aclaración." : "Escribe los filtros que quieres aplicar para continuar."}
        </p>
      )}

      {hasOptions && (
        <form onSubmit={choose}>
          <fieldset className="clarification-options" disabled={inactive}>
            <legend>¿Cómo quieres continuar?</legend>
            {[...clarification.options, { id: "none", label: "Ninguna de las anteriores" }].map((option, index) => (
              <label className={`clarification-option${selected === option.id ? " selected" : ""}`} key={option.id}>
                <input type="radio" name={radioName} value={option.id}
                  checked={selected === option.id} onChange={() => setSelected(option.id)} />
                <span>{option.id !== "none" ? `${index + 1}. ` : ""}{option.label}</span>
              </label>
            ))}
          </fieldset>
          {state === "pending" && (
            <button type="submit" className="clarification-continue" disabled={inactive || !selected}>
              Continuar
            </button>
          )}
        </form>
      )}

      {state === "pending" && clarification.accepts_free_text && (
        <form className="clarification-custom" onSubmit={sendCustom}>
          <label>
            {hasOptions ? "O describe otra selección" : "Filtros específicos"}
            <textarea rows={2} value={customText} onChange={(event) => setCustomText(event.target.value)}
              placeholder="Indica qué filtros conservar, quitar o cambiar…" disabled={inactive} />
          </label>
          <button type="submit" className="clarification-continue" disabled={inactive || !customText.trim()}>
            Enviar aclaración
          </button>
        </form>
      )}
    </section>
  );
}
