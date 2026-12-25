import { useState } from "react";
import Modal from "../../components/ui/Modal";
import { Button, FormAlert, FormField } from "../../components/ui";
import { useToast } from "../../components/ui/Toast";
import { useSubmit } from "../../hooks/useSubmit";
import { api } from "../../services/api";
import { formatSlot } from "./format";

export default function CancelDialog({ interview, onClose, onSaved }) {
  const toast = useToast();
  const [reason, setReason] = useState("");
  const [notify, setNotify] = useState(true);

  const { submit, pending, errors, formError, formRef } = useSubmit(async () => {
    const saved = await api.interviews.cancel(interview.id, { reason, notify_candidate: notify });
    toast.success("Interview cancelled.");
    onSaved(saved);
  });

  return (
    <Modal size="narrow" title="Cancel interview?" onClose={onClose} busy={pending}
      footer={<>
        <Button onClick={onClose} disabled={pending}>Keep it</Button>
        <Button variant="danger" type="submit" form="cancel-interview-form" loading={pending}>Cancel interview</Button>
      </>}>
      <form id="cancel-interview-form" ref={formRef} onSubmit={submit} noValidate>
        <FormAlert>{formError && !Object.keys(errors).length ? formError : ""}</FormAlert>
        <p><strong>{interview.candidate_name}</strong> · {interview.job_title}<br />{formatSlot(interview.starts_at, interview.ends_at)}</p>
        <FormField label="Reason" error={errors.reason} hint="Included in the e-mails">
          <textarea className="textarea" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={500} placeholder="Optional" />
        </FormField>
        <label className="checkbox">
          <input type="checkbox" checked={notify} onChange={(e) => setNotify(e.target.checked)} /> E-mail the candidate
        </label>
      </form>
    </Modal>
  );
}
