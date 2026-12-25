import { useState } from "react";
import { CalendarClock, MessageSquarePlus, Pencil } from "lucide-react";
import { api } from "../services/api";
import { useFetch } from "../hooks/useFetch";
import PageHeader from "../components/shared/PageHeader";
import DataTable from "../components/shared/DataTable";
import StatusBadge from "../components/shared/StatusBadge";
import { EmptyState } from "../components/shared/State";
import { Badge, Button } from "../components/ui";
import { useAuth } from "../auth/AuthContext";
import FeedbackDialog from "../features/interviews/FeedbackDialog";
import { KIND_LABELS, RECOMMENDATION_LABELS, RECOMMENDATION_TONE, formatSlot, isUrl } from "../features/interviews/format";

/** The interviews I'm on, and my own feedback for them. */
export default function MyInterviews() {
  const { user } = useAuth();
  const [when, setWhen] = useState("upcoming");
  const [editing, setEditing] = useState(null);
  const { data, error, loading, refetch } = useFetch((s) => api.me.interviews({ when }, s), [when]);

  const mineOf = (i) => i.panel.find((p) => p.user_id === user.id);
  const canGiveFeedback = (i) => i.status !== "cancelled" && new Date(i.starts_at) <= new Date();

  const columns = [
    { key: "starts_at", header: "When", render: (i) => <>{formatSlot(i.starts_at, i.ends_at)}<div className="cell-sub">{KIND_LABELS[i.kind]}</div></> },
    { key: "candidate", header: "Candidate", render: (i) => <>{i.candidate_name}<div className="cell-sub">{i.job_title}</div></> },
    { key: "location", header: "Where", render: (i) => (isUrl(i.location)
      ? <a href={i.location} target="_blank" rel="noreferrer">Join link</a> : i.location || <span className="muted">—</span>) },
    { key: "with", header: "With", render: (i) => i.panel.filter((p) => p.user_id !== user.id).map((p) => p.name).join(", ") || <span className="muted">Just you</span> },
    { key: "status", header: "Status", render: (i) => <StatusBadge status={i.status} /> },
    { key: "feedback", header: "My feedback", render: (i) => {
      const mine = mineOf(i);
      if (mine?.submitted_at) return <span className="feedback-head">
        <Badge tone={RECOMMENDATION_TONE[mine.recommendation]}>{RECOMMENDATION_LABELS[mine.recommendation]}</Badge>
        {canGiveFeedback(i) && <Button size="sm" icon={Pencil} onClick={() => setEditing(i)}>Edit</Button>}</span>;
      return canGiveFeedback(i)
        ? <Button size="sm" variant="primary" icon={MessageSquarePlus} onClick={() => setEditing(i)}>Give feedback</Button>
        : <span className="muted">After the interview</span>;
    } },
  ];

  return (
    <>
      <PageHeader title="My interviews" description="Interviews you're on. Your feedback is only visible to the hiring team, not to other interviewers." />
      <div className="card">
        <div className="card-head">
          <select className="select" aria-label="Show" value={when} onChange={(e) => setWhen(e.target.value)}>
            <option value="upcoming">Upcoming</option><option value="past">Past</option><option value="all">All</option>
          </select>
        </div>
        {notesFor(data)}
        <DataTable caption="My interviews" columns={columns} rows={data} loading={loading} error={error} onRetry={refetch}
          empty={<EmptyState icon={CalendarClock} title={when === "upcoming" ? "No upcoming interviews" : "No interviews"}
            message="When you're added to an interview panel it shows up here, and you get an e-mail." />} />
      </div>
      {editing && <FeedbackDialog interview={editing} mine={mineOf(editing)} onClose={() => setEditing(null)}
        onSaved={() => { setEditing(null); refetch(); }} />}
    </>
  );
}

/** Briefing notes from the hiring team for the next interview, if any. */
function notesFor(rows) {
  const next = rows?.find((i) => i.status === "scheduled" && i.notes);
  return next ? <p className="auth-help" style={{ margin: "0 16px 12px" }}><strong>Notes for {next.candidate_name}:</strong> {next.notes}</p> : null;
}
