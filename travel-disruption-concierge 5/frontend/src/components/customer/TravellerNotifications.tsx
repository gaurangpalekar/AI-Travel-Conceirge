import type { NotificationMessage } from "../../types";

function when(value: string) {
  return new Intl.DateTimeFormat("en-GB", {
    day: "numeric",
    month: "short",
    hour: "2-digit",
    minute: "2-digit",
  }).format(new Date(value));
}

function Notice({ note, latest = false }: { note: NotificationMessage; latest?: boolean }) {
  return (
    <article className={`px-5 py-4 sm:px-6 ${latest ? "bg-accent-soft/45" : "bg-linen"}`}>
      <div className="flex items-start gap-3">
        <span
          className={`mt-1.5 h-2.5 w-2.5 shrink-0 rounded-full ${
            note.status === "SENT" ? "bg-accent" : "bg-signal-amber"
          }`}
        />
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-baseline justify-between gap-2">
            <h3 className="font-display text-sm font-semibold">{note.subject}</h3>
            <time className="font-mono text-[10px] text-slate-muted">
              {when(note.created_at)}
            </time>
          </div>
          <p className="mt-1.5 whitespace-pre-line text-sm leading-relaxed text-slate">
            {note.body}
          </p>
          <p className="mt-2 font-mono text-[10px] uppercase tracking-wider text-slate-muted">
            {note.channel === "in_app" ? "Trip update" : `Sent by ${note.channel}`}
          </p>
        </div>
      </div>
    </article>
  );
}

export default function TravellerNotifications({
  notifications,
}: {
  notifications: NotificationMessage[];
}) {
  const [latest, ...older] = notifications;

  return (
    <section className="overflow-hidden rounded-2xl border border-rule bg-linen shadow-pass">
      <header className="flex items-center justify-between gap-3 border-b border-rule px-5 py-3 sm:px-6">
        <div>
          <p className="font-mono text-[10px] uppercase tracking-[0.17em] text-slate-muted">
            Notifications
          </p>
          <h2 className="font-display text-base font-semibold">Travel updates</h2>
        </div>
        <span className="rounded-full bg-strip px-2.5 py-1 font-mono text-[10px] text-slate-muted">
          {notifications.length}
        </span>
      </header>

      {!latest ? (
        <div className="px-5 py-5 sm:px-6">
          <p className="text-sm text-slate">
            No updates yet. We are monitoring this trip and will post changes here.
          </p>
        </div>
      ) : (
        <>
          <Notice note={latest} latest />
          {older.length > 0 && (
            <details className="border-t border-rule">
              <summary className="cursor-pointer px-5 py-3 font-mono text-[10px] uppercase tracking-wider text-slate-muted sm:px-6">
                Earlier updates ({older.length})
              </summary>
              <div className="divide-y divide-rule border-t border-rule">
                {older.map((note) => (
                  <Notice key={note.id} note={note} />
                ))}
              </div>
            </details>
          )}
        </>
      )}
    </section>
  );
}
