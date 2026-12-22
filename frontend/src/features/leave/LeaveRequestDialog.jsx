import { useState } from "react";
import Modal from "../../components/ui/Modal";
import { Button, FormAlert, FormField } from "../../components/ui";
import { useToast } from "../../components/ui/Toast";
import { useSubmit } from "../../hooks/useSubmit";
import { api } from "../../services/api";
import { todayIso } from "../../lib/format";
import { workingDays } from "./workingDays";

/** An employee asks for leave. `types` are the active leave types; `balances` the current year's balances. */
export default function LeaveRequestDialog({ types, balances, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ leave_type_id: types[0]?.id ?? "", start_date: todayIso(), end_date: todayIso(), reason: "" });
  const set = (k) => (e) => setForm((f) => ({ ...f, [k]: e.target.value, ...(k === "start_date" && f.end_date < e.target.value ? { end_date: e.target.value } : {}) }));
  const days = workingDays(form.start_date, form.end_date);
  const balance = balances.find((b) => b.leave_type_id === form.leave_type_id);

  const { submit, pending, errors, formError, formRef } = useSubmit(async () => {
    const saved = await api.me.requestLeave(form);
    toast.success(`Leave requested: ${saved.days} working day${saved.days === 1 ? "" : "s"}. HR will review it.`);
    onSaved(saved);
  });

  return (
    <Modal title="Request leave" description="Weekends are not counted. HR approves or rejects the request." onClose={onClose} busy={pending}
      footer={<>
        <Button onClick={onClose} disabled={pending}>Cancel</Button>
        <Button variant="primary" type="submit" form="leave-form" loading={pending}>Send request</Button>
      </>}>
      <form id="leave-form" ref={formRef} onSubmit={submit} noValidate>
        <FormAlert>{formError && !Object.keys(errors).length ? formError : ""}</FormAlert>
        <div className="form-grid">
          <FormField label="Leave type" required error={errors.leave_type_id} className="span-2"
            hint={balance && (balance.remaining === null ? "No yearly limit" : `${balance.remaining} of ${balance.allowance} days left this year`)}>
            <select className="select" value={form.leave_type_id} onChange={set("leave_type_id")}>
              {types.map((t) => <option key={t.id} value={t.id}>{t.name}{t.is_paid ? "" : " (unpaid)"}</option>)}
            </select>
          </FormField>
          <FormField label="First day" required error={errors.start_date}>
            <input className="input" type="date" value={form.start_date} onChange={set("start_date")} />
          </FormField>
          <FormField label="Last day" required error={errors.end_date} hint={`${days} working day${days === 1 ? "" : "s"}`}>
            <input className="input" type="date" value={form.end_date} min={form.start_date} onChange={set("end_date")} />
          </FormField>
          <FormField label="Reason" error={errors.reason} className="span-2">
            <textarea className="textarea" value={form.reason} onChange={set("reason")} maxLength={500} placeholder="Optional" />
          </FormField>
        </div>
      </form>
    </Modal>
  );
}
