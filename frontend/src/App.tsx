
import { useEffect, useRef, useState, type FormEvent } from "react";
import { queryAssistant } from "./services/api";
import type { QueryResponse } from "./types/api";
import SourceList from "./components/SourceList";
import ReactMarkdown from 'react-markdown'
import "./App.css";

interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  content: string;
  response?: QueryResponse;
}

function App() {
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [loading, setLoading] = useState(false);
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const latestQuestionRef = useRef<HTMLElement | null>(null);
  const messagesContainerRef = useRef<HTMLElement | null>(null);
  const [scrollSpacerHeight, setScrollSpacerHeight] = useState(0);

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


  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();

    const text = question.trim();

    if (!text || loading) return;

    setMessages((previous) => [
      ...previous,
      {
        id: Date.now(),
        role: "user",
        content: text,
      },
    ]);

    setQuestion("");
    setLoading(true);

    try {
      const response = await queryAssistant(text);

      setMessages((previous) => [
        ...previous,
        {
          id: Date.now() + 1,
          role: "assistant",
          content: response.answer ?? "No se obtuvo una respuesta.",
          response,
        },
      ]);
    } catch (error) {
      setMessages((previous) => [
        ...previous,
        {
          id: Date.now() + 1,
          role: "assistant",
          content:
            error instanceof Error
              ? error.message
              : "Ocurrió un error inesperado.",
        },
      ]);
    } finally {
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
            setMessages([]);
            setScrollSpacerHeight(0);
            setSidebarOpen(false);
            }}
          disabled={loading}
        >
          + Nueva conversación
        </button>

        <div className="sidebar-section">
          <h3>Fuentes de conocimiento</h3>
          <p>📄 Confluence</p>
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
                        <ReactMarkdown>{message.content}</ReactMarkdown>
                    </div>
                    ) : (
                    <p>{message.content}</p>
                )}

                {message.response && (
                  <>
                    {message.response.status !== "success" && (
                      <p className="status">
                        Estado: {message.response.status}
                      </p>
                    )}

                    <SourceList sources={message.response.sources} />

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
          <input
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            placeholder="Escribe tu pregunta..."
            disabled={loading}
          />

          <button type="submit" disabled={loading || !question.trim()}>
            Enviar
          </button>
        </form>
      </main>
    </div>
  );
}

export default App;
