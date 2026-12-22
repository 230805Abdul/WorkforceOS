import { useState } from "react";
import { CalendarCheck, Check, X } from "lucide-react";
import { api } from "../services/api";
import { usePagedFetch } from "../hooks/usePagedFetch";
import { useDebounce } from "../hooks/useDebounce";
import PageHeader from "../components/shared/PageHeader";
import FilterBar from "../components/shared/FilterBar";
import DataTable from "../components/shared/DataTable";
import StatusBadge from "../components/shared/StatusBadge";
import { EmptyState } from "../components/shared/State";
import { Button, IconButton } from "../components/ui";
import { formatDay } from "../lib/format";
import { useAuth } from "../auth/AuthContext";
import DecisionDialog from "../features/leave/DecisionDialog";
import LeaveTypesCard from "../features/leave/LeaveTypesCard";

const STATUSES = [["pending", "Pending"], ["approved", "Approved"], ["rejected", "Rejected"], ["cancelled", "Cancelled"], ["", "All statuses"]];

/** HR: everyone's leave requests (pending first by default), approve/reject, and the leave types. */
export default function LeaveRequests() {
  const { can } = useAuth();
  const canManage = can("leave:manage");
  const [query, setQuery] = useState("");
  const [status, setStatus] = useState("pending");
  const [sort, setSort] = useState("start_date");
  const [order, setOrder] = useState("asc");
  const [dialog, setDialog] = useState(null); // { request, approve }
  const search = useDebounce(query);

  const { rows, total, page, pageSize, setPage, error, loading, refetch } = usePagedFetch(
    (paging, s) => api.leave.requests({ search, status: status || undefined, sort, order, ...paging }, s), [search, status, sort, order]);

  const onSort = (key) => {
    if (key === sort) setOrder(order === "asc" ? "desc" : "asc");
    else { setSort(key); setOrder(key === "employee" ? "asc" : "desc"); }
  };

  const columns = [
    { key: "employee", header: "Employee", sortable: true, render: (r) => <>{r.employee_name}<div className="cell-sub">{r.employee_code} · {r.department}</div></> },
    { key: "leave_type", header: "Type", render: (r) => r.leave_type },
    { key: "start_date", header: "Dates", sortable: true, render: (r) => (
      <>{formatDay(r.start_date)} – {formatDay(r.end_date)}{r.reason && <div className="cell-sub" title={r.reason}>“{r.reason}”</div>}</>
    ) },
    { key: "days", header: "Days", sortable: true, align: "right", render: (r) => <span className="mono">{r.days}</span> },
    { key: "status", header: "Status", sortable: true, render: (r) => (
      <><StatusBadge status={r.status} />{r.decided_by && <div className="cell-sub">by {r.decided_by}</div>}</>
    ) },
    ...(canManage ? [{ key: "actions", header: <span className="sr-only">Actions</span>, render: (r) => r.status === "pending" && (
      <div className="cell-actions">
        <IconButton icon={Check} label={`Approve leave for ${r.employee_name}`} onClick={() => setDialog({ request: r, approve: true })} />
        <IconButton icon={X} danger label={`Reject leave for ${r.employee_name}`} onClick={() => setDialog({ request: r, approve: false })} />
      </div>
    ) }] : []),
  ];

  const filtered = !!query || status !== "pending";
  const empty = filtered ? (
    <EmptyState title="No leave requests match" action={<Button onClick={() => { setQuery(""); setStatus("pending"); }}>Clear filters</Button>} />
  ) : (
    <EmptyState icon={CalendarCheck} title="Nothing waiting for a decision" message="New leave requests from employees appear here." />
  );

  return (
    <>
      <PageHeader title="Leave requests" description="Review and decide on employees' leave. Balances update as soon as a request is approved." />
      <div className="card">
        <FilterBar search={query} onSearch={setQuery} placeholder="Search employee name or code…" searchLabel="Search leave requests"
          active={filtered} onClear={() => { setQuery(""); setStatus("pending"); }} count={total} noun="request">
          <select className="select" aria-label="Filter by status" value={status} onChange={(e) => setStatus(e.target.value)}>
            {STATUSES.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
          </select>
        </FilterBar>
        <DataTable caption="Leave requests" columns={columns} rows={rows} total={total} page={page} pageSize={pageSize} onPage={setPage}
          loading={loading} error={error} onRetry={refetch} sort={sort} order={order} onSort={onSort} empty={empty} />
      </div>
      <LeaveTypesCard canManage={canManage} />
      {dialog && <DecisionDialog request={dialog.request} approve={dialog.approve} onClose={() => setDialog(null)} onSaved={() => { setDialog(null); refetch(); }} />}
    </>
  );
}
