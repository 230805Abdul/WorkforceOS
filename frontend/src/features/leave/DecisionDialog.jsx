import { useState } from "react";
import Modal from "../../components/ui/Modal";
import { Button, FormAlert, FormField } from "../../components/ui";
import { useToast } from "../../components/ui/Toast";
import { useSubmit } from "../../hooks/useSubmit";
import { api } from "../../services/api";
import { formatDay } from "../../lib/format";

/** HR approves or rejects one leave request, with an optional note to the employee. */
export default function DecisionDialog({ request, approve, onClose, onSaved }) {
  const toast = useToast();
  const [note, setNote] = useState("");
  const verb = approve ? "Approve" : "Reject";

  const { submit, pending, errors, formError, formRef } = useSubmit(async () => {
    const saved = await (approve ? api.leave.approve : api.leave.reject)(request.id, note);
    toast.success(`Leave for ${saved.employee_name} was ${saved.status}.`);
    onSaved(saved);
  });

  return (
    <Modal size="narrow" title={`${verb} leave request?`} onClose={onClose} busy={pending}
      footer={<>
        <Button onClick={onClose} disabled={pending}>Cancel</Button>
        <Button variant={approve ? "primary" : "danger"} type="submit" form="decision-form" loading={pending}>{verb}</Button>
      </>}>
      <form id="decision-form" ref={formRef} onSubmit={submit} noValidate>
        <FormAlert>{formError && !Object.keys(errors).length ? formError : ""}</FormAlert>
        <p><strong>{request.employee_name}</strong>: {request.leave_type.toLowerCase()}, {formatDay(request.start_date)} – {formatDay(request.end_date)}
          {" "}({request.days} working day{request.days === 1 ? "" : "s"}).</p>
        {request.reason && <p className="muted">“{request.reason}”</p>}
        <FormField label="Note to the employee" error={errors.note}>
          <textarea className="textarea" value={note} onChange={(e) => setNote(e.target.value)} maxLength={500} placeholder="Optional" />
        </FormField>
      </form>
    </Modal>
  );
}
