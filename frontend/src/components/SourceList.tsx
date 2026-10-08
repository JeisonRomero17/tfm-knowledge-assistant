
import type { SynthesisSource } from "../types/api";

interface SourceListProps {
  sources: SynthesisSource[];
}

function getSourceLabel(source: string): string {
  switch (source.toLowerCase()) {
    case "confluence":
      return "Confluence";
    case "monday":
      return "Monday";
    case "postgresql":
    case "postgres":
      return "PostgreSQL";
    default:
      return source;
  }
}

function getSafeUrl(reference: string | null): string | null {
  if (!reference) return null;

  try {
    const url = new URL(reference);

    if (url.protocol === "https:" || url.protocol === "http:") {
      return url.href;
    }
  } catch {
    return null;
  }

  return null;
}

function getTaskStatus(
  metadata: Record<string, unknown>,
): string | null {
  const status = metadata.status;

  return typeof status === "string" && status.trim()
    ? status
    : null;
}

function getStatusClass(status: string): string {
  switch (status.toLowerCase()) {
    case "listo":
    case "completado":
      return "completed";

    case "en curso":
      return "in-progress";

    case "no iniciado":
      return "not-started";

    default:
      return "unknown";
  }
}

export default function SourceList({ sources }: SourceListProps) {
  if (sources.length === 0) return null;

  return (
    <details className="sources">
      <summary>
        Fuentes utilizadas ({sources.length})
      </summary>

      <div className="source-list">
        {sources.map((source, index) => {
          const url = getSafeUrl(source.reference);
          const status = getTaskStatus(source.metadata);

          return (
            <div className="source" key={index}>
              <div className="source-info">
                <strong>{source.title}</strong>

                <div className="source-tags">
                  <span className="source-type">
                    {getSourceLabel(source.source)}
                  </span>

                  {status && (
                    <span
                      className={`source-status ${getStatusClass(status)}`}
                    >
                      {status}
                    </span>
                  )}
                </div>
              </div>

              {url && (
                <a
                  href={url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="source-link"
                >
                  Abrir fuente ↗
                </a>
              )}

              {!url && source.reference && (
                <span className="source-reference">
                  {source.reference}
                </span>
              )}
            </div>
          );
        })}
      </div>
    </details>
  );
}
