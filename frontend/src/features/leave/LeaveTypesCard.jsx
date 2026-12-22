import { useState } from "react";
import { Pencil, Plus, Trash2 } from "lucide-react";
import { api } from "../../services/api";
import { useFetch } from "../../hooks/useFetch";
import DataTable from "../../components/shared/DataTable";
import ConfirmDialog from "../../components/shared/ConfirmDialog";
import { EmptyState } from "../../components/shared/State";
import Modal from "../../components/ui/Modal";
import { Badge, Button, FormAlert, FormField, IconButton } from "../../components/ui";
import { useToast } from "../../components/ui/Toast";
import { useSubmit } from "../../hooks/useSubmit";

function LeaveTypeDialog({ type, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({
    name: type?.name ?? "", code: type?.code ?? "", limited: type ? type.days_per_year !== null : true,
    days_per_year: type?.days_per_year ?? 10, is_paid: type?.is_paid ?? true, is_active: type?.is_active ?? true,
  });
  const set = (k, v) => setForm((f) => ({ ...f, [k]: v }));

  const { submit, pending, errors, formError, formRef } = useSubmit(async () => {
    const body = { name: form.name, code: form.code, days_per_year: form.limited ? Number(form.days_per_year) : null,
      is_paid: form.is_paid, is_active: form.is_active };
    const saved = type ? await api.leave.updateType(type.id, body) : await api.leave.createType(body);
    toast.success(`“${saved.name}” was ${type ? "updated" : "created"}.`);
    onSaved(saved);
  });

  return (
    <Modal title={type ? "Edit leave type" : "New leave type"} onClose={onClose} busy={pending}
      footer={<>
        <Button onClick={onClose} disabled={pending}>Cancel</Button>
        <Button variant="primary" type="submit" form="leave-type-form" loading={pending}>{type ? "Save changes" : "Create leave type"}</Button>
      </>}>
      <form id="leave-type-form" ref={formRef} onSubmit={submit} noValidate>
        <FormAlert>{formError && !Object.keys(errors).length ? formError : ""}</FormAlert>
        <div className="form-grid">
          <FormField label="Name" required error={errors.name}>
            <input className="input" value={form.name} onChange={(e) => set("name", e.target.value)} placeholder="e.g. Parental leave" maxLength={60} />
          </FormField>
          <FormField label="Code" required error={errors.code} hint="2–20 letters, digits or _">
            <input className="input" value={form.code} onChange={(e) => set("code", e.target.value.toUpperCase())} placeholder="PARENTAL" maxLength={20} />
          </FormField>
          <FormField label="Days per year" error={errors.days_per_year} hint={form.limited ? "Working days each employee gets per calendar year" : "No yearly limit"}>
            <input className="input" type="number" min={0} max={365} disabled={!form.limited} value={form.limited ? form.days_per_year : ""}
              onChange={(e) => set("days_per_year", e.target.value)} />
          </FormField>
          <div className="field" style={{ gap: 8 }}>
            <span>Options</span>
            <label className="checkbox"><input type="checkbox" checked={!form.limited} onChange={(e) => set("limited", !e.target.checked)} /> No yearly limit</label>
            <label className="checkbox"><input type="checkbox" checked={form.is_paid} onChange={(e) => set("is_paid", e.target.checked)} /> Paid</label>
            <label className="checkbox"><input type="checkbox" checked={form.is_active} onChange={(e) => set("is_active", e.target.checked)} /> Can be requested</label>
          </div>
        </div>
      </form>
    </Modal>
  );
}

/** HR's list of leave types (annual, sick...), with create/edit/delete for leave:manage. */
export default function LeaveTypesCard({ canManage }) {
  const toast = useToast();
  const [dialog, setDialog] = useState(null); // { type: 'edit'|'delete'|'create', item? }
  const { data, loading, error, refetch } = useFetch((s) => api.leave.types({ include_inactive: true }, s), []);
  const close = () => setDialog(null);

  async function remove(t) {
    try {
      await api.leave.removeType(t.id);
      toast.success(`“${t.name}” was deleted.`);
      refetch();
    } catch (e) {
      toast.error(e.message); // in use: deactivate instead
    }
    close();
  }

  const columns = [
    { key: "name", header: "Leave type", render: (t) => <>{t.name}<div className="cell-sub mono">{t.code}</div></> },
    { key: "days_per_year", header: "Days per year", align: "right", render: (t) => <span className="mono">{t.days_per_year ?? "No limit"}</span> },
    { key: "is_paid", header: "Paid", render: (t) => (t.is_paid ? "Paid" : "Unpaid") },
    { key: "is_active", header: "Status", render: (t) => <Badge tone={t.is_active ? "success" : "neutral"}>{t.is_active ? "Active" : "Inactive"}</Badge> },
    ...(canManage ? [{ key: "actions", header: <span className="sr-only">Actions</span>, render: (t) => (
      <div className="cell-actions">
        <IconButton icon={Pencil} label={`Edit ${t.name}`} onClick={() => setDialog({ type: "edit", item: t })} />
        <IconButton icon={Trash2} danger label={`Delete ${t.name}`} onClick={() => setDialog({ type: "delete", item: t })} />
      </div>
    ) }] : []),
  ];

  return (
    <section className="card" aria-labelledby="leave-types-title" style={{ marginTop: 16 }}>
      <div className="card-head">
        <h2 id="leave-types-title">Leave types</h2>
        {canManage && <Button size="sm" icon={Plus} onClick={() => setDialog({ type: "create" })}>New leave type</Button>}
      </div>
      <DataTable caption="Leave types" columns={columns} rows={data}
        empty={<EmptyState title="No leave types yet" />} loading={loading} error={error} onRetry={refetch} />
      {(dialog?.type === "create" || dialog?.type === "edit") && (
        <LeaveTypeDialog type={dialog.item} onClose={close} onSaved={() => { close(); refetch(); }} />
      )}
      {dialog?.type === "delete" && (
        <ConfirmDialog title="Delete this leave type?" onConfirm={() => remove(dialog.item)} onClose={close}>
          <p><strong>{dialog.item.name}</strong> will be removed. A type that has been used can't be deleted: deactivate it instead.</p>
        </ConfirmDialog>
      )}
    </section>
  );
}
