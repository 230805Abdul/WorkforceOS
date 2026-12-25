import Modal from "../../components/ui/Modal";
import { Badge, Button } from "../../components/ui";
import StatusBadge from "../../components/shared/StatusBadge";
import { KIND_LABELS, RECOMMENDATION_LABELS, RECOMMENDATION_TONE, formatSlot, isUrl } from "./format";

/** One interview with every interviewer's feedback (HR view). */
export default function InterviewDetails({ interview: i, onClose }) {
  return (
    <Modal title={`${KIND_LABELS[i.kind]}: ${i.candidate_name}`} description={i.job_title} onClose={onClose}
      footer={<Button onClick={onClose}>Close</Button>}>
      <dl className="dl">
        <div><dt>When</dt><dd>{formatSlot(i.starts_at, i.ends_at)}</dd></div>
        <div><dt>Status</dt><dd><StatusBadge status={i.status} />{i.cancel_reason && <span className="muted"> · {i.cancel_reason}</span>}</dd></div>
        {i.location && <div className="span-2"><dt>Where</dt><dd>{isUrl(i.location) ? <a href={i.location} target="_blank" rel="noreferrer">{i.location}</a> : i.location}</dd></div>}
        {i.notes && <div className="span-2"><dt>Notes for interviewers</dt><dd style={{ whiteSpace: "pre-wrap" }}>{i.notes}</dd></div>}
      </dl>
      <h3 className="section-title">Feedback ({i.feedback_count} of {i.panel.length})</h3>
      <ul className="feedback-list">
        {i.panel.map((p) => (
          <li key={p.user_id}>
            <div className="feedback-head">
              <strong>{p.name}</strong>
              {p.submitted_at ? <>
                <span className="mono">{p.rating}/5</span>
                <Badge tone={RECOMMENDATION_TONE[p.recommendation]}>{RECOMMENDATION_LABELS[p.recommendation]}</Badge>
              </> : <span className="muted">No feedback yet</span>}
            </div>
            {p.feedback && <p style={{ whiteSpace: "pre-wrap" }}>{p.feedback}</p>}
          </li>
        ))}
      </ul>
    </Modal>
  );
}
