
import { useEffect, useLayoutEffect, useRef, useState, type FormEvent } from "react";
import {
  queryAssistant,
  syncConfluence,
  getMondayPendingConfirmation,
  type MondayPendingConfirmation,
  type ConfluenceSyncResponse,
  executeMondayPendingQuery,
} from "./services/api";
import type { ClarificationReply, QueryResponse, SynthesisSource, } from "./types/api";
import SourceList from "./components/SourceList";
import ReactMarkdown from 'react-markdown'
import "./App.css";
import MondayConfirmation from "./components/MondayConfirmation";

import ConversationClarification, { type ClarificationState } from "./components/ConversationClarification";

interface ChatMessage {
  clarificationState?: ClarificationState;
  id: number;
  role: "user" | "assistant";
  content: string;
  response?: QueryResponse;
  sources?: SynthesisSource[];
  // Opciones de confirmación obtenidas desde Monday.
  confirmation?: MondayPendingConfirmation;
}

function App() {
  const [question, setQuestion] = useState("");
  const requestInFlightRef = useRef(false);
  const nextMessageIdRef = useRef(1);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  // Identificador de la conversación actual.
  // Se conserva entre preguntas y confirmaciones.
  const [conversationId, setConversationId] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  // Controla si hay una sincronización de Confluence en ejecución.
  const [syncingConfluence, setSyncingConfluence] = useState(false);

  // Guarda el resultado de la última sincronización.
  const [syncResult, setSyncResult] =
    useState<ConfluenceSyncResponse | null>(null);

  // Guarda un posible error de sincronización.
  const [syncError, setSyncError] = useState("");

  // Controla la ventana emergente de resultados.
  const [showSyncModal, setShowSyncModal] = useState(false);
  const latestQuestionRef = useRef<HTMLElement | null>(null);
  const messagesContainerRef = useRef<HTMLElement | null>(null);
  const [scrollSpacerHeight, setScrollSpacerHeight] = useState(0);

  // Referencia al botón que inicia la sincronización.
  const syncButtonRef = useRef<HTMLButtonElement>(null);

  // Referencia al botón que cierra el popup.
  const syncCloseButtonRef = useRef<HTMLButtonElement>(null);

  // Referencia al campo donde el usuario escribe su pregunta.
  const questionInputRef = useRef<HTMLTextAreaElement>(null);

    // Ajustar la altura al escribir, borrar o cambiar el ancho.
  useLayoutEffect(() => {
    const textarea = questionInputRef.current;

    if (!textarea) return;

    const resizeTextarea = () => {
      textarea.style.height = "auto";

      // scrollHeight incluye padding; añadimos los dos bordes.
      textarea.style.height = `${Math.min(
        textarea.scrollHeight + 2,
        180,
      )}px`;
    };

    resizeTextarea();

    window.addEventListener("resize", resizeTextarea);

    return () => {
      window.removeEventListener("resize", resizeTextarea);
    };
  }, [question]);

  // Controla el teclado y el foco mientras el popup está abierto.
  useEffect(() => {
    if (!showSyncModal) return;

    // Coloca el foco en el botón "Cerrar" al abrir el popup.
    syncCloseButtonRef.current?.focus();

    function handleModalKeyDown(event: KeyboardEvent) {
      // Permite cerrar el popup presionando Escape.
      if (event.key === "Escape") {
        event.preventDefault();
        setShowSyncModal(false);
        return;
      }

      // Impide que Tab lleve el foco fuera del popup.
      if (event.key === "Tab") {
        event.preventDefault();
        syncCloseButtonRef.current?.focus();
      }
    }

    document.addEventListener("keydown", handleModalKeyDown);

    return () => {
      document.removeEventListener("keydown", handleModalKeyDown);

      // Al cerrar el popup, prepara el chat para una nueva pregunta.
      questionInputRef.current?.focus();
    };
  }, [showSyncModal]);

  useEffect(() => {
    if (!loading) return;

    const container = messagesContainerRef.current;
    const question = latestQuestionRef.current;

    if (!container || !question) return;

    const updateScroll = () => {
        const containerHeight = container.clientHeight;
        const questionHeight = question.offsetHeight;

        const spacerHeight = Math.max(
        0,
        containerHeight - questionHeight - 80
        );

        setScrollSpacerHeight(spacerHeight);

        requestAnimationFrame(() => {
        const containerRect = container.getBoundingClientRect();
        const questionRect = question.getBoundingClientRect();

        const targetScroll =
            container.scrollTop +
            questionRect.top -
            containerRect.top -
            24;

        container.scrollTo({
            top: Math.max(0, targetScroll),
            behavior: "smooth",
        });
        });
    };

    updateScroll();

    const observer = new ResizeObserver(updateScroll);
    observer.observe(container);

    return () => observer.disconnect();
  }, [loading]);

  async function handleConfluenceSync() {
    // Evita ejecutar la sincronización mientras existe
    // otra operación en curso.
    if (syncingConfluence || loading || requestInFlightRef.current) return;

    setSyncingConfluence(true);
    setSyncResult(null);
    setSyncError("");
    setShowSyncModal(false);

    try {
      // Ejecuta la sincronización incremental.
      const result = await syncConfluence();

      // Guarda la respuesta completa del backend.
      setSyncResult(result);

    } catch (error) {
      setSyncError(
        error instanceof Error
          ? error.message
          : "Ocurrió un error al sincronizar Confluence."
      );

    } finally {
      // Oculta el reloj de arena y presenta el resultado.
      setSyncingConfluence(false);
      setShowSyncModal(true);
    }
  }
  
  
    async function handleMondayConfirmed(
    requestId: string,
    confirmedConversationId: string,
  ) {
    if (requestInFlightRef.current || loading || syncingConfluence) return;
    requestInFlightRef.current = true;
    setLoading(true);

    try {
      const result = await executeMondayPendingQuery(
        requestId,
        confirmedConversationId,
      );

      const answer =
        result.answer ??
        (typeof result.error?.message === "string"
          ? result.error.message
          : "No se pudo completar la consulta.");

      setMessages((previous) => [
        ...previous,
        {
          id: nextMessageIdRef.current++,
          role: "assistant",
          content: answer,
          response: result,
        },
      ]);
    } catch (error) {
      setMessages((previous) => [
        ...previous,
        {
          id: nextMessageIdRef.current++,
          role: "assistant",
          content:
            error instanceof Error
              ? error.message
              : "No se pudo ejecutar la consulta confirmada.",
        },
      ]);
    } finally {
      requestInFlightRef.current = false;
      setLoading(false);
    }
  }

  const activeClarificationMessage = [...messages].reverse().find(
    (message) => message.response?.status === "clarification_required"
      && message.response.clarification && message.clarificationState === "pending",
  );

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    await sendQuestion(question);
  }

  async function sendQuestion(value: string, reply?: ClarificationReply) {
    const text = value.trim();
    if (!text || loading || syncingConfluence || requestInFlightRef.current) return;
    const pending = activeClarificationMessage?.response?.clarification;
    if (reply && pending?.id !== reply.clarification_id) return;
    const clarificationReply = reply ?? (pending ? { clarification_id: pending.id } : undefined);
    requestInFlightRef.current = true;

    setMessages((previous) => [
      ...previous,
      {
        id: nextMessageIdRef.current++,
        role: "user",
        content: text,
      },
    ]);

    setQuestion("");
    setLoading(true);

    try {
      const response = await queryAssistant(
        text,
        conversationId ?? undefined,
        clarificationReply,
      );

      // Guardamos el identificador devuelto por FastAPI.
      // La primera pregunta recibe un UUID nuevo del backend.
      if (response.conversation_id) {
        setConversationId(response.conversation_id);
      }

      let confirmation: MondayPendingConfirmation | undefined;

      // Cuando el backend detecta una ambigüedad,
      // recuperamos las opciones reales de Monday.
      if (
        response.status === "confirmation_required" &&
        response.request_id &&
        response.conversation_id
      ) {
        try {
          confirmation = await getMondayPendingConfirmation(
            response.request_id,
            response.conversation_id,
          );
        } catch (error) {
          console.error(
            "No se pudieron recuperar las opciones de Monday:",
            error,
          );
        }
      }

      setMessages((previous) => [
        ...previous.map((message) => message.clarificationState === "pending"
          ? { ...message, clarificationState: response.status === "clarification_required" ? "replaced" as const : "resolved" as const }
          : message),
        {
          id: nextMessageIdRef.current++,
          role: "assistant",
          content: response.answer ?? "No se obtuvo una respuesta.",
          response,
          confirmation,
          clarificationState: response.status === "clarification_required" ? "pending" : undefined,
        },
      ]);
    } catch (error) {
      if (error instanceof Error && "status" in error && error.status === 409) {
        setMessages((previous) => previous.map((message) => message.clarificationState === "pending"
          ? { ...message, clarificationState: "replaced" as const } : message));
      }
      setMessages((previous) => [
        ...previous,
        {
          id: nextMessageIdRef.current++,
          role: "assistant",
          content:
            error instanceof Error
              ? error.message
              : "Ocurrió un error inesperado.",
        },
      ]);
    } finally {
      requestInFlightRef.current = false;
      setLoading(false);
    }
  }

  const lastUserMessageId = [...messages]
    .reverse()
    .find((message) => message.role === "user")?.id;
    
  return (
    <div className="app">
      {sidebarOpen && (
        <button
            type="button"
            className="sidebar-overlay"
            aria-label="Cerrar menú lateral"
            onClick={() => setSidebarOpen(false)}
        />
        )}

        <aside
        id="main-sidebar"
        className={`sidebar ${sidebarOpen ? "sidebar-open" : ""}`}
        >
        <div className="sidebar-heading">
            <h2>Knowledge Assistant</h2>

            <button
            type="button"
            className="sidebar-close"
            aria-label="Cerrar menú"
            onClick={() => setSidebarOpen(false)}
            >
            ✕
            </button>
        </div>

        <button
          className="new-chat"
          onClick={() => {
            if (requestInFlightRef.current) return;
            setMessages([]);
            setConversationId(null);
            setScrollSpacerHeight(0);
            setSidebarOpen(false);
          }}
          disabled={loading || syncingConfluence}
        >
          + Nueva conversación
        </button>

        <div className="sidebar-section">
          <h3>Fuentes de conocimiento</h3>

          <p>📄 Confluence</p>

          <button
            ref={syncButtonRef}
            type="button"
            className="confluence-sync-button"
            onClick={handleConfluenceSync}
            disabled={syncingConfluence || loading}
          >
            {syncingConfluence
              ? "⏳ Sincronizando..."
              : "🔄 Sincronizar Confluence"}
          </button>

        <p>📋 Monday</p>
        <p>🗄️ PostgreSQL</p>
      </div>
      </aside>

      <main className="chat">
        <header className="chat-header">
        <div className="chat-header-left">
            <button
            type="button"
            className="menu-toggle"
            aria-label="Abrir menú"
            aria-controls="main-sidebar"
            aria-expanded={sidebarOpen}
            onClick={() => setSidebarOpen(true)}
            >
            ☰
            </button>

            <h1>Asistente de conocimiento corporativo</h1>
        </div>

        <span>Prototipo TFM</span>
        </header>

        <section className="messages" ref={messagesContainerRef}>
          {messages.length === 0 && (
            <div className="welcome">
              <h2>¿En qué puedo ayudarte?</h2>
              <p>
                Consulta información sobre proyectos, documentos,
                tareas y datos operativos.
              </p>
            </div>
          )}

          {messages.map((message) => (
            <article
                key={message.id}
                ref={
                    message.role === "user" && message.id === lastUserMessageId
                        ? latestQuestionRef
                        : null
                }
                className={`message ${message.role}`}
            >
              <div className="message-content">
                <strong>
                  {message.role === "user" ? "Tú" : "Asistente"}
                </strong>

                {message.role === "assistant" ? (
                    <div className="answer-markdown">
                        <ReactMarkdown>{message.response?.clarification?.message ?? message.content}</ReactMarkdown>
                    </div>
                    ) : (
                    <p>{message.content}</p>
                )}

                {message.response?.status === "clarification_required" && message.response.clarification && (
                  <ConversationClarification
                    clarification={message.response.clarification}
                    state={message.clarificationState ?? "replaced"}
                    disabled={loading || syncingConfluence}
                    onChoose={(optionId, label) => {
                      void sendQuestion(label, {
                        clarification_id: message.response!.clarification!.id,
                        clarification_option_id: optionId,
                      });
                    }}
                    onCustom={(text) => {
                      void sendQuestion(text, { clarification_id: message.response!.clarification!.id });
                    }}
                  />
                )}

                {message.response?.status === "clarification_required" && !message.response.clarification && (
                  <p className="clarification-hint">Escribe tu aclaración en el campo del chat para continuar.</p>
                )}

                {message.confirmation && conversationId && (
                <MondayConfirmation
                  confirmation={message.confirmation}
                  conversationId={conversationId}
                  onConfirmed={(result) => {
                    void handleMondayConfirmed(
                      result.request_id,
                      conversationId,
                    );
                  }}
                />
                )}

                <SourceList
                  sources={
                    message.response?.sources ??
                    message.sources ??
                    []
                  }
                />

                {message.response && (
                  <>
                    {message.response.status !== "success" &&
                    message.response.status !== "confirmation_required" &&
                    message.response.status !== "clarification_required" && (
                      <p className="status">
                        Estado: {message.response.status}
                      </p>
                    )}

                    {message.response.evidence_sufficient === false && (
                      <p className="warning">
                        La evidencia disponible podría ser insuficiente.
                      </p>
                    )}
                  </>
                )}
              </div>
            </article>
          ))}

          {loading && (
            <div className="loading">
                <div className="loading-spinner" aria-hidden="true" />

                <div className="loading-content">
                <strong>Consultando fuentes de conocimiento</strong>
                <span>
                    El asistente está analizando tu pregunta y preparando
                    una respuesta basada en la información disponible.
                </span>
                </div>
            </div>
            )}
            {loading && (
            <div
                className="scroll-spacer"
                style={{ height: scrollSpacerHeight }}
                aria-hidden="true"
            />
            )}
        </section>

        <form className="chat-form" onSubmit={handleSubmit}>
          <textarea
            ref={questionInputRef}
            rows={1}
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={(event) => {
              if (
                event.key === "Enter" &&
                !event.shiftKey &&
                !event.nativeEvent.isComposing
              ) {
                event.preventDefault();
                event.currentTarget.form?.requestSubmit();
              }
            }}
            placeholder={
              syncingConfluence
                ? "Sincronización en curso..."
                : activeClarificationMessage ? "Escribe tu aclaración o una nueva pregunta..." : "Escribe tu pregunta..."
            }
            aria-label="Escribe tu pregunta"
            disabled={loading || syncingConfluence}
          />

          <button
            type="submit"
            disabled={loading || syncingConfluence || !question.trim()}
          >
            Enviar
          </button>
        </form>
            </main>

      {/* Pantalla de carga durante la sincronización */}
      {syncingConfluence && (
        <div
          className="sync-overlay"
          role="status"
          aria-live="polite"
        >
          <div className="sync-loading-card">
            <div className="sync-hourglass" aria-hidden="true">
              ⏳
            </div>

            <h2>Sincronizando Confluence</h2>

            <p>
              Estamos verificando los documentos y
              actualizando el índice de conocimiento.
            </p>

            <span>
              Por favor, espera a que termine el proceso.
            </span>
          </div>
        </div>
      )}

      {/* Ventana emergente con el resultado */}
      {showSyncModal && (
        <div className="sync-modal-backdrop">
          <div
            className="sync-modal"
            role="dialog"
            aria-modal="true"
            aria-labelledby="sync-modal-title"
          >
            <div className="sync-modal-icon">
              {syncError || (syncResult?.summary.failed ?? 0) > 0
                ? "⚠️"
                : "✅"}
            </div>

            <h2 id="sync-modal-title">
              {syncError
                ? "Error de sincronización"
                : (syncResult?.summary.failed ?? 0) > 0
                  ? "Sincronización con errores"
                  : "Sincronización finalizada"}
            </h2>

            {syncError ? (
              <p className="sync-modal-error">
                {syncError}
              </p>
            ) : syncResult ? (
              <>
                <p className="sync-modal-description">
                  Espacio: {syncResult.space.name}
                </p>

                <div className="sync-results-grid">
                  <div className="sync-result-item">
                    <strong>{syncResult.summary.new}</strong>
                    <span>Nuevas</span>
                  </div>

                  <div className="sync-result-item">
                    <strong>{syncResult.summary.updated}</strong>
                    <span>Actualizadas</span>
                  </div>

                  <div className="sync-result-item">
                    <strong>{syncResult.summary.unchanged}</strong>
                    <span>Sin cambios</span>
                  </div>

                  <div className="sync-result-item">
                    <strong>{syncResult.summary.failed}</strong>
                    <span>Errores</span>
                  </div>
                </div>
              </>
            ) : null}

            <button
              ref={syncCloseButtonRef}
              type="button"
              className="sync-modal-close"
              onClick={() => setShowSyncModal(false)}
            >
              Cerrar
            </button>
          </div>
        </div>
      )}

    </div>
  );
}

export default App;
