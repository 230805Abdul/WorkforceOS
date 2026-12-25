import { useState } from "react";
import Modal from "../../components/ui/Modal";
import { Button, FormAlert, FormField } from "../../components/ui";
import { useToast } from "../../components/ui/Toast";
import { useSubmit } from "../../hooks/useSubmit";
import { api } from "../../services/api";
import { RECOMMENDATION_LABELS, formatSlot } from "./format";

/** An interviewer gives (or corrects) their own feedback. Other interviewers can't see it; HR can. */
export default function FeedbackDialog({ interview, mine, onClose, onSaved }) {
  const toast = useToast();
  const [form, setForm] = useState({ rating: mine?.rating ?? 0, recommendation: mine?.recommendation ?? "", feedback: mine?.feedback ?? "" });
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.value });

  const { submit, pending, errors, formError, formRef } = useSubmit(async () => {
    const saved = await api.me.giveFeedback(interview.id, { ...form, rating: Number(form.rating) || null, recommendation: form.recommendation || null });
    toast.success("Thanks, your feedback is saved.");
    onSaved(saved);
  });

  return (
    <Modal title={`Feedback: ${interview.candidate_name}`} description={`${interview.job_title} · ${formatSlot(interview.starts_at, interview.ends_at)}`}
      onClose={onClose} busy={pending}
      footer={<>
        <Button onClick={onClose} disabled={pending}>Cancel</Button>
        <Button variant="primary" type="submit" form="feedback-form" loading={pending}>Save feedback</Button>
      </>}>
      <form id="feedback-form" ref={formRef} onSubmit={submit} noValidate>
        <FormAlert>{formError && !Object.keys(errors).length ? formError : ""}</FormAlert>
        <div className="form-grid">
          <FormField label="Rating" required error={errors.rating}>
            <select className="select" value={form.rating} onChange={set("rating")}>
              <option value={0}>Choose…</option>
              {[5, 4, 3, 2, 1].map((n) => <option key={n} value={n}>{n} – {["", "Poor", "Below the bar", "Mixed", "Good", "Excellent"][n]}</option>)}
            </select>
          </FormField>
          <FormField label="Recommendation" required error={errors.recommendation}>
            <select className="select" value={form.recommendation} onChange={set("recommendation")}>
              <option value="">Choose…</option>
              {Object.entries(RECOMMENDATION_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </FormField>
          <FormField label="Feedback" required error={errors.feedback} hint="Strengths, concerns and evidence. Other interviewers can't see this." className="span-2">
            <textarea className="textarea" rows={6} value={form.feedback} onChange={set("feedback")} maxLength={5000} />
          </FormField>
        </div>
      </form>
    </Modal>
  );
}
