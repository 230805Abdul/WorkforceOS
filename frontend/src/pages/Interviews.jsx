import { useState } from "react";
import { CalendarClock, CalendarX, CheckCheck, Eye, Pencil, Plus } from "lucide-react";
import { api } from "../services/api";
import { usePagedFetch } from "../hooks/usePagedFetch";
import { useDebounce } from "../hooks/useDebounce";
import PageHeader from "../components/shared/PageHeader";
import FilterBar from "../components/shared/FilterBar";
import DataTable from "../components/shared/DataTable";
import StatusBadge from "../components/shared/StatusBadge";
import { EmptyState } from "../components/shared/State";
import { Button, IconButton } from "../components/ui";
import { useToast } from "../components/ui/Toast";
import { useAuth } from "../auth/AuthContext";
import ScheduleDialog from "../features/interviews/ScheduleDialog";
import CancelDialog from "../features/interviews/CancelDialog";
import InterviewDetails from "../features/interviews/InterviewDetails";
import { KIND_LABELS, formatSlot } from "../features/interviews/format";

const WHEN = [["upcoming", "Upcoming"], ["past", "Past"], ["all", "All dates"]];

/** Recruiting: every interview, scheduling, rescheduling, cancelling and the panel's feedback. */
export default function Interviews() {
  const { can } = useAuth();
  const toast = useToast();
  const canManage = can("interviews:manage");
  const [query, setQuery] = useState("");
  const [when, setWhen] = useState("upcoming");
  const [dialog, setDialog] = useState(null); // { type: "schedule" | "edit" | "cancel" | "view", interview }
  const search = useDebounce(query);

  const { rows, total, page, pageSize, setPage, error, loading, refetch } = usePagedFetch(
    (paging, s) => api.interviews.list({ search, when, ...paging }, s), [search, when]);
  const done = () => { setDialog(null); refetch(); };

  const complete = async (i) => {
    try {
      await api.interviews.complete(i.id);
      toast.success(`Interview with ${i.candidate_name} marked as completed.`);
      refetch();
    } catch (err) {
      toast.error(err.message);
    }
  };

  const started = (i) => new Date(i.starts_at) <= new Date();
  const columns = [
    { key: "starts_at", header: "When", render: (i) => <>{formatSlot(i.starts_at, i.ends_at)}<div className="cell-sub">{KIND_LABELS[i.kind]}</div></> },
    { key: "candidate", header: "Candidate", render: (i) => <>{i.candidate_name}<div className="cell-sub">{i.job_title}</div></> },
    { key: "panel", header: "Interviewers", render: (i) => <>{i.panel.map((p) => p.name).join(", ")}
      <div className="cell-sub">{i.feedback_count} of {i.panel.length} feedback</div></> },
    { key: "status", header: "Status", render: (i) => <StatusBadge status={i.status} /> },
    { key: "actions", header: <span className="sr-only">Actions</span>, render: (i) => (
      <div className="cell-actions">
        <IconButton icon={Eye} label={`View interview with ${i.candidate_name}`} onClick={() => setDialog({ type: "view", interview: i })} />
        {canManage && i.status === "scheduled" && <>
          <IconButton icon={Pencil} label={`Reschedule interview with ${i.candidate_name}`} onClick={() => setDialog({ type: "edit", interview: i })} />
          {started(i) && <IconButton icon={CheckCheck} label={`Mark interview with ${i.candidate_name} completed`} onClick={() => complete(i)} />}
          <IconButton icon={CalendarX} danger label={`Cancel interview with ${i.candidate_name}`} onClick={() => setDialog({ type: "cancel", interview: i })} />
        </>}
      </div>
    ) },
  ];

  const filtered = !!query || when !== "upcoming";
  const empty = filtered
    ? <EmptyState title="No interviews match" action={<Button onClick={() => { setQuery(""); setWhen("upcoming"); }}>Clear filters</Button>} />
    : <EmptyState icon={CalendarClock} title="No upcoming interviews" message="Schedule one for a candidate who has applied." />;

  return (
    <>
      <PageHeader title="Interviews" description="Schedule interviews, pick the panel and read their feedback. Times are in your time zone."
        actions={canManage && <Button variant="primary" icon={Plus} onClick={() => setDialog({ type: "schedule" })}>Schedule interview</Button>} />
      <div className="card">
        <FilterBar search={query} onSearch={setQuery} placeholder="Search candidate or job…" searchLabel="Search interviews"
          active={filtered} onClear={() => { setQuery(""); setWhen("upcoming"); }} count={total} noun="interview">
          <select className="select" aria-label="Filter by date" value={when} onChange={(e) => setWhen(e.target.value)}>
            {WHEN.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </FilterBar>
        <DataTable caption="Interviews" columns={columns} rows={rows} total={total} page={page} pageSize={pageSize} onPage={setPage}
          loading={loading} error={error} onRetry={refetch} empty={empty} />
      </div>
      {dialog?.type === "schedule" && <ScheduleDialog onClose={() => setDialog(null)} onSaved={done} />}
      {dialog?.type === "edit" && <ScheduleDialog interview={dialog.interview} onClose={() => setDialog(null)} onSaved={done} />}
      {dialog?.type === "cancel" && <CancelDialog interview={dialog.interview} onClose={() => setDialog(null)} onSaved={done} />}
      {dialog?.type === "view" && <InterviewDetails interview={dialog.interview} onClose={() => setDialog(null)} />}
    </>
  );
}
