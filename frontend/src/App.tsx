
import { useState, type FormEvent } from "react";
import { queryAssistant } from "./services/api";
import type { QueryResponse } from "./types/api";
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

  return (
    <div className="app">
      <aside className="sidebar">
        <h2>Knowledge Assistant</h2>

        <button
          className="new-chat"
          onClick={() => setMessages([])}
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
          <h1>Asistente de conocimiento corporativo</h1>
          <span>Prototipo TFM</span>
        </header>

        <section className="messages">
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
              className={`message ${message.role}`}
            >
              <div className="message-content">
                <strong>
                  {message.role === "user" ? "Tú" : "Asistente"}
                </strong>

                <p>{message.content}</p>

                {message.response && (
                  <>
                    {message.response.status !== "success" && (
                      <p className="status">
                        Estado: {message.response.status}
                      </p>
                    )}

                    {message.response.sources.length > 0 && (
                      <div className="sources">
                        <h4>Fuentes consultadas</h4>

                        {message.response.sources.map((source, index) => (
                          <div key={index} className="source">
                            <strong>{source.title}</strong>
                            <small>{source.source}</small>

                            {source.reference && (
                              <p>{source.reference}</p>
                            )}
                          </div>
                        ))}
                      </div>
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
              El asistente está procesando tu consulta...
            </div>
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
