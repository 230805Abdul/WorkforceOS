import { useState } from "react";
import { Link } from "react-router-dom";
import { MailCheck } from "lucide-react";
import AuthLayout from "../../components/auth/AuthLayout";
import { EmptyState } from "../../components/shared/State";
import { Button, FormAlert, FormField } from "../../components/ui";
import { api } from "../../services/api";
import { useSubmit } from "../../hooks/useSubmit";

/** "Forgot password?": e-mails a one-time reset link. The answer never says whether the address has an account. */
export default function ForgotPassword() {
  const [address, setAddress] = useState("");
  const [sent, setSent] = useState(null);

  const { submit, pending, errors, formError, formRef } = useSubmit(async () => {
    const res = await api.auth.forgotPassword({ email: address });
    setSent(res.detail);
  });

  if (sent) {
    return (
      <AuthLayout title="Check your e-mail" footer={<Link to="/login">Back to sign in</Link>}>
        <EmptyState icon={MailCheck} title="Link sent" message={`${sent} It works once and expires after an hour. Check your spam folder too.`} />
      </AuthLayout>
    );
  }

  return (
    <AuthLayout title="Forgot your password?" subtitle="Enter your account's e-mail address and we'll send you a link to choose a new password."
      footer={<Link to="/login">Back to sign in</Link>}>
      <form ref={formRef} onSubmit={submit} noValidate className="auth-form">
        <FormAlert>{formError && !Object.keys(errors).length ? formError : ""}</FormAlert>
        <FormField label="Email" required error={errors.email}>
          <input className="input" type="email" autoComplete="username" value={address} onChange={(e) => setAddress(e.target.value)} autoFocus />
        </FormField>
        <Button variant="primary" type="submit" loading={pending} className="auth-submit">Send reset link</Button>
      </form>
    </AuthLayout>
  );
}
