import { useState } from "react";
import { CalendarDays, Plus, X } from "lucide-react";
import { api } from "../services/api";
import { useFetch } from "../hooks/useFetch";
import PageHeader from "../components/shared/PageHeader";
import DataTable from "../components/shared/DataTable";
import ConfirmDialog from "../components/shared/ConfirmDialog";
import StatusBadge from "../components/shared/StatusBadge";
import { EmptyState, ErrorState } from "../components/shared/State";
import { Button, IconButton } from "../components/ui";
import { useToast } from "../components/ui/Toast";
import { formatDay, todayIso } from "../lib/format";
import LeaveRequestDialog from "../features/leave/LeaveRequestDialog";

const canCancel = (r) => r.status === "pending" || (r.status === "approved" && r.start_date > todayIso());

function Balances({ balances }) {
  if (!balances.length) return null;
  return (
    <div className="kpis" aria-label="Leave balances">
      {balances.map((b) => (
        <div key={b.leave_type_id} className="card kpi">
          <div className="kpi-icon"><CalendarDays size={18} aria-hidden="true" /></div>
          <div>
            <div className="kpi-value">{b.remaining ?? "∞"}</div>
            <div className="kpi-label">{b.leave_type}{b.is_paid ? "" : " (unpaid)"}</div>
            <div className="kpi-hint">
              {b.allowance === null ? `${b.used} used` : `of ${b.allowance} left · ${b.used} used`}{b.pending ? ` · ${b.pending} pending` : ""}
            </div>
          </div>
        </div>
      ))}
    </div>
  );
}

/** Self-service: my balances, my requests, request and cancel leave. */
export default function MyLeave() {
  const toast = useToast();
  const thisYear = new Date().getFullYear();
  const [year, setYear] = useState(thisYear);
  const [dialog, setDialog] = useState(null); // { type: 'request' } | { type: 'cancel', request }
  const { data, error, loading, refetch } = useFetch((s) => api.me.leave({ year }, s), [year]);
  const { data: types } = useFetch((s) => api.leave.types({}, s), []);
  const close = () => setDialog(null);

  async function cancel(r) {
    try {
      await api.me.cancelLeave(r.id);
      toast.success("Your leave request was cancelled.");
      refetch();
    } catch (e) {
      toast.error(e.message);
    }
    close();
  }

  const requestButton = (<>
    <select className="select" aria-label="Balance year" value={year} onChange={(e) => setYear(Number(e.target.value))}>
      {[thisYear - 1, thisYear, thisYear + 1].map((y) => <option key={y} value={y}>{y}</option>)}
    </select>
    <Button variant="primary" icon={Plus} disabled={!types?.length || !data} onClick={() => setDialog({ type: "request" })}>Request leave</Button>
  </>);

  if (error?.code === "no_employee_record") {
    return (<><PageHeader title="My leave" />
      <div className="card"><EmptyState icon={CalendarDays} title="No employee record linked" message={error.message} /></div></>);
  }

  const columns = [
    { key: "leave_type", header: "Type", render: (r) => <>{r.leave_type}<div className="cell-sub">{r.id}</div></> },
    { key: "dates", header: "Dates", render: (r) => <>{formatDay(r.start_date)} – {formatDay(r.end_date)}</> },
    { key: "days", header: "Days", align: "right", render: (r) => <span className="mono">{r.days}</span> },
    { key: "status", header: "Status", render: (r) => (
      <><StatusBadge status={r.status} />
        {(r.decision_note || r.decided_by) && <div className="cell-sub">{r.decided_by}{r.decision_note ? `: “${r.decision_note}”` : ""}</div>}</>
    ) },
    { key: "actions", header: <span className="sr-only">Actions</span>, render: (r) => canCancel(r) && (
      <div className="cell-actions"><IconButton icon={X} danger label={`Cancel request ${r.id}`} onClick={() => setDialog({ type: "cancel", request: r })} /></div>
    ) },
  ];

  return (
    <>
      <PageHeader title="My leave" description={`Your balances for ${year} and all your leave requests.`} actions={requestButton} />
      {error ? <div className="card"><ErrorState error={error} onRetry={refetch} /></div> : (
        <>
          {data && <Balances balances={data.balances} />}
          <section className="card" aria-labelledby="h-my-requests">
            <div className="card-head"><h2 id="h-my-requests">My requests</h2></div>
            <DataTable caption="My leave requests" columns={columns} rows={data?.requests ?? null} loading={loading}
              empty={<EmptyState icon={CalendarDays} title="No leave requests yet" message="Requests you send appear here with their status." />} />
          </section>
        </>
      )}
      {dialog?.type === "request" && (
        <LeaveRequestDialog types={types} balances={year === thisYear ? data.balances : []} onClose={close} onSaved={() => { close(); refetch(); }} />
      )}
      {dialog?.type === "cancel" && (
        <ConfirmDialog title="Cancel this leave request?" confirmLabel="Cancel request" onConfirm={() => cancel(dialog.request)} onClose={close}>
          <p>{dialog.request.leave_type}, {formatDay(dialog.request.start_date)} – {formatDay(dialog.request.end_date)} ({dialog.request.days} days).
            The days go back to your balance.</p>
        </ConfirmDialog>
      )}
    </>
  );
}
