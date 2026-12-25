import { useState } from "react";
import Modal from "../../components/ui/Modal";
import { Button, FormAlert, FormField } from "../../components/ui";
import { useToast } from "../../components/ui/Toast";
import { useSubmit } from "../../hooks/useSubmit";
import { useFetch } from "../../hooks/useFetch";
import { api } from "../../services/api";
import { KIND_LABELS, fromLocalInput, toLocalInput } from "./format";

const DURATIONS = [15, 30, 45, 60, 90, 120, 180, 240];
const OPEN = ["applied", "screening", "interview"];

/** Schedule a new interview (no `interview`) or reschedule one. `applicationId` preselects the application. */
export default function ScheduleDialog({ interview, applicationId, onClose, onSaved }) {
  const toast = useToast();
  const editing = !!interview;
  const [form, setForm] = useState(() => ({
    application_id: interview?.application_id ?? applicationId ?? "",
    kind: interview?.kind ?? "video",
    starts_at: interview ? toLocalInput(interview.starts_at) : "",
    duration_minutes: interview?.duration_minutes ?? 60,
    location: interview?.location ?? "",
    notes: interview?.notes ?? "",
    interviewer_ids: interview?.panel.map((p) => p.user_id) ?? [],
    notify_candidate: true,
  }));
  const set = (k) => (e) => setForm({ ...form, [k]: e.target.type === "checkbox" ? e.target.checked : e.target.value });
  const toggle = (id) => setForm({ ...form, interviewer_ids: form.interviewer_ids.includes(id)
    ? form.interviewer_ids.filter((x) => x !== id) : [...form.interviewer_ids, id] });

  const people = useFetch((s) => api.interviews.interviewers(s), []);
  const apps = useFetch((s) => (editing ? Promise.resolve([]) : api.applications.list({}, s)), [editing]);
  const options = (apps.data ?? []).filter((a) => OPEN.includes(a.status));

  const { submit, pending, errors, formError, formRef } = useSubmit(async () => {
    const body = { ...form, duration_minutes: Number(form.duration_minutes), starts_at: fromLocalInput(form.starts_at) };
    const saved = editing ? await api.interviews.reschedule(interview.id, body) : await api.interviews.schedule(body);
    toast.success(editing ? "Interview updated. Everyone on it has been told." : `Interview with ${saved.candidate_name} scheduled.`);
    onSaved(saved);
  });

  return (
    <Modal title={editing ? "Reschedule interview" : "Schedule interview"} onClose={onClose} busy={pending}
      description={editing ? `${interview.candidate_name} · ${interview.job_title}` : "Times are in your local time zone."}
      footer={<>
        <Button onClick={onClose} disabled={pending}>Cancel</Button>
        <Button variant="primary" type="submit" form="interview-form" loading={pending}>{editing ? "Save changes" : "Schedule"}</Button>
      </>}>
      <form id="interview-form" ref={formRef} onSubmit={submit} noValidate>
        <FormAlert>{formError && !Object.keys(errors).length ? formError : ""}</FormAlert>
        <div className="form-grid">
          {!editing && (
            <FormField label="Application" required error={errors.application_id} className="span-2">
              <select className="select" value={form.application_id} onChange={set("application_id")}>
                <option value="">{apps.loading ? "Loading…" : "Choose a candidate and job"}</option>
                {options.map((a) => <option key={a.id} value={a.id}>{a.candidate_name} · {a.job_title} ({a.status})</option>)}
              </select>
            </FormField>
          )}
          <FormField label="Type" required error={errors.kind}>
            <select className="select" value={form.kind} onChange={set("kind")}>
              {Object.entries(KIND_LABELS).map(([v, l]) => <option key={v} value={v}>{l}</option>)}
            </select>
          </FormField>
          <FormField label="Length" required error={errors.duration_minutes}>
            <select className="select" value={form.duration_minutes} onChange={set("duration_minutes")}>
              {DURATIONS.map((m) => <option key={m} value={m}>{m < 60 ? `${m} min` : `${m / 60} h`}</option>)}
            </select>
          </FormField>
          <FormField label="Starts" required error={errors.starts_at} className="span-2">
            <input className="input" type="datetime-local" value={form.starts_at} onChange={set("starts_at")} />
          </FormField>
          <FormField label="Where" error={errors.location} hint="A room, an address or a video-call link" className="span-2">
            <input className="input" value={form.location} onChange={set("location")} maxLength={300} />
          </FormField>
          <FormField label="Interviewers" required error={errors.interviewer_ids} className="span-2">
            <div className="checkbox-list" role="group" aria-label="Interviewers">
              {(people.data ?? []).map((p) => (
                <label key={p.id} className="checkbox">
                  <input type="checkbox" checked={form.interviewer_ids.includes(p.id)} onChange={() => toggle(p.id)} />
                  {p.name} <span className="muted">{p.email}</span>
                </label>
              ))}
            </div>
          </FormField>
          <FormField label="Notes for the interviewers" error={errors.notes} hint="Never sent to the candidate" className="span-2">
            <textarea className="textarea" value={form.notes} onChange={set("notes")} maxLength={1000} />
          </FormField>
          <label className="checkbox span-2">
            <input type="checkbox" checked={form.notify_candidate} onChange={set("notify_candidate")} />
            E-mail the candidate {editing && "if the time or place changes"}
          </label>
        </div>
      </form>
    </Modal>
  );
}
